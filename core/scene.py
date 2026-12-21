import copy,json,math,re,uuid,threading
from pathlib import Path
from .appearance import (
    APPEARANCE_BOOL_KEYS,
    APPEARANCE_KEYS,
    export_appearance_fields,
    validate_appearance,
)
from .math3d import combine,decompose

SCHEMA='nahidagia/1'
MAX_NODES=16000
COMPONENT_BUDGET=16000
def uid(prefix='n'):return prefix+'_'+uuid.uuid4().hex[:12]
def empty(name='未命名场景'):
    return dict(schema=SCHEMA,name=name,nodes=[],definitions={},settings=dict(snap=1,rotateSnap=15,atmosphere='studio'),design=None)

def vec(value,default,scale=False):
    v=default if value is None else value
    if not isinstance(v,(list,tuple)) or len(v)!=3 or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in v):raise ValueError('三维参数必须由三个有限数字组成')
    if scale and any(x<.001 or x>10000 for x in v):raise ValueError('缩放必须在 0.001–10000 之间')
    if any(abs(x)>1000000 for x in v):raise ValueError('位置/角度超出本工具可处理范围')
    return list(map(float,v))

def native_template(asset_id):
    if re.fullmatch(r'template:[1-9][0-9]{0,9}', asset_id):
        tid = int(asset_id[9:])
        if tid <= 0xffffffff:
            return tid
    return None


def validate_terrain(terrain):
    if not isinstance(terrain, dict) or terrain.get('cellSize') != 5:
        raise ValueError('地形格尺寸须为 5 米')
    origin = vec(terrain.get('origin'), [0, 0, 0])
    cells = terrain.get('cells')
    if not isinstance(cells, list) or len(cells) > 65536:
        raise ValueError('地形格清单无效')
    terrain['name'] = str(terrain.get('name') or '地形')[:160]
    if type(terrain.setdefault('visible', True)) is not bool:
        raise ValueError('地形可见性须为布尔值')
    seen = set()
    tile_count = 0
    for cell in cells:
        if not isinstance(cell, dict):
            raise ValueError('地形格必须为对象')
        for key in ('gx', 'gz', 'layers', 'biome'):
            v = cell.get(key)
            if type(v) is not int or not 0 <= v <= 65535:
                raise ValueError('地形格坐标、层数或材质无效')
        if any(type(cell.get(key)) is not bool for key in ('surface','water')):
            raise ValueError('地形格水面或表层标记无效')
        gx, gz = cell['gx'], cell['gz']
        cell_origin = origin
        if 'origin' in cell:
            cell_origin = cell['origin'] = vec(cell['origin'], origin)
        ox, oy, oz = cell_origin
        x, z = -(ox+(gx+.5)*5), oz+(gz+.5)*5
        if (x,oy,z) in seen:
            raise ValueError('重复的地形格坐标')
        seen.add((x,oy,z))
        tile_count += 1 if cell['water'] else cell['layers']
        cell.update(x=x, z=z, topY=oy+cell['layers']*2.5, waterY=oy+2.32)
    if tile_count > 262144:
        raise ValueError('地形层数超过预览预算')
    water = sum(c['water'] for c in cells)
    terrain.update(origin=origin, waterCount=water, landCount=len(cells)-water)


