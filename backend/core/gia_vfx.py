"""GIA export & native Effect Component calibration for Miliastra VFX."""
from __future__ import annotations

import hashlib
import json
import secrets
import struct
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .naming import export_label
from .static_gia import ENTITY_DOMAIN, build_static_gia, check_static_gia, _container
from .i18n import tr
from .vfx_library import effect_id, normalize_vfx_item
from .workspace import bundle_root

ROOT = bundle_root()
if str(ROOT / 'vendor' / 'miliastra_tools') not in sys.path:
    sys.path.insert(0, str(ROOT / 'vendor' / 'miliastra_tools'))
from miliastra_core.protobuf import wire as w

# Invisible / minimal cube primitive used as anchor entity when exporting VFX placements
ANCHOR_TEMPLATE_ID = 10009001
# Slots written and checked by static_gia. Never replace an anchor's name,
# transform, visibility, collision, appearance, links or static flags.
ANCHOR_SLOTS = {(5, 1), (5, 40), (6, 1), (6, 4), (6, 5), (6, 8), (6, 12), (6, 20), (6, 22)}


def _safe_filename(name: str) -> str:
    return export_label((name or '')[:64].strip('._ ') or 'MiliastraVFX')


def _calibration_path(data_dir: Path) -> Path:
    return Path(data_dir) / 'vfx_gia_calibration.json'


def _read_calibration(data_dir: Path) -> dict | None:
    p = _calibration_path(data_dir)
    try:
        d = json.loads(p.read_text('utf-8'))
        if not isinstance(d, dict) or d.get('schema') != 'genshin-vfx-gia-cal/1':
            return None
        effect_id = d['sampleEffectId']
        if type(effect_id) is not int or effect_id <= 0:
            return None
        fields = w.parse_fields(bytes.fromhex(d['componentHex']))
        hits = _effect_paths(d['componentField'], fields, effect_id)
        if (len(hits) == 1 and w.first_varint(fields, 1) == d['componentKind']
                and d['effectIdPath'] == [list(step) for step in hits[0]]):
            return d
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def gia_vfx_status(data_dir: Path) -> dict:
    cal = _read_calibration(data_dir)
    if cal:
        return {
            'calibrated': True,
            'componentField': cal['componentField'],
            'componentKind': cal['componentKind'],
            'effectIdPath': cal['effectIdPath'],
            'sampleEffectId': cal['sampleEffectId'],
            'calibratedAt': cal.get('calibratedAt'),
        }
    return {
        'calibrated': False,
        'mode': 'anchor_manifest',
        'hint': (
            tr('原有校准数据无效，请重新选择单特效 .gia 样本。', 'Existing calibration data is invalid. Select a single-effect .gia sample again.')
            if _calibration_path(data_dir).exists()
            else tr(
                '当前仅导出静态锚点和特效清单。请选择单特效 .gia 样本校准原生特效组件。',
                'Currently exporting static anchors and a VFX manifest. Select a single-effect .gia sample to calibrate native VFX components.',
            )
        ),
    }


def _find_varint_paths(fields, target_val: int, prefix=()):
    hits = []
    for idx, f in enumerate(fields):
        path = prefix + ((f.number, idx),)
        # A component's top-level varint is its kind, not the effect ID.
        if prefix and f.wire_type == 0 and f.value == target_val:
            hits.append(path)
        elif f.wire_type == 2 and len(f.value) >= 2:
            try:
                sub = w.parse_fields(f.value)
                if sub:
                    hits.extend(_find_varint_paths(sub, target_val, path))
            except w.WireError:
                pass
    return hits


def _effect_paths(field, fields, effect_id):
    kind = w.first_varint(fields, 1)
    if field not in (5, 6) or not kind or (field, kind) in ANCHOR_SLOTS:
        return []
    return _find_varint_paths(fields, effect_id)


