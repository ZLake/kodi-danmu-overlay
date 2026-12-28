"""Conservative media-to-episode matching, adapted from upstream candidates.
A wrong episode is worse than no overlay; require exact identity evidence
and explicit season evidence when season > 1. Manual selection can be added
after the native render probe; no fuzzy automatic wrong-source fallback.
"""
import re
import unicodedata
from dataclasses import dataclass
from client import episode_id, checkpoint, DanmuError, Cancelled
from matching import candidate_file_names

_SEASON_RE = re.compile(r"(?:(?<![a-z0-9])season\s*0*(\d{1,2})(?![a-z0-9])|(?<![a-z0-9])s0*(\d{1,2})(?=(?![a-z0-9])|e\d)|第\s*([一二三四五六七八九十两\d]{1,3})\s*季)",re.I)
_EP_RE = re.compile(r"^\s*(?:第\s*|episode\s*|ep\s*|e\s*)?0*(\d{1,4})(?:\s*[集話话]|\b)",re.I)
_SE_RE = re.compile(r"(?<![a-z0-9])s\d{1,2}e0*(\d{1,4})(?![a-z0-9])",re.I)
# LogVar decorates display labels with known provider, year and media type.
_PROVIDER = r"(?:local|dandan|bilibili|tencent|qq|youku|iqiyi|imgo|migu|douban|hanjutv|renren|bahamut|tmdb|vod|360)[0-9]*"
_SOURCE_SUFFIX = re.compile(r"\s*\((?:\d{4}|N/A)\)\s*【[^】]{1,24}】\s*from\s+" + _PROVIDER + r"\s*$", re.I)
_SOURCE_PREFIX = re.compile(r"^\s*【" + _PROVIDER + r"】\s*", re.I)
_LANGUAGE = re.compile(r"[（(\[]\s*(?:国语版|普通话版|粤语版|日语版|原声版|中文配音版|英语版)\s*[）)\]]")
_DUB = re.compile(r"国语版|普通话版|粤语版|中文配音版|英语版")
_EXPLICIT_EP = re.compile(r"第\s*0*(\d{1,4})\s*[集話话]")
_EN_EP = re.compile(r"(?<![a-z0-9])(?:episode|ep|e)\s*0*(\d{1,4})(?![a-z0-9])",re.I)
_YEAR_SUFFIX = re.compile(r"[（(]((?:18|19|20)\d{2})[）)](?:\s*【[^】]{1,24}】\s*from\s+" + _PROVIDER + r")?\s*$",re.I)
_MOVIE_RE = re.compile(r"movie|剧场版|劇場版|电影|電影|映画",re.I)
_CN={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}


def _cn_number(s):
    if s.isdecimal():
        return int(s)
    if s in _CN:
        return _CN[s]
    if "十" in s:
        a,b=s.split("十",1)
        if (not a or a in _CN) and (not b or b in _CN):
            return (_CN.get(a,1)*10 + _CN.get(b,0))
    return None


def norm(s):
    if not isinstance(s,str):
        return ""
    return "".join(c for c in unicodedata.normalize("NFKC",s).casefold()
                   if c.isalnum())


def _season_values(text):
    if not isinstance(text,str):
        return set()
    return {value for m in _SEASON_RE.finditer(text) for value in
            [_cn_number(next(y for y in m.groups() if y is not None))]
            if value is not None}


def _provider_title(text):
    if not isinstance(text,str):
        return ""
    # Remove only an explicit trailing year decoration, not a numeric title.
    return _LANGUAGE.sub("",_YEAR_SUFFIX.sub("",_SOURCE_SUFFIX.sub("",text))).strip()


def _base_title(text):
    return norm(_SEASON_RE.sub("",_provider_title(text)))


def _ep_number(text):
    if not isinstance(text,str):
        return None
    text=_SOURCE_PREFIX.sub("", text)
    numbers={int(m.group(1)) for m in _EXPLICIT_EP.finditer(text)}
    numbers.update(int(m.group(1)) for m in _SE_RE.finditer(text))
    numbers.update(int(m.group(1)) for m in _EN_EP.finditer(text))
    m=_EP_RE.search(text)
    if m:
        numbers.add(int(m.group(1)))
    return next(iter(numbers)) if len(numbers)==1 else None


def _year_evidence(item):
    """Verified structured years or a recognized trailing title decoration."""
    years=set()
    for key in ("year","releaseYear","startDate"):
        v=item.get(key)
        if type(v) is int and 1800<=v<=2099:
            years.add(v)
        elif isinstance(v,str):
            m=re.match(r"^((?:18|19|20)\d{2})(?:$|-\d{2}(?:-\d{2})?(?:T| |$))",v.strip())
            if m: years.add(int(m.group(1)))
    text=item.get("animeTitle")
    if isinstance(text,str):
        m=_YEAR_SUFFIX.search(text)
        if m: years.add(int(m.group(1)))
    return years


