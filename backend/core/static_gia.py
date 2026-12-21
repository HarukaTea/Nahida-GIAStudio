"""Independent static native entities for scenery; no dynamic wrapper/decorations.

Field mapping and the unmodified ordinary-entity template come from GPL-3.0
Miliastra-Tools commit 44db6abd01ac80d135ad3c06b3ea388e879b5b69,
miliastra_core/export/builder.py and Template/GPT2Gia_entities.gia.
The template contains primitive entities. For another native model, its three
known template-ID references and companion flag are replaced; unknown fields
are preserved. This does not establish each model's official entity defaults.
Binary checks do not measure in-game load or establish native acceptance.
"""
import copy
import hashlib
import math
import struct
import sys
from pathlib import Path

from .appearance import (
    COLOR_MODES,
    COLOR_MODE_NAMES,
    FINISH_MODES,
    FINISH_MODE_NAMES,
    normalize_color_spec,
    normalize_finish_spec,
    normalize_material_spec,
)
from .coordinates import native_affine, reflected_affine
from .math3d import affine
from .naming import static_entity_label
from .workspace import bundle_root

ROOT = bundle_root()
sys.path.insert(0, str(ROOT / 'vendor' / 'miliastra_tools'))
from miliastra_core.protobuf import wire as w

ENTITY_DOMAIN = 0x40400000
DECORATION_DOMAIN = 0x40000000
DOMAIN_MASK = 0xfff00000
LOW_MASK = 0xfffff
TEMPLATE = ROOT / 'vendor/miliastra_tools/Template/GPT2Gia_entities.gia'
DECORATION_TEMPLATE = ROOT / 'vendor/miliastra_tools/Template/GPT2Gia_decorations.gia'
TEMPLATE_SHA256 = '0f16b5f34764888810ea002b5eaf4efa3be4f446308a7d6ff39e5bb4fcc6baa1'
SOURCE_COMMIT = '44db6abd01ac80d135ad3c06b3ea388e879b5b69'


def _message(parent, number):
    raw = w.first_bytes(parent, number)
    if raw is None:
        raise ValueError(f'普通实体模板缺少消息字段 {number}')
    return w.parse_fields(raw)


def _typed_slot(core, field, kind, payload):
    matches = []
    for index, item in enumerate(core):
        if item.number == field and item.wire_type == 2:
            fields = w.parse_fields(item.value)
            if w.first_varint(fields, 1) == kind:
                matches.append((index, fields))
    if len(matches) != 1:
        raise ValueError(f'普通实体模板组件不唯一：{field}/{kind}')
    index, fields = matches[0]
    return index, fields, _message(fields, payload)


def _change_slot(core, field, kind, payload, update):
    index, fields, data = _typed_slot(core, field, kind, payload)
    update(data)
    w.set_bytes(fields, payload, w.rebuild_message(data))
    core[index] = core[index].with_value(w.rebuild_message(fields))


def _vector(parent, number, values):
    w.set_bytes(parent, number, w.rebuild_message([
        w.fixed32_field(index, value) for index, value in enumerate(values, 1)]))


def _color(obj):
    spec = normalize_color_spec(obj)
    return spec[:3] if spec is not None else None


def _write_model_display(data, obj):
    data[:] = [field for field in data if field.number not in range(1, 15)]
    color = normalize_color_spec(obj)
    if color is not None:
        rgb, opacity, argb, mode_code, override_dec = color
        w.set_varint(data, 1, 1)
        if override_dec:
            w.set_varint(data, 2, 1)
        w.set_varint(data, 3, argb)
        w.set_fixed32(data, 4, opacity)
        w.set_varint(data, 5, rgb)
        w.set_varint(data, 6, mode_code)
    mat = normalize_material_spec(obj)
    if mat is not None:
        fill_mat, override_dec = mat
        w.set_varint(data, 7, 1)
        if override_dec:
            w.set_varint(data, 8, 1)
        w.set_varint(data, 9, fill_mat)
    fin = normalize_finish_spec(obj)
    if fin is not None:
        metallic, smoothness, mode_code, override_dec = fin
        w.set_fixed32(data, 10, metallic)
        w.set_fixed32(data, 11, smoothness)
        w.set_varint(data, 12, 1)
        if override_dec:
            w.set_varint(data, 13, 1)
        w.set_varint(data, 14, mode_code)


