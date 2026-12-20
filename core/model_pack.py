"""Install the versioned desktop model library from its pinned distribution."""
import hashlib
import os
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from pathlib import Path

URL = 'https://haruka.cn-nb1.rains3.com/Haruka/NahidaGIAStudio-7.3.0-261220.tar.xz'
SIZE = 601629024
DIGEST = 'a47c2d014de6621dd4603fa3b67c81a36687ba6c48ee6fb164f2499bee17ed77'
CHUNK = 1024 * 1024


def library_ready(catalog):
    models = [a['glb'] for a in catalog.assets if a.get('glb')]
    return bool(models) and all((catalog.root / model).is_file() for model in models)


class ModelPack:
    def __init__(self, catalog, data_dir, activate):
        self.catalog = catalog
        self.root = catalog.install_root.resolve()
        self.cache = data_dir / '.runtime' / 'NahidaGIAStudio-7.3.0-261220.tar.xz.part'
        self.activate = activate
        self.lock = threading.RLock()
        self.state = None

    def report(self, phase, done=0, total=0, error=''):
        with self.lock:
            self.state = dict(phase=phase, done=done, total=total, error=error, directory=str(self.root))

    def status(self):
        with self.lock:
            if self.state is None:
                self.report('ready' if library_ready(self.catalog) else 'missing')
            return self.state.copy()

    def start(self):
        with self.lock:
            if self.status()['phase'] in ('missing', 'error'):
                self.report('download', total=SIZE)
                threading.Thread(target=self.install, daemon=True).start()
            return self.status()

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
            self.download()
            self.verify()
            self.unpack()
            self.activate(self.root)
            try:
                self.cache.unlink(missing_ok=True)
            except OSError:
                pass  # The installed library is usable even if the cache is busy.
            self.report('ready')
        except Exception as error:
            self.report('error', error=str(error))
