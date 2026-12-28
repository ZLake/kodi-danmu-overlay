"""Data acquisition and timeline preparation on a background worker.
No Kodi imports, GUI/render methods, or video changes.
"""
from dataclasses import dataclass
from client import checkpoint, DanmuError, Cancelled, episode_id
from resolver import resolve
from schedule import normalize, compile_timeline

MATCH_TTL=7*24*3600
COMMENTS_TTL=6*3600


@dataclass(frozen=True)
class Result:
    status: str
    timeline: object = None
    comments: tuple = ()
    episode_id: object = None
    detail: str = ""
    from_cache: bool = False


class Pipeline:
    def __init__(self,client,cache):
        self.client=client
        self.cache=cache

    def fetch(self, media, layout, cancel, deadline):
        checkpoint(cancel,deadline)
        if not media.show and not media.title and not media.originaltitle:
            return Result("unmatched",detail="metadata unavailable")
        match_key=self.cache.key("v2-match",self.client.source_id,media.key_parts())
        cached_eid=episode_id(self.cache.get(match_key,cancel,deadline))
        ids=[cached_eid] if cached_eid else []
        if not ids:
            ids=resolve(self.client,media,cancel,deadline)
        if not ids:
            return Result("unmatched",detail="no verified episode")
        tried=set()
        fetched_cache=False
        any_error=False
        filtered=None
        # If cached mapping has become stale/empty, resolve once again.
        refreshed=not bool(cached_eid)
        while True:
            for eid in ids:
                if eid in tried or len(tried)>=3:
                    continue
                tried.add(eid)
                checkpoint(cancel,deadline)
                comment_key=self.cache.key("v1-comments",self.client.source_id,eid)
                raw=self.cache.get(comment_key,cancel,deadline)
                fetched_cache=isinstance(raw,list)
                if not fetched_cache:
                    try:
                        raw=self.client.comments(eid,cancel,deadline)
                    except Cancelled:
                        raise
                    except DanmuError:
                        any_error=True
                        # Continue only to other verified source IDs and only
                        # within the one global deadline.
                        checkpoint(cancel,deadline)
                        continue
                comments=normalize(raw)
                checkpoint(cancel,deadline)
                if comments:
                    # Save only successful nonempty matches; don't extend TTL
                    # on cache hits. No network or filesystem in render loop.
                    if not fetched_cache:
                        self.cache.put(comment_key,raw,COMMENTS_TTL)
                    timeline=compile_timeline(comments,layout)
                    checkpoint(cancel,deadline)
                    if not timeline.events:
                        if filtered is None:
                            filtered=Result("filtered",timeline,tuple(comments),eid,
                                            detail="no visible comments under current layout",
                                            from_cache=fetched_cache)
                        # Try other verified candidates rather than silently
                        # selecting a source with only hidden/bottom comments.
                        continue
                    if eid!=cached_eid:
                        self.cache.put(match_key,eid,MATCH_TTL)
                    return Result("ready",timeline,tuple(comments),eid,
                                  from_cache=fetched_cache)
            if refreshed or len(tried)>=3:
                break
            checkpoint(cancel,deadline)
            ids=resolve(self.client,media,cancel,deadline)
            refreshed=True
        if filtered is not None:
            return filtered
        if any_error:
            return Result("error",detail="one or more verified comment sources unavailable")
        return Result("empty",detail="no usable comments from verified sources")
