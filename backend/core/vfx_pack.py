"""Download, verify, and unpack the Miliastra VFX library resource pack."""
from __future__ import annotations

import hashlib
import json
import os
import tarfile
import tempfile
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .branding import TOOL, VERSION, environment
from .i18n import current_lang, lang_context, tr
from .library_files import publish_library
from .vfx_library import VfxLibrary

VFX_PACK_VERSION = '7.3.0-261228'
VFX_EXPECTED_SCHEMA = 'genshin-vfx-library/1'
VFX_EXPECTED_GAME_VERSION = '7.3'
VFX_URL = 'https://haruka.cn-nb1.rains3.com/NahidaGIAStudio/NahidaGIAStudio-vfx-7.3.0-261228.tar.xz'
VFX_SIZE = 68686720
VFX_DIGEST = '17629b5cffbeb9ef6614cfc4da53a06f3e02a3fb834317ef98891ec37cfa06b5'
VFX_EXPECTED_READY_EFFECTS = 3549
VFX_EXPECTED_THUMBS = 3569
VFX_STATE_FILE = '.vfx-pack-state.json'
VFX_STATE_SCHEMA = 'nahidagia-vfx-pack-state/1'
USER_AGENT = f'{TOOL}/{VERSION}'
CHUNK = 1024 * 1024


def vfx_library_ready(library) -> bool:
    if not library:
        return False
    stats = getattr(library, 'stats', None) or {}
    if not stats.get('available') or int(stats.get('readyEffects') or 0) <= 0:
        return False
    root = Path(library.root)
    return (root / 'catalog.json').is_file() and (root / 'effects').is_dir()


def read_vfx_pack_state(root: Path, library=None) -> dict:
    state_path = root / VFX_STATE_FILE
    if state_path.is_file():
        try:
            raw = json.loads(state_path.read_text('utf-8-sig'))
            if isinstance(raw, dict):
                return {
                    'schema': VFX_STATE_SCHEMA,
                    'packVersion': str(raw.get('packVersion') or ''),
                    'updatedAt': raw.get('updatedAt'),
                }
        except (OSError, ValueError):
            pass
    inferred = VFX_PACK_VERSION if vfx_library_ready(library) else ''
    return {
        'schema': VFX_STATE_SCHEMA,
        'packVersion': inferred,
        'updatedAt': None,
    }


def write_vfx_pack_state(root: Path, version: str):
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        'schema': VFX_STATE_SCHEMA,
        'packVersion': str(version or ''),
        'updatedAt': datetime.now(timezone.utc).isoformat(),
    }
    target = root / VFX_STATE_FILE
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    os.replace(tmp, target)


