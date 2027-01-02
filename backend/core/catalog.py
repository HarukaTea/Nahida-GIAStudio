"""Index the configured library, including a bundled portable installation."""
import base64,json,math,os,re,shutil,threading,uuid
from collections import Counter
from pathlib import Path
from .branding import environment
from .i18n import is_en, tr
from .workspace import client_data_dir

ROOT=client_data_dir(Path(__file__).resolve().parents[1])
_ROCK_MAT_FILE = Path(__file__).resolve().parent / 'rock_materials.json'
ROCK_MATERIALS = json.loads(_ROCK_MAT_FILE.read_text('utf-8')) if _ROCK_MAT_FILE.is_file() else {}
_DESC_FILE = Path(__file__).resolve().parent / 'asset_descriptions.json'
ASSET_DESCRIPTIONS = json.loads(_DESC_FILE.read_text('utf-8')) if _DESC_FILE.is_file() else {}
_TEMPLATE_OVERRIDE_FILE = Path(__file__).resolve().parent / 'template_overrides.json'
TEMPLATE_OVERRIDES = (
    json.loads(_TEMPLATE_OVERRIDE_FILE.read_text('utf-8')).get('overrides', {})
    if _TEMPLATE_OVERRIDE_FILE.is_file() else {}
)
PRIMITIVE_DESCS = {
    10009001: '可自由缩放调色的实心基础长方体，适合拼装建筑结构，平台或关闭模型可见作空气墙。',
    10009002: '可调色的基础实心球体，适合拼接圆顶，装饰球，灯球或抽象几何造型。',
    10009003: '可调色的基础单面薄片平面，适合铺设地面，水面示意面，海报牌或薄板隔断。',
    10009004: '可调色的三棱柱几何体，适合拼装斜屋顶，三角坡道，楔形装饰或折角结构。',
    10009005: '可调色的五棱柱几何体，适合搭建多边形立柱，塔基或装饰性棱柱构件。',
    10009006: '可调色的三棱锥几何体，适合拼装尖顶，尖刺障碍或装饰性角锥结构。',
    10009007: '可调色的五棱锥几何体，适合拼装多面尖顶塔帽，晶体尖端或装饰尖角。',
    10009008: '可调色的基础实心圆柱体，适合拼装立柱，圆台，管道或圆形基座。',
    10009009: '可调色的基础实心圆锥体，适合拼装圆锥屋顶，锥形路障，灯罩或尖塔顶。',
    10009010: '镂空线框长方体，仅显示边缘框架，适合作为范围示意框，辅助参考体或科幻线框装饰。',
    10009011: '镂空线框圆柱体，仅显示柱形边缘轮廓，适合作为触发范围参考或线框装饰结构。',
}
PRIMITIVE_DESCS_EN = {
    10009001: 'Scalable, tintable solid box primitive for blockouts, platforms, or invisible walls (with Model Visible off).',
    10009002: 'Tintable solid sphere primitive for domes, orbs, lanterns, or abstract shapes.',
    10009003: 'Tintable single-sided plane primitive for floors, water proxies, posters, or thin dividers.',
    10009004: 'Tintable triangular prism primitive for pitched roofs, ramps, wedges, or angled trim.',
    10009005: 'Tintable pentagonal prism primitive for polygonal pillars, tower bases, or decorative columns.',
    10009006: 'Tintable triangular pyramid primitive for spires, spikes, or angular caps.',
    10009007: 'Tintable pentagonal pyramid primitive for faceted roofs, crystal tips, or ornamental spires.',
    10009008: 'Tintable solid cylinder primitive for columns, pedestals, pipes, or round bases.',
    10009009: 'Tintable solid cone primitive for conical roofs, bollards, lampshades, or spire caps.',
    10009010: 'Hollow wireframe box showing edges only, useful as bounds guides or sci-fi frame accents.',
    10009011: 'Hollow wireframe cylinder showing edges only, useful as trigger radius guides or wireframe props.',
}
PRIMITIVES_EN = {
    10009001: 'Box',
    10009002: 'Sphere',
    10009003: 'Plane',
    10009004: 'Triangular Prism',
    10009005: 'Pentagonal Prism',
    10009006: 'Triangular Pyramid',
    10009007: 'Pentagonal Pyramid',
    10009008: 'Cylinder',
    10009009: 'Cone',
    10009010: 'Wireframe Box',
    10009011: 'Wireframe Cylinder',
}
PRIMITIVES={10009001:('长方体','box'),10009002:('球体','sphere'),10009003:('平面','plane'),10009004:('三棱柱','prism3'),10009005:('五棱柱','prism5'),10009006:('三棱锥','pyramid3'),10009007:('五棱锥','pyramid5'),10009008:('圆柱','cylinder'),10009009:('圆锥','cone'),10009010:('线框长方体','wirebox'),10009011:('线框圆柱','wirecylinder')}
TAGS={'建筑':['House','Build','Minju','Huishi','ShenShe','房屋','建筑','塔楼','门楼'],'植被':['Tree','Grass','Flower','Plant','Lvy','灌木','乔木','花丛','树'],'岩石':['Rock','Stone','岩石','石块'],'道路':['Road','Path','道路','地板','楼梯'],'机关':['Prop','交互机关','挑战装置'],'地块':['Tile','地块'],'生物':['Monster','Animal','生物']}

