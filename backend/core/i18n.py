"""System-language detection and per-request localization for the Python backend."""
from __future__ import annotations

import contextlib
import ctypes
import locale
import os
import sys
import threading

from .branding import environment

_state = threading.local()


def normalize_lang(value: str | None) -> str | None:
    text = (value or '').strip().lower()
    if not text:
        return None
    if text == 'zh' or text.startswith(('zh-', 'zh_')):
        return 'zh'
    return 'en'


def parse_accept_language(header: str | None) -> str | None:
    if not header:
        return None
    best_lang = None
    best_q = -1.0
    for part in header.split(','):
        part = part.strip()
        if not part:
            continue
        pieces = [p.strip() for p in part.split(';')]
        tag = pieces[0]
        if not tag or tag == '*':
            continue
        q = 1.0
        for param in pieces[1:]:
            if param.startswith('q='):
                try:
                    q = float(param[2:])
                except ValueError:
                    q = 0.0
        if q > best_q:
            best_q = q
            best_lang = tag
    return normalize_lang(best_lang)


def detect_system_lang() -> str:
    override = normalize_lang(environment('LANG'))
    if override:
        return override

    if sys.platform == 'win32':
        try:
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            num = wintypes.DWORD(0)
            size = wintypes.DWORD(0)
            # MUI_LANGUAGE_NAME = 0x8
            if k32.GetUserPreferredUILanguages(0x8, ctypes.byref(num), None, ctypes.byref(size)) and size.value > 0:
                buf = ctypes.create_unicode_buffer(size.value)
                if k32.GetUserPreferredUILanguages(0x8, ctypes.byref(num), buf, ctypes.byref(size)):
                    langs = [s for s in buf[:size.value].split('\x00') if s]
                    if langs:
                        resolved = normalize_lang(langs[0])
                        if resolved:
                            return resolved
        except Exception:
            pass
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # Primary language ID 0x04 = LANG_CHINESE
            return 'zh' if (lang_id & 0x3FF) == 0x04 else 'en'
        except Exception:
            pass

    for env_key in ('LC_ALL', 'LC_MESSAGES', 'LANG'):
        val = os.environ.get(env_key)
        if val and val.upper() not in ('C', 'POSIX'):
            if 'zh' in val.lower() or 'chinese' in val.lower():
                return 'zh'
            return 'en'

    try:
        loc = locale.getlocale()[0] or ''
        if loc:
            low = loc.lower()
            if low.startswith('zh') or 'chinese' in low:
                return 'zh'
            return 'en'
    except Exception:
        pass

    return 'en'


def resolve_request_lang(headers) -> str:
    if headers is not None:
        explicit = normalize_lang(headers.get('X-NahidaGIAStudio-Lang'))
        if explicit:
            return explicit
        accept = parse_accept_language(headers.get('Accept-Language'))
        if accept:
            return accept
    return detect_system_lang()


def current_lang() -> str:
    lang = getattr(_state, 'lang', None)
    if lang in ('zh', 'en'):
        return lang
    return detect_system_lang()


def is_en() -> bool:
    return current_lang() == 'en'


def is_zh() -> bool:
    return current_lang() == 'zh'


@contextlib.contextmanager
def lang_context(lang: str | None):
    prev = getattr(_state, 'lang', None)
    _state.lang = normalize_lang(lang) if lang else None
    try:
        yield
    finally:
        _state.lang = prev


def tr(zh: str, en: str) -> str:
    return en if is_en() else zh
