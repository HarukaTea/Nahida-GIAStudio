"""Read native Miliastra scenes without assuming the stricter studio export layout."""
import io
import json
import lzma
import math
import re
import struct
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import PureWindowsPath

from .appearance import COLOR_MODE_NAMES, FINISH_MODE_NAMES
from .coordinates import native_affine, reflected_affine
from .gia import w
from .math3d import decompose, euler
from .scene import MAX_NODES, empty, validate


def messages(fields, number):
    return (w.parse_fields(f.value) for f in fields if f.number == number and f.wire_type == 2)


def message(fields, number):
    return w.parse_fields(w.first_bytes(fields, number) or b'')


def string(fields, number):
    return (w.first_bytes(fields, number) or b'').decode('utf-8').strip()


def slot(core, field, kind, payload):
    for component in messages(core, field):
        if w.first_varint(component, 1) == kind:
            return message(component, payload)
    return None


def decoration_ids(core):
    # Repeated integer fields can mix several packed chunks and single values.
    # Read them in wire order before appending any owner-inferred children.
    ids = []
    for field in slot(core, 5, 40, 50) or ():
        if field.number != 501:
            continue
        if field.wire_type == 2:
            ids.extend(w.decode_packed_varints(field.value))
        elif field.wire_type == 0:
            ids.append(field.value)
        else:
            raise ValueError('GIA 装饰物编号列表格式无效')
    return ids


def vector(fields, number, scale=False):
    data = w.first_bytes(fields, number)
    if data is None:
        return [1.0 if scale else 0.0] * 3
    axes = w.parse_fields(data)
    values = [w.unpack_fixed32(w.first_field(axes, i, 5)) for i in (1, 2, 3)]
    values = [(1.0 if scale else 0.0) if x is None else x for x in values]
    if not all(map(math.isfinite, values)):
        raise ValueError('GIA 向量含无效数值')
    if scale and min(values) <= 0:
        raise ValueError('GIA 缩放必须为正数')
    return values


def transform(core, field):
    trs = slot(core, field, 1, 11) or []
    return dict(position=vector(trs, 1), rotation=vector(trs, 2), scale=vector(trs, 3, True))


def appearance(core, field, defaults=None):
    result = dict(defaults or {})
    color = slot(core, field, 22, 32)
    if color is not None:
        for k in (
            'rgb', 'opacity', 'colorOverrideDecorations', 'colorMode',
            'customMaterialEnabled', 'materialOverrideDecorations', 'fillMaterial',
            'customFinishEnabled', 'finishOverrideDecorations', 'finishMode',
            'metallic', 'smoothness',
        ):
            result.pop(k, None)
        if w.first_varint(color, 1) == 1:
            rgb = w.first_varint(color, 5)
            argb = w.first_varint(color, 3)
            result['rgb'] = ((argb or 0) if rgb is None else rgb) & 0xffffff
            opacity = w.unpack_fixed32(w.first_field(color, 4, 5))
            if opacity is None:
                opacity = 100.0 if argb is None else ((argb >> 24) & 255) * 100 / 255
            if not math.isfinite(opacity):
                raise ValueError('GIA 不透明度必须是有限数字')
            result['opacity'] = min(100.0, max(0.0, opacity))
            if w.first_varint(color, 2) == 1:
                result['colorOverrideDecorations'] = True
            cmode = COLOR_MODE_NAMES.get(w.first_varint(color, 6))
            if cmode and cmode != 'override':
                result['colorMode'] = cmode
        if w.first_varint(color, 7) == 1:
            result['customMaterialEnabled'] = True
            if w.first_varint(color, 8) == 1:
                result['materialOverrideDecorations'] = True
            fill_mat = w.first_varint(color, 9)
            result['fillMaterial'] = fill_mat if (fill_mat and 1 <= fill_mat <= 0xffffffff) else 6710
        if w.first_varint(color, 12) == 1:
            result['customFinishEnabled'] = True
            if w.first_varint(color, 13) == 1:
                result['finishOverrideDecorations'] = True
            metallic = w.unpack_fixed32(w.first_field(color, 10, 5))
            smoothness = w.unpack_fixed32(w.first_field(color, 11, 5))
            if metallic is not None and not math.isfinite(metallic):
                raise ValueError('GIA 金属度必须是有限数字')
            if smoothness is not None and not math.isfinite(smoothness):
                raise ValueError('GIA 平滑度必须是有限数字')
            result['metallic'] = min(100.0, max(0.0, 0.0 if metallic is None else metallic))
            result['smoothness'] = min(100.0, max(0.0, 0.0 if smoothness is None else smoothness))
            fmode = FINISH_MODE_NAMES.get(w.first_varint(color, 14))
            if fmode and fmode != 'override':
                result['finishMode'] = fmode
    collider = slot(core, field, 5, 15)
    if collider is not None:
        result.update(collision=bool(w.first_varint(collider, 1)), climb=bool(w.first_varint(collider, 2)))
    vis = slot(core, field, 8, 18)
    if vis is not None:
        if w.first_varint(vis, 1) == 1:
            result.pop('modelVisible', None)
        else:
            result['modelVisible'] = False
    return result


