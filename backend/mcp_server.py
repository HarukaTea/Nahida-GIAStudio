"""Dependency-free stdio bridge for NahidaGIAStudio."""
import argparse
import codecs
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from core.branding import TOOL, VERSION, environment
from core.workspace import discover, HTTP, local_url, bundle_root
from core.workflow import guide as level_design_guide, FIELDS, STAGES

ROOT = Path(__file__).resolve().parent
BUNDLE = bundle_root(ROOT)
VERSIONS = ('2024-11-05','2025-03-26','2025-06-18')
TOOLS=[
 dict(name='level_design_guide',description='新建关卡或重新规划时首先调用：传入已知需求，取得下一轮关键问题，九阶段产出与AI协作规范。先需求分析/概念拆解，再二维平面，用户确认平面后才写入场景。局部修改沿用已有上下文。这是只读指导，不会改工程或自动确认阶段。',inputSchema=dict(type='object',properties=dict(brief=dict(type='object',properties={key:dict(type='string',maxLength=3000,description=label) for key,label,_,_ in FIELDS}),stage=dict(type='string',enum=[s['id'] for s in STAGES],default='brief')))),
 dict(name='catalog_search',description='搜索本机千星模型（支持按名称，外观与用途描述 desc，标签和编号检索），ready=true 仅返回已绑定模板编号的资产。优先选择 primitive 为空的现成完整原生模型，保留原材质。',inputSchema=dict(type='object',properties=dict(query=dict(type='string'),category=dict(type='string'),ready=dict(type='boolean',default=True),limit=dict(type='integer',minimum=1,maximum=100,default=30)))),
 dict(name='scene_get',description='读取当前网页工程和 revision。坐标 Y-UP，角度制，Rz*Ry*Rx。',inputSchema=dict(type='object',properties={})),
 dict(name='scene_replace',description='把完整 nahidagia/1 工程写入网页，必须带上 scene_get 的 revision 防止覆盖其他端修改。只放置目录中的资产，默认使用现成完整原生模型，没有匹配资源时记录缺项，不得自动白模兜底。definitions 是工程编辑分组，GIA 导出时展开为独立静态单位，不创建动态父实体。',inputSchema=dict(type='object',properties=dict(project=dict(type='object',required=['schema','nodes'],properties=dict(schema=dict(type='string',enum=['nahidagia/1']),nodes=dict(type='array'))),revision=dict(type='integer'),sceneId=dict(type='string')),required=['project','revision'])),
 dict(name='scene_export',description='严格检查并导出当前固定布景 GIA，默认每个原生模型为独立静态单位，无动态父实体和父级缩放补偿。返回本机 ZIP 下载地址。未绑定模板编号的物件将报错，游戏实际导入和负载需在千星编辑器确认。',inputSchema=dict(type='object',properties=dict(antiZFight=dict(type='boolean',default=False,description='拼模防闪烁，仅调整基元拼模的导出副本。大场景建议保持关闭。')))),
 dict(name='asset_recipes',description='先查找现成完整原生模型，返回 asset.nativeModel=true 时直接引用 asset.id。仅无匹配资源且用户明确允许基元补充时，才传 allowPrimitives=true 返回组合定义。组件数不是游戏官方负载值。',inputSchema=dict(type='object',properties=dict(idea=dict(type='string'),allowPrimitives=dict(type='boolean',default=False)),required=['idea'])),
]
WORKFLOW_INSTRUCTIONS='新建关卡或重新规划时，首先调用 level_design_guide 并读取已有工程。沿用用户已给信息，每轮只问2-3个关键问题：游戏类型，玩家视角，主题，核心交互/目标，人数/时长/规模，再补参考图，氛围，设备和预算。需求未齐先问，不要直接生成坐标。先需求分析与概念拆解，再提供有尺寸/分区/动线/视线的二维平面，用户确认平面后才搭主体，随后地形，程序规则，远中近造景，氛围，性能实机。参考图需实际能看图才分析。已批准方案内常规布景连续执行，不逐物件追问。地形雕刻，游戏灯光，节点图与交互实现不是当前 NahidaGIAStudio 能力，应给出千星内待办。局部修改从当前阶段继续，不重问完整需求。'


