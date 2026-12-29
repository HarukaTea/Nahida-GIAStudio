import copy,json,math,re,uuid,threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from .appearance import (
    APPEARANCE_BOOL_KEYS,
    APPEARANCE_KEYS,
    export_appearance_fields,
    validate_appearance,
)
from .math3d import add,affine,combine,decompose,euler,mm,mv,rotation

SCHEMA='nahidagia/1'
MAX_NODES=16000
COMPONENT_BUDGET=16000
def uid(prefix='n'):return prefix+'_'+uuid.uuid4().hex[:12]
def empty(name='未命名场景'):
    return dict(schema=SCHEMA,name=name,nodes=[],definitions={},settings=dict(snap=1,rotateSnap=15,atmosphere='studio'),design=None)

def vec(value,default,scale=False):
    v=default if value is None else value
    if not isinstance(v,(list,tuple)) or len(v)!=3 or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in v):raise ValueError('三维参数必须由三个有限数字组成')
    if scale and any(x<.001 or x>10000 for x in v):raise ValueError('缩放必须在 0.001-10000 之间')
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
                raise ValueError('地形格坐标，层数或材质无效')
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
            if not isinstance(decs,list) or len(decs)>999:raise ValueError('单个实体的装饰物数量须在 0-999 之间')
            dec_ids=set()
            for d in decs:
                decoration(d)
                if d['id'] in dec_ids:raise ValueError('同一实体的装饰物标识重复')
                dec_ids.add(d['id'])
    for key,d in defs.items():
        if not isinstance(d,dict) or not isinstance(d.get('components'),list) or not 1<=len(d['components'])<=999:raise ValueError('组合物件需包含 1-999 个组件')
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
    objects, blocked, _ = _flatten_validated(validate(scene,catalog),catalog)
    return objects, blocked


def _flatten_validated(s,catalog):
    out=[];blocked=[];visited=0;expanded=0
    def visit(n,parent=None,path='',depth=0,root_id=None):
        nonlocal visited, expanded
        visited+=1
        if visited>40000:raise ValueError('展开后的场景超过本工具预算，请分场景导出')
        if not n.get('visible',True):return
        root_id=root_id or n['id']
        transform=combine(parent,n);key=n['assetId'];name=path+n['name']
        decorations = [d for d in n.get('decorations') or () if d['visible']]
        if key in s['definitions']:
            if decorations:
                raise ValueError(f'组合节点「{name}」不能直接挂接装饰物，请将装饰物挂接到组内实体')
            for c in s['definitions'][key]['components']:visit(c,transform,name+' / ',depth+1,root_id)
            return
        # Count each visible instance, including its attachments, even when unbound.
        expanded += 1 + len(decorations)
        if expanded > COMPONENT_BUDGET:
            raise ValueError(f'展开后的场景超过本工具 {COMPONENT_BUDGET} 组件预算，请分场景导出')
        template_id = native_template(key)
        if template_id is None:
            asset = catalog.by_id[key]
            template_id = int(key) if key != asset['id'] and key.isdecimal() else asset['templateId']
        trs=decompose(transform)
        if not template_id:
            blocked.append(dict(id=root_id,componentId=n['id'],name=name,assetId=key,position=trs['position']))
        item=dict(name=name[:180],template_id=template_id,asset_id=key,source_id=n['id'],**trs,collision=bool(n.get('collision',True)),climb=bool(n.get('climb',False)),model_visible=bool(n.get('modelVisible',True)),**export_appearance_fields(n))
        if decorations:
            dec_items=[]
            for d in decorations:
                if d.get('decorations'):
                    raise ValueError(f'装饰物「{d["name"]}」不能嵌套挂接其他装饰物')
                dk=d['assetId']
                dtid=native_template(dk)
                if dtid is None:
                    dasset=catalog.by_id[dk]
                    dtid=int(dk) if dk!=dasset['id'] and dk.isdecimal() else dasset['templateId']
                if not dtid:
                    position = add(transform[1], mv(transform[0], d['position']))
                    blocked.append(dict(id=root_id,componentId=d['id'],name=f"{name} / {d['name']}",assetId=dk,position=position))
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
        if template_id:
            out.append(item)
    for n in s['nodes']:visit(n)
    return out,blocked,expanded

