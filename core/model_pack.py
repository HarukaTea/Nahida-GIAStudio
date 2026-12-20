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
MANAGED_DIRS = (*LEGACY_DIRS, 'models')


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


def library_ready(catalog) -> bool:
    if is_outdated_library(catalog):
        return False
    if catalog.schema != EXPECTED_SCHEMA:
        return False
    models = [a['glb'] for a in catalog.assets if a.get('glb')]
    return bool(models) and all((catalog.root / model).is_file() for model in models)


def library_phase(catalog) -> str:
    if library_ready(catalog):
        return 'ready'
    if is_outdated_library(catalog):
        return 'outdated'
    return 'missing'


class ModelPack:
    def __init__(self, catalog, data_dir, activate):
        self.catalog = catalog
        self.root = catalog.install_root.resolve()
        self.cache = data_dir / '.runtime' / 'NahidaGIAStudio-7.3.0-261220.tar.xz.part'
        self.activate = activate
        self.lock = threading.RLock()
        self.state = None

    def report(self, phase, done=0, total=0, error='', legacy_detected=None):
        with self.lock:
            if legacy_detected is None:
                legacy_detected = bool(self.state.get('legacyDetected')) if self.state else False
            self.state = dict(
                phase=phase,
                done=done,
                total=total,
                error=error,
                directory=str(self.root),
                packVersion=PACK_VERSION,
                size=SIZE,
                legacyDetected=legacy_detected,
            )

    def status(self):
        with self.lock:
            if self.state is None:
                phase = library_phase(self.catalog)
                self.report(phase, legacy_detected=(phase == 'outdated'))
            return self.state.copy()

    def start(self):
        with self.lock:
            current = self.status()
            if current['phase'] in ('missing', 'outdated', 'error'):
                legacy = current['phase'] == 'outdated' or has_legacy_files(self.root) or is_outdated_library(self.catalog)
                self.report('cleanup' if legacy else 'download', total=SIZE, legacy_detected=legacy)
                threading.Thread(target=self.install, daemon=True).start()
            return self.status()

    def cleanup_old_library(self):
        """Remove legacy v1 or outdated v2 library files inside self.root before installing."""
        if not self.root.is_dir():
            return
        targets = [self.root / name for name in (*MANAGED_FILES, *MANAGED_DIRS) if (self.root / name).exists()]
        if not targets:
            return
        self.report('cleanup', 0, len(targets), legacy_detected=True)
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
            self.report('cleanup', index, len(targets), legacy_detected=True)
        self.activate(self.root)

    def download(self):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        offset = self.cache.stat().st_size if self.cache.exists() else 0
        if offset == SIZE:
            return
        if offset > SIZE:
            offset = 0
        request = urllib.request.Request(URL, headers={'Range': f'bytes={offset}-'} if offset else {})
        with urllib.request.urlopen(request, timeout=45) as response:
            if response.status == 200:
                offset = 0
            elif response.status != 206 or response.headers.get('Content-Range') != f'bytes {offset}-{SIZE-1}/{SIZE}':
                raise ValueError('下载服务返回了错误的文件范围，请重试。')
            with self.cache.open('ab' if offset else 'wb') as output:
                self.report('download', offset, SIZE)
                while block := response.read(CHUNK):
                    if offset + len(block) > SIZE:
                        raise ValueError('下载文件大小与资源包不符。')
                    output.write(block)
                    offset += len(block)
                    self.report('download', offset, SIZE)
        if offset != SIZE:
            raise ValueError('下载中断，重试将从已下载的位置继续。')

    def verify(self):
        digest = hashlib.sha256()
        with self.cache.open('rb') as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
                self.report('verify', stream.tell(), SIZE)
        if digest.hexdigest() != DIGEST:
            self.cache.unlink()
            raise ValueError('资源包校验失败，请重新下载。')

    def unpack(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.report('extract', 0, SIZE)
        with tempfile.TemporaryDirectory(dir=self.root) as stage, self.cache.open('rb') as packed, \
                tarfile.open(fileobj=packed, mode='r|xz', bufsize=64 * 1024) as archive:
            staged_indexes = {}
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('资源包包含无效的文件类型。')
                relative = Path(item.name).relative_to('library')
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
                self.report('extract', packed.tell(), SIZE)
            # Publish the index file(s) last once every model is in place.
            for name, partial in staged_indexes.items():
                os.replace(partial, self.root / name)

    def install(self):
        try:
            if has_legacy_files(self.root) or is_outdated_library(self.catalog):
                self.cleanup_old_library()
            self.download()
            self.verify()
            self.unpack()
            self.activate(self.root)
            try:
                self.cache.unlink(missing_ok=True)
            except OSError:
                pass  # The installed library is usable even if the cache is busy.
            self.report('ready', legacy_detected=False)
        except Exception as error:
            self.report('error', error=str(error))