def tool(name, description, properties, required=()):
    return dict(name=name, description=description, inputSchema=dict(type='object', properties=properties, required=list(required)))

VEC3 = dict(type='array',items=dict(type='number'),minItems=3,maxItems=3)
APPEARANCE_FIELDS = dict(
    color=dict(type=['string','null'],pattern='^#[0-9a-fA-F]{6}$',description='基元自定义颜色 #RRGGBB（传 null 清除）'),
    tint=dict(type=['string','null'],pattern='^#[0-9a-fA-F]{6}$',description='原生模型自定义着色 #RRGGBB（传 null 清除）'),
    opacity=dict(type='number',minimum=0,maximum=100,description='不透明度百分比 0-100'),
    colorOverrideDecorations=dict(type='boolean',description='覆盖装饰物颜色 (f2)'),
    colorMode=dict(type='string',enum=['override','multiply'],description='颜色叠加模式 (f6)：override=覆盖(6700), multiply=正片叠底(6701)'),
    customMaterialEnabled=dict(type='boolean',description='启用自定义填充材质 (f7)'),
    materialOverrideDecorations=dict(type='boolean',description='覆盖装饰物材质 (f8)'),
    fillMaterial=dict(type=['integer','null'],minimum=1,maximum=4294967295,description='填充材质枚举 (f9)：6710=冰材质, 6711=石化材质'),
    customFinishEnabled=dict(type='boolean',description='启用自定义材质质感 (f12)'),
    finishOverrideDecorations=dict(type='boolean',description='覆盖装饰物材质质感 (f13)'),
    finishMode=dict(type='string',enum=['override','add'],description='材质质感生效类型 (f14)：override=覆盖(6720), add=叠加(6721)'),
    metallic=dict(type='number',minimum=0,maximum=100,description='金属度百分比 0-100 (f10，对应游戏 UI 0.00-1.00)'),
    smoothness=dict(type='number',minimum=0,maximum=100,description='平滑度百分比 0-100 (f11，对应游戏 UI 0.00-1.00)'),
)
DECORATION_FIELDS = dict(
    id=dict(type='string'),assetId=dict(type='string'),name=dict(type='string'),
    position=VEC3,rotation=VEC3,scale=VEC3,visible=dict(type='boolean'),
    collision=dict(type='boolean'),climb=dict(type='boolean'),
    **APPEARANCE_FIELDS,
)
NODE_FIELDS = dict(
    id=dict(type='string'),assetId=dict(type='string'),name=dict(type='string'),
    position=VEC3,rotation=VEC3,scale=VEC3,visible=dict(type='boolean'),
    locked=dict(type='boolean'),layer=dict(type='string'),
    collision=dict(type='boolean'),climb=dict(type='boolean'),
    modelVisible=dict(type=['boolean','null'],description='游戏内模型是否可见（false=隐形但保留实体与碰撞，如空气墙）'),
    **APPEARANCE_FIELDS,
    decorations=dict(
        type=['array','null'],maxItems=999,
        description='挂接在该实体下的原生装饰物列表（局部 TRS + 独立外观，传 [] 或 null 清除）',
        items=dict(type='object',properties=DECORATION_FIELDS,required=['id','assetId'],additionalProperties=False),
    ),
)
PATCH_FIELDS = dict(
    name=dict(type='string'), design=dict(type=['object','null']),
    settings=dict(type='object',properties=dict(
        snap=dict(type='number',minimum=0,maximum=100),rotateSnap=dict(type='number',minimum=1,maximum=180),
        groundHeight=dict(type='number',minimum=-1000000,maximum=1000000),
        atmosphere=dict(type='string',enum=['studio','daylight','sunset','night']),
        lampGlow=dict(type='boolean'),grid=dict(type='boolean')),additionalProperties=False),
    upsertDefinitions=dict(type='object',additionalProperties=dict(type='object',required=['components'],
        properties=dict(components=dict(type='array',minItems=1,maxItems=999,items=dict(type='object',required=['id','assetId'],properties=NODE_FIELDS))))),
    removeDefinitions=dict(type='array',items=dict(type='string')),removeNodes=dict(type='array',items=dict(type='string')),
    addNodes=dict(type='array',items=dict(type='object',properties=NODE_FIELDS,required=['assetId'])),
    updateNodes=dict(type='array',items=dict(type='object',properties=NODE_FIELDS,required=['id'],additionalProperties=False)))
