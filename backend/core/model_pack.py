"""Install, upgrade, and hot-update the desktop model library.

Supports Route 1 hot updates via a remote library-manifest.json:
- Fresh install: pinned/manifest base model pack + thumbs base pack (+ pending patches & catalog)
- Hot updates for existing libraries:
  * Catalog-only (~300 KB .json.xz) atomic swap + live catalog reload
  * Incremental patch packs (.tar.xz) applied in order without wiping unchanged models
- Safety guarantees:
  * Explicit local state in library/.pack-state.json (never guesses blindly)
  * Download & SHA-256 verify all artifacts BEFORE touching library/
  * Validate every referenced GLB exists on disk BEFORE atomically replacing catalog.json
  * Remove obsolete files strictly AFTER the new catalog is safely published
"""
from __future__ import annotations

import hashlib
import json
import lzma
import os
import shutil
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .branding import TOOL, VERSION, environment
from .i18n import current_lang, lang_context, tr
from .library_files import publish_library
from .updater import is_newer, update_source_key

PACK_VERSION = '7.3.0-261220'
EXPECTED_SCHEMA = 'nahidagia-library/2'
EXPECTED_GAME_VERSION = '7.3'
URL = 'https://haruka.cn-nb1.rains3.com/Haruka/NahidaGIAStudio-7.3.0-261220.tar.xz'
SIZE = 739096396
DIGEST = '1d2581ee35d832d961168fd3ea3743280a251ccc15f03d5264aec3c040010c7b'

THUMBS_VERSION = '7.3.0-261221'
THUMBS_URL = 'https://haruka.cn-nb1.rains3.com/Haruka/NahidaGIAStudio-thumbs-7.3.0-261221.tar.xz'
THUMBS_SIZE = 15393020
THUMBS_DIGEST = 'f68b804e61ed6ab672c133898df2e9a25412c4951d8028190572c2719d0792e4'
THUMBS_EXPECTED_COUNT = 2877
THUMBS_MARKER = '.pack-version'

DEFAULT_LIBRARY_MANIFEST_URL = 'https://haruka.cn-nb1.rains3.com/NahidaGIAStudio/library-manifest.json'
MANIFEST_SCHEMA = 'nahidagia-library-manifest/1'
STATE_FILE = '.pack-state.json'
STATE_SCHEMA = 'nahidagia-pack-state/1'
AUTO_CHECK_COOLDOWN_SECONDS = 4 * 3600
USER_AGENT = f'{TOOL}/{VERSION}'

CHUNK = 1024 * 1024

LEGACY_FILES = (
    'inventory.json',
    'master-verification.json',
    'ASSET-MANIFEST.json',
    'asset-pack.json',
    '来源与转换说明.md',
)
LEGACY_DIRS = ('assets',)


def has_legacy_files(root: Path) -> bool:
    if not root.is_dir():
        return False
    return any((root / name).exists() for name in (*LEGACY_FILES, *LEGACY_DIRS))


def _game_version_compatible(raw: str | None) -> bool:
    gv = str(raw or '').strip()
    return gv == EXPECTED_GAME_VERSION or gv.startswith(EXPECTED_GAME_VERSION + '.')


def is_outdated_library(catalog) -> bool:
    root = catalog.root
    if has_legacy_files(root):
        return True
    v2 = root / 'catalog.json'
    if v2.is_file():
        try:
            doc = json.loads(v2.read_text('utf-8-sig'))
        except (OSError, ValueError):
            return True
        if doc.get('schema') != EXPECTED_SCHEMA:
            return True
        if not _game_version_compatible(doc.get('gameVersion')):
            return True
    return False


def models_ready(catalog) -> bool:
    if is_outdated_library(catalog):
        return False
    if catalog.schema != EXPECTED_SCHEMA:
        return False
    models = [a['glb'] for a in catalog.assets if a.get('glb')]
    return bool(models) and all((catalog.root / model).is_file() for model in models)


def thumbs_ready(catalog) -> bool:
    if not THUMBS_URL:
        return True
    thumbs_dir = catalog.root / 'thumbs'
    if not thumbs_dir.is_dir():
        return False
    marker = thumbs_dir / THUMBS_MARKER
    if marker.is_file():
        try:
            if marker.read_text('utf-8').strip() == THUMBS_VERSION:
                return any(thumbs_dir.glob('*.webp'))
        except OSError:
            pass
    webp_count = sum(1 for p in thumbs_dir.iterdir() if p.is_file() and p.suffix == '.webp')
    return webp_count >= THUMBS_EXPECTED_COUNT


def library_ready(catalog) -> bool:
    return models_ready(catalog) and thumbs_ready(catalog)


def library_phase(catalog) -> str:
    if library_ready(catalog):
        return 'ready'
    if is_outdated_library(catalog):
        return 'outdated'
    if models_ready(catalog):
        return 'thumbs_missing'
    return 'missing'


