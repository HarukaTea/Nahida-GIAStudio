"""Starward-inspired active update checker and Windows desktop self-updater.

Python 3.10+, standard library only.
Supports a primary static release manifest (e.g. Rains3 CDN, zero GitHub API
rate limits) with automatic fallback to GitHub Releases API and GitHub Atom
feed, ETag (If-None-Match / 304) caching, auto-check cooldown, multi-mirror
resumable downloads with SHA-256 verification, and atomic self-replacement
preserving user data directories.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .branding import TOOL, VERSION, environment
from .i18n import current_lang, lang_context, tr

DEFAULT_REPO = 'HarukaTea/Nahida-GIAStudio'
DEFAULT_MANIFEST_URL = 'https://haruka.cn-nb1.rains3.com/NahidaGIAStudio/release-manifest.json'
AUTO_CHECK_COOLDOWN_SECONDS = 4 * 3600
MANIFEST_SCHEMA = 'nahidagia-release-manifest/1'
CHUNK = 256 * 1024
USER_AGENT = f'{TOOL}/{VERSION}'
PRESERVED_ROOT_ENTRIES = frozenset({
    'library', 'vfx_library', 'projects', 'exports', '.runtime',
    'config.local.json', 'vfx_state.json', 'vfx_gia_calibration.json',
})
_ATOM_NS = {'atom': 'http://www.w3.org/2005/Atom'}
_HTML_TAG_RE = re.compile(r'<[^>]+>')


def update_source_key(manifest_url: str, repo: str = '') -> str:
    """Scope cached update decisions to the configured source and its fallback."""
    return hashlib.sha256(json.dumps([manifest_url, repo]).encode()).hexdigest()


def parse_version(raw: str | None):
    """Parse NahidaGIAStudio date tags (v261220+abc123) or semver tags (v0.4.0-beta.1).

    Returns (family, tuple_of_ints, is_stable, pre_rank, raw_normalized) or None.
    """
    text = (raw or '').strip()
    if not text or text.lower() == 'dev':
        return None
    # Strip build metadata (+c35967)
    core = text.split('+', 1)[0].strip()
    # Strip leading v / release-
    core = re.sub(r'^(?:release[-_]|v)', '', core, flags=re.IGNORECASE)
    prerelease = ''
    if '-' in core:
        head, tail = core.split('-', 1)
        # Keep trailing 6-digit build date e.g. 7.3.0-261220 as extra numeric segment
        if re.fullmatch(r'\d{6}', tail):
            core = f'{head}.{tail}'
        else:
            core, prerelease = head, tail.lower()

    # Compact 6-digit YYMMDD build version (e.g. 261220 or same-day hotfix 261220.1)
    m_date_rev = re.fullmatch(r'(\d{6})\.(\d+)', core)
    if m_date_rev:
        d6, rev = m_date_rev.group(1), int(m_date_rev.group(2))
        nums = (int(d6[0:2]), int(d6[2:4]), int(d6[4:6]), rev)
        family = 'date'
    elif re.fullmatch(r'\d{6}', core):
        nums = (int(core[0:2]), int(core[2:4]), int(core[4:6]))
        family = 'date'
    elif re.fullmatch(r'\d{8}', core):
        nums = (int(core[2:4]), int(core[4:6]), int(core[6:8]))
        family = 'date'
    else:
        parts = re.findall(r'\d+', core)
        if not parts:
            return None
        nums = tuple(int(p) for p in parts[:4])
        family = 'date' if (len(nums) == 3 and nums[0] >= 24 and 1 <= nums[1] <= 12 and 1 <= nums[2] <= 31) else 'semver'

    is_stable = not bool(prerelease)
    pre_nums = tuple(int(x) for x in re.findall(r'\d+', prerelease))
    pre_rank = (prerelease.split('.')[0] if prerelease else '', pre_nums)
    return (family, nums, is_stable, pre_rank, text)


def is_newer(remote_version: str | None, local_version: str | None) -> bool:
    remote = parse_version(remote_version)
    if remote is None:
        return False
    local = parse_version(local_version)
    if local is None:
        return True  # dev build always sees published releases as newer
    r_fam, r_nums, r_stable, r_pre, _ = remote
    l_fam, l_nums, l_stable, l_pre, _ = local
    max_len = max(len(r_nums), len(l_nums))
    rn = r_nums + (0,) * (max_len - len(r_nums))
    ln = l_nums + (0,) * (max_len - len(l_nums))
    if r_fam == l_fam:
        if rn != ln:
            return rn > ln
        if r_stable != l_stable:
            return r_stable and not l_stable
        return r_pre > l_pre
    # Mixed scheme (e.g., date v261220 vs semver v0.4.0): compare tags only if distinct
    return rn != ln and r_fam == 'date'


def pick_release_asset(assets: list[dict]) -> dict | None:
    if not assets:
        return None
    scored = []
    for asset in assets:
        name = str(asset.get('name') or '')
        low = name.lower()
        url = str(asset.get('browser_download_url') or '')
        if not name or not url:
            continue
        score = 0
        if low == 'net11.0-windows.zip':
            score = 100
        elif 'windows' in low and low.endswith('.zip') and 'full' not in low and 'source' not in low:
            score = 85
        elif 'windows' in low and low.endswith('.zip') and 'source' not in low:
            score = 70
        elif low.endswith('.zip') and 'source' not in low and 'models' not in low:
            score = 50
        elif low.endswith('.exe'):
            score = 40
        else:
            continue
        scored.append((score, asset))
    if not scored:
        return None
    scored.sort(key=lambda item: -item[0])
    return scored[0][1]


def parse_release(raw: dict) -> dict:
    tag = str(raw.get('tag_name') or raw.get('version') or '').strip()
    asset = pick_release_asset(raw.get('assets') or [])
    digest_raw = str((asset or {}).get('digest') or raw.get('sha256') or '').strip()
    sha256 = digest_raw.removeprefix('sha256:').strip().lower() if digest_raw else ''
    if sha256 and not re.fullmatch(r'[0-9a-f]{64}', sha256):
        sha256 = ''
    primary_url = str(raw.get('downloadUrl') or (asset or {}).get('browser_download_url') or '').strip()
    raw_fallbacks = raw.get('fallbackDownloadUrls') or raw.get('mirrorUrls') or []
    fallbacks: list[str] = []
    if isinstance(raw_fallbacks, list):
        for candidate in raw_fallbacks:
            c = str(candidate or '').strip()
            if c and c != primary_url and c not in fallbacks:
                fallbacks.append(c)
    asset_url = str((asset or {}).get('browser_download_url') or '').strip()
    if asset_url and asset_url != primary_url and asset_url not in fallbacks:
        fallbacks.append(asset_url)
    is_pre = raw.get('isPrerelease') if 'isPrerelease' in raw else raw.get('prerelease', False)
    published = raw.get('publishedAt') if 'publishedAt' in raw else raw.get('published_at', '')
    notes = raw.get('releaseNotes') if 'releaseNotes' in raw else raw.get('body', '')
    html_url = raw.get('htmlUrl') if 'htmlUrl' in raw else raw.get('html_url', '')
    return {
        'version': tag,
        'name': str(raw.get('name') or tag),
        'isPrerelease': bool(is_pre),
        'publishedAt': str(published or ''),
        'releaseNotes': str(notes or '').strip(),
        'htmlUrl': str(html_url or ''),
        'downloadUrl': primary_url,
        'fallbackDownloadUrls': fallbacks,
        'assetName': str(raw.get('assetName') or (asset or {}).get('name') or ''),
        'assetSize': int(raw.get('assetSize') or (asset or {}).get('size') or 0),
        'sha256': sha256,
    }


def parse_manifest(payload, include_preview: bool) -> dict | None:
    """Parse a static release manifest, a GitHub Release dict, or a Releases list."""
    if isinstance(payload, dict) and ('stable' in payload or 'preview' in payload):
        stable_raw = payload.get('stable')
        preview_raw = payload.get('preview')
        stable = parse_release(stable_raw) if isinstance(stable_raw, dict) and (stable_raw.get('version') or stable_raw.get('tag_name')) else None
        preview = parse_release(preview_raw) if include_preview and isinstance(preview_raw, dict) and (preview_raw.get('version') or preview_raw.get('tag_name')) else None
        if preview and stable:
            return preview if is_newer(preview['version'], stable['version']) else stable
        return preview or stable
    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict) or item.get('draft'):
                continue
            is_pre = bool(item.get('isPrerelease') if 'isPrerelease' in item else item.get('prerelease', False))
            if not include_preview and is_pre:
                continue
            if item.get('tag_name') or item.get('version'):
                return parse_release(item)
        return None
    if isinstance(payload, dict) and (payload.get('tag_name') or payload.get('version')):
        if payload.get('draft'):
            return None
        is_pre = bool(payload.get('isPrerelease') if 'isPrerelease' in payload else payload.get('prerelease', False))
        if not include_preview and is_pre:
            return None
        return parse_release(payload)
    return None


def _strip_html(text: str) -> str:
    if not text:
        return ''
    cleaned = re.sub(r'<(?:br|p|div|li|h[1-6])\b[^>]*>', '\n', text, flags=re.IGNORECASE)
    cleaned = _HTML_TAG_RE.sub('', cleaned)
    cleaned = html.unescape(cleaned)
    lines = [line.rstrip() for line in cleaned.splitlines()]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def _tag_is_prerelease(tag: str) -> bool:
    parsed = parse_version(tag)
    if parsed is not None:
        return not parsed[2]
    low = tag.lower()
    return any(tok in low for tok in ('-alpha', '-beta', '-rc', '-pre', 'preview'))


def parse_atom_releases(xml_text: str, repo: str, include_preview: bool) -> dict | None:
    """Parse GitHub releases.atom XML feed (no api.github.com rate limit)."""
    if not xml_text or not xml_text.strip():
        return None
    root = ET.fromstring(xml_text)
    for entry in root.findall('atom:entry', _ATOM_NS):
        link_el = entry.find('atom:link', _ATOM_NS)
        href = (link_el.attrib.get('href') or '').strip() if link_el is not None else ''
        tag = ''
        if '/releases/tag/' in href:
            tag = urllib.parse.unquote(href.split('/releases/tag/', 1)[1].split('?', 1)[0].strip('/'))
        if not tag:
            id_el = entry.find('atom:id', _ATOM_NS)
            if id_el is not None and id_el.text and '/' in id_el.text:
                tag = id_el.text.rsplit('/', 1)[-1].strip()
        if not tag:
            continue
        is_pre = _tag_is_prerelease(tag)
        if not include_preview and is_pre:
            continue
        title_el = entry.find('atom:title', _ATOM_NS)
        updated_el = entry.find('atom:updated', _ATOM_NS)
        content_el = entry.find('atom:content', _ATOM_NS)
        name = (title_el.text or '').strip() if title_el is not None else tag
        published = (updated_el.text or '').strip() if updated_el is not None else ''
        notes = _strip_html(content_el.text or '') if content_el is not None else ''
        html_url = href if href.startswith('http') else f'https://github.com/{repo}/releases/tag/{urllib.parse.quote(tag)}'
        download_url = f'https://github.com/{repo}/releases/download/{urllib.parse.quote(tag)}/net11.0-windows.zip'
        return {
            'version': tag,
            'name': name or tag,
            'isPrerelease': is_pre,
            'publishedAt': published,
            'releaseNotes': notes,
            'htmlUrl': html_url,
            'downloadUrl': download_url,
            'fallbackDownloadUrls': [],
            'assetName': 'net11.0-windows.zip',
            'assetSize': 0,
            'sha256': '',
        }
    return None


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', name).strip('._')
    return cleaned or 'NahidaGIAStudio-update.zip'


def _format_rate_limit_hint(exc: urllib.error.HTTPError) -> str:
    headers = getattr(exc, 'headers', None) or {}
    reset_raw = headers.get('X-RateLimit-Reset') or headers.get('x-ratelimit-reset')
    if reset_raw and str(reset_raw).isdigit():
        wait_sec = max(60, int(reset_raw) - int(time.time()))
        mins = max(1, math.ceil(wait_sec / 60))
        return tr(
            f'GitHub API 请求频率受限（约 {mins} 分钟后恢复），且备用更新源暂不可达，请稍后重试。',
            f'GitHub API rate limit exceeded (resets in ~{mins} min) and fallback sources are unreachable. Please try again later.',
        )
    return tr(
        'GitHub API 请求频率受限，且备用更新源暂不可达，请稍后重试。',
        'GitHub API rate limit exceeded and fallback sources are unreachable. Please try again later.',
    )


class AppUpdater:
    """Manages active release checks, user update preferences, download, and self-update handoff."""

    def __init__(
        self,
        data_dir: Path,
        current_version: str | None = None,
        repo: str | None = None,
        manifest_url: str | None = None,
    ):
        self.data_dir = Path(data_dir).resolve()
        self.current_version = (current_version or VERSION or 'dev').strip()
        self.settings_path = self.data_dir / 'projects' / 'update-settings.json'
        self.updates_dir = self.data_dir / '.runtime' / 'updates'
        self.cache_path = self.updates_dir / 'release-cache.json'
        self.lock = threading.RLock()
        self._check_lock = threading.Lock()
        self.repo = self._resolve_repo(repo)
        self.custom_url = self._resolve_manifest_url(manifest_url)
        self.auto_check_cooldown = AUTO_CHECK_COOLDOWN_SECONDS
        self.settings = self._load_settings()
        self._cache = self._load_cache()
        self.release: dict | None = None
        self.source: str = ''
        self.downloaded_file: Path | None = None
        self.phase = 'idle'
        self.done = 0
        self.total = 0
        self.error = ''
        self.ignored_active = False

    def _read_local_config(self) -> dict:
        cfg = self.data_dir / 'config.local.json'
        if cfg.is_file():
            try:
                raw = json.loads(cfg.read_text('utf-8-sig'))
                if isinstance(raw, dict):
                    return raw
            except (OSError, ValueError):
                pass
        return {}

    def _resolve_repo(self, explicit: str | None) -> str:
        if explicit:
            return explicit.strip()
        env_repo = environment('UPDATE_REPO')
        if env_repo:
            return env_repo.strip()
        val = self._read_local_config().get('updateRepo')
        if isinstance(val, str) and val.strip():
            return val.strip()
        return DEFAULT_REPO

    def _resolve_manifest_url(self, explicit: str | None) -> str:
        if explicit is not None:
            val = explicit.strip()
            return '' if val.lower() in ('', 'none', 'github') else val
        env_url = environment('UPDATE_URL')
        if env_url is not None:
            val = env_url.strip()
            return '' if val.lower() in ('', 'none', 'github') else val
        cfg_url = self._read_local_config().get('updateUrl')
        if isinstance(cfg_url, str):
            val = cfg_url.strip()
            return '' if val.lower() in ('', 'none', 'github') else val
        return DEFAULT_MANIFEST_URL

    def _load_settings(self) -> dict:
        defaults = {
            'autoCheck': True,
            'enablePreview': False,
            'ignoreVersion': '',
            'lastCheckedAt': None,
        }
        if self.settings_path.is_file():
            try:
                raw = json.loads(self.settings_path.read_text('utf-8-sig'))
                if isinstance(raw, dict):
                    defaults['autoCheck'] = bool(raw.get('autoCheck', True))
                    defaults['enablePreview'] = bool(raw.get('enablePreview', False))
                    defaults['ignoreVersion'] = str(raw.get('ignoreVersion') or '')[:80]
                    defaults['lastCheckedAt'] = raw.get('lastCheckedAt')
            except (OSError, ValueError):
                pass
        return defaults

    def _save_settings(self, settings: dict):
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), 'utf-8')
            tmp.replace(self.settings_path)
        finally:
            tmp.unlink(missing_ok=True)
        self.settings = settings

    def _load_cache(self) -> dict:
        defaults = {'etags': {}, 'payloads': {}, 'channels': {}}
        if self.cache_path.is_file():
            try:
                raw = json.loads(self.cache_path.read_text('utf-8-sig'))
                if isinstance(raw, dict):
                    return {
                        'etags': dict(raw.get('etags') or {}) if isinstance(raw.get('etags'), dict) else {},
                        'payloads': dict(raw.get('payloads') or {}) if isinstance(raw.get('payloads'), dict) else {},
                        'channels': dict(raw.get('channels') or {}) if isinstance(raw.get('channels'), dict) else {},
                    }
            except (OSError, ValueError):
                pass
        return defaults

    def _save_cache(self):
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self._cache, ensure_ascii=False, indent=2), 'utf-8')
            tmp.replace(self.cache_path)
        except OSError:
            pass

    def _cached_channel_entry(self, channel: str) -> dict | None:
        if self.auto_check_cooldown <= 0:
            return None
        entry = self._cache.get('channels', {}).get(channel)
        if not isinstance(entry, dict) or not entry.get('checkedAt'):
            return None
        if entry.get('sourceKey') != update_source_key(self.custom_url, self.repo):
            return None
        try:
            checked_at = datetime.fromisoformat(str(entry['checkedAt']))
            if checked_at.tzinfo is None:
                checked_at = checked_at.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        age = (datetime.now(timezone.utc) - checked_at).total_seconds()
        if 0 <= age < self.auto_check_cooldown:
            return entry
        return None

    def can_self_update(self) -> bool:
        return os.name == 'nt' and (self.data_dir / 'NahidaGIAStudio.exe').is_file()

    def status(self) -> dict:
        with self.lock:
            return {
                'currentVersion': self.current_version,
                'repo': self.repo,
                'releasesUrl': f'https://github.com/{self.repo}/releases',
                'source': self.source,
                'canSelfUpdate': self.can_self_update(),
                'phase': self.phase,
                'done': self.done,
                'total': self.total,
                'error': self.error,
                'ignored': self.ignored_active,
                'settings': dict(self.settings),
                'release': dict(self.release) if self.release else None,
                'downloadedFile': str(self.downloaded_file) if self.downloaded_file else None,
            }

    def update_settings(self, data: dict) -> dict:
        with self.lock:
            settings = dict(self.settings)
            for key in ('autoCheck', 'enablePreview'):
                if key in data:
                    if not isinstance(data[key], bool):
                        raise ValueError(f'{key} 必须为布尔值')
                    settings[key] = data[key]
            if 'ignoreVersion' in data:
                if not isinstance(data['ignoreVersion'], str):
                    raise ValueError('ignoreVersion 必须为字符串')
                settings['ignoreVersion'] = data['ignoreVersion'].strip()[:80]
            self._save_settings(settings)
            if 'ignoreVersion' in data:
                self.ignored_active = bool(self.release and settings['ignoreVersion']
                                           and settings['ignoreVersion'] == self.release['version'])
            return self.status()

    def _http_get_text(self, url: str, *, accept: str) -> str:
        headers = {'Accept': accept, 'User-Agent': USER_AGENT}
        etag = self._cache.get('etags', {}).get(url)
        has_cached_payload = url in self._cache.get('payloads', {})
        if etag and has_cached_payload:
            headers['If-None-Match'] = etag
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                body = resp.read().decode('utf-8-sig')
                new_etag = resp.headers.get('ETag') or resp.headers.get('etag')
                if new_etag:
                    self._cache.setdefault('etags', {})[url] = new_etag.strip()
                else:
                    self._cache['etags'].pop(url, None)
                self._cache.setdefault('payloads', {})[url] = body
                self._save_cache()
                return body
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 304 and has_cached_payload:
                cached = self._cache['payloads'][url]
                return cached if isinstance(cached, str) else json.dumps(cached, ensure_ascii=False)
            raise

    def _fetch_json(self, url: str):
        accept = 'application/vnd.github+json' if 'api.github.com' in url else 'application/json'
        text = self._http_get_text(url, accept=accept)
        return json.loads(text)

    def _fetch_text(self, url: str) -> str:
        return self._http_get_text(url, accept='application/atom+xml, application/xml, text/xml, */*')

    def _fetch_from_github_api(self, include_preview: bool) -> dict | None:
        base = f'https://api.github.com/repos/{self.repo}'
        if not include_preview:
            try:
                raw = self._fetch_json(base + '/releases/latest')
                if isinstance(raw, dict) and raw.get('tag_name'):
                    return parse_release(raw)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
        raw_list = self._fetch_json(base + '/releases?per_page=10')
        return parse_manifest(raw_list, include_preview)

    def _fetch_latest_release(self, include_preview: bool) -> tuple[dict | None, str]:
        errors: list[Exception] = []
        rate_limit_exc: urllib.error.HTTPError | None = None

        # 1. Primary: static release manifest (e.g. Rains3 CDN, zero GitHub API rate limit)
        if self.custom_url:
            try:
                payload = self._fetch_json(self.custom_url)
                parsed = parse_manifest(payload, include_preview)
                if parsed is not None or (isinstance(payload, dict) and ('stable' in payload or 'preview' in payload)):
                    return parsed, 'manifest'
            except Exception as exc:
                errors.append(exc)

        # 2. Fallback 1: GitHub Releases REST API (with ETag 304 caching)
        try:
            return self._fetch_from_github_api(include_preview), 'github-api'
        except urllib.error.HTTPError as exc:
            errors.append(exc)
            if exc.code in (403, 429):
                rate_limit_exc = exc
        except Exception as exc:
            errors.append(exc)

        # 3. Fallback 2: GitHub Atom feed (github.com/releases.atom, bypasses api.github.com 60/hr limit)
        try:
            atom_url = f'https://github.com/{self.repo}/releases.atom'
            xml_text = self._fetch_text(atom_url)
            parsed = parse_atom_releases(xml_text, self.repo, include_preview)
            if parsed is not None:
                return parsed, 'github-atom'
        except Exception as exc:
            errors.append(exc)

        if rate_limit_exc is not None:
            raise rate_limit_exc
        if errors:
            raise errors[-1]
        return None, ''

    def _apply_check_result(self, release: dict | None, source: str, *, force: bool) -> dict:
        self.release = release
        self.source = source
        self.downloaded_file = None
        self.done = 0
        self.total = 0
        if not release or not is_newer(release['version'], self.current_version):
            self.phase = 'up-to-date'
            self.ignored_active = False
        else:
            is_ignored = bool(self.settings['ignoreVersion']) and self.settings['ignoreVersion'] == release['version']
            self.ignored_active = is_ignored and not force
            self.phase = 'available'
        return self.status()

    def check(self, *, force: bool = False, include_preview: bool | None = None) -> dict:
        # Serialize automatic and manual checks without blocking status reads during I/O.
        with self._check_lock:
            return self._check(force, include_preview)

    def _check(self, force: bool, include_preview: bool | None) -> dict:
        with self.lock:
            if self.phase in ('downloading', 'verifying', 'applying'):
                return self.status()
            preview = self.settings['enablePreview'] if include_preview is None else bool(include_preview)
            channel = 'preview' if preview else 'stable'
            if not force:
                cached = self._cached_channel_entry(channel)
                if cached is not None:
                    self.error = ''
                    return self._apply_check_result(
                        cached.get('release'),
                        str(cached.get('source') or 'cache'),
                        force=False,
                    )
            self.phase = 'checking'
            self.error = ''
        try:
            release, source = self._fetch_latest_release(preview)
            with self.lock:
                now_iso = datetime.now(timezone.utc).isoformat()
                self._save_settings({**self.settings, 'lastCheckedAt': now_iso})
                self._cache.setdefault('channels', {})[channel] = {
                    'sourceKey': update_source_key(self.custom_url, self.repo),
                    'checkedAt': now_iso,
                    'release': release,
                    'source': source,
                }
                self._save_cache()
                return self._apply_check_result(release, source, force=force)
        except urllib.error.HTTPError as exc:
            msg = (
                _format_rate_limit_hint(exc)
                if exc.code in (403, 429)
                else tr(f'检查更新失败（HTTP {exc.code}）。', f'Update check failed (HTTP {exc.code}).')
            )
            with self.lock:
                self.phase = 'error'
                self.error = msg
                return self.status()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, ET.ParseError) as exc:
            with self.lock:
                self.phase = 'error'
                self.error = tr(f'无法连接更新服务器：{exc}', f'Unable to reach update server: {exc}')
                return self.status()

    def start_download(self) -> dict:
        with self.lock:
            if self.phase == 'checking':
                raise ValueError(tr('正在检查更新，请等待检查完成后再下载。', 'Update check in progress. Please wait before downloading.'))
            if self.phase in ('downloading', 'verifying', 'applying'):
                return self.status()
            if not self.release or not self.release.get('downloadUrl'):
                raise ValueError(tr('当前版本没有可供下载的安装包。', 'No downloadable package available for this release.'))
            self.phase = 'downloading'
            self.done = 0
            self.total = int(self.release.get('assetSize') or 0)
            self.error = ''
            release = dict(self.release)
            lang = current_lang()
            threading.Thread(target=self._download_worker_lang, args=(release, lang), daemon=True).start()
            return self.status()

    def _download_worker_lang(self, release: dict, lang: str):
        with lang_context(lang):
            self._download_worker(release)

    def _download_from_url(self, url: str, part_path: Path, expected_size: int) -> int:
        offset = part_path.stat().st_size if part_path.is_file() else 0
        if expected_size and offset > expected_size:
            offset = 0
        headers = {'User-Agent': USER_AGENT}
        if offset and expected_size and offset < expected_size:
            headers['Range'] = f'bytes={offset}-'
        elif offset and not expected_size:
            offset = 0

        if expected_size and offset == expected_size:
            return offset

        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=45) as resp:
            if resp.status == 200:
                offset = 0
            elif resp.status != 206:
                raise ValueError(tr(f'更新包下载失败（HTTP {resp.status}）。', f'Update download failed (HTTP {resp.status}).'))
            content_len = resp.headers.get('Content-Length')
            total = expected_size or ((offset + int(content_len)) if content_len and content_len.isdigit() else 0)
            with self.lock:
                self.total = total
                self.done = offset
            with part_path.open('ab' if offset else 'wb') as out:
                while block := resp.read(CHUNK):
                    out.write(block)
                    offset += len(block)
                    if expected_size and offset > expected_size:
                        raise ValueError(tr('下载文件大小超出预期。', 'Downloaded file size exceeded expected size.'))
                    with self.lock:
                        self.done = offset
                        if total < offset:
                            self.total = offset

        if expected_size and offset != expected_size:
            raise ValueError(tr('下载中断，点击重试将从断点继续。', 'Download interrupted. Retry to resume from where it left off.'))
        return offset

    def _verify_download(self, part_path: Path, filename: str, expected_sha256: str):
        with self.lock:
            self.phase = 'verifying'
            self.done = 0
            self.total = part_path.stat().st_size

        sha = hashlib.sha256()
        with part_path.open('rb') as stream:
            while block := stream.read(CHUNK):
                sha.update(block)
                with self.lock:
                    self.done = stream.tell()
        if expected_sha256 and sha.hexdigest() != expected_sha256:
            raise ValueError(tr('更新包 SHA-256 校验失败，请重新下载。', 'Update package SHA-256 verification failed. Please re-download.'))
        if filename.lower().endswith('.zip'):
            self._verify_zip(part_path)

    def _download_worker(self, release: dict):
        try:
            self.updates_dir.mkdir(parents=True, exist_ok=True)
            filename = _safe_filename(release.get('assetName') or f"{TOOL}-{release['version']}.zip")
            final_path = self.updates_dir / filename
            expected_size = int(release.get('assetSize') or 0)

            candidates: list[str] = []
            for raw_url in [release.get('downloadUrl'), *(release.get('fallbackDownloadUrls') or [])]:
                u = str(raw_url or '').strip()
                if u and u not in candidates:
                    candidates.append(u)
            if not candidates:
                raise ValueError('当前版本没有可供下载的安装包。')

            # Several releases use the same ZIP name. Only resume the selected
            # package, including when a previous rename left a complete .part.
            identity = (release['version'], filename, expected_size, release.get('sha256') or candidates[0])
            cache_key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            part_path = self.updates_dir / f'download-{cache_key}.part'

            for idx, url in enumerate(candidates):
                complete = False
                try:
                    with self.lock:
                        self.phase = 'downloading'
                        self.done = 0
                        self.total = expected_size
                    self._download_from_url(url, part_path, expected_size)
                    complete = True
                    self._verify_download(part_path, filename, release.get('sha256') or '')
                    break
                except Exception:
                    # Resume interrupted transfers only. A complete file that failed
                    # verification would otherwise be reused on every mirror and retry.
                    if complete or not expected_size:
                        part_path.unlink(missing_ok=True)
                    if idx + 1 == len(candidates):
                        raise

            os.replace(part_path, final_path)
            with self.lock:
                self.downloaded_file = final_path
                self.phase = 'ready-to-install'
                self.done = final_path.stat().st_size
                self.total = self.done
        except Exception as exc:
            with self.lock:
                self.phase = 'error'
                self.error = str(exc)

    @staticmethod
    def _payload_root(zf: zipfile.ZipFile) -> str:
        files = set()
        roots = set()
        for info in zf.infolist():
            name = info.filename.replace('\\', '/').removesuffix('/')
            parts = name.split('/')
            if any(p in ('..', '.', '') or ':' in p for p in parts):
                raise ValueError(f'更新压缩包包含非法路径：{info.filename}')
            roots.add(parts[0])
            if not info.is_dir():
                files.add(name.casefold())
        root = next(iter(roots)) if len(roots) == 1 else ''
        prefix = root.casefold() + '/' if root else ''
        if prefix + 'nahidagiastudio.exe' not in files or prefix + 'bin/server.py' not in files:
            raise ValueError('更新压缩包缺少配套的 NahidaGIAStudio.exe 或 bin/server.py。')
        return root

    def _verify_zip(self, zip_path: Path):
        with zipfile.ZipFile(zip_path) as zf:
            self._payload_root(zf)
            bad = zf.testzip()
            if bad is not None:
                raise ValueError(f'更新压缩包损坏：{bad}')

    def _extract_staged(self, zip_path: Path) -> Path:
        staged = self.updates_dir / 'staged'
        with zipfile.ZipFile(zip_path) as zf:
            payload = staged / self._payload_root(zf)
            if staged.exists():
                shutil.rmtree(staged)
            staged.mkdir(parents=True, exist_ok=True)
            zf.extractall(staged)
        if not (payload / 'NahidaGIAStudio.exe').is_file() or not (payload / 'bin/server.py').is_file():
            raise ValueError('更新包中未找到主程序或后端，请手动解压安装。')
        return payload

    def apply(self, shutdown_callback=None) -> dict:
        with self.lock:
            if not self.can_self_update():
                raise ValueError(tr('当前为源码/浏览器运行模式，不支持自动覆盖安装，请从 GitHub 下载安装。', 'Auto-update is not available in source/browser mode. Please download from GitHub.'))
            if self.phase != 'ready-to-install' or not self.downloaded_file or not self.downloaded_file.is_file():
                raise ValueError(tr('尚未准备好可安装的更新包，请先完成下载。', 'Update package is not ready yet. Finish downloading first.'))
            if not self.downloaded_file.name.lower().endswith('.zip'):
                raise ValueError(tr('仅支持自动安装 ZIP 发行包，请手动运行下载的安装程序。', 'Only ZIP release archives support automatic installation.'))
            zip_path = self.downloaded_file
            self.phase = 'applying'

        try:
            payload_dir = self._extract_staged(zip_path)
            script_path = self.updates_dir / 'apply_update.ps1'
            log_path = self.updates_dir / 'apply_update.log'
            backup_dir = self.updates_dir / 'rollback'
            exe_path = self.data_dir / 'NahidaGIAStudio.exe'
            pid = os.getpid()
            script = f"""$ErrorActionPreference = 'Stop'