def validate(scene,catalog):
    if not isinstance(scene,dict) or scene.get('schema') not in (SCHEMA,'maplemw/1'):raise ValueError(f'请打开 NahidaGIAStudio 工程（{SCHEMA}）')
    s=copy.deepcopy(scene);s['schema']=SCHEMA;defs=s.get('definitions',{})
    if not isinstance(defs,dict) or len(defs)>300:raise ValueError('自定义资产数量超出本工具预算')
    if not isinstance(s.get('nodes'),list) or len(s['nodes'])>MAX_NODES:raise ValueError(f'本工具单工程最多 {MAX_NODES} 个对象')
    seen=set()
    def decoration(d):
        if not isinstance(d,dict):raise ValueError('装饰物必须为对象')
        if not isinstance(d.get('id'),str) or not d['id'] or len(d['id'])>100:raise ValueError('装饰物缺少唯一标识')
        a=str(d.get('assetId',''))
        if a not in catalog.by_id and native_template(a) is None:raise ValueError('未找到装饰物资产：'+a)
        d['assetId']=a;d['name']=str(d.get('name',catalog.by_id.get(a,{}).get('name',a)))[:160]
        d['position']=vec(d.get('position'),[0,0,0]);d['rotation']=vec(d.get('rotation'),[0,0,0]);d['scale']=vec(d.get('scale'),[1,1,1],True)
        d['visible']=bool(d.get('visible',True))
        if type(d.get('collision',True)) is not bool:raise ValueError('碰撞须为布尔值')
        if type(d.get('climb',False)) is not bool:raise ValueError('攀爬须为布尔值')
        validate_appearance(d, is_primitive=bool(catalog.by_id.get(a,{}).get('primitive')))

    def node(n):
        if not isinstance(n,dict):raise ValueError('物件必须为对象')
        if not isinstance(n.get('id'),str) or not n['id'] or len(n['id'])>100:raise ValueError('物件缺少唯一标识')
        a=str(n.get('assetId',''))
        if a not in catalog.by_id and a not in defs and native_template(a) is None:raise ValueError('未找到资产：'+a)
        n['assetId']=a;n['name']=str(n.get('name',catalog.by_id.get(a,{}).get('name',a)))[:160]
        n['position']=vec(n.get('position'),[0,0,0]);n['rotation']=vec(n.get('rotation'),[0,0,0]);n['scale']=vec(n.get('scale'),[1,1,1],True)
        n['visible']=bool(n.get('visible',True));n['locked']=bool(n.get('locked',False));n['layer']=str(n.get('layer','场景'))[:80]
        if type(n.get('collision',True)) is not bool:raise ValueError('碰撞须为布尔值')
        if type(n.get('climb',False)) is not bool:raise ValueError('攀爬须为布尔值')
        if n.get('modelVisible') is None:n.pop('modelVisible',None)
        elif type(n['modelVisible']) is not bool:raise ValueError('模型可见须为布尔值')
        validate_appearance(n, is_primitive=bool(catalog.by_id.get(a,{}).get('primitive')))
        if 'decorations' in n and n['decorations'] is not None:
            decs = n['decorations']
            if not isinstance(decs,list) or len(decs)>999:raise ValueError('单个实体的装饰物数量须在 0–999 之间')
            dec_ids=set()
            for d in decs:
                decoration(d)
                if d['id'] in dec_ids:raise ValueError('同一实体的装饰物标识重复')
                dec_ids.add(d['id'])
    for key,d in defs.items():
        if not isinstance(d,dict) or not isinstance(d.get('components'),list) or not 1<=len(d['components'])<=999:raise ValueError('组合物件需包含 1–999 个组件')
        if key in catalog.by_id or native_template(key):raise ValueError('自定义资产不能覆盖游戏物件')
        for c in d['components']:node(c)
    for n in s['nodes']:
        node(n)
        if n['id'] in seen:raise ValueError('场景物件标识重复')
        seen.add(n['id'])
    heights={}
    def acyclic(k,stack):
        if k in stack:raise ValueError('自定义资产出现循环引用')
        if len(stack)>8:raise ValueError('组合层级过深')
        if k in heights:return heights[k]
        if k in defs:
            h=1+max(acyclic(c['assetId'],stack+[k]) for c in defs[k]['components'])
            if h>8:raise ValueError('组合层级过深')
            heights[k]=h;return h
        return 0
    for k in defs:acyclic(k,[])
    s['name']=str(s.get('name','未命名场景'))[:120];s['definitions']=defs
    settings=s.get('settings') or {}
    if not isinstance(settings,dict):raise ValueError('工程设置无效')
    for k,default,lo,hi in [('snap',1,0,100),('rotateSnap',15,1,180)]:
        v=settings.get(k,default)
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('吸附设置无效')
        settings[k]=v
    floor=settings.get('groundHeight',0)
    if isinstance(floor,bool) or not isinstance(floor,(int,float)) or not math.isfinite(floor) or abs(floor)>1000000:raise ValueError('地面高度无效')
    settings['groundHeight']=floor
    if settings.setdefault('atmosphere','studio') not in ('studio','daylight','sunset','night'):
        raise ValueError('未知的场景光照预设')
    if any(type(settings.get(key,True)) is not bool for key in ('lampGlow','grid')):
        raise ValueError('场景效果开关须为布尔值')
    if 'terrain' in s:validate_terrain(s['terrain'])
    s['settings']=settings
    return s

