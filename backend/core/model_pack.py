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
from .updater import is_newer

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
MANAGED_FILES = (*LEGACY_FILES, 'catalog.json', 'SOURCES.md', STATE_FILE)
MANAGED_DIRS = (*LEGACY_DIRS, 'models', 'thumbs')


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
        'appliedPatches': list(dict.fromkeys(str(x) for x in (state.get('appliedPatches') or []) if x)),
        'updatedAt': datetime.now(timezone.utc).isoformat(),
    }
    target = root / STATE_FILE
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    os.replace(tmp, target)


def _safe_id(value: str) -> str:
    cleaned = ''.join(ch if ch.isalnum() or ch in '._-' else '_' for ch in str(value or ''))
    return cleaned.strip('._') or 'item'


def _normalize_digest(raw: str | None) -> str:
    val = str(raw or '').strip().lower().removeprefix('sha256:').strip()
    return val if len(val) == 64 and all(c in '0123456789abcdef' for c in val) else ''


def _validate_catalog_doc(doc, library_root: Path):
    if not isinstance(doc, dict):
        raise ValueError('索引文件格式无效：根节点必须是 JSON 对象。')
    if doc.get('schema') != EXPECTED_SCHEMA:
        raise ValueError(f"不支持的素材索引规范：{doc.get('schema')}")
    assets = doc.get('assets')
    if not isinstance(assets, list) or not assets:
        raise ValueError('索引文件缺少有效的模型清单。')
    missing: list[str] = []
    resolved_root = library_root.resolve()
    for item in assets:
        if not isinstance(item, dict):
            continue
        rel = item.get('file') or item.get('glb')
        if not rel:
            continue
        target = (resolved_root / rel).resolve()
        if not target.is_relative_to(resolved_root) or not target.is_file():
            missing.append(str(rel))
            if len(missing) >= 5:
                break
    if missing:
        raise ValueError(f'新索引引用了本机缺失的模型文件（如 {missing[0]}），已取消替换以保护现有素材库。')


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
        if cver and curl and cver != local_catalog:
            catalog_update = {
                'version': cver,
                'url': curl,
                'size': int(remote_catalog.get('size') or 0),
                'sha256': _normalize_digest(remote_catalog.get('sha256')),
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
        self.state = None
        self._manifest_cache = self._load_manifest_cache()
        self._hot_plan: dict | None = None
        self.hot_state: dict = {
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
                if isinstance(raw, dict):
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
                    'cleanup' if legacy else 'download',
                    total=THUMBS_SIZE if thumbs_only else SIZE,
                    legacy_detected=legacy,
                    thumbs_only=thumbs_only,
                    current_item='thumbs' if thumbs_only else 'models',
                )
                threading.Thread(target=self.install, daemon=True).start()
            return self.status()

    # ── Route 1 Hot-Update Check & Atomic Apply ──────────────────────────

    def _fetch_manifest(self) -> dict:
        if not self.manifest_url:
            raise ValueError('未配置素材库更新清单地址。')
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
                self._manifest_cache['manifest'] = doc
                if new_etag:
                    self._manifest_cache['etag'] = new_etag.strip()
                self._manifest_cache['checkedAt'] = datetime.now(timezone.utc).isoformat()
                self._save_manifest_cache()
                return doc
        except urllib.error.HTTPError as exc:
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
        with self.lock:
            if self.hot_state['phase'] in ('downloading', 'verifying', 'applying'):
                return self.status()
            if not library_ready(self.catalog):
                self._update_hot_state(phase='idle', hasUpdate=False, error='')
                return self.status()
            if not self.manifest_url:
                self._update_hot_state(phase='up-to-date', hasUpdate=False, error='')
                return self.status()
            self._update_hot_state(phase='checking', error='')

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
                    self._update_hot_state(phase='error', error=f'检查素材库更新失败（HTTP {exc.code}）。')
                return self.status()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            with self.lock:
                self._update_hot_state(phase='error', error=f'无法连接素材库更新源：{exc}')
                return self.status()

    def start_hot_update(self) -> dict:
        with self.lock:
            if self.hot_state['phase'] in ('downloading', 'verifying', 'applying'):
                return self.status()
            if not library_ready(self.catalog):
                raise ValueError('本地素材库尚未就绪，请先完成基础素材库安装。')
            if not self._hot_plan or not self._hot_plan.get('hasUpdate'):
                raise ValueError('当前没有可应用的素材库热更新。')
            plan = json.loads(json.dumps(self._hot_plan))
            self._update_hot_state(
                phase='downloading',
                done=0,
                total=int(plan.get('downloadBytes') or 0),
                error='',
                currentItem='patch' if plan.get('pendingPatches') else 'catalog',
            )
            threading.Thread(target=self.apply_hot_update, args=(plan,), daemon=True).start()
            return self.status()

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
                raise ValueError(f'素材热更新下载失败（HTTP {resp.status}）。')
            content_len = resp.headers.get('Content-Length')
            item_total = expected_size or ((offset + int(content_len)) if content_len and content_len.isdigit() else 0)
            eff_total = max(grand_total, base_done + item_total)
            with part_path.open('ab' if offset else 'wb') as out:
                self._update_hot_state(phase='downloading', done=base_done + offset, total=eff_total, currentItem=item_label)
                while block := resp.read(CHUNK):
                    out.write(block)
                    offset += len(block)
                    if expected_size and offset > expected_size:
                        raise ValueError('素材热更新文件大小超出预期。')
                    self._update_hot_state(
                        phase='downloading',
                        done=base_done + offset,
                        total=max(eff_total, base_done + offset),
                        currentItem=item_label,
                    )
        if expected_size and offset != expected_size:
            raise ValueError('素材热更新下载中断，点击重试将从断点继续。')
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
            raise ValueError(f'素材热更新校验失败（{item_label} SHA-256 不匹配），未修改本地素材库。')

    def _apply_patch_archive(self, archive_path: Path) -> Path | None:
        """Extract patch models/thumbs into library/ safely; return staged catalog.json path if present."""
        self.root.mkdir(parents=True, exist_ok=True)
        staged_catalog_bytes: bytes | None = None
        with tempfile.TemporaryDirectory(dir=self.root) as stage, archive_path.open('rb') as packed, \
                tarfile.open(fileobj=packed, mode='r|xz', bufsize=64 * 1024) as archive:
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('增量补丁包含无效的文件类型。')
                rel = Path(item.name)
                if rel.parts and rel.parts[0] == 'library':
                    rel = rel.relative_to('library')
                target = (self.root / rel).resolve()
                if not target.is_relative_to(self.root) or target == self.root:
                    raise ValueError(f'增量补丁包含非法路径：{item.name}')
                if rel == Path('catalog.json'):
                    with archive.extractfile(item) as src:
                        staged_catalog_bytes = src.read()
                    continue
                if rel.parts[0] not in ('models', 'thumbs') and rel != Path('SOURCES.md'):
                    raise ValueError(f'增量补丁包含不允许覆盖的文件：{rel}')
                target.parent.mkdir(parents=True, exist_ok=True)
                partial = Path(stage) / 'entry'
                with archive.extractfile(item) as src, partial.open('wb') as out:
                    shutil.copyfileobj(src, out, CHUNK)
                os.replace(partial, target)
        if staged_catalog_bytes is not None:
            cat_tmp = self.root / '.catalog.patch.tmp'
            cat_tmp.write_bytes(staged_catalog_bytes)
            return cat_tmp
        return None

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
        staged_patch_catalog: Path | None = None
        try:
            self.hot_dir.mkdir(parents=True, exist_ok=True)
            pending_patches = list(plan.get('pendingPatches') or [])
            catalog_update = plan.get('catalogUpdate')
            grand_total = int(plan.get('downloadBytes') or 0)
            done_so_far = 0

            # Phase 1: Download & SHA-256 verify EVERYTHING before touching library/
            patch_files: list[tuple[dict, Path]] = []
            for patch in pending_patches:
                pid = _safe_id(patch['id'])
                dest = self.hot_dir / f'patch-{pid}.tar.xz'
                self._download_hot_file(patch['url'], dest, int(patch.get('size') or 0), done_so_far, grand_total, f"patch:{patch['id']}")
                self._verify_file_sha256(dest, patch.get('sha256') or '', f"patch:{patch['id']}")
                done_so_far += dest.stat().st_size
                patch_files.append((patch, dest))
                downloaded_files.append(dest)

            catalog_file: Path | None = None
            if catalog_update:
                cver = _safe_id(catalog_update['version'])
                ext = '.json.xz' if catalog_update['url'].lower().endswith('.xz') else '.json'
                dest = self.hot_dir / f'catalog-{cver}{ext}'
                self._download_hot_file(catalog_update['url'], dest, int(catalog_update.get('size') or 0), done_so_far, grand_total, f"catalog:{catalog_update['version']}")
                self._verify_file_sha256(dest, catalog_update.get('sha256') or '', f"catalog:{catalog_update['version']}")
                catalog_file = dest
                downloaded_files.append(dest)

            # Phase 2: Apply verified patch archives (models & thumbs first, catalog held back)
            self._update_hot_state(phase='applying', currentItem='apply')
            local_state = read_pack_state(self.root, self.catalog)
            pending_removals: list[str] = []
            applied_now: list[str] = []
            for patch, archive_path in patch_files:
                self._update_hot_state(phase='applying', currentItem=f"patch:{patch['id']}")
                maybe_cat = self._apply_patch_archive(archive_path)
                if maybe_cat is not None:
                    if staged_patch_catalog is not None and staged_patch_catalog.exists():
                        staged_patch_catalog.unlink(missing_ok=True)
                    staged_patch_catalog = maybe_cat
                applied_now.append(patch['id'])
                pending_removals.extend(patch.get('remove') or [])

            # Phase 3: Validate new catalog.json against disk files BEFORE atomic publish
            new_catalog_bytes: bytes | None = None
            if catalog_file is not None:
                new_catalog_bytes = self._decode_catalog_artifact(catalog_file)
            elif staged_patch_catalog is not None and staged_patch_catalog.is_file():
                new_catalog_bytes = staged_patch_catalog.read_bytes()

            referenced_files: set[Path] = set()
            if new_catalog_bytes is not None:
                doc = json.loads(new_catalog_bytes.decode('utf-8-sig'))
                _validate_catalog_doc(doc, self.root)
                for item in doc.get('assets', []):
                    rel = item.get('file') or item.get('glb')
                    if rel:
                        referenced_files.add((self.root / rel).resolve())
                cat_tmp = self.root / '.catalog.next.tmp'
                cat_tmp.write_bytes(new_catalog_bytes)
                os.replace(cat_tmp, self.root / 'catalog.json')
                if catalog_update:
                    local_state['catalogVersion'] = catalog_update['version']
            for pid in applied_now:
                if pid not in local_state['appliedPatches']:
                    local_state['appliedPatches'].append(pid)

            # Phase 4: Remove obsolete files strictly AFTER new catalog is published & never delete referenced files
            if pending_removals:
                resolved_root = self.root.resolve()
                for rel_str in pending_removals:
                    rel = Path(rel_str)
                    if not rel.parts or rel.parts[0] not in ('models', 'thumbs'):
                        continue
                    target = (resolved_root / rel).resolve()
                    if not target.is_relative_to(resolved_root) or target in referenced_files:
                        continue
                    if target.is_file():
                        target.unlink(missing_ok=True)

            if not local_state.get('baseVersion'):
                local_state['baseVersion'] = PACK_VERSION
            if not local_state.get('thumbsVersion') and thumbs_ready(self.catalog):
                local_state['thumbsVersion'] = THUMBS_VERSION
            write_pack_state(self.root, local_state)

            # Phase 5: Hot-reload in-memory Catalog immediately
            self._activate()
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
        finally:
            if staged_patch_catalog is not None and staged_patch_catalog.exists():
                staged_patch_catalog.unlink(missing_ok=True)

    # ── Initial Full/Thumbs Install ──────────────────────────────────────

    def cleanup_old_library(self):
        """Remove legacy v1 or outdated v2 library files inside self.root before installing."""
        if not self.root.is_dir():
            return
        targets = [self.root / name for name in (*MANAGED_FILES, *MANAGED_DIRS) if (self.root / name).exists()]
        if not targets:
            return
        self.report('cleanup', 0, len(targets), legacy_detected=True, thumbs_only=False, current_item='models')
        for index, target in enumerate(targets, 1):
            resolved = target.resolve()
            if not resolved.is_relative_to(self.root) or resolved == self.root:
                continue
            if target.is_symlink():
                target.unlink(missing_ok=True)
            elif target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
            self.report('cleanup', index, len(targets), legacy_detected=True, thumbs_only=False, current_item='models')
        self._activate()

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
                raise ValueError('下载服务返回了错误的文件范围，请重试。')
            with cache_path.open('ab' if offset else 'wb') as output:
                self.report('download', offset, size, current_item=item_name)
                while block := response.read(CHUNK):
                    if offset + len(block) > size:
                        raise ValueError('下载文件大小与资源包不符。')
                    output.write(block)
                    offset += len(block)
                    self.report('download', offset, size, current_item=item_name)
        if offset != size:
            raise ValueError('下载中断，重试将从已下载的位置继续。')

    def _verify_archive(self, cache_path: Path, size: int, expected_digest: str, item_name: str):
        digest = hashlib.sha256()
        with cache_path.open('rb') as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
                self.report('verify', stream.tell(), size, current_item=item_name)
        if digest.hexdigest() != expected_digest:
            cache_path.unlink(missing_ok=True)
            raise ValueError('资源包校验失败，请重新下载。')

    def _unpack_archive(self, cache_path: Path, size: int, item_name: str, *, thumbs_only_prefix: bool = False):
        self.root.mkdir(parents=True, exist_ok=True)
        self.report('extract', 0, size, current_item=item_name)
        with tempfile.TemporaryDirectory(dir=self.root) as stage, cache_path.open('rb') as packed, \
                tarfile.open(fileobj=packed, mode='r|xz', bufsize=64 * 1024) as archive:
            staged_indexes = {}
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('资源包包含无效的文件类型。')
                relative = Path(item.name).relative_to('library')
                if thumbs_only_prefix and (not relative.parts or relative.parts[0] != 'thumbs'):
                    raise ValueError('缩略图包包含无效的文件路径。')
                target = (self.root / relative).resolve()
                if not target.is_relative_to(self.root) or target == self.root:
                    raise ValueError('资源包内的文件路径无效。')
                target.parent.mkdir(parents=True, exist_ok=True)
                is_index = relative in (Path('catalog.json'), Path('inventory.json'))
                partial = (Path(stage) / relative.name) if is_index else (Path(stage) / 'entry')
                with archive.extractfile(item) as source, partial.open('wb') as output:
                    shutil.copyfileobj(source, output, CHUNK)
                if is_index:
                    staged_indexes[relative.name] = partial
                else:
                    os.replace(partial, target)
                self.report('extract', packed.tell(), size, current_item=item_name)
            # Publish the index file(s) last once every model is in place.
            for name, partial in staged_indexes.items():
                os.replace(partial, self.root / name)
            if thumbs_only_prefix:
                thumbs_dir = self.root / 'thumbs'
                thumbs_dir.mkdir(parents=True, exist_ok=True)
                marker_tmp = Path(stage) / THUMBS_MARKER
                marker_tmp.write_text(THUMBS_VERSION + '\n', 'utf-8')
                os.replace(marker_tmp, thumbs_dir / THUMBS_MARKER)

    def download(self):
        self._download_archive(URL, self.cache, SIZE, 'models')

    def verify(self):
        self._verify_archive(self.cache, SIZE, DIGEST, 'models')

    def unpack(self):
        self._unpack_archive(self.cache, SIZE, 'models', thumbs_only_prefix=False)

    def download_thumbs(self):
        self._download_archive(THUMBS_URL, self.thumbs_cache, THUMBS_SIZE, 'thumbs')

    def verify_thumbs(self):
        self._verify_archive(self.thumbs_cache, THUMBS_SIZE, THUMBS_DIGEST, 'thumbs')

    def unpack_thumbs(self):
        self._unpack_archive(self.thumbs_cache, THUMBS_SIZE, 'thumbs', thumbs_only_prefix=True)

    def install(self):
        try:
            outdated = has_legacy_files(self.root) or is_outdated_library(self.catalog)
            if outdated:
                self.cleanup_old_library()
            need_models = outdated or not models_ready(self.catalog)
            need_thumbs = bool(THUMBS_URL) and (need_models or not thumbs_ready(self.catalog))
            thumbs_only = (not need_models) and need_thumbs
            self.report(
                'download',
                done=0,
                total=THUMBS_SIZE if thumbs_only else SIZE,
                legacy_detected=outdated,
                thumbs_only=thumbs_only,
                current_item='thumbs' if thumbs_only else 'models',
            )
            state = read_pack_state(self.root, self.catalog)
            if need_models:
                self.download()
                self.verify()
                self.unpack()
                state['baseVersion'] = PACK_VERSION
                state['catalogVersion'] = ''
                state['appliedPatches'] = []
                write_pack_state(self.root, state)
                self._activate()
                try:
                    self.cache.unlink(missing_ok=True)
                except OSError:
                    pass  # The installed library is usable even if the cache is busy.
            if need_thumbs:
                self.download_thumbs()
                self.verify_thumbs()
                self.unpack_thumbs()
                state['thumbsVersion'] = THUMBS_VERSION
                write_pack_state(self.root, state)
                self._activate()
                try:
                    self.thumbs_cache.unlink(missing_ok=True)
                except OSError:
                    pass
            self.report('ready', legacy_detected=False, thumbs_only=False)
        except Exception as error:
            self.report('error', error=str(error))