def _create_decoration_asset(dec_template, dec_obj, dec_id, parent_id, dec_name):
    asset = copy.deepcopy(dec_template)
    meta = _message(asset, 1)
    w.set_varint(meta, 4, dec_id)
    w.set_bytes(asset, 1, w.rebuild_message(meta))
    w.set_bytes(asset, 3, dec_name.encode('utf-8'))
    wrapper = _message(asset, 21)
    core = _message(wrapper, 1)
    w.set_varint(core, 1, dec_id)
    w.set_varint(core, 2, dec_obj['template_id'])

    def naming(data):
        w.set_bytes(data, 1, dec_name.encode('utf-8'))
    _change_slot(core, 4, 1, 11, naming)

    def parent_link(data):
        data[:] = [field for field in data if field.number != 502]
        w.set_varint(data, 502, parent_id)
    _change_slot(core, 4, 40, 50, parent_link)

    def transform(data):
        data[:] = [field for field in data if field.number not in (1, 2, 3, 501)]
        for index, key in enumerate(('position', 'rotation', 'scale'), 1):
            _vector(data, index, dec_obj[key])
    _change_slot(core, 5, 1, 11, transform)

    def collider(data):
        data[:] = [field for field in data if field.number not in (1, 2)]
        if dec_obj.get('collision', True):
            w.set_varint(data, 1, 1)
        if dec_obj.get('climb', False):
            w.set_varint(data, 2, 1)
    _change_slot(core, 5, 5, 15, collider)

    _change_slot(core, 5, 22, 32, lambda data: _write_model_display(data, dec_obj))
    w.set_bytes(wrapper, 1, w.rebuild_message(core))
    w.set_bytes(asset, 21, w.rebuild_message(wrapper))
    return w.rebuild_message(asset)


def _create_asset(template, obj, ident, name, decoration_ids=None):
    asset = copy.deepcopy(template)
    meta = _message(asset, 1)
    w.set_varint(meta, 4, ident)
    w.set_bytes(asset, 1, w.rebuild_message(meta))
    w.set_bytes(asset, 3, name.encode('utf-8'))
    entity = _message(asset, 12)
    core = _message(entity, 1)
    tid = obj['template_id']
    w.set_varint(core, 1, ident)
    reference = _message(core, 2)
    w.set_varint(reference, 1, tid)
    w.set_varint(reference, 2, 1)
    w.set_bytes(core, 2, w.rebuild_message(reference))
    w.set_varint(core, 8, tid)
    w.set_varint(entity, 4, tid)

    def naming(data):
        w.set_bytes(data, 1, name.encode('utf-8'))
        w.set_varint(data, 2, 1)
    _change_slot(core, 5, 1, 11, naming)

    def transform(data):
        for index, key in enumerate(('position', 'rotation', 'scale'), 1):
            _vector(data, index, obj[key])
        w.set_varint(data, 501, 0xffffffff)
    _change_slot(core, 6, 1, 11, transform)
    _change_slot(core, 6, 4, 14, lambda data: w.set_varint(data, 1, 1))

    def collider(data):
        # False is proto3's absent scalar, matching the upstream builder.
        data[:] = [field for field in data if field.number not in (1, 2)]
        if obj.get('collision', True):
            w.set_varint(data, 1, 1)
        if obj.get('climb', False):
            w.set_varint(data, 2, 1)
    _change_slot(core, 6, 5, 15, collider)

    def model_visibility(data):
        data[:] = [field for field in data if field.number not in (1, 501)]
        if obj.get('model_visible', True):
            w.set_varint(data, 1, 1)
        w.set_varint(data, 501, 1)
    _change_slot(core, 6, 8, 18, model_visibility)

    _change_slot(core, 6, 22, 32, lambda data: _write_model_display(data, obj))
    _change_slot(core, 6, 12, 22,
                 lambda data: data.__setitem__(slice(None), [w.varint_field(501, 1)]))
    _change_slot(core, 6, 20, 30, lambda data: data.clear())
    if decoration_ids:
        dep_fields = [
            w.len_field(2, w.rebuild_message([
                w.varint_field(2, 1),
                w.varint_field(3, 14),
                w.varint_field(4, did),
            ]))
            for did in decoration_ids
        ]
        asset[:] = [field for field in asset if field.number != 2]
        insert_at = next((i + 1 for i, field in enumerate(asset) if field.number == 1), 0)
        asset[insert_at:insert_at] = dep_fields
        _change_slot(core, 5, 40, 50, lambda data: (
            data.clear(),
            w.set_bytes(data, 501, w.encode_packed_varints(decoration_ids)),
        ))
    else:
        if any(field.number == 2 for field in asset):
            raise ValueError('普通实体模板不应含有父子依赖')
        if _typed_slot(core, 5, 40, 50)[2]:
            raise ValueError('普通实体模板不应含有装饰物列表')
    w.set_bytes(entity, 1, w.rebuild_message(core))
    w.set_bytes(asset, 12, w.rebuild_message(entity))
    return w.rebuild_message(asset)