def flatten(scene,catalog):
    return _flatten_validated(validate(scene,catalog),catalog)


def _flatten_validated(s,catalog):
    out=[];blocked=[];visited=0
    def visit(n,parent=None,path='',depth=0,root_id=None):
        nonlocal visited
        visited+=1
        if visited>40000:raise ValueError('展开后的场景超过本工具预算，请分场景导出')
        if not n.get('visible',True):return
        root_id=root_id or n['id']
        transform=combine(parent,n);key=n['assetId'];name=path+n['name']
        if key in s['definitions']:
            for c in s['definitions'][key]['components']:visit(c,transform,name+' / ',depth+1,root_id)
            return
        template_id = native_template(key)
        if template_id is None:
            asset = catalog.by_id[key]
            template_id = int(key) if key != asset['id'] and key.isdecimal() else asset['templateId']
        if len(out)+len(blocked)>=COMPONENT_BUDGET:raise ValueError(f'展开后的场景超过本工具 {COMPONENT_BUDGET} 组件预算，请分场景导出')
        trs=decompose(transform)
        if not template_id:blocked.append(dict(id=root_id,componentId=n['id'],name=name,assetId=key,position=trs['position']));return
        item=dict(name=name[:180],template_id=template_id,asset_id=key,source_id=n['id'],**trs,collision=bool(n.get('collision',True)),climb=bool(n.get('climb',False)),model_visible=bool(n.get('modelVisible',True)),**export_appearance_fields(n))
        if n.get('decorations'):
            dec_items=[]
            for d in n['decorations']:
                if not d.get('visible',True):continue
                dk=d['assetId']
                dtid=native_template(dk)
                if dtid is None:
                    dasset=catalog.by_id[dk]
                    dtid=int(dk) if dk!=dasset['id'] and dk.isdecimal() else dasset['templateId']
                if not dtid:
                    blocked.append(dict(id=root_id,componentId=d['id'],name=f"{name} / {d['name']}",assetId=dk,position=trs['position']))
                    continue
                dec_items.append(dict(
                    name=d['name'][:180],
                    template_id=dtid,
                    asset_id=dk,
                    source_id=d['id'],
                    position=list(d['position']),
                    rotation=list(d['rotation']),
                    scale=list(d['scale']),
                    collision=bool(d.get('collision',True)),
                    climb=bool(d.get('climb',False)),
                    **export_appearance_fields(d),
                ))
            if dec_items:
                item['decorations']=dec_items
        out.append(item)
    for n in s['nodes']:visit(n)
    return out,blocked

def preflight(scene, catalog):
    report = dict(valid=False, exportReady=False, visibleObjects=0, expandedComponents=0,
                  staticEntities=0, blocked=[], warnings=[], componentBudget=COMPONENT_BUDGET)
    try:
        scene = validate(scene, catalog)
        report['visibleObjects'] = sum(n['visible'] for n in scene['nodes'])
        objects, blocked = _flatten_validated(scene, catalog)
    except (TypeError, ValueError) as error:
        report['warnings'].append(str(error))
        return report
    seen = set()
    duplicates = 0
    for item in [*objects, *blocked]:
        key = (item.get('asset_id') or item.get('assetId'), tuple(item['position']))
        duplicates += key in seen
        seen.add(key)
    if duplicates:
        report['warnings'].append(f'{duplicates} 个同资产物件位置完全重合')
    if not objects and not blocked:
        report['warnings'].append('场景没有可见物件')
    report.update(valid=True, exportReady=bool(objects) and not blocked, blocked=blocked,
                  expandedComponents=len(objects)+len(blocked), staticEntities=len(objects))
    return report