class VfxPack:
    def __init__(self, library, data_dir: Path, activate, *, url: str | None = None, size: int | None = None, digest: str | None = None):
        self.library = library
        self.data_dir = Path(data_dir).resolve()
        self.root = (
            Path(library.root).resolve()
            if vfx_library_ready(library)
            else (self.data_dir / 'vfx_library').resolve()
        )
        self.url = self._resolve_url(url)
        self.size = VFX_SIZE if size is None else int(size)
        self.digest = VFX_DIGEST if digest is None else str(digest).strip().lower()
        self.cache = self.data_dir / '.runtime' / f'NahidaGIAStudio-vfx-{VFX_PACK_VERSION}.tar.xz.part'
        self.activate = activate
        self.lock = threading.RLock()
        self.state: dict | None = None

    def _resolve_url(self, explicit: str | None) -> str:
        if explicit is not None:
            return explicit.strip()
        env_url = environment('VFX_PACK_URL')
        if env_url:
            return env_url.strip()
        cfg = self.data_dir / 'config.local.json'
        if cfg.is_file():
            try:
                val = json.loads(cfg.read_text('utf-8-sig')).get('vfxPackUrl')
                if isinstance(val, str) and val.strip():
                    return val.strip()
            except (OSError, ValueError):
                pass
        return VFX_URL

    def _activate(self):
        updated = self.activate(self.root)
        if not vfx_library_ready(updated if updated is not None else self.library):
            raise ValueError(tr('特效库激活失败，请检查安装目录。', 'Failed to activate VFX library. Check the install folder.'))
        if updated is not None:
            self.library = updated

    def report(self, phase: str, done: int = 0, total: int = 0, error: str = ''):
        with self.lock:
            self.state = {
                'phase': phase,
                'done': int(done),
                'total': int(total),
                'error': str(error or ''),
                'directory': str(self.root),
                'packVersion': VFX_PACK_VERSION,
                'gameVersion': VFX_EXPECTED_GAME_VERSION,
                'size': self.size,
                'expectedEffects': VFX_EXPECTED_READY_EFFECTS,
                'expectedThumbs': VFX_EXPECTED_THUMBS,
            }

    def status(self) -> dict:
        with self.lock:
            if self.state is None or self.state['phase'] in ('missing', 'ready'):
                ready = vfx_library_ready(self.library)
                root = Path(self.library.root).resolve() if ready else self.data_dir / 'vfx_library'
                phase = 'ready' if ready else 'missing'
                if self.state is None or self.state['phase'] != phase or self.root != root:
                    self.root = root
                    self.report(phase)
            res = dict(self.state)
            res['packState'] = read_vfx_pack_state(self.root, self.library)
            res['stats'] = dict(getattr(self.library, 'stats', None) or {})
            if res['phase'] == 'missing':
                res['error'] = res['stats'].get('loadError', '')
            return res

    def start(self) -> dict:
        with self.lock:
            current = self.status()
            if current['phase'] in ('missing', 'error'):
                self.root = (self.data_dir / 'vfx_library').resolve()
                self.report('download', done=0, total=self.size)
                lang = current_lang()
                threading.Thread(target=self._install_lang, args=(lang,), daemon=True).start()
            return self.status()

    def _install_lang(self, lang: str):
        with lang_context(lang):
            self.install()

    def _download(self):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        offset = self.cache.stat().st_size if self.cache.exists() else 0
        if offset == self.size:
            return
        if offset > self.size:
            offset = 0
        headers = {'User-Agent': USER_AGENT}
        if offset:
            headers['Range'] = f'bytes={offset}-'
        req = urllib.request.Request(self.url, headers=headers)
        with urllib.request.urlopen(req, timeout=45) as resp:
            if resp.status == 200:
                offset = 0
            elif resp.status != 206 or resp.headers.get('Content-Range') != f'bytes {offset}-{self.size - 1}/{self.size}':
                raise ValueError(tr('VFX 资源包下载服务返回了错误的文件范围，请重试。', 'VFX download server returned an invalid byte range. Please retry.'))
            with self.cache.open('ab' if offset else 'wb') as out:
                self.report('download', offset, self.size)
                while block := resp.read(CHUNK):
                    if offset + len(block) > self.size:
                        raise ValueError(tr('VFX 资源包大小与预期不符。', 'VFX resource pack size mismatch.'))
                    out.write(block)
                    offset += len(block)
                    self.report('download', offset, self.size)
        if offset != self.size:
            raise ValueError(tr('VFX 资源包下载中断，重试将从断点继续。', 'VFX resource pack download interrupted. Retry to resume.'))

    def _verify(self):
        digest = hashlib.sha256()
        with self.cache.open('rb') as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
                self.report('verify', stream.tell(), self.size)
        if self.digest and digest.hexdigest() != self.digest:
            self.cache.unlink(missing_ok=True)
            raise ValueError(tr('VFX 资源包 SHA-256 校验失败，请重新下载。', 'VFX resource pack SHA-256 verification failed. Please re-download.'))

    def _unpack(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.report('extract', 0, self.size)
        with tempfile.TemporaryDirectory(dir=self.root) as stage, self.cache.open('rb') as packed, \
                tarfile.open(fileobj=packed, mode='r|xz', bufsize=64 * 1024) as archive:
            staged = Path(stage)
            pending = []
            for item in archive:
                if item.isdir():
                    continue
                if not item.isfile():
                    raise ValueError('VFX 资源包包含无效的文件类型。')
                rel = Path(item.name)
                if rel.parts and rel.parts[0] in ('vfx_library', 'library'):
                    rel = Path(*rel.parts[1:])
                if not rel.parts:
                    continue
                if rel.anchor or '..' in rel.parts:
                    raise ValueError(f'VFX 资源包包含非法路径：{item.name}')
                target = (self.root / rel).resolve()
                if not target.is_relative_to(self.root) or target == self.root:
                    raise ValueError(f'VFX 资源包包含非法路径：{item.name}')
                partial = staged / rel
                partial.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(item) as src, partial.open('xb') as out:
                    while chunk := src.read(CHUNK):
                        out.write(chunk)
                if rel not in (Path('catalog.json'), Path(VFX_STATE_FILE)):
                    pending.append(rel)
                self.report('extract', packed.tell(), self.size)
            staged_catalog = staged / 'catalog.json'
            if not staged_catalog.is_file():
                raise ValueError('VFX 资源包缺少 catalog.json 索引文件。')
            # Validate against the staged files alone, never an older installation.
            candidate = VfxLibrary(self.data_dir, root=staged)
            if candidate.schema != VFX_EXPECTED_SCHEMA or not vfx_library_ready(candidate):
                raise ValueError('VFX 资源包索引格式无效或缺少可播放的特效文件。')
            for row in candidate.effects:
                if not row['hasVfx']:
                    continue
                filename = row['effectName'] + '.vfx.json'
                effect = candidate.resolve_asset_file('effects', filename)
                package = json.loads(effect.read_text('utf-8'))
                if not isinstance(package, dict) or not isinstance(package.get('root'), dict):
                    raise ValueError(f'特效文件缺少有效的根节点：{filename}')
            write_vfx_pack_state(staged, VFX_PACK_VERSION)
            pending.extend((Path('catalog.json'), Path(VFX_STATE_FILE)))
            publish_library(self.root, staged, pending, (), self._activate)

    def install(self):
        try:
            self._download()
            self._verify()
            self._unpack()
            try:
                self.cache.unlink(missing_ok=True)
            except OSError:
                pass
            self.report('ready', done=self.size, total=self.size)
        except Exception as exc:
            self.report('error', error=str(exc))