# Deliberately separate wire decoder: validation never calls the encoder reader.
def _decode_varint(data, position):
    value = shift = 0
    while position < len(data) and shift < 70:
        byte = data[position]
        position += 1
        value |= (byte & 127) << shift
        if byte < 128:
            if value > 0xffffffffffffffff:
                raise ValueError('GIA varint 超出 uint64')
            return value, position
        shift += 7
    raise ValueError('GIA varint 无效或被截断')


def _decode(data):
    fields = []
    position = 0
    while position < len(data):
        key, position = _decode_varint(data, position)
        number, wire = key >> 3, key & 7
        if not 0 < number < (1 << 29):
            raise ValueError('GIA protobuf 字段编号无效')
        if wire == 0:
            value, position = _decode_varint(data, position)
        elif wire == 2:
            size, position = _decode_varint(data, position)
            value = data[position:position + size]
            if len(value) != size:
                raise ValueError('GIA 消息被截断')
            position += size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value = data[position:position + size]
            if len(value) != size:
                raise ValueError('GIA 固定长度字段被截断')
            position += size
        else:
            raise ValueError(f'不支持的 GIA wire type {wire}')
        fields.append((number, wire, value))
    return fields


def _single(fields, number, wire, default=None):
    matches = [value for n, t, value in fields if n == number and t == wire]
    if len(matches) > 1:
        raise ValueError(f'GIA 标量字段重复：{number}')
    return matches[0] if matches else default


def _nested(fields, number):
    raw = _single(fields, number, 2)
    if raw is None:
        raise ValueError(f'GIA 缺少必要消息：{number}')
    return _decode(raw)


def _slot(core, field, kind, payload):
    matches = []
    for number, wire, value in core:
        if number == field and wire == 2:
            parsed = _decode(value)
            if _single(parsed, 1, 0) == kind:
                matches.append(_nested(parsed, payload))
    if len(matches) != 1:
        raise ValueError(f'GIA 缺少或重复组件：{field}/{kind}')
    return matches[0]


def _container(blob):
    if len(blob) < 24:
        raise ValueError('GIA 文件过短')
    if struct.unpack('>5I', blob[:20]) != (len(blob) - 4, 1, 0x326, 3, len(blob) - 24):
        raise ValueError('GIA 文件头或长度错误')
    if blob[-4:] != bytes.fromhex('00000679'):
        raise ValueError('GIA 文件尾标记错误')
    return _decode(blob[20:-4])


def _decode_packed_varints(data):
    out = []
    pos = 0
    while pos < len(data):
        val, pos = _decode_varint(data, pos)
        out.append(val)
    return out


