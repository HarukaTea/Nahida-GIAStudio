import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from core.updater import AppUpdater, is_newer, pick_release_asset


def make_update_zip(valid=True, traversal=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        if traversal:
            zf.writestr('../evil.txt', b'nope')
        elif valid:
            zf.writestr('net11.0-windows/NahidaGIAStudio.exe', b'MZ-fake-exe')
            zf.writestr('net11.0-windows/bin/server.py', b'# server')
        else:
            zf.writestr('readme.txt', b'no app binary')
    return buf.getvalue()


class UpdaterTests(unittest.TestCase):
    def test_version_comparison_date_and_semver(self):
        self.assertTrue(is_newer('v261221', 'v261220+c35967'))
        self.assertTrue(is_newer('v261221+abcdef', 'v261220+c35967'))
        self.assertFalse(is_newer('v261220+ffffff', 'v261220+c35967'))
        self.assertFalse(is_newer('v261219', 'v261220+c35967'))
        self.assertTrue(is_newer('v0.4.1', 'v0.4.0'))
        self.assertTrue(is_newer('v0.4.0', 'v0.4.0-beta.1'))
        self.assertFalse(is_newer('v0.4.0-beta.1', 'v0.4.0'))
        self.assertTrue(is_newer('v261220', 'dev'))

    def test_pick_release_asset_prefers_desktop_zip(self):
        assets = [
            {'name': 'NahidaGIAStudio-7.3.0-261220.tar.xz', 'browser_download_url': 'https://example/models.tar.xz', 'size': 600},
            {'name': 'NahidaGIAStudio-source.zip', 'browser_download_url': 'https://example/source.zip', 'size': 200},
            {'name': 'net11.0-windows.zip', 'browser_download_url': 'https://example/net11.0-windows.zip', 'size': 100},
        ]
        picked = pick_release_asset(assets)
        self.assertIsNotNone(picked)
        self.assertEqual(picked['name'], 'net11.0-windows.zip')

    def test_check_respects_ignore_version_and_preview_channel(self):
        releases = [
            {
                'tag_name': 'v261222-beta.1',
                'name': 'Preview 261222',
                'prerelease': True,
                'draft': False,
                'published_at': '2026-12-22T00:00:00Z',
                'body': 'preview notes',
                'html_url': 'https://github.com/HarukaTea/Nahida-GIAStudio/releases/tag/v261222-beta.1',
                'assets': [{'name': 'net11.0-windows.zip', 'browser_download_url': 'https://example/pre.zip', 'size': 123}],
            },
            {
                'tag_name': 'v261221',
                'name': 'Release 261221',
                'prerelease': False,
                'draft': False,
                'published_at': '2026-12-21T00:00:00Z',
                'body': 'stable notes',
                'html_url': 'https://github.com/HarukaTea/Nahida-GIAStudio/releases/tag/v261221',
                'assets': [{'name': 'net11.0-windows.zip', 'browser_download_url': 'https://example/stable.zip', 'size': 456}],
            },
        ]

        def fake_fetch(url):
            if url.endswith('/releases/latest'):
                return releases[1]
            return releases

        with tempfile.TemporaryDirectory() as tmp:
            updater = AppUpdater(Path(tmp), current_version='v261220+c35967')
            with patch.object(updater, '_fetch_json', side_effect=fake_fetch):
                st = updater.check(force=False)
                self.assertEqual(st['phase'], 'available')
                self.assertEqual(st['release']['version'], 'v261221')
                self.assertFalse(st['ignored'])

                updater.update_settings({'ignoreVersion': 'v261221'})
                st_ignored = updater.check(force=False)
                self.assertTrue(st_ignored['ignored'])

                st_forced = updater.check(force=True)
                self.assertFalse(st_forced['ignored'])

                updater.update_settings({'enablePreview': True})
                st_pre = updater.check(force=True)
                self.assertEqual(st_pre['release']['version'], 'v261222-beta.1')
                self.assertTrue(st_pre['release']['isPrerelease'])

            # Settings persisted to disk
            reloaded = AppUpdater(Path(tmp), current_version='v261220+c35967')
            self.assertTrue(reloaded.settings['enablePreview'])
            self.assertEqual(reloaded.settings['ignoreVersion'], 'v261221')

    def test_download_verify_and_stage_extraction(self):
        payload = make_update_zip(valid=True)
        digest = hashlib.sha256(payload).hexdigest()

        class FakeResp(io.BytesIO):
            def __init__(self, content, status=200):
                super().__init__(content)
                self.status = status
                self.headers = {'Content-Length': str(len(content))}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            updater = AppUpdater(root, current_version='v261220+c35967')
            updater.release = {
                'version': 'v261221',
                'name': 'v261221',
                'isPrerelease': False,
                'publishedAt': '2026-12-21T00:00:00Z',
                'releaseNotes': 'ok',
                'htmlUrl': 'https://example/release',
                'downloadUrl': 'https://example/net11.0-windows.zip',
                'assetName': 'net11.0-windows.zip',
                'assetSize': len(payload),
                'sha256': digest,
            }
            with patch('core.updater.urllib.request.urlopen', return_value=FakeResp(payload)):
                updater._download_worker(updater.release)
            st = updater.status()
            self.assertEqual(st['phase'], 'ready-to-install')
            staged = updater._extract_staged(Path(st['downloadedFile']))
            self.assertTrue((staged / 'NahidaGIAStudio.exe').is_file())
            self.assertTrue((staged / 'bin/server.py').is_file())

            # Traversal zip rejected
            bad_zip = root / 'bad.zip'
            bad_zip.write_bytes(make_update_zip(traversal=True))
            with self.assertRaisesRegex(ValueError, '非法路径'):
                updater._verify_zip(bad_zip)
