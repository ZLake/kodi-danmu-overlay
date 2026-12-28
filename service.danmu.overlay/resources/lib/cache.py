"""Private, size-bounded, atomic JSON cache. No Kodi imports.

One process cache, a lock shared by its workers, only hashed owned filenames.
Cache data is an optimization, not authoritative; corrupt/stale data is a miss.
"""
from hashlib import sha256
from pathlib import Path
import json
import math
import os
import re
import tempfile
import threading
import time
from client import validate_json_shape,DanmuError,Cancelled

OWNED = re.compile(r"^dm_[a-f0-9]{64}\.json$")
MAX_ENTRY = 8 * 1024 * 1024


class DiskCache:
    def __init__(self, root, max_bytes=64*1024*1024, max_entries=80, clock=time.time):
        if max_bytes < 1024 or max_entries < 1:
            raise ValueError("invalid cache bounds")
        self.root = Path(root)
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.clock = clock
        self.lock = threading.Lock()
        self._sequence = 0
        self._recent = {}

    def _touch(self, path):
        # In-memory sequence disambiguates filesystem timestamp ties. The
        # persisted mtime is a best-effort ordering across restarts.
        self._sequence += 1
        self._recent[path.name] = self._sequence
        try:
            os.utime(path, None)
        except OSError:
            pass

    @staticmethod
    def key(*parts):
        # Structured encoding prevents delimiter collisions; SHA256 hides token
        # and media identity from cache file names.
        return sha256(json.dumps(parts, ensure_ascii=False, separators=(",",":"),
                                 sort_keys=True).encode()).hexdigest()

    def _path(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError("invalid cache key")
        return self.root / ("dm_" + key + ".json")

    def get(self, key, cancel=None, deadline=None):
        path = self._path(key)
        with self.lock:
            try:
                if not path.is_file() or path.is_symlink():
                    return None
                if path.stat().st_size > min(MAX_ENTRY,self.max_bytes):
                    return None
                with path.open("rb") as fh:
                    raw=fh.read(min(MAX_ENTRY,self.max_bytes)+1)
                if len(raw) > min(MAX_ENTRY,self.max_bytes):
                    return None
                validate_json_shape(raw,cancel if cancel is not None else threading.Event(),
                                    deadline if deadline is not None else time.monotonic()+2)
                obj=json.loads(raw)
                if not isinstance(obj,dict) or obj.get("schema")!=1:
                    return None
                expires=obj.get("expires")
                if not isinstance(expires,(int,float)) or not math.isfinite(expires) or not (expires>self.clock()):
                    path.unlink(missing_ok=True)
                    self._recent.pop(path.name,None)
                    return None
                # Touch for LRU, not TTL; avoid rewriting contents.
                self._touch(path)
                return obj.get("value")
            except Cancelled:
                raise
            except (DanmuError,OSError,ValueError,RecursionError):
                return None

    def put(self, key, value, ttl):
        if not 0 < ttl <= 60*60*24*30:
            raise ValueError("invalid TTL")
        target=self._path(key)
        try:
            raw=json.dumps({"schema":1,"expires":self.clock()+ttl,"value":value},
                           ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
        except (ValueError,TypeError,RecursionError):
            return False
        if len(raw)>min(MAX_ENTRY,self.max_bytes):
            return False
        with self.lock:
            tmp=None
            try:
                self.root.mkdir(parents=True,exist_ok=True)
                fd,name=tempfile.mkstemp(prefix=".dm-tmp-",dir=self.root)
                tmp=Path(name)
                with os.fdopen(fd,"wb") as f:
                    f.write(raw)
                    f.flush()
                os.replace(tmp,target)
                self._touch(target)
                self._evict()
                return target.exists()
            except OSError:
                return False
            finally:
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass

    def _evict(self):
        # Only manage own cache files, never external/user files.
        entries=[]
        for p in self.root.iterdir():
            if not OWNED.fullmatch(p.name) or not p.is_file() or p.is_symlink():
                continue
            try:
                st=p.stat()
                entries.append((self._recent.get(p.name,0),st.st_mtime_ns,st.st_size,p))
            except OSError:
                pass
        entries.sort(reverse=True)
        count=0
        size=0
        for _,_,n,p in entries:
            if count < self.max_entries and size+n <= self.max_bytes:
                count+=1
                size+=n
            else:
                try:
                    p.unlink()
                    self._recent.pop(p.name,None)
                except OSError:
                    pass