def _check_model_display(color, wanted=None):
    enabled = _single(color, 1, 0, 0)
    color_override = _single(color, 2, 0, 0)
    rgb = _single(color, 5, 0, 0)
    opacity = struct.unpack('<f', _single(color, 4, 5, struct.pack('<f', 100)))[0]
    color_mode = _single(color, 6, 0)
    if enabled == 0:
        if any(n in (1, 2, 3, 4, 5, 6) for n, t, v in color):
            raise ValueError('未启用自定义色却残留覆盖字段')
    elif enabled == 1:
        if (not 0 <= rgb <= 0xffffff or not math.isfinite(opacity) or
                not 0 <= opacity <= 100 or color_mode not in COLOR_MODE_NAMES or
                color_override not in (0, 1)):
            raise ValueError('静态实体自定义色字段无效')
        argb = (round(opacity / 100 * 255) << 24) | rgb
        if _single(color, 3, 0) != argb:
            raise ValueError('静态实体 RGB/ARGB/不透明度不一致')
    else:
        raise ValueError('静态实体自定义色标记错误')

    mat_enabled = _single(color, 7, 0, 0)
    mat_override = _single(color, 8, 0, 0)
    fill_mat = _single(color, 9, 0, 0)
    if mat_enabled == 0:
        if any(n in (7, 8, 9) for n, t, v in color):
            raise ValueError('未启用自定义材质却残留材质字段')
    elif mat_enabled == 1:
        if mat_override not in (0, 1) or not isinstance(fill_mat, int) or not 1 <= fill_mat <= 0xffffffff:
            raise ValueError('静态实体自定义材质字段无效')
    else:
        raise ValueError('静态实体自定义材质标记错误')

    fin_enabled = _single(color, 12, 0, 0)
    fin_override = _single(color, 13, 0, 0)
    metallic = struct.unpack('<f', _single(color, 10, 5, struct.pack('<f', 0)))[0]
    smoothness = struct.unpack('<f', _single(color, 11, 5, struct.pack('<f', 0)))[0]
    fin_mode = _single(color, 14, 0)
    if fin_enabled == 0:
        if any(n in (10, 11, 12, 13, 14) for n, t, v in color):
            raise ValueError('未启用自定义质感却残留质感字段')
    elif fin_enabled == 1:
        if (fin_override not in (0, 1) or not math.isfinite(metallic) or not 0 <= metallic <= 100 or
                not math.isfinite(smoothness) or not 0 <= smoothness <= 100 or
                fin_mode not in FINISH_MODE_NAMES):
            raise ValueError('静态实体自定义质感字段无效')
    else:
        raise ValueError('静态实体自定义质感标记错误')

    if wanted is not None:
        exp_color = normalize_color_spec(wanted)
        if bool(enabled) != (exp_color is not None):
            raise ValueError('静态实体颜色启用状态与工程不一致')
        if exp_color is not None:
            if (rgb != exp_color[0] or abs(opacity - exp_color[1]) > .00002 or
                    color_mode != exp_color[3] or bool(color_override) != exp_color[4]):
                raise ValueError('静态实体颜色与工程不一致')
        exp_mat = normalize_material_spec(wanted)
        if bool(mat_enabled) != (exp_mat is not None):
            raise ValueError('静态实体材质启用状态与工程不一致')
        if exp_mat is not None:
            if fill_mat != exp_mat[0] or bool(mat_override) != exp_mat[1]:
                raise ValueError('静态实体材质与工程不一致')
        exp_fin = normalize_finish_spec(wanted)
        if bool(fin_enabled) != (exp_fin is not None):
            raise ValueError('静态实体质感启用状态与工程不一致')
        if exp_fin is not None:
            if (abs(metallic - exp_fin[0]) > .00002 or abs(smoothness - exp_fin[1]) > .00002 or
                    fin_mode != exp_fin[2] or bool(fin_override) != exp_fin[3]):
                raise ValueError('静态实体质感与工程不一致')

    return dict(
        customColor=bool(enabled),
        color=rgb if enabled else None,
        opacity=opacity if enabled else None,
        colorMode=COLOR_MODE_NAMES[color_mode] if enabled else None,
        colorOverrideDecorations=bool(color_override) if enabled else False,
        customMaterial=bool(mat_enabled),
        fillMaterial=fill_mat if mat_enabled else None,
        materialOverrideDecorations=bool(mat_override) if mat_enabled else False,
        customFinish=bool(fin_enabled),
        metallic=metallic if fin_enabled else None,
        smoothness=smoothness if fin_enabled else None,
        finishMode=FINISH_MODE_NAMES[fin_mode] if fin_enabled else None,
        finishOverrideDecorations=bool(fin_override) if fin_enabled else False,
    )