def read_pack_state(root: Path, catalog=None) -> dict:
    """Read library/.pack-state.json, inferring sane defaults for pre-state v2 installs."""
    state_path = root / STATE_FILE
    if state_path.is_file():
        try:
            raw = json.loads(state_path.read_text('utf-8-sig'))
            if isinstance(raw, dict):
                return {
                    'schema': STATE_SCHEMA,
                    'baseVersion': str(raw.get('baseVersion') or ''),
                    'thumbsVersion': str(raw.get('thumbsVersion') or ''),
                    'catalogVersion': str(raw.get('catalogVersion') or ''),
                    'catalogSha256': _normalize_digest(raw.get('catalogSha256')),
                    'appliedPatches': [str(x) for x in (raw.get('appliedPatches') or []) if isinstance(x, str) and x],
                    'updatedAt': raw.get('updatedAt'),
                }
        except (OSError, ValueError):
            pass

    inferred_base = ''
    inferred_thumbs = ''
    if catalog is not None and models_ready(catalog):
        inferred_base = PACK_VERSION
        if thumbs_ready(catalog):
            inferred_thumbs = THUMBS_VERSION
    return {
        'schema': STATE_SCHEMA,
        'baseVersion': inferred_base,
        'thumbsVersion': inferred_thumbs,
        'catalogVersion': '',
        'catalogSha256': '',
        'appliedPatches': [],
        'updatedAt': None,
    }


def write_pack_state(root: Path, state: dict):
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        'schema': STATE_SCHEMA,
        'baseVersion': str(state.get('baseVersion') or ''),
        'thumbsVersion': str(state.get('thumbsVersion') or ''),
        'catalogVersion': str(state.get('catalogVersion') or ''),
        'catalogSha256': _normalize_digest(state.get('catalogSha256')),
        'appliedPatches': list(dict.fromkeys(str(x) for x in (state.get('appliedPatches') or []) if x)),
        'updatedAt': datetime.now(timezone.utc).isoformat(),
    }
    target = root / STATE_FILE
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    os.replace(tmp, target)


def _artifact_key(identifier: str, artifact: dict) -> str:
    # Preserve case and punctuation even on case-insensitive filesystems.
    identity = (identifier, artifact.get('sha256') or artifact['url'])
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _normalize_digest(raw: str | None) -> str:
    val = str(raw or '').strip().lower().removeprefix('sha256:').strip()
    return val if len(val) == 64 and all(c in '0123456789abcdef' for c in val) else ''


def _validate_catalog_doc(doc, library_root: Path, staged: Path | None = None) -> set[Path]:
    if not isinstance(doc, dict):
        raise ValueError('索引文件格式无效：根节点必须是 JSON 对象。')
    if doc.get('schema') != EXPECTED_SCHEMA:
        raise ValueError(f"不支持的素材索引规范：{doc.get('schema')}")
    if not _game_version_compatible(doc.get('gameVersion')):
        raise ValueError('素材索引版本与当前编辑器不兼容。')
    assets = doc.get('assets')
    if not isinstance(assets, list) or not assets:
        raise ValueError('索引文件缺少有效的模型清单。')
    missing: list[str] = []
    resolved_root = library_root.resolve()
    referenced = set()
    for item in assets:
        if not isinstance(item, dict):
            raise ValueError('索引中的模型记录必须为对象。')
        rel = item.get('file') or item.get('glb')
        if not rel:
            continue
        if not isinstance(rel, str) or Path(rel).anchor or '..' in Path(rel).parts:
            raise ValueError('索引中的模型路径无效。')
        target = (resolved_root / rel).resolve()
        referenced.add(Path(rel))
        internal = item.get('internalName') or item.get('internal_name') or item.get('id')
        if internal:
            referenced.add(Path('thumbs') / f'{internal}.webp')
        if not target.is_relative_to(resolved_root) or not (target.is_file() or (staged and (staged / rel).is_file())):
            missing.append(str(rel))
            if len(missing) >= 5:
                break
    if missing:
        raise ValueError(f'新索引引用了本机缺失的模型文件（如 {missing[0]}），已取消替换以保护现有素材库。')
    if not referenced:
        raise ValueError('索引文件未引用任何模型。')
    return referenced