VIEW_TARGET = dict(sceneId=dict(type='string'),revision=dict(type='integer'))
SCREEN_POINT = dict(x=dict(type='number',minimum=0,maximum=1,description='从左向右，0-1'),
                    y=dict(type='number',minimum=0,maximum=1,description='从上向下，0-1'))
VIEWPORT_TOOLS = [
    tool('viewport_get','读取可见编辑器的镜头，选中 ID，着色和光照状态。视口工具可传 sceneId 和 revision 锁定活动场景，均不写入工程。',VIEW_TARGET),
    tool('viewport_set','调整视口和选择。selectIds 传空数组清除选择。可先 frame 再切 view，或单独给 position 和 target 精确取景。toon 为原神风格渲染（三渲二光照，风格化天空，空气透视，泛光与风动植被）。',dict(
        **VIEW_TARGET,mode=dict(type='string',enum=['wireframe','solid','material','rendered','toon']),
        shadows=dict(type='boolean'),outline=dict(type='boolean'),
        selectIds=dict(type='array',maxItems=100,items=dict(type='string')),
        frame=dict(type='string',enum=['all','selection']),
        view=dict(type='string',enum=['top','bottom','front','back','left','right','iso']),
        position=VEC3,target=VEC3)),
    tool('viewport_capture','获取当前三维画面 JPEG 和镜头信息。仅截取画布，不含桌面和面板。rendered 或 toon 可传 atmosphere 临时试光，仅该张图生效。',dict(
        **VIEW_TARGET,atmosphere=PATCH_FIELDS['settings']['properties']['atmosphere'],
        maxEdge=dict(type='integer',minimum=256,maximum=1600,default=1280))),
    tool('viewport_pick','按截图归一化坐标拾取可见场景，返回节点，世界坐标，表面法线和能否站立。忽略辅助线，未命中模型时尝试地平面。',dict(**VIEW_TARGET,**SCREEN_POINT),['x','y']),
]
VIEWPORT_NAMES = {entry['name'] for entry in VIEWPORT_TOOLS}
TOOLS.extend([
    tool('editor_status','检查服务，素材库和工程摘要，服务离线时返回启动提示。',{}),
    tool('catalog_inspect','按资产或模板编号核对原生模型的尺寸，材质类型，三角面和预览修正。',
         dict(assetIds=dict(type='array', minItems=1, maxItems=50, items=dict(type=['integer','string'])), assetId=dict(type=['string','integer']))),
    tool('scene_patch','使用 scene_get 的 revision，原子地增删改节点，组合，设置和工程需求。修改字段全部放在 ops 内，或全部放在顶层。',
         dict(revision=dict(type='integer'), sceneId=dict(type='string'), ops=dict(type='object',properties=PATCH_FIELDS,minProperties=1,additionalProperties=False), **PATCH_FIELDS), ['revision']),
    tool('scene_validate','对当前工程或传入工程展开组合，检查静态单位，剪切，预算，重叠与未绑定编号。',dict(project=dict(type='object')))
])
TOOLS.extend(VIEWPORT_TOOLS)
for entry in TOOLS:
    schema = entry['inputSchema']
    schema['additionalProperties'] = False
    if entry['name']=='catalog_inspect':
        schema['minProperties'] = 1
    elif entry['name']=='scene_patch':
        schema['minProperties'] = 2

