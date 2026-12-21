"""Locate and verify a running source or desktop workspace."""
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from .branding import TOOL, environment


def bundle_root(engine=None):
    eng = Path(engine).resolve() if engine is not None else Path(__file__).resolve().parents[1]
    if (eng / 'web').is_dir() or (eng / 'vendor').is_dir():
        return eng
    if (eng.parent / 'web').is_dir() or (eng.parent / 'vendor').is_dir():
        return eng.parent
    return eng


def client_data_dir(engine):
    override = environment('DATA_DIR')
    if override:
        return Path(override).resolve()
    if engine.name.lower() == 'bin' and (engine.parent / 'NahidaGIAStudio.exe').is_file():
        return engine.parent
    if engine.name.lower() == 'backend' and (engine.parent / 'desktop' / 'NahidaGIAStudio.slnx').is_file():
        return engine.parent
    return engine


def active_record():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') if os.name == 'nt' else Path.home() / '.cache'
    return base / 'NahidaGIAStudio/active-server.json'


def local_url(url):
    match = re.fullmatch(r'http://(127\.0\.0\.1|localhost):([0-9]{1,5})/?', str(url))
    if not match or not 0 < int(match[2]) <= 65535:
        raise ValueError('服务地址须为 http://127.0.0.1:端口 或 http://localhost:端口')
    return url.rstrip('/')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
HINT = '请启动 NahidaGIAStudio.exe 或运行 python backend/launch.py，并保持服务运行。也可指定 NAHIDAGIASTUDIO_URL 或 --data-dir 工作区目录。'


def discover(engine, url=None, data_dir=None, tool_name='discovery'):
    url = url or environment('URL')
    data_dir = data_dir or environment('DATA_DIR')

    def verify(address, workspace=None, pid=None, timeout=.75):
        address = local_url(address)
        request = urllib.request.Request(address+'/api/health',headers={'X-NahidaGIAStudio':'1',
            'X-NahidaGIAStudio-Client':'mcp','X-NahidaGIAStudio-Tool':tool_name})
        with HTTP.open(request, timeout=timeout) as response:
            health = json.load(response)
        if health.get('tool') != TOOL:
            raise ValueError('服务标识不匹配')
        if workspace and Path(health.get('root', '')).resolve() != workspace:
            raise ValueError('服务属于另一工作区')
        if pid and health.get('pid', pid) != pid:
            raise ValueError('服务实例已更换')
        return address, health

    def record(path, workspace=None):
        info = json.loads(path.read_text('utf-8-sig'))
        return verify(info['url'], workspace or Path(info['root']).resolve(), info.get('pid'))

    failures = (OSError, ValueError, KeyError, TypeError, AttributeError)
    if url or data_dir:
        try:
            if url:
                return verify(url)
            workspace = Path(data_dir).resolve()
            return record(workspace/'.runtime/server.json', workspace)
        except failures as error:
            raise ValueError(f'指定的服务或工作区不可用（{error}）。{HINT}') from error

    data_dir_candidate = client_data_dir(engine)
    candidates = [data_dir_candidate]
    if engine.name == 'bin' and engine.parent.parent.name == 'dist':
        candidates.append(engine.parents[2])
    else:
        candidates.append(data_dir_candidate / 'dist/net11.0-windows')
    for folder in candidates:
        try:
            return record(folder/'.runtime/server.json', folder)
        except failures:
            pass
    try:
        return record(active_record())
    except failures:
        pass
    for port in range(8770, 8791):
        try:
            return verify(f'http://127.0.0.1:{port}',timeout=.15)
        except failures:
            pass
    raise ValueError(HINT)