def _decode_transform_vectors(transform):
    decoded = {}
    for number, key in enumerate(('position', 'rotation', 'scale'), 1):
        vector = _nested(transform, number)
        decoded[key] = [struct.unpack('<f', _single(vector, k, 5, bytes(4)))[0]
                        for k in (1, 2, 3)]
        if any(not math.isfinite(value) for value in decoded[key]):
            raise ValueError('静态实体变换含非有限数值')
    if min(decoded['scale']) <= 0:
        raise ValueError('静态实体缩放必须为正')
    return decoded


def _check_affine_match(decoded, wanted, tid, expected_editor):
    actual = native_affine(decoded)
    if expected_editor:
        actual_m, actual_p = reflected_affine(actual, tid)
        wanted_m, wanted_p = affine(wanted)
    else:
        actual_m, actual_p = actual
        wanted_m, wanted_p = native_affine(wanted)
    actual_values = actual_p + sum(actual_m, [])
    wanted_values = wanted_p + sum(wanted_m, [])
    max_err = 0.0
    for actual_v, target_v in zip(actual_values, wanted_values):
        error = abs(actual_v - target_v)
        max_err = max(max_err, error)
        if error > max(.0002, abs(target_v) * .000002):
            raise ValueError('静态实体世界变换或坐标转换回读不一致')
    return max_err


