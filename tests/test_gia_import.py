"""Import fixtures are synthetic; pond.gia is also exercised through the browser."""
import base64
import io
import json
import os
import struct
import tempfile
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

import mcp_server as mcp
from core.catalog import Catalog
from core.gia import check, export_scene, w
from core.gia_import import import_gia, world_trs
from core.math3d import affine
from core.scene import ProjectStore, empty, flatten, validate
REPO = Path(__file__).resolve().parents[1]
from server import App, Handler, ROOT

POND = Path(__file__).parent / 'fixtures/pond.gia'

def msg(number, *fields):
    return w.len_field(number, w.rebuild_message(fields))

def packet(payload):
    return struct.pack('>5I',len(payload)+20,1,0x326,3,len(payload)) + payload + bytes.fromhex('00000679')

def component(number, kind, data):
    return msg(number, w.varint_field(1,kind), data)

def entity(ident, *components, tid=10009001):
    return msg(1,w.varint_field(5,3),msg(12,w.varint_field(4,tid),msg(1,w.varint_field(1,ident),*components)))

def terrain_block(origin, *cells):
    trs = msg(3,msg(1,*(w.fixed32_field(i,v) for i,v in enumerate(origin,1))))
    return msg(1,w.varint_field(5,5),msg(16,msg(1,trs,*(msg(4,w.varint_field(1,k),w.varint_field(2,1)) for k in cells))))


class ImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def setUp(self):
        scratch = REPO/'.runtime/tests'
        scratch.mkdir(parents=True,exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_exported_static_and_decoration_world_transforms(self):
        scene = empty('标定')
        lamp = '20001056' if '20001056' in self.catalog.by_id else 'template:20001056'
        scene['nodes'] = [
            dict(id='p',assetId='10009001',name='红方块',color='#ec4732',opacity=46,
                 position=[-4,2,5],rotation=[31,43,-27],scale=[.5,1,2],collision=False),
            dict(id='l',assetId=lamp,name='木质路灯',position=[7,0,-8],rotation=[20,13,70]),
            dict(id='tri',assetId='10009004',name='三棱柱',rotation=[-90,0,-103],scale=[1.45,.195,.007])]
        expected = validate(scene,self.catalog)
        for mode in ('static_entities','decorations'):
            with self.subTest(mode=mode):
                result = export_scene(scene,self.catalog,self.root,mode=mode)
                path = self.root/result['giaUrl'].removeprefix('/download/')
                imported = import_gia(path.read_bytes(),self.catalog)
                self.assertEqual(imported['name'],'标定')
                self.assertEqual(len(imported['nodes']),3)
                if mode=='static_entities':
                    # Mx @ Rz(-103) @ Rx(-90) @ Mz, expressed as native Ry @ Rx @ Rz.
                    self.assertEqual(check(path.read_bytes())['records'][2]['rotation'],[-13,90,-90])
                for n,wanted in zip(imported['nodes'],expected['nodes']):
                    self.assertEqual(n['assetId'],wanted['assetId'])
                    self.assertEqual(n['name'],wanted['name'])
                    for key in ('position','rotation','scale'):
                        for a,b in zip(n[key],wanted[key]):
                            self.assertAlmostEqual(a,b,places=4)
                self.assertEqual(imported['nodes'][0]['color'],'#ec4732')
                expected_opacity = 46 if mode=='static_entities' else round(46/100*255)*100/255
                self.assertAlmostEqual(imported['nodes'][0]['opacity'],expected_opacity,places=4)
                self.assertFalse(imported['nodes'][0]['collision'])
                self.assertNotIn('color',imported['nodes'][1])
                archive = self.root/result['url'].removeprefix('/download/')
                self.assertEqual(import_gia(archive.read_bytes(),self.catalog),expected)

    def test_prefab_sparse_vectors_grid_and_unknown_reexport(self):
        blob = POND.read_bytes()
        scene = import_gia(blob,self.catalog,POND.name)
        self.assertEqual(scene['name'],'池畔测试')
        self.assertEqual(scene['settings']['atmosphere'],'daylight')
        self.assertEqual(scene['giaSource']['gameVersion'],'6.5.0')
        self.assertEqual(scene['giaSource']['prefabCount'],1)
        lamp, proxy = scene['nodes']
        self.assertEqual(lamp['name'],'木质路灯')
        self.assertEqual(lamp['position'],[-88,0,32.5])
        self.assertEqual(lamp['rotation'],[0,0,0])
        self.assertEqual(lamp['scale'],[1,1,1])
        self.assertEqual(lamp['tint'],'#ffdd99')
        self.assertEqual(lamp['opacity'],72)
        self.assertTrue(lamp['collision'])
        self.assertNotIn('color',lamp)
        self.assertEqual(proxy['assetId'],'template:4123456789')
        self.assertEqual(proxy['scale'],[1,2,1])
        terrain = scene['terrain']
        self.assertEqual((terrain['landCount'],terrain['waterCount']),(8,1))
        pond, = [c for c in terrain['cells'] if c['water']]
        self.assertEqual((pond['gx'],pond['gz'],pond['x'],pond['z']),(2,3,-92.5,37.5))
        self.assertAlmostEqual(pond['waterY'],-.18)
        self.assertEqual(terrain['cells'][0]['topY'],0)
        parts,blocked = flatten(scene,self.catalog)
        self.assertFalse(blocked)
        self.assertEqual([p['template_id'] for p in parts],[20001056,4123456789])
        report=export_scene(scene,self.catalog,self.root)['report']
        self.assertEqual(report['checks']['entities'],2)
        self.assertIn('.nahidagia.json',report['notes'][-1])
        stream = io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            z.writestr('subfolder/scene.gia',blob)
        self.assertEqual(import_gia(stream.getvalue(),self.catalog)['nodes'],scene['nodes'])
        for off in (0,8,12,16,-1):
            invalid=bytearray(blob);invalid[off]^=1
            with self.assertRaises(ValueError):import_gia(invalid,self.catalog)
        for bad in ('unknown','template:0','template:01','template:4294967296'):
            with self.assertRaises(ValueError):
                validate({**empty(),'nodes':[dict(id='x',assetId=bad)]},self.catalog)
        terrain['cells'][0]['layers']=-1
        with self.assertRaises(ValueError):validate(scene,self.catalog)

    def test_imported_appearance_and_collision_edits_survive_reload_and_export(self):
        store=ProjectStore(self.root,self.catalog)
        store.put(import_gia(POND.read_bytes(),self.catalog))
        lamp=store.scene['nodes'][0]
        store.patch({'updateNodes':[dict(id=lamp['id'],collision=False,opacity=0,tint=None)]},store.rev)
        part=flatten(ProjectStore(self.root,self.catalog).scene,self.catalog)[0][0]
        self.assertFalse(part['collision'])
        self.assertEqual(part['color'],dict(rgb=[255,255,255],opacity=0))
        result=export_scene(store.scene,self.catalog,self.root)
        exported=self.root/result['giaUrl'].removeprefix('/download/')
        round_trip=import_gia(exported.read_bytes(),self.catalog)['nodes'][0]
        self.assertFalse(round_trip['collision'])
        self.assertEqual(round_trip['opacity'],0)
        for changes in (dict(collision='false'),dict(opacity=101),dict(tint='#xyzxyz'),dict(color='#abcdef')):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                store.patch({'updateNodes':[dict(id=lamp['id'],**changes)]},store.rev)
        self.assertEqual(store.scene['nodes'][0].get('opacity'),0)

    def test_import_can_project_shear_without_relaxing_export(self):
        from core.math3d import decompose
        native=([[1,.001,0],[0,1,.002],[0,0,1]],[8,3,-1])
        with self.assertRaises(ValueError):decompose(native)
        imported=world_trs(native)
        self.assertEqual(imported['position'],[-8,3,-1])
        self.assertEqual(affine(imported)[0],[[1,0,0],[0,1,0],[0,0,1]])

    def test_argb_opacity_precedence_and_scale_limits(self):
        def read(scale, opacity, argb):
            color = [w.varint_field(1,1),w.varint_field(3,argb)]
            if opacity is not None:
                color.append(w.fixed32_field(4,opacity))
            asset = entity(1,component(6,22,msg(32,*color)),component(6,1,msg(11,msg(3,w.fixed32_field(2,scale)))))
            return import_gia(packet(w.rebuild_message([asset])),self.catalog)['nodes'][0]
        for argb,opacity,expected in [(0,None,0),(0x80345678,None,128*100/255),(0,144,100),(0xff345678,-1,0),(0,42,42)]:
            n = read(.001,opacity,argb)
            self.assertAlmostEqual(n['opacity'],expected)
            self.assertEqual(n['color'],'#%06x' % (argb & 0xffffff))
            self.assertAlmostEqual(n['scale'][1],.001)
            self.assertEqual(n['scale'][::2],[1,1])
        for scale in (0,-2,.0002,10001,float('inf')):
            with self.assertRaisesRegex(ValueError,'缩放|无效数值'):read(scale,0,0)
        with self.assertRaisesRegex(ValueError,'不透明度'):read(1,float('nan'),0)

    def test_rebinding_does_not_redirect_old_native_references(self):
        catalog=Catalog(self.root/'empty-library',data_dir=self.root)
        catalog.bind('10009001',4000000000)
        catalog.bind('10009001',4000000001)
        self.assertNotIn(4000000000,catalog.by_template)
        for tid in (10009001,4000000000,4000000001):
            scene=import_gia(packet(w.rebuild_message([entity(1,tid=tid)])),catalog)
            objects,_=flatten(scene,catalog)
            self.assertEqual(objects[0]['template_id'],tid)

    def test_multiple_terrain_blocks_use_their_world_origins(self):
        def read(*blocks):
            return import_gia(packet(w.rebuild_message(blocks)),self.catalog)
        blank=terrain_block([0,0,0])
        a,b,c=terrain_block([0,0,0],0),terrain_block([0,0,0],1),terrain_block([10,7,-2],0)
        scene=read(blank,a,b,c,blank)
        self.assertEqual(scene['giaSource']['terrainCellCount'],3)
        self.assertEqual(scene['terrain']['landCount'],3)
        self.assertEqual([(t['x'],t['topY'],t['z']) for t in scene['terrain']['cells']],
                         [(-2.5,2.5,2.5),(-7.5,2.5,2.5),(-12.5,9.5,.5)])
        with self.assertRaisesRegex(ValueError,'没有可导入'):read(blank)
        with self.assertRaisesRegex(ValueError,'重复'):read(a,a)
        self.assertNotIn('terrain',read(blank,entity(1)))

    def test_duplicate_instance_ids_and_owner_scoped_decorations(self):
        def deco(owner,tid,did=7):
            return msg(2,msg(21,msg(1,w.varint_field(1,did),w.varint_field(2,tid),
                                    component(4,40,msg(50,w.varint_field(502,owner))))))
        small = component(6,1,msg(11,msg(3,*(w.fixed32_field(i,.01) for i in (1,2,3)))))
        a,b=deco(1,10009003),deco(2,10009004)
        fields=[entity(1,small),entity(2,tid=10005018),entity(3),entity(3),a,b]
        scene=import_gia(packet(w.rebuild_message(fields)),self.catalog)
        objects,_=flatten(scene,self.catalog)
        # entity(1, small) flattens its child decoration; entity(2, scale=1) preserves child in node['decorations']
        self.assertEqual([n['template_id'] for n in objects],
                         [10009001,10009003,10005018,10009001,10009001])
        self.assertEqual([d['template_id'] for d in objects[2].get('decorations',[])], [10009004])
        ids=[n['id'] for n in scene['nodes']]
        self.assertEqual(len(set(ids)),len(ids))
        with self.assertRaisesRegex(ValueError,'装饰物编号重复'):
            import_gia(packet(w.rebuild_message(fields+[a])),self.catalog)
        prefab=msg(2,w.varint_field(5,1),msg(11,msg(1,w.varint_field(1,20))))
        with self.assertRaisesRegex(ValueError,'预制体编号重复'):
            import_gia(packet(w.rebuild_message(fields+[prefab,prefab])),self.catalog)
        def parent(did):
            return entity(1,component(5,40,msg(50,w.len_field(501,w.encode_packed_varints([did])))))
        resources=[a,deco(1,10009004,8)]
        explicit=import_gia(packet(w.rebuild_message([parent(7),parent(8),*resources])),self.catalog)
        self.assertEqual([n['assetId'] for n in explicit['nodes']],['10009001','10009001'])
        self.assertEqual([[d['assetId'] for d in n.get('decorations',[])] for n in explicit['nodes']],
                         [['10009003'],['10009004']])
        for other in (entity(1),parent(7)):
            with self.assertRaisesRegex(ValueError,'父实体编号有歧义'):
                import_gia(packet(w.rebuild_message([parent(7),other,*resources])),self.catalog)

    def test_invalid_nested_wire_utf8_and_archive_json(self):
        nested=w.rebuild_message([msg(1,w.varint_field(5,3),w.len_field(12,b'\x0a\xff'))])
        for payload in (b'\x80',nested,w.rebuild_message([w.len_field(3,b'\xff')])):
            with self.assertRaisesRegex(ValueError,'GIA 数据损坏') as error:
                import_gia(packet(payload),self.catalog)
            self.assertIs(type(error.exception),ValueError)
        with self.assertRaisesRegex(ValueError,'GIA 校验失败'):
            check(packet(b'\x80'))
        for data in (b'{',b'\xff\xff'):
            stream=io.BytesIO()
            with zipfile.ZipFile(stream,'w') as archive:
                archive.writestr('nested/fallback.gia',POND.read_bytes())
                archive.writestr('nested/project.nahidagia.json',data)
            with self.assertRaisesRegex(ValueError,'工程 JSON 无效'):
                import_gia(stream.getvalue(),self.catalog)
        stream=io.BytesIO()
        scene={**empty(),'nodes':[dict(id='x',assetId='10009001',color=['red'])]}
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_BZIP2) as archive:
            archive.writestr('nested/project.nahidagia.json',json.dumps(scene))
        with self.assertRaisesRegex(ValueError,'颜色须为'):
            import_gia(stream.getvalue(),self.catalog)
        corrupt=stream.getvalue().replace(b'BZh',b'bad',1)
        with self.assertRaisesRegex(ValueError,'无法读取场景压缩包'):
            import_gia(corrupt,self.catalog)

    def test_store_recovery_retains_mirror_peers_and_metadata(self):
        scene=import_gia(POND.read_bytes(),self.catalog)
        mirror=self.root/'current.nahidagia.json'
        mirror.write_text(json.dumps(scene),'utf-8-sig')
        store=ProjectStore(self.root,self.catalog)
        first=store.active_id
        store.patch({'name':'改名'},store.rev)
        store.put(store.scene,store.rev)
        state=store.get()
        for key in ('terrain','giaSource'):
            self.assertEqual(state['project'][key],scene[key])
        inactive=store.open_scene(name='后台',activate=False)['scenes'][-1]
        peer=store.open_scene(name='保留',activate=False)['scenes'][-1]
        store._snapshot(first,store.rev).unlink()
        store._snapshot(inactive['id'],inactive['revision']).unlink()
        orphan=store.directory/'s_000000000000.99.nahidagia.json'
        orphan.write_text('{}')
        recovered=ProjectStore(self.root,self.catalog)
        self.assertEqual(recovered.scene,state['project'])
        self.assertGreater(recovered.rev,state['revision'])
        self.assertEqual(recovered.get(peer['id'])['project']['name'],'保留')
        self.assertEqual(ProjectStore(self.root,self.catalog).workspace(),recovered.workspace())
        self.assertFalse(orphan.exists())
        for key in (inactive['id'],'unknown',[]):
            with self.assertRaisesRegex(ValueError,'场景窗口不存在'):recovered.get(key)
            with self.assertRaisesRegex(ValueError,'场景窗口不存在'):recovered.patch({'name':'坏'},0,scene_id=key)
        with patch.object(ProjectStore,'MAX_OPEN_SCENES',2):
            with self.assertRaisesRegex(ValueError,'最多同时打开'):recovered.open_scene()
            recovered.close_scene(peer['id'])
            recovered.open_scene()
        self.assertEqual(len(list(store.directory.glob('*.json'))),2)

    def test_failed_manifest_commit_and_recovery_of_corrupt_snapshot(self):
        store=ProjectStore(self.root,self.catalog)
        store.put(empty('已提交'))
        before=store.workspace()
        files=set(store.directory.iterdir())
        write=store._write
        def fail_manifest(path,data):
            if path==store.manifest:raise OSError('测试写入失败')
            write(path,data)
        with patch.object(store,'_write',fail_manifest), self.assertRaises(OSError):
            store.put(empty('不应发布'))
        self.assertEqual(store.workspace(),before)
        self.assertEqual(set(store.directory.iterdir()),files)
        self.assertEqual(json.loads(store.path.read_bytes()),before['project'])
        # An interrupted save can leave an older usable revision plus a temp file.
        snapshot=store._snapshot(store.active_id,store.rev)
        older=store._snapshot(store.active_id,store.rev-1)
        older.write_bytes(snapshot.read_bytes())
        snapshot.write_bytes(b'{')
        store.path.write_bytes(b'{')
        snapshot.with_suffix('.tmp').write_bytes(b'incomplete')
        recovered=ProjectStore(self.root,self.catalog)
        self.assertEqual(recovered.scene,before['project'])
        self.assertEqual(next(store.directory.glob('*.corrupt-*')).read_bytes(),b'{')
        self.assertFalse(list(store.directory.glob('*.tmp')))

    def test_persistent_tabs_http_import_and_mcp(self):
        app=object.__new__(App)
        app.catalog=self.catalog
        app.store=ProjectStore(self.root,app.catalog)
        http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        http.app=app
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        url=f'http://127.0.0.1:{http.server_port}'
        def request(path,data=None):
            req=Request(url+path,data=None if data is None else json.dumps(data).encode(),
                        headers={'X-NahidaGIAStudio':'1','Content-Type':'application/json'})
            with urlopen(req) as reply:return json.load(reply)
        first=request('/api/scenes')['activeSceneId']
        imported=request('/api/import/gia',dict(dataBase64=base64.b64encode(POND.read_bytes()).decode(),filename=POND.name))
        second=imported['activeSceneId']
        self.assertNotEqual(first,second)
        self.assertEqual(imported['summary']['nodeCount'],2)
        self.assertTrue(imported['scenes'][1]['hasTerrain'])
        inactive=request('/api/scenes/open',dict(name='后台',activate=False))
        third=inactive['scenes'][-1]['id']
        self.assertEqual(inactive['activeSceneId'],second)
        # Delayed autosave and patch must update only their addressed document.
        with self.assertRaises(ValueError):app.store.put(empty(),scene_id='closed-tab')
        request('/api/project',dict(sceneId=first,revision=0,project=empty('原始场景')))
        app.store.patch({'name':'后台改名'},inactive['scenes'][-1]['revision'],scene_id=third)
        self.assertEqual(json.loads(app.store.path.read_bytes())['name'],'池畔测试')
        with patch.dict(os.environ,{'NAHIDAGIASTUDIO_URL':url}):
            current=mcp.invoke('scene_get',{})
            self.assertEqual(current['project']['name'],'池畔测试')
            mcp.invoke('scene_patch',dict(revision=current['revision'],ops={'name':'导入后修改'}))
            switched=request('/api/scenes/activate',dict(sceneId=first))
            self.assertEqual(mcp.invoke('scene_get',{})['project']['name'],'原始场景')
            with self.assertRaises(RuntimeError):
                app.store.patch({'name':'过期'},current['revision'])
            mcp.invoke('scene_patch',dict(revision=switched['revision'],ops={'name':'原始场景修改'}))
        recovered=ProjectStore(self.root,self.catalog)
        self.assertEqual(recovered.list_scenes(),request('/api/scenes'))
        self.assertEqual(recovered.get(second)['project']['name'],'导入后修改')
        self.assertEqual(recovered.get(third)['project']['name'],'后台改名')
        for key in (third,first,second):
            state=request('/api/scenes/close',dict(sceneId=key))
        self.assertEqual(len(state['scenes']),1)
        self.assertEqual(state['project']['name'],'未命名场景')
        self.assertEqual(state['project']['settings']['atmosphere'],'studio')
        self.assertEqual(json.loads(recovered.path.read_bytes()),state['project'])

    def test_fresh_app_boots_clean_empty_scene(self):
        state = App(self.root / 'fresh-workspace').store.get()
        scene = state['project']
        self.assertEqual(scene['name'], '未命名场景')
        self.assertEqual(scene['nodes'], [])
        self.assertNotIn('terrain', scene)
        self.assertEqual(scene['settings'], dict(snap=1, rotateSnap=15, groundHeight=0, atmosphere='studio'))
        self.assertEqual(state['revision'], 0)
        self.assertEqual(state['source'], 'startup')
