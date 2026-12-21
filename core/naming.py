"""Scene filenames and native entity labels for GIA exports."""
import re


def export_label(scene_name):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(scene_name).strip()).rstrip(' .')
    if re.match(r'^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|$)', title, re.I):
        return '_' + title
    return title or '未命名场景'


def static_entity_label(name, export_name=''):
    title = str(name or '').strip()
    return (title or '物件')[:220]