def has_index(root):
    return (root/'catalog.json').is_file() or (root/'inventory.json').is_file()


def primitive_bounds(kind):
    # modelLibrary.ts renders these procedurally, ignoring the extracted GLB's
    # sample transform. Odd-sided rings have a slightly off-centre Z extent.
    dimensions = [1, 0 if kind == 'plane' else 1, 1]
    center = [0.0, 0.0, 0.0]
    if kind.startswith(('prism', 'pyramid')):
        sides = int(kind[-1])
        angles = [math.tau * i / sides for i in range(sides)]
        for axis, fn in ((0, math.sin), (2, math.cos)):
            coords = [.5 * fn(angle) for angle in angles]
            dimensions[axis] = round(max(coords) - min(coords), 6)
            center[axis] = round((max(coords) + min(coords)) / 2, 6)
    return dict(dimensions=dimensions, boundsCenter=center, footOffsetY=dimensions[1] / 2)


class Catalog:
    def __init__(self,path=None,*,data_dir=None):
        base=Path(data_dir) if data_dir is not None else ROOT
        config=base/'config.local.json'
        local=json.loads(config.read_text('utf-8-sig')) if config.is_file() else {}
        bundled='library' if has_index(base/'library') else '../Miliastra-Asset-Library'
        configured=path or environment('ASSET_ROOT') or local.get('assetRoot')
        self.root=(base/(configured or bundled)).resolve()
        self.install_root=self.root if configured or has_index(self.root) else base/'library'
        self.path=base/'projects'/'bindings.json';self.path.parent.mkdir(parents=True,exist_ok=True)
        self.binding_warning = ''
        self.bindings = self._read_bindings()
        self.assets=[];self.by_id={};self.by_template={};self.lock=threading.RLock();self.available=False
        self._inventory_templates = set()
        self.schema=None;self.game_version=None
        self.load()

    def _apply_specials(self, a, int_ids):
        if int_ids and int_ids[0] in PRIMITIVES:
            a['primitive']=PRIMITIVES[int_ids[0]][1]
        # Extraction retained a sample instance translation for water.
        # This correction only affects the external mesh preview;
        # GIA references the untouched native template and node TRS.
        water_ids={str(x) for x in int_ids}&{'10005106','10005107','10005108'}
        if water_ids:
            offset=14.239 if '10005108' in water_ids else 8.710000038
            a.update(previewOffset=[offset,0,0],previewMaterial='water',previewNote='原生水体，外部水材质近似，游戏内效果待验证')
        rock_key=(a.get('internalName') or '').replace('Beyd_Gadget_','Beyd_Object_',1)
        rock_mat=ROCK_MATERIALS.get(rock_key)
        if rock_mat:
            a['rockMaterial']=rock_mat

    def _model_url(self, ident, rel, sha256=''):
        ver = (sha256 or '')[:12]
        # GLB responses with a version are immutable. A model-only patch
        # can replace the file without updating the catalog's mesh digest.
        if rel:
            try:
                st = (self.root / rel).stat()
                stamp = f'{st.st_size:x}-{st.st_mtime_ns:x}'
                ver = f'{ver}-{stamp}' if ver else stamp
            except OSError:
                pass
        return f'/models/{ident}.glb?v={ver}' if ver else f'/models/{ident}.glb'

    def _read_bindings(self):
        try:
            raw = json.loads(self.path.read_bytes())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError):
            raw = None
        valid = {}
        if isinstance(raw, dict):
            for key, tid in raw.items():
                # Old preferences may store a decimal string. Do not coerce
                # booleans or fractional numbers to a different template ID.
                if isinstance(tid, str) and re.fullmatch(r'[0-9]{1,10}', tid.strip()):
                    tid = int(tid)
                if key.strip() and type(tid) is int and 1 <= tid <= 0xffffffff:
                    valid[key] = tid
            if len(valid) == len(raw):
                return valid
        self.binding_warning = ('projects/bindings.json 中有无法读取的模板绑定，请在导出前核对编号。'
                                '下次保存绑定时会将原文件备份为 bindings.*.bak。')
        return valid

    def _restore_bindings(self):
        self._recovered_aliases = {}
        if not self.bindings:
            return
        # A former primary ID must still refer to just one model. Count primary
        # keys too, as a different model may have acquired that ID in the meantime.
        owners = Counter()
        for asset in self.assets:
            owners.update({asset['id'], *(alias['id'] for alias in asset['aliases'])})
        for asset in self.assets:
            key = asset['id']
            if key in self.bindings:
                asset.update(templateId=self.bindings[key], userBinding=True)
            elif not asset['templateId']:
                aliases = {a['id'] for a in asset['aliases'] if a['id'] in self.bindings and owners[a['id']] == 1}
                if not aliases:
                    continue
                values = [self.bindings[k] for k in aliases]
                if len(set(values)) != 1:
                    continue
                self._recovered_aliases[key] = aliases
                asset.update(templateId=values[0], userBinding=True)

    def load(self):
        v2=self.root/'catalog.json'
        inventory=self.root/'inventory.json';master=self.root/'master-verification.json'
        thumbs_dir=self.root/'thumbs'
        thumb_files={p.name for p in thumbs_dir.iterdir() if p.is_file()} if thumbs_dir.is_dir() else set()
        if v2.is_file():
            doc=json.loads(v2.read_text('utf-8-sig'))
            self.schema=doc.get('schema','nahidagia-library/2')
            self.game_version=doc.get('gameVersion')
            for r in doc.get('assets',[]):
                rel=r.get('file') or r.get('glb')
                if not rel:continue
                raw_id=r['id'];ident=str(raw_id)
                internal=r.get('internalName') or r.get('internal_name') or ident
                name=r['name']
                category=r.get('category','建筑装饰')
                aliases=list(r.get('aliases') or [dict(id=ident,name=name)])
                extra_tags=list(r.get('tags',[]))
                int_ids=[]
                if isinstance(raw_id,int) and not isinstance(raw_id,bool):int_ids.append(raw_id)
                for al in aliases:
                    aid=al.get('id')
                    if isinstance(aid,int) and not isinstance(aid,bool) and aid not in int_ids:int_ids.append(aid)
                    elif isinstance(aid,str) and aid.isdecimal() and int(aid) not in int_ids:int_ids.append(int(aid))
                ov=TEMPLATE_OVERRIDES.get(internal)
                if ov:
                    if not int_ids and isinstance(ov.get('id'),int) and not isinstance(ov['id'],bool):
                        legacy_id=ident
                        raw_id=ov['id']
                        ident=str(raw_id)
                        name=ov.get('name') or name
                        category=ov.get('category') or category
                        aliases=[dict(id=str(al['id']),name=al['name']) for al in (ov.get('aliases') or [dict(id=ident,name=name)])]
                        int_ids=[raw_id]
                        for al in aliases:
                            aid=al.get('id')
                            if isinstance(aid,str) and aid.isdecimal() and int(aid) not in int_ids:int_ids.append(int(aid))
                        if legacy_id!=ident and not any(str(al.get('id'))==legacy_id for al in aliases):
                            aliases.append(dict(id=legacy_id,name=name))
                        extra_tags=list(dict.fromkeys([*ov.get('tags',[]),*extra_tags]))
                    for lid in ov.get('legacyIds',()):
                        lid_str=str(lid)
                        if lid_str!=ident and not any(str(al.get('id'))==lid_str for al in aliases):
                            aliases.append(dict(id=lid_str,name=name))
                dims=r.get('dimensions',[1,1,1])
                raw_bc=r.get('boundsCenter')
                bc=list(raw_bc) if isinstance(raw_bc,(list,tuple)) and len(raw_bc)==3 else [0.0,dims[1]/2.0,0.0]
                foot_offset=0.0 if dims[1]<=1e-5 else round(dims[1]/2.0-bc[1],4)
                searchable=' '.join([internal,str(name),*[str(al.get('name','')) for al in aliases],*[str(x) for x in int_ids]])
                tags=list(dict.fromkeys([*extra_tags,*[tag for tag,terms in TAGS.items() if any(t.casefold() in searchable.casefold() for t in terms)]]))
                mesh=r.get('mesh') or {}
                a=dict(id=ident,name=name,desc=r.get('desc',''),category=category,internalName=internal,aliases=[dict(id=str(al['id']),name=al['name']) for al in aliases],templateId=int_ids[0] if int_ids else None,tags=tags,dimensions=dims,boundsCenter=bc,footOffsetY=foot_offset,triangles=mesh.get('triangles',r.get('triangles',0)),modelUrl=self._model_url(ident,rel,mesh.get('sha256','')),glb=rel,warnings=r.get('warnings',[]),primitive=None)
                self._apply_specials(a,int_ids)
                if a.get('previewOffset') and isinstance(raw_bc, list) and len(raw_bc) == 3:
                    # Match the offset subtracted by prepareModelPreview before rotation or scaling.
                    a['boundsCenter'] = [v - offset for v, offset in zip(bc, a['previewOffset'])]
                self.assets.append(a)
            self.available=True
        elif inventory.is_file():
            self.schema='nahidagia-library/1'
            rows=json.loads(inventory.read_text('utf-8-sig'))
            stats={x['internal_name']:x for x in json.loads(master.read_text('utf-8-sig'))['assets']} if master.is_file() else {}
            grouped={}
            for r in rows:
                if not r.get('glb'):continue
                grouped.setdefault(r['internal_name'],[]).append(r)
            for internal,group in grouped.items():
                r=group[0];ident=str(r['id']);data=stats.get(internal,{})
                # Legacy inventories distinguish native integer IDs from local strings.
                # Preserve that distinction before the public aliases become strings.
                ids=[str(x['id']) for x in group if type(x.get('id')) is int and 1 <= x['id'] <= 0xffffffff]
                self._inventory_templates.update((ident, tid) for tid in ids)
                size=data.get('dimensions_in_blender',[1,1,1]);size=[size[0],size[2],size[1]]
                bc=[0.0,size[1]/2.0,0.0]
                searchable=' '.join([internal,*[str(x.get('name','')) for x in group],*ids])
                tags=[tag for tag,terms in TAGS.items() if any(t.casefold() in searchable.casefold() for t in terms)]
                a=dict(id=ident,name=r['name'],category=r['group'],internalName=internal,aliases=[dict(id=str(x['id']),name=x['name']) for x in group],templateId=int(ids[0]) if ids else None,tags=tags,dimensions=size,boundsCenter=bc,footOffsetY=0.0,triangles=data.get('total_triangles',r.get('triangles',0)),modelUrl=self._model_url(ident,r['glb']),glb=r['glb'],warnings=r.get('warnings',[]),primitive=None)
                self._apply_specials(a,[int(x) for x in ids])
                self.assets.append(a)
            self.available=True
        for tid,(name,kind) in PRIMITIVES.items():
            if not any(a['id']==str(tid) for a in self.assets):
                self.assets.append(dict(id=str(tid),name=name,desc=PRIMITIVE_DESCS.get(tid,''),category='几何体',internalName='primitive_'+kind,aliases=[],templateId=tid,tags=['基元'],triangles=0,modelUrl=None,glb=None,warnings=[],primitive=kind))
        self.assets.sort(key=lambda a:(a['category'],a['name'],a['id']))
        self._restore_bindings()
        for a in self.assets:
            if a['primitive']:
                a.update(primitive_bounds(a['primitive']))
            desc = ASSET_DESCRIPTIONS.get(a['internalName']) or a.get('desc') or ''
            if desc:
                a['desc'] = desc
            elif 'desc' in a and not a['desc']:
                a.pop('desc', None)
            if thumb_files and f"{a['internalName']}.webp" in thumb_files:
                a['thumb']=f"thumbs/{a['internalName']}.webp"
                a['thumbUrl']=f"/thumbs/{a['id']}.webp"
            a['exportable']=bool(a['templateId']);self.by_id[a['id']]=a
            for alias in a['aliases']:self.by_id.setdefault(alias['id'],a)
            if a['templateId']:self.by_template.setdefault(a['templateId'],a)

    def is_template_alias(self, ident):
        primary = self.by_id[ident]['id']
        if ident == primary or not ident.isdecimal():
            return False
        return self.schema != 'nahidagia-library/1' or (primary, ident) in self._inventory_templates

    def template_id_for(self, ident):
        return int(ident) if self.is_template_alias(ident) else self.by_id[ident]['templateId']

    def resolve_reference(self, ident):
        """Describe the template that using this exact ID in a scene will export."""
        key = str(ident)
        asset = self.by_id.get(key)
        if asset is None:
            return self.by_template.get(int(key)) if key.isdecimal() else None
        if not self.is_template_alias(key):
            return asset
        # Sharing a GLB does not share a rebind of the primary template.
        tid = self.template_id_for(key)
        name = next((a['name'] for a in asset['aliases'] if a['id'] == key), None)
        result = dict(asset, id=key, canonicalId=asset['id'], templateId=tid,
                      name=name or asset['name'], exportable=bool(tid))
        result.pop('userBinding', None)
        return result

    def public(self,a):
        out = {k:v for k,v in a.items() if k not in ('glb','thumb')}
        if is_en():
            tid = out.get('templateId')
            if tid in PRIMITIVES_EN:
                out['name'] = PRIMITIVES_EN[tid]
                out['desc'] = PRIMITIVE_DESCS_EN.get(tid, out.get('desc', ''))
            if out.get('previewMaterial') == 'water':
                out['previewNote'] = 'Native water mesh; external preview material is approximate — verify in-game.'
        return out
    def all(self):return [self.public(a) for a in self.assets]

    def editor_assets(self):
        # The toolbox and decoration picker insert the row's ID. Two native
        # templates can use the same GLB while having different game behavior.
        rows = []
        for asset in self.assets:
            primary = self.public(asset)
            primary['aliases'] = []
            rows.append(primary)
            seen = set()
            for alias in asset['aliases']:
                key = alias['id']
                if self.by_id.get(key) is not asset or key in seen:
                    continue
                seen.add(key)
                if self.is_template_alias(key):
                    rows.append(dict(self.public(self.resolve_reference(key)), aliases=[]))
                else:
                    primary['aliases'].append(alias)
        return rows

    def search_page(self,query='',category='',ready=False,limit=60,offset=0,style='',exclude_primitives=False,min_size=None,max_size=None,sort='relevance',*,resolve_template_aliases=False):
        q_clean=str(query or '').strip()
        q_low=q_clean.casefold()
        tokens=[x.removeprefix('#') for x in re.split(r'[\s,，]+',q_low) if x and x != '#']
        style_low=str(style or '').strip().casefold()
        all_hits=[]
        partial_hits=[]
        for a in self.assets:
            if category and category not in (a['category'],*a['tags']):continue
            if ready and not a['exportable']:continue
            if exclude_primitives and a.get('primitive'):continue
            if style_low:
                style_blob=' '.join([a['name'],a.get('desc',''),a['internalName'],*a['tags']]).casefold()
                if style_low not in style_blob:continue
            dims=a.get('dimensions') or [1,1,1]
            max_dim=max(dims)
            if min_size is not None and max_dim < float(min_size):continue
            if max_size is not None and max_dim > float(max_size):continue
            if tokens:
                name_low=a['name'].casefold()
                desc_low=a.get('desc','').casefold()
                tag_low=' '.join([a['category'],*a['tags']]).casefold()
                ids=[a['id'].casefold(),*[x['id'].casefold() for x in a['aliases']]]
                if a.get('templateId'):ids.append(str(a['templateId']))
                alias_low=' '.join([*ids,a['internalName'],*[x['name'] for x in a['aliases']]]).casefold()
                full_text=f'{name_low} {desc_low} {tag_low} {alias_low}'
                matched=0
                score=0
                for t in tokens:
                    if t not in full_text:continue
                    matched+=1
                    if t in ids:score+=80
                    elif t in name_low:score+=8
                    elif t in tag_low:score+=5
                    elif t in desc_low:score+=3
                    else:score+=2
                if not matched:continue
                if q_low and q_low in name_low:score+=50
                elif q_low and q_low in desc_low:score+=20
                if matched==len(tokens):
                    score+=100
                    all_hits.append((score,max_dim,a))
                else:
                    partial_hits.append((score,max_dim,a))
            else:
                all_hits.append((0,max_dim,a))
        ranked=all_hits if (all_hits or not tokens) else partial_hits
        if sort=='size_desc':
            ranked.sort(key=lambda v:(-v[1],-v[0],v[2]['name']))
        elif sort=='size_asc':
            ranked.sort(key=lambda v:(v[1],-v[0],v[2]['name']))
        elif sort=='name':
            ranked.sort(key=lambda v:(v[2]['name'],v[2]['id']))
        else:
            ranked.sort(key=lambda v:(-v[0],v[2]['name']))
        total=len(ranked)
        lim=max(1,min(500,int(limit)))
        off=max(0,int(offset))
        # Exact MCP lookups must return an ID safe to pass to scene_patch.
        # General browsing and keyword searches still group assets by model.
        key = tokens[0] if resolve_template_aliases and len(tokens) == 1 and tokens[0].isdecimal() else None
        match = self.by_id.get(key)
        page = [self.public(self.resolve_reference(key) if a is match else a) for _,_,a in ranked[off:off+lim]]
        return dict(assets=page,totalMatched=total,offset=off,limit=lim)

    def search(self,query='',category='',ready=False,limit=60,offset=0,style='',exclude_primitives=False,min_size=None,max_size=None,sort='relevance'):
        return self.search_page(query=query,category=category,ready=ready,limit=limit,offset=offset,style=style,exclude_primitives=exclude_primitives,min_size=min_size,max_size=max_size,sort=sort)['assets']

    def read_thumbnail_b64(self,ident):
        try:
            path=self.thumb_path(ident)
            return base64.b64encode(path.read_bytes()).decode('ascii')
        except FileNotFoundError:
            return None
    def model_path(self,ident):
        a=self.by_id.get(str(ident))
        if not a or not a.get('glb'):raise FileNotFoundError(tr('模型文件不存在', 'Model file not found'))
        p=(self.root/a['glb']).resolve()
        if not p.is_relative_to(self.root) or not p.is_file():raise FileNotFoundError(tr('模型路径无效', 'Invalid model path'))
        return p
    def thumb_path(self,ident):
        a=self.by_id.get(str(ident))
        if not a or not a.get('thumb'):raise FileNotFoundError(tr('缩略图文件不存在', 'Thumbnail file not found'))
        p=(self.root/a['thumb']).resolve()
        if not p.is_relative_to(self.root) or not p.is_file():raise FileNotFoundError(tr('缩略图路径无效', 'Invalid thumbnail path'))
        return p
    def bind(self,ident,tid):
        if str(ident) not in self.by_id:raise ValueError(tr('未找到这个模型', 'Model not found'))
        if isinstance(tid,bool) or not isinstance(tid,int) or not 1<=tid<=0xffffffff:raise ValueError(tr('模板编号必须是有效的整数', 'Template ID must be a valid positive integer'))
        with self.lock:
            a = self.by_id[str(ident)]
            bindings = {**self.bindings, a['id']: tid}
            # Consolidate recovered aliases only on an explicit rebind. Merely
            # loading or switching a library leaves the preferences untouched.
            for alias in self._recovered_aliases.get(a['id'], ()):
                bindings.pop(alias, None)
            tmp = self.path.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(bindings, ensure_ascii=False, indent=2), 'utf-8')
                if self.binding_warning:
                    shutil.copyfile(self.path, self.path.with_suffix(f'.{uuid.uuid4().hex}.bak'))
                tmp.replace(self.path)
            finally:
                tmp.unlink(missing_ok=True)
            self.bindings = bindings
            self.binding_warning = ''
            self._recovered_aliases.pop(a['id'], None)
            a.update(templateId=tid,exportable=True,userBinding=True)
            self.by_template.clear()
            for asset in self.assets:
                if asset['templateId']:
                    self.by_template.setdefault(asset['templateId'],asset)
        return self.public(a)