DOCS = {'mcp-guide':'MCP接入教程.md','ai-rules':'AI地编协作规范.md','manual':'使用教程.md','courtyard':'四合院示例.md'}
RESOURCES = [dict(uri='nahidagia://docs/'+key,name=value,mimeType='text/markdown') for key,value in DOCS.items()]
RESOURCES += [dict(uri='nahidagia://project/'+key,name=name,mimeType='application/json') for key,name in [('summary','工程摘要'),('current','当前工程')]]
PROMPTS = [
    dict(name='start_level_design',description='从需求卡与二维平面开始',
         arguments=[dict(name=k,required=k=='idea') for k in ('idea','gameType','camera')]),
    dict(name='build_from_floorplan',description='按确认的平面增量搭建',
         arguments=[dict(name='floorplan',required=True),dict(name='focusZone',required=False)]),
    dict(name='validate_and_export',description='静态预检并导出 GIA',arguments=[])
]
PROMPT_TEXT = {
    'start_level_design':'调用 editor_status 和 level_design_guide，复述需求并补齐缺项。给出带尺寸和动线的二维平面，等待用户确认。',
    'build_from_floorplan':'先用 scene_get 读取 revision，再用 catalog_search 和 catalog_inspect 核对完整原生模型和占地。按平面分区以 scene_patch 提交小批修改，用 scene_validate 检查。',
    'validate_and_export':'用 scene_validate 检查未绑定对象，剪切，重叠与组件预算。修复前读取 scene_get 的 revision。exportReady 为真时调用 scene_export，说明原生编辑器的导入验收步骤。'
}


def pretty(value):
    return json.dumps(value,ensure_ascii=False,indent=2)


def config(args,command=None):
    command = command or sys.executable
    entry = dict(command=command,args=args)
    # The Windows snippets are pasted in PowerShell. Quote each literal path.
    shell = (' '.join("'"+s.replace("'","''")+"'" for s in [command,*args])
             if os.name=='nt' else shlex.join([command,*args]))
    return dict(codexCli='codex mcp add NahidaGIAStudio -- '+shell,
                codexToml='[mcp_servers.NahidaGIAStudio]\ncommand = '+json.dumps(command,ensure_ascii=False)+'\nargs = '+json.dumps(args,ensure_ascii=False),
                claudeCodeCli='claude mcp add --transport stdio NahidaGIAStudio -- '+shell,
                mcpServersJson=pretty({'mcpServers':{TOOL:entry}}),
                vscodeMcpJson=pretty({'servers':{TOOL:{'type':'stdio',**entry}}}))