def _replace_varint_at_path(fields, path, new_val: int):
    fnum, idx = path[0]
    if idx >= len(fields) or fields[idx].number != fnum:
        raise ValueError(tr('GIA 校准路径不匹配', 'GIA calibration path mismatch'))
    if len(path) == 1:
        fields[idx] = w.varint_field(fnum, new_val)
        return
    sub = w.parse_fields(fields[idx].value)
    _replace_varint_at_path(sub, path[1:], new_val)
    fields[idx] = fields[idx].with_value(w.rebuild_message(sub))


def calibrate_vfx_template(data_dir: Path, gia_bytes: bytes, known_effect_id: int) -> dict:
    """Inspect a user-exported Miliastra .gia sample containing `known_effect_id` and extract its Effect Component slot."""
    known_effect_id = effect_id(known_effect_id)
    _container(gia_bytes)
    collection = w.parse_fields(gia_bytes[20:-4])
    assets = [w.parse_fields(f.value) for f in collection if f.number == 1 and f.wire_type == 2]
    if not assets:
        raise ValueError(tr('样本 .gia 中未找到实体资产', 'No entity asset found in sample .gia'))

    candidates = []
    for asset in assets:
        ent_raw = w.first_bytes(asset, 12)
        if not ent_raw:
            continue
        ent = w.parse_fields(ent_raw)
        core_raw = w.first_bytes(ent, 1)
        if not core_raw:
            continue
        core = w.parse_fields(core_raw)
        for comp_field in core:
            if comp_field.number not in (5, 6) or comp_field.wire_type != 2:
                continue
            comp_sub = w.parse_fields(comp_field.value)
            for path in _effect_paths(comp_field.number, comp_sub, known_effect_id):
                if candidates:
                    raise ValueError(tr('样本中有多个匹配字段，无法确定特效 ID。请换用仅挂接一个特效的样本。', 'Multiple matching fields found in sample; use a sample with only one effect attached.'))
                candidates.append((comp_field, w.first_varint(comp_sub, 1), path))

    if not candidates:
        raise ValueError(tr(
            f'在样本 .gia 的实体组件中未找到特效 ID {known_effect_id}，请确认该实体已挂接该特效后再导出。',
            f'Effect ID {known_effect_id} was not found in any entity component in the sample .gia.',
        ))
    field, kind, path = candidates[0]
    cal = {
        'schema': 'genshin-vfx-gia-cal/1',
        'calibratedAt': datetime.now(timezone.utc).isoformat(),
        'sampleEffectId': known_effect_id,
        'componentField': field.number,
        'componentKind': kind,
        'effectIdPath': path,
        'componentHex': field.value.hex(),
    }
    p = _calibration_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=p.parent) as stage:
        tmp = Path(stage) / p.name
        tmp.write_text(json.dumps(cal, ensure_ascii=False, indent=2), 'utf-8')
        tmp.replace(p)
    return gia_vfx_status(data_dir)


def _inject_calibrated_effects(blob: bytes, items: list[dict], cal: dict) -> bytes:
    _container(blob)
    collection = w.parse_fields(blob[20:-4])
    comp_field_num = int(cal['componentField'])
    comp_kind = cal.get('componentKind')
    path = [(int(n), int(i)) for n, i in cal['effectIdPath']]
    base_comp_bytes = bytes.fromhex(cal['componentHex'])

    asset_idx = 0
    for idx, field in enumerate(collection):
        if field.number != 1 or field.wire_type != 2:
            continue
        if asset_idx >= len(items):
            break
        eff_id = items[asset_idx]['effectId']
        asset = w.parse_fields(field.value)
        ent = w.parse_fields(w.first_bytes(asset, 12))
        core = w.parse_fields(w.first_bytes(ent, 1))

        comp_sub = w.parse_fields(base_comp_bytes)
        _replace_varint_at_path(comp_sub, path, eff_id)
        patched_comp = w.len_field(comp_field_num, w.rebuild_message(comp_sub))

        replaced = False
        for ci, cf in enumerate(core):
            if cf.number == comp_field_num and cf.wire_type == 2:
                if w.first_varint(w.parse_fields(cf.value), 1) == comp_kind:
                    core[ci] = patched_comp
                    replaced = True
                    break
        if not replaced:
            core.append(patched_comp)

        w.set_bytes(ent, 1, w.rebuild_message(core))
        w.set_bytes(asset, 12, w.rebuild_message(ent))
        collection[idx] = field.with_value(w.rebuild_message(asset))
        asset_idx += 1

    if asset_idx != len(items):
        raise ValueError('特效数量与锚点数量不一致')
    payload = w.rebuild_message(collection)
    return struct.pack('>5I', len(payload) + 20, 1, 0x326, 3, len(payload)) + payload + blob[-4:]


