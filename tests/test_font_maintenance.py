import pathlib,sys,tempfile,unittest,errno
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'service.danmu.overlay/resources/lib'))
from font_maintenance import install, restore, digest, put_new, replace_checked
from skin_fonts import EMOJI_FILE,emoji_profile
from test_emoji_fonts import BASE

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=pathlib.Path(self.temp.name)
        self.skin=root/'skin';self.fonts=self.skin/'fonts';self.fonts.mkdir(parents=True)
        self.source=self.skin/'1080i'/'Font.xml';self.source.parent.mkdir();self.original=BASE.encode();self.source.write_bytes(self.original)
        self.backup=root/'backups';self.font=b'fixture-only';self.expected=digest(self.font);self.idle=lambda:True
    def tearDown(self):self.temp.cleanup()
    def test_exact_restore_no_overwrite(self):
        self.assertEqual(install(self.source,self.fonts,self.backup,self.font,self.expected,self.idle),'installed')
        self.assertTrue(emoji_profile(self.source.read_bytes()))
        self.assertEqual(install(self.source,self.fonts,self.backup,self.font,self.expected,self.idle),'already_installed')
        self.assertEqual(restore(self.source,self.fonts,self.backup,self.expected,self.idle),'restored')
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertEqual((self.fonts/EMOJI_FILE).read_bytes(),self.font)
    def test_invalid_hash_playing_and_conflict_fail_closed(self):
        for font,idle in ((b'wrong',self.idle),(self.font,lambda:False)):
            with self.assertRaises(ValueError):install(self.source,self.fonts,self.backup,font,self.expected,idle)
            self.assertEqual(self.source.read_bytes(),self.original)
        (self.fonts/EMOJI_FILE).write_bytes(b'user file')
        with self.assertRaises(ValueError):install(self.source,self.fonts,self.backup,self.font,self.expected,self.idle)
        self.assertEqual((self.fonts/EMOJI_FILE).read_bytes(),b'user file')
        self.assertEqual(self.source.read_bytes(),self.original)
    def test_skin_updated_refuse_stale_rollback(self):
        install(self.source,self.fonts,self.backup,self.font,self.expected,self.idle)
        changed=self.source.read_bytes()+b'\n<!--updated skin-->'
        self.source.write_bytes(changed)
        with self.assertRaises((ValueError,OSError)):restore(self.source,self.fonts,self.backup,self.expected,self.idle)
        self.assertEqual(self.source.read_bytes(),changed)
    def test_corrupt_manifest(self):
        install(self.source,self.fonts,self.backup,self.font,self.expected,self.idle)
        patched=self.source.read_bytes()
        next(self.backup.glob('*.json')).write_text('{bad')
        with self.assertRaises(ValueError):restore(self.source,self.fonts,self.backup,self.expected,self.idle)
        self.assertEqual(self.source.read_bytes(),patched)


    def test_no_link_fallback_and_partial_write_cleanup(self):
        import font_maintenance as mod
        path = self.fonts / EMOJI_FILE
        with patch.object(mod.os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'no links')):
            put_new(path, self.font, 1024)
            self.assertEqual(path.read_bytes(), self.font)
            self.assertEqual(set(self.fonts.iterdir()), {path})
            path.unlink()
            real = mod._flush_write
            counter = [0]
            def fail_second_write(handle, raw):
                counter[0] += 1
                if counter[0] == 2:
                    handle.write(raw[:3])
                    raise OSError(errno.ENOSPC, 'disk full')
                return real(handle, raw)
            with patch.object(mod, '_flush_write', side_effect=fail_second_write):
                with self.assertRaises(OSError):
                    put_new(path, self.font, 1024)
            self.assertFalse(path.exists())
            self.assertFalse(list(self.fonts.iterdir()))

    def test_atomic_temp_cleanup_on_write_failure(self):
        import font_maintenance as mod
        def fail(handle, raw):
            handle.write(raw[:3])
            raise OSError(errno.ENOSPC, 'disk full')
        with patch.object(mod, '_flush_write', side_effect=fail):
            with self.assertRaises(OSError):
                replace_checked(self.source, self.original, b'test', self.idle)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), self.original)


    def test_pending_marked_before_maintenance_and_preserved_on_failure(self):
        import importlib.util
        from types import SimpleNamespace
        from skin_fonts import FONT_RELOAD_PENDING
        props={}
        window=SimpleNamespace(getProperty=lambda key:props.get(key,''),
                               setProperty=lambda key,value:props.__setitem__(key,value),
                               clearProperty=lambda key:props.pop(key,None))
        with patch.dict(sys.modules,dict(xbmc=SimpleNamespace(), xbmcaddon=SimpleNamespace(),
                        xbmcgui=SimpleNamespace(Window=lambda _:window), xbmcvfs=SimpleNamespace())):
            spec=importlib.util.spec_from_file_location('font_ui_under_test',ROOT/'service.danmu.overlay/install_emoji_font.py')
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        def assert_pending(result):
            self.assertEqual(props[FONT_RELOAD_PENDING],'1')
            if result=='failure':
                raise OSError('simulated failure')
            return result
        self.assertEqual(mod._maintenance_pending(lambda:assert_pending('already_installed')),'already_installed')
        self.assertNotIn(FONT_RELOAD_PENDING,props)
        with self.assertRaises(OSError):
            mod._maintenance_pending(lambda:assert_pending('failure'))
        self.assertEqual(props[FONT_RELOAD_PENDING],'1')
        self.assertEqual(mod._maintenance_pending(lambda:assert_pending('already_installed')),'already_installed')
        self.assertEqual(props[FONT_RELOAD_PENDING],'1')
