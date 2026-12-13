import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import launch
from package_full import verify_source
from package_source import SCENE_FILES, TOOL


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1]/'.runtime/tests'
        scratch.mkdir(parents=True,exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_full_package_checks_scene_modules_and_rejects_workspace_scratch(self):
        files = {name:b'fixture' for name in SCENE_FILES}
        def archive():
            path = self.work/'source.zip'
            with zipfile.ZipFile(path,'w') as z:
                manifest = []
                for name,body in files.items():
                    z.writestr(TOOL+'/'+name,body)
                    manifest.append(dict(path=name,bytes=len(body),sha256=hashlib.sha256(body).hexdigest()))
                z.writestr(TOOL+'/SOURCE_MANIFEST.json',json.dumps(manifest))
            return path
        self.assertIn(TOOL+'/core/gia_import.py',verify_source(archive()))
        files['web/.runtime/draft.js'] = b'local'
        with self.assertRaisesRegex(ValueError,'Unexpected'):
            verify_source(archive())
        del files['web/.runtime/draft.js'], files['core/gia_import.py']
        with self.assertRaisesRegex(ValueError,'lacks'):
            verify_source(archive())

    def test_launcher_checks_workspace_record_before_reuse(self):
        record = self.work/'.runtime/server.json'
        record.parent.mkdir()
        with patch.object(launch,'DATA_DIR',self.work), patch.object(launch,'request') as request:
            record.write_text(json.dumps({'url':'invalid','pid':10}))
            self.assertIsNone(launch.existing())
            request.assert_not_called()
            url = 'http://127.0.0.1:8788'
            record.write_text(json.dumps({'url':url+'/','pid':10}))
            request.return_value = dict(tool=TOOL,root=str(self.work),pid=11)
            self.assertIsNone(launch.existing())
            request.return_value['pid'] = 10
            self.assertEqual(launch.existing(),url)
