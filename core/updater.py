"""Starward-inspired active update checker and Windows desktop self-updater.

Python 3.10+, standard library only.
Checks GitHub Releases (or a configured mirror), respects preview channel and
ignored-version settings, downloads and verifies release ZIPs, and hands off
atomic in-place replacement + relaunch while preserving user data directories.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .branding import TOOL, VERSION, environment

DEFAULT_REPO = 'HarukaTea/Nahida-GIAStudio'
CHUNK = 256 * 1024
USER_AGENT = f'{TOOL}/{VERSION}'
PRESERVED_ROOT_ENTRIES = frozenset({'library', 'projects', 'exports', '.runtime', 'config.local.json'})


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

    # Compact 6-digit YYMMDD build version (e.g. 261220 -> (26, 12, 20))
    if re.fullmatch(r'\d{6}', core):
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
    return {
        'version': tag,
        'name': str(raw.get('name') or tag),
        'isPrerelease': bool(raw.get('prerelease', False)),
        'publishedAt': str(raw.get('published_at') or ''),
        'releaseNotes': str(raw.get('body') or '').strip(),
        'htmlUrl': str(raw.get('html_url') or ''),
        'downloadUrl': str((asset or {}).get('browser_download_url') or raw.get('downloadUrl') or ''),
        'assetName': str((asset or {}).get('name') or raw.get('assetName') or ''),
        'assetSize': int((asset or {}).get('size') or raw.get('assetSize') or 0),
        'sha256': sha256,
    }


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', name).strip('._')
    return cleaned or 'NahidaGIAStudio-update.zip'


class AppUpdater:
    """Manages active release checks, user update preferences, download, and self-update handoff."""

    def __init__(self, data_dir: Path, current_version: str | None = None, repo: str | None = None):
        self.data_dir = Path(data_dir).resolve()
        self.current_version = (current_version or VERSION or 'dev').strip()
        self.settings_path = self.data_dir / 'projects' / 'update-settings.json'
        self.updates_dir = self.data_dir / '.runtime' / 'updates'
        self.lock = threading.RLock()
        self.repo = self._resolve_repo(repo)
        self.custom_url = environment('UPDATE_URL')
        self.settings = self._load_settings()
        self.release: dict | None = None
        self.downloaded_file: Path | None = None
        self.phase = 'idle'
        self.done = 0
        self.total = 0
        self.error = ''
        self.ignored_active = False

    def _resolve_repo(self, explicit: str | None) -> str:
        if explicit:
            return explicit.strip()
        env_repo = environment('UPDATE_REPO')
        if env_repo:
            return env_repo.strip()
        cfg = self.data_dir / 'config.local.json'
        if cfg.is_file():
            try:
                val = json.loads(cfg.read_text('utf-8-sig')).get('updateRepo')
                if isinstance(val, str) and val.strip():
                    return val.strip()
            except (OSError, ValueError):
                pass
        return DEFAULT_REPO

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

    def _save_settings(self):
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), 'utf-8')
        tmp.replace(self.settings_path)

    def can_self_update(self) -> bool:
        return os.name == 'nt' and (self.data_dir / 'NahidaGIAStudio.exe').is_file()

    def status(self) -> dict:
        with self.lock:
            return {
                'currentVersion': self.current_version,
                'repo': self.repo,
                'releasesUrl': f'https://github.com/{self.repo}/releases',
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
            if 'autoCheck' in data:
                if not isinstance(data['autoCheck'], bool):
                    raise ValueError('autoCheck 必须为布尔值')
                self.settings['autoCheck'] = data['autoCheck']
            if 'enablePreview' in data:
                if not isinstance(data['enablePreview'], bool):
                    raise ValueError('enablePreview 必须为布尔值')
                self.settings['enablePreview'] = data['enablePreview']
            if 'ignoreVersion' in data:
                if not isinstance(data['ignoreVersion'], str):
                    raise ValueError('ignoreVersion 必须为字符串')
                self.settings['ignoreVersion'] = data['ignoreVersion'].strip()[:80]
                if self.release and self.settings['ignoreVersion'] == self.release['version']:
                    self.ignored_active = True
                elif not self.settings['ignoreVersion']:
                    self.ignored_active = False
            self._save_settings()
            return self.status()

    def _fetch_json(self, url: str):
        req = urllib.request.Request(
            url,
            headers={
                'Accept': 'application/vnd.github+json',
                'User-Agent': USER_AGENT,
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode('utf-8'))

    def _fetch_latest_release(self, include_preview: bool) -> dict | None:
        if self.custom_url:
            payload = self._fetch_json(self.custom_url)
            if isinstance(payload, list):
                candidates = [r for r in payload if not r.get('draft') and (include_preview or not r.get('prerelease'))]
                return parse_release(candidates[0]) if candidates else None
            return parse_release(payload) if isinstance(payload, dict) else None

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
        if not isinstance(raw_list, list):
            return None
        for item in raw_list:
            if not isinstance(item, dict) or item.get('draft'):
                continue
            if not include_preview and item.get('prerelease'):
                continue
            if item.get('tag_name'):
                return parse_release(item)
        return None

    def check(self, *, force: bool = False, include_preview: bool | None = None) -> dict:
        with self.lock:
            if self.phase in ('downloading', 'verifying', 'applying'):
                return self.status()
            preview = self.settings['enablePreview'] if include_preview is None else bool(include_preview)
            self.phase = 'checking'
            self.error = ''
        try:
            release = self._fetch_latest_release(preview)
            with self.lock:
                self.settings['lastCheckedAt'] = datetime.now(timezone.utc).isoformat()
                self._save_settings()
                self.release = release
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
        except urllib.error.HTTPError as exc:
            msg = 'GitHub API 请求频率受限，请稍后重试。' if exc.code == 403 else f'检查更新失败（HTTP {exc.code}）。'
            with self.lock:
                self.phase = 'error'
                self.error = msg
                return self.status()
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            with self.lock:
                self.phase = 'error'
                self.error = f'无法连接更新服务器：{exc}'
                return self.status()

    def start_download(self) -> dict:
        with self.lock:
            if self.phase in ('downloading', 'verifying', 'applying'):
                return self.status()
            if not self.release or not self.release.get('downloadUrl'):
                raise ValueError('当前版本没有可供下载的安装包。')
            self.phase = 'downloading'
            self.done = 0
            self.total = int(self.release.get('assetSize') or 0)
            self.error = ''
            release = dict(self.release)
            threading.Thread(target=self._download_worker, args=(release,), daemon=True).start()
            return self.status()

    def _download_worker(self, release: dict):
        try:
            self.updates_dir.mkdir(parents=True, exist_ok=True)
            filename = _safe_filename(release.get('assetName') or f"{TOOL}-{release['version']}.zip")
            final_path = self.updates_dir / filename
            part_path = final_path.with_suffix(final_path.suffix + '.part')
            expected_size = int(release.get('assetSize') or 0)

            offset = part_path.stat().st_size if part_path.is_file() else 0
            if expected_size and offset > expected_size:
                offset = 0
            headers = {'User-Agent': USER_AGENT}
            if offset and expected_size and offset < expected_size:
                headers['Range'] = f'bytes={offset}-'
            elif offset and not expected_size:
                offset = 0

            if not (expected_size and offset == expected_size):
                req = urllib.request.Request(release['downloadUrl'], headers=headers)
                with urllib.request.urlopen(req, timeout=45) as resp:
                    if resp.status == 200:
                        offset = 0
                    elif resp.status != 206:
                        raise ValueError(f'更新包下载失败（HTTP {resp.status}）。')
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
                                raise ValueError('下载文件大小超出预期。')
                            with self.lock:
                                self.done = offset
                                if total < offset:
                                    self.total = offset

            if expected_size and offset != expected_size:
                raise ValueError('下载中断，点击重试将从断点继续。')

            with self.lock:
                self.phase = 'verifying'
                self.done = 0
                self.total = part_path.stat().st_size

            # Verify SHA-256 (if provided) and ZIP structure
            sha = hashlib.sha256()
            read_bytes = 0
            with part_path.open('rb') as stream:
                while block := stream.read(CHUNK):
                    sha.update(block)
                    read_bytes += len(block)
                    with self.lock:
                        self.done = read_bytes
            if release.get('sha256') and sha.hexdigest() != release['sha256']:
                part_path.unlink(missing_ok=True)
                raise ValueError('更新包 SHA-256 校验失败，请重新下载。')

            if filename.lower().endswith('.zip'):
                self._verify_zip(part_path)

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

    def _verify_zip(self, zip_path: Path):
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise ValueError(f'更新压缩包损坏：{bad}')
            has_entry = False
            for info in zf.infolist():
                parts = Path(info.filename).parts
                if any(p in ('..', '') or p.endswith(':') for p in parts):
                    raise ValueError(f'更新压缩包包含非法路径：{info.filename}')
                low = info.filename.lower().replace('\\', '/')
                if low.endswith('nahidagiastudio.exe') or low.endswith('server.py'):
                    has_entry = True
            if not has_entry:
                raise ValueError('更新压缩包缺少 NahidaGIAStudio 主程序文件。')

    def _extract_staged(self, zip_path: Path) -> Path:
        staged = self.updates_dir / 'staged'
        if staged.exists():
            shutil.rmtree(staged)
        staged.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(staged)
        children = [p for p in staged.iterdir()]
        if len(children) == 1 and children[0].is_dir() and (children[0] / 'NahidaGIAStudio.exe').is_file():
            return children[0]
        if (staged / 'NahidaGIAStudio.exe').is_file():
            return staged
        raise ValueError('更新包中未找到 NahidaGIAStudio.exe，请手动解压安装。')

    def apply(self, shutdown_callback=None) -> dict:
        with self.lock:
            if not self.can_self_update():
                raise ValueError('当前为源码/浏览器运行模式，不支持自动覆盖安装，请从 GitHub 下载安装。')
            if self.phase != 'ready-to-install' or not self.downloaded_file or not self.downloaded_file.is_file():
                raise ValueError('尚未准备好可安装的更新包，请先完成下载。')
            if not self.downloaded_file.name.lower().endswith('.zip'):
                raise ValueError('仅支持自动安装 ZIP 发行包，请手动运行下载的安装程序。')
            zip_path = self.downloaded_file
            self.phase = 'applying'

        try:
            payload_dir = self._extract_staged(zip_path)
            script_path = self.updates_dir / 'apply_update.ps1'
            backup_dir = self.updates_dir / 'rollback'
            exe_path = self.data_dir / 'NahidaGIAStudio.exe'
            pid = os.getpid()
            script = f"""$ErrorActionPreference = 'Stop'
