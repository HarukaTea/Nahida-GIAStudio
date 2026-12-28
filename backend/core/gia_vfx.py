"""GIA export & native Effect Component calibration for Miliastra VFX."""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .static_gia import ENTITY_DOMAIN, build_static_gia, _container
from .workspace import bundle_root

ROOT = bundle_root()
if str(ROOT / 'vendor' / 'miliastra_tools') not in sys.path:
    sys.path.insert(0, str(ROOT / 'vendor' / 'miliastra_tools'))
from miliastra_core.protobuf import wire as w

# Invisible / minimal cube primitive used as anchor entity when exporting VFX placements
ANCHOR_TEMPLATE_ID = 10009001


def _safe_filename(name: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', '_', (name or 'MiliastraVFX').strip())
    return (clean[:64] or 'MiliastraVFX').strip('._ ') or 'MiliastraVFX'


def _calibration_path(data_dir: Path) -> Path:
    return Path(data_dir) / 'vfx_gia_calibration.json'


def gia_vfx_status(data_dir: Path) -> dict:
    p = _calibration_path(data_dir)
    if p.is_file():
        try:
            d = json.loads(p.read_text('utf-8'))
            return {
                'calibrated': True,
                'componentField': d.get('componentField'),
                'componentKind': d.get('componentKind'),
                'effectIdPath': d.get('effectIdPath'),
                'sampleEffectId': d.get('sampleEffectId'),
                'calibratedAt': d.get('calibratedAt'),
            }
        except Exception:
            pass
    return {
        'calibrated': False,
        'mode': 'anchor_manifest',
        'hint': '当前使用已验证的静态锚点实体 + 特效清单模式导出 GIA；拖入任意一份由千星编辑器导出的单特效 .gia 样本即可自动校准原生特效组件字段。',
    }


def _find_varint_paths(fields, target_val: int, prefix=()):
    hits = []
    for idx, f in enumerate(fields):
        path = prefix + ((f.number, idx),)
        if f.wire_type == 0 and f.value == target_val:
            hits.append(path)
        elif f.wire_type == 2 and len(f.value) >= 2:
            try:
                sub = w.parse_fields(f.value)
                if sub:
                    hits.extend(_find_varint_paths(sub, target_val, path))
            except Exception:
                pass
    return hits


def _replace_varint_at_path(fields, path, new_val: int):
    fnum, idx = path[0]
    if idx >= len(fields) or fields[idx].number != fnum:
        raise ValueError('GIA 校准路径不匹配')
    if len(path) == 1:
        fields[idx] = w.varint_field(fnum, new_val)
        return
    sub = w.parse_fields(fields[idx].value)
    _replace_varint_at_path(sub, path[1:], new_val)
    fields[idx] = fields[idx].with_value(w.rebuild_message(sub))


def calibrate_vfx_template(data_dir: Path, gia_bytes: bytes, known_effect_id: int) -> dict:
    """Inspect a user-exported Miliastra .gia sample containing `known_effect_id` and extract its Effect Component slot."""
    if not isinstance(known_effect_id, int) or known_effect_id <= 0:
        raise ValueError('请提供有效的已知特效 ID（正整数）')
    _container(gia_bytes)
    collection = w.parse_fields(gia_bytes[20:-4])
    assets = [w.parse_fields(f.value) for f in collection if f.number == 1 and f.wire_type == 2]
    if not assets:
        raise ValueError('样本 .gia 中未找到实体资产')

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
            kind = w.first_varint(comp_sub, 1)
            hits = _find_varint_paths(comp_sub, known_effect_id)
            if hits:
                cal = {
                    'schema': 'genshin-vfx-gia-cal/1',
                    'calibratedAt': datetime.now(timezone.utc).isoformat(),
                    'sampleEffectId': known_effect_id,
                    'componentField': comp_field.number,
                    'componentKind': kind,
                    'effectIdPath': [[n, i] for (n, i) in hits[0]],
                    'componentHex': comp_field.value.hex(),
                }
                p = _calibration_path(data_dir)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(cal, ensure_ascii=False, indent=2), 'utf-8')
                return gia_vfx_status(data_dir)

    raise ValueError(f'在样本 .gia 的实体组件中未找到特效 ID {known_effect_id}，请确认该实体已挂接该特效后再导出。')


def _inject_calibrated_effects(gia_path: Path, items: list[dict], cal: dict) -> None:
    blob = gia_path.read_bytes()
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
        eff_id = int(items[asset_idx]['id'])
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

    payload = w.rebuild_message(collection)
    new_blob = struct.pack('>5I', len(payload) + 20, 1, 0x326, 3, len(payload)) + payload + blob[-4:]
    gia_path.write_bytes(new_blob)


def export_vfx_gia(
    data_dir: Path,
    exports_dir: Path,
    items: list[dict],
    package_name: str = 'MiliastraVFX',
    show_marker: bool = False,
) -> dict:
    if not items:
        raise ValueError('导出列表为空，请先选择至少一个千星特效')

    exports_dir = Path(exports_dir).resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)
    safe_base = _safe_filename(package_name)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    gia_name = f'{safe_base}_{stamp}.gia'
    zip_name = f'{safe_base}_{stamp}.zip'
    gia_path = exports_dir / gia_name
    zip_path = exports_dir / zip_name

    objects_native = []
    manifest_items = []
    for idx, it in enumerate(items):
        eff_id = int(it.get('id') or 0)
        eff_name = str(it.get('effectName') or f'Effect_{eff_id}')
        label = str(it.get('name') or eff_name)
        pos = [float(v) for v in (it.get('position') or [0.0, 0.0, 0.0])[:3]]
        rot = [float(v) for v in (it.get('rotation') or [0.0, 0.0, 0.0])[:3]]
        scl = [max(0.01, float(v)) for v in (it.get('scale') or [1.0, 1.0, 1.0])[:3]]

        entity_name = f'VFX_{eff_id}_{label}'[:120]
        objects_native.append({
            'template_id': ANCHOR_TEMPLATE_ID,
            'name': entity_name,
            'position': pos,
            'rotation': rot,
            'scale': scl if show_marker else [0.2, 0.2, 0.2],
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

    cal_file = _calibration_path(data_dir)
    native_injected = False
    if cal_file.is_file():
        try:
            cal = json.loads(cal_file.read_text('utf-8'))
            _inject_calibrated_effects(gia_path, items, cal)
            native_injected = True
        except Exception:
            native_injected = False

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
        'giaUrl': f'/download/{gia_name}',
        'zipUrl': f'/download/{zip_name}',
        'fileSize': len(raw_bytes),
        'sha256': hashlib.sha256(raw_bytes).hexdigest(),
        'count': len(manifest_items),
        'nativeEffectComponentInjected': native_injected,
        'entityCount': result['entity_count'],
    }
