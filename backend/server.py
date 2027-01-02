"""NahidaGIAStudio local service. Python 3.10+, standard library only."""
import argparse,base64,json,mimetypes,os,re,secrets,sys,threading,time,traceback,urllib.parse
mimetypes.add_type('image/webp', '.webp')
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import mcp_server as mcp
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from core.catalog import Catalog
from core.model_pack import ModelPack
from core.updater import AppUpdater
from core.scene import ProjectStore, preflight
from core.generator import Provider,generate_plan,generate_scene,generate_asset
from core.gia import export_scene,ExportBlocked
from core.gia_import import import_gia
from core.gia_vfx import calibrate_vfx_template, export_vfx_gia, gia_vfx_status
from core.vfx_library import VfxLibrary
from core.vfx_pack import VfxPack
from core.branding import TOOL,DISPLAY_NAME,VERSION
from core.i18n import is_en, lang_context, resolve_request_lang, tr
from core.workspace import client_data_dir, active_record, bundle_root
from core.workflow import guide as workflow_guide, review as workflow_review, read_doc as workflow_read_doc

ROOT=Path(__file__).resolve().parent
BUNDLE=bundle_root(ROOT)
class App:
    data_dir=client_data_dir(ROOT)
    def __init__(self,data_dir=None):
        self.data_dir=Path(data_dir or client_data_dir(ROOT)).resolve()
        self.pending_view=None
        self.shutting_down=False
        self.catalog=Catalog(data_dir=self.data_dir);self.store=ProjectStore(self.data_dir/'projects',self.catalog);self.provider=Provider(self.data_dir/'projects');self.exports=self.data_dir/'exports'
        self.sync_cond=threading.Condition(self.store.lock)
        self.model_pack = ModelPack(self.catalog, self.data_dir, self.activate_library)
        self.updater = AppUpdater(self.data_dir)
        self.vfx_library = VfxLibrary(self.data_dir)
        self.vfx_pack = VfxPack(self.vfx_library, self.data_dir, self.activate_vfx_library)

    def _sync_cond(self):
        cond = getattr(self, 'sync_cond', None)
        if cond is None:
            cond = self.sync_cond = threading.Condition(self.store.lock)
        return cond

    def notify_sync(self):
        with self.store.lock:
            self._sync_cond().notify_all()

    def activate_library(self, root):
        with self.store.lock:
            self.catalog = self.store.catalog = Catalog(root, data_dir=self.data_dir)
            return self.catalog

    def activate_vfx_library(self, root):
        # Keep one lock and one state writer across installation, including
        # HTTP requests that already hold a reference to the library.
        self.vfx_library.reload(install_root=root)
        return self.vfx_library
    def catalog_status(self):
        c = self.catalog
        return dict(total=len(c.assets), ready=sum(a['exportable'] for a in c.assets),
                    libraryAvailable=c.available, assetRoot=str(c.root), bindingWarning=c.binding_warning)

    def telemetry(self, since=0, event=None):
        with self.store.lock:
            if not hasattr(self,'recentEvents'):
                self.recentEvents = deque(maxlen=40)
                self.callCount = 0
            if event:
                self.callCount += 1
                tool, summary, revision, ok, node_ids = event
                self.recentEvents.append(dict(seq=self.callCount,time=datetime.now(timezone.utc).isoformat(),
                                              tool=tool,summary=summary,revision=self.store.rev if revision is None else revision,
                                              ok=ok,nodeIds=node_ids))
                self._sync_cond().notify_all()
            if since>self.callCount:
                since=0
            last = self.recentEvents[-1] if self.recentEvents else {}
            return dict(ready=True,callCount=self.callCount,lastSeenAt=last.get('time'),lastTool=last.get('tool'),
                        lastEventSeq=self.callCount,events=[e for e in self.recentEvents if e['seq']>since])

    def sync(self,since,wait=0.0,client_seq=None,client_rev=None):
        with self.store.lock:
            if wait > 0 and not getattr(self, 'shutting_down', False):
                cond = self._sync_cond()
                deadline = time.monotonic() + min(10.0, float(wait))
                while not getattr(self, 'shutting_down', False):
                    has_view = bool(self.pending_view and not self.pending_view['claimed'])
                    has_events = getattr(self, 'callCount', 0) > since
                    seq_changed = client_seq is not None and self.store.workspace_seq != client_seq
                    rev_changed = client_rev is not None and self.store.rev != client_rev
                    if has_view or has_events or seq_changed or rev_changed:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    cond.wait(timeout=remaining)
            scene = self.store.scene
            job = self.pending_view
            return dict(revision=self.store.rev, source=self.store.source,projectName=scene['name'],
                        viewportPending=job['id'] if job and not job['claimed'] else None,
                        nodeCount=len(scene['nodes']),mcp=self.telemetry(since),**self.store.list_scenes())

    def viewport(self,tool,args):
        # A single visible editor claims the command. Never wait while holding the project lock.
        mcp.validate_tool(tool,args)
        with self.store.lock:
            target = dict(sceneId=self.store.active_id,revision=self.store.rev)
            if any(args.get(k,v)!=v for k,v in target.items()):
                raise RuntimeError(tr('活动场景或版本已变化，请重新获取视口', 'Active scene or revision changed; capture the viewport again'))
            if self.pending_view:
                raise RuntimeError(tr('另一个视口请求正在执行，请稍后重试', 'Another viewport request is already running; please retry shortly'))
            job = self.pending_view = dict(id=secrets.token_hex(12),target=target,claimed=False,
                                           command=dict(tool=tool,args=args,expiresAt=int(time.time()*1000)+12000),
                                           done=threading.Event())
            self._sync_cond().notify_all()
        try:
            if not job['done'].wait(12):
                raise ValueError(tr('视口未响应，请保持编辑器可见，等待模型加载和工程保存完成后重试', 'Viewport timed out. Keep the editor visible and wait for models and saves to finish before retrying.'))
            with self.store.lock:
                if target['sceneId']!=self.store.active_id or target['revision']!=self.store.rev:
                    raise RuntimeError(tr('场景已切换或更新，请重新获取视口', 'Scene switched or updated; capture the viewport again'))
            result = job['result']
            if 'error' in result:
                raise ValueError(result['error'])
            return {**result,**target}
        finally:
            with self.store.lock:
                self.pending_view=None

    def viewport_reply(self,action,data):
        with self.store.lock:
            job = self.pending_view
            if not job or job['id']!=data.get('id') or job['done'].is_set():
                return {}
            if action=='reject' and not job['claimed']:
                job['result'] = dict(error=str(data.get('error') or tr('编辑器视口当前不可用', 'Editor viewport is currently unavailable')))
                job['done'].set()
                return {}
            if action=='claim' and not job['claimed']:
                if data.get('sceneId')!=self.store.active_id or data.get('revision')!=self.store.rev:
                    return {}
                if any(data[k]!=v for k,v in job['target'].items()):
                    job['result'] = dict(error=tr('活动场景或版本已变化', 'Active scene or revision changed'))
                    job['done'].set()
                    return {}
                job['claimed']=True
                return dict(command=job['command'])
            if action=='result' and job['claimed'] and isinstance(data.get('result'),dict):
                job['result']=data['result']
                job['done'].set()
            return {}

    def editor_status(self,url):
        state = self.store.workspace()
        scene = state['project']
        check = preflight(scene,self.catalog)
        summary = dict(name=scene['name'],revision=state['revision'],source=state['source'],
                       activeSceneId=state['activeSceneId'],openScenes=len(state['scenes']),
                       hasTerrain='terrain' in scene,atmosphere=scene['settings']['atmosphere'],
                       nodeCount=len(scene['nodes']),definitionCount=len(scene['definitions']),
                       layers=dict(Counter(n.get('layer','场景') for n in scene['nodes'])),settings=scene['settings'],
                       unboundVisibleCount=len(check['blocked']),exportReady=check['exportReady'])
        return dict(connected=True,url=url,dataDir=str(self.data_dir),
                    catalogStatus=self.catalog_status(),projectSummary=summary,
                    recentRevisions=self.store.recent_revisions(state['activeSceneId']),
                    **{k:state[k] for k in ('activeSceneId','workspaceSeq','scenes')})

    def mcp_status(self,url):
        needs = client_data_dir(ROOT)!=self.data_dir
        args = [str(ROOT/'mcp_server.py')]
        if needs:
            args.extend(['--data-dir',str(self.data_dir)])
        return dict(**self.editor_status(url),engineDir=str(ROOT),pythonExecutable=sys.executable,
                    mcpServerPath=args[0],needsDataDirArg=needs,recommendedArgs=args,tools=mcp.TOOLS,
                    resources=mcp.RESOURCES,prompts=mcp.PROMPTS,telemetry=self.telemetry(),
                    config=mcp.config(args),httpEndpoint=url.rstrip('/')+'/mcp',httpConfig=mcp.http_config(url))

    def boot(self):
        c=self.catalog
        return dict(tool=TOOL,displayName=DISPLAY_NAME,version=VERSION,catalog=c.editor_assets(),catalogStatus=self.catalog_status(),provider=self.provider.status(),**self.store.workspace())

    def home_status(self):
        lib=self.vfx_library
        return dict(
            tool=TOOL,
            displayName=DISPLAY_NAME,
            version=VERSION,
            catalogStatus=self.catalog_status(),
            vfxStats=lib.stats,
            vfxGameVersion=lib.game_version,
        )

    def vfx_boot(self):
        lib=self.vfx_library
        with lib.lock:
            return dict(
                tool=TOOL,
                displayName=DISPLAY_NAME,
                version=VERSION,
                gameVersion=lib.game_version,
                stats=lib.stats,
                tags=lib.tags,
                sourceGroups=lib.source_groups,
                favorites=lib.state['favorites'],
                recent=lib.state['recent'],
                queue=lib.state['queue'],
                stateWarning=lib.state_warning,
                giaStatus=gia_vfx_status(self.data_dir),
            )

