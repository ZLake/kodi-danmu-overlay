"""Bounded dandanplay-compatible LogVar client.

Protocol adapted from kodi.Plugin.danmuapi (MIT; LICENSE).
HTTP work ONLY on backend workers; never on Kodi playback callbacks. This
module deliberately does not log URLs, response bodies, credentials or tokens.
"""
import http.client
import ipaddress
import json
import re
import ssl
import socket
import threading
import time
from urllib.parse import quote, urlencode, urlsplit
from hashlib import sha256

MAX_BYTES = 8 * 1024 * 1024
MAX_EPISODES = 256
MAX_RAW_COMMENTS = 40000
MAX_JSON_CONTAINERS = 80000
MAX_JSON_SEPARATORS = 480000
MAX_JSON_DEPTH = 32
_JSON_STRUCTURAL = re.compile(rb'["\\{}\[\],:]')


class DanmuError(Exception):
    pass


class Cancelled(DanmuError):
    pass


def checkpoint(cancel, deadline):
    if cancel.is_set():
        raise Cancelled("cancelled")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise DanmuError("request deadline exceeded")
    return remaining


def validate_json_shape(raw,cancel,deadline):
    """Reject excessive Python object fan-out before decoding JSON.

    Scan only structural bytes; quoted strings and escaped characters never
    count as containers or separators. json.loads still performs validation.
    """
    # JSON over HTTP must be UTF-8; raw NUL also rejects UTF-16/32
    # encodings which would invalidate the byte-level structure scanner.
    if b"\x00" in raw:
        raise DanmuError("unsupported JSON encoding")
    depth=containers=separators=0
    quoted=False
    skip=-1
    for n,match in enumerate(_JSON_STRUCTURAL.finditer(raw)):
        if n % 4096 == 0:
            checkpoint(cancel,deadline)
        pos=match.start()
        ch=raw[pos]
        if quoted:
            if pos==skip:
                continue
            if ch==92:  # backslash
                skip=pos+1
            elif ch==34:
                quoted=False
        elif ch==34:
            quoted=True
        elif ch in (123,91):  # { [
            depth+=1
            containers+=1
            if depth>MAX_JSON_DEPTH or containers>MAX_JSON_CONTAINERS:
                raise DanmuError("JSON structure too large")
        elif ch in (125,93):
            depth-=1
        else:
            separators+=1
            if separators>MAX_JSON_SEPARATORS:
                raise DanmuError("JSON structure too large")
    checkpoint(cancel,deadline)


def episode_id(value):
    # API episodes use positive integer IDs, reject strings with filesystem or
    # URL metacharacters. bool is not an integer ID.
    if type(value) is int:
        num = value
    elif isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        num = int(value)
    else:
        return None
    if 0 < num < (1 << 63):
        return num
    return None