def check_static_gia(blob, expected_editor=None, *, expected_native=None):
    """Decode static entities (and any entity-attached decorations) and verify fields/TRS."""
    if expected_editor is not None and expected_native is not None:
        raise ValueError('只能指定一种坐标系用于校验')
    expected = expected_editor if expected_editor is not None else expected_native
    collection = _container(blob)
    if any(number in (1, 2) and wire != 2 for number, wire, value in collection):
        raise ValueError('GIA 实体列表 wire type 错误')
    assets = [_decode(value) for number, wire, value in collection if number == 1]
    raw_decs = [_decode(value) for number, wire, value in collection if number == 2]
    if not assets:
        raise ValueError('不能导出空场景')
    if expected is not None and len(assets) != len(expected):
        raise ValueError('静态实体数量与工程不一致')
    if expected is not None and not any(item.get('decorations') for item in expected) and raw_decs:
        raise ValueError('静态场景不能混入资源装饰物')

    dec_map = {}
    for dec_asset in raw_decs:
        if _single(dec_asset, 5, 0) != 28:
            raise ValueError('装饰物资产类型错误')
        dec_id = _single(_nested(dec_asset, 1), 4, 0)
        if (not isinstance(dec_id, int) or not 0 < dec_id <= 0xffffffff or
                dec_id & DOMAIN_MASK != DECORATION_DOMAIN or
                not dec_id & LOW_MASK or dec_id in dec_map):
            raise ValueError('装饰物编号段错误或重复')
        dec_wrap = _nested(dec_asset, 21)
        dec_core = _nested(dec_wrap, 1)
        if _single(dec_core, 1, 0) != dec_id:
            raise ValueError('装饰物元数据与核心编号不一致')
        dec_tid = _single(dec_core, 2, 0)
        if not isinstance(dec_tid, int) or not 0 < dec_tid <= 0xffffffff:
            raise ValueError('装饰物模板编号无效')
        owner = _single(_slot(dec_core, 4, 40, 50), 502, 0)
        dec_name_raw = _single(dec_asset, 3, 2)
        if not dec_name_raw or _single(_slot(dec_core, 4, 1, 11), 1, 2) != dec_name_raw:
            raise ValueError('装饰物名称不一致或为空')
        try:
            dec_name = dec_name_raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('装饰物名称编码无效') from exc
        dec_collider = _slot(dec_core, 5, 5, 15)
        dec_collision, dec_climb = [_single(dec_collider, key, 0, 0) for key in (1, 2)]
        if dec_collision not in (0, 1) or dec_climb not in (0, 1):
            raise ValueError('装饰物碰撞或攀爬标记错误')
        dec_trs = _decode_transform_vectors(_slot(dec_core, 5, 1, 11))
        dec_display = _slot(dec_core, 5, 22, 32)
        dec_map[dec_id] = dict(
            id=dec_id, owner=owner, templateId=dec_tid, name=dec_name,
            collision=bool(dec_collision), climb=bool(dec_climb),
            trs=dec_trs, display_fields=dec_display,
        )

    ids = set()
    claimed_decs = set()
    records = []
    max_error = 0.0
    for index, asset in enumerate(assets):
        if _single(asset, 5, 0) != 3:
            raise ValueError('静态实体类型错误或含父子依赖')
        deps = [_single(_decode(v), 4, 0) for n, t, v in asset if n == 2 and t == 2]
        if any(n == 2 and t != 2 for n, t, v in asset):
            raise ValueError('静态实体父子依赖格式错误')
        ident = _single(_nested(asset, 1), 4, 0)
        if (not isinstance(ident, int) or not 0 < ident <= 0xffffffff or
                ident & DOMAIN_MASK != ENTITY_DOMAIN or
                not ident & LOW_MASK or ident in ids):
            raise ValueError('静态实体编号段错误或重复')
        ids.add(ident)
        entity = _nested(asset, 12)
        core = _nested(entity, 1)
        reference = _nested(core, 2)
        tid = _single(entity, 4, 0)
        if not isinstance(tid, int) or not 0 < tid <= 0xffffffff:
            raise ValueError('静态实体模板编号无效')
        if _single(core, 1, 0) != ident:
            raise ValueError('静态实体元数据与核心编号不一致')
        # Three model-ID references and the observed companion flag.
        if (_single(reference, 1, 0), _single(core, 8, 0)) != (tid, tid):
            raise ValueError('静态实体模板编号引用不一致')
        if _single(reference, 2, 0) != 1:
            raise ValueError('静态实体模板 companion flag 错误')
        naming = _slot(core, 5, 1, 11)
        if _single(naming, 2, 0) != 1:
            raise ValueError('场景实体未设为静态')
        name = _single(asset, 3, 2)
        if not name or _single(naming, 1, 2) != name:
            raise ValueError('静态实体名称不一致或为空')
        try:
            name = name.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('静态实体名称编码无效') from exc
        dec_slot = _slot(core, 5, 40, 50)
        packed_decs = _single(dec_slot, 501, 2)
        listed_decs = _decode_packed_varints(packed_decs) if packed_decs else []
        if dec_slot and (not listed_decs or any(n != 501 for n, _, _ in dec_slot)):
            raise ValueError('静态实体装饰物列表字段无效')
        if deps != listed_decs or len(listed_decs) != len(set(listed_decs)):
            raise ValueError('静态实体依赖与装饰物列表不一致')
        if not raw_decs and (deps or listed_decs):
            raise ValueError('静态实体不能包含父级或装饰物列表')
        if _single(_slot(core, 6, 4, 14), 1, 0) != 1:
            raise ValueError('静态实体未开启初始创建')
        collider = _slot(core, 6, 5, 15)
        collision, climb = [_single(collider, key, 0, 0) for key in (1, 2)]
        if collision not in (0, 1) or climb not in (0, 1):
            raise ValueError('静态实体碰撞或攀爬标记错误')
        vis_slot = _slot(core, 6, 8, 18)
        model_visible = _single(vis_slot, 1, 0, 0)
        if model_visible not in (0, 1):
            raise ValueError('静态实体模型可见性标记错误')
        wanted = expected[index] if expected is not None else None
        display_rec = _check_model_display(_slot(core, 6, 22, 32), wanted)
        if _slot(core, 6, 12, 22) != [(501, 0, 1)]:
            raise ValueError('静态实体未关闭范围外运行')
        if _slot(core, 6, 20, 30):
            raise ValueError('静态实体范围外显示不是默认值')
        transform = _slot(core, 6, 1, 11)
        if _single(transform, 501, 0) != 0xffffffff:
            raise ValueError('静态实体变换标记错误')
        decoded = _decode_transform_vectors(transform)
        if wanted is not None:
            if tid != wanted['template_id']:
                raise ValueError('静态实体模板与工程不一致')
            if (bool(collision), bool(climb)) != (bool(wanted.get('collision', True)),
                                                  bool(wanted.get('climb', False))):
                raise ValueError('静态实体碰撞或攀爬与工程不一致')
            if bool(model_visible) != bool(wanted.get('model_visible', True)):
                raise ValueError('静态实体模型可见性与工程不一致')
            max_error = max(max_error, _check_affine_match(decoded, wanted, tid, expected_editor is not None))

        wanted_decs = (wanted.get('decorations') or []) if wanted is not None else None
        if wanted_decs is not None and len(listed_decs) != len(wanted_decs):
            raise ValueError('静态实体装饰物数量与工程不一致')
        dec_records = []
        for d_idx, did in enumerate(listed_decs):
            if did not in dec_map or dec_map[did]['owner'] != ident or did in claimed_decs:
                raise ValueError('静态实体装饰物父子连接错误')
            claimed_decs.add(did)
            dec = dec_map[did]
            w_dec = wanted_decs[d_idx] if wanted_decs is not None else None
            dec_disp = _check_model_display(dec['display_fields'], w_dec)
            if w_dec is not None:
                if dec['templateId'] != w_dec['template_id']:
                    raise ValueError('装饰物模板与工程不一致')
                if (dec['collision'], dec['climb']) != (bool(w_dec.get('collision', True)),
                                                        bool(w_dec.get('climb', False))):
                    raise ValueError('装饰物碰撞或攀爬与工程不一致')
                max_error = max(max_error, _check_affine_match(dec['trs'], w_dec, dec['templateId'], expected_editor is not None))
            dec_records.append(dict(
                decorationId=did, templateId=dec['templateId'], name=dec['name'],
                collision=dec['collision'], climb=dec['climb'], **dec_disp, **dec['trs'],
            ))

        records.append(dict(index=index + 1, entityId=ident, templateId=tid,
                            name=name, static=True, initialCreation=True,
                            collision=bool(collision), climb=bool(climb),
                            modelVisible=bool(model_visible),
                            **display_rec, outOfRangeRun=False, outOfRangeDisplay=0,
                            decorations=dec_records, **decoded))
    if claimed_decs != set(dec_map):
        raise ValueError('存在未挂接到静态实体的孤立装饰物')
    parent_count = sum(1 for r in records if r['decorations'])
    return dict(fileStructure='passed', independentDecoder=True,
                nativeIdDomains='passed', parentChildLinks='passed',
                worldTransforms='passed' if expected is not None else 'not_checked',
                expectedCoordinateSpace=('editor' if expected_editor is not None else
                                         'native' if expected_native is not None else 'not_checked'),
                coordinateConversion='passed' if expected_editor is not None else 'not_checked',
                nativeTemplateReferences='passed', staticAndInitialCreation='passed',
                collisionAndColor='passed', rangeDefaults='passed',
                maxTransformError=max_error, parents=parent_count,
                components=len(records) + len(dec_map),
                entities=len(records), staticEntities=len(records),
                decorationCount=len(dec_map), decorations=len(dec_map),
                nativeEditorValidation='pending', measuredLoadReduction='pending',
                records=records)


