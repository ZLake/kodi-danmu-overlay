"""Explicit maintenance only. Never invoked by the service or by playback."""
import hashlib
import json
import re
import os
import pathlib
import sys
import tempfile
from xml.etree.ElementTree import ParseError
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "resources", "lib"))
from skin_patch import patch, MARKER
from skin_patch_legacy import patch as legacy_patch

ID = "service.danmu.overlay"
SKIN = "skin.arctic.zephyr.mod"
TARGET = "1080i/Includes_OSD.xml"
REVISION = "balanced-2"
LEGACY_REVISION = "split-1"
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_SKIN_BYTES = 4*1024*1024
MAX_MANIFEST_BYTES = 4096


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = pathlib.Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_bounded(path,limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>limit:
        raise ValueError("unverified rollback file")
    with path.open("rb") as f:
        data=f.read(limit+1)
    if len(data)>limit:
        raise ValueError("unverified rollback file")
    return data


def manifest_path(backup_dir, patched):
    return backup_dir/("Patch-"+digest(patched)+".json")


def make_manifest(original,patched,revision):
    return {"schema":1,"skin":SKIN,"target":TARGET,"patch_revision":revision,
            "original_sha256":digest(original),"patched_sha256":digest(patched)}


def save_manifest(backup_dir,original,patched,revision):
    path=manifest_path(backup_dir,patched)
    wanted=make_manifest(original,patched,revision)
    if path.exists() or path.is_symlink():
        actual=json.loads(read_bounded(path,MAX_MANIFEST_BYTES))
        if actual!=wanted:
            raise ValueError("rollback manifest conflict")
        return
    raw=(json.dumps(wanted,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")
    # Publish a complete manifest atomically; the name is content-derived.
    # If writing the skin fails later, its actual hash cannot match the manifest.
    with tempfile.NamedTemporaryFile(dir=backup_dir,delete=False) as f:
        temp=pathlib.Path(f.name)
        f.write(raw); f.flush(); os.fsync(f.fileno())
    try:
        # create without replacing an existing record (concurrent maintenance).
        try:
            os.link(temp,path)
        except (AttributeError,OSError):
            # Android emulated filesystems may not support hard links.
            # Exclusive create preserves non-overwrite semantics; incomplete
            # records fail closed and can be repaired only from exact data.
            with path.open("xb") as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
    finally:
        temp.unlink(missing_ok=True)


def rollback_source(backup_dir,patched,defaults):
    """Return exact backed-up bytes and version. Never trust a marker alone."""
    if MARKER.encode() not in patched:
        raise ValueError("cannot uniquely verify exact rollback source")
    manifest=manifest_path(backup_dir,patched)
    if manifest.exists() or manifest.is_symlink():
        try:
            record=json.loads(read_bounded(manifest,MAX_MANIFEST_BYTES))
            if (not isinstance(record,dict) or record.get("schema")!=1
                    or record.get("skin")!=SKIN or record.get("target")!=TARGET
                    or record.get("patched_sha256")!=digest(patched)
                    or not isinstance(record.get("original_sha256"),str)
                    or not SHA.fullmatch(record["original_sha256"])
                    or not isinstance(record.get("patch_revision"),str)
                    or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}",record["patch_revision"])):
                raise ValueError("invalid rollback manifest")
            raw=read_bounded(backup_dir/("Includes_OSD-"+record["original_sha256"]+".xml"),MAX_SKIN_BYTES)
            if digest(raw)!=record["original_sha256"] or MARKER.encode() in raw:
                raise ValueError("invalid rollback backup")
            return raw,record["patch_revision"]
        except (ValueError,OSError,UnicodeError,RecursionError):
            raise ValueError("cannot verify exact rollback manifest or original") from None
    # Pre-manifest previews: compare exact output of known unchanged algorithms.
    # This is strictly compatibility verification, never a legacy write.
    matches=[]
    for candidate in backup_dir.glob("Includes_OSD-*.xml"):
        try:
            raw=read_bounded(candidate,MAX_SKIN_BYTES)
            if candidate.name!="Includes_OSD-"+digest(raw)+".xml" or MARKER.encode() in raw:
                continue
            for fn,rev in ((patch,REVISION),(legacy_patch,LEGACY_REVISION)):
                try:
                    if fn(raw.decode("utf-8"),defaults).encode("utf-8")==patched:
                        matches.append((raw,rev))
                except (ValueError,UnicodeError,ParseError):
                    pass
        except (ValueError,OSError,UnicodeError):
            continue
    if len(matches)!=1:
        raise ValueError("cannot uniquely verify exact rollback source")
    return matches[0]


def run():
    if xbmc.Player().isPlayingVideo():
        raise ValueError("stop video before maintenance")
    restoring = len(sys.argv)>1 and sys.argv[1]=="restore"
    if not restoring:
        if xbmc.getSkinDir() != SKIN:
            raise ValueError("unsupported active skin")
        if xbmc.getCondVisibility("Skin.HasSetting(osd.usethemeNewOSDSide)"):
            raise ValueError("side OSD requires a separate layout review")
    root = pathlib.Path(xbmcvfs.translatePath("special://home/addons/"+SKIN+"/1080i/"))
    source = root/"Includes_OSD.xml"
    if source.is_symlink():
        raise ValueError("unverified skin path")
    original = read_bounded(source,MAX_SKIN_BYTES)
    if b"\r\n" in original:
        raise ValueError("unreviewed line endings")
    old = original.decode("utf-8")
    profile = pathlib.Path(xbmcvfs.translatePath(xbmcaddon.Addon(ID).getAddonInfo("profile")))
    backup_dir = profile/"skin-backup"
    if backup_dir.is_symlink():
        raise ValueError("unverified rollback directory")
    # Recorded manifests are version-independent, even if Defaults.xml has changed.
    # A legacy pre-manifest backup still requires the exact current layout contract.
    manifest=manifest_path(backup_dir,original)
    if restoring or MARKER in old:
        defaults="" if manifest.exists() or manifest.is_symlink() else read_bounded(root/"Defaults.xml",MAX_SKIN_BYTES).decode("utf-8")
        try:
            raw,revision=rollback_source(backup_dir,original,defaults)
        except ValueError as e:
            if not restoring:
                raise ValueError("existing patch has no uniquely verified original") from None
            raise
        if not restoring:
            if revision!=REVISION:
                raise ValueError("restore legacy OSD patch before applying current layout")
            save_manifest(backup_dir,raw,original,revision)
            return "already_applied"
        if source.read_bytes()!=original:
            raise ValueError("skin modified concurrently")
        if xbmc.Player().isPlayingVideo():
            raise ValueError("stop video before maintenance")
        atomic_write(source,raw)
        if source.read_bytes()!=raw:
            raise ValueError("failed to verify restoration")
        xbmc.log("[danmu-overlay] original OSD restored; reload skin manually",xbmc.LOGINFO)
        return "restored"
    defaults=read_bounded(root/"Defaults.xml",MAX_SKIN_BYTES).decode("utf-8")
    new=patch(old,defaults).encode("utf-8")
    if new==original:
        raise ValueError("unexpected unchanged skin")
    backup_dir.mkdir(parents=True,exist_ok=True)
    backup=backup_dir/("Includes_OSD-"+digest(original)+".xml")
    if backup.exists() or backup.is_symlink():
        if read_bounded(backup,MAX_SKIN_BYTES)!=original:
            raise ValueError("backup mismatch")
    else:
        with backup.open("xb") as f:
            f.write(original); f.flush(); os.fsync(f.fileno())
    save_manifest(backup_dir,original,new,REVISION)
    if source.read_bytes()!=original:
        raise ValueError("skin modified concurrently")
    if xbmc.Player().isPlayingVideo():
        raise ValueError("stop video before maintenance")
    atomic_write(source,new)
    if source.read_bytes()!=new:
        # An atomic replacement followed by different bytes indicates that
        # another writer may have updated the skin. Never overwrite that work.
        raise ValueError("skin write did not verify; preserve current file and backup")
    xbmc.log("[danmu-overlay] OSD patch verified; reload skin manually",xbmc.LOGINFO)
    return "applied"


if __name__=="__main__":
    try:
        result=run()
        addon=xbmcaddon.Addon(ID)
        key={"restored":32434,"already_applied":32435,"applied":32436}.get(result,32436)
        xbmcgui.Dialog().notification(addon.getLocalizedString(32400),addon.getLocalizedString(key))
    except (ValueError,OSError,UnicodeError,ParseError) as e:
        # Filesystem errors may contain a private path; log only a safe class.
        message=str(e) if isinstance(e,ValueError) and not isinstance(e,UnicodeError) else type(e).__name__
        xbmc.log("[danmu-overlay] OSD patch refused: "+message[:120],xbmc.LOGWARNING)
        addon=xbmcaddon.Addon(ID)
        xbmcgui.Dialog().notification(addon.getLocalizedString(32400),addon.getLocalizedString(32437))