class ProjectStore:
    MAX_OPEN_SCENES = 32

    def __init__(self, root, catalog):
        self.root = Path(root)
        self.directory = self.root / 'scenes'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'current.nahidagia.json'
        self.manifest = self.root / 'scenes.json'
        self.catalog = catalog
        self.lock = threading.RLock()
        self.entries = {}
        self.workspace_seq = 0
        mirror = self.path if self.path.exists() else self.root / 'current.maplemw.json'
        self.fresh = not self.manifest.exists() and not mirror.exists()
        if self.manifest.is_file():
            self._restore(mirror)
        else:
            scene = json.loads(mirror.read_text('utf-8-sig')) if mirror.is_file() else empty()
            key = uid('s')
            self._commit({key:dict(project=validate(scene,catalog),revision=0,source='startup')}, key)

    def _restore(self, mirror):
        try:
            index = json.loads(self.manifest.read_text('utf-8-sig'))
            active, seq, items = index['activeSceneId'], index['workspaceSeq'], index['scenes']
            if not isinstance(items, list) or not items or type(seq) is not int or seq < 1:
                raise ValueError
            ids = set()
            for item in items:
                key, rev = item['id'], item['revision']
                if (not re.fullmatch(r's_[0-9a-f]{12}', key) or key in ids or type(rev) is not int
                        or not 0 <= rev < seq or not isinstance(item['source'], str)):
                    raise ValueError
                ids.add(key)
            if active not in ids:
                raise ValueError
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError('场景窗口索引无效') from exc

        entries = {}
        repaired = False
        damaged = []
        for item in items:
            key, rev = item['id'], item['revision']
            snapshot = self._snapshot(key,rev)
            # Read the original revision before falling back to the active scene's mirror.
            legacy = self.directory / f'{key}.{rev}.maplemw.json'
            if not snapshot.exists() and legacy.is_file():
                snapshot = legacy
                repaired = True
            try:
                project = validate(json.loads(snapshot.read_bytes()), self.catalog)
            except (FileNotFoundError, ValueError):
                repaired = True
                if snapshot != legacy and snapshot.is_file():
                    damaged.append(snapshot)
                candidates = []
                for path in self.directory.glob(f'{key}.*.nahidagia.json'):
                    version = path.name.split('.')[1]
                    if version.isdecimal() and int(version) < rev:
                        candidates.append((int(version), path))
                backups = ([mirror] if key == active else []) + [p for _,p in sorted(candidates,reverse=True)]
                for path in backups:
                    try:
                        project = validate(json.loads(path.read_bytes()), self.catalog)
                        break
                    except (FileNotFoundError, ValueError):
                        continue
                else:
                    continue
                rev = seq
                seq += 1
            entries[key] = dict(project=project,revision=rev,source=item['source'])
        if not entries:
            raise ValueError('没有可恢复的场景快照，请检查工程备份')
        for path in damaged:
            path.rename(path.with_suffix('.corrupt-' + uuid.uuid4().hex))
        self.workspace_seq = seq
        if repaired:
            self._commit(entries, active if active in entries else next(iter(entries)))
        else:
            self.entries, self.active_id = entries, active
            self._write(self.path, self.scene)
        live = {self._snapshot(k,v['revision']) for k,v in entries.items()}
        for path in self.directory.iterdir():
            if path not in live and re.fullmatch(r's_[0-9a-f]{12}\.[0-9]+\.nahidagia\.(?:json|tmp)',path.name):
                self._discard_snapshot(path)
        self._discard_snapshot(self.manifest.with_suffix('.tmp'))

    @staticmethod
    def _discard_snapshot(path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # Retry orphan cleanup after restart.

    @property
    def scene(self):
        return self.entries[self.active_id]['project']

    @property
    def rev(self):
        return self.entries[self.active_id]['revision']

    @property
    def source(self):
        return self.entries[self.active_id]['source']

    def _snapshot(self, key, revision):
        return self.directory / f'{key}.{revision}.nahidagia.json'

    @staticmethod
    def _write(path, data):
        tmp = path.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False), 'utf-8')
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    def _commit(self, entries, active):
        # The manifest atomically selects immutable document revisions. On restart
        # current.nahidagia.json is regenerated from that committed selection.
        old = self.entries
        seq = self.workspace_seq + 1
        index = dict(activeSceneId=active, workspaceSeq=seq, scenes=[
            dict(id=k, revision=v['revision'], source=v['source']) for k,v in entries.items()])
        mirror_changed = not old or entries[active] is not old[self.active_id]
        created = []
        mirror_written = False
        try:
            for key, state in entries.items():
                if state is not old.get(key):
                    snapshot = self._snapshot(key,state['revision'])
                    if not snapshot.exists():
                        created.append(snapshot)
                    self._write(snapshot, state['project'])
            if mirror_changed:
                self._write(self.path, entries[active]['project'])
                mirror_written = True
            self._write(self.manifest, index)
        except (OSError, ValueError):
            for path in created:
                self._discard_snapshot(path)
            if old and mirror_written:
                self._write(self.path, self.scene)
            raise
        self.entries, self.active_id, self.workspace_seq = entries, active, seq
        for key, state in old.items():
            if state is not entries.get(key):
                self._discard_snapshot(self._snapshot(key,state['revision']))

    def _require_scene(self, key):
        if not isinstance(key,str) or key not in self.entries:
            raise ValueError('场景窗口不存在')
        return key

    def list_scenes(self):
        with self.lock:
            scenes = []
            for key,state in self.entries.items():
                project = state['project']
                scenes.append(dict(id=key, name=project['name'], revision=state['revision'], source=state['source'],
                                   nodeCount=len(project['nodes']), hasTerrain='terrain' in project,
                                   atmosphere=project['settings'].get('atmosphere','studio')))
            return dict(activeSceneId=self.active_id, workspaceSeq=self.workspace_seq, scenes=scenes)

    def get(self, scene_id=None):
        with self.lock:
            return copy.deepcopy(self.entries[self.active_id if scene_id is None else self._require_scene(scene_id)])

    def workspace(self):
        with self.lock:
            return {**self.get(), **self.list_scenes()}

    def open_scene(self, project=None, name=None, activate=True, source='web-new'):
        with self.lock:
            if len(self.entries) >= self.MAX_OPEN_SCENES:
                raise ValueError(f'最多同时打开 {self.MAX_OPEN_SCENES} 个场景窗口')
            if type(activate) is not bool or not isinstance(source,str):
                raise ValueError('场景打开参数无效')
            scene = validate(empty(name or '未命名场景') if project is None else project,self.catalog)
            key = uid('s')
            entries = {**self.entries,key:dict(project=scene,revision=self.workspace_seq,source=source)}
            self._commit(entries, key if activate else self.active_id)
            return self.workspace()

    def activate_scene(self, key):
        with self.lock:
            self._require_scene(key)
            if key != self.active_id:self._commit(self.entries,key)
            return self.workspace()

    def close_scene(self, key):
        with self.lock:
            self._require_scene(key)
            position = list(self.entries).index(key)
            entries = self.entries.copy()
            del entries[key]
            if not entries:
                entries[uid('s')] = dict(project=validate(empty(),self.catalog),revision=self.workspace_seq,source='web-new')
            active = self.active_id if self.active_id in entries else list(entries)[min(position,len(entries)-1)]
            self._commit(entries,active)
            return self.workspace()

    def put(self,scene,revision=None,source='web',scene_id=None):
        s=validate(scene,self.catalog)
        with self.lock:
            key = self.active_id if scene_id is None else scene_id
            self._require_scene(key)
            if not isinstance(source,str) or (revision is not None and type(revision) is not int):
                raise ValueError('保存来源或工程版本无效')
            if revision is not None and revision!=self.entries[key]['revision']:raise RuntimeError('工程已被另一端更新，请重新载入后继续')
            self._save(key,s,source)
            return self.get(key)

    def _save(self, key, scene, source):
        revision = self.workspace_seq  # Distinct across tabs, including legacy MCP clients without sceneId.
        state = dict(project=scene,revision=revision,source=source)
        self._commit({**self.entries,key:state}, self.active_id)

    def patch(self, ops, revision, source='mcp', scene_id=None):
        if type(revision) is not int:
            raise ValueError('scene_patch 需要整数 revision')
        types = dict(name=str, settings=dict, upsertDefinitions=dict, removeDefinitions=list,
                     removeNodes=list, addNodes=list, updateNodes=list, design=(dict, type(None)))
        if not isinstance(ops, dict) or not ops:
            raise ValueError('ops 必须包含至少一项修改')
        for key, value in ops.items():
            if key not in types or not isinstance(value, types[key]):
                raise ValueError('无效的补丁字段：'+key)
        with self.lock:
            scene_key = self.active_id if scene_id is None else self._require_scene(scene_id)
            state = self.entries[scene_key]
            if revision != state['revision']:
                raise RuntimeError('revision 冲突，请重新读取工程后合并修改')
            scene = copy.deepcopy(state['project'])
            for key in ('name','design'):
                if key in ops:
                    scene[key] = copy.deepcopy(ops[key])
            settings = ops.get('settings', {})
            if settings.keys() - {'snap','rotateSnap','groundHeight','atmosphere','lampGlow','grid'}:
                raise ValueError('未知的工程设置')
            scene['settings'].update(settings)
            defs = scene['definitions']
            defs.update(copy.deepcopy(ops.get('upsertDefinitions', {})))
            for key in ops.get('removeDefinitions', []):
                if key not in defs:
                    raise ValueError('组合不存在：'+str(key))
                del defs[key]
            nodes = {n['id']: n for n in scene['nodes']}
            removed = ops.get('removeNodes', [])
            for key in removed:
                if key not in nodes:
                    raise ValueError('待删除物件不存在：'+str(key))
                del nodes[key]
            def check_fields(data):
                if not isinstance(data,dict):
                    raise ValueError('物件修改必须是对象')
                for k in ('visible','locked','collision','climb','modelVisible',*APPEARANCE_BOOL_KEYS):
                    if k in data and data[k] is not None and type(data[k]) is not bool:
                        raise ValueError(k+' 必须为布尔值')
                for k in ('name','id','layer','assetId'):
                    if k in data and not isinstance(data[k],str):
                        raise ValueError(k+' 必须为字符串')
                if 'color' in data and data['color'] is not None and not isinstance(data['color'],str):
                    raise ValueError('颜色须为 #RRGGBB')
                if 'decorations' in data and data['decorations'] is not None and not isinstance(data['decorations'],list):
                    raise ValueError('decorations 必须为列表')

            added, updated = [], []
            for data in ops.get('addNodes', []):
                check_fields(data)
                n = copy.deepcopy(data)
                if 'id' not in n:
                    n['id'] = uid()
                key = n['id']
                if key in nodes:
                    raise ValueError('场景物件标识重复')
                asset = self.catalog.by_id.get(n.get('assetId'), defs.get(n.get('assetId'), {}))
                n.setdefault('name', asset.get('name', n.get('assetId')))
                n.setdefault('layer', asset.get('category','场景'))
                n.setdefault('position', [0, scene['settings'].get('groundHeight',0), 0])
                nodes[key] = n
                added.append(key)
            allowed = {'id','name','assetId','position','rotation','scale','visible','locked','layer','collision','climb','modelVisible','decorations',*APPEARANCE_KEYS}
            for changes in ops.get('updateNodes', []):
                check_fields(changes)
                if changes.keys() - allowed or changes.get('id') not in nodes:
                    raise ValueError('无效的物件更新或物件不存在')
                nodes[changes['id']].update(copy.deepcopy(changes))
                updated.append(changes['id'])
            scene['nodes'] = list(nodes.values())
            validated = validate(scene, self.catalog)
            _flatten_validated(validated, self.catalog)
            self._save(scene_key, validated, source)
            return dict(revision=self.entries[scene_key]['revision'], name=validated['name'], nodeCount=len(nodes),
                        definitionCount=len(defs), addedIds=added, updatedIds=updated, removedIds=removed)