def _flattened_appearance(parent, child):
    """Preserve the effective appearance when a decoration loses its parent."""
    result = dict(child)
    for flag, fields in (
        ('colorOverrideDecorations', ('rgb', 'opacity', 'colorMode')),
        ('materialOverrideDecorations', ('customMaterialEnabled', 'fillMaterial')),
        ('finishOverrideDecorations', ('customFinishEnabled', 'metallic', 'smoothness', 'finishMode')),
    ):
        if parent.get(flag):
            for key in fields:
                if key in parent:
                    result[key] = parent[key]
                else:
                    # Default modes are omitted, so clear a child's multiply/add.
                    result.pop(key, None)
    return result


def world_trs(native, template_id=None, *, parent_template_id=None):
    matrix, position = reflected_affine(native, template_id, parent_template_id=parent_template_id)
    try:
        trs = decompose((matrix, position))
    except ValueError:
        # A rotated child of a non-uniformly scaled parent can contain shear.
        # The document supports TRS, so project the basis onto orthogonal axes.
        basis, scales = [], []
        for col in zip(*matrix):
            v = list(col)
            for axis in basis:
                projection = sum(a*b for a, b in zip(v, axis))
                v = [a - projection*b for a, b in zip(v, axis)]
            length = math.hypot(*v)
            if length < 1e-10:
                raise ValueError('GIA 变换矩阵退化')
            basis.append([x/length for x in v])
            scales.append(length)
        trs = dict(position=position, rotation=euler(list(zip(*basis))), scale=scales)
    # Float32 parent compensation can round a legal world scale past a limit.
    for i, value in enumerate(trs['scale']):
        for limit in (.001, 10000):
            if math.isclose(value, limit, rel_tol=1e-7):
                trs['scale'][i] = limit
    return trs


def layer_for(asset):
    if asset.get('primitive'):
        return '基元'
    layers = [('植被','自然'), ('岩石','岩石'), ('道路','道路'), ('建筑','建筑'), ('机关','机关'), ('自然','自然')]
    for labels in (asset.get('tags', []), [asset.get('category','')]):
        for tag, layer in layers:
            if any(tag in label for label in labels):
                return layer
    return '场景'


def read_terrain(asset):
    core = message(message(asset, 16), 1)
    ox, oy, oz = vector(message(core, 3), 1)
    cells = []
    for cell in messages(core, 4):
        key = w.first_varint(cell, 1) or 0
        gx, gz = key & 0xffff, key >> 16
        layers = w.first_varint(cell, 2) or 0
        biome = w.first_varint(cell, 3)
        cells.append(dict(gx=gx, gz=gz, x=-(ox+(gx+.5)*5), z=oz+(gz+.5)*5,
                          layers=layers, biome=5 if biome is None else biome,
                          water=bool(w.first_varint(cell, 4)), surface=bool(w.first_varint(cell, 5)),
                          topY=oy+layers*2.5, waterY=oy+2.32))
    water = sum(c['water'] for c in cells)
    return dict(name=string(asset, 3) or '地形', visible=True, cellSize=5.0,
                origin=[ox, oy, oz], cells=cells, landCount=len(cells)-water, waterCount=water)


def _read_zip(blob, catalog):
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            # The editable document retains groups, terrain and studio settings.
            for suffix in ('.nahidagia.json', '.maplemw.json', '.gia'):
                for entry in archive.infolist():
                    if entry.filename.lower().endswith(suffix) and not entry.is_dir():
                        if entry.file_size > 32 * 1024**2:
                            raise ValueError('压缩包内场景超过 32 MB')
                        data = archive.read(entry)
                        if suffix == '.gia':
                            return _read_gia(data, catalog, entry.filename)
                        try:
                            scene = json.loads(data)
                        except (ValueError, RecursionError) as exc:
                            raise ValueError('压缩包内的工程 JSON 无效') from exc
                        return validate(scene, catalog)
    except (zipfile.BadZipFile, RuntimeError, OSError, EOFError, zlib.error, lzma.LZMAError) as exc:
        raise ValueError('无法读取场景压缩包') from exc
    raise ValueError('压缩包中没有 .nahidagia.json 或 .gia')


