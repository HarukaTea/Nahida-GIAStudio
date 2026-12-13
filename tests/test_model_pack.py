import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import App


class ModelPackTests(unittest.TestCase):
    def test_interrupted_download_resumes_and_activates_library(self):
        row = dict(id=42, name='模型', group='建筑', internal_name='house', glb='assets/house.glb')
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:xz') as archive:
            for name, content in [('library/inventory.json', json.dumps([row]).encode()),
                                  ('library/assets/house.glb', b'glTF')]:
                item = tarfile.TarInfo(name)
                item.size = len(content)
                archive.addfile(item, io.BytesIO(content))
        data = buffer.getvalue()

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
            ]
            with patch('core.model_pack.SIZE', len(data)), patch('core.model_pack.DIGEST', hashlib.sha256(data).hexdigest()), \
                 patch('core.model_pack.urllib.request.urlopen', side_effect=replies) as fetch:
                pack.install()
                self.assertEqual(pack.status()['phase'], 'error')
                self.assertFalse((root / 'library/inventory.json').exists())
                pack.install()
                self.assertEqual(fetch.call_args.args[0].get_header('Range'), 'bytes=20-')
            self.assertEqual(pack.status()['phase'], 'ready')
            self.assertEqual(app.store.catalog.model_path('42').read_bytes(), b'glTF')
            self.assertFalse(pack.cache.exists())
            self.assertEqual(App(root).model_pack.status()['phase'], 'ready')