def api(path,data=None,tool_name='editor_status'):
    url,_ = discover(ROOT,tool_name=tool_name)
    request = urllib.request.Request(url+path, data=None if data is None else json.dumps(data).encode(),
        headers={'Content-Type':'application/json','X-NahidaGIAStudio':'1','X-NahidaGIAStudio-Client':'mcp','X-NahidaGIAStudio-Tool':tool_name})
    try:
        with HTTP.open(request,timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        with error:
            try:
                message = json.load(error)['error']
            except (KeyError, ValueError):
                message = error.reason
        raise ValueError(f'HTTP {error.code} - {message}') from error


def invoke(name,args):
    if name in VIEWPORT_NAMES:
        return api('/api/viewport/'+name,args,name)
    if name=='level_design_guide':
        return level_design_guide(args.get('brief',{}),args.get('stage','brief'))
    if name=='editor_status':
        try:
            return api('/api/editor/status')
        except (ValueError,OSError) as error:
            return dict(connected=False,hint=str(error))
    if name=='catalog_search':
        query = urllib.parse.urlencode(dict(q=args.get('query',''),category=args.get('category',''),ready=str(args.get('ready',True)).lower(),limit=min(100,args.get('limit',30))))
        return api('/api/catalog?'+query,tool_name=name)
    if name=='scene_get':
        return api('/api/project',tool_name=name)
    if name=='scene_replace':
        return api('/api/project',dict(**args,source='mcp'),name)
    if name=='scene_export':
        return api('/api/export',args,name)
    if name=='asset_recipes':
        return api('/api/ai/asset',dict(idea=args['idea'],mode='offline',allowPrimitives=args.get('allowPrimitives',False)),name)
    routes = {'scene_patch':'/api/project/patch','scene_validate':'/api/project/validate','catalog_inspect':'/api/catalog/inspect'}
    return api(routes[name],args,name)


def validate_tool(name,args):
    entry = next((t for t in TOOLS if t['name']==name),None)
    if not entry or not isinstance(args,dict):
        raise ValueError('未知工具或参数无效')
    schema = entry['inputSchema']
    if any(k not in args for k in schema.get('required',[])):
        raise ValueError('缺少必需的工具参数')
    kinds = {'object':dict,'integer':int,'string':str,'boolean':bool,'array':list,'null':type(None),'number':float}
    for k,v in args.items():
        prop = schema['properties'].get(k)
        if not prop:
            raise ValueError('未知工具参数：'+k)
        expected = prop['type'] if isinstance(prop['type'],list) else [prop['type']]
        if type(v) not in [kinds[kind] for kind in expected] and not ('number' in expected and type(v) is int):
            raise ValueError('工具参数类型错误：'+k)
        if 'enum' in prop and v not in prop['enum']:
            raise ValueError('工具参数取值无效：'+k)
        if 'minimum' in prop and not prop['minimum'] <= v <= prop['maximum']:
            raise ValueError('工具参数超出范围：'+k)
    if name=='catalog_inspect':
        ids=args.get('assetIds',[args.get('assetId')])
        if not 1<=len(ids)<=50 or any(type(i) not in (int,str) for i in ids):
            raise ValueError('请提供 1-50 个资产或模板编号')
    if name=='viewport_set':
        if not args.keys()-VIEW_TARGET.keys():
            raise ValueError('请指定视口设置')
        ids = args.get('selectIds',[])
        if len(ids)>100 or any(not isinstance(i,str) or not i for i in ids):
            raise ValueError('selectIds 最多接受 100 个节点 ID')
        if 'position' in args or 'target' in args:
            if 'view' in args or 'frame' in args:
                raise ValueError('精确镜头不能与 view 或 frame 同时使用')
            for key in ('position','target'):
                vec = args.get(key,[])
                if len(vec)!=3 or any(type(n) not in (int,float) or not -1e6<=n<=1e6 for n in vec):
                    raise ValueError('position 和 target 必须同时提供三维坐标')
            if args['position']==args['target']:
                raise ValueError('相机位置与目标不能相同')


def dispatch(message):
    method = message['method']
    params = message.get('params',{})
    if not isinstance(params,dict):
        raise ValueError('params 必须是对象')
    if method=='initialize':
        version = params.get('protocolVersion')
        return dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                    capabilities={'tools':{},'resources':{},'prompts':{}},serverInfo=dict(name=TOOL,version=VERSION),
                    instructions=WORKFLOW_INSTRUCTIONS+' 调用 editor_status，使用 catalog_search 和 catalog_inspect 核实原生资产。scene_get 读取 revision，优先 scene_patch 增量搭建，再 scene_validate 和 scene_export。工程右手 Y-UP，保留原生材质。需要看实景时用 viewport_capture，可用 viewport_pick 定位。')
    if method=='ping':
        return {}
    if method=='logging/setLevel':
        if params.get('level') not in ('debug','info','notice','warning','error','critical','alert','emergency'):
            raise ValueError('日志级别无效')
        return {}
    if method=='tools/list':
        return {'tools':TOOLS}
    if method=='resources/list':
        return {'resources':RESOURCES}
    if method=='resources/templates/list':
        return {'resourceTemplates':[]}
    if method=='prompts/list':
        return {'prompts':PROMPTS}
    if method=='resources/read':
        uri = params.get('uri')
        resource = next((r for r in RESOURCES if r['uri']==uri),None)
        if not resource:
            raise ValueError('未知资源 URI')
        key = uri.rsplit('/',1)[1]
        if key in DOCS:
            body = (BUNDLE/'docs'/DOCS[key]).read_text('utf-8')
        elif key=='summary':
            status = api('/api/editor/status',tool_name='project/summary')
            body = pretty({**status['projectSummary'],'scenes':status['scenes']})
        else:
            body = pretty(api('/api/project',tool_name='project/current'))
        return {'contents':[dict(uri=uri,mimeType=resource['mimeType'],text=body)]}
    name = params.get('name')
    args = params.get('arguments',{})
    if method=='prompts/get':
        prompt = next((p for p in PROMPTS if p['name']==name),None)
        if not prompt or not isinstance(args,dict) or any(not isinstance(v,str) for v in args.values()):
            raise ValueError('提示词或参数无效')
        if any(a['required'] and not args.get(a['name']) for a in prompt['arguments']):
            raise ValueError('缺少提示词参数')
        content = dict(type='text',text=PROMPT_TEXT[name]+('\n'+pretty(args) if args else ''))
        return dict(messages=[dict(role='user',content=content)])
    if method=='tools/call':
        validate_tool(name,args)
        try:
            result = invoke(name,args)
            image = result.pop('jpeg') if name=='viewport_capture' else None
            content = [dict(type='text',text=json.dumps(result,ensure_ascii=False))]
            if image:
                content.append(dict(type='image',mimeType='image/jpeg',data=image))
            return dict(content=content)
        except (ValueError,KeyError,OSError) as error:
            return dict(isError=True,content=[dict(type='text',text=str(error))])
    raise LookupError('Method not found')


