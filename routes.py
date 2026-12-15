"""مسیر دانلود هر پلتفرم: هر دامنه یه «زنجیره‌ی موتور» داره و به ترتیب امتحان میشه.

فرمت (هر خط یه دامنه):
    x.com = direct, source
    youtube.com = @MyYoutubeBot, direct
    instagram.com = @MyInstaBot

موتورها:
    source   = بات منبع پیش‌فرض (تنظیم «بات منبع»)
    @username = یه بات منبع جدا فقط برای همین پلتفرم
    direct   = دانلود مستقیم با yt-dlp روی خود سرور (بدون بات منبع)

دامنه‌ای که تو لیست نباشه: [source] و اگه «فال‌بک مستقیم» روشن باشه بعدش direct.
"""
from urllib.parse import urlparse

DEFAULT_ROUTES = (
    "x.com = direct, source\n"
    "twitter.com = direct, source\n"
    "spotify.com = direct\n"
    "spotify.link = direct\n"
    "soundcloud.com = direct, source\n"
    "reddit.com = direct, source\n"
    "redd.it = direct, source"
)

# سایت‌هایی که yt-dlp خودش عالی پشتیبانی می‌کنه؛ اگه اونر براشون مسیر ننوشته باشه اول direct امتحان میشن
# (قبلاً اول میرفتن سراغ بات منبع که ساندکلود/ردیت رو معمولاً نمیتونه)
AUTO_DIRECT = (
    "soundcloud.com", "soundcloud.app.goo.gl", "reddit.com", "redd.it",
    "bandcamp.com", "vimeo.com", "dailymotion.com", "twitch.tv", "streamable.com",
)


def norm_engine(tok: str):
    """یه موتور رو نرمال می‌کنه؛ نامعتبر -> None."""
    t = (tok or "").strip()
    if not t:
        return None
    low = t.lower()
    if low in ("direct", "source"):
        return low
    t = t.replace("https://t.me/", "").replace("http://t.me/", "").replace("t.me/", "").lstrip("@").strip()
    if t and all(c.isalnum() or c == "_" for c in t) and len(t) >= 4:
        return "@" + t
    return None


def norm_domain(d: str) -> str:
    d = (d or "").strip().lower().replace("https://", "").replace("http://", "").replace("www.", "")
    return d.split("/")[0]


def parse_routes(text: str):
    """متن -> (dict دامنه -> [موتورها], لیست خطاهای خط‌به‌خط)."""
    out, errors = {}, []
    for ln in (text or "").replace(",\n", "\n").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        if "=" not in ln:
            errors.append(ln)
            continue
        dom, _, rest = ln.partition("=")
        dom = norm_domain(dom)
        engines = []
        for tok in rest.replace("|", ",").replace(">", ",").split(","):
            if not tok.strip():
                continue
            e = norm_engine(tok)
            if e is None:
                engines = None
                break
            if e not in engines:
                engines.append(e)
        if "." not in dom or not engines:
            errors.append(ln)
            continue
        out[dom] = engines
    return out, errors


def format_routes(routes: dict) -> str:
    return "\n".join(f"{d} = {', '.join(e)}" for d, e in routes.items())


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def chain_for(url: str, routes: dict, fallback: bool):
    """زنجیره‌ی موتورهای این لینک (بدون تکرار)."""
    host = host_of(url)
    chain = None
    for dom in sorted(routes, key=len, reverse=True):  # دامنه‌ی دقیق‌تر اولویت داره
        if host == dom or host.endswith("." + dom):
            chain = list(routes[dom])
            break
    if chain is None:
        if any(host == d or host.endswith("." + d) for d in AUTO_DIRECT):
            chain = ["direct", "source"]
        else:
            chain = ["source"]
    if fallback and "direct" not in chain:
        chain.append("direct")
    seen, out = set(), []
    for e in chain:
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


def is_spotify(url: str) -> bool:
    h = host_of(url)
    return h == "spotify.link" or h == "spotify.com" or h.endswith(".spotify.com")


def is_twitter(url: str) -> bool:
    h = host_of(url)
    return any(h == d or h.endswith("." + d) for d in ("x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com"))


def is_reddit(url: str) -> bool:
    h = host_of(url)
    return h == "redd.it" or h.endswith(".redd.it") or h == "reddit.com" or h.endswith(".reddit.com")
