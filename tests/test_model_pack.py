import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import App


def make_v2_archive(game_version='7.3'):
    v2 = {
        'schema': 'nahidagia-library/2',
        'gameVersion': game_version,
        'assets': [
            {
                'id': 20003233,
                'internalName': 'Beyd_Gadget_Build_NdklFangzi_01',
                'name': '金属建筑',
                'category': '建筑构件',
                'tags': ['挪德卡莱'],
                'file': 'models/Beyd_Gadget_Build_NdklFangzi_01.glb',
                'dimensions': [13.5, 11.9, 14.7],
                'mesh': {'vertices': 100, 'triangles': 50, 'bytes': 4, 'sha256': '0' * 64},
            }
        ],
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:xz') as archive:
        for name, content in [
            ('library/catalog.json', json.dumps(v2, ensure_ascii=False).encode()),
            ('library/models/Beyd_Gadget_Build_NdklFangzi_01.glb', b'glTF'),
        ]:
            item = tarfile.TarInfo(name)
            item.size = len(content)
            archive.addfile(item, io.BytesIO(content))
    return buffer.getvalue()


def make_thumbs_archive():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:xz') as archive:
        content = b'RIFF\x00\x00\x00\x00WEBP'
        item = tarfile.TarInfo('library/thumbs/Beyd_Gadget_Build_NdklFangzi_01.webp')
        item.size = len(content)
        archive.addfile(item, io.BytesIO(content))
    return buffer.getvalue()


class ModelPackTests(unittest.TestCase):
    def test_interrupted_download_resumes_and_activates_v2_library_and_thumbs(self):
        data = make_v2_archive('7.3')
        thumbs_data = make_thumbs_archive()

        def response(content, status, headers):
            stream = io.BytesIO(content)
            stream.status, stream.headers = status, headers
            return stream

        with tempfile.TemporaryDirectory() as temp, patch.dict('os.environ', clear=True):
            root = Path(temp) / 'workspace'
            app = App(root)
            pack = app.model_pack
            self.assertEqual(pack.status()['phase'], 'missing')
            replies = [
                response(data[:20], 200, {}),
                response(data[20:], 206, {'Content-Range': f'bytes 20-{len(data)-1}/{len(data)}'}),
                response(thumbs_data, 200, {}),
            ]
            with patch('core.model_pack.SIZE', len(data)), patch('core.model_pack.DIGEST', hashlib.sha256(data).hexdigest()), \
                 patch('core.model_pack.THUMBS_SIZE', len(thumbs_data)), patch('core.model_pack.THUMBS_DIGEST', hashlib.sha256(thumbs_data).hexdigest()), \
                 patch('core.model_pack.urllib.request.urlopen', side_effect=replies) as fetch:
                pack.install()
                self.assertEqual(pack.status()['phase'], 'error')
                self.assertFalse((root / 'library/catalog.json').exists())
                pack.install()
                self.assertEqual(fetch.call_args_list[1].args[0].get_header('Range'), 'bytes=20-')
            self.assertEqual(pack.status()['phase'], 'ready')
            self.assertEqual(app.store.catalog.schema, 'nahidagia-library/2')
            asset = app.store.catalog.by_id['20003233']
            self.assertEqual(asset['dimensions'], [13.5, 11.9, 14.7])
            self.assertIn('挪德卡莱', asset['tags'])
            self.assertEqual(asset.get('thumbUrl'), '/thumbs/20003233.webp')
            self.assertEqual(app.store.catalog.model_path('20003233').read_bytes(), b'glTF')
            self.assertTrue(app.store.catalog.thumb_path('20003233').is_file())
            self.assertFalse(pack.cache.exists())
            self.assertFalse(pack.thumbs_cache.exists())
            self.assertEqual(App(root).model_pack.status()['phase'], 'ready')

    def test_existing_v2_without_thumbs_only_downloads_thumbs_pack(self):
        thumbs_data = make_thumbs_archive()

        def response(content, status, headers):
            stream = io.BytesIO(content)
            stream.status, stream.headers = status, headers
            return stream

        with tempfile.TemporaryDirectory() as temp, patch.dict('os.environ', clear=True):
            root = Path(temp) / 'workspace'
            lib = root / 'library'
            (lib / 'models').mkdir(parents=True)
            (lib / 'models/Beyd_Gadget_Build_NdklFangzi_01.glb').write_bytes(b'glTF-existing')
            v2 = {
                'schema': 'nahidagia-library/2',
                'gameVersion': '7.3',
                'assets': [
                    {
                        'id': 20003233,
                        'internalName': 'Beyd_Gadget_Build_NdklFangzi_01',
                        'name': '金属建筑',
                        'category': '建筑构件',
                        'file': 'models/Beyd_Gadget_Build_NdklFangzi_01.glb',
                    }
                ],
            }
            (lib / 'catalog.json').write_text(json.dumps(v2, ensure_ascii=False), 'utf-8')

            app = App(root)
            pack = app.model_pack
            status = pack.status()
            self.assertEqual(status['phase'], 'thumbs_missing')
            self.assertTrue(status['thumbsOnly'])
            self.assertFalse(status['legacyDetected'])

            replies = [
                response(thumbs_data[:16], 200, {}),
                response(thumbs_data[16:], 206, {'Content-Range': f'bytes 16-{len(thumbs_data)-1}/{len(thumbs_data)}'}),
            ]
            with patch('core.model_pack.THUMBS_SIZE', len(thumbs_data)), \
                 patch('core.model_pack.THUMBS_DIGEST', hashlib.sha256(thumbs_data).hexdigest()), \
                 patch('core.model_pack.urllib.request.urlopen', side_effect=replies) as fetch:
                pack.install()
                self.assertEqual(pack.status()['phase'], 'error')
                pack.install()
                self.assertEqual(fetch.call_count, 2)
                self.assertTrue(all('thumbs' in c.args[0].full_url for c in fetch.call_args_list))
                self.assertEqual(fetch.call_args_list[1].args[0].get_header('Range'), 'bytes=16-')

            self.assertEqual(pack.status()['phase'], 'ready')
            # Existing model untouched and never re-downloaded
            self.assertEqual((lib / 'models/Beyd_Gadget_Build_NdklFangzi_01.glb').read_bytes(), b'glTF-existing')
            self.assertEqual(app.store.catalog.by_id['20003233'].get('thumbUrl'), '/thumbs/20003233.webp')
            self.assertEqual(App(root).model_pack.status()['phase'], 'ready')

    def test_legacy_v1_library_is_detected_deleted_and_replaced_with_v2(self):
        data = make_v2_archive('7.3')
        thumbs_data = make_thumbs_archive()

        def stream_of(content):
            stream = io.BytesIO(content)
            stream.status, stream.headers = 200, {}
            return stream

        with tempfile.TemporaryDirectory() as temp, patch.dict('os.environ', clear=True):
            root = Path(temp) / 'workspace'
            lib = root / 'library'
            old_glb = lib / 'assets/建筑/42_旧房屋/asset.glb'
            old_glb.parent.mkdir(parents=True)
            old_glb.write_bytes(b'old-glb')
            row = dict(id=42, name='旧房屋', group='建筑', internal_name='old_house', glb='assets/建筑/42_旧房屋/asset.glb')
            (lib / 'inventory.json').write_text(json.dumps([row]), 'utf-8')
            (lib / 'master-verification.json').write_text(json.dumps({'assets': []}), 'utf-8')
            # User bindings must survive library upgrade untouched
            bindings = root / 'projects/bindings.json'
            bindings.parent.mkdir(parents=True, exist_ok=True)
            bindings.write_text(json.dumps({'custom': 12345}), 'utf-8')

            app = App(root)
            pack = app.model_pack
            status = pack.status()
            self.assertEqual(status['phase'], 'outdated')
            self.assertTrue(status['legacyDetected'])

            with patch('core.model_pack.SIZE', len(data)), patch('core.model_pack.DIGEST', hashlib.sha256(data).hexdigest()), \
                 patch('core.model_pack.THUMBS_SIZE', len(thumbs_data)), patch('core.model_pack.THUMBS_DIGEST', hashlib.sha256(thumbs_data).hexdigest()), \
                 patch('core.model_pack.urllib.request.urlopen', side_effect=[stream_of(data), stream_of(thumbs_data)]):
                pack.install()

            self.assertEqual(pack.status()['phase'], 'ready')
            self.assertFalse(pack.status()['legacyDetected'])
            self.assertFalse((lib / 'inventory.json').exists())
            self.assertFalse((lib / 'master-verification.json').exists())
            self.assertFalse((lib / 'assets').exists())
            self.assertTrue((lib / 'catalog.json').is_file())
            self.assertTrue((lib / 'thumbs/Beyd_Gadget_Build_NdklFangzi_01.webp').is_file())
            self.assertEqual(app.store.catalog.schema, 'nahidagia-library/2')
            self.assertEqual(app.store.catalog.model_path('20003233').read_bytes(), b'glTF')
            # User bindings preserved
            self.assertEqual(json.loads(bindings.read_text('utf-8')), {'custom': 12345})
            self.assertEqual(App(root).model_pack.status()['phase'], 'ready')

    def test_outdated_v2_game_version_is_detected_as_outdated(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict('os.environ', clear=True):
            root = Path(temp) / 'workspace'
            lib = root / 'library'
            (lib / 'models').mkdir(parents=True)
            (lib / 'models/a.glb').write_bytes(b'glTF')
            v2_old = {
                'schema': 'nahidagia-library/2',
                'gameVersion': '7.1',
                'assets': [{'id': 1, 'internalName': 'a', 'name': 'A', 'category': '建筑', 'file': 'models/a.glb'}],
            }
            (lib / 'catalog.json').write_text(json.dumps(v2_old), 'utf-8')
            app = App(root)
            self.assertEqual(app.model_pack.status()['phase'], 'outdated')