@dataclass(frozen=True)
class Media:
    show: str
    title: str
    originaltitle: str
    season: int
    episode: int
    filename: str
    year: int = -1
    item_id: int = -1  # Kodi-local identity only, never sent to the API.

    @classmethod
    def from_info(cls, info):
        def s(k):
            v=info.get(k)
            return v.strip()[:400] if isinstance(v,str) else ""
        def n(k):
            try:
                val=int(info.get(k))
                return val if 0<=val<10000 else -1
            except (TypeError,ValueError,OverflowError):
                return -1
        try:
            item_id=int(info.get("item_id",-1))
            if item_id < 0: item_id=-1
        except (ValueError,TypeError,OverflowError):
            item_id=-1
        year=n("year")
        return cls(s("tvshow"),s("title"),s("originaltitle"),
                   n("season"),n("episode"),s("filename"),year if 1800<=year<=2099 else -1,item_id)

    def key_parts(self):
        return self.show,self.title,self.originaltitle,self.season,self.episode,self.filename,self.year,self.item_id

    def candidates(self):
        candidates=candidate_file_names(dict(tvshow=self.show,title=self.title,
            originaltitle=self.originaltitle,season=self.season,episode=self.episode,
            filename=self.filename))
        if self.episode<0 and self.year>=1800 and (self.title or self.originaltitle):
            candidates.insert(0,"%s (%d)" % (self.title or self.originaltitle,self.year))
        return list(dict.fromkeys(candidates))


def verified(media, item):
    eid=episode_id(item.get("episodeId"))
    if eid is None:
        return None
    anime=item.get("animeTitle")
    ep_title=item.get("episodeTitle")
    kind=item.get("typeDescription")
    years=_year_evidence(item)
    if len(years)>1:
        return None
    if media.episode>0:
        # The episode title must independently confirm the episode number.
        if _ep_number(ep_title)!=media.episode:
            return None
        show_titles={_base_title(media.show)}
        # Only include originaltitle if it is likely a series title, not episode.
        if media.originaltitle and norm(media.originaltitle)==norm(media.show):
            show_titles.add(_base_title(media.originaltitle))
        if not _base_title(anime) or _base_title(anime) not in show_titles:
            return None
        actual=_season_values(anime)|_season_values(ep_title)
        if actual and actual!={media.season}:
            return None
        if media.season>1 and actual!={media.season}:
            return None
        if media.season<1 and actual:
            return None
        if isinstance(kind,str) and _MOVIE_RE.search(kind):
            return None
    else:
        if media.show or media.season>=0 or media.episode==0:
            # Unknown TV metadata is not a movie. Fail closed.
            return None
        # If Kodi has a release year, do not accept missing or conflicting
        # upstream year evidence. Local IDs are not comparable to API IDs.
        if media.year>=1800 and years!={media.year}:
            return None
        aliases={norm(_provider_title(media.title)),norm(_provider_title(media.originaltitle))}
        aliases.discard("")
        api_title=norm(_provider_title(anime))
        episode_title=norm(_provider_title(_SOURCE_PREFIX.sub("",ep_title if isinstance(ep_title,str) else "")))
        if (api_title and api_title not in aliases) or (not api_title and episode_title not in aliases):
            return None
        if not isinstance(kind,str) or _MOVIE_RE.search(kind) is None:
            return None
    return eid


def _ambiguous(media,items):
    accepted=[i for i in items if verified(media,i) is not None]
    if len(accepted)<2:
        return False
    # A missing year in Kodi cannot disambiguate multiple incompatible
    # release years. Multiple movie IDs without any year evidence are unsafe.
    years=set().union(*(_year_evidence(i) for i in accepted))
    if len(years)>1:
        return True
    if media.episode<0 and media.year<1800:
        ids={episode_id(i.get("episodeId")) for i in accepted}
        if len(ids)>1 and any(not _year_evidence(i) for i in accepted):
            return True
    return False


def _accept(media, items):
    if _ambiguous(media,items):
        return []
    out=[]
    seen=set()
    # Prefer original-language label and server ordering over explicitly dubbed variants.
    items=sorted(items,key=lambda x: bool(_DUB.search(str(x.get("animeTitle",""))+" "+str(x.get("episodeTitle","")))))
    for item in items:
        eid=verified(media,item)
        if eid is not None and eid not in seen:
            out.append(eid); seen.add(eid)
    return out


def resolve(client, media, cancel, deadline):
    """Bound candidate fan-out; try primary match then episode search.
    No more than two /match and one /search requests per clip.
    Return verified IDs in server order; never choose an unverified first result.
    """
    match_error=None
    for name in media.candidates()[:2]:
        checkpoint(cancel,deadline)
        try:
            matches=client.match(name,cancel,deadline)
        except Cancelled:
            raise
        except DanmuError as exc:
            match_error=exc
            # Timeout/invalid response must not fan out across many sources.
            break
        if _ambiguous(media,matches):
            return []  # do not use narrower search to conceal observed ambiguity
        accepted=_accept(media,matches)
        if accepted:
            return accepted[:3]
    title=media.show if media.episode>0 else (media.title or media.originaltitle)
    if not title:
        if match_error is not None:
            raise match_error
        return []
    checkpoint(cancel,deadline)
    items=client.search(title,media.episode if media.episode>0 else "movie",cancel,deadline)
    accepted=_accept(media,items)[:3]
    if not accepted and match_error is not None:
        raise match_error
    return accepted