def error_response(ident,code,message):
    return dict(jsonrpc='2.0',id=ident,error=dict(code=code,message=message))


def response(message):
    if isinstance(message,list):
        if not message:
            return error_response(None,-32600,'Invalid request')
        replies = [single(m) for m in message]
        return [r for r in replies if r is not None] or None
    return single(message)


def single(message):
    if (not isinstance(message,dict) or not isinstance(message.get('method'),str)
            or message.get('jsonrpc','2.0')!='2.0' or type(message.get('id')) not in (str,int,float,type(None))):
        return error_response(None,-32600,'Invalid request')
    if 'id' not in message:
        return None
    ident = message['id']
    try:
        return dict(jsonrpc='2.0',id=ident,result=dispatch(message))
    except ValueError as error:
        return error_response(ident,-32602,str(error))
    except KeyError as error:
        return error_response(ident,-32603,str(error))
    except LookupError as error:
        return error_response(ident,-32601,str(error))
    except Exception as error:
        return error_response(ident,-32603,str(error))


def serve(reader,writer):
    def invalid_constant(value):
        raise ValueError('Invalid JSON number: '+value)

    while line := reader.readline():
        line = line.strip().removeprefix(codecs.BOM_UTF8)
        if not line:
            continue
        framed = line.lower().startswith((b'content-length:',b'content-type:'))
        try:
            if framed:
                headers = {}
                while line:
                    key, sep, value = line.partition(b':')
                    if not sep or key.lower() in headers:
                        raise ValueError('Invalid header')
                    headers[key.lower()] = value.strip()
                    line = reader.readline().strip()
                size = int(headers.get(b'content-length',b''))
                if not 0 <= size <= 16_000_000:
                    raise ValueError('Invalid content length')
                line = reader.read(size)
                if len(line)!=size:
                    raise ValueError('Incomplete frame')
            out = response(json.loads(line.decode('utf-8-sig'),parse_constant=invalid_constant))
        except (ValueError,RecursionError):
            out = error_response(None,-32700,'Parse error')
        if out is not None:
            body = json.dumps(out,ensure_ascii=True).encode()
            writer.write(f'Content-Length: {len(body)}\r\n\r\n'.encode()+body if framed else body+b'\n')
            writer.flush()


