"""Public studio identity and settings shared by the server and clients."""
import os

TOOL = 'NahidaGIAStudio'
DISPLAY_NAME = TOOL
VERSION = '0.4.0'


def environment(suffix, default=None):
    for prefix in ('NAHIDAGIASTUDIO_', 'NAHIDAGIA_'):
        key = prefix + suffix
        if key in os.environ:
            return os.environ[key]
    return default
