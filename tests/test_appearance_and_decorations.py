import tempfile
import unittest
from pathlib import Path

from core.catalog import Catalog
from core.gia import check, export_scene
from core.gia_import import import_gia
from core.scene import ProjectStore, empty, validate
from core.static_gia import check_static_gia


class AppearanceAndDecorationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.catalog = Catalog(self.root / 'empty-library', data_dir=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_f1_to_f14_appearance_roundtrip(self):
        scene = empty('外观完整校验')
        scene['nodes'] = [
            dict(
                id='box_all',
                assetId='10009001',
                name='完整外观方块',
                position=[3.25, 0.5, 14.2],
                rotation=[0, 30, 0],
                scale=[1, 1, 1],
                color='#ffeaa7',
                opacity=75,
                colorOverrideDecorations=True,
                colorMode='multiply',
                customMaterialEnabled=True,
                materialOverrideDecorations=True,
                fillMaterial=6710,
                customFinishEnabled=True,
                finishOverrideDecorations=True,
                finishMode='add',
                metallic=80,
                smoothness=20,
            ),
            dict(
                id='sphere_stone',
                assetId='10009002',
                name='石化球体',
                position=[-2, 1, 0],
                customMaterialEnabled=True,
                fillMaterial=6711,
                customFinishEnabled=True,
                finishMode='override',
                metallic=50,
                smoothness=50,
            ),
            dict(
                id='air_wall',
                assetId='10009001',
                name='空气墙',
                position=[0, 1, 5],
                collision=True,
                modelVisible=False,
            ),
        ]
        result = export_scene(scene, self.catalog, self.root)
        gia_path = self.root / result['giaUrl'].removeprefix('/download/')
        blob = gia_path.read_bytes()

        checked = check_static_gia(blob)
        r0, r1, r2 = checked['records']
        self.assertTrue(r0['modelVisible'])
        self.assertTrue(r1['modelVisible'])
        self.assertFalse(r2['modelVisible'])
        self.assertTrue(r2['collision'])
        self.assertTrue(r0['customColor'])
        self.assertEqual(r0['color'], 0xffeaa7)
        self.assertAlmostEqual(r0['opacity'], 75.0, places=4)
        self.assertEqual(r0['colorMode'], 'multiply')
        self.assertTrue(r0['colorOverrideDecorations'])
        self.assertTrue(r0['customMaterial'])
        self.assertEqual(r0['fillMaterial'], 6710)
        self.assertTrue(r0['materialOverrideDecorations'])
        self.assertTrue(r0['customFinish'])
        self.assertAlmostEqual(r0['metallic'], 80.0, places=4)
        self.assertAlmostEqual(r0['smoothness'], 20.0, places=4)
        self.assertEqual(r0['finishMode'], 'add')
        self.assertTrue(r0['finishOverrideDecorations'])

        self.assertFalse(r1['customColor'])
        self.assertTrue(r1['customMaterial'])
        self.assertEqual(r1['fillMaterial'], 6711)
        self.assertTrue(r1['customFinish'])
        self.assertEqual(r1['finishMode'], 'override')
        self.assertAlmostEqual(r1['metallic'], 50.0, places=4)
        self.assertAlmostEqual(r1['smoothness'], 50.0, places=4)

        imported = import_gia(blob, self.catalog)
        n0, n1, n2 = imported['nodes']
        self.assertNotIn('modelVisible', n0)
        self.assertNotIn('modelVisible', n1)
        self.assertIs(n2['modelVisible'], False)
        self.assertTrue(n2['collision'])
        self.assertEqual(n0['color'], '#ffeaa7')
        self.assertAlmostEqual(n0['opacity'], 75.0, places=4)
        self.assertEqual(n0['colorMode'], 'multiply')
        self.assertTrue(n0['colorOverrideDecorations'])
        self.assertTrue(n0['customMaterialEnabled'])
        self.assertTrue(n0['materialOverrideDecorations'])
        self.assertEqual(n0['fillMaterial'], 6710)
        self.assertTrue(n0['customFinishEnabled'])
        self.assertTrue(n0['finishOverrideDecorations'])
        self.assertEqual(n0['finishMode'], 'add')
        self.assertAlmostEqual(n0['metallic'], 80.0, places=4)
        self.assertAlmostEqual(n0['smoothness'], 20.0, places=4)

        self.assertNotIn('color', n1)
        self.assertEqual(n1['fillMaterial'], 6711)
        self.assertNotIn('finishMode', n1)  # default override omitted
        self.assertAlmostEqual(n1['metallic'], 50.0, places=4)
        self.assertAlmostEqual(n1['smoothness'], 50.0, places=4)

    def test_entity_attached_decorations_export_verify_and_import_roundtrip(self):
        scene = empty('装饰物挂接')
        scene['nodes'] = [
            dict(
                id='host',
                assetId='10009001',
                name='长方体底座',
                position=[5.0, 0.5, 10.0],
                rotation=[0, 45, 0],
                scale=[1.0, 1.0, 1.0],
                color='#ffffff',
                opacity=100,
                colorOverrideDecorations=True,
                decorations=[
                    dict(
                        id='dec_a',
                        assetId='10009002',
                        name='装饰物_1',
                        position=[1.15, 0.0, 1.18],
                        rotation=[10, 20, 30],
                        scale=[1.0, 1.0, 1.0],
                        visible=True,
                        collision=True,
                        climb=True,
                        color='#88ccff',
                        opacity=90,
                        colorMode='multiply',
                        customMaterialEnabled=True,
                        fillMaterial=6710,
                    ),
                    dict(
                        id='dec_b',
                        assetId='10009002',
                        name='装饰物_2',
                        position=[-1.25, 0.25, -0.96],
                        rotation=[0, 0, 0],
                        scale=[0.5, 0.5, 0.5],
                        visible=True,
                        collision=False,
                        customFinishEnabled=True,
                        metallic=60,
                        smoothness=40,
                        finishMode='add',
                    ),
                ],
            )
        ]
        result = export_scene(scene, self.catalog, self.root)
        report = result['report']
        self.assertEqual(report['staticEntities'], 1)
        self.assertEqual(report['decorationComponents'], 2)
        self.assertEqual(report['checks']['parents'], 1)
        self.assertEqual(report['checks']['decorations'], 2)

        gia_path = self.root / result['giaUrl'].removeprefix('/download/')
        blob = gia_path.read_bytes()
        self.assertEqual(check(blob)['decorations'], 2)

        imported = import_gia(blob, self.catalog)
        self.assertEqual(len(imported['nodes']), 1)
        host = imported['nodes'][0]
        self.assertTrue(host['colorOverrideDecorations'])
        self.assertEqual(len(host.get('decorations', [])), 2)
        d0, d1 = host['decorations']
        self.assertEqual(d0['name'], '装饰物_1')
        self.assertEqual(d0['assetId'], '10009002')
        for a, b in zip(d0['position'], [1.15, 0.0, 1.18]):
            self.assertAlmostEqual(a, b, places=4)
        self.assertEqual(d0['color'], '#88ccff')
        self.assertEqual(d0['colorMode'], 'multiply')
        self.assertEqual(d0['fillMaterial'], 6710)
        self.assertTrue(d0['climb'])

        self.assertEqual(d1['name'], '装饰物_2')
        self.assertFalse(d1['collision'])
        self.assertEqual(d1['finishMode'], 'add')
        self.assertAlmostEqual(d1['metallic'], 60.0, places=4)
        self.assertAlmostEqual(d1['smoothness'], 40.0, places=4)

    def test_patch_and_validation_guard_invalid_appearance_and_decorations(self):
        store = ProjectStore(self.root, self.catalog)
        res = store.patch(
            {
                'addNodes': [
                    dict(
                        id='n1',
                        assetId='10009001',
                        color='#112233',
                        colorMode='multiply',
                        customMaterialEnabled=True,
                        fillMaterial=6711,
                        customFinishEnabled=True,
                        metallic=45,
                        smoothness=55,
                        finishMode='add',
                        decorations=[
                            dict(id='d1', assetId='10009002', name='球', position=[1, 0, 0], rotation=[0, 0, 0], scale=[1, 1, 1], visible=True)
                        ],
                    )
                ]
            },
            store.rev,
        )
        self.assertEqual(res['nodeCount'], 1)
        for bad in (
            dict(colorMode='screen'),
            dict(finishMode='multiply'),
            dict(metallic=101),
            dict(smoothness=-1),
            dict(fillMaterial=0),
            dict(customMaterialEnabled='yes'),
            dict(modelVisible='no'),
            dict(decorations=[dict(id='d1', assetId='10009002'), dict(id='d1', assetId='10009002')]),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.patch({'updateNodes': [dict(id='n1', **bad)]}, store.rev)


if __name__ == '__main__':
    unittest.main()