class DanmuClient:
    def __init__(self, base_url, max_response=MAX_BYTES, socket_timeout=18.0, require_numeric_host=False):
        try:
            u = urlsplit(base_url.strip().rstrip("/"))
            port = u.port
        except (ValueError, AttributeError):
            raise DanmuError("invalid API URL") from None
        if (u.scheme not in ("http", "https") or not u.hostname or
                u.username is not None or u.password is not None or u.query or
                u.fragment or any(ord(c) < 32 or ord(c) > 126 for c in u.path)):
            raise DanmuError("invalid API URL")
        if require_numeric_host:
            try: ipaddress.ip_address(u.hostname)
            except ValueError: raise DanmuError("numeric LAN address required") from None
        if not 1024 <= max_response <= MAX_BYTES or not 0.1 <= socket_timeout <= 30:
            raise ValueError("unsafe HTTP limits")
        self.scheme, self.host, self.port = u.scheme, u.hostname, port
        self._prefix = u.path.rstrip("/")
        self._timeout = socket_timeout
        self._limit = max_response
        self.source_id = sha256(base_url.strip().rstrip("/").encode()).hexdigest()

    def _request(self, method, path, body, cancel, deadline):
        remaining = checkpoint(cancel, deadline)
        timeout = min(remaining, self._timeout, 2.5)
        connection = None
        response = None
        socket_ref = None
        watchdog = None
        try:
            if self.scheme == "https":
                connection = http.client.HTTPSConnection(self.host, self.port,
                                                         timeout=timeout,
                                                         context=ssl.create_default_context())
            else:
                connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
            headers = {"Accept": "application/json", "Accept-Encoding": "identity",
                       "User-Agent": "Kodi-Danmu-Overlay/0.2"}
            encoded = None
            if body is not None:
                encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            # A short independent connect timeout avoids monopolizing the
            # worker on a disconnected endpoint. Numeric addresses avoid DNS stalls.
            connection.connect()
            socket_ref = connection.sock
            if hasattr(cancel,"attach_socket"):
                cancel.attach_socket(socket_ref)
            remaining=checkpoint(cancel,deadline)
            if socket_ref is not None:
                socket_ref.settimeout(min(remaining,self._timeout))
                # Socket timeouts are inactivity limits, not total deadlines.
                # A peer trickling header/chunk bytes cannot extend the budget.
                def expire():
                    try: socket_ref.shutdown(socket.SHUT_RDWR)
                    except (OSError,ValueError): pass
                watchdog=threading.Timer(remaining,expire)
                watchdog.daemon=True
                watchdog.start()
            connection.request(method, self._prefix + path, encoded, headers)
            response = connection.getresponse()
            # Direct client intentionally does not follow redirects to avoid
            # sharing a path token with the redirect target.
            if not 200 <= response.status < 300:
                raise DanmuError("HTTP %d" % response.status)
            raw_length = response.getheader("Content-Length")
            if raw_length:
                try:
                    length = int(raw_length)
                except ValueError:
                    raise DanmuError("invalid response length") from None
                if length < 0 or length > self._limit:
                    raise DanmuError("response too large")
            if response.getheader("Content-Encoding", "identity").lower() not in ("", "identity"):
                raise DanmuError("unsupported encoding")
            buffer = bytearray()
            while True:
                remaining = checkpoint(cancel, deadline)
                if socket_ref is not None:
                    # The response may own the socket after Connection: close.
                    # Keeping a handle lets each read honor the current budget.
                    try:
                        socket_ref.settimeout(min(remaining, self._timeout))
                    except OSError:
                        if connection.sock:
                            connection.sock.settimeout(min(remaining, self._timeout))
                chunk = response.read1(min(65536, self._limit + 1 - len(buffer)))
                if not chunk:
                    break
                buffer.extend(chunk)
                if len(buffer) > self._limit:
                    raise DanmuError("response too large")
            checkpoint(cancel, deadline)
        except DanmuError:
            raise
        except (OSError, http.client.HTTPException, UnicodeError, ValueError):
            # Exception text can contain URL/path secrets; never propagate it.
            checkpoint(cancel, deadline)
            raise DanmuError("network or protocol error") from None
        finally:
            if watchdog is not None:
                watchdog.cancel()
            if hasattr(cancel,"detach_socket"):
                cancel.detach_socket(socket_ref)
            if response is not None:
                response.close()
            if connection is not None:
                connection.close()
        validate_json_shape(buffer,cancel,deadline)
        try:
            result = json.loads(buffer)
        except (UnicodeError, ValueError, RecursionError):
            raise DanmuError("server did not return valid JSON") from None
        checkpoint(cancel, deadline)
        if not isinstance(result, dict):
            raise DanmuError("unexpected server response")
        return result

    def check_connection(self, cancel, deadline):
        """Explicit diagnostic: harmless synthetic query, no media metadata."""
        query=urlencode({"anime":"__danmu_overlay_connectivity_probe__","episode":"1"})
        result=self._request("GET","/api/v2/search/episodes?"+query,None,cancel,deadline)
        if result.get("success") is False or not isinstance(result.get("animes"),list):
            raise DanmuError("unexpected search response")
        return True

    def match(self, filename, cancel, deadline):
        response = self._request("POST", "/api/v2/match",
                                 {"fileName": filename[:400]}, cancel, deadline)
        if response.get("success") is False:
            raise DanmuError("API business error")
        if response.get("isMatched") is False:
            return []
        matches = response.get("matches")
        if not isinstance(matches, list):
            raise DanmuError("unexpected match response")
        return [x for x in matches[:MAX_EPISODES] if isinstance(x, dict)]

    def search(self, title, episode, cancel, deadline):
        query = urlencode({"anime": title[:400], "episode": str(episode)})
        response = self._request("GET", "/api/v2/search/episodes?" + query,
                                 None, cancel, deadline)
        if response.get("success") is False:
            raise DanmuError("API business error")
        results = []
        animes = response.get("animes")
        if not isinstance(animes, list):
            raise DanmuError("unexpected search response")
        for anime in animes[:MAX_EPISODES]:
            if not isinstance(anime, dict) or not isinstance(anime.get("episodes"), list):
                continue
            for ep in anime["episodes"][:MAX_EPISODES]:
                if not isinstance(ep, dict):
                    continue
                results.append({
                    "episodeId": ep.get("episodeId"),
                    "episodeTitle": ep.get("episodeTitle"),
                    "animeTitle": anime.get("animeTitle"),
                    "animeId": anime.get("animeId"),
                    "typeDescription": anime.get("typeDescription"),
                    "year": anime.get("year"),
                    "releaseYear": anime.get("releaseYear"),
                    "startDate": anime.get("startDate"),
                })
                if len(results) >= MAX_EPISODES:
                    return results
        return results

    def comments(self, eid, cancel, deadline):
        eid = episode_id(eid)
        if eid is None:
            raise DanmuError("invalid episode identification")
        response = self._request("GET",
                                 "/api/v2/comment/%s?format=json" % quote(str(eid)),
                                 None, cancel, deadline)
        if response.get("success") is False:
            raise DanmuError("API business error")
        comments = response.get("comments")
        if not isinstance(comments, list):
            raise DanmuError("unexpected comment format; JSON required")
        return comments[:MAX_RAW_COMMENTS]