$dataDir = '{str(self.data_dir).replace("'", "''")}'
$payloadDir = '{str(payload_dir).replace("'", "''")}'
$backupDir = '{str(backup_dir).replace("'", "''")}'
$exePath = '{str(exe_path).replace("'", "''")}'
$logPath = '{str(log_path).replace("'", "''")}'
$serverPid = {pid}
$preserved = @({', '.join(repr(name) for name in sorted(PRESERVED_ROOT_ENTRIES))})

function Write-Log([string]$msg) {{
    $ts = [DateTimeOffset]::Now.ToString('yyyy-MM-dd HH:mm:ss.fff')
    Add-Content -LiteralPath $logPath -Value "[$ts] $msg" -Encoding UTF8 -ErrorAction SilentlyContinue
}}

function Move-WithRetry([string]$src, [string]$dst) {{
    for ($try = 1; $try -le 12; $try++) {{
        try {{
            Move-Item -LiteralPath $src -Destination $dst -Force
            return
        }} catch {{
            if ($try -eq 12) {{ throw }}
            Write-Log "Retry $try moving $src -> $dst ($($_.Exception.Message))"
            Start-Sleep -Milliseconds 500
        }}
    }}
}}

Write-Log "Updater started (serverPid=$serverPid, dataDir=$dataDir)"