def plan_hot_update(manifest: dict, local_state: dict) -> dict:
    """Compute minimal hot-update plan from remote library-manifest.json and local state."""
    if not isinstance(manifest, dict) or manifest.get('schema') != MANIFEST_SCHEMA:
        raise ValueError('素材库更新清单格式不受支持。')

    local_base = str(local_state.get('baseVersion') or '')
    local_catalog = str(local_state.get('catalogVersion') or '')
    applied = set(local_state.get('appliedPatches') or [])

    remote_base = manifest.get('base') if isinstance(manifest.get('base'), dict) else None
    remote_catalog = manifest.get('catalog') if isinstance(manifest.get('catalog'), dict) else None
    raw_patches = manifest.get('patches') if isinstance(manifest.get('patches'), list) else []

    pending_patches: list[dict] = []
    requires_base_upgrade = False
    for raw in raw_patches:
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get('id') or '').strip()
        url = str(raw.get('url') or '').strip()
        if not pid or not url or pid in applied:
            continue
        min_base = str(raw.get('minBase') or '').strip()
        if min_base and local_base and is_newer(min_base, local_base):
            requires_base_upgrade = True
            continue
        pending_patches.append({
            'id': pid,
            'minBase': min_base,
            'url': url,
            'size': int(raw.get('size') or 0),
            'sha256': _normalize_digest(raw.get('sha256')),
            'added': int(raw.get('added') or 0),
            'updated': int(raw.get('updated') or 0),
            'removed': int(raw.get('removed') or 0),
            'remove': [str(p) for p in (raw.get('remove') or []) if isinstance(p, str) and p],
            'notes': str(raw.get('notes') or '').strip(),
        })

    catalog_update = None
    if remote_catalog:
        cver = str(remote_catalog.get('version') or '').strip()
        curl = str(remote_catalog.get('url') or '').strip()
        digest = _normalize_digest(remote_catalog.get('sha256'))
        # Catalog versions can be reused for same-day releases. Track the
        # downloaded artifact (possibly compressed), including a one-time
        # refresh for older states which never recorded its digest.
        known_digest = _normalize_digest(local_state.get('catalogSha256'))
        changed = digest != known_digest if digest else bool(pending_patches)
        if cver and curl and (cver != local_catalog or changed):
            catalog_update = {
                'version': cver,
                'url': curl,
                'size': int(remote_catalog.get('size') or 0),
                'sha256': digest,
                'notes': str(remote_catalog.get('notes') or '').strip(),
            }

    if remote_base and local_base and is_newer(str(remote_base.get('version') or ''), local_base) and not pending_patches and not catalog_update:
        requires_base_upgrade = True

    download_bytes = sum(p['size'] for p in pending_patches) + (catalog_update['size'] if catalog_update else 0)
    added_models = sum(p['added'] for p in pending_patches)
    updated_models = sum(p['updated'] for p in pending_patches)
    notes_parts = [p['notes'] for p in pending_patches if p['notes']]
    if catalog_update and catalog_update['notes'] and catalog_update['notes'] not in notes_parts:
        notes_parts.append(catalog_update['notes'])

    has_update = bool(pending_patches or catalog_update)
    catalog_only = bool(catalog_update and not pending_patches)
    return {
        'hasUpdate': has_update,
        'catalogOnly': catalog_only,
        'requiresBaseUpgrade': requires_base_upgrade,
        'gameVersion': str(manifest.get('gameVersion') or ''),
        'catalogVersion': catalog_update['version'] if catalog_update else local_catalog,
        'localCatalogVersion': local_catalog,
        'localBaseVersion': local_base,
        'appliedPatches': sorted(applied),
        'pendingPatches': pending_patches,
        'catalogUpdate': catalog_update,
        'downloadBytes': download_bytes,
        'addedModels': added_models,
        'updatedModels': updated_models,
        'notes': '\n'.join(notes_parts),
    }