def export_vfx_gia(
    data_dir: Path,
    exports_dir: Path,
    items: list[dict],
    package_name: str = 'MiliastraVFX',
    show_marker: bool = False,
) -> dict:
    if not isinstance(items, list) or not items:
        raise ValueError('导出列表为空，请先选择至少一个千星特效')

    exports_dir = Path(exports_dir).resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)
    safe_base = _safe_filename(package_name)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + secrets.token_hex(4)
    gia_name = f'{safe_base}_{stamp}.gia'
    zip_name = f'{safe_base}_{stamp}.zip'
    gia_path = exports_dir / gia_name
    zip_path = exports_dir / zip_name

    objects_native = []
    manifest_items = []
    for idx, item in enumerate(items):
        it = normalize_vfx_item(item)
        eff_id, eff_name, label = it['id'], it['effectName'], it['name']
        pos, rot, scl = it['position'], it['rotation'], it['scale']

        entity_name = f'VFX_{eff_id}_{label}'[:120]
        objects_native.append({
            'template_id': ANCHOR_TEMPLATE_ID,
            'name': entity_name,
            'position': pos,
            'rotation': rot,
            'scale': scl,
            'collision': False,
            'climb': False,
            'model_visible': bool(show_marker),
        })
        manifest_items.append({
            'index': idx + 1,
            'entityName': entity_name,
            'effectId': eff_id,
            'effectName': eff_name,
            'name': label,
            'position': pos,
            'rotation': rot,
            'scale': scl,
        })

    result = build_static_gia(
        objects_native,
        gia_path,
        name=safe_base,
        entity_id_start=ENTITY_DOMAIN + 1,
    )

    cal = _read_calibration(data_dir)
    native_injected = cal is not None
    if cal:
        patched = _inject_calibrated_effects(gia_path.read_bytes(), manifest_items, cal)
        check_static_gia(patched, expected_native=objects_native)
        gia_path.write_bytes(patched)

    manifest = {
        'schema': 'genshin-vfx-gia-export/1',
        'exportedAt': datetime.now(timezone.utc).isoformat(),
        'giaFile': gia_name,
        'nativeEffectComponentInjected': native_injected,
        'count': len(manifest_items),
        'items': manifest_items,
    }
    id_lines = [
        f"# NahidaGIAStudio Miliastra VFX 导出清单 ({gia_name})",
        f"# 原生特效组件注入: {'是' if native_injected else '否（静态锚点模式，拖入样本 .gia 可自动校准）'}",
        "",
    ]
    for m in manifest_items:
        id_lines.append(f"{m['index']:02d}. ID={m['effectId']} | {m['name']} | {m['effectName']} | pos={m['position']}")

    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(gia_path, arcname=gia_name)
        zf.writestr('vfx-manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr('miliastra-vfx-ids.txt', '\n'.join(id_lines))

    raw_bytes = gia_path.read_bytes()
    return {
        'ok': True,
        'giaFile': gia_name,
        'zipFile': zip_name,
        'giaUrl': f'/download/{quote(gia_name)}',
        'zipUrl': f'/download/{quote(zip_name)}',
        'fileSize': len(raw_bytes),
        'sha256': hashlib.sha256(raw_bytes).hexdigest(),
        'count': len(manifest_items),
        'nativeEffectComponentInjected': native_injected,
        'entityCount': result['entity_count'],
    }
