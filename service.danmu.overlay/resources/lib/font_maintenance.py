"""Explicit, fail-closed optional emoji font maintenance. No Kodi/network I/O.

The caller chooses the reviewed skin, refuses active video and passes an
allowlisted font hash. Runtime never calls this module.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
from skin_fonts import add_emoji_aliases, emoji_profile, EMOJI_FILE, MAX_FONT_BYTES, MAX_XML_BYTES
MAX_RECORD_BYTES = 4096


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_bounded(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError('invalid maintenance input')
    with path.open('rb') as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('maintenance input exceeds bound')
    return raw


def _flush_write(handle, raw):
    handle.write(raw)
    handle.flush()
    os.fsync(handle.fileno())


def _owned_exclusive_write(path, raw):
    """FUSE fallback where atomic no-clobber hard links are unavailable."""
    identity = None
    try:
        with path.open('xb') as handle:
            st = os.fstat(handle.fileno())
            identity = (st.st_dev, st.st_ino)
            _flush_write(handle, raw)
    except BaseException:
        # Remove only this operation's incomplete file, never a preexisting
        # or concurrently substituted file. Skin XML has not been changed.
        if identity is not None:
            try:
                st = path.lstat()
                if (st.st_dev, st.st_ino) == identity and not path.is_symlink():
                    path.unlink()
            except OSError:
                pass
        raise


def put_new(path, raw, limit):
    """Verify, then publish without clobbering an unrelated font or backup."""
    if len(raw) > limit:
        raise ValueError('maintenance file exceeds bound')
    if path.exists() or path.is_symlink():
        if read_bounded(path, limit) != raw:
            raise ValueError('existing maintenance file differs')
        return
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            _flush_write(handle, raw)
        if read_bounded(temp, limit) != raw:
            raise ValueError('maintenance file failed verification')
        try:
            os.link(temp, path)  # same-directory, atomic and no-clobber
        except OSError as exc:
            if exc.errno == errno.EEXIST:
                if read_bounded(path, limit) != raw:
                    raise ValueError('existing maintenance file differs')
            elif exc.errno in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOTSUP,
                              errno.ENOSYS, errno.EXDEV):
                # Android emulated storage may reject hard links. Exclusive
                # create still refuses collisions and cleans failed writes.
                try:
                    _owned_exclusive_write(path, raw)
                except FileExistsError:
                    if read_bounded(path, limit) != raw:
                        raise ValueError('existing maintenance file differs')
            else:
                raise
        if read_bounded(path, limit) != raw:
            raise ValueError('maintenance file failed verification')
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def replace_checked(source, old, new, idle):
    if not idle() or read_bounded(source, MAX_XML_BYTES) != old:
        raise ValueError('skin changed or video active')
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=source.parent, delete=False) as handle:
            temp = Path(handle.name)
            _flush_write(handle, new)
        os.chmod(temp, source.stat().st_mode & 0o777)
        if not idle() or read_bounded(source, MAX_XML_BYTES) != old:
            raise ValueError('skin changed or video active')
        os.replace(temp, source)
        if read_bounded(source, MAX_XML_BYTES) != new:
            raise ValueError('skin write failed verification')
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def verify_paths(source, font_dir, backup):
    if source.name != 'Font.xml' or source.parent.name != '1080i':
        raise ValueError('unreviewed skin font layout')
    if source.parent.parent != font_dir.parent or font_dir.name != 'fonts':
        raise ValueError('invalid skin font directory')
    for path in (source.parent.parent, source.parent, font_dir, backup):
        if path.is_symlink():
            raise ValueError('unsafe maintenance directory')
    if not source.parent.is_dir() or not font_dir.is_dir():
        raise ValueError('skin font directory missing')


def record_paths(backup, patched):
    return backup / ('FontPatch-' + digest(patched) + '.json')


def verified_original(backup, patched, expected):
    record = json.loads(read_bounded(record_paths(backup, patched), MAX_RECORD_BYTES))
    if (not isinstance(record, dict) or set(record) != {'schema','original','patched','font'}
            or record['schema'] != 1 or record['patched'] != digest(patched)
            or record['font'] != expected or not isinstance(record['original'],str)
            or len(record['original']) != 64 or any(c not in '0123456789abcdef' for c in record['original'])):
        raise ValueError('invalid font rollback manifest')
    raw = read_bounded(backup / ('Font-' + record['original'] + '.xml'), MAX_XML_BYTES)
    if digest(raw) != record['original'] or add_emoji_aliases(raw.decode('utf-8')).encode('utf-8') != patched:
        raise ValueError('unverified original font XML')
    return raw


def install(source, font_dir, backup, font, expected, idle):
    verify_paths(source, font_dir, backup)
    if not idle() or len(font) > MAX_FONT_BYTES or digest(font) != expected:
        raise ValueError('invalid or unverified font; stop video before maintenance')
    raw = read_bounded(source, MAX_XML_BYTES)
    target = font_dir / EMOJI_FILE
    if emoji_profile(raw):
        verified_original(backup, raw, expected)
        if read_bounded(target, MAX_FONT_BYTES) != font:
            raise ValueError('existing font does not match')
        return 'already_installed'
    new = add_emoji_aliases(raw.decode('utf-8')).encode('utf-8')
    if len(new) > MAX_XML_BYTES or not idle():
        raise ValueError('invalid skin or video active')
    backup.mkdir(parents=True, exist_ok=True)
    put_new(backup / ('Font-' + digest(raw) + '.xml'), raw, MAX_XML_BYTES)
    record = {'schema':1,'original':digest(raw),'patched':digest(new),'font':expected}
    put_new(record_paths(backup,new), (json.dumps(record,sort_keys=True)+'\n').encode('utf-8'), MAX_RECORD_BYTES)
    put_new(target, font, MAX_FONT_BYTES)
    replace_checked(source,raw,new,idle)
    return 'installed'


def restore(source, font_dir, backup, expected, idle):
    verify_paths(source,font_dir,backup)
    if not idle():
        raise ValueError('stop video before maintenance')
    patched=read_bounded(source,MAX_XML_BYTES)
    if not emoji_profile(patched):
        raise ValueError('no verified font patch to restore')
    raw=verified_original(backup,patched,expected)
    replace_checked(source,patched,raw,idle)
    # Leave the named file inert; never delete a user's file, and rollback
    # remains possible even if another resource still references it.
    return 'restored'
