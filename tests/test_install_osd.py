"""Exercise actual maintenance entry point against an isolated mocked Kodi filesystem."""
import importlib.util
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"service.danmu.overlay"
FIX=ROOT/"tests/fixtures"


class InstallOSDTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.skin=self.root/"skin"
        self.skin.mkdir()
        self.profile=self.root/"profile"
        self.original=(FIX/"skin_contract.xml").read_bytes()
        self.source=self.skin/"Includes_OSD.xml"
        self.source.write_bytes(self.original)
        (self.skin/"Defaults.xml").write_bytes((FIX/"skin_defaults.xml").read_bytes())
        self.playing=False
        self.side=False
        self.skinid="skin.arctic.zephyr.mod"
        self.messages=[]
        xbmc=SimpleNamespace(Player=lambda:SimpleNamespace(isPlayingVideo=lambda:self.playing),
                             getSkinDir=lambda:self.skinid,
                             getCondVisibility=lambda _:self.side,LOGINFO=1,LOGWARNING=2,
                             log=lambda msg,level:self.messages.append(msg))
        xbmcaddon=SimpleNamespace(Addon=lambda _:SimpleNamespace(getAddonInfo=lambda key:str(self.profile)))
        xbmcvfs=SimpleNamespace(translatePath=lambda s:str(self.profile if "profile" in s else self.skin))
        xbmcgui=SimpleNamespace()
        with patch.dict(sys.modules,dict(xbmc=xbmc,xbmcaddon=xbmcaddon,xbmcvfs=xbmcvfs,xbmcgui=xbmcgui)):
            spec=importlib.util.spec_from_file_location("install_osd_test_target",BASE/"install_osd.py")
            self.module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)

    def run_tool(self,*args):
        with patch.object(sys,"argv",["install_osd.py",*args]):
            return self.module.run()

    def test_install_is_exact_backup_and_idempotent_then_restore(self):
        self.run_tool()
        patched=self.source.read_bytes()
        self.assertNotEqual(self.original,patched)
        self.assertIn(b"Danmu quick settings",patched)
        digest=hashlib.sha256(self.original).hexdigest()
        backups=list((self.profile/"skin-backup").glob("Includes_OSD-*.xml"))
        self.assertEqual(len(backups),1)
        self.assertEqual(backups[0].name,"Includes_OSD-"+digest+".xml")
        self.assertEqual(backups[0].read_bytes(),self.original)
        self.run_tool()
        self.assertEqual(self.source.read_bytes(),patched)
        self.assertEqual(len(list((self.profile/"skin-backup").glob("Includes_OSD-*.xml"))),1)
        self.assertEqual(len(list((self.profile/"skin-backup").glob("Patch-*.json"))),1)
        self.run_tool("restore")
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertEqual(backups[0].read_bytes(),self.original)

    def test_no_change_while_playing_or_unsupported_skin(self):
        self.playing=True
        with self.assertRaisesRegex(ValueError,"stop video"):
            self.run_tool()
        self.playing=False
        self.skinid="skin.other"
        with self.assertRaisesRegex(ValueError,"unsupported"):
            self.run_tool()
        self.skinid="skin.arctic.zephyr.mod"
        self.side=True
        with self.assertRaisesRegex(ValueError,"side OSD"):
            self.run_tool()
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertFalse(self.profile.exists())

    def test_no_restore_of_new_external_changes(self):
        self.run_tool()
        edited=self.source.read_bytes()+b"\n<!-- external edit -->\n"
        self.source.write_bytes(edited)
        with self.assertRaisesRegex(ValueError,"rollback"):
            self.run_tool("restore")
        self.assertEqual(self.source.read_bytes(),edited)

    def test_corrupt_backup_refused(self):
        self.run_tool()
        patched=self.source.read_bytes()
        next((self.profile/"skin-backup").glob("Includes_OSD-*.xml")).write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError,"rollback"):
            self.run_tool("restore")
        self.assertEqual(self.source.read_bytes(),patched)

    def test_restore_after_skin_or_layout_switch(self):
        self.assertEqual(self.run_tool(),"applied")
        self.skinid="skin.other"
        self.side=True
        self.assertEqual(self.run_tool("restore"),"restored")
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_idempotent_apply_requires_valid_backup(self):
        self.run_tool()
        patched=self.source.read_bytes()
        next((self.profile/"skin-backup").glob("Includes_OSD-*.xml")).unlink()
        with self.assertRaisesRegex(ValueError,"verified original"):
            self.run_tool()
        self.assertEqual(self.source.read_bytes(),patched)

    def test_exact_legacy_patch_restore_and_reapply(self):
        from skin_patch_legacy import patch as old_patch
        raw=self.original
        defaults=(self.skin/"Defaults.xml").read_text()
        self.source.write_bytes(old_patch(raw.decode(),defaults).encode())
        backup_dir=self.profile/"skin-backup";backup_dir.mkdir(parents=True)
        (backup_dir/("Includes_OSD-"+hashlib.sha256(raw).hexdigest()+".xml")).write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"restore legacy"):
            self.run_tool()
        self.assertEqual(self.run_tool("restore"),"restored")
        self.assertEqual(self.source.read_bytes(),raw)
        self.assertEqual(self.run_tool(),"applied")
        self.assertEqual(len(list(backup_dir.glob("Patch-*.json"))),1)

    def test_manifest_restore_does_not_depend_on_current_algorithm_or_defaults(self):
        self.run_tool()
        (self.skin/"Defaults.xml").write_text("<includes/>")
        with patch.object(self.module,"patch",side_effect=ValueError("new algorithm")):
            self.assertEqual(self.run_tool("restore"),"restored")
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_corrupt_manifest_refused_not_fallback_overwrite(self):
        self.run_tool()
        patched=self.source.read_bytes()
        next((self.profile/"skin-backup").glob("Patch-*.json")).write_text('{"schema":1}')
        with self.assertRaisesRegex(ValueError,"rollback"):
            self.run_tool("restore")
        self.assertEqual(self.source.read_bytes(),patched)

    def test_pre_manifest_current_patch_migrates_exactly(self):
        self.run_tool()
        next((self.profile/"skin-backup").glob("Patch-*.json")).unlink()
        self.assertEqual(self.run_tool(),"already_applied")
        self.assertEqual(len(list((self.profile/"skin-backup").glob("Patch-*.json"))),1)

    def test_concurrent_external_write_after_atomic_apply_not_overwritten(self):
        original_write=self.module.atomic_write
        external=b"<includes><!-- changed by another writer --></includes>"
        def race(path,data):
            original_write(path,data)
            path.write_bytes(external)
        with patch.object(self.module,"atomic_write",side_effect=race):
            with self.assertRaisesRegex(ValueError,"preserve current"):
                self.run_tool()
        self.assertEqual(self.source.read_bytes(),external)
        self.assertEqual(next((self.profile/"skin-backup").glob("Includes_OSD-*.xml")).read_bytes(),self.original)

    def test_exact_legacy_restore_ignores_unrelated_malformed_hashed_xml(self):
        self.run_tool()
        backup_dir=self.profile/"skin-backup"
        next(backup_dir.glob("Patch-*.json")).unlink()
        bad=b"not valid XML"
        (backup_dir/("Includes_OSD-"+hashlib.sha256(bad).hexdigest()+".xml")).write_bytes(bad)
        self.assertEqual(self.run_tool("restore"),"restored")
        self.assertEqual(self.source.read_bytes(),self.original)
