"""Exercise the public stdio and HTTP paths against an isolated workspace."""
import codecs
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.parse import quote
from urllib.request import Request

import mcp_server as mcp
from core.scene import empty, ProjectStore, preflight
from core.workspace import discover, HTTP, local_url
REPO = Path(__file__).resolve().parents[1]
from server import App, Handler, ROOT


class MCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = REPO/'.runtime/tests'
        scratch.mkdir(exist_ok=True,parents=True)
        cls.tmp = tempfile.TemporaryDirectory(dir=scratch)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.workspace = Path(cls.tmp.name)
        cls.app = App(cls.workspace)
        cls.http = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.http.app = cls.app
        threading.Thread(target=cls.http.serve_forever,daemon=True).start()
        cls.addClassCleanup(cls.http.server_close)
        cls.addClassCleanup(cls.http.shutdown)
        cls.url = f'http://127.0.0.1:{cls.http.server_port}'
        cls.record = cls.workspace/'.runtime/server.json'
        cls.record.parent.mkdir()
        cls.record.write_text(json.dumps(dict(url=cls.url,root=str(cls.workspace),pid=os.getpid())),'utf8')

    def http_json(self,path,body=None):
        req = Request(self.url+path,data=None if body is None else json.dumps(body).encode(),
                      headers={'X-NahidaGIAStudio':'1','Content-Type':'application/json'})
        with HTTP.open(req) as response:
            return json.load(response)

    def cli(self,args,input=b''):
        return subprocess.run([sys.executable,str(ROOT/'mcp_server.py'),*args],input=input,capture_output=True,
                              env={**os.environ,'NAHIDAGIASTUDIO_URL':self.url},timeout=25,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

    def test_atomic_patch_references_revision_and_rollback(self):
        cat = self.app.catalog
        store = ProjectStore(self.workspace/'patch',cat)
        part = {'assetId':'10009001','id':'part','rotation':[0,45,0]}
        defs = {'inner':{'components':[part]}, 'outer':{'components':[{'id':'inner-node','assetId':'inner'}]}}
        apply = lambda **ops:store.patch(ops,store.rev)
        result = apply(name='入口',settings={'groundHeight':4},upsertDefinitions=defs,
                       addNodes=[{'assetId':'outer'},{'assetId':'10009001','id':'extra'}],design={'idea':'plan'})
        node = result['addedIds'][0]
        self.assertEqual(store.scene['nodes'][0]['position'],[0,4,0])
        self.assertEqual(store.scene['nodes'][1]['layer'],cat.by_id['10009001']['category'])
        before = store.path.read_bytes()
        with self.assertRaises(RuntimeError):
            store.patch({'removeNodes':[node]},0)
        for ops in [{'removeDefinitions':['inner']},{'removeDefinitions':['outer']},
                    {'name':'bad','updateNodes':[{'id':node,'scale':[2,1,1]}]},
                    {'addNodes':[{'assetId':'unknown'}]},{'updateNodes':[{'id':node,'position':[0,1]}]}]:
            with self.assertRaises(ValueError):
                apply(**ops)
            self.assertEqual(store.path.read_bytes(),before)
            self.assertEqual(store.rev,1)
        result = apply(updateNodes=[{'id':node,'name':'主楼','assetId':'10009001','color':'#AA3322'}],
                       removeDefinitions=['inner','outer'],removeNodes=['extra'],design=None)
        self.assertEqual(result,dict(revision=2,name='入口',nodeCount=1,definitionCount=0,updatedIds=[node],removedIds=['extra'],addedIds=[]))

    def test_preflight(self):
        scene = empty()
        scene['nodes']=[{'id':i,'assetId':'10009001'} for i in ['one','two']]
        report=preflight(scene,self.app.catalog)
        self.assertTrue(report['valid'] and report['exportReady'])
        self.assertEqual(report['staticEntities'],2)
        self.assertIn('重合',' '.join(report['warnings']))
        unbound = next((a for a in self.app.catalog.assets if not a['exportable']),None)
        if unbound:
            scene['nodes'][0]['assetId']=unbound['id']
            report=preflight(scene,self.app.catalog)
            self.assertFalse(report['exportReady'])
            self.assertEqual(report['blocked'][0]['id'],'one')
            scene['nodes'][0]['visible']=False
            self.assertTrue(preflight(scene,self.app.catalog)['exportReady'])
        scene['definitions']['group']={'components':[{'id':'c','assetId':'10009001','rotation':[0,45,0]}]}
        scene['nodes']=[{'id':'g','assetId':'group','scale':[3,1,1]}]
        result=self.http_json('/api/project/validate',{'project':scene})
        self.assertFalse(result['valid'] or result['exportReady'])
        self.assertIn('剪切',str(result['warnings']))

    def test_discovery_priorities_and_strict_pins(self):
        prefix = self.workspace/'dist/net11.0-windows'
        engine = prefix/'bin'
        engine.mkdir(parents=True,exist_ok=True)
        active = self.workspace/'pointer.json'
        active.write_bytes(self.record.read_bytes())
        with patch.dict(os.environ,{'NAHIDAGIASTUDIO_URL':'','NAHIDAGIASTUDIO_DATA_DIR':''}),patch('core.workspace.active_record',return_value=active):
            self.assertEqual(discover(engine)[0],self.url)  # Repo-relative record.
            self.assertEqual(discover(self.workspace/'other')[0],self.url)  # Active pointer.
            self.assertEqual(discover(engine,data_dir=self.workspace)[0],self.url)
            with self.assertRaisesRegex(ValueError,'指定'):
                discover(engine,data_dir=self.workspace/'missing')
            stale=self.workspace/'wrong/.runtime/server.json'
            stale.parent.mkdir(parents=True)
            stale.write_bytes(self.record.read_bytes())
            with self.assertRaisesRegex(ValueError,'另一工作区'):
                discover(engine,data_dir=stale.parents[1])
            with self.assertRaisesRegex(ValueError,'指定'):
                discover(engine,url='http://127.0.0.1:1')
        for url in ['http://example.invalid:8770','https://localhost:8770','http://127.0.0.1:8770/path']:
            with self.assertRaises(ValueError):
                local_url(url)

    def test_mixed_frames_batch_notifications_and_errors(self):
        def frame(obj):
            b=json.dumps(obj,ensure_ascii=False).encode()
            return f'Content-Type: application/json\r\nContent-Length: {len(b)}\r\n\r\n'.encode()+b
        versions=mcp.VERSIONS
        batch=[{'method':'notifications/initialized'}, {'id':2,'method':'ping'},
               {'id':3,'method':'missing'}, {'id':4,'method':'tools/call','params':[]},42]
        source=b'\n'+codecs.BOM_UTF8+b'{"method":"notifications/cancelled"}\n'
        for ident,version in enumerate([*versions,'future']):
            source+=frame({'id':ident,'method':'initialize','params':{'protocolVersion':version,'clientInfo':{'name':'客户端'}}})
        source+=b'{oops}\n'+frame(batch)+b'[]\n'
        proc=self.cli([],source)
        self.assertEqual(proc.returncode,0,proc.stderr)
        reader=io.BytesIO(proc.stdout)
        def framed():
            header=reader.readline().decode()
            self.assertTrue(header.startswith('Content-Length:'))
            self.assertEqual(reader.readline(),b'\r\n')
            return json.loads(reader.read(int(header.split(':')[1])))
        for version in [*versions,versions[0]]:
            self.assertEqual(framed()['result']['protocolVersion'],version)
        self.assertEqual(json.loads(reader.readline())['error']['code'],-32700)
        rows=framed()
        self.assertEqual(rows[0]['result'],{})
        self.assertEqual([r['error']['code'] for r in rows[1:]],[-32601,-32602,-32600])
        self.assertEqual(json.loads(reader.readline())['error']['code'],-32600)
        self.assertFalse(reader.read())

    def test_live_tools_resources_prompts_delta_sync_and_selftest(self):
        marker=self.http_json('/api/sync')['mcp']['lastEventSeq']
        def call(name,**args):
            result=mcp.dispatch(dict(method='tools/call',params=dict(name=name,arguments=args)))
            self.assertFalse(result.get('isError'),str(result))
            return json.loads(result['content'][0]['text'])
        with patch.dict(os.environ,{'NAHIDAGIASTUDIO_URL':self.url}):
            self.assertEqual(len(mcp.dispatch({'method':'tools/list'})['tools']),len(mcp.TOOLS))
            status=call('editor_status')
            self.assertEqual(status['dataDir'],str(self.workspace))
            self.assertNotIn('nodes',status['projectSummary'])
            rev=status['projectSummary']['revision']
            with self.assertRaises(ValueError):
                call('viewport_pick',x=True,y=0.4)
            stale=mcp.dispatch(dict(method='tools/call',params=dict(name='viewport_set',arguments=dict(revision=rev+1,mode='toon'))))
            self.assertIn('409',stale['content'][0]['text'])
            self.assertEqual(call('catalog_inspect',assetIds=['10009001','unknown'])['notFound'],['unknown'])
            self.assertEqual(call('catalog_inspect',assetId='10009001')['assets'][0]['primitive'],'box')
            result=call('scene_patch',revision=rev,ops={'addNodes':[{'assetId':'10009001'}]})
            self.assertEqual(result['revision'],rev+1)
            conflict=mcp.dispatch(dict(method='tools/call',params=dict(name='scene_patch',arguments=dict(revision=rev,ops={'name':'冲突'}))))
            self.assertIn('409',conflict['content'][0]['text'])
            self.assertTrue(call('scene_validate')['exportReady'])
            resources=mcp.dispatch({'method':'resources/list'})['resources']
            self.assertEqual(len(resources),6)
            for r in resources:
                content=mcp.dispatch(dict(method='resources/read',params={'uri':r['uri']}))['contents'][0]
                self.assertTrue(content['text'])
                self.assertEqual(content['mimeType'],r['mimeType'])
            self.assertEqual(mcp.dispatch({'method':'resources/templates/list'})['resourceTemplates'],[])
            prompts=mcp.dispatch({'method':'prompts/list'})['prompts']
            self.assertEqual(len(prompts),3)
            for prompt in prompts:
                args={a['name']:'四合院' for a in prompt['arguments']}
                messages=mcp.dispatch(dict(method='prompts/get',params=dict(name=prompt['name'],arguments=args)))['messages']
                self.assertEqual(messages[0]['role'],'user')
        delta=self.http_json('/api/sync?since='+str(marker))
        self.assertEqual(delta['source'],'mcp')
        events=delta['mcp']['events']
        self.assertTrue(all(e['seq']>marker for e in events))
        self.assertIn('scene_patch',[e['tool'] for e in events])
        self.assertFalse(self.http_json('/api/sync?since='+str(delta['mcp']['lastEventSeq']))['mcp']['events'])
        status=self.http_json('/api/mcp/status')
        self.assertTrue(status['needsDataDirArg'])
        self.assertEqual(status['recommendedArgs'][-2:],['--data-dir',str(self.workspace)])
        for snippet in status['config'].values():
            self.assertIn('--data-dir',snippet)
        test=self.http_json('/api/mcp/selftest',{})
        self.assertTrue(test['ok'],test)
        self.assertEqual((test['toolCount'],test['resourceCount'],test['promptCount']),(len(mcp.TOOLS),6,3))
        with HTTP.open(self.url+'/tutorial/'+quote('MCP接入教程.md')) as res:
            self.assertIn('scene_patch',res.read().decode())

    def test_cli_config_doctor_and_offline_status(self):
        for client in ('codex','claude-code','mcp-json','vscode'):
            proc=self.cli(['--print-config','--client',client,'--data-dir',str(self.workspace)])
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertIn('--data-dir',proc.stdout.decode())
        self.assertTrue(json.loads(self.cli(['--doctor']).stdout)['ok'])
        args=['--url','http://127.0.0.1:1']
        for flag,code in [([],1),(['--offline-ok'],0)]:
            result=self.cli([*args,'--doctor',*flag])
            self.assertEqual(result.returncode,code)
            self.assertFalse(json.loads(result.stdout)['connected'])
        req={'id':1,'method':'tools/call','params':{'name':'editor_status'}}
        response=json.loads(self.cli(args,json.dumps(req).encode()+b'\n').stdout)
        status=json.loads(response['result']['content'][0]['text'])
        self.assertFalse(status['connected'])
        self.assertIn('启动',status['hint'])

    def test_schema_and_active_summary_match_live_effects_patch(self):
        import base64
        schemas = {t['name']:t['inputSchema'] for t in mcp.dispatch({'method':'tools/list'})['tools']}
        fields = schemas['scene_patch']['properties']['ops']['properties']
        settings = fields['settings']
        self.assertFalse(settings['additionalProperties'])
        self.assertEqual(settings['properties']['atmosphere']['enum'], ['studio','daylight','sunset','night'])
        for key in ('lampGlow','grid'):
            self.assertEqual(settings['properties'][key]['type'],'boolean')
        for key in ('addNodes','updateNodes'):
            props = fields[key]['items']['properties']
            self.assertEqual(props['collision']['type'],'boolean')
            self.assertEqual((props['opacity']['minimum'],props['opacity']['maximum']),(0,100))
            self.assertIn('null',props['tint']['type'])

        def call(name, **args):
            result = mcp.dispatch(dict(method='tools/call',params=dict(name=name,arguments=args)))
            self.assertFalse(result.get('isError'),result)
            return json.loads(result['content'][0]['text'])

        with patch.dict(os.environ,{'NAHIDAGIASTUDIO_URL':self.url}):
            original = call('scene_get')
            pond = self.http_json('/api/import/gia',dict(filename='pond.gia',
                dataBase64=base64.b64encode((REPO/'tests/fixtures/pond.gia').read_bytes()).decode()))
            scene_id = pond['activeSceneId']
            try:
                node = pond['project']['nodes'][0]['id']
                effects = dict(atmosphere='night',lampGlow=False,grid=False)
                appearance = dict(id=node,collision=False,opacity=32.5,tint='#abcd12',climb=True)
                patched = call('scene_patch',revision=pond['revision'],ops=dict(settings=effects,updateNodes=[appearance]))
                project = call('scene_get')['project']
                self.assertEqual({k:project['settings'][k] for k in effects},effects)
                self.assertEqual({k:project['nodes'][0][k] for k in appearance},appearance)
                for change in [dict(collision='false'), dict(tint='#fff'), dict(opacity=True), dict(climb=1)]:
                    with self.assertRaises(ValueError):
                        self.app.store.patch(dict(updateNodes=[dict(id=node,**change)]),patched['revision'])
                status = call('editor_status')
                summary = mcp.dispatch(dict(method='resources/read',params=dict(uri='nahidagia://project/summary')))
                summary = json.loads(summary['contents'][0]['text'])
                for value in (summary,status['projectSummary']):
                    self.assertEqual((value['activeSceneId'],value['openScenes'],value['hasTerrain'],value['atmosphere']),
                                     (scene_id,len(original['scenes'])+1,True,'night'))
                    self.assertNotIn('nodes',value)
                self.assertEqual(summary['scenes'],status['scenes'])
                self.assertEqual(call('scene_export')['report']['staticEntities'],len(project['nodes']))
                self.http_json('/api/scenes/activate',{'sceneId':original['activeSceneId']})
                self.assertEqual(call('scene_get')['activeSceneId'],original['activeSceneId'])
                self.assertEqual(call('scene_replace',sceneId=scene_id,revision=patched['revision'],project=project)['project']['name'],project['name'])
                self.assertEqual(call('catalog_inspect',assetId=10009001)['assets'][0]['primitive'],'box')
                category = self.app.catalog.by_id['10009001']['category']
                self.assertEqual(call('catalog_search',category=category,ready=True,limit=1)['assets'][0]['category'],category)
                self.assertIn('currentStage',call('level_design_guide',stage='brief'))
                self.assertIn('asset',call('asset_recipes',idea='木桥',allowPrimitives=True))
            finally:
                self.http_json('/api/scenes/close',{'sceneId':scene_id})

    def test_upgraded_mcp_tools_streamable_http_and_diagnostics(self):
        import threading
        def call_http_mcp(method, params=None, ident=1):
            req = Request(self.url + '/mcp', data=json.dumps(dict(jsonrpc='2.0', id=ident, method=method, params=params or {})).encode(),
                          headers={'Content-Type': 'application/json'})
            with HTTP.open(req) as res:
                return json.load(res)['result']

        def call(_tool, **args):
            res = call_http_mcp('tools/call', dict(name=_tool, arguments=args))
            self.assertFalse(res.get('isError'), res)
            return json.loads(res['content'][0]['text'])

        # 1. Streamable HTTP GET + initialize + tools/list
        with HTTP.open(self.url + '/mcp') as res:
            meta = json.load(res)
            self.assertEqual(meta['protocol'], 'mcp-streamable-http')
            self.assertEqual(meta['tools'], len(mcp.TOOLS))
        init = call_http_mcp('initialize', {'protocolVersion': mcp.VERSIONS[-1]})
        self.assertEqual(init['serverInfo']['name'], 'NahidaGIAStudio')

        # 2. scene_manage: open draft tab, activate, query, alignToGround, patchDecorations, transform, rollback
        opened = call('scene_manage', action='open', name='MCP测试草稿', activate=True)
        draft_id = opened['activeSceneId']
        try:
            rev = opened['revision']
            # Inspect primitive boundsCenter & footOffsetY
            insp = call('catalog_inspect', assetId=10009001)['assets'][0]
            self.assertEqual(insp['footOffsetY'], 0.5)

            # Add node with alignToGround=True (1x1x1 cube scaled x2 on Y -> center should land at y=1.0)
            p1 = call('scene_patch', sceneId=draft_id, revision=rev, ops=dict(
                addNodes=[
                    dict(id='box_ground', assetId='10009001', name='贴地箱', position=[0, 5, 0], scale=[2, 2, 2], alignToGround=True, layer='建筑'),
                    dict(id='box_float', assetId='10009001', name='悬空箱', position=[10, 6, 0], scale=[1, 1, 1], layer='测试'),
                    dict(id='box_buried', assetId='10009001', name='沉地箱', position=[-10, -2, 0], scale=[1, 1, 1], layer='测试'),
                    dict(id='box_hit_a', assetId='10009001', name='穿插甲', position=[20, 1.5, 0], scale=[3, 3, 3], layer='测试'),
                    dict(id='box_hit_b', assetId='10009001', name='穿插乙', position=[20.5, 1.5, 0], scale=[3, 3, 3], layer='测试'),
                ]
            ))
            # Lightweight scene_get without nodes
            lite = call('scene_get', sceneId=draft_id, includeNodes=False, includeDefinitions=False)
            self.assertTrue(lite.get('nodesOmitted'))
            self.assertEqual(lite['project']['nodes'], [])

            # scene_query by bounds and layer
            q_ground = call('scene_query', sceneId=draft_id, layer='建筑')
            self.assertEqual(q_ground['totalMatched'], 1)
            self.assertAlmostEqual(q_ground['nodes'][0]['position'][1], 1.0, places=3)
            q_bounds = call('scene_query', sceneId=draft_id, bounds=dict(min=[8, 0, -2], max=[12, 10, 2]))
            self.assertEqual([n['id'] for n in q_bounds['nodes']], ['box_float'])

            # patchDecorations incremental add/update/remove
            p2 = call('scene_patch', sceneId=draft_id, revision=p1['revision'], ops=dict(
                patchDecorations=[dict(nodeId='box_ground', add=[dict(id='d1', assetId='10009002', name='球饰')])]
            ))
            p3 = call('scene_patch', sceneId=draft_id, revision=p2['revision'], ops=dict(
                patchDecorations=[dict(nodeId='box_ground', update=[dict(id='d1', name='金球饰', color='#ffd700')])]
            ))
            full_box = call('scene_query', sceneId=draft_id, query='box_ground', fields='full')['nodes'][0]
            self.assertEqual(full_box['decorations'][0]['name'], '金球饰')
            self.assertEqual(full_box['decorations'][0]['color'], '#ffd700')

            # scene_validate AABB diagnostics
            val = call('scene_validate')
            self.assertTrue(val['exportReady'])
            diag = val['diagnostics']
            self.assertIn('box_float', [x['id'] for x in diag['floating']])
            self.assertIn('box_buried', [x['id'] for x in diag['buried']])
            self.assertTrue(any({'box_hit_a', 'box_hit_b'} == {x['aId'], x['bId']} for x in diag['intersections']))

            # scene_transform array clone + translate
            tr = call('scene_transform', sceneId=draft_id, revision=p3['revision'],
                      nodeIds=['box_ground'], array=dict(count=2, stepPosition=[4, 0, 0]))
            self.assertEqual(len(tr['addedIds']), 2)
            self.assertEqual(tr['nodeCount'], 7)

            # scene_rollback back to p3
            rb = call('scene_rollback', sceneId=draft_id, steps=1)
            self.assertEqual(rb['restoredFromRevision'], p3['revision'])
            self.assertEqual(rb['nodeCount'], 5)

            # catalog_search pagination & excludePrimitives
            s_res = call('catalog_search', query='长方体', ready=True, limit=5, offset=0)
            self.assertGreaterEqual(s_res['totalMatched'], 1)
            s_no_prim = call('catalog_search', query='长方体', ready=True, excludePrimitives=True, limit=5)
            self.assertTrue(all(not a.get('primitive') for a in s_no_prim['assets']))

            # Viewport fail-fast reject + long-poll wakeup
            cur_sync = self.http_json('/api/sync?since=0')
            sync_qs = (f"/api/sync?since={cur_sync['mcp']['lastEventSeq']}&wait=5"
                       f"&workspaceSeq={cur_sync['workspaceSeq']}&revision={cur_sync['revision']}")
            sync_box = {}
            def poll_and_reject():
                st = self.http_json(sync_qs)
                if st.get('viewportPending'):
                    self.http_json('/api/viewport/reject', dict(id=st['viewportPending'], error='窗口已最小化'))
                    sync_box['rejected'] = True
            t = threading.Thread(target=poll_and_reject, daemon=True)
            t.start()
            import time
            time.sleep(0.05)
            t0 = time.perf_counter()
            cap_res = call_http_mcp('tools/call', dict(name='viewport_capture', arguments=dict(view='top', frame='all')))
            elapsed = time.perf_counter() - t0
            t.join(timeout=3)
            self.assertTrue(cap_res.get('isError'))
            self.assertIn('窗口已最小化', cap_res['content'][0]['text'])
            self.assertTrue(sync_box.get('rejected'))
            self.assertLess(elapsed, 2.0)
        finally:
            call('scene_manage', action='close', sceneId=draft_id)