def import_gia(blob, catalog, filename=None):
    """Return a validated nahidagia/1 document for a GIA file or exported ZIP."""
    try:
        if str(filename).lower().endswith('.zip') or blob.startswith(b'PK\x03\x04'):
            return _read_zip(blob, catalog)
        return _read_gia(blob, catalog, filename)
    except (w.WireError, struct.error, UnicodeDecodeError) as exc:
        raise ValueError('GIA 数据损坏：字段截断，格式或文字编码无效') from exc


def _read_gia(blob, catalog, filename):
    if len(blob) < 24:
        raise ValueError('GIA 文件过短')
    size, _, magic, kind, payload_size = struct.unpack_from('>5I', blob)
    if (size, magic, kind, payload_size, blob[-4:]) != (len(blob)-4, 0x326, 3, len(blob)-24, b'\0\0\x06\x79'):
        raise ValueError('GIA 文件长度或头尾标记错误')
    top = w.parse_fields(blob[20:-4])
    # Both Studio writers embed a generated\<title>.gia path and literal labels.
    # Legacy prefixes can also be part of a user name, e.g. 小镇·2026·西门.
    source_path = PureWindowsPath(string(top, 3))
    studio_labels = source_path.parent == PureWindowsPath('generated')
    name = source_path.stem
    if not studio_labels:
        name = re.sub(r'^(?:静态|装饰|动态)(?:V\d+(?:\.\d+)*)?·', '', name)
    if not name:
        name = PureWindowsPath(filename or '').stem
    scene = empty(name or '导入场景')
    scene['settings']['atmosphere'] = 'daylight'

    def asset_label(asset):
        # Legacy prefixes belong to asset labels. A fallback name from the
        # object's naming component is literal, even when it contains a year.
        label = string(asset, 3)
        if not studio_labels:
            label = re.sub(r'^.*?·\s*\d{4}\s*·\s*|^静(?:V\d+(?:\.\d+)*)?·', '', label)
        return label

    prefabs, decorations, owned = {}, {}, defaultdict(list)
    for asset in messages(top, 2):
        ident = w.first_varint(message(asset, 1), 4)
        if w.first_varint(asset, 5) == 1 and w.first_bytes(asset, 11) is not None:
            core = message(message(asset, 11), 1)
            key = ident or w.first_varint(core, 1)
            if key in prefabs:
                raise ValueError('GIA 预制体编号重复，无法确定模板引用')
            prefabs[key] = (w.first_varint(core, 2), asset_label(asset), appearance(core, 7))
        elif w.first_bytes(asset, 21) is not None:
            core = message(message(asset, 21), 1)
            did = ident or w.first_varint(core, 1)
            owner = w.first_varint(slot(core, 4, 40, 50) or [], 502)
            owned[owner].append(did)
            if (owner, did) in decorations:
                raise ValueError('GIA 同一父实体的装饰物编号重复')
            dec_name = asset_label(asset) or string(slot(core, 4, 1, 11) or [], 1)
            decorations[owner, did] = (w.first_varint(core, 2), dec_name, transform(core, 5), appearance(core, 5))

    occurrences = defaultdict(int)
    def build_item(ident, tid, name, matrix, display, *, parent_template_id=None):
        if not isinstance(tid, int) or not 0 < tid <= 0xffffffff:
            raise ValueError('GIA 物件缺少有效模板编号')
        # Prefer the exact native ID (including a shared model's alias) over
        # another asset bound to it. A rebound primary may export a different ID.
        asset = catalog.resolve_reference(str(tid))
        if not asset or asset['templateId'] != tid:
            asset = catalog.by_template.get(tid) or {}
        asset_id = asset.get('id', f'template:{tid}')
        item = dict(id=ident, assetId=asset_id, name=name or asset.get('name') or f'模板 {tid}',
                    **world_trs(matrix, tid, parent_template_id=parent_template_id))
        if parent_template_id is None:
            item['layer'] = layer_for(asset)
        else:
            item['visible'] = True
        if 'rgb' in display:
            item['color' if asset.get('primitive') else 'tint'] = '#%06x' % display['rgb']
        item.update({k: v for k, v in display.items() if k != 'rgb'})
        return item

    def emit(ident, tid, name, matrix, display):
        if len(scene['nodes']) >= MAX_NODES:
            raise ValueError(f'本工具单工程最多 {MAX_NODES} 个对象')
        occurrences[ident] += 1
        if occurrences[ident] > 1:
            ident = f'{ident}_{occurrences[ident]}'
        node = build_item(ident, tid, name, matrix, display)
        scene['nodes'].append(node)
        return node

    parents = []
    parent_counts = Counter()
    for asset in messages(top, 1):
        atype = w.first_varint(asset, 5)
        if atype == 5 and w.first_bytes(asset, 16) is not None:
            block = read_terrain(asset)
            if block['cells']:
                if 'terrain' not in scene:
                    scene['terrain'] = block
                else:
                    terrain = scene['terrain']
                    if block['origin'] != terrain['origin']:
                        for cell in block['cells']:
                            cell['origin'] = block['origin']
                    terrain['cells'].extend(block['cells'])
        if atype != 3 or w.first_bytes(asset, 12) is None:
            continue
        entity = message(asset, 12)
        core = message(entity, 1)
        ident = w.first_varint(message(asset, 1), 4) or w.first_varint(core, 1)
        parents.append((ident,asset,entity,core))
        parent_counts[ident] += 1

    # A decoration's local transform cannot be restored without its declared host.
    for owner, ids in owned.items():
        if owner is not None and owner not in parent_counts:
            raise ValueError(f'GIA 装饰物 {ids[0]} 引用了缺失的父实体 {owner}')
    ambiguous = {(owner,did) for owner,did in decorations if owner is not None and parent_counts[owner] > 1}
    resolved = set()
    for ident,asset,entity,core in parents:
        ref = w.first_varint(message(core, 2), 1)
        prefab_tid, prefab_name, defaults = prefabs.get(ref, (ref, '', {}))
        tid = w.first_varint(entity, 4) or w.first_varint(core, 8) or prefab_tid
        naming = slot(core, 5, 1, 11) or []
        name = asset_label(asset) or string(naming, 1) or prefab_name
        trs = transform(core, 6)
        matrix = native_affine(trs)
        listed = decoration_ids(core)
        inferred = owned[ident] if ident is not None and parent_counts[ident] == 1 else []
        children = dict.fromkeys(listed + inferred)
        # Legacy decoration exports shrink a dynamic parent. Static models can
        # legitimately have the same scale and template, with local children.
        flatten_children = w.first_varint(naming, 2) != 1 and max(trs['scale']) <= .02
        is_wrapper = bool(children) and tid == 10005018 and flatten_children
        parent_display = appearance(core, 6, defaults)
        parent_node = None
        if not is_wrapper:
            parent_node = emit(f'entity_{ident}', tid, name, matrix, parent_display)
        attached = []
        for did in children:
            key = (ident, did) if (ident, did) in decorations else (None, did)
            decoration = decorations.get(key)
            if decoration is None:
                raise ValueError('GIA 父实体引用了缺失的装饰物')
            if key in resolved:
                raise ValueError('GIA 装饰物的父实体编号有歧义')
            resolved.add(key)
            dec_tid, dec_name, local, display = decoration
            if not flatten_children:
                dec_id = f'dec_{did}'
                attached.append(build_item(dec_id, dec_tid, dec_name, native_affine(local), display, parent_template_id=tid))
            else:
                emit(f'dec_{did}', dec_tid, dec_name, native_affine(local, matrix),
                     _flattened_appearance(parent_display, display))
        if attached and parent_node is not None:
            parent_node['decorations'] = attached
    if ambiguous - resolved:
        raise ValueError('GIA 装饰物的父实体编号有歧义')
    if not parents and 'terrain' not in scene:
        raise ValueError('GIA 中没有可导入的场景实体或地形')
    scene['giaSource'] = dict(filename=PureWindowsPath(filename or string(top, 3)).name,
                              gameVersion=string(top, 5), entityCount=len(parents), prefabCount=len(prefabs),
                              decorationCount=len(decorations), nodeCount=len(scene['nodes']),
                              terrainCellCount=len(scene.get('terrain', {}).get('cells', [])))
    return validate(scene, catalog)