# Wait for backend and desktop host in this directory to exit
for ($i = 0; $i -lt 80; $i++) {{
    $alive = $false
    if (Get-Process -Id $serverPid -ErrorAction SilentlyContinue) {{ $alive = $true }}
    $hosts = Get-Process -Name 'NahidaGIAStudio' -ErrorAction SilentlyContinue | Where-Object {{
        try {{ $_.MainModule.FileName -eq $exePath }} catch {{ $false }}
    }}
    if ($hosts) {{ $alive = $true }}
    if (-not $alive) {{ break }}
    Start-Sleep -Milliseconds 300
}}
Start-Sleep -Milliseconds 500
Write-Log "Target processes exited, applying payload"

if (Test-Path -LiteralPath $backupDir) {{ Remove-Item -LiteralPath $backupDir -Recurse -Force }}
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

$moved = New-Object System.Collections.Generic.List[string]
try {{
    foreach ($item in Get-ChildItem -LiteralPath $payloadDir -Force) {{
        if ($preserved -contains $item.Name) {{ continue }}
        $target = Join-Path $dataDir $item.Name
        if (Test-Path -LiteralPath $target) {{
            Move-WithRetry $target (Join-Path $backupDir $item.Name)
            $moved.Add($item.Name)
        }}
        Move-WithRetry $item.FullName $target
        Write-Log "Replaced $($item.Name)"
    }}
}} catch {{
    Write-Log "ERROR applying update: $($_.Exception.Message)"
    foreach ($name in $moved) {{
        $target = Join-Path $dataDir $name
        if (Test-Path -LiteralPath $target) {{ Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction SilentlyContinue }}
        $bak = Join-Path $backupDir $name
        if (Test-Path -LiteralPath $bak) {{ Move-Item -LiteralPath $bak -Destination $target -Force -ErrorAction SilentlyContinue }}
    }}
    Write-Log "Rollback completed"
    throw
}}

Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath '{str(self.updates_dir / "staged").replace("'", "''")}' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath '{str(zip_path).replace("'", "''")}' -Force -ErrorAction SilentlyContinue
Write-Log "Update succeeded, relaunching $exePath"
Start-Process -FilePath $exePath -WorkingDirectory $dataDir
"""
            script_path.write_text(script, encoding='utf-8-sig')
            handoff_path = self.updates_dir / 'pending_apply.json'
            if environment('DESKTOP_HOST') == '1':
                # Let NahidaGIAStudio.exe spawn apply_update.ps1 AFTER ServerJob (KILL_ON_JOB_CLOSE)
                # is disposed, so Windows never terminates the updater script when Python exits.
                handoff_tmp = handoff_path.with_suffix('.tmp')
                handoff_tmp.write_text(json.dumps({'script': str(script_path)}, ensure_ascii=False), encoding='utf-8')
                os.replace(handoff_tmp, handoff_path)
            else:
                base_flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
                breakaway_flag = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
                cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', str(script_path)]
                try:
                    subprocess.Popen(
                        cmd,
                        cwd=str(self.updates_dir),
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=base_flags | breakaway_flag,
                    )
                except OSError:
                    subprocess.Popen(
                        cmd,
                        cwd=str(self.updates_dir),
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=base_flags,
                    )
                if shutdown_callback:
                    threading.Timer(0.4, shutdown_callback).start()
            return {**self.status(), 'ok': True, 'restarting': True}
        except Exception as exc:
            with self.lock:
                self.phase = 'error'
                self.error = str(exc)
            raise ValueError(f'准备安装更新失败：{exc}') from exc
