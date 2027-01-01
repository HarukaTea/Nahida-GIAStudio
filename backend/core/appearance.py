"""Shared appearance constants, validation, and export normalization for Miliastra slot 22 (f32).

Verified against Genshin Impact 7.3.0 GIA samples:
  f1  (varint)  : custom color enabled (0/absent=off, 1=on)
  f2  (varint)  : override decoration color (0/absent=off, 1=on)
  f3  (varint)  : ARGB color (0xAARRGGBB)
  f4  (fixed32) : opacity percentage (0.0..100.0)
  f5  (varint)  : RGB color / node-graph color code (0xRRGGBB)
  f6  (varint)  : color blend mode (6700=override, 6701=multiply)
  f7  (varint)  : custom fill material enabled (0/absent=off, 1=on)
  f8  (varint)  : override decoration fill material (0/absent=off, 1=on)
  f9  (varint)  : fill material enum (6710=ice, 6711=petrified/stone, ...)
  f10 (fixed32) : metallic percentage (0.0..100.0; UI 0.00..1.00)
  f11 (fixed32) : smoothness percentage (0.0..100.0; UI 0.00..1.00)
  f12 (varint)  : custom surface finish enabled (0/absent=off, 1=on)
  f13 (varint)  : override decoration surface finish (0/absent=off, 1=on)
  f14 (varint)  : surface finish mode (6720=override, 6721=add)
"""
import math
import re
import struct

COLOR_MODES = {'override': 6700, 'multiply': 6701}
COLOR_MODE_NAMES = {v: k for k, v in COLOR_MODES.items()}

FILL_MATERIALS = {
    6710: '冰材质',
    6711: '石化材质',
}

FINISH_MODES = {'override': 6720, 'add': 6721}
FINISH_MODE_NAMES = {v: k for k, v in FINISH_MODES.items()}

APPEARANCE_KEYS = (
    'color',
    'tint',
    'opacity',
    'colorOverrideDecorations',
    'colorMode',
    'customMaterialEnabled',
    'materialOverrideDecorations',
    'fillMaterial',
    'customFinishEnabled',
    'finishOverrideDecorations',
    'finishMode',
    'metallic',
    'smoothness',
)

APPEARANCE_BOOL_KEYS = (
    'colorOverrideDecorations',
    'customMaterialEnabled',
    'materialOverrideDecorations',
    'customFinishEnabled',
    'finishOverrideDecorations',
)