def build_static_gia(objects_native, output_path, name, entity_id_start, *, decoration_id_start=None):
    """Write native-space world TRS as independent static entities (with optional entity-attached decorations)."""
    if not isinstance(objects_native, list) or not objects_native:
        raise ValueError('静态实体导出需要非空物件列表')
    count = len(objects_native)
    total_decs = sum(len(obj.get('decorations') or ()) for obj in objects_native)
    if (isinstance(entity_id_start, bool) or not isinstance(entity_id_start, int) or
            not 0 < entity_id_start <= 0xffffffff or
            entity_id_start + count - 1 > 0xffffffff or
            entity_id_start & DOMAIN_MASK != ENTITY_DOMAIN or
            not entity_id_start & LOW_MASK or
            (entity_id_start + count - 1) & DOMAIN_MASK != ENTITY_DOMAIN):
        raise ValueError('静态实体起始编号段无效或数量超出编号段')
    if total_decs:
        if decoration_id_start is None:
            decoration_id_start = DECORATION_DOMAIN + 1
        if (isinstance(decoration_id_start, bool) or not isinstance(decoration_id_start, int) or
                not 0 < decoration_id_start <= 0xffffffff or
                decoration_id_start + total_decs - 1 > 0xffffffff or
                decoration_id_start & DOMAIN_MASK != DECORATION_DOMAIN or
                not decoration_id_start & LOW_MASK or
                (decoration_id_start + total_decs - 1) & DOMAIN_MASK != DECORATION_DOMAIN):
            raise ValueError('装饰物起始编号段无效或数量超出编号段')

    def check_item(item, label='静态实体'):
        tid = item.get('template_id')
        if isinstance(tid, bool) or not isinstance(tid, int) or not 0 < tid <= 0xffffffff:
            raise ValueError(f'{label}需要有效原生模板编号')
        for key in ('position', 'rotation', 'scale'):
            vector = item.get(key)
            if (not isinstance(vector, (tuple, list)) or len(vector) != 3 or
                    any(isinstance(v, bool) or not isinstance(v, (int, float)) or
                        not math.isfinite(v) for v in vector)):
                raise ValueError(f'{label} {key} 必须为有限数值三元组')
            if key == 'scale' and min(vector) <= 0:
                raise ValueError(f'{label}缩放必须为正')
        normalize_color_spec(item)
        normalize_material_spec(item)
        normalize_finish_spec(item)

    for obj in objects_native:
        check_item(obj)
        for dec in (obj.get('decorations') or ()):
            check_item(dec, '装饰物')

    template_blob = TEMPLATE.read_bytes()
    if hashlib.sha256(template_blob).hexdigest() != TEMPLATE_SHA256:
        raise ValueError('普通实体模板 SHA256 与固定来源不一致')
    _container(template_blob)
    collection = w.parse_fields(template_blob[20:-4])
    templates = {}
    for field in collection:
        if field.number == 1 and field.wire_type == 2:
            asset = w.parse_fields(field.value)
            tid = w.first_varint(_message(asset, 12), 4)
            templates.setdefault(tid, asset)
    if 10009001 not in templates:
        raise ValueError('普通实体模板缺少通用长方体样板')

    dec_template = None
    if total_decs:
        dec_blob = DECORATION_TEMPLATE.read_bytes()
        _container(dec_blob)
        for field in w.parse_fields(dec_blob[20:-4]):
            if field.number == 2 and field.wire_type == 2:
                dec_template = w.parse_fields(field.value)
                break
        if dec_template is None:
            raise ValueError('装饰物模板缺少样板条目')

    assets = []
    dec_assets = []
    next_dec_id = decoration_id_start or (DECORATION_DOMAIN + 1)
    for index, obj in enumerate(objects_native):
        template = templates.get(obj['template_id'], templates[10009001])
        entity_id = entity_id_start + index
        raw_name = str(obj.get('name') or '').strip()
        entity_name = static_entity_label(raw_name or f'物件 {index + 1:04d}', name)
        dec_ids = []
        for d_idx, dec in enumerate(obj.get('decorations') or ()):
            did = next_dec_id
            next_dec_id += 1
            dec_ids.append(did)
            raw_dec_name = str(dec.get('name') or '').strip()
            dec_name = (raw_dec_name or f'装饰物_{d_idx + 1}')[:180]
            dec_assets.append(w.len_field(2, _create_decoration_asset(
                dec_template, dec, did, entity_id, dec_name)))
        assets.append(w.len_field(1, _create_asset(
            template, obj, entity_id, entity_name, decoration_ids=dec_ids or None)))
    output_path = Path(output_path)
    rest = [field for field in collection if field.number not in (1, 2, 3)]
    rest.append(w.len_field(3, ('generated\\' + output_path.name).encode('utf-8')))
    payload = w.rebuild_message(assets + dec_assets + rest)
    blob = struct.pack('>5I', len(payload) + 20, 1, 0x326, 3, len(payload)) + payload + template_blob[-4:]
    checks = check_static_gia(blob, expected_native=objects_native)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(blob)
    check_static_gia(output_path.read_bytes(), expected_native=objects_native)
    return dict(output=str(output_path), asset_count=count + total_decs, entity_count=count,
                decoration_count=total_decs, parent_count=checks['parents'], records=checks['records'],
                checks=checks, file_size=len(blob), sha256=hashlib.sha256(blob).hexdigest(),
                sourceCommit=SOURCE_COMMIT, templateSha256=TEMPLATE_SHA256,
                templateDefaults='matching_primitive_or_generic_ordinary_entity_unknown_fields_preserved',
                nativeEditorValidation='pending', measuredLoadReduction='pending')