class ModelPack:
    def __init__(self, catalog, data_dir, activate, manifest_url: str | None = None):
        self.catalog = catalog
        self.data_dir = Path(data_dir).resolve()
        self.root = catalog.install_root.resolve()
        self.cache = self.data_dir / '.runtime' / f'NahidaGIAStudio-{PACK_VERSION}.tar.xz.part'
        self.thumbs_cache = self.data_dir / '.runtime' / f'NahidaGIAStudio-thumbs-{THUMBS_VERSION}.tar.xz.part'
        self.hot_dir = self.data_dir / '.runtime' / 'library-updates'
        self.manifest_cache_path = self.hot_dir / 'manifest-cache.json'
        self.manifest_url = self._resolve_manifest_url(manifest_url)
        self.auto_check_cooldown = AUTO_CHECK_COOLDOWN_SECONDS
        self.activate = activate
        self.lock = threading.RLock()
        self._check_lock = threading.Lock()
        self.state = None
        self._manifest_cache = self._load_manifest_cache()
        self._hot_plan: dict | None = None
        self.hot_state = self._initial_hot_state()

    def _initial_hot_state(self) -> dict:
        return {
            'phase': 'idle',
            'done': 0,
            'total': 0,
            'error': '',
            'checkedAt': self._manifest_cache.get('checkedAt'),
            'hasUpdate': False,
            'catalogOnly': False,
            'requiresBaseUpgrade': False,
            'downloadBytes': 0,
            'addedModels': 0,
            'updatedModels': 0,
            'catalogVersion': '',
            'localCatalogVersion': '',
            'pendingPatchCount': 0,
            'notes': '',
            'currentItem': '',
        }

    def _resolve_manifest_url(self, explicit: str | None) -> str:
        if explicit is not None:
            val = explicit.strip()
            return '' if val.lower() in ('', 'none') else val
        env_url = environment('LIBRARY_MANIFEST_URL')
        if env_url is not None:
            val = env_url.strip()
            return '' if val.lower() in ('', 'none') else val
        cfg = self.data_dir / 'config.local.json'
        if cfg.is_file():
            try:
                val = json.loads(cfg.read_text('utf-8-sig')).get('libraryManifestUrl')
                if isinstance(val, str):
                    val = val.strip()
                    return '' if val.lower() in ('', 'none') else val
            except (OSError, ValueError):
                pass
        return DEFAULT_LIBRARY_MANIFEST_URL

    def _load_manifest_cache(self) -> dict:
        if self.manifest_cache_path.is_file():
            try:
                raw = json.loads(self.manifest_cache_path.read_text('utf-8-sig'))
                if isinstance(raw, dict) and raw.get('sourceKey') == update_source_key(self.manifest_url):
                    return raw
            except (OSError, ValueError):
                pass
        return {}

    def _save_manifest_cache(self):
        try:
            self.manifest_cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.manifest_cache_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self._manifest_cache, ensure_ascii=False, indent=2), 'utf-8')
            os.replace(tmp, self.manifest_cache_path)
        except OSError:
            pass

    def _activate(self):
        updated = self.activate(self.root)
        if updated is not None:
            self.catalog = updated

    def report(self, phase, done=0, total=0, error='', legacy_detected=None, thumbs_only=None, current_item=None):
        with self.lock:
            if legacy_detected is None:
                legacy_detected = bool(self.state.get('legacyDetected')) if self.state else False
            if thumbs_only is None:
                thumbs_only = bool(self.state.get('thumbsOnly')) if self.state else False
            if current_item is None:
                current_item = self.state.get('currentItem', 'models') if self.state else ('thumbs' if thumbs_only else 'models')
            pack_size = THUMBS_SIZE if thumbs_only else (SIZE + (THUMBS_SIZE if THUMBS_URL else 0))
            self.state = dict(
                phase=phase,
                done=done,
                total=total,
                error=error,
                directory=str(self.root),
                packVersion=THUMBS_VERSION if thumbs_only else PACK_VERSION,
                thumbsVersion=THUMBS_VERSION,
                size=pack_size,
                thumbsOnly=thumbs_only,
                currentItem=current_item,
                legacyDetected=legacy_detected,
            )

    def _update_hot_state(self, **kwargs):
        with self.lock:
            self.hot_state.update(kwargs)

    def status(self):
        with self.lock:
            if self.state is None:
                phase = library_phase(self.catalog)
                self.report(
                    phase,
                    legacy_detected=(phase == 'outdated'),
                    thumbs_only=(phase == 'thumbs_missing'),
                    current_item='thumbs' if phase == 'thumbs_missing' else 'models',
                )
            res = self.state.copy()
            res['packState'] = read_pack_state(self.root, self.catalog)
            res['hotUpdate'] = dict(self.hot_state)
            return res

    def start(self):
        with self.lock:
            current = self.status()
            if current['phase'] in ('missing', 'outdated', 'thumbs_missing', 'error'):
                legacy = current['phase'] == 'outdated' or has_legacy_files(self.root) or is_outdated_library(self.catalog)
                thumbs_only = (not legacy) and models_ready(self.catalog) and not thumbs_ready(self.catalog)
                self.report(
                    'download',
                    total=THUMBS_SIZE if thumbs_only else SIZE,
                    legacy_detected=legacy,
                    thumbs_only=thumbs_only,
                    current_item='thumbs' if thumbs_only else 'models',
                )
                lang = current_lang()
                threading.Thread(target=self._install_lang, args=(lang,), daemon=True).start()
            return self.status()

    def _install_lang(self, lang: str):
        with lang_context(lang):
            self.install()

    # ── Route 1 Hot-Update Check & Atomic Apply ──────────────────────────

    def _fetch_manifest(self) -> dict:
        if not self.manifest_url:
            raise ValueError(tr('未配置素材库更新清单地址。', 'Library update manifest URL is not configured.'))
        headers = {'Accept': 'application/json', 'User-Agent': USER_AGENT}
        etag = self._manifest_cache.get('etag')
        cached_manifest = self._manifest_cache.get('manifest')
        if etag and isinstance(cached_manifest, dict):
            headers['If-None-Match'] = str(etag)
        req = urllib.request.Request(self.manifest_url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                doc = json.loads(resp.read().decode('utf-8-sig'))
                new_etag = resp.headers.get('ETag') or resp.headers.get('etag')
                # The validator belongs to this response at this URL only.
                self._manifest_cache = {
                    'sourceKey': update_source_key(self.manifest_url),
                    'manifest': doc,
                    'etag': new_etag.strip() if new_etag else '',
                    'checkedAt': datetime.now(timezone.utc).isoformat(),
                }
                self._save_manifest_cache()
                return doc
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 304 and isinstance(cached_manifest, dict):
                self._manifest_cache['checkedAt'] = datetime.now(timezone.utc).isoformat()
                self._save_manifest_cache()
                return cached_manifest
            raise

    def _cached_manifest_fresh(self) -> dict | None:
        if self.auto_check_cooldown <= 0:
            return None
        cached = self._manifest_cache.get('manifest')
        checked_raw = self._manifest_cache.get('checkedAt')
        if not isinstance(cached, dict) or not checked_raw:
            return None
        try:
            dt = datetime.fromisoformat(str(checked_raw))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return cached if 0 <= age < self.auto_check_cooldown else None

    def check_hot_update(self, *, force: bool = False) -> dict:
        # Automatic and manual checks share the manifest cache and the pending plan.
        with self._check_lock:
            return self._check_hot_update(force)

    def _check_hot_update(self, force: bool) -> dict:
        with self.lock:
            if self.hot_state['phase'] in ('downloading', 'verifying', 'applying'):
                return self.status()
            # No previous plan may be started during a recheck or after it fails.
            self._hot_plan = None
            self.hot_state = self._initial_hot_state()
            if not library_ready(self.catalog):
                return self.status()
            if not self.manifest_url:
                self._update_hot_state(phase='up-to-date')
                return self.status()
            self._update_hot_state(phase='checking')

        try:
            manifest = None if force else self._cached_manifest_fresh()
            if manifest is None:
                manifest = self._fetch_manifest()
            local_state = read_pack_state(self.root, self.catalog)
            plan = plan_hot_update(manifest, local_state)
            with self.lock:
                self._hot_plan = plan
                self._update_hot_state(
                    phase='available' if plan['hasUpdate'] else 'up-to-date',
                    done=0,
                    total=plan['downloadBytes'],
                    error='',
                    checkedAt=self._manifest_cache.get('checkedAt'),
                    hasUpdate=plan['hasUpdate'],
                    catalogOnly=plan['catalogOnly'],
                    requiresBaseUpgrade=plan['requiresBaseUpgrade'],
                    downloadBytes=plan['downloadBytes'],
                    addedModels=plan['addedModels'],
                    updatedModels=plan['updatedModels'],
                    catalogVersion=plan['catalogVersion'],
                    localCatalogVersion=plan['localCatalogVersion'],
                    pendingPatchCount=len(plan['pendingPatches']),
                    notes=plan['notes'],
                    currentItem='',
                )
                return self.status()
        except urllib.error.HTTPError as exc:
            # 404 before remote library-manifest.json is published is treated gracefully as up-to-date on background checks
            with self.lock:
                if exc.code == 404 and not force:
                    self._update_hot_state(phase='up-to-date', hasUpdate=False, error='')
                else:
                    self._update_hot_state(
                        phase='error',
                        error=tr(f'检查素材库更新失败（HTTP {exc.code}）。', f'Library update check failed (HTTP {exc.code}).'),
                    )
                return self.status()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            with self.lock:
                self._update_hot_state(
                    phase='error',
                    error=tr(f'无法连接素材库更新源：{exc}', f'Unable to reach library update mirror: {exc}'),
                )
                return self.status()

    def start_hot_update(self) -> dict:
        with self.lock:
            if self.hot_state['phase'] in ('downloading', 'verifying', 'applying'):
                return self.status()
            if not library_ready(self.catalog):
                raise ValueError(tr('本地素材库尚未就绪，请先完成基础素材库安装。', 'Base model library is not installed yet.'))
            if not self._hot_plan or not self._hot_plan.get('hasUpdate'):
                raise ValueError(tr('当前没有可应用的素材库热更新。', 'No library hot-update is currently available.'))
            plan = json.loads(json.dumps(self._hot_plan))
            self._update_hot_state(
                phase='downloading',
                done=0,
                total=int(plan.get('downloadBytes') or 0),
                error='',
                currentItem='patch' if plan.get('pendingPatches') else 'catalog',
            )
            lang = current_lang()
            threading.Thread(target=self._apply_hot_update_lang, args=(plan, lang), daemon=True).start()
            return self.status()

    def _apply_hot_update_lang(self, plan: dict, lang: str):
        with lang_context(lang):
            self.apply_hot_update(plan)

    def _download_hot_file(self, url: str, target_path: Path, expected_size: int, base_done: int, grand_total: int, item_label: str) -> Path:
        if expected_size and target_path.is_file() and target_path.stat().st_size == expected_size:
            return target_path
        part_path = target_path.with_suffix(target_path.suffix + '.part')
        part_path.parent.mkdir(parents=True, exist_ok=True)
        offset = part_path.stat().st_size if part_path.is_file() else 0
        if expected_size and offset > expected_size:
            offset = 0
        if expected_size and offset == expected_size:
            os.replace(part_path, target_path)
            return target_path
        headers = {'User-Agent': USER_AGENT}
        if offset and expected_size and offset < expected_size:
            headers['Range'] = f'bytes={offset}-'
        else:
            offset = 0
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=45) as resp:
            if resp.status == 200:
                offset = 0
            elif resp.status != 206:
                raise ValueError(tr(f'素材热更新下载失败（HTTP {resp.status}）。', f'Library patch download failed (HTTP {resp.status}).'))
            content_len = resp.headers.get('Content-Length')
            item_total = expected_size or ((offset + int(content_len)) if content_len and content_len.isdigit() else 0)
            eff_total = max(grand_total, base_done + item_total)
            with part_path.open('ab' if offset else 'wb') as out:
                self._update_hot_state(phase='downloading', done=base_done + offset, total=eff_total, currentItem=item_label)
                while block := resp.read(CHUNK):
                    out.write(block)
                    offset += len(block)
                    if expected_size and offset > expected_size:
                        raise ValueError(tr('素材热更新文件大小超出预期。', 'Library patch file exceeded expected size.'))
                    self._update_hot_state(
                        phase='downloading',
                        done=base_done + offset,
                        total=max(eff_total, base_done + offset),
                        currentItem=item_label,
                    )
        if expected_size and offset != expected_size:
            raise ValueError(tr('素材热更新下载中断，点击重试将从断点继续。', 'Library patch download interrupted. Retry to resume.'))
        os.replace(part_path, target_path)
        return target_path

    def _verify_file_sha256(self, file_path: Path, expected_sha256: str, item_label: str):
        if not expected_sha256:
            return
        self._update_hot_state(phase='verifying', currentItem=item_label)
        sha = hashlib.sha256()
        with file_path.open('rb') as stream:
            while block := stream.read(CHUNK):
                sha.update(block)
        if sha.hexdigest() != expected_sha256:
            file_path.unlink(missing_ok=True)
            raise ValueError(tr(
                f'素材热更新校验失败（{item_label} SHA-256 不匹配），未修改本地素材库。',
                f'Library patch verification failed ({item_label} SHA-256 mismatch); local library untouched.',
            ))

    def _stage_patch_archive(self, archive_path: Path, stage: Path):
        """Merge patches in order, keeping the last version of each entry."""
        with tarfile.open(archive_path, mode='r|xz', bufsize=64 * 1024) as archive:
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('增量补丁包含无效的文件类型。')
                rel = Path(item.name)
                if rel.parts and rel.parts[0] == 'library':
                    rel = rel.relative_to('library')
                if not rel.parts or rel.anchor or '..' in rel.parts:
                    raise ValueError(f'增量补丁包含非法路径：{item.name}')
                if rel.parts[0] not in ('models', 'thumbs') and rel not in (Path('SOURCES.md'), Path('catalog.json')):
                    raise ValueError(f'增量补丁包含不允许覆盖的文件：{rel}')
                partial = stage / rel
                partial.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(item) as src, partial.open('wb') as out:
                    shutil.copyfileobj(src, out, CHUNK)

    def _decode_catalog_artifact(self, path: Path) -> bytes:
        raw = path.read_bytes()
        if path.name.lower().endswith('.xz') or raw[:6] == b'\xfd7zXZ\x00':
            return lzma.decompress(raw)
        return raw

    def apply_hot_update(self, plan: dict | None = None):
        """Download, verify, and atomically apply pending patches + catalog without wiping library/."""
        if plan is None:
            with self.lock:
                plan = json.loads(json.dumps(self._hot_plan)) if self._hot_plan else None
        if not plan or not plan.get('hasUpdate'):
            self._update_hot_state(phase='up-to-date', hasUpdate=False, error='')
            return

        downloaded_files: list[Path] = []
        try:
            self.hot_dir.mkdir(parents=True, exist_ok=True)
            pending_patches = list(plan.get('pendingPatches') or [])
            catalog_update = plan.get('catalogUpdate')
            grand_total = int(plan.get('downloadBytes') or 0)
            done_so_far = 0

            # Phase 1: Download & SHA-256 verify EVERYTHING before touching library/
            patch_files: list[tuple[dict, Path]] = []
            for patch in pending_patches:
                pid = _artifact_key(patch['id'], patch)
                dest = self.hot_dir / f'patch-{pid}.tar.xz'
                self._download_hot_file(patch['url'], dest, int(patch.get('size') or 0), done_so_far, grand_total, f"patch:{patch['id']}")
                self._verify_file_sha256(dest, patch.get('sha256') or '', f"patch:{patch['id']}")
                done_so_far += dest.stat().st_size
                patch_files.append((patch, dest))
                downloaded_files.append(dest)

            catalog_file: Path | None = None
            if catalog_update:
                cver = _artifact_key(catalog_update['version'], catalog_update)
                ext = '.json.xz' if catalog_update['url'].lower().endswith('.xz') else '.json'
                dest = self.hot_dir / f'catalog-{cver}{ext}'
                self._download_hot_file(catalog_update['url'], dest, int(catalog_update.get('size') or 0), done_so_far, grand_total, f"catalog:{catalog_update['version']}")
                self._verify_file_sha256(dest, catalog_update.get('sha256') or '', f"catalog:{catalog_update['version']}")
                catalog_file = dest
                downloaded_files.append(dest)

            # Stage even model replacements until the final index is known to be usable.
            self._update_hot_state(phase='applying', currentItem='apply')
            self.root.mkdir(parents=True, exist_ok=True)
            local_state = read_pack_state(self.root, self.catalog)
            with tempfile.TemporaryDirectory(dir=self.root) as temp:
                staged = Path(temp)
                pending_removals = set()
                for patch, archive_path in patch_files:
                    self._update_hot_state(phase='applying', currentItem=f"patch:{patch['id']}")
                    self._stage_patch_archive(archive_path, staged)
                    pending_removals.update(Path(name) for name in patch.get('remove') or [])
                    if patch['id'] not in local_state['appliedPatches']:
                        local_state['appliedPatches'].append(patch['id'])

                index = staged / 'catalog.json'
                if catalog_file is not None:
                    index.write_bytes(self._decode_catalog_artifact(catalog_file))
                    local_state['catalogVersion'] = catalog_update['version']
                    local_state['catalogSha256'] = catalog_update.get('sha256') or ''
                elif index.is_file():
                    # An embedded index supersedes the previously downloaded catalog.
                    local_state['catalogSha256'] = ''
                # A model-only patch is still constrained by the current live index.
                active_index = index if index.is_file() else self.root / 'catalog.json'
                doc = json.loads(active_index.read_text('utf-8-sig'))
                referenced = _validate_catalog_doc(doc, self.root, staged)

                if not local_state.get('baseVersion'):
                    local_state['baseVersion'] = PACK_VERSION
                if not local_state.get('thumbsVersion') and thumbs_ready(self.catalog):
                    local_state['thumbsVersion'] = THUMBS_VERSION
                write_pack_state(staged, local_state)
                replacements = {p.relative_to(staged) for p in staged.rglob('*') if p.is_file()}
                removals = [rel for rel in pending_removals - referenced - replacements
                            if len(rel.parts) > 1 and rel.parts[0] in ('models', 'thumbs')
                            and '..' not in rel.parts and (self.root / rel).is_file()]
                # Models first, then catalog, state and obsolete files. Keep old data until reload succeeds.
                ordered = sorted(replacements, key=lambda p: (p == Path(STATE_FILE), p == Path('catalog.json'), p))
                publish_library(self.root, staged, ordered, removals, self._activate)

            for f in downloaded_files:
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass

            with self.lock:
                self._hot_plan = None
                self._update_hot_state(
                    phase='done',
                    done=grand_total,
                    total=grand_total,
                    error='',
                    hasUpdate=False,
                    catalogOnly=False,
                    requiresBaseUpgrade=False,
                    downloadBytes=0,
                    addedModels=0,
                    updatedModels=0,
                    localCatalogVersion=local_state['catalogVersion'],
                    catalogVersion=local_state['catalogVersion'],
                    pendingPatchCount=0,
                    currentItem='',
                )
        except Exception as exc:
            self._update_hot_state(phase='error', error=str(exc))

    # ── Initial Full/Thumbs Install ──────────────────────────────────────

    def _download_archive(self, url: str, cache_path: Path, size: int, item_name: str):
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        offset = cache_path.stat().st_size if cache_path.exists() else 0
        if offset == size:
            return
        if offset > size:
            offset = 0
        request = urllib.request.Request(url, headers={'Range': f'bytes={offset}-'} if offset else {})
        with urllib.request.urlopen(request, timeout=45) as response:
            if response.status == 200:
                offset = 0
            elif response.status != 206 or response.headers.get('Content-Range') != f'bytes {offset}-{size-1}/{size}':
                raise ValueError(tr('下载服务返回了错误的文件范围，请重试。', 'Download server returned an invalid byte range. Please retry.'))
            with cache_path.open('ab' if offset else 'wb') as output:
                self.report('download', offset, size, current_item=item_name)
                while block := response.read(CHUNK):
                    if offset + len(block) > size:
                        raise ValueError(tr('下载文件大小与资源包不符。', 'Downloaded file size does not match package size.'))
                    output.write(block)
                    offset += len(block)
                    self.report('download', offset, size, current_item=item_name)
        if offset != size:
            raise ValueError(tr('下载中断，重试将从已下载的位置继续。', 'Download interrupted. Retry to resume from saved progress.'))

    def _verify_archive(self, cache_path: Path, size: int, expected_digest: str, item_name: str):
        digest = hashlib.sha256()
        with cache_path.open('rb') as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
                self.report('verify', stream.tell(), size, current_item=item_name)
        if digest.hexdigest() != expected_digest:
            cache_path.unlink(missing_ok=True)
            raise ValueError(tr('资源包校验失败，请重新下载。', 'Resource pack checksum failed. Please re-download.'))

    def _stage_archive(self, stage: Path, cache_path: Path, size: int, item_name: str):
        self.report('extract', 0, size, current_item=item_name)
        thumbs_only = item_name == 'thumbs'
        found_thumb = False
        with cache_path.open('rb') as packed, \
                tarfile.open(fileobj=packed, mode='r|xz', bufsize=64 * 1024) as archive:
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('资源包包含无效的文件类型。')
                relative = Path(item.name).relative_to('library')
                if not relative.parts or relative.anchor or '..' in relative.parts:
                    raise ValueError('资源包内的文件路径无效。')
                if thumbs_only and relative.parts[0] != 'thumbs':
                    raise ValueError('缩略图包包含无效的文件路径。')
                if relative.parts[0] not in ('models', 'thumbs') and relative not in (Path('catalog.json'), Path('SOURCES.md')):
                    raise ValueError(f'模型包中存在未识别的文件：{relative}')
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(item) as source, target.open('wb') as output:
                    shutil.copyfileobj(source, output, CHUNK)
                if thumbs_only and relative.parent == Path('thumbs') and relative.suffix == '.webp' and item.size:
                    found_thumb = True
                self.report('extract', packed.tell(), size, current_item=item_name)
        if thumbs_only:
            if not found_thumb:
                raise ValueError('缩略图包缺少可用的缩略图。')
            (stage / 'thumbs' / THUMBS_MARKER).write_text(THUMBS_VERSION + '\n', 'utf-8')
        else:
            index = stage / 'catalog.json'
            if not index.is_file():
                raise ValueError('模型包缺少 catalog.json 索引文件。')
            doc = json.loads(index.read_text('utf-8-sig'))
            _validate_catalog_doc(doc, stage)

    def download(self):
        self._download_archive(URL, self.cache, SIZE, 'models')

    def verify(self):
        self._verify_archive(self.cache, SIZE, DIGEST, 'models')

    def download_thumbs(self):
        self._download_archive(THUMBS_URL, self.thumbs_cache, THUMBS_SIZE, 'thumbs')

    def verify_thumbs(self):
        self._verify_archive(self.thumbs_cache, THUMBS_SIZE, THUMBS_DIGEST, 'thumbs')

    def install(self):
        try:
            outdated = has_legacy_files(self.root) or is_outdated_library(self.catalog)
            need_models = outdated or not models_ready(self.catalog)
            need_thumbs = bool(THUMBS_URL) and (need_models or not thumbs_ready(self.catalog))
            thumbs_only = (not need_models) and need_thumbs
            self.report(
                'download',
                total=THUMBS_SIZE if thumbs_only else SIZE,
                legacy_detected=outdated,
                thumbs_only=thumbs_only,
                current_item='thumbs' if thumbs_only else 'models',
            )
            caches = []
            if need_models:
                self.download()
                self.verify()
                caches.append(self.cache)
            if need_thumbs:
                self.download_thumbs()
                self.verify_thumbs()
                caches.append(self.thumbs_cache)

            if caches:
                self.root.mkdir(parents=True, exist_ok=True)
                state = read_pack_state(self.root, self.catalog)
                with tempfile.TemporaryDirectory(dir=self.root) as temp:
                    staged = Path(temp)
                    if need_models:
                        self._stage_archive(staged, self.cache, SIZE, 'models')
                        state.update(baseVersion=PACK_VERSION, catalogVersion='', catalogSha256='', appliedPatches=[])
                    if need_thumbs:
                        self._stage_archive(staged, self.thumbs_cache, THUMBS_SIZE, 'thumbs')
                        state['thumbsVersion'] = THUMBS_VERSION
                    write_pack_state(staged, state)
                    # Replace only supplied files. Keep unrelated models and user additions intact.
                    replacements = [p.relative_to(staged) for p in staged.rglob('*') if p.is_file()]
                    replacements.sort(key=lambda p: (p == Path(STATE_FILE), p == Path('catalog.json'), p))
                    obsolete = (*LEGACY_FILES, *LEGACY_DIRS) if outdated else ()
                    publish_library(self.root, staged, replacements, obsolete, self._activate)

            for cache in caches:
                try:
                    cache.unlink(missing_ok=True)
                except OSError:
                    pass  # The installed library is usable even if the cache is busy.
            self.report('ready', legacy_detected=False, thumbs_only=False)
        except Exception as error:
            self.report('error', error=str(error))