def world_aabb(node_data, catalog, definitions=None, parent=None, depth=0):
    if depth > 8:
        return None
    xform = combine(parent, node_data)
    key = node_data.get('assetId') or node_data.get('asset_id') or ''
    if definitions and key in definitions:
        mn = [float('inf')] * 3
        mx = [float('-inf')] * 3
        found = False
        for c in definitions[key].get('components', []):
            if not c.get('visible', True):
                continue
            sub = world_aabb(c, catalog, definitions, xform, depth + 1)
            if sub:
                found = True
                for i in range(3):
                    mn[i] = min(mn[i], sub[0][i])
                    mx[i] = max(mx[i], sub[1][i])
        return (mn, mx) if found else None
    asset = catalog.by_id.get(key)
    if not asset:
        return None
    dims = asset.get('dimensions') or [1.0, 1.0, 1.0]
    bc = asset.get('boundsCenter') or [0.0, dims[1] / 2.0, 0.0]
    hx, hy, hz = dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0
    m, p = xform
    mn = [float('inf')] * 3
    mx = [float('-inf')] * 3
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                corner = [bc[0] + sx * hx, bc[1] + sy * hy, bc[2] + sz * hz]
                w = add(p, mv(m, corner))
                for i in range(3):
                    if w[i] < mn[i]:
                        mn[i] = w[i]
                    if w[i] > mx[i]:
                        mx[i] = w[i]
    return mn, mx


def align_node_to_ground(node_data, catalog, definitions, ground_y):
    box = world_aabb(node_data, catalog, definitions)
    if not box:
        return
    min_y = box[0][1]
    if math.isfinite(min_y):
        node_data['position'][1] = round(node_data['position'][1] + (ground_y - min_y), 4)


