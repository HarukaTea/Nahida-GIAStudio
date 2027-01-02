"""Dependency-free stdio bridge for NahidaGIAStudio."""
import argparse
import codecs
import http.client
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
from core.workflow import guide as level_design_guide, read_doc, FIELDS, STAGES

ROOT = Path(__file__).resolve().parent
BUNDLE = bundle_root(ROOT)
VERSIONS = ('2024-11-05','2025-03-26','2025-06-18')
_THREAD_LOCAL = threading.local()
_CONN_LOCK = threading.Lock()
_CACHED_URL = None
_CACHED_ENV_KEY = None
_HTTP_CONN = None


def set_thread_url(url):
    _THREAD_LOCAL.url = url


def reset_connection_cache():
    global _CACHED_URL, _CACHED_ENV_KEY, _HTTP_CONN
    with _CONN_LOCK:
        _CACHED_URL = None
        _CACHED_ENV_KEY = None
        if _HTTP_CONN is not None:
            try:
                _HTTP_CONN.close()
            except OSError:
                pass
            _HTTP_CONN = None


TOOLS=[
 dict(name='level_design_guide',description='新建关卡或重新规划时首先调用：传入已知需求，取得下一轮关键问题，九阶段产出与AI协作规范。先需求分析/概念拆解，再二维平面，用户确认平面后才写入场景。局部修改沿用已有上下文。这是只读指导，不会改工程或自动确认阶段。',inputSchema=dict(type='object',properties=dict(brief=dict(type='object',properties={key:dict(type='string',maxLength=3000,description=label) for key,label,_,_ in FIELDS}),stage=dict(type='string',enum=[s['id'] for s in STAGES],default='brief')))),
 dict(name='catalog_search',description='搜索本机千星模型（多词优先 AND 精确匹配，支持按名称，描述 desc，地区风格，尺寸区间与分类筛选，返回 totalMatched 支持分页），ready=true 仅返回已绑定模板编号的资产。优先选择 primitive 为空的现成完整原生模型，保留原材质。',inputSchema=dict(type='object',properties=dict(
     query=dict(type='string',description='关键词，多词空格分隔优先全匹配。精确查询原生模板别名时，使用结果 id 放置，canonicalId 表示共用模型的主编号。'),
     category=dict(type='string',description='官方分类或标签'),
     style=dict(type='string',description='地区或主题风格，如蒙德，璃月，稻妻，须弥，枫丹，纳塔'),
     ready=dict(type='boolean',default=True),
     excludePrimitives=dict(type='boolean',default=False,description='为 true 时排除基础几何体基元'),
     minSize=dict(type='number',minimum=0,maximum=10000,description='模型最大边长下限（米）'),
     maxSize=dict(type='number',minimum=0,maximum=10000,description='模型最大边长上限（米）'),
     sort=dict(type='string',enum=['relevance','size_desc','size_asc','name'],default='relevance'),
     limit=dict(type='integer',minimum=1,maximum=100,default=30),
     offset=dict(type='integer',minimum=0,maximum=10000,default=0),
 ))),
 dict(name='scene_get',description='读取工程和 revision。大场景建议传 includeNodes=false 仅取元信息，再用 scene_query 按区域/图层分页检索节点。坐标 Y-UP，角度制，Rz*Ry*Rx。',inputSchema=dict(type='object',properties=dict(
     sceneId=dict(type='string',description='指定场景标签 ID，省略则读当前活动标签'),
     includeNodes=dict(type='boolean',default=True,description='为 false 时省略 nodes 列表以节省上下文'),
     includeDefinitions=dict(type='boolean',default=True,description='为 false 时省略 definitions 以节省上下文'),
 ))),
 dict(name='scene_replace',description='把完整 nahidagia/1 工程写入网页，必须带上 scene_get 的 revision 防止覆盖其他端修改。只放置目录中的资产，默认使用现成完整原生模型，没有匹配资源时记录缺项，不得自动白模兜底。definitions 是工程编辑分组，GIA 导出时展开为独立静态单位，不创建动态父实体。',inputSchema=dict(type='object',properties=dict(project=dict(type='object',required=['schema','nodes'],properties=dict(schema=dict(type='string',enum=['nahidagia/1']),nodes=dict(type='array'))),revision=dict(type='integer'),sceneId=dict(type='string')),required=['project','revision'])),
 dict(name='scene_export',description='严格检查并导出当前固定布景 GIA，默认每个原生模型为独立静态单位，无动态父实体和父级缩放补偿。返回本机 ZIP 与 GIA 路径。未绑定模板编号的物件将报错，游戏实际导入和负载需在千星编辑器确认。',inputSchema=dict(type='object',properties=dict(antiZFight=dict(type='boolean',default=False,description='拼模防闪烁，仅调整基元拼模的导出副本。大场景建议保持关闭。')))),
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
    alignToGround=dict(type='boolean',description='为 true 时根据模型包围盒脚底偏移自动将底部对齐到地面高度（不持久化）'),
    groundY=dict(type='number',minimum=-1000000,maximum=1000000,description='配合 alignToGround 使用的目标地面高度，省略则取工程 groundHeight'),
    **APPEARANCE_FIELDS,
    decorations=dict(
        type=['array','null'],maxItems=999,
        description='挂接在该实体下的原生装饰物列表（局部 TRS + 独立外观，传 [] 或 null 清除）',
        items=dict(type='object',properties=DECORATION_FIELDS,required=['id','assetId'],additionalProperties=False),
    ),
)
PATCH_DECORATION_ITEM = dict(
    type='object',
    required=['nodeId'],
    additionalProperties=False,
    properties=dict(
        nodeId=dict(type='string',description='宿主节点 ID'),
        add=dict(type='array',items=dict(type='object',properties=DECORATION_FIELDS,required=['assetId'],additionalProperties=False)),
        update=dict(type='array',items=dict(type='object',properties=DECORATION_FIELDS,required=['id'],additionalProperties=False)),
        remove=dict(type='array',items=dict(type='string')),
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
    updateNodes=dict(type='array',items=dict(type='object',properties=NODE_FIELDS,required=['id'],additionalProperties=False)),
    patchDecorations=dict(type='array',items=PATCH_DECORATION_ITEM,description='对指定节点的装饰物进行增量增删改，无需重写整个 decorations 数组'))
VIEW_TARGET = dict(sceneId=dict(type='string'),revision=dict(type='integer'))
VIEW_FRAMING = dict(
    mode=dict(type='string',enum=['wireframe','solid','material','rendered','toon']),
    shadows=dict(type='boolean'),outline=dict(type='boolean'),
    selectIds=dict(type='array',maxItems=100,items=dict(type='string')),
    frame=dict(type='string',enum=['all','selection']),
    view=dict(type='string',enum=['top','bottom','front','back','left','right','iso']),
    position=VEC3,target=VEC3,
)
SCREEN_POINT = dict(x=dict(type='number',minimum=0,maximum=1,description='从左向右，0-1'),
                    y=dict(type='number',minimum=0,maximum=1,description='从上向下，0-1'))
VIEWPORT_TOOLS = [
    tool('viewport_get','读取可见编辑器的镜头，选中 ID，着色和光照状态。视口工具可传 sceneId 和 revision 锁定活动场景，均不写入工程。',VIEW_TARGET),
    tool('viewport_set','调整视口和选择。selectIds 传空数组清除选择。可先 frame 再切 view，或单独给 position 和 target 精确取景。toon 为原神风格渲染（三渲二光照，风格化天空，空气透视，泛光与风动植被）。',dict(**VIEW_TARGET,**VIEW_FRAMING)),
    tool('viewport_capture','获取当前三维画面 JPEG 和镜头信息。支持直接传入 view/frame/position/target/mode/selectIds 一次完成取景与截图。rendered 或 toon 可传 atmosphere 临时试光，仅该张图生效。',dict(
        **VIEW_TARGET,**VIEW_FRAMING,atmosphere=PATCH_FIELDS['settings']['properties']['atmosphere'],
        maxEdge=dict(type='integer',minimum=256,maximum=1600,default=1280))),
    tool('viewport_pick','按截图归一化坐标拾取可见场景，返回节点，世界坐标，表面法线和能否站立。忽略辅助线，未命中模型时尝试地平面。',dict(**VIEW_TARGET,**SCREEN_POINT),['x','y']),
]
VIEWPORT_NAMES = {entry['name'] for entry in VIEWPORT_TOOLS}
TOOLS.extend([
    tool('editor_status','检查服务，素材库，最近历史版本和工程摘要，服务离线时返回启动提示。',{}),
    tool('catalog_inspect','按资产或模板编号核对原生模型的尺寸，boundsCenter，footOffsetY，材质类型，三角面与预览修正。用结果 id 放置时将导出对应的 templateId，canonicalId 表示共用模型的主编号。传 includeThumbnails=true 可附带官方缩略图（最多 6 张）。',
         dict(assetIds=dict(type='array', minItems=1, maxItems=50, items=dict(type=['integer','string'])),
              assetId=dict(type=['string','integer']),
              includeThumbnails=dict(type='boolean',default=False,description='为 true 时附带官方 WebP 缩略图供多模态 AI 直接查看'))),
    tool('scene_query','按图层，名称，assetId 或空间包围盒分页查询场景节点，适合大场景低上下文开销检索。',dict(
        sceneId=dict(type='string'),
        query=dict(type='string',description='按节点 ID，名称，assetId 或图层模糊筛选'),
        layer=dict(type='string'),
        assetId=dict(type='string'),
        visibleOnly=dict(type='boolean',default=False),
        bounds=dict(type='object',required=['min','max'],additionalProperties=False,
                    properties=dict(min=VEC3,max=VEC3),description='空间范围筛选（节点坐标落在 min 到 max 内）'),
        fields=dict(type='string',enum=['summary','full'],default='summary'),
        limit=dict(type='integer',minimum=1,maximum=200,default=50),
        offset=dict(type='integer',minimum=0,maximum=100000,default=0),
    )),
    tool('scene_manage','管理多标签场景工作区：列出标签，新建草稿标签，切换活动标签或关闭标签。',dict(
        action=dict(type='string',enum=['list','open','activate','close']),
        sceneId=dict(type='string',description='activate 或 close 时的目标场景 ID'),
        name=dict(type='string',description='open 时的新场景名称'),
        activate=dict(type='boolean',default=True,description='open 时是否立即激活该标签'),
    ),['action']),
    tool('scene_patch','使用 scene_get 的 revision，原子地增删改节点，装饰物，组合，设置和工程需求。addNodes/updateNodes 支持 alignToGround=true 自动对齐地面。修改字段全部放在 ops 内，或全部放在顶层。',
         dict(revision=dict(type='integer'), sceneId=dict(type='string'), ops=dict(type='object',properties=PATCH_FIELDS,minProperties=1,additionalProperties=False), **PATCH_FIELDS), ['revision']),
    tool('scene_transform','对一组节点执行原子批量变换或阵列复制：平移，绕枢轴整体旋转，缩放，贴地对齐，以及等距/旋转阵列克隆。',dict(
        revision=dict(type='integer'),
        sceneId=dict(type='string'),
        nodeIds=dict(type='array',minItems=1,maxItems=500,items=dict(type='string')),
        translate=VEC3,
        rotate=VEC3,
        scale=dict(type=['number','array'],description='统一缩放系数或 [sx, sy, sz]'),
        pivot=VEC3,
        alignToGround=dict(type='boolean',default=False),
        groundY=dict(type='number',minimum=-1000000,maximum=1000000),
        array=dict(type='object',additionalProperties=False,properties=dict(
            count=dict(type='integer',minimum=1,maximum=100,default=1),
            stepPosition=VEC3,
            stepRotation=VEC3,
        )),
    ),['revision','nodeIds']),
    tool('scene_rollback','将场景回退到最近的历史快照版本（作为新 revision 提交，确保界面同步且不丢失后续编辑能力）。',dict(
        sceneId=dict(type='string'),
        targetRevision=dict(type='integer',description='目标历史 revision（优先于 steps）'),
        steps=dict(type='integer',minimum=1,maximum=20,default=1,description='向前回退步数，默认 1'),
    )),
    tool('scene_validate','对当前工程或传入工程展开组合，检查静态单位，剪切，预算，未绑定编号以及 AABB 悬空，沉地与重度穿插诊断。',dict(project=dict(type='object'))),
    tool('vfx_search','搜索千星奇域 VFX 特效库，支持按关键词，官方标签（中文名或ID），来源分组，循环类型，最大负荷上限与排序方式筛选。返回 total 和匹配列表（含 id，effectName，name，isLoop，duration，loadCost，memoryCost，tags）。',dict(
        query=dict(type='string',description='关键词（中文名，ID，Beyd_Eff_ 内部名或标签）'),
        tags=dict(type='array',items=dict(type=['integer','string']),maxItems=20,description='官方标签 ID 或中文标签名列表'),
        tagMode=dict(type='string',enum=['all','any'],default='all',description='多标签匹配模式：all=同时满足，any=任一满足'),
        sourceGroup=dict(type='string',description='特效来源分组名称'),
        loopMode=dict(type='string',enum=['all','loop','once'],default='all',description='循环过滤：all/loop/once'),
        readyOnly=dict(type='boolean',default=True,description='仅返回已解包可实时预览的特效'),
        maxLoadCost=dict(type='number',minimum=0,maximum=100000,description='最大负荷上限过滤'),
        sort=dict(type='string',enum=['ready_id','id','name','duration','loadCost','loadCostAsc'],default='ready_id'),
        limit=dict(type='integer',minimum=1,maximum=100,default=30),
        offset=dict(type='integer',minimum=0,maximum=10000,default=0),
    )),
    tool('vfx_inspect','按特效数字 ID 或内部名（Beyd_Eff_*）查询千星 VFX 详细属性（时长，循环，负荷，内存，缩放建议与标签）。传 includeThumbnails=true 可附带官方缩略图（最多 6 张）供视觉核验。',dict(
        ids=dict(type='array',minItems=1,maxItems=20,items=dict(type=['integer','string'])),
        id=dict(type=['integer','string']),
        includeThumbnails=dict(type='boolean',default=False),
    )),
    tool('vfx_queue','管理千星 VFX 导出队列或直接导出特效 .gia / 发送锚点到主场景编辑器。action 支持 get（查看队列与总负荷），add（追加特效条目），replace（覆盖队列），clear（清空），export（导出 GIA+ZIP），send_to_scene（将队列作为特效锚点写入当前场景）。',dict(
        action=dict(type='string',enum=['get','add','replace','clear','export','send_to_scene']),
        items=dict(type='array',maxItems=200,items=dict(
            type='object',
            additionalProperties=False,
            properties=dict(
                id=dict(type=['integer','string']),
                effectName=dict(type='string'),
                name=dict(type='string'),
                position=VEC3,
                rotation=VEC3,
                scale=VEC3,
            ),
        )),
        packageName=dict(type='string',description='export 时的导出包名'),
        showMarker=dict(type='boolean',default=False,description='export 或 send_to_scene 时锚点方块是否可见'),
        sceneId=dict(type='string',description='send_to_scene 时的目标场景 ID'),
    ),['action']),
])
TOOLS.extend(VIEWPORT_TOOLS)
for entry in TOOLS:
    schema = entry['inputSchema']
    schema['additionalProperties'] = False
    if entry['name']=='catalog_inspect':
        schema['minProperties'] = 1
    elif entry['name']=='vfx_inspect':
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


def http_config(url):
    endpoint = url.rstrip('/') + '/mcp'
    return dict(
        endpoint=endpoint,
        mcpServersHttpJson=pretty({'mcpServers': {TOOL: {'url': endpoint}}}),
        vscodeHttpJson=pretty({'servers': {TOOL: {'type': 'http', 'url': endpoint}}}),
    )


_READ_ONLY_POSTS = {
    '/api/catalog/inspect', '/api/project/query', '/api/project/validate',
    '/api/viewport/viewport_get', '/api/viewport/viewport_pick', '/api/vfx/inspect',
}


def _send_http(url, path, data=None, tool_name='editor_status'):
    global _HTTP_CONN
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or '127.0.0.1'
    port = parsed.port or 80
    body = None if data is None else json.dumps(data).encode('utf-8')
    headers = {
        'Host': f'{host}:{port}',
        'X-NahidaGIAStudio': '1',
        'X-NahidaGIAStudio-Client': 'mcp',
        'X-NahidaGIAStudio-Tool': tool_name,
        'Connection': 'keep-alive',
    }
    if body is not None:
        headers['Content-Type'] = 'application/json'
    method = 'GET' if body is None else 'POST'
    read_only = method == 'GET' or path in _READ_ONLY_POSTS
    with _CONN_LOCK:
        for attempt in range(2):
            if not read_only or _HTTP_CONN is None or _HTTP_CONN.host != host or _HTTP_CONN.port != port:
                if _HTTP_CONN is not None:
                    try:
                        _HTTP_CONN.close()
                    except OSError:
                        pass
                _HTTP_CONN = http.client.HTTPConnection(host, port, timeout=180)
            sending = False
            try:
                # Connect writes on a fresh socket so a stale endpoint can be
                # rediscovered safely before any request bytes have been sent.
                if not read_only:
                    _HTTP_CONN.connect()
                sending = True
                _HTTP_CONN.request(method, path, body=body, headers=headers)
                resp = _HTTP_CONN.getresponse()
                raw = resp.read()
                status = resp.status
                reason = resp.reason
                break
            except (http.client.HTTPException, OSError) as exc:
                try:
                    _HTTP_CONN.close()
                except OSError:
                    pass
                _HTTP_CONN = None
                if sending and not read_only:
                    # The operation may already have committed. ValueError also
                    # prevents api() from replaying it against a rediscovered URL.
                    raise ValueError('连接中断，操作可能已生效，未自动重试。请先检查当前状态。') from exc
                if attempt == 1:
                    raise
    if status >= 400:
        try:
            message = json.loads(raw)['error']
        except (KeyError, ValueError):
            message = reason
        raise ValueError(f'HTTP {status} - {message}')
    return json.loads(raw)


def api(path,data=None,tool_name='editor_status'):
    global _CACHED_URL, _CACHED_ENV_KEY
    pinned = getattr(_THREAD_LOCAL, 'url', None)
    if pinned:
        return _send_http(pinned, path, data, tool_name)
    env_key = (environment('URL'), environment('DATA_DIR'))
    with _CONN_LOCK:
        cached = _CACHED_URL if _CACHED_ENV_KEY == env_key else None
    if cached:
        try:
            return _send_http(cached, path, data, tool_name)
        except (http.client.HTTPException, OSError):
            reset_connection_cache()
    url, _ = discover(ROOT, tool_name=tool_name)
    with _CONN_LOCK:
        _CACHED_URL = url
        _CACHED_ENV_KEY = env_key
    return _send_http(url, path, data, tool_name)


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
        params = dict(q=args.get('query',''),category=args.get('category',''),
                      ready=str(args.get('ready',True)).lower(),
                      limit=min(100,args.get('limit',30)),
                      offset=max(0,args.get('offset',0)),
                      style=args.get('style',''),
                      excludePrimitives=str(args.get('excludePrimitives',False)).lower(),
                      sort=args.get('sort','relevance'))
        if 'minSize' in args: params['minSize'] = str(args['minSize'])
        if 'maxSize' in args: params['maxSize'] = str(args['maxSize'])
        return api('/api/catalog?'+urllib.parse.urlencode(params),tool_name=name)
    if name=='scene_get':
        params = {}
        if args.get('sceneId'): params['sceneId'] = args['sceneId']
        if args.get('includeNodes') is False: params['includeNodes'] = 'false'
        if args.get('includeDefinitions') is False: params['includeDefinitions'] = 'false'
        suffix = ('?' + urllib.parse.urlencode(params)) if params else ''
        return api('/api/project'+suffix,tool_name=name)
    if name=='scene_manage':
        action = args['action']
        if action=='list':
            return api('/api/scenes',tool_name=name)
        if action=='open':
            payload = dict(source='mcp-open', activate=args.get('activate', True))
            if args.get('name'): payload['name'] = args['name']
            return api('/api/scenes/open', payload, name)
        if action=='activate':
            return api('/api/scenes/activate', dict(sceneId=args['sceneId']), name)
        if action=='close':
            return api('/api/scenes/close', dict(sceneId=args['sceneId']), name)
    if name=='scene_replace':
        return api('/api/project',dict(**args,source='mcp'),name)
    if name=='scene_export':
        return api('/api/export',args,name)
    if name=='asset_recipes':
        return api('/api/ai/asset',dict(idea=args['idea'],mode='offline',allowPrimitives=args.get('allowPrimitives',False)),name)
    if name=='vfx_search':
        params = dict(
            q=args.get('query', ''),
            group=args.get('sourceGroup', ''),
            loop=args.get('loopMode', 'all'),
            readyOnly=str(args.get('readyOnly', True)).lower(),
            tagMode=args.get('tagMode', 'all'),
            sort=args.get('sort', 'ready_id'),
            limit=min(100, args.get('limit', 30)),
            offset=max(0, args.get('offset', 0)),
        )
        raw_tags = args.get('tags') or []
        t_ids = [str(t) for t in raw_tags if isinstance(t, int) or (isinstance(t, str) and t.strip().isdigit())]
        t_names = [str(t).strip() for t in raw_tags if isinstance(t, str) and t.strip() and not t.strip().isdigit()]
        if t_ids:
            params['tags'] = ','.join(t_ids)
        if t_names:
            params['tagNames'] = ','.join(t_names)
        if 'maxLoadCost' in args:
            params['maxLoadCost'] = str(args['maxLoadCost'])
        return api('/api/vfx/catalog?' + urllib.parse.urlencode(params), tool_name=name)
    if name=='vfx_inspect':
        ids = args.get('ids', [args.get('id')])
        return api('/api/vfx/inspect', dict(ids=ids, includeThumbnails=bool(args.get('includeThumbnails', False))), name)
    if name=='vfx_queue':
        action = args['action']
        if action == 'get':
            return api('/api/vfx/queue', tool_name=name)
        if action == 'clear':
            return api('/api/vfx/queue', dict(items=[]), name)
        if action in ('add', 'replace'):
            incoming = args.get('items') or []
            if not incoming:
                raise ValueError(f'{action} 需要提供 items 列表')
            # Resolve missing effectName/id via vfx_inspect
            lookups = [x for x in (it.get('id') if it.get('id') is not None else it.get('effectName') for it in incoming) if x is not None]
            meta_items = []
            for start in range(0, len(lookups), 20):
                meta_items.extend(api('/api/vfx/inspect', dict(ids=lookups[start:start + 20]), name).get('items', []))
            by_id = {m['id']: m for m in meta_items if 'id' in m}
            by_name = {m['effectName']: m for m in meta_items if 'effectName' in m}
            built = []
            for idx, it in enumerate(incoming):
                m = None
                if it.get('id') is not None and str(it['id']).lstrip('#').isdigit():
                    m = by_id.get(int(str(it['id']).lstrip('#')))
                if m is None and it.get('effectName'):
                    m = by_name.get(str(it['effectName']).strip())
                eid = int(str(it['id']).lstrip('#')) if it.get('id') is not None and str(it['id']).lstrip('#').isdigit() else (m['id'] if m else None)
                ename = str(it.get('effectName') or (m['effectName'] if m else '') or (f'Effect_{eid}' if eid else '')).strip()
                if not eid or not ename:
                    raise ValueError(f'第 {idx + 1} 项缺少有效特效 ID 或内部名')
                built.append(dict(
                    uid=f'mcp_{int(time.time() * 1000)}_{idx}',
                    id=eid,
                    effectName=ename,
                    name=str(it.get('name') or (m['name'] if m else ename)),
                    position=it.get('position', [0, 0, 0]),
                    rotation=it.get('rotation', [0, 0, 0]),
                    scale=it.get('scale', [1, 1, 1]),
                ))
            if action == 'add':
                cur = api('/api/vfx/queue', tool_name=name).get('queue', [])
                existing = [dict(uid=r['uid'], id=r['id'], effectName=r['effectName'], name=r['name'],
                                 position=r['position'], rotation=r['rotation'], scale=r['scale']) for r in cur]
                built = existing + built
            return api('/api/vfx/queue', dict(items=built), name)
        if action == 'export':
            items = args.get('items')
            if not items:
                items = api('/api/vfx/queue', tool_name=name).get('queue', [])
            if not items:
                raise ValueError('特效队列为空，请先 add 或直接传入 items')
            return api('/api/gia/export', dict(
                items=items,
                packageName=args.get('packageName', 'MiliastraVFX'),
                showMarker=bool(args.get('showMarker', False)),
            ), name)
        if action == 'send_to_scene':
            items = args.get('items')
            if not items:
                items = api('/api/vfx/queue', tool_name=name).get('queue', [])
            if not items:
                raise ValueError('特效队列为空，请先 add 或直接传入 items')
            payload = dict(items=items, showMarker=bool(args.get('showMarker', True)))
            if args.get('sceneId'):
                payload['sceneId'] = args['sceneId']
            return api('/api/vfx/send-to-scene', payload, name)
    routes = {
        'scene_patch':'/api/project/patch',
        'scene_query':'/api/project/query',
        'scene_transform':'/api/project/transform',
        'scene_rollback':'/api/project/rollback',
        'scene_validate':'/api/project/validate',
        'catalog_inspect':'/api/catalog/inspect',
    }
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
        if 'assetIds' not in args and 'assetId' not in args:
            raise ValueError('请提供 assetId 或 assetIds')
        ids=args.get('assetIds',[args.get('assetId')])
        if not 1<=len(ids)<=50 or any(type(i) not in (int,str) for i in ids):
            raise ValueError('请提供 1-50 个资产或模板编号')
    if name=='vfx_inspect':
        if 'ids' not in args and 'id' not in args:
            raise ValueError('请提供 id 或 ids')
        ids=args.get('ids',[args.get('id')])
        if not 1<=len(ids)<=20 or any(type(i) not in (int,str) for i in ids):
            raise ValueError('请提供 1-20 个特效 ID 或内部名')
    if name=='scene_manage':
        if args['action'] in ('activate','close') and not args.get('sceneId'):
            raise ValueError(f"{args['action']} 需要提供 sceneId")
    if name in ('viewport_set','viewport_capture'):
        if name=='viewport_set' and not args.keys()-VIEW_TARGET.keys():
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
            body = read_doc(DOCS[key])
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
            image = result.pop('jpeg', None) if name=='viewport_capture' else None
            thumbs = result.pop('thumbnails', None) if name in ('catalog_inspect', 'vfx_inspect') else None
            content = [dict(type='text',text=json.dumps(result,ensure_ascii=False))]
            if image:
                content.append(dict(type='image',mimeType='image/jpeg',data=image))
            if thumbs:
                for t in thumbs:
                    content.append(dict(type='text',text=f"缩略图 {t['id']} ({t['name']})"))
                    content.append(dict(type='image',mimeType='image/webp',data=t['webp']))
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
        for key, count in [('tools',len(TOOLS)),('resources',len(RESOURCES)),('prompts',len(PROMPTS))]:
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
