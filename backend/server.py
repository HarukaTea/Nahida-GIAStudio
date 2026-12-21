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
from core.branding import TOOL,DISPLAY_NAME,VERSION
from core.workspace import client_data_dir, active_record, bundle_root
from core.workflow import guide as workflow_guide,review as workflow_review

ROOT=Path(__file__).resolve().parent
BUNDLE=bundle_root(ROOT)
class App:
    data_dir=client_data_dir(ROOT)
    def __init__(self,data_dir=None):
        self.data_dir=Path(data_dir or client_data_dir(ROOT)).resolve()
        self.pending_view=None
        self.catalog=Catalog(data_dir=self.data_dir);self.store=ProjectStore(self.data_dir/'projects',self.catalog);self.provider=Provider(self.data_dir/'projects');self.exports=self.data_dir/'exports'
        self.model_pack = ModelPack(self.catalog, self.data_dir, self.activate_library)
        self.updater = AppUpdater(self.data_dir)

    def activate_library(self, root):
        with self.store.lock:
            self.catalog = self.store.catalog = Catalog(root, data_dir=self.data_dir)
            return self.catalog
    def catalog_status(self):
        c = self.catalog
        return dict(total=len(c.assets), ready=sum(a['exportable'] for a in c.assets),
                    libraryAvailable=c.available, assetRoot=str(c.root))

    def telemetry(self, since=0, event=None):
        with self.store.lock:
            if not hasattr(self,'recentEvents'):
                self.recentEvents = deque(maxlen=40)
                self.callCount = 0
            if event:
                self.callCount += 1
                tool, summary, revision = event
                self.recentEvents.append(dict(seq=self.callCount,time=datetime.now(timezone.utc).isoformat(),
                                              tool=tool,summary=summary,revision=self.store.rev if revision is None else revision))
            if since>self.callCount:
                since=0
            last = self.recentEvents[-1] if self.recentEvents else {}
            return dict(ready=True,callCount=self.callCount,lastSeenAt=last.get('time'),lastTool=last.get('tool'),
                        lastEventSeq=self.callCount,events=[e for e in self.recentEvents if e['seq']>since])

    def sync(self,since):
        with self.store.lock:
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
                raise RuntimeError('活动场景或版本已变化，请重新获取视口')
            if self.pending_view:
                raise RuntimeError('另一个视口请求正在执行，请稍后重试')
            job = self.pending_view = dict(id=secrets.token_hex(12),target=target,claimed=False,
                                           command=dict(tool=tool,args=args,expiresAt=int(time.time()*1000)+12000),
                                           done=threading.Event())
        try:
            if not job['done'].wait(12):
                raise ValueError('视口未响应，请保持编辑器可见，等待模型加载和工程保存完成后重试')
            with self.store.lock:
                if target['sceneId']!=self.store.active_id or target['revision']!=self.store.rev:
                    raise RuntimeError('场景已切换或更新，请重新获取视口')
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
            if action=='claim' and not job['claimed']:
                if data.get('sceneId')!=self.store.active_id or data.get('revision')!=self.store.rev:
                    return {}
                if any(data[k]!=v for k,v in job['target'].items()):
                    job['result'] = dict(error='活动场景或版本已变化')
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
                    catalogStatus=self.catalog_status(),projectSummary=summary,**{k:state[k] for k in ('activeSceneId','workspaceSeq','scenes')})

    def mcp_status(self,url):
        needs = client_data_dir(ROOT)!=self.data_dir
        args = [str(ROOT/'mcp_server.py')]
        if needs:
            args.extend(['--data-dir',str(self.data_dir)])
        return dict(**self.editor_status(url),engineDir=str(ROOT),pythonExecutable=sys.executable,
                    mcpServerPath=args[0],needsDataDirArg=needs,recommendedArgs=args,tools=mcp.TOOLS,
                    resources=mcp.RESOURCES,prompts=mcp.PROMPTS,telemetry=self.telemetry(),config=mcp.config(args))

    def boot(self):
        c=self.catalog
        return dict(tool=TOOL,displayName=DISPLAY_NAME,version=VERSION,catalog=c.all(),catalogStatus=self.catalog_status(),provider=self.provider.status(),**self.store.workspace())

