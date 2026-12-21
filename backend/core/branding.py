"""Public studio identity and settings shared by the server and clients."""
import os
from pathlib import Path

TOOL = 'NahidaGIAStudio'
DISPLAY_NAME = TOOL
_engine = Path(__file__).resolve().parents[1]
_version_file = _engine / 'web' / 'version.txt'
if not _version_file.is_file() and (_engine.parent / 'web' / 'version.txt').is_file():
    _version_file = _engine.parent / 'web' / 'version.txt'
VERSION = _version_file.read_text(encoding='utf-8-sig').strip() if _version_file.is_file() else 'dev'


def environment(suffix, default=None):
    for prefix in ('NAHIDAGIASTUDIO_', 'NAHIDAGIA_'):
        key = prefix + suffix
        if key in os.environ:
            return os.environ[key]
    return default