def preflight(scene, catalog):
    report = dict(valid=False, exportReady=False, visibleObjects=0, expandedComponents=0,
                  staticEntities=0, blocked=[], warnings=[], componentBudget=COMPONENT_BUDGET,
                  diagnostics=dict(duplicates=[], floating=[], buried=[], intersections=[]))
    try:
        scene = validate(scene, catalog)
        report['visibleObjects'] = sum(n['visible'] for n in scene['nodes'])
        objects, blocked, expanded = _flatten_validated(scene, catalog)
    except (TypeError, ValueError) as error:
        report['warnings'].append(str(error))
        return report
    seen = {}
    dup_items = []
    for item in [*objects, *blocked]:
        aid = item.get('asset_id') or item.get('assetId')
        key = (aid, tuple(round(x, 4) for x in item['position']))
        if key in seen:
            dup_items.append(dict(id=item.get('source_id') or item.get('id'), name=item['name'], assetId=aid))
        else:
            seen[key] = item
    if dup_items:
        report['warnings'].append(f'{len(dup_items)} 个同资产物件位置完全重合')
    if not objects and not blocked:
        report['warnings'].append('场景没有可见物件')

    ground_y = float(scene.get('settings', {}).get('groundHeight') or 0.0)
    boxes = []
    for item in objects:
        if not item.get('model_visible', True):
            continue
        box = world_aabb(item, catalog)
        if not box:
            continue
        mn, mx = box
        size = [mx[i] - mn[i] for i in range(3)]
        vol = size[0] * size[1] * size[2]
        asset = catalog.by_id.get(item['asset_id'], {})
        is_flat = size[1] <= 0.15 or asset.get('previewMaterial') == 'water'
        boxes.append(dict(id=item.get('source_id'), name=item['name'], assetId=item['asset_id'],
                          mn=mn, mx=mx, size=size, maxDim=max(size), vol=vol, isFlat=is_flat))

    floating = []
    buried = []
    for idx, b in enumerate(boxes):
        if b['isFlat']:
            continue
        if b['mx'][1] < ground_y - 0.1 or (b['size'][1] > 0.4 and (ground_y - b['mn'][1]) / b['size'][1] > 0.45):
            buried.append(dict(id=b['id'], name=b['name'], assetId=b['assetId'],
                               minY=round(b['mn'][1], 3), maxY=round(b['mx'][1], 3), groundY=ground_y))
        elif b['mn'][1] > ground_y + 0.5:
            supported = False
            for j, other in enumerate(boxes):
                if j == idx:
                    continue
                if (other['mn'][0] <= b['mx'][0] + 0.05 and other['mx'][0] >= b['mn'][0] - 0.05 and
                        other['mn'][2] <= b['mx'][2] + 0.05 and other['mx'][2] >= b['mn'][2] - 0.05 and
                        b['mn'][1] - 0.6 <= other['mx'][1] <= b['mn'][1] + 0.5):
                    supported = True
                    break
            if not supported:
                floating.append(dict(id=b['id'], name=b['name'], assetId=b['assetId'],
                                     minY=round(b['mn'][1], 3), groundY=ground_y))

    intersections = []
    large = [b for b in boxes if b['maxDim'] >= 2.0 and b['vol'] > 0.1 and not b['isFlat']]
    if len(large) <= 400:
        for i in range(len(large)):
            a = large[i]
            for j in range(i + 1, len(large)):
                b = large[j]
                if a['id'] and a['id'] == b['id']:
                    continue
                ox = min(a['mx'][0], b['mx'][0]) - max(a['mn'][0], b['mn'][0])
                if ox <= 0.05:
                    continue
                oy = min(a['mx'][1], b['mx'][1]) - max(a['mn'][1], b['mn'][1])
                if oy <= 0.05:
                    continue
                oz = min(a['mx'][2], b['mx'][2]) - max(a['mn'][2], b['mn'][2])
                if oz <= 0.05:
                    continue
                ratio = (ox * oy * oz) / min(a['vol'], b['vol'])
                if ratio > 0.35:
                    intersections.append(dict(aId=a['id'], aName=a['name'], bId=b['id'], bName=b['name'],
                                              overlapRatio=round(min(1.0, ratio), 2)))
                    if len(intersections) >= 30:
                        break
            if len(intersections) >= 30:
                break

    if floating:
        report['warnings'].append(f'{len(floating)} 个可见物件疑似悬空（底部高于地面 0.5 米且下方无支撑）')
    if buried:
        report['warnings'].append(f'{len(buried)} 个可见物件疑似严重沉地')
    if intersections:
        report['warnings'].append(f'{len(intersections)} 对大型物件疑似重度穿插')
    report['diagnostics'] = dict(duplicates=dup_items[:30], floating=floating[:30],
                                 buried=buried[:30], intersections=intersections)
    report.update(valid=True, exportReady=bool(objects) and not blocked, blocked=blocked,
                  expandedComponents=expanded, staticEntities=len(objects))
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
        self.history = {}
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
            self.history.pop(key, None)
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

    def _record_history(self, key, state):
        ring = self.history.setdefault(key, deque(maxlen=20))
        ring.append(dict(revision=state['revision'], source=state['source'],
                         timestamp=datetime.now(timezone.utc).isoformat(),
                         project=copy.deepcopy(state['project'])))

    def _save(self, key, scene, source):
        previous = self.entries[key]
        revision = self.workspace_seq  # Distinct across tabs, including legacy MCP clients without sceneId.
        state = dict(project=scene,revision=revision,source=source)
        self._commit({**self.entries,key:state}, self.active_id)
        # A failed commit must not consume an undo slot or evict a valid revision.
        self._record_history(key, previous)

    def recent_revisions(self, scene_id=None):
        with self.lock:
            key = self.active_id if scene_id is None else self._require_scene(scene_id)
            return [dict(revision=h['revision'], source=h['source'], timestamp=h['timestamp'],
                         nodeCount=len(h['project']['nodes'])) for h in self.history.get(key, ())]

    def rollback(self, target_revision=None, steps=1, scene_id=None, source='mcp'):
        with self.lock:
            key = self.active_id if scene_id is None else self._require_scene(scene_id)
            ring = self.history.get(key)
            if not ring:
                raise ValueError('当前场景没有可回退的历史版本')
            chosen = None
            if target_revision is not None:
                if type(target_revision) is not int:
                    raise ValueError('targetRevision 必须是整数')
                for item in reversed(ring):
                    if item['revision'] == target_revision:
                        chosen = item
                        break
                if chosen is None:
                    avail = [h['revision'] for h in ring]
                    raise ValueError(f'未找到历史版本 {target_revision}，可用版本：{avail}')
            else:
                if type(steps) is not int or steps < 1 or steps > len(ring):
                    raise ValueError(f'steps 须在 1-{len(ring)} 之间')
                chosen = list(ring)[-steps]
            restored = validate(copy.deepcopy(chosen['project']), self.catalog)
            self._save(key, restored, source)
            return dict(sceneId=key, revision=self.entries[key]['revision'],
                        restoredFromRevision=chosen['revision'], name=restored['name'],
                        nodeCount=len(restored['nodes']), definitionCount=len(restored['definitions']),
                        availableRevisions=self.recent_revisions(key))

    def query_nodes(self, scene_id=None, query='', layer='', asset_id='', visible_only=False,
                    bounds=None, limit=50, offset=0, fields='summary'):
        with self.lock:
            key = self.active_id if scene_id is None else self._require_scene(scene_id)
            state = self.entries[key]
            project = state['project']
            q_low = str(query or '').strip().casefold()
            layer_str = str(layer or '').strip()
            asset_str = str(asset_id or '').strip()
            bmin = bmax = None
            if bounds is not None:
                if not isinstance(bounds, dict) or 'min' not in bounds or 'max' not in bounds:
                    raise ValueError('bounds 必须包含 min 和 max 三维坐标')
                bmin = vec(bounds['min'], [0, 0, 0])
                bmax = vec(bounds['max'], [0, 0, 0])
            matched = []
            for n in project['nodes']:
                if visible_only and not n.get('visible', True):
                    continue
                if layer_str and n.get('layer', '场景') != layer_str:
                    continue
                if asset_str and n.get('assetId') != asset_str:
                    continue
                if q_low and q_low not in f"{n.get('id','')} {n.get('name','')} {n.get('assetId','')} {n.get('layer','')}".casefold():
                    continue
                if bmin is not None:
                    pos = n['position']
                    if any(pos[i] < bmin[i] or pos[i] > bmax[i] for i in range(3)):
                        continue
                matched.append(n)
            lim = max(1, min(200, int(limit)))
            off = max(0, int(offset))
            page = matched[off:off + lim]
            if fields == 'full':
                out = copy.deepcopy(page)
            else:
                out = [dict(id=n['id'], name=n['name'], assetId=n['assetId'],
                            position=list(n['position']), rotation=list(n['rotation']),
                            scale=list(n['scale']), layer=n.get('layer', '场景'),
                            visible=n.get('visible', True),
                            decorationCount=len(n.get('decorations') or ())) for n in page]
            return dict(sceneId=key, revision=state['revision'], totalNodes=len(project['nodes']),
                        totalMatched=len(matched), offset=off, limit=lim, nodes=out)

    def patch(self, ops, revision, source='mcp', scene_id=None):
        if type(revision) is not int:
            raise ValueError('scene_patch 需要整数 revision')
        types = dict(name=str, settings=dict, upsertDefinitions=dict, removeDefinitions=list,
                     removeNodes=list, addNodes=list, updateNodes=list, patchDecorations=list,
                     design=(dict, type(None)))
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
            ground_default = float(scene['settings'].get('groundHeight') or 0.0)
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
            def check_fields(data, ctx):
                if not isinstance(data,dict):
                    raise ValueError(f'{ctx}：物件修改必须是对象')
                for k in ('visible','locked','collision','climb','modelVisible','alignToGround',*APPEARANCE_BOOL_KEYS):
                    if k in data and data[k] is not None and type(data[k]) is not bool:
                        raise ValueError(f'{ctx}.{k} 必须为布尔值')
                for k in ('name','id','layer','assetId'):
                    if k in data and not isinstance(data[k],str):
                        raise ValueError(f'{ctx}.{k} 必须为字符串')
                if 'groundY' in data and data['groundY'] is not None:
                    if isinstance(data['groundY'], bool) or not isinstance(data['groundY'], (int, float)) or not math.isfinite(data['groundY']):
                        raise ValueError(f'{ctx}.groundY 必须为有限数字')
                if 'color' in data and data['color'] is not None and not isinstance(data['color'],str):
                    raise ValueError(f'{ctx}.color 须为 #RRGGBB')
                if 'decorations' in data and data['decorations'] is not None and not isinstance(data['decorations'],list):
                    raise ValueError(f'{ctx}.decorations 必须为列表')

            added, updated = [], []
            for idx, data in enumerate(ops.get('addNodes', [])):
                ctx = f'addNodes[{idx}]'
                check_fields(data, ctx)
                n = copy.deepcopy(data)
                align_ground = bool(n.pop('alignToGround', False))
                target_ground_y = n.pop('groundY', None)
                if 'id' not in n:
                    n['id'] = uid()
                key = n['id']
                if key in nodes:
                    raise ValueError(f'{ctx} (id={key})：场景物件标识重复')
                asset = self.catalog.by_id.get(n.get('assetId'), defs.get(n.get('assetId'), {}))
                n.setdefault('name', asset.get('name', n.get('assetId')))
                n.setdefault('layer', asset.get('category','场景'))
                n.setdefault('position', [0, ground_default if target_ground_y is None else float(target_ground_y), 0])
                n.setdefault('rotation', [0, 0, 0])
                n.setdefault('scale', [1, 1, 1])
                if align_ground:
                    try:
                        n['position'] = vec(n['position'], [0, 0, 0])
                        n['rotation'] = vec(n['rotation'], [0, 0, 0])
                        n['scale'] = vec(n['scale'], [1, 1, 1], True)
                    except ValueError as exc:
                        raise ValueError(f'{ctx} (id={key})：{exc}') from exc
                    align_node_to_ground(n, self.catalog, defs, ground_default if target_ground_y is None else float(target_ground_y))
                nodes[key] = n
                added.append(key)
            allowed = {'id','name','assetId','position','rotation','scale','visible','locked','layer','collision','climb','modelVisible','decorations','alignToGround','groundY',*APPEARANCE_KEYS}
            for idx, changes in enumerate(ops.get('updateNodes', [])):
                ctx = f'updateNodes[{idx}]'
                check_fields(changes, ctx)
                bad_keys = changes.keys() - allowed
                if bad_keys:
                    raise ValueError(f'{ctx} 包含无效字段：{sorted(bad_keys)}')
                nid = changes.get('id')
                if nid not in nodes:
                    raise ValueError(f'{ctx} (id={nid})：待更新物件不存在')
                patch_copy = copy.deepcopy(changes)
                align_ground = bool(patch_copy.pop('alignToGround', False))
                target_ground_y = patch_copy.pop('groundY', None)
                nodes[nid].update(patch_copy)
                if align_ground:
                    try:
                        nodes[nid]['position'] = vec(nodes[nid].get('position'), [0, 0, 0])
                        nodes[nid]['rotation'] = vec(nodes[nid].get('rotation'), [0, 0, 0])
                        nodes[nid]['scale'] = vec(nodes[nid].get('scale'), [1, 1, 1], True)
                    except ValueError as exc:
                        raise ValueError(f'{ctx} (id={nid})：{exc}') from exc
                    align_node_to_ground(nodes[nid], self.catalog, defs, ground_default if target_ground_y is None else float(target_ground_y))
                updated.append(nid)
            for idx, item in enumerate(ops.get('patchDecorations', [])):
                ctx = f'patchDecorations[{idx}]'
                if not isinstance(item, dict) or item.get('nodeId') not in nodes:
                    raise ValueError(f'{ctx}：目标 nodeId 不存在')
                host = nodes[item['nodeId']]
                if host['assetId'] in defs:
                    raise ValueError(f'{ctx}：组合节点不支持直接挂接装饰物')
                dec_list = list(host.get('decorations') or [])
                dec_map = {d['id']: d for d in dec_list}
                for rem_id in item.get('remove') or []:
                    if rem_id not in dec_map:
                        raise ValueError(f'{ctx}.remove：装饰物不存在 {rem_id}')
                    del dec_map[rem_id]
                for add_d in item.get('add') or []:
                    if not isinstance(add_d, dict):
                        raise ValueError(f'{ctx}.add：装饰物必须是对象')
                    d = copy.deepcopy(add_d)
                    d.setdefault('id', uid('dec'))
                    if d['id'] in dec_map:
                        raise ValueError(f'{ctx}.add：装饰物标识重复 {d["id"]}')
                    dec_map[d['id']] = d
                for upd_d in item.get('update') or []:
                    if not isinstance(upd_d, dict) or upd_d.get('id') not in dec_map:
                        raise ValueError(f'{ctx}.update：待更新装饰物不存在')
                    dec_map[upd_d['id']].update(copy.deepcopy(upd_d))
                if dec_map:
                    host['decorations'] = list(dec_map.values())
                else:
                    host.pop('decorations', None)
                if item['nodeId'] not in updated and item['nodeId'] not in added:
                    updated.append(item['nodeId'])
            scene['nodes'] = list(nodes.values())
            try:
                validated = validate(scene, self.catalog)
                _flatten_validated(validated, self.catalog)
            except ValueError as exc:
                raise ValueError(f'工程补丁校验失败：{exc}') from exc
            self._save(scene_key, validated, source)
            return dict(revision=self.entries[scene_key]['revision'], name=validated['name'], nodeCount=len(nodes),
                        definitionCount=len(defs), addedIds=added, updatedIds=updated, removedIds=removed)

    def transform_nodes(self, node_ids, revision, scene_id=None, translate=None, rotate=None, scale=None,
                        pivot=None, align_to_ground=False, ground_y=None, array=None, source='mcp'):
        if type(revision) is not int:
            raise ValueError('scene_transform 需要整数 revision')
        if not isinstance(node_ids, list) or not 1 <= len(node_ids) <= 500 or any(not isinstance(i, str) for i in node_ids):
            raise ValueError('nodeIds 须包含 1-500 个节点 ID')
        with self.lock:
            scene_key = self.active_id if scene_id is None else self._require_scene(scene_id)
            state = self.entries[scene_key]
            if revision != state['revision']:
                raise RuntimeError('revision 冲突，请重新读取工程后合并修改')
            scene = copy.deepcopy(state['project'])
            nodes = {n['id']: n for n in scene['nodes']}
            missing = [nid for nid in node_ids if nid not in nodes]
            if missing:
                raise ValueError(f'找不到待变换节点：{missing[:5]}')
            targets = [nodes[nid] for nid in dict.fromkeys(node_ids)]
            ground_default = float(scene['settings'].get('groundHeight') or 0.0)
            target_ground = ground_default if ground_y is None else float(ground_y)
            piv = vec(pivot, [0, 0, 0]) if pivot is not None else [
                sum(n['position'][i] for n in targets) / len(targets) for i in range(3)
            ]
            d_trans = vec(translate, [0, 0, 0]) if translate is not None else None
            d_rot = vec(rotate, [0, 0, 0]) if rotate is not None else None
            d_scale = None
            if scale is not None:
                if isinstance(scale, (int, float)) and not isinstance(scale, bool):
                    d_scale = vec([scale, scale, scale], [1, 1, 1], True)
                else:
                    d_scale = vec(scale, [1, 1, 1], True)
            rot_mat = rotation(d_rot) if d_rot is not None else None

            def apply_one(n):
                rel = [n['position'][i] - piv[i] for i in range(3)]
                if d_scale is not None:
                    rel = [rel[i] * d_scale[i] for i in range(3)]
                    n['scale'] = [round(n['scale'][i] * d_scale[i], 4) for i in range(3)]
                if rot_mat is not None:
                    rel = mv(rot_mat, rel)
                    n['rotation'] = [round(v, 4) for v in euler(mm(rot_mat, rotation(n['rotation'])))]
                pos = [piv[i] + rel[i] for i in range(3)]
                if d_trans is not None:
                    pos = [pos[i] + d_trans[i] for i in range(3)]
                n['position'] = [round(v, 4) for v in pos]
                if align_to_ground:
                    align_node_to_ground(n, self.catalog, scene['definitions'], target_ground)

            added = []
            updated = []
            if array is not None:
                if not isinstance(array, dict):
                    raise ValueError('array 必须是对象')
                count = array.get('count', 1)
                if type(count) is not int or not 1 <= count <= 100:
                    raise ValueError('array.count 须在 1-100 之间')
                step_pos = vec(array.get('stepPosition'), [0, 0, 0])
                step_rot = vec(array.get('stepRotation'), [0, 0, 0])
                step_rot_m = rotation(step_rot) if any(step_rot) else None
                for k in range(1, count + 1):
                    acc_rot_m = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
                    if step_rot_m is not None:
                        for _ in range(k):
                            acc_rot_m = mm(step_rot_m, acc_rot_m)
                    for base in targets:
                        clone = copy.deepcopy(base)
                        clone['id'] = uid()
                        clone['name'] = f"{base['name']}_{k}"
                        rel = [base['position'][i] - piv[i] for i in range(3)]
                        if step_rot_m is not None:
                            rel = mv(acc_rot_m, rel)
                            clone['rotation'] = [round(v, 4) for v in euler(mm(acc_rot_m, rotation(base['rotation'])))]
                        clone['position'] = [round(piv[i] + rel[i] + step_pos[i] * k, 4) for i in range(3)]
                        if d_trans is not None or d_rot is not None or d_scale is not None or align_to_ground:
                            apply_one(clone)
                        nodes[clone['id']] = clone
                        added.append(clone['id'])
            else:
                for n in targets:
                    apply_one(n)
                    updated.append(n['id'])

            scene['nodes'] = list(nodes.values())
            validated = validate(scene, self.catalog)
            _flatten_validated(validated, self.catalog)
            self._save(scene_key, validated, source)
            return dict(sceneId=scene_key, revision=self.entries[scene_key]['revision'],
                        name=validated['name'], nodeCount=len(nodes),
                        addedIds=added, updatedIds=updated, removedIds=[])