$dataDir = '{str(self.data_dir).replace("'", "''")}'
$payloadDir = '{str(payload_dir).replace("'", "''")}'
$backupDir = '{str(backup_dir).replace("'", "''")}'
$exePath = '{str(exe_path).replace("'", "''")}'
$serverPid = {pid}
$preserved = @('library', 'projects', 'exports', '.runtime', 'config.local.json')

# Wait for backend and desktop host in this directory to exit
for ($i = 0; $i -lt 60; $i++) {{
    $alive = $false
    if (Get-Process -Id $serverPid -ErrorAction SilentlyContinue) {{ $alive = $true }}
    $hosts = Get-Process -Name 'NahidaGIAStudio' -ErrorAction SilentlyContinue | Where-Object {{
        try {{ $_.MainModule.FileName -eq $exePath }} catch {{ $false }}
    }}
    if ($hosts) {{ $alive = $true }}
    if (-not $alive) {{ break }}
    Start-Sleep -Milliseconds 300
}}
Start-Sleep -Milliseconds 400

if (Test-Path -LiteralPath $backupDir) {{ Remove-Item -LiteralPath $backupDir -Recurse -Force }}
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

$moved = New-Object System.Collections.Generic.List[string]
try {{
    foreach ($item in Get-ChildItem -LiteralPath $payloadDir -Force) {{
        if ($preserved -contains $item.Name) {{ continue }}
        $target = Join-Path $dataDir $item.Name
        if (Test-Path -LiteralPath $target) {{
            Move-Item -LiteralPath $target -Destination (Join-Path $backupDir $item.Name) -Force
            $moved.Add($item.Name)
        }}
        Move-Item -LiteralPath $item.FullName -Destination $target -Force
    }}
}} catch {{
    foreach ($name in $moved) {{
        $target = Join-Path $dataDir $name
        if (Test-Path -LiteralPath $target) {{ Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction SilentlyContinue }}
        $bak = Join-Path $backupDir $name
        if (Test-Path -LiteralPath $bak) {{ Move-Item -LiteralPath $bak -Destination $target -Force -ErrorAction SilentlyContinue }}
    }}
    throw
}}

Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath '{str(self.updates_dir / "staged").replace("'", "''")}' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath '{str(zip_path).replace("'", "''")}' -Force -ErrorAction SilentlyContinue
Start-Process -FilePath $exePath -WorkingDirectory $dataDir
"""
            script_path.write_text(script, encoding='utf-8-sig')
            flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            subprocess.Popen(
                ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', str(script_path)],
                cwd=str(self.updates_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            if shutdown_callback:
                threading.Timer(0.4, shutdown_callback).start()
            return {**self.status(), 'ok': True, 'restarting': True}
        except Exception as exc:
            with self.lock:
                self.phase = 'error'
                self.error = str(exc)
            raise ValueError(f'准备安装更新失败：{exc}') from exc