def selftest(url):
    start = time.perf_counter()
    checks = []
    report = dict(ok=False,checks=checks,protocolVersion=None,toolCount=0,resourceCount=0,promptCount=0)
    sequence = [('initialize',{'protocolVersion':VERSIONS[-1]}),('tools/list',{}),('resources/list',{}),('prompts/list',{}),
                ('tools/call',{'name':'editor_status'}),('tools/call',{'name':'scene_validate'})]
    with subprocess.Popen([sys.executable,str(ROOT/'mcp_server.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          env={**os.environ,'NAHIDAGIASTUDIO_URL':url},creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        timer = threading.Timer(20,proc.kill)
        timer.start()
        try:
            for ident,(method,params) in enumerate(sequence,1):
                tick = time.perf_counter()
                name = params.get('name',method)
                check = dict(name=name,ok=False)
                checks.append(check)
                try:
                    proc.stdin.write(json.dumps(dict(jsonrpc='2.0',id=ident,method=method,params=params)).encode()+b'\n')
                    proc.stdin.flush()
                    reply = json.loads(proc.stdout.readline())
                    if reply['id']!=ident or 'result' not in reply:
                        raise ValueError(str(reply.get('error','响应 ID 不匹配')))
                    result = reply['result']
                    if method=='initialize':
                        report['protocolVersion'] = result['protocolVersion']
                        check['ok'] = result['serverInfo']['name']==TOOL and result['protocolVersion']==VERSIONS[-1]
                    elif method.endswith('/list'):
                        key = method.split('/')[0]
                        count = len(result[key])
                        report[key[:-1]+'Count'] = count
                        check['ok'] = count==len({'tools':TOOLS,'resources':RESOURCES,'prompts':PROMPTS}[key])
                    else:
                        if result.get('isError'):
                            raise ValueError(result['content'][0]['text'])
                        value = json.loads(result['content'][0]['text'])
                        check['ok'] = value.get('connected') is True if name=='editor_status' else 'exportReady' in value
                except (ValueError,OSError,KeyError) as error:
                    check['error'] = str(error)
                check['durationMs'] = round((time.perf_counter()-tick)*1000,1)
                if not check['ok']:
                    break
            report['ok'] = all(c['ok'] for c in checks) and len(checks)==len(sequence)
        finally:
            proc.stdin.close()
            proc.wait()
            timer.cancel()
    return {**report,'durationMs':round((time.perf_counter()-start)*1000,1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url')
    parser.add_argument('--data-dir',type=Path)
    parser.add_argument('--doctor','--selftest',action='store_true')
    parser.add_argument('--offline-ok',action='store_true')
    parser.add_argument('--print-config',action='store_true')
    parser.add_argument('--client',choices=['mcp-json','codex','claude-code','vscode'],default='mcp-json')
    opts = parser.parse_args()
    args = [str(ROOT/'mcp_server.py')]
    if opts.url:
        os.environ['NAHIDAGIASTUDIO_URL'] = opts.url
        args.extend(['--url',opts.url])
    if opts.data_dir:
        os.environ['NAHIDAGIASTUDIO_DATA_DIR'] = str(opts.data_dir.resolve())
        args.extend(['--data-dir',str(opts.data_dir.resolve())])
    if opts.print_config or opts.doctor:
        sys.stdout.reconfigure(encoding='utf-8')
    if opts.print_config:
        pinned_url = environment('URL')
        pinned_dir = environment('DATA_DIR')
        if pinned_url:
            try:
                local_url(pinned_url)
            except ValueError as error:
                parser.error(str(error))
        if pinned_url and '--url' not in args:
            args.extend(['--url', pinned_url])
        if pinned_dir and '--data-dir' not in args:
            args.extend(['--data-dir',str(Path(pinned_dir).resolve())])
        options = config(args)
        # An automatically discovered desktop engine can differ from this script.
        if not pinned_url and not pinned_dir:
            try:
                options = api('/api/mcp/status',tool_name='print-config')['config']
            except (OSError,ValueError,KeyError):
                pass
        print(options[{'mcp-json':'mcpServersJson','codex':'codexToml','claude-code':'claudeCodeCli','vscode':'vscodeMcpJson'}[opts.client]])
    elif opts.doctor:
        status = invoke('editor_status',{})
        report = dict(pythonExecutable=sys.executable,pythonVersion=sys.version.split()[0],engineDir=str(ROOT),**status)
        checks = {'python':sys.version_info>=(3,10)}
        try:
            _,report['health'] = discover(ROOT,tool_name='doctor')
            checks['health'] = True
        except (OSError,ValueError):
            checks['health'] = False
        checks['editor_status'] = status['connected']
        report['protocolVersion'] = dispatch(dict(method='initialize'))['protocolVersion']
        checks['initialize'] = report['protocolVersion'] in VERSIONS
        for key, count in [('tools',14),('resources',6),('prompts',3)]:
            size = len(dispatch(dict(method=key+'/list'))[key])
            report[key[:-1]+'Count'] = size
            checks[key] = size==count
        print(pretty(dict(ok=all(checks.values()),checks=checks,**report)))
        required = {k:v for k,v in checks.items() if not opts.offline_ok or k not in ('health','editor_status')}
        return 0 if all(required.values()) else 1
    else:
        serve(sys.stdin.buffer,sys.stdout.buffer)
    return 0


if __name__=='__main__':
    sys.exit(main())
