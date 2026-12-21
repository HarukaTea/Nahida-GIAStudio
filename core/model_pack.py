"""Install and upgrade the versioned desktop model library from its pinned distribution."""
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from pathlib import Path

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

CHUNK = 1024 * 1024

LEGACY_FILES = (
    'inventory.json',
    'master-verification.json',
    'ASSET-MANIFEST.json',
    'asset-pack.json',
    '来源与转换说明.md',
)
LEGACY_DIRS = ('assets',)
MANAGED_FILES = (*LEGACY_FILES, 'catalog.json', 'SOURCES.md')
MANAGED_DIRS = (*LEGACY_DIRS, 'models', 'thumbs')


def has_legacy_files(root: Path) -> bool:
    if not root.is_dir():
        return False
    return any((root / name).exists() for name in (*LEGACY_FILES, *LEGACY_DIRS))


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
        if doc.get('gameVersion') != EXPECTED_GAME_VERSION:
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


class ModelPack:
    def __init__(self, catalog, data_dir, activate):
        self.catalog = catalog
        self.root = catalog.install_root.resolve()
        self.cache = data_dir / '.runtime' / f'NahidaGIAStudio-{PACK_VERSION}.tar.xz.part'
        self.thumbs_cache = data_dir / '.runtime' / f'NahidaGIAStudio-thumbs-{THUMBS_VERSION}.tar.xz.part'
        self.activate = activate
        self.lock = threading.RLock()
        self.state = None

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
            return self.state.copy()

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
            if need_models:
                self.download()
                self.verify()
                self.unpack()
                self._activate()
                try:
                    self.cache.unlink(missing_ok=True)
                except OSError:
                    pass  # The installed library is usable even if the cache is busy.
            if need_thumbs:
                self.download_thumbs()
                self.verify_thumbs()
                self.unpack_thumbs()
                self._activate()
                try:
                    self.thumbs_cache.unlink(missing_ok=True)
                except OSError:
                    pass
            self.report('ready', legacy_detected=False, thumbs_only=False)
        except Exception as error:
            self.report('error', error=str(error))