class Handler(BaseHTTPRequestHandler):
    server_version=TOOL+'/'+VERSION
    def log_message(self,*args):pass
    def same_origin(self):
        host=self.headers.get('Host','');u=urllib.parse.urlsplit('http://'+host)
        try:valid=u.hostname in ('localhost','127.0.0.1') and u.port==self.server.server_port
        except ValueError:valid=False
        if not valid:raise PermissionError('仅允许本机访问')
        origin=self.headers.get('Origin')
        if origin and origin not in ('http://'+host,'http://127.0.0.1:'+str(self.server.server_port),'http://localhost:'+str(self.server.server_port)):raise PermissionError('不允许跨站请求')
    def headers_out(self,status,mime,length,extra=None):
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(length));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers()
    def json(self,value,status=200):
        if (self.headers.get('X-NahidaGIAStudio-Client')=='mcp' and self.headers.get('X-NahidaGIAStudio')=='1'
                and self.path!='/api/health'):
            tool = self.headers.get('X-NahidaGIAStudio-Tool','mcp')[:100]
            summary = value.get('error') or f'{self.command} {self.path.split("?")[0]} · {status}'
            if 'addedIds' in value:
                summary = f'添加 {len(value["addedIds"])} · 更新 {len(value["updatedIds"])} · 移除 {len(value["removedIds"])}'
            self.server.app.telemetry(event=(tool,summary,value.get('revision')))
        b=json.dumps(value,ensure_ascii=False,allow_nan=False).encode();self.headers_out(status,'application/json; charset=utf-8',len(b),{'Cache-Control':'no-store'})
        if self.command!='HEAD':self.wfile.write(b)
    def file(self,path,download=False):
        if not path.is_file():raise FileNotFoundError('文件不存在')
        st=path.stat();size=st.st_size;start=0;end=size-1;status=200
        etag=f'"{size:x}-{st.st_mtime_ns:x}"'
        versioned='?v=' in self.path or '&v=' in self.path
        cache='public, max-age=31536000, immutable' if (path.suffix=='.glb' and versioned) else ('public, max-age=3600' if path.suffix=='.ttf' else 'no-cache')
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
        mime={'.js':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8','.md':'text/plain; charset=utf-8','.ttf':'font/ttf','.glb':'model/gltf-binary'}.get(path.suffix,mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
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
        if path=='/api/sync':
            try:
                since = int(qs.get('since',[0])[0])
            except ValueError:
                raise ValueError('since 必须是非负整数') from None
            if since < 0:raise ValueError('since 必须是非负整数')
            return self.json(app.sync(since))
        if path=='/api/mcp/status':return self.json(app.mcp_status(url))
        if path=='/api/editor/status':return self.json(app.editor_status(url))
        if path=='/api/health':return self.json(dict(tool=TOOL,displayName=DISPLAY_NAME,root=str(app.data_dir),pid=os.getpid(),version=VERSION))
        if path=='/api/boot':return self.json(app.boot())
        if path=='/api/model-pack':return self.json(app.model_pack.status())
        if path=='/api/update':return self.json(app.updater.status())
        if path=='/api/scenes':return self.json(app.store.list_scenes())
        if path=='/api/project':return self.json(app.store.workspace())
        if path=='/api/catalog':return self.json(dict(assets=app.catalog.search(qs.get('q',[''])[0],qs.get('category',[''])[0],qs.get('ready',[''])[0]=='true',qs.get('limit',[60])[0])))
        if path=='/api/provider':return self.json(app.provider.status())
        if path=='/api/workflow':return self.json(workflow_guide())
        if path.startswith('/tutorial/'):
            name=path[len('/tutorial/'):]
            if name not in ('MCP接入教程.md','使用教程.md','AI地编协作规范.md','四合院示例.md','images/courtyard-plan.svg'):raise FileNotFoundError('教程文件不存在')
            return self.file(BUNDLE/'docs'/name)
        if path.startswith('/models/') and re.fullmatch(r'/models/[\w-]+\.glb',path):return self.file(app.catalog.model_path(path[8:-4]))
        if path.startswith('/thumbs/') and re.fullmatch(r'/thumbs/[\w-]+\.webp',path):return self.file(app.catalog.thumb_path(path[8:-5]))
        if path.startswith('/download/'):
            file=(app.exports/path[10:]).resolve()
            if not file.is_relative_to(app.exports.resolve()):raise PermissionError('路径无效')
            return self.file(file,True)
        if path.startswith('/api/'):raise FileNotFoundError('接口不存在')
        file=(BUNDLE/'web'/('index.html' if path=='/' else 'guide.html' if path=='/guide' else path.lstrip('/'))).resolve()
        if not file.is_relative_to((BUNDLE/'web').resolve()):raise PermissionError('路径无效')
        self.file(file)
    def do_GET(self):self.guard(self.get)
    def do_HEAD(self):self.guard(self.get)
    def do_POST(self):self.guard(self.post)
    def do_OPTIONS(self):self.guard(lambda:(_ for _ in ()).throw(PermissionError('不开放跨站接口')))
    def post(self):
        self.same_origin()
        client=self.headers.get('X-NahidaGIAStudio')=='1'
        if not client or self.headers.get_content_type()!='application/json':raise PermissionError('请求须来自 NahidaGIAStudio 编辑器或其 MCP 客户端')
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:raise ValueError('请求长度错误')
        path=urllib.parse.urlsplit(self.path).path
        limit = 32*1024**2 if path=='/api/import/gia' else 12_000_000
        if not 0<length<=limit:raise ValueError('请求内容超过接口大小限制')
        try:
            data=json.loads(self.rfile.read(length))
        except (ValueError, RecursionError) as exc:
            raise ValueError('请求的 JSON 格式或编码无效') from exc
        app=self.server.app
        if not isinstance(data,dict):raise ValueError('请求必须为 JSON 对象')
        if path=='/api/model-pack':return self.json(app.model_pack.start())
        if path=='/api/update/check':
            force = bool(data.get('force', False))
            include_preview = data.get('includePreview')
            if include_preview is not None and not isinstance(include_preview, bool):
                raise ValueError('includePreview 必须为布尔值')
            return self.json(app.updater.check(force=force, include_preview=include_preview))
        if path=='/api/update/settings':
            return self.json(app.updater.update_settings(data))
        if path=='/api/update/download':
            return self.json(app.updater.start_download())
        if path=='/api/update/apply':
            return self.json(app.updater.apply(lambda: threading.Thread(target=self.server.shutdown,daemon=True).start()))
        if path=='/api/scenes/open':
            if 'project' in data and not isinstance(data['project'],dict):
                raise ValueError('工程必须是 JSON 对象')
            return self.json(app.store.open_scene(data.get('project'),data.get('name'),data.get('activate',True),data.get('source','web-new')))
        if path in ('/api/scenes/activate','/api/scenes/close'):
            scene_id = data.get('sceneId')
            if not isinstance(scene_id,str) or not scene_id:
                raise ValueError('请提供有效的场景窗口编号 sceneId')
            action = app.store.activate_scene if path.endswith('/activate') else app.store.close_scene
            return self.json(action(scene_id))
        if path=='/api/import/gia':
            encoded = data.get('dataBase64')
            if not isinstance(encoded,str) or not encoded:
                raise ValueError('请提供场景文件的 Base64 字符串')
            if 'filename' in data and not isinstance(data['filename'],str):
                raise ValueError('场景文件名必须是字符串')
            try:
                blob = base64.b64decode(encoded,validate=True)
            except ValueError as exc:
                raise ValueError('场景文件的 Base64 编码无效') from exc
            project = import_gia(blob,app.catalog,data.get('filename'))
            state = app.store.open_scene(project,activate=data.get('activate',True),source='gia-import')
            summary = project.get('giaSource') or dict(name=project['name'],nodeCount=len(project['nodes']))
            return self.json(dict(**state,summary=summary))
        if path=='/api/mcp/selftest':
            return self.json(mcp.selftest(f'http://127.0.0.1:{self.server.server_port}'))
        if path.startswith('/api/viewport/'):
            action=path.removeprefix('/api/viewport/')
            if action in ('claim','result'):
                return self.json(app.viewport_reply(action,data))
            if action in mcp.VIEWPORT_NAMES:
                return self.json(app.viewport(action,data))
        if path=='/api/project/patch':
            if 'ops' in data and data.keys()-{'ops','revision','sceneId'}:
                raise ValueError('使用 ops 时，补丁字段须全部放入 ops')
            ops = data['ops'] if 'ops' in data else {k:v for k,v in data.items() if k not in ('revision','sceneId')}
            return self.json(app.store.patch(ops,data.get('revision'),scene_id=data.get('sceneId')))
        if path=='/api/project/validate':
            scene = data['project'] if 'project' in data else app.store.get()['project']
            return self.json(preflight(scene,app.catalog))
        if path=='/api/catalog/inspect':
            ids = data.get('assetIds',[data.get('assetId')])
            if not isinstance(ids,list) or not 1<=len(ids)<=50 or any(type(k) not in (int,str) for k in ids):
                raise ValueError('请提供 1–50 个资产或模板编号')
            fields = ('id','name','internalName','category','tags','templateId','exportable','primitive','dimensions','triangles')
            assets, missing = [], []
            for ident in ids:
                k = str(ident)
                asset = app.catalog.by_id.get(k) or (app.catalog.by_template.get(int(k)) if k.isdecimal() else None)
                if asset:
                    assets.append({**{f:asset[f] for f in fields},'desc':asset.get('desc',''),'previewOffset':asset.get('previewOffset',[0,0,0]),'previewNote':asset.get('previewNote','')})
                else:
                    missing.append(ident)
            return self.json(dict(assets=assets,notFound=missing))
        if path=='/api/project':return self.json(app.store.put(data.get('project'),data.get('revision'),data.get('source','web'),data.get('sceneId')))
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
        if path=='/api/shutdown':
            self.json({'ok':True});threading.Thread(target=self.server.shutdown,daemon=True).start();return
        raise FileNotFoundError('接口不存在')
    def guard(self,fn):
        try:fn()
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except ExportBlocked as e:self.json(dict(error=str(e),blocked=e.blocked),422)
        except RuntimeError as e:self.json(dict(error=str(e),conflict=True),409)
        except PermissionError as e:self.json(dict(error=str(e)),403)
        except FileNotFoundError as e:self.json(dict(error=str(e)),404)
        except (ValueError,KeyError,TypeError,OverflowError) as e:self.json(dict(error=str(e)),400)
        except Exception:
            traceback.print_exc();self.json(dict(error='服务处理失败，详细记录见本机 .runtime/server.log'),500)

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