class Handler(BaseHTTPRequestHandler):
    server_version=TOOL+'/'+VERSION
    def log_message(self,*args):pass
    def same_origin(self):
        host=self.headers.get('Host','');u=urllib.parse.urlsplit('http://'+host)
        try:valid=u.hostname in ('localhost','127.0.0.1') and u.port==self.server.server_port
        except ValueError:valid=False
        if not valid:raise PermissionError(tr('仅允许本机访问', 'Localhost access only'))
        origin=self.headers.get('Origin')
        if origin and origin not in ('http://'+host,'http://127.0.0.1:'+str(self.server.server_port),'http://localhost:'+str(self.server.server_port)):raise PermissionError(tr('不允许跨站请求', 'Cross-origin requests are not allowed'))
    def headers_out(self,status,mime,length,extra=None):
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(length));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers()
    def json(self,value,status=200):
        if (self.headers.get('X-NahidaGIAStudio-Client')=='mcp' and self.headers.get('X-NahidaGIAStudio')=='1'
                and self.path!='/api/health'):
            tool = self.headers.get('X-NahidaGIAStudio-Tool','mcp')[:100]
            summary = value.get('error') or f'{self.command} {self.path.split("?")[0]} | {status}'
            node_ids = []
            if 'addedIds' in value:
                summary = tr(
                    f'添加 {len(value["addedIds"])} | 更新 {len(value["updatedIds"])} | 移除 {len(value["removedIds"])}',
                    f'Added {len(value["addedIds"])} | Updated {len(value["updatedIds"])} | Removed {len(value["removedIds"])}',
                )
                node_ids = [*(value.get('addedIds') or []), *(value.get('updatedIds') or [])][:200]
            elif 'restoredFromRevision' in value:
                summary = tr(
                    f'回退至版本 {value["restoredFromRevision"]}',
                    f'Rolled back to revision {value["restoredFromRevision"]}',
                )
            self.server.app.telemetry(event=(tool,summary,value.get('revision'),status<400,node_ids))
        b=json.dumps(value,ensure_ascii=False,allow_nan=False).encode();self.headers_out(status,'application/json; charset=utf-8',len(b),{'Cache-Control':'no-store'})
        if self.command!='HEAD':self.wfile.write(b)
    def file(self,path,download=False,immutable=False):
        if not path.is_file():raise FileNotFoundError(tr('文件不存在', 'File not found'))
        st=path.stat();size=st.st_size;start=0;end=size-1;status=200
        etag=f'"{size:x}-{st.st_mtime_ns:x}"'
        versioned='?v=' in self.path or '&v=' in self.path
        cache='public, max-age=31536000, immutable' if (path.suffix=='.glb' and versioned) else ('public, max-age=86400' if immutable else ('public, max-age=3600' if path.suffix=='.ttf' else 'no-cache'))
        headers={'Accept-Ranges':'bytes','Cache-Control':cache,'ETag':etag}
        if not download and not self.headers.get('Range') and self.headers.get('If-None-Match')==etag:
            self.send_response(304)
            for k,v in headers.items():self.send_header(k,v)
            self.end_headers()
            return
        if self.headers.get('Range'):
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',self.headers['Range'])
            if not match or not any(match.groups()):self.headers_out(416,'text/plain',0,{'Content-Range':f'bytes */{size}'});return
            a,b=match.groups()
            if a:start=int(a);end=min(int(b),end) if b else end
            else:start=max(0,size-int(b))
            if start>=size or start>end:self.headers_out(416,'text/plain',0,{'Content-Range':f'bytes */{size}'});return
            status=206;headers['Content-Range']=f'bytes {start}-{end}/{size}'
        if download:headers['Content-Disposition']="attachment; filename*=UTF-8''"+urllib.parse.quote(path.name)
        mime={'.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json; charset=utf-8','.md':'text/plain; charset=utf-8','.ttf':'font/ttf','.glb':'model/gltf-binary','.webp':'image/webp','.png':'image/png','.svg':'image/svg+xml','.gia':'application/octet-stream','.zip':'application/zip'}.get(path.suffix.lower(),mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.headers_out(status,mime,end-start+1,headers)
        if self.command=='HEAD':return
        with path.open('rb') as f:
            f.seek(start);left=end-start+1
            while left:
                block=f.read(min(left,1024*256))
                if not block:break
                self.wfile.write(block);left-=len(block)
    def get(self):
        self.same_origin();u=urllib.parse.urlsplit(self.path);path=urllib.parse.unquote(u.path);qs=urllib.parse.parse_qs(u.query);app=self.server.app
        url=f'http://127.0.0.1:{self.server.server_port}'
        if path=='/mcp':
            return self.json(dict(protocol='mcp-streamable-http',server=TOOL,version=VERSION,
                                  endpoint=url+'/mcp',tools=len(mcp.TOOLS),resources=len(mcp.RESOURCES),prompts=len(mcp.PROMPTS)))
        if path=='/api/sync':
            try:
                since = int(qs.get('since',[0])[0])
            except ValueError:
                raise ValueError(tr('since 必须是非负整数', 'since must be a non-negative integer')) from None
            if since < 0:raise ValueError(tr('since 必须是非负整数', 'since must be a non-negative integer'))
            try:
                wait = float(qs.get('wait',[0])[0])
                c_seq = int(qs['workspaceSeq'][0]) if 'workspaceSeq' in qs else None
                c_rev = int(qs['revision'][0]) if 'revision' in qs else None
            except ValueError:
                raise ValueError(tr('wait 参数无效', 'Invalid wait parameter')) from None
            if wait < 0 or wait > 10:raise ValueError(tr('wait 须在 0-10 之间', 'wait must be between 0 and 10'))
            return self.json(app.sync(since,wait=wait,client_seq=c_seq,client_rev=c_rev))
        if path=='/api/mcp/status':return self.json(app.mcp_status(url))
        if path=='/api/editor/status':return self.json(app.editor_status(url))
        if path=='/api/health':return self.json(dict(tool=TOOL,displayName=DISPLAY_NAME,root=str(app.data_dir),pid=os.getpid(),version=VERSION))
        if path=='/api/home':return self.json(app.home_status())
        if path=='/api/boot':return self.json(app.boot())
        if path=='/api/vfx/boot':return self.json(app.vfx_boot())
        if path=='/api/vfx/catalog':
            raw_tags = qs.get('tags', [''])[0]
            tag_ids = [int(t) for t in raw_tags.split(',') if t.strip().isdigit()] if raw_tags else []
            raw_tag_names = qs.get('tagNames', [''])[0]
            tag_names = [t.strip() for t in raw_tag_names.split(',') if t.strip()] if raw_tag_names else []
            raw_max_load = qs.get('maxLoadCost', [''])[0]
            max_load_cost = float(raw_max_load) if raw_max_load else None
            return self.json(app.vfx_library.search(
                q=qs.get('q', [''])[0],
                tag_ids=tag_ids,
                tag_names=tag_names,
                tag_mode=qs.get('tagMode', ['all'])[0],
                source_group=qs.get('group', [''])[0],
                loop_mode=qs.get('loop', ['all'])[0],
                ready_only=qs.get('readyOnly', ['false'])[0].lower() == 'true',
                fav_only=qs.get('favOnly', ['false'])[0].lower() == 'true',
                recent_only=qs.get('recentOnly', ['false'])[0].lower() == 'true',
                max_load_cost=max_load_cost,
                sort=qs.get('sort', ['ready_id'])[0],
                offset=int(qs.get('offset', ['0'])[0]),
                limit=int(qs.get('limit', ['80'])[0]),
            ))
        if path=='/api/vfx/queue':
            return self.json({'ok': True, **app.vfx_library.queue_summary(), 'giaStatus': gia_vfx_status(app.data_dir)})
        if path.startswith('/api/vfx/effect/'):
            en = path[len('/api/vfx/effect/'):].strip('/')
            lib = app.vfx_library
            with lib.lock:
                meta = lib.by_name.get(en)
                if not meta:
                    raise FileNotFoundError(tr(f'未找到特效: {en}', f'Effect not found: {en}'))
                vfx_file = lib.resolve_asset_file('effects', f'{en}.vfx.json')
            pkg = json.loads(vfx_file.read_text('utf-8'))
            return self.json({'meta': {k: v for k, v in meta.items() if not k.startswith('_')}, 'package': pkg})
        if path=='/api/gia/status':return self.json(gia_vfx_status(app.data_dir))
        if path=='/api/model-pack':return self.json(app.model_pack.status())
        if path=='/api/vfx-pack':return self.json(app.vfx_pack.status())
        if path=='/api/update':return self.json(app.updater.status())
        if path=='/api/scenes':return self.json(app.store.list_scenes())
        if path=='/api/project':
            scene_id = qs.get('sceneId',[None])[0]
            state = app.store.workspace() if not scene_id else {**app.store.get(scene_id), **app.store.list_scenes()}
            if qs.get('includeNodes',['true'])[0].lower() == 'false':
                state['project']['nodes'] = []
                state['nodesOmitted'] = True
            if qs.get('includeDefinitions',['true'])[0].lower() == 'false':
                state['project']['definitions'] = {}
                state['definitionsOmitted'] = True
            return self.json(state)
        if path=='/api/catalog/full':
            return self.json(dict(catalog=app.catalog.editor_assets(), catalogStatus=app.catalog_status()))
        if path=='/api/catalog':
            def _opt_float(key):
                if key not in qs or not qs[key][0]: return None
                return float(qs[key][0])
            return self.json(app.catalog.search_page(
                query=qs.get('q',[''])[0],
                category=qs.get('category',[''])[0],
                ready=qs.get('ready',[''])[0]=='true',
                limit=qs.get('limit',[60])[0],
                offset=qs.get('offset',[0])[0],
                style=qs.get('style',[''])[0],
                exclude_primitives=qs.get('excludePrimitives',[''])[0]=='true',
                min_size=_opt_float('minSize'),
                max_size=_opt_float('maxSize'),
                sort=qs.get('sort',['relevance'])[0],
                resolve_template_aliases=True,
            ))
        if path=='/api/provider':return self.json(app.provider.status())
        if path=='/api/workflow':return self.json(workflow_guide())
        if path.startswith('/tutorial/'):
            name=path[len('/tutorial/'):]
            if name not in ('MCP接入教程.md','使用教程.md','AI地编协作规范.md','四合院示例.md','images/courtyard-plan.svg'):raise FileNotFoundError(tr('教程文件不存在', 'Tutorial file not found'))
            if name.endswith('.md') and is_en():
                body = workflow_read_doc(name).encode('utf-8')
                self.headers_out(200,'text/plain; charset=utf-8',len(body),{'Cache-Control':'no-cache'})
                if self.command!='HEAD':self.wfile.write(body)
                return
            disk = BUNDLE/'docs'/name
            if disk.is_file():
                return self.file(disk)
            if name.endswith('.md'):
                body = workflow_read_doc(name).encode('utf-8')
                self.headers_out(200,'text/plain; charset=utf-8',len(body),{'Cache-Control':'no-cache'})
                if self.command!='HEAD':self.wfile.write(body)
                return
            raise FileNotFoundError(tr('教程文件不存在', 'Tutorial file not found'))
        if path.startswith('/models/') and re.fullmatch(r'/models/[\w-]+\.glb',path):return self.file(app.catalog.model_path(path[8:-4]))
        if path.startswith('/thumbs/') and re.fullmatch(r'/thumbs/[\w-]+\.webp',path):return self.file(app.catalog.thumb_path(path[8:-5]))
        if path.startswith('/vfx-lib/'):
            parts = path[len('/vfx-lib/'):].split('/', 1)
            if len(parts) != 2:
                raise FileNotFoundError(tr('资源路径无效', 'Invalid resource path'))
            subdir, fname = parts
            f = app.vfx_library.resolve_asset_file(subdir, fname)
            return self.file(f, immutable=(subdir in ('textures', 'meshes', 'thumbs')))
        if path.startswith('/download/'):
            file=(app.exports/path[10:]).resolve()
            if not file.is_relative_to(app.exports.resolve()):raise PermissionError(tr('路径无效', 'Invalid path'))
            return self.file(file,True)
        if path.startswith('/api/'):raise FileNotFoundError(tr('接口不存在', 'Endpoint not found'))
        page_map = {'/': 'index.html', '/editor': 'editor.html', '/vfx': 'vfx.html', '/guide': 'guide.html'}
        file=(BUNDLE/'web'/page_map.get(path, path.lstrip('/'))).resolve()
        if not file.is_relative_to((BUNDLE/'web').resolve()):raise PermissionError(tr('路径无效', 'Invalid path'))
        self.file(file)
    def do_GET(self):self.guard(self.get)
    def do_HEAD(self):self.guard(self.get)
    def do_POST(self):self.guard(self.post)
    def do_OPTIONS(self):self.guard(lambda:(_ for _ in ()).throw(PermissionError(tr('不开放跨站接口', 'Cross-origin requests are not allowed'))))
    def post(self):
        self.same_origin()
        path=urllib.parse.urlsplit(self.path).path
        if path=='/mcp':
            if self.headers.get_content_type()!='application/json':
                raise ValueError(tr('MCP HTTP 请求必须使用 application/json', 'MCP HTTP requests must use application/json'))
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:raise ValueError(tr('请求长度错误', 'Invalid Content-Length'))
            if not 0<length<=16_000_000:raise ValueError(tr('请求内容超过限制', 'Request body exceeds limit'))
            try:
                payload=json.loads(self.rfile.read(length))
            except (ValueError,RecursionError) as exc:
                return self.json(mcp.error_response(None,-32700,'Parse error'),400)
            local_base=f'http://127.0.0.1:{self.server.server_port}'
            mcp.set_thread_url(local_base)
            try:
                out=mcp.response(payload)
            finally:
                mcp.set_thread_url(None)
            if out is None:
                self.headers_out(202,'application/json; charset=utf-8',0,{'Cache-Control':'no-store'})
                return
            return self.json(out,200)
        client=self.headers.get('X-NahidaGIAStudio')=='1'
        if not client or self.headers.get_content_type()!='application/json':raise PermissionError(tr('请求须来自 NahidaGIAStudio 编辑器或其 MCP 客户端', 'Requests must originate from NahidaGIAStudio or its MCP client'))
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:raise ValueError(tr('请求长度错误', 'Invalid Content-Length'))
        limit = 32*1024**2 if path in ('/api/import/gia', '/api/gia/calibrate') else 12_000_000
        if not 0<length<=limit:raise ValueError(tr('请求内容超过接口大小限制', 'Request exceeds endpoint size limit'))
        try:
            data=json.loads(self.rfile.read(length))
        except (ValueError, RecursionError) as exc:
            raise ValueError(tr('请求的 JSON 格式或编码无效', 'Invalid JSON syntax or encoding')) from exc
        app=self.server.app
        if not isinstance(data,dict):raise ValueError(tr('请求必须为 JSON 对象', 'Request body must be a JSON object'))
        if path=='/api/model-pack':return self.json(app.model_pack.start())
        if path=='/api/vfx-pack':return self.json(app.vfx_pack.start())
        if path=='/api/model-pack/check':
            force = bool(data.get('force', False))
            return self.json(app.model_pack.check_hot_update(force=force))
        if path=='/api/model-pack/hot-update':
            return self.json(app.model_pack.start_hot_update())
        if path=='/api/update/check':
            force = bool(data.get('force', False))
            include_preview = data.get('includePreview')
            if include_preview is not None and not isinstance(include_preview, bool):
                raise ValueError(tr('includePreview 必须为布尔值', 'includePreview must be a boolean'))
            return self.json(app.updater.check(force=force, include_preview=include_preview))
        if path=='/api/update/settings':
            return self.json(app.updater.update_settings(data))
        if path=='/api/update/download':
            return self.json(app.updater.start_download())
        if path=='/api/update/apply':
            return self.json(app.updater.apply(lambda: threading.Thread(target=self.server.shutdown,daemon=True).start()))
        if path=='/api/scenes/open':
            if 'project' in data and not isinstance(data['project'],dict):
                raise ValueError(tr('工程必须是 JSON 对象', 'Project must be a JSON object'))
            res = app.store.open_scene(data.get('project'),data.get('name'),data.get('activate',True),data.get('source','web-new'))
            app.notify_sync()
            return self.json(res)
        if path in ('/api/scenes/activate','/api/scenes/close'):
            scene_id = data.get('sceneId')
            if not isinstance(scene_id,str) or not scene_id:
                raise ValueError(tr('请提供有效的场景窗口编号 sceneId', 'Provide a valid sceneId'))
            action = app.store.activate_scene if path.endswith('/activate') else app.store.close_scene
            res = action(scene_id)
            app.notify_sync()
            return self.json(res)
        if path=='/api/import/gia':
            encoded = data.get('dataBase64')
            if not isinstance(encoded,str) or not encoded:
                raise ValueError(tr('请提供场景文件的 Base64 字符串', 'Provide a Base64-encoded scene file'))
            if 'filename' in data and not isinstance(data['filename'],str):
                raise ValueError(tr('场景文件名必须是字符串', 'Scene filename must be a string'))
            try:
                blob = base64.b64decode(encoded,validate=True)
            except ValueError as exc:
                raise ValueError(tr('场景文件的 Base64 编码无效', 'Invalid Base64 encoding for scene file')) from exc
            project = import_gia(blob,app.catalog,data.get('filename'))
            state = app.store.open_scene(project,activate=data.get('activate',True),source='gia-import')
            app.notify_sync()
            summary = project.get('giaSource') or dict(name=project['name'],nodeCount=len(project['nodes']))
            return self.json(dict(**state,summary=summary))
        if path=='/api/mcp/selftest':
            return self.json(mcp.selftest(f'http://127.0.0.1:{self.server.server_port}'))
        if path.startswith('/api/viewport/'):
            action=path.removeprefix('/api/viewport/')
            if action in ('claim','result','reject'):
                return self.json(app.viewport_reply(action,data))
            if action in mcp.VIEWPORT_NAMES:
                return self.json(app.viewport(action,data))
        if path=='/api/project/query':
            return self.json(app.store.query_nodes(
                scene_id=data.get('sceneId'),
                query=data.get('query',''),
                layer=data.get('layer',''),
                asset_id=data.get('assetId',''),
                visible_only=bool(data.get('visibleOnly',False)),
                bounds=data.get('bounds'),
                limit=data.get('limit',50),
                offset=data.get('offset',0),
                fields=data.get('fields','summary'),
            ))
        if path=='/api/project/transform':
            res = app.store.transform_nodes(
                node_ids=data.get('nodeIds'),
                revision=data.get('revision'),
                scene_id=data.get('sceneId'),
                translate=data.get('translate'),
                rotate=data.get('rotate'),
                scale=data.get('scale'),
                pivot=data.get('pivot'),
                align_to_ground=bool(data.get('alignToGround',False)),
                ground_y=data.get('groundY'),
                array=data.get('array'),
                source='mcp',
            )
            app.notify_sync()
            return self.json(res)
        if path=='/api/project/rollback':
            res = app.store.rollback(
                target_revision=data.get('targetRevision'),
                steps=data.get('steps',1),
                scene_id=data.get('sceneId'),
                source='mcp',
            )
            app.notify_sync()
            return self.json(res)
        if path=='/api/project/patch':
            if 'ops' in data and data.keys()-{'ops','revision','sceneId'}:
                raise ValueError('使用 ops 时，补丁字段须全部放入 ops')
            ops = data['ops'] if 'ops' in data else {k:v for k,v in data.items() if k not in ('revision','sceneId')}
            res = app.store.patch(ops,data.get('revision'),scene_id=data.get('sceneId'))
            app.notify_sync()
            return self.json(res)
        if path=='/api/project/validate':
            scene = data['project'] if 'project' in data else app.store.get()['project']
            return self.json(preflight(scene,app.catalog))
        if path=='/api/catalog/inspect':
            ids = data.get('assetIds',[data.get('assetId')])
            if not isinstance(ids,list) or not 1<=len(ids)<=50 or any(type(k) not in (int,str) for k in ids):
                raise ValueError('请提供 1-50 个资产或模板编号')
            include_thumbs = bool(data.get('includeThumbnails',False))
            fields = ('id','canonicalId','name','internalName','category','tags','templateId','exportable','primitive','dimensions','boundsCenter','footOffsetY','triangles')
            assets, missing, thumbs = [], [], []
            catalog = app.catalog
            for ident in ids:
                asset = catalog.resolve_reference(ident)
                if asset:
                    assets.append({**{f:asset[f] for f in fields if f in asset},'desc':asset.get('desc',''),'previewOffset':asset.get('previewOffset',[0,0,0]),'previewNote':asset.get('previewNote','')})
                    if include_thumbs and len(thumbs) < 6:
                        b64 = catalog.read_thumbnail_b64(asset['id'])
                        if b64:
                            thumbs.append(dict(id=asset['id'],name=asset['name'],webp=b64))
                else:
                    missing.append(ident)
            out = dict(assets=assets,notFound=missing)
            if include_thumbs:
                out['thumbnails'] = thumbs
            return self.json(out)
        if path=='/api/project':
            res = app.store.put(data.get('project'),data.get('revision'),data.get('source','web'),data.get('sceneId'))
            app.notify_sync()
            return self.json(res)
        if path=='/api/bindings':return self.json(app.catalog.bind(data.get('assetId'),data.get('templateId')))
        if path=='/api/provider':return self.json(app.provider.configure(data))
        if path=='/api/workflow/guide':return self.json(workflow_guide(data.get('brief',{}),data.get('stage','brief')))
        if path=='/api/workflow/review':return self.json(workflow_review(data.get('brief',{}),data.get('mode','offline'),app.provider))
        if path=='/api/export':
            anti_z_fight=data.get('antiZFight',False)
            if not isinstance(anti_z_fight,bool):raise ValueError('antiZFight 必须为布尔值')
            project=data['project'] if 'project' in data else app.store.get()['project']
            return self.json(export_scene(project,app.catalog,app.exports,anti_z_fight=anti_z_fight))
        if path=='/api/ai/plan':return self.json(dict(plan=generate_plan(data.get('idea',''),data.get('mode','offline'),app.provider,data.get('brief'))))
        if path=='/api/ai/scene':return self.json(dict(project=generate_scene(data.get('plan'),data.get('mode','offline'),app.catalog,app.provider)))
        if path=='/api/ai/asset':return self.json(dict(asset=generate_asset(data.get('idea',''),data.get('mode','offline'),app.provider,app.catalog,data.get('allowPrimitives',False))))
        if path=='/api/vfx/reload':
            library = app.vfx_library
            with library.lock:
                stats = library.reload()
                row = library.by_name.get(str(data.get('effectName') or ''))
                selected = {k: v for k, v in row.items() if not k.startswith('_')} if row else None
                result = dict(ok=True, stats=stats, sourceGroups=library.source_groups, tags=library.tags,
                              gameVersion=library.game_version, selected=selected)
            return self.json(result)
        if path=='/api/vfx/favorite':
            en = str(data.get('effectName') or '').strip()
            fav = bool(data.get('favorite', True))
            return self.json({'ok': True, 'favorites': app.vfx_library.set_favorite(en, fav)})
        if path=='/api/vfx/recent':
            en = str(data.get('effectName') or '').strip()
            return self.json({'ok': True, 'recent': app.vfx_library.push_recent(en)})
        if path=='/api/vfx/inspect':
            ids = data.get('ids', [data.get('id')]) if ('ids' in data or 'id' in data) else []
            if not isinstance(ids, list) or not 1 <= len(ids) <= 20:
                raise ValueError(tr('请提供 1-20 个特效 ID 或内部名', 'Provide 1-20 VFX IDs or internal names'))
            return self.json(app.vfx_library.inspect(ids, include_thumbnails=bool(data.get('includeThumbnails', False))))
        if path=='/api/vfx/queue':
            items = data.get('items')
            saved = app.vfx_library.set_queue(items)
            return self.json({'ok': True, 'queue': saved, **{k: v for k, v in app.vfx_library.queue_summary().items() if k != 'queue'}})
        if path=='/api/vfx/send-to-scene':
            raw_items = data.get('items') or []
            if not isinstance(raw_items, list) or not raw_items:
                raise ValueError(tr('请提供至少一个要发送到场景的特效', 'Provide at least one effect to send to the scene'))
            show_marker = bool(data.get('showMarker', True))
            layer = str(data.get('layer') or '特效').strip() or '特效'
            scene_id = data.get('sceneId')
            from core.vfx_library import normalize_vfx_item
            from core.gia_vfx import ANCHOR_TEMPLATE_ID
            add_nodes = []
            for idx, raw_item in enumerate(raw_items[:200]):
                meta = app.vfx_library.by_name.get(str(raw_item.get('effectName') or '').strip()) if isinstance(raw_item, dict) else None
                it = normalize_vfx_item(raw_item, meta)
                add_nodes.append({
                    'assetId': str(ANCHOR_TEMPLATE_ID),
                    'name': f"VFX_{it['id']}_{it['name']}"[:120],
                    'layer': layer,
                    'position': it['position'],
                    'rotation': it['rotation'],
                    'scale': it['scale'],
                    'collision': False,
                    'climb': False,
                    'modelVisible': show_marker,
                })
            state = app.store.get(scene_id)
            res = app.store.patch({'addNodes': add_nodes}, state['revision'], scene_id=scene_id, source='vfx')
            app.notify_sync()
            return self.json({'ok': True, 'addedCount': len(add_nodes), 'sceneId': res.get('sceneId') or scene_id or app.store.active_id, 'revision': res['revision']})
        if path=='/api/gia/export':
            items = data.get('items') or []
            pkg_name = str(data.get('packageName') or 'MiliastraVFX')
            show_marker = bool(data.get('showMarker', False))
            return self.json(export_vfx_gia(app.data_dir, app.exports, items, package_name=pkg_name, show_marker=show_marker))
        if path=='/api/gia/calibrate':
            known_id = data.get('effectId')
            b64 = str(data.get('fileBase64') or '')
            if not b64:
                raise ValueError(tr('缺少样本 .gia 文件数据', 'Missing sample .gia file data'))
            try:
                raw = base64.b64decode(b64, validate=True)
            except ValueError as exc:
                raise ValueError(tr('样本 .gia 的 Base64 编码无效', 'Invalid Base64 encoding for sample .gia')) from exc
            status = calibrate_vfx_template(app.data_dir, raw, known_id)
            return self.json({'ok': True, 'giaStatus': status})
        if path=='/api/shutdown':
            app.shutting_down=True
            app.notify_sync()
            self.json({'ok':True});threading.Thread(target=self.server.shutdown,daemon=True).start();return
        raise FileNotFoundError(tr('接口不存在', 'Endpoint not found'))
    def guard(self,fn):
        with lang_context(resolve_request_lang(self.headers)):
            try:fn()
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
            except ExportBlocked as e:self.json(dict(error=str(e),blocked=e.blocked),422)
            except RuntimeError as e:self.json(dict(error=str(e),conflict=True),409)
            except PermissionError as e:self.json(dict(error=str(e)),403)
            except FileNotFoundError as e:self.json(dict(error=str(e)),404)
            except (ValueError,KeyError,TypeError,OverflowError) as e:self.json(dict(error=str(e)),400)
            except Exception:
                traceback.print_exc();self.json(dict(error=tr('服务处理失败，详细记录见本机 .runtime/server.log', 'Server error; check local .runtime/server.log for details')),500)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8770)
    parser.add_argument('--data-dir',type=Path,default=client_data_dir(ROOT))
    args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);server.daemon_threads=True;server.app=App(args.data_dir)
    runtime=server.app.data_dir/'.runtime';runtime.mkdir(exist_ok=True)
    record = dict(url=f'http://127.0.0.1:{server.server_port}', pid=os.getpid(), root=str(server.app.data_dir),
                  engine=str(ROOT), python=sys.executable, mcpServer=str(ROOT/'mcp_server.py'),
                  startedAt=datetime.now(timezone.utc).isoformat())
    def publish(path):
        path.parent.mkdir(exist_ok=True,parents=True)
        tmp = path.with_suffix(f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(record,ensure_ascii=False),'utf-8')
        tmp.replace(path)
    publish(runtime/'server.json')
    try:
        publish(active_record())
    except OSError:
        pass
    print(f'{TOOL} {VERSION} {record["url"]}',flush=True)
    try:
        server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for path in (runtime/'server.json', active_record()):
            try:
                if json.loads(path.read_text('utf-8')).get('pid')==os.getpid():
                    path.unlink()
            except (OSError,ValueError):
                pass

if __name__=='__main__':main()