def _check_percent(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
        raise ValueError(f'{label}须在 0-100 之间')
    return float(value) if isinstance(value, float) else value


def validate_appearance(node, *, is_primitive=False):
    if node.get('color') and (not isinstance(node['color'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', node['color'])):
        raise ValueError('颜色须为 #RRGGBB')
    if node.get('tint') is not None and (not isinstance(node['tint'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', node['tint'])):
        raise ValueError('着色须为 #RRGGBB')
    if node.get('color') and not is_primitive:
        raise ValueError('本工具仅支持原生基元调色，请保留原生模型材质')

    opacity = node.get('opacity', 100)
    if opacity is not None:
        _check_percent(opacity, '不透明度')

    for key in APPEARANCE_BOOL_KEYS:
        if key in node and node[key] is not None and type(node[key]) is not bool:
            raise ValueError(f'{key} 须为布尔值')

    color_mode = node.get('colorMode')
    if color_mode is not None and (not isinstance(color_mode, str) or color_mode not in COLOR_MODES):
        raise ValueError('颜色叠加模式须为 override 或 multiply')

    fill_mat = node.get('fillMaterial')
    if fill_mat is not None:
        if isinstance(fill_mat, bool) or not isinstance(fill_mat, int) or not 1 <= fill_mat <= 0xffffffff:
            raise ValueError('填充材质编号须为有效正整数')

    finish_mode = node.get('finishMode')
    if finish_mode is not None and (not isinstance(finish_mode, str) or finish_mode not in FINISH_MODES):
        raise ValueError('材质质感生效类型须为 override 或 add')

    if 'metallic' in node and node['metallic'] is not None:
        _check_percent(node['metallic'], '金属度')
    if 'smoothness' in node and node['smoothness'] is not None:
        _check_percent(node['smoothness'], '平滑度')


def export_appearance_fields(node):
    """Build normalized export dict fields for GIA encoding from a validated scene/decoration node."""
    opacity = 100 if node.get('opacity') is None else node['opacity']
    color_enabled = bool(node.get('color') or node.get('tint') or opacity != 100)
    out = dict(custom_color_enabled=color_enabled)
    if color_enabled:
        hex_color = node.get('color') or node.get('tint') or '#ffffff'
        out['color'] = {
            'rgb': [int(hex_color[j:j + 2], 16) for j in (1, 3, 5)],
            'opacity': opacity,
        }
        if node.get('colorOverrideDecorations'):
            out['color_override_decorations'] = True
        color_mode = node.get('colorMode') or 'override'
        if color_mode != 'override':
            out['color_mode'] = color_mode

    if node.get('customMaterialEnabled'):
        out['custom_material_enabled'] = True
        if node.get('materialOverrideDecorations'):
            out['material_override_decorations'] = True
        out['fill_material'] = int(node.get('fillMaterial') or 6710)

    if node.get('customFinishEnabled'):
        out['custom_finish_enabled'] = True
        if node.get('finishOverrideDecorations'):
            out['finish_override_decorations'] = True
        out['metallic'] = float(0 if node.get('metallic') is None else node['metallic'])
        out['smoothness'] = float(0 if node.get('smoothness') is None else node['smoothness'])
        out['finish_mode'] = node.get('finishMode') or 'override'

    return out


def normalize_color_spec(obj):
    if not obj.get('custom_color_enabled', False):
        return None
    color = obj.get('color', {})
    rgb = color.get('rgb')
    if (not isinstance(rgb, (tuple, list)) or len(rgb) != 3 or
            any(isinstance(value, bool) or not isinstance(value, int) or
                not 0 <= value <= 255 for value in rgb)):
        raise ValueError('实体自定义颜色必须是 0..255 的 RGB 三元组')
    opacity = float(color.get('opacity', color.get('alpha_percent', 100)))
    if not math.isfinite(opacity) or not 0 <= opacity <= 100:
        raise ValueError('实体不透明度必须是 0..100 的有限数值')
    opacity = struct.unpack('<f', struct.pack('<f', opacity))[0]
    value = (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
    argb = (round(opacity / 100 * 255) << 24) | value
    mode_name = obj.get('color_mode', 'override')
    if mode_name not in COLOR_MODES:
        raise ValueError('实体颜色叠加模式无效')
    override_dec = bool(obj.get('color_override_decorations', False))
    return value, opacity, argb, COLOR_MODES[mode_name], override_dec


def normalize_material_spec(obj):
    if not obj.get('custom_material_enabled', False):
        return None
    fill_mat = obj.get('fill_material', 6710)
    if isinstance(fill_mat, bool) or not isinstance(fill_mat, int) or not 1 <= fill_mat <= 0xffffffff:
        raise ValueError('实体填充材质编号无效')
    override_dec = bool(obj.get('material_override_decorations', False))
    return fill_mat, override_dec


def normalize_finish_spec(obj):
    if not obj.get('custom_finish_enabled', False):
        return None
    metallic = float(obj.get('metallic', 0.0))
    smoothness = float(obj.get('smoothness', 0.0))
    if not math.isfinite(metallic) or not 0 <= metallic <= 100:
        raise ValueError('实体金属度必须是 0..100 的有限数值')
    if not math.isfinite(smoothness) or not 0 <= smoothness <= 100:
        raise ValueError('实体平滑度必须是 0..100 的有限数值')
    metallic = struct.unpack('<f', struct.pack('<f', metallic))[0]
    smoothness = struct.unpack('<f', struct.pack('<f', smoothness))[0]
    mode_name = obj.get('finish_mode', 'override')
    if mode_name not in FINISH_MODES:
        raise ValueError('实体材质质感生效类型无效')
    override_dec = bool(obj.get('finish_override_decorations', False))
    return metallic, smoothness, FINISH_MODES[mode_name], override_dec
