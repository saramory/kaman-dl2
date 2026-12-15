"""موتور دانلود مستقیم (بدون بات منبع): yt-dlp روی خود سرور + توییتر + اسپاتیفای (آهنگ/آلبوم/پلی‌لیست).

- ویدیو/صدای سایت‌های معمولی (یوتیوب، توییتر، اینستاگرام، تیک‌تاک، ساندکلود و ...): yt-dlp
- توییتر/X: اول yt-dlp، اگه نشد (مثلاً توییت فقط عکس داره) API عمومی fxtwitter
- اسپاتیفای: yt-dlp از اسپاتیفای پشتیبانی نمیکنه (DRM). پس اسم آهنگ‌ها از صفحه‌ی embed عمومی اسپاتیفای خونده میشه
  (بدون API key؛ چون از فوریه ۲۰۲۶ API رسمی محتوای پلی‌لیست بقیه رو نمیده) و هر آهنگ از یوتیوب پیدا و به mp3 تبدیل میشه.
- کوکی/پراکسی: متغیرهای COOKIES_FILE / COOKIES_B64 / YTDLP_PROXY (برای بلاک شدن IP سرور تو یوتیوب).
"""
import asyncio
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from urllib.parse import urlparse

from adult import make_streamable, pick_file
import timing as T
from config import COOKIES_B64, COOKIES_FILE, DATA_DIR, YTDLP_PROXY
from db import db
from routes import host_of, is_reddit

log = logging.getLogger("direct")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


class DirectError(Exception):
    """code: nolib | toobig | timeout | failed | nofile | login | private | unsupported | empty"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


class _Stop(Exception):
    pass


# ====================== تنظیمات مشترک yt-dlp ======================
_cookie_path = None
_panel_cookie_sig = None


def _write_cookie_b64(b64: str, name: str):
    path = os.path.join(DATA_DIR, name)
    with open(path, "wb") as f:
        f.write(base64.b64decode(b64))
    return path


def cookie_file():
    """مسیر فایل کوکی. اولویت: کوکی‌ای که اونر از پنل (🍪 کوکی‌ها) گذاشته (تو دیتابیس، با ری‌دیپلوی نمی‌پره)،
    بعد COOKIES_FILE و بعد COOKIES_B64. اگه نبود None."""
    global _cookie_path, _panel_cookie_sig
    panel_b64 = (db.cache.get("cookies_b64") or "").strip()
    if panel_b64:
        if _panel_cookie_sig != panel_b64:
            try:
                _write_cookie_b64(panel_b64, "cookies_panel.txt")
                _panel_cookie_sig = panel_b64
            except Exception as e:
                log.warning("panel cookies invalid: %s", e)
                _panel_cookie_sig = None
        if _panel_cookie_sig == panel_b64:
            return os.path.join(DATA_DIR, "cookies_panel.txt")
    if _cookie_path is not None:
        return _cookie_path or None
    path = ""
    if COOKIES_FILE and os.path.isfile(COOKIES_FILE):
        path = COOKIES_FILE
    elif COOKIES_B64:
        try:
            path = _write_cookie_b64(COOKIES_B64, "cookies.txt")
        except Exception as e:
            log.warning("COOKIES_B64 invalid: %s", e)
    _cookie_path = path
    return path or None


def cookie_info(b64: str = None) -> dict:
    """خلاصه‌ی فایل کوکی برای پنل: تعداد، دامنه‌ها و زودترین انقضای کوکی‌های لاگین (یوتیوب/گوگل)."""
    import time as _t
    raw = base64.b64decode(b64).decode("utf-8", "ignore") if b64 else ""
    n, domains, login_exp = 0, {}, []
    for ln in raw.splitlines():
        ln = ln.strip()
        if ln.startswith("#HttpOnly_"):
            ln = ln[len("#HttpOnly_"):]
        if not ln or ln.startswith("#"):
            continue
        p = ln.split("\t")
        if len(p) < 7:
            continue
        n += 1
        dom = p[0].lstrip(".")
        domains[dom] = domains.get(dom, 0) + 1
        if p[5] in ("SID", "__Secure-3PSID", "LOGIN_INFO", "sessionid", "xs", "auth_token") and p[4].isdigit() and int(p[4]) > 0:
            login_exp.append((int(p[4]), p[5], dom))
    exp = min(login_exp)[0] if login_exp else 0
    return dict(count=n, domains=domains, expires=exp, expired=bool(exp and exp < _t.time()))


def base_opts() -> dict:
    o = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ignoreconfig": True,
        "socket_timeout": T.val("t_socket"),
        "retries": 3,
        "allowed_extractors": ["default", "-generic"],  # فقط extractor مخصوص خود سایت‌ها
    }
    if YTDLP_PROXY:
        o["proxy"] = YTDLP_PROXY
    ck = cookie_file()
    if ck:
        o["cookiefile"] = ck
    rt = js_runtime()
    if rt:
        o["js_runtimes"] = {rt[0]: {"path": rt[1]}}
    return o


_js_rt = None


def js_runtime():
    """(نام، مسیر) اولین JS runtime موجود (deno/node/bun). یوتیوب برای حل چالش n/signature بهش نیاز داره؛
    بدونش فقط بخشی از فرمت‌ها (یا هیچ‌کدوم) درمیاد. پکیج PyPI `deno` تو requirements.txt هست و باینری deno رو میاره."""
    global _js_rt
    if _js_rt is not None:
        return _js_rt or None
    found = ""
    try:
        import deno  # type: ignore
        p = deno.find_deno_bin()
        if p and os.path.isfile(p):
            found = ("deno", p)
    except Exception:
        pass
    if not found:
        for name in ("deno", "node", "bun"):
            p = shutil.which(name)
            if p:
                found = (name, p)
                break
    _js_rt = found
    return found or None


_imp_ok = None


def impersonate_target():
    """ImpersonateTarget مرورگر (chrome) اگه curl_cffi نصب باشه، وگرنه None. سایت‌های پشت کلودفلر (اسپنگ‌بنگ، تیک‌تاک، ...) بدون
    اثر انگشت TLS مرورگر ۴۰۳ میدن؛ yt-dlp با curl_cffi این اثر انگشت رو تقلید می‌کنه."""
    global _imp_ok
    if _imp_ok is False:
        return None
    try:
        import yt_dlp
        from yt_dlp.networking.impersonate import ImpersonateTarget
        ydl = yt_dlp.YoutubeDL({"quiet": True})
        targets = ydl._get_available_impersonate_targets()
        if not targets:
            _imp_ok = False
            return None
        _imp_ok = True
        return ImpersonateTarget.from_str("chrome") if any(str(t[0]).startswith("chrome") or "chrome" in str(t[0]) for t in targets) else targets[0][0]
    except Exception as e:
        log.info("impersonation unavailable: %s", e)
        _imp_ok = False
        return None


BLOCK_HINTS = ("http error 403", "http error 429", "http error 401", "too many requests", "rate limit", "rate-limit", "forbidden",
               "cloudflare", "unable to download webpage", "blocked", "captcha", "http error 451", "http error 503")


def classify_error(msg: str) -> str:
    """علت شکست yt-dlp → یکی از: login (بلاک/نیاز به لاگین)، private، unavailable (حذف‌شده/ناموجود/ژئوبلاک؛ تلاش دوباره فایده‌ای نداره)،
    upcoming (پخش زنده/پریمیر هنوز شروع نشده)، network (قطعی موقت، ارزش یه تلاش دوباره)، unsupported، failed.
    ترتیب مهمه: «Private video. Sign in if you've been granted access» خصوصیه نه بلاک؛ فقط «not a bot»/سن اولویت بالاتر دارن."""
    m = (msg or "").lower()
    if ("confirm" in m or "verify" in m) and "not a bot" in m or "sign in to confirm" in m \
            or "age-restricted" in m or "age restricted" in m or "confirm your age" in m or "rate-limit reached" in m:
        return "login"
    if "private video" in m or "this video is private" in m or "members-only" in m or "members only" in m or "join this channel" in m \
            or "is private" in m or "protected by a password" in m or "requires a password" in m or "private account" in m:
        return "private"
    if any(k in m for k in ("video unavailable", "this video is unavailable", "has been removed", "no longer available", "does not exist",
                            "not available in your country", "blocked it in your country", "geo restrict", "geo-restrict", "geoblock",
                            "geo blocked", "been terminated", "has been deleted", "account associated", "copyright", "http error 404",
                            "no video could be found", "no video formats", "post not found", "page not found")):
        return "unavailable"
    if any(k in m for k in ("live event will begin", "premieres in", "will begin in", "this live event", "is upcoming")):
        return "upcoming"
    if "login required" in m or "log in" in m or "sign in" in m or any(h in m for h in BLOCK_HINTS) \
            or "empty media response" in m or "use --cookies" in m or "requires authentication" in m or "registered users" in m \
            or "nsfw" in m or "authentication" in m \
            or ("cookies" in m and any(w in m for w in ("need", "require", "--cookies"))):
        return "login"
    if any(k in m for k in ("timed out", "timeout", "connection reset", "connection aborted", "temporary failure", "name resolution",
                            "remote end closed", "incomplete read", "network is unreachable", "ssl", "eof occurred", "http error 5")):
        return "network"
    if "unsupported url" in m:
        return "unsupported"
    return "failed"


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg"))


# ====================== دانلود ویدیو / صدا با yt-dlp ======================
def _video_format(h: int, fmt=None) -> str:
    return ((f"{fmt}/" if fmt else "") +
            f"b[height<={h}][ext=mp4]/b[height<={h}]/"
            f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b")


class _YLog:
    """لاگر yt-dlp. فایل‌های http که از max_filesize بزرگ‌ترن بدون هیچ exceptionی فقط پیام «File is larger than max-filesize»
    چاپ میشن و دانلود رد میشه (قبلاً کاربر به‌جای «حجم زیاده» خطای کلی «فایل پیدا نشد» می‌گرفت و به اونر هم هشدار خطا می‌رفت)؛
    اینجا اون پیام رو می‌گیریم و علتش رو toobig میذاریم."""

    def __init__(self, state: dict):
        self.state = state

    def debug(self, msg):
        if "larger than max-filesize" in str(msg):
            self.state["why"] = "toobig"

    def info(self, msg):
        self.debug(msg)

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def _ydl_opts(work: str, max_bytes: int, cancel: threading.Event, state: dict, audio: bool, max_h: int, fmt=None) -> dict:
    def hook(d):
        if cancel.is_set():
            state["why"] = "cancel"
            raise _Stop()
        if d.get("status") == "downloading" and (d.get("downloaded_bytes") or 0) > max_bytes:
            state["why"] = "toobig"
            raise _Stop()

    o = base_opts()
    o["logger"] = _YLog(state)
    o.update({
        "outtmpl": os.path.join(work, "media.%(ext)s"),
        "restrictfilenames": True,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "max_filesize": max_bytes,
        "progress_hooks": [hook],
        "writethumbnail": True,
        "playlist_items": "1",  # لینک پلی‌لیست/ست (ساندکلود، یوتیوب و ...) فقط آیتم اول؛ قبلاً همه‌ی آیتم‌ها دانلود میشدن و روی هم می‌افتادن
    })
    ff = has_ffmpeg()
    if audio:
        o["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        if ff:
            o["format"] = "bestaudio/best"
            o["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
    else:
        o["format"] = _video_format(max_h, fmt)
        o["merge_output_format"] = "mp4"
        if ff:
            o["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}]
            o["postprocessor_args"] = {"merger": ["-movflags", "+faststart"], "videoremuxer": ["-movflags", "+faststart"]}
    return o


_IMG = (".jpg", ".jpeg", ".png", ".webp")


def _find_thumb(work: str):
    """بزرگ‌ترین عکس کنار فایل (کاور دانلودشده‌ی yt-dlp)؛ برای thumbnail تلگرام به jpg کوچیک تبدیل میشه."""
    best = None
    for n in os.listdir(work):
        if n.lower().endswith(_IMG):
            p = os.path.join(work, n)
            if best is None or os.path.getsize(p) > os.path.getsize(best):
                best = p
    if not best:
        return None
    return to_thumb(best, os.path.join(work, "thumb_tg.jpg"))


def to_thumb(src: str, dst: str):
    """عکس رو به jpg حداکثر ۳۲۰px (کمتر از ۲۰۰KB) تبدیل می‌کنه؛ بدون ffmpeg همون jpg اصلی."""
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            r = subprocess.run([ff, "-nostdin", "-y", "-v", "error", "-i", src, "-vf",
                                "scale='min(320,iw)':-2", "-frames:v", "1", "-q:v", "5", dst],
                               capture_output=True, timeout=T.val("t_thumb"))
            if r.returncode == 0 and os.path.isfile(dst) and 0 < os.path.getsize(dst) <= 200 * 1024:
                return dst
        except (subprocess.TimeoutExpired, OSError):
            pass
    if src.lower().endswith((".jpg", ".jpeg")) and os.path.getsize(src) <= 200 * 1024:
        return src
    return None


def _ydl_download_sync(url: str, work: str, max_bytes: int, cancel: threading.Event, audio: bool, max_h: int, fmt=None,
                       extra: dict = None) -> dict:
    try:
        import yt_dlp
    except ImportError:
        raise DirectError("nolib")
    state = {}
    try:
        opts = _ydl_opts(work, max_bytes, cancel, state, audio, max_h, fmt)
        if extra:  # مثلاً extractor_args دیگه برای وقتی یوتیوب جواب پیش‌فرض رو بلاک کرده
            opts.update(extra)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except _Stop:
        raise DirectError("toobig" if state.get("why") == "toobig" else "timeout")
    except yt_dlp.utils.DownloadError as e:
        msg = str(e)
        if "larger than" in msg.lower():
            raise DirectError("toobig")
        raise DirectError(classify_error(msg), msg[:300])
    except DirectError:
        raise
    except Exception as e:  # مثلاً PostProcessingError؛ به‌جای خطای کلی، خطای قابل‌گزارش
        raise DirectError("failed", repr(e)[:300])
    if state.get("why") == "toobig":  # yt-dlp فایل رو به‌خاطر max_filesize بی‌صدا رد کرده
        raise DirectError("toobig")
    info = info or {}
    if info.get("entries"):  # پلی‌لیست: فقط اولی
        info = next((e for e in info["entries"] if e), None) or {}
    path = None
    for rd in info.get("requested_downloads") or []:
        if rd.get("filepath") and os.path.isfile(rd["filepath"]):
            path = rd["filepath"]
    path = path or pick_file(work)
    if not path:
        declared = sum((f.get("filesize") or f.get("filesize_approx") or 0) for f in (info.get("requested_formats") or [info]))
        raise DirectError("toobig" if declared > max_bytes else "nofile")
    thumb = _find_thumb(work)
    if not audio:
        path = make_streamable(path, work, cancel)
    size = os.path.getsize(path)
    if size > max_bytes:
        raise DirectError("toobig")
    ext = os.path.splitext(path)[1].lower()
    kind = "audio" if audio or ext in (".mp3", ".m4a", ".opus", ".ogg", ".flac", ".wav") else "video"
    return dict(path=path, size=size, kind=kind, thumb=thumb,
                title=(info.get("track") or info.get("title") or "")[:200],
                performer=(info.get("artist") or info.get("uploader") or "")[:100] if kind == "audio" else None,
                duration=int(info.get("duration") or 0), width=int(info.get("width") or 0),
                height=int(info.get("height") or 0))


async def _run_blocking(fn, cancel, *args, timeout=None):
    """کار سنگین تو thread؛ با timeout و لغو واقعی (cancel یه threading.Event که خود تابع چکش می‌کنه)."""
    fut = asyncio.get_running_loop().run_in_executor(None, lambda: fn(*args))
    try:
        return await asyncio.wait_for(fut, timeout or T.val("t_direct"))
    except asyncio.TimeoutError:
        cancel.set()
        fut.add_done_callback(lambda f: f.cancelled() or f.exception())  # خطای دیرهنگام thread گزارش‌نشده نمونه
        raise DirectError("timeout")
    except asyncio.CancelledError:
        cancel.set()
        fut.add_done_callback(lambda f: f.cancelled() or f.exception())
        raise


# کلاینت‌های یوتیوب: وقتی روش پیش‌فرض «Sign in to confirm you're not a bot» / 403 / 429 میده، بعدی‌ها امتحان میشن
YT_CLIENT_SETS = (
    {"extractor_args": {"youtube": {"player_client": ["android_vr", "web_embedded", "mweb"]}}},
    {"extractor_args": {"youtube": {"player_client": ["tv", "web_safari"]}}},
    {"extractor_args": {"youtube": {"player_client": ["ios", "tv_embedded"]}}},
)
YT_RETRY_CODES = ("login", "failed", "nofile", "network")


def is_youtube(url: str) -> bool:
    h = host_of(url)
    return h in ("youtu.be", "youtube.com", "youtube-nocookie.com") or h.endswith((".youtube.com", ".youtube-nocookie.com"))


def _blockish(e: "DirectError") -> bool:
    """خطا شبیه بلاک سایت (۴۰۳/۴۲۹/کلودفلر) هست که اثر انگشت مرورگر ممکنه حلش کنه؟"""
    m = (e.detail or "").lower()
    return e.code == "login" and any(h in m for h in BLOCK_HINTS) and "sign in to confirm" not in m


async def _attempt(url, work, tag, max_bytes, audio, max_h, fmt, ex):
    sub = os.path.join(work, tag)
    os.makedirs(sub, exist_ok=True)
    cancel = threading.Event()
    return await _run_blocking(_ydl_download_sync, cancel, url, sub, max_bytes, cancel, audio, max_h, fmt, ex)


async def ydl_download(url: str, work: str, max_bytes: int, audio: bool = False, max_h: int = 720, fmt=None,
                       extra: dict = None) -> dict:
    """دانلود با yt-dlp با نردبان تلاش‌ها (v22):
      ۱) روش پیش‌فرض → ۲) قطعی شبکه: یه بار دیگه → ۳) ۴۰۳/کلودفلر: با اثر انگشت مرورگر (curl_cffi) →
      ۴) یوتیوب: کلاینت‌های جایگزین (و همه با JS runtime/کوکی پنل).
    خطای ماندگار (حذف‌شده/خصوصی/حجم/تایم‌اوت) فوراً برمی‌گرده؛ فایده‌ای به تلاش دوباره نداره."""
    ex0 = dict(extra or {})
    try:
        return await _attempt(url, work, "a0", max_bytes, audio, max_h, fmt, ex0)
    except DirectError as e:
        if extra is not None or e.code not in YT_RETRY_CODES:
            raise
        last = e
    if last.code == "network":  # قطعی موقت
        await asyncio.sleep(2)
        try:
            return await _attempt(url, work, "a1", max_bytes, audio, max_h, fmt, ex0)
        except DirectError as e:
            if e.code not in YT_RETRY_CODES:
                raise
            last = e
    yt = is_youtube(url)
    imp = impersonate_target() if not yt else None
    if imp and (_blockish(last) or last.code in ("failed", "nofile")):
        try:
            return await _attempt(url, work, "imp", max_bytes, audio, max_h, fmt, dict(ex0, impersonate=imp))
        except DirectError as e:
            log.info("impersonated retry failed: %s %s", e.code, (e.detail or "")[:120])
            if e.code not in YT_RETRY_CODES:
                raise
            if last.code != "login" and e.code == "login":
                last = e
    if yt:
        for i, ex in enumerate(YT_CLIENT_SETS):
            try:
                return await _attempt(url, work, f"yt_alt{i}", max_bytes, audio, max_h, fmt, ex)
            except DirectError as e:
                log.info("youtube client set %d failed: %s %s", i, e.code, (e.detail or "")[:120])
                if e.code not in YT_RETRY_CODES:
                    raise  # toobig / timeout / private ... : روش دیگه فایده نداره
                if last.code in ("failed", "network") and e.code == "login":
                    last = e  # «بلاک» گویاتر از «نشد» است
    raise last


# ====================== بررسی کیفیت‌های موجود (برای دکمه‌های انتخاب کیفیت) ======================
def build_options(info: dict) -> list:
    """از info یوتیوب‌دی‌ال‌پی فهرست کیفیت‌ها: [{"h": 720, "size": بایت|None, "fmt": "137+140"|None}] از کم به زیاد.

    - فقط ویدیوهایی که ارتفاع دارن؛ برای هر ارتفاع بهترین (h264 اول، بعد بزرگ‌تر) نگه داشته میشه.
    - حجم فقط وقتی هست که خودِ سایت دقیق داده باشه (filesize)؛ تخمین حساب نمیشه.
    - ویدیوی بی‌صدا با بهترین صدا ترکیب میشه (fmt = «تصویر+صدا»).
    """
    fmts = info.get("formats") or []

    def size_of(f):
        return int(f["filesize"]) if f and f.get("filesize") else None

    audio = [f for f in fmts if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")]
    aud = max(audio, key=lambda f: (f.get("ext") == "m4a", f.get("abr") or 0)) if audio else None
    a_sz = size_of(aud) if aud else 0
    best: dict = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none") or f.get("protocol") in ("mhtml",) or not f.get("format_id"):
            continue
        sz = size_of(f)
        fmt = str(f["format_id"])
        if f.get("acodec") in (None, "none"):
            if aud:
                fmt += "+" + str(aud["format_id"])
                sz = sz + a_sz if (sz and a_sz is not None) else None
            else:
                fmt = None
        avc = str(f.get("vcodec") or "").startswith(("avc", "h264"))
        rank = (avc, sz or 0)
        cur = best.get(int(h))
        if cur is None or rank > cur["rank"]:
            best[int(h)] = {"h": int(h), "size": sz, "fmt": fmt, "rank": rank}
    return [{k: v for k, v in best[h].items() if k != "rank"} for h in sorted(best)]


def _probe_sync(url: str, extra: dict = None) -> dict:
    try:
        import yt_dlp
    except ImportError:
        raise DirectError("nolib")
    o = base_opts()
    o["skip_download"] = True
    o["playlist_items"] = "1"
    if extra:
        o.update(extra)
    try:
        with yt_dlp.YoutubeDL(o) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise DirectError(classify_error(str(e)), str(e)[:300])
    except DirectError:
        raise
    except Exception as e:
        raise DirectError("failed", repr(e)[:300])
    info = info or {}
    if info.get("entries"):
        info = next((e for e in info["entries"] if e), None) or {}
    return dict(options=build_options(info), duration=int(info.get("duration") or 0), title=(info.get("title") or "")[:200])


async def _probe_once(url: str, extra: dict = None) -> dict:
    fut = asyncio.get_running_loop().run_in_executor(None, _probe_sync, url, extra)
    try:
        return await asyncio.wait_for(fut, T.val("t_adult_probe"))
    except asyncio.TimeoutError:
        fut.add_done_callback(lambda f: f.cancelled() or f.exception())
        raise DirectError("timeout")


async def probe(url: str) -> dict:
    """کیفیت‌های موجود لینک (بدون دانلود). خطا: DirectError.
    (v22) مثل ydl_download: قطعی شبکه یه بار دوباره، ۴۰۳ با اثر انگشت مرورگر، یوتیوب با کلاینت‌های جایگزین."""
    try:
        return await _probe_once(url)
    except DirectError as e:
        if e.code not in YT_RETRY_CODES:
            raise
        last = e
    if last.code == "network":
        await asyncio.sleep(1.5)
        try:
            return await _probe_once(url)
        except DirectError as e:
            if e.code not in YT_RETRY_CODES:
                raise
            last = e
    imp = impersonate_target() if not is_youtube(url) else None
    if imp and (_blockish(last) or last.code == "failed"):
        try:
            return await _probe_once(url, {"impersonate": imp})
        except DirectError as e:
            if e.code not in YT_RETRY_CODES:
                raise
    if is_youtube(url):
        for ex in YT_CLIENT_SETS:
            try:
                return await _probe_once(url, ex)
            except DirectError as e:
                if e.code not in YT_RETRY_CODES:
                    raise
                if last.code != "login" and e.code == "login":
                    last = e
    raise last


# ====================== لینک کوتاه و بررسی سلامت ======================
# yt-dlp اکسترکتور generic رو اینجا خاموشه؛ پس لینک کوتاه‌هایی که اکسترکتور خودشون رو ندارن باید اول باز بشن
SHORT_HOSTS = {"pin.it", "t.co", "fb.me", "redd.it", "v.redd.it", "on.soundcloud.com", "soundcloud.app.goo.gl",
               "bit.ly", "vm.tiktok.com", "vt.tiktok.com"}
_REDDIT_SHARE = re.compile(r"^/r/[^/]+/s/[A-Za-z0-9]+/?$")


def needs_expand(url: str) -> bool:
    h = host_of(url)
    if h in SHORT_HOSTS:
        return True
    if is_reddit(url):  # لینک «Share» جدید ردیت: reddit.com/r/sub/s/xxxx
        return bool(_REDDIT_SHARE.match(urlparse(url).path or ""))
    return False


async def _http_resolve(url: str, timeout: int = None) -> str:
    """فقط ریدایرکت‌ها رو دنبال می‌کنه و آدرس نهایی رو برمی‌گردونه (بدنه‌ی صفحه خونده نمیشه)."""
    import aiohttp
    timeout = timeout or T.val("t_http")
    async with aiohttp.ClientSession(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                                     timeout=aiohttp.ClientTimeout(total=timeout)) as s:
        async with s.get(url, allow_redirects=True, proxy=YTDLP_PROXY or None) as r:
            return str(r.url)


async def expand_short(url: str) -> str:
    """لینک کوتاه (pin.it، redd.it، on.soundcloud.com، لینک Share ردیت و ...) رو به لینک اصلی تبدیل می‌کنه؛ اگه نشد همون لینک اولیه."""
    if not needs_expand(url):
        return url
    try:
        final = await _http_resolve(url)
        if final.startswith("http") and final.rstrip("/") != url.rstrip("/"):
            low = final.lower()
            if "/login" in low or "/account/" in low or "consent." in low:  # ریدایرکت به صفحه‌ی ورود = لینک اصلی نیست
                return url
            return final
        return url
    except Exception as e:
        log.info("short link expand failed (%s): %s", url, e)
        return url


SAMPLE_URLS = [
    ("instagram", "https://www.instagram.com/reel/C0abcdEFGhi/"), ("instagram", "https://www.instagram.com/p/C0abcdEFGhi/"),
    ("tiktok", "https://www.tiktok.com/@user/video/7300000000000000000"), ("tiktok", "https://vm.tiktok.com/ZMabc123/"),
    ("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"), ("youtube", "https://youtu.be/dQw4w9WgXcQ"),
    ("youtube", "https://www.youtube.com/shorts/dQw4w9WgXcQ"),
    ("x / twitter", "https://x.com/user/status/1234567890123456789"),
    ("facebook", "https://www.facebook.com/watch/?v=123456789012345"), ("facebook", "https://fb.watch/abc123/"),
    ("pinterest", "https://www.pinterest.com/pin/123456789012345678/"),
    ("soundcloud", "https://soundcloud.com/artist/track"),
    ("snapchat", "https://www.snapchat.com/spotlight/W7_EDlXWTBiXAEEniNoMPwAAYabcdef"),
    ("threads", "https://www.threads.net/@user/post/C0abcdEFGhi"),
    ("reddit", "https://www.reddit.com/r/videos/comments/abc123/title/"),
    ("likee", "https://likee.video/@user/video/1234567890123456789"),
    ("twitch", "https://www.twitch.tv/videos/123456789"), ("twitch", "https://clips.twitch.tv/AbcDefGhiJkl"),
    ("vimeo", "https://vimeo.com/123456789"), ("dailymotion", "https://www.dailymotion.com/video/x8abcde"),
]


def selfcheck() -> str:
    """بدون اینترنت: نسخه‌ی yt-dlp، ابزارهای لازم (ffmpeg/deno) و اینکه برای هر پلتفرم اکسترکتور اختصاصی داره یا نه."""
    out = []
    try:
        import yt_dlp
        from yt_dlp.extractor import gen_extractors
        out.append(f"yt-dlp: <b>{yt_dlp.version.__version__}</b>")
        ies = [ie for ie in gen_extractors() if ie.IE_NAME != "generic"]
    except ImportError:
        return "❌ yt-dlp نصب نیست."
    out.append(f"ffmpeg: {'✅' if shutil.which('ffmpeg') else '❌ (بدون اون ادغام تصویر+صدا و mp3 نمیشه)'}")
    js = shutil.which("deno") or shutil.which("node") or shutil.which("bun")
    out.append(f"JS runtime (deno/node برای یوتیوب): {'✅ ' + os.path.basename(js) if js else '❌ یوتیوب بدون اون جواب نمیده!'}")
    out.append(f"کوکی: {'✅' if cookie_file() else '—'} | پراکسی: {'✅' if YTDLP_PROXY else '—'}")
    out.append("")
    for name, url in SAMPLE_URLS:
        hit = next((ie.IE_NAME for ie in ies if ie.suitable(url)), None)
        out.append(f"{'✅' if hit else '❌'} {name}: <code>{url.split('/')[2]}</code> ← {hit or 'اکسترکتور مستقیم نداره'}")
    return "\n".join(out)


# ====================== HTTP کمکی (aiohttp؛ همراه aiogram نصب میشه) ======================
async def _curl_get_text(url: str, timeout: int, headers: dict = None):
    """GET با اثر انگشت TLS مرورگر (curl_cffi). None اگه curl_cffi نیست."""
    if impersonate_target() is None:
        return None
    try:
        from curl_cffi.requests import AsyncSession
    except Exception:
        return None
    try:
        async with AsyncSession(impersonate="chrome", timeout=timeout, proxy=YTDLP_PROXY or None) as s:
            r = await s.get(url, headers=headers or {"Accept-Language": "en-US,en;q=0.9"}, allow_redirects=True)
            return r.status_code, str(r.url), r.text
    except Exception as e:
        log.info("curl_cffi get failed for %s: %r", url, e)
        return None


async def _http_get_text(url: str, timeout: int = None, headers: dict = None):
    """GET متنی. (v22) خطای شبکه یه بار دوباره امتحان میشه و روی ۴۰۳/۴۲۹/۵۰۳ (کلودفلر/محدودیت IP) با اثر انگشت مرورگر تکرار میشه
    (قبلاً aiohttp خام بود و ردیت/توییتر از IP سرور ۴۰۳ می‌گرفتن). خروجی: (کد وضعیت، آدرس نهایی، متن)."""
    import aiohttp
    timeout = timeout or T.val("t_http")
    hdr = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    hdr.update(headers or {})
    res, last = None, None
    for attempt in range(2):
        try:
            async with aiohttp.ClientSession(headers=hdr, timeout=aiohttp.ClientTimeout(total=timeout)) as s:
                async with s.get(url, allow_redirects=True, proxy=YTDLP_PROXY or None) as r:
                    res = (r.status, str(r.url), await r.text())
            break
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            last = e
            await asyncio.sleep(1.5)
    if res is None or res[0] in (403, 429, 503):
        alt = await _curl_get_text(url, timeout, headers)
        if alt is not None and (res is None or alt[0] < 400):
            return alt
    if res is None:
        raise DirectError("network", repr(last)[:200])
    return res


def _http_code_error(status: int) -> "DirectError":
    if status in (404, 410):
        return DirectError("unavailable", f"HTTP {status}")
    if status in (401, 403, 429):
        return DirectError("login", f"HTTP Error {status}: Forbidden")
    if status >= 500:
        return DirectError("network", f"HTTP {status}")
    return DirectError("failed", f"HTTP {status}")


async def _http_download(url: str, dst: str, max_bytes: int, timeout: int = None) -> int:
    import aiohttp
    timeout = timeout or T.val("t_http_dl")
    for attempt in range(2):
        n = 0
        try:
            async with aiohttp.ClientSession(headers={"User-Agent": UA}, timeout=aiohttp.ClientTimeout(total=timeout)) as s:
                async with s.get(url, proxy=YTDLP_PROXY or None) as r:
                    if r.status != 200:
                        raise _http_code_error(r.status)
                    with open(dst, "wb") as f:
                        async for chunk in r.content.iter_chunked(1 << 16):
                            n += len(chunk)
                            if n > max_bytes:
                                raise DirectError("toobig")
                            f.write(chunk)
            return n
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:  # قطعی وسط دانلود: یه بار از اول
            if attempt == 1:
                raise DirectError("network", repr(e)[:200])
            await asyncio.sleep(1.5)
    return 0


# ====================== توییتر / X ======================
_TW_ID = re.compile(r"/status(?:es)?/(\d+)")


async def twitter_media(url: str, work: str, max_bytes: int) -> list:
    """عکس/ویدیوی توییت از API عمومی fxtwitter. -> لیست dict مثل ydl_download (kind: photo | video)."""
    m = _TW_ID.search(urlparse(url).path or "")
    if not m:
        raise DirectError("unsupported")
    tw, media = {}, []
    for api in (f"https://api.fxtwitter.com/status/{m.group(1)}", f"https://api.vxtwitter.com/Twitter/status/{m.group(1)}"):
        try:
            code, _, body = await _http_get_text(api)
            if code == 404:
                raise DirectError("unavailable", "tweet not found")
            if code != 200:
                raise DirectError("failed", f"{api.split('/')[2]} HTTP {code}")
            js = json.loads(body) or {}
        except (ValueError, DirectError) as e:
            if isinstance(e, DirectError) and e.code == "unavailable":
                raise
            log.info("twitter mirror %s failed: %r", api, e)
            continue
        tw = js.get("tweet") or js  # fxtwitter: {"tweet": {...}} | vxtwitter: خودِ دیکشنری
        media = ((tw.get("media") or {}).get("all")) if isinstance(tw.get("media"), dict) else None
        if not media and tw.get("media_extended"):  # قالب vxtwitter
            media = [dict(url=x.get("url"), type={"image": "photo"}.get(x.get("type"), x.get("type")),
                          width=(x.get("size") or {}).get("width"), height=(x.get("size") or {}).get("height"),
                          duration=int((x.get("duration_millis") or 0) / 1000)) for x in tw["media_extended"]]
        if media:
            break
    if not media:
        raise DirectError("empty")
    text = (tw.get("text") or "")[:200]
    out = []
    for i, md in enumerate(media[:10]):
        u, typ = md.get("url"), md.get("type")
        if not u:
            continue
        if typ == "photo":
            dst = os.path.join(work, f"tw_{i}.jpg")
            size = await _http_download(u, dst, max_bytes)
            out.append(dict(path=dst, size=size, kind="photo", thumb=None, title=text if i == 0 else "", performer=None,
                            duration=0, width=int(md.get("width") or 0), height=int(md.get("height") or 0)))
        elif typ in ("video", "gif"):
            dst = os.path.join(work, f"tw_{i}.mp4")
            size = await _http_download(u, dst, max_bytes)
            out.append(dict(path=dst, size=size, kind="video" if typ == "video" else "animation", thumb=None,
                            title=text if i == 0 else "", performer=None, duration=int(md.get("duration") or 0),
                            width=int(md.get("width") or 0), height=int(md.get("height") or 0)))
    if not out:
        raise DirectError("empty")
    return out


# ====================== تیک‌تاک (فال‌بک) ======================
def is_tiktok(url: str) -> bool:
    h = host_of(url)
    return h == "tiktok.com" or h.endswith(".tiktok.com")


async def tiktok_media(url: str, work: str, max_bytes: int) -> list:
    """تیک‌تاک وقتی yt-dlp نتونست (بلاک IP/تغییر صفحه): API عمومی tikwm (ویدیوی بدون واترمارک یا اسلایدشوی عکس)."""
    from urllib.parse import quote
    api = f"https://www.tikwm.com/api/?url={quote(url, safe='')}&hd=1"
    js = {}
    for attempt in range(3):
        code, _, body = await _http_get_text(api)
        if code != 200:
            raise _http_code_error(code)
        try:
            js = json.loads(body) or {}
        except ValueError:
            raise DirectError("failed", "tikwm: bad json")
        if js.get("code") == 0:
            break
        if "limit" in str(js.get("msg", "")).lower() and attempt < 2:  # محدودیت ۱ درخواست در ثانیه‌ی API رایگان
            await asyncio.sleep(1.3)
            continue
        raise DirectError("unavailable" if any(k in str(js.get("msg", "")).lower() for k in ("private", "removed", "not exist", "unavailable"))
                          else "failed", f"tikwm: {str(js.get('msg'))[:120]}")
    data = js.get("data") or {}

    def full(u):
        return ("https://www.tikwm.com" + u) if u and u.startswith("/") else u

    title = (data.get("title") or "")[:200]
    out = []
    if data.get("images"):  # اسلایدشو
        for i, u in enumerate(data["images"][:10]):
            dst = os.path.join(work, f"tt_{i}.jpg")
            size = await _http_download(full(u), dst, max_bytes)
            out.append(dict(path=dst, size=size, kind="photo", thumb=None, title=title if i == 0 else "", performer=None,
                            duration=0, width=0, height=0))
    else:
        src = full(data.get("hdplay") or data.get("play"))
        if not src:
            raise DirectError("failed", "tikwm: no video url")
        dst = os.path.join(work, "tt.mp4")
        size = await _http_download(src, dst, max_bytes)
        out.append(dict(path=dst, size=size, kind="video", thumb=None, title=title, performer=None,
                        duration=int(data.get("duration") or 0), width=0, height=0))
    return out


# ====================== اسپاتیفای ======================
_SP_URL = re.compile(r"open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?(track|album|playlist|artist)/([A-Za-z0-9]{22})")
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def parse_spotify_url(url: str):
    m = _SP_URL.search(url or "")
    return (m.group(1), m.group(2)) if m else None


def _walk(obj, pred):
    """اولین dict تو ساختار تودرتو که pred(d) درست باشه."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if pred(cur):
                return cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def _img_of(ent: dict):
    for key in ("visualIdentity", "coverArt"):
        v = ent.get(key) or {}
        for lst in (v.get("image"), v.get("sources")):
            if isinstance(lst, list) and lst:
                best = max((x for x in lst if isinstance(x, dict) and x.get("url")),
                           key=lambda x: (x.get("maxWidth") or x.get("width") or 0), default=None)
                if best:
                    return best["url"]
    return None


def parse_embed(html: str, kind: str):
    """خروجی: dict(kind, title, cover, tracks=[dict(id,title,artists,duration,cover)])؛ ناموفق -> None."""
    m = _NEXT.search(html or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return None
    ent = _walk(data, lambda d: "trackList" in d and isinstance(d["trackList"], list)) if kind != "track" else None
    if ent is None:
        ent = _walk(data, lambda d: d.get("type") == kind and ("name" in d or "title" in d)) or \
            _walk(data, lambda d: "artists" in d and ("name" in d or "title" in d))
    if not ent:
        return None
    cover = _img_of(ent)
    title = ent.get("name") or ent.get("title") or ""
    tracks = []
    if isinstance(ent.get("trackList"), list):
        for t in ent["trackList"]:
            uri = t.get("uri") or ""
            tid = uri.rsplit(":", 1)[-1] if uri.startswith("spotify:track:") else ""
            if not t.get("title") or not tid:
                continue
            dur = t.get("duration") or 0
            tracks.append(dict(id=tid, title=t["title"], artists=t.get("subtitle") or "", duration=int(dur // 1000 if dur > 10000 else dur),
                               cover=None))
    else:  # تک آهنگ
        arts = ent.get("artists")
        if isinstance(arts, list):
            artists = ", ".join(a.get("name", "") for a in arts if isinstance(a, dict) and a.get("name"))
        else:
            artists = ent.get("subtitle") or ""
        uri = ent.get("uri") or ""
        dur = ent.get("duration") or 0
        tracks.append(dict(id=uri.rsplit(":", 1)[-1] if uri else "", title=title, artists=artists,
                           duration=int(dur // 1000 if dur > 10000 else dur), cover=cover))
    if not tracks:
        return None
    return dict(kind=kind, title=title, cover=cover, tracks=tracks)


async def spotify_resolve(url: str) -> dict:
    """لینک اسپاتیفای (آهنگ/آلبوم/پلی‌لیست/هنرمند) -> فهرست آهنگ‌ها."""
    ref = parse_spotify_url(url)
    if not ref and host_of(url) == "spotify.link":  # لینک کوتاه: ریدایرکت رو دنبال کن
        try:
            _, final, _ = await _http_get_text(url)
            ref = parse_spotify_url(final)
        except Exception as e:
            raise DirectError("failed", f"spotify.link: {e}")
    if not ref:
        raise DirectError("unsupported")
    kind, sid = ref
    try:
        code, _, html = await _http_get_text(f"https://open.spotify.com/embed/{kind}/{sid}")
    except Exception as e:
        raise DirectError("failed", f"spotify embed: {e}")
    if code != 200:
        raise DirectError("failed", f"spotify embed HTTP {code}")
    res = parse_embed(html, kind)
    if not res:
        raise DirectError("failed", "spotify embed: ساختار صفحه قابل خوندن نبود (احتمالاً اسپاتیفای فرمت رو عوض کرده)")
    return res


_BAD_WORDS = ("live", "cover", "remix", "karaoke", "instrumental", "slowed", "sped up", "reverb", "8d", "nightcore",
              "lyrics", "lyric video", "tribute", "reaction")


def score_candidate(c: dict, title: str, artists: str, dur: int) -> float:
    """امتیاز یه نتیجه‌ی یوتیوب برای یه آهنگ اسپاتیفای (بالاتر = بهتر)."""
    t = (c.get("title") or "").lower()
    up = (c.get("uploader") or c.get("channel") or "").lower()
    want = f"{title} {artists}".lower()
    sc = 0.0
    if up.endswith("- topic"):          # کانال خودکارِ «Artist - Topic» = نسخه‌ی رسمی استودیویی
        sc += 6
    if "official audio" in t or "provided to youtube" in t:
        sc += 3
    first_artist = artists.split(",")[0].strip().lower()
    if first_artist and (first_artist in t or first_artist in up):
        sc += 2
    if title.lower() in t:
        sc += 2
    for w in _BAD_WORDS:
        if w in t and w not in want:
            sc -= 4
    cd = c.get("duration") or 0
    if dur and cd:
        diff = abs(cd - dur)
        sc += 4 if diff <= 3 else 2 if diff <= 8 else 0 if diff <= 20 else -6
    return sc


def _search_sync(query: str, title: str, artists: str, dur: int, cancel) -> str:
    try:
        import yt_dlp
    except ImportError:
        raise DirectError("nolib")
    o = base_opts()
    o.update({"extract_flat": "in_playlist", "skip_download": True, "noplaylist": False})
    o["allowed_extractors"] = ["default"]  # جستجو نیاز به extractor یوتیوب داره
    try:
        with yt_dlp.YoutubeDL(o) as ydl:
            info = ydl.extract_info(f"ytsearch6:{query}", download=False)
    except yt_dlp.utils.DownloadError as e:
        raise DirectError(classify_error(str(e)), str(e)[:300])
    cands = [e for e in (info or {}).get("entries") or [] if e and e.get("id")]
    if not cands:
        raise DirectError("failed", f"no youtube match for: {query}")
    best = max(cands, key=lambda c: score_candidate(c, title, artists, dur))
    return best.get("url") if (best.get("url") or "").startswith("http") else f"https://www.youtube.com/watch?v={best['id']}"


def _tag_mp3(path: str, title: str, artist: str, work: str) -> str:
    ff = shutil.which("ffmpeg")
    if not ff or not path.lower().endswith(".mp3"):
        return path
    out = os.path.join(work, "tagged.mp3")
    try:
        r = subprocess.run([ff, "-nostdin", "-y", "-v", "error", "-i", path, "-map", "0:a", "-c", "copy",
                            "-metadata", f"title={title}", "-metadata", f"artist={artist}", out],
                           capture_output=True, timeout=T.val("t_tag"))
        if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0:
            os.replace(out, path)
    except (subprocess.TimeoutExpired, OSError):
        pass
    return path


async def spotify_track(track: dict, work: str, max_bytes: int, cover_url: str = None) -> dict:
    """یه آهنگ اسپاتیفای رو از یوتیوب پیدا و دانلود میکنه. -> dict مثل ydl_download (kind=audio)."""
    title, artists = track["title"], track.get("artists") or ""
    cancel = threading.Event()
    query = f"{artists} - {title}".strip(" -")
    url = await _run_blocking(_search_sync, cancel, query, title, artists, int(track.get("duration") or 0), cancel,
                              timeout=T.val("t_sp_search"))
    try:
        res = await ydl_download(url, work, max_bytes, audio=True)
    except DirectError as e:
        if e.code not in ("login", "failed", "nofile", "private", "unsupported"):
            raise
        # (v21) یوتیوب بلاک/خراب بود: همین آهنگ از ساندکلود (طولش باید نزدیک باشه تا آهنگ دیگه‌ای نباشه)
        want = int(track.get("duration") or 0)
        try:
            alt = os.path.join(work, "sc_alt")
            os.makedirs(alt, exist_ok=True)
            res = await ydl_download(f"scsearch1:{query}", alt, max_bytes, audio=True)
        except DirectError:
            raise e
        if want and res.get("duration") and abs(res["duration"] - want) > 25:
            raise e
    res["title"], res["performer"] = title[:200], (artists or res.get("performer") or "")[:100]
    loop = asyncio.get_running_loop()
    # (v22) ffmpeg (subprocess.run) مستقیم تو async صدا زده میشد و تا تموم‌شدنش کل ربات (پنل، دکمه‌ها، دانلودهای دیگه) فریز میشد
    res["path"] = await loop.run_in_executor(None, _tag_mp3, res["path"], title, artists, work)
    res["size"] = os.path.getsize(res["path"])
    cu = track.get("cover") or cover_url
    if cu:  # کاور اسپاتیفای بهتر از عکس یوتیوبه
        try:
            raw = os.path.join(work, "cover_raw.jpg")
            await _http_download(cu, raw, 5 * 1024 * 1024, timeout=T.val("t_http"))
            th = await loop.run_in_executor(None, to_thumb, raw, os.path.join(work, "cover_tg.jpg"))
            if th:
                res["thumb"] = th
        except Exception as e:
            log.info("cover download failed: %s", e)
    return res


# ====================== ردیت (فال‌بک وقتی yt-dlp نشد: عکس، گالری، گیف، ویدیو) ======================
_RD_ID = re.compile(r"/comments/([a-z0-9]+)", re.I)
_IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def _clean_url(u: str) -> str:
    return (u or "").replace("&amp;", "&")


def _reddit_post(data) -> dict:
    """از جواب JSON ردیت پست رو درمیاره (کراس‌پست رو به پست اصلی دنبال می‌کنه)."""
    try:
        children = data[0]["data"]["children"] if isinstance(data, list) else data["data"]["children"]
        post = children[0]["data"]
    except (KeyError, IndexError, TypeError):
        return {}
    cps = post.get("crosspost_parent_list")
    if isinstance(cps, list) and cps and isinstance(cps[0], dict):
        post = cps[0]
    return post


def reddit_parse(post: dict) -> list:
    """پست ردیت -> لیست مدیا: [dict(type=photo|video|gif, url, audio=None|[urls], w, h, title)]. خالی = مدیایی نیست."""
    out = []
    title = (post.get("title") or "")[:200]
    if post.get("is_gallery") and isinstance(post.get("media_metadata"), dict):
        ids = [i.get("media_id") for i in ((post.get("gallery_data") or {}).get("items") or [])] or list(post["media_metadata"])
        for n, mid in enumerate(ids):
            md = post["media_metadata"].get(mid) or {}
            if md.get("status") not in (None, "valid"):
                continue
            src = md.get("s") or {}
            u = _clean_url(src.get("mp4") or src.get("gif") or src.get("u"))
            if not u:
                continue
            kind = "video" if src.get("mp4") else ("photo" if not src.get("gif") else "video")
            out.append(dict(type=kind, url=u, audio=None, w=int(src.get("x") or 0), h=int(src.get("y") or 0),
                            title=title if n == 0 else ""))
        return out
    rv = ((post.get("secure_media") or {}).get("reddit_video")) or ((post.get("media") or {}).get("reddit_video"))
    if not rv:
        prev = (post.get("preview") or {}).get("reddit_video_preview")  # گیف‌های ردیت (mp4 بی‌صدا)
        rv = prev if isinstance(prev, dict) and prev.get("fallback_url") else None
    if rv and rv.get("fallback_url"):
        vurl = _clean_url(rv["fallback_url"])
        base = vurl.split("?")[0].rsplit("/", 1)[0]
        auds = [f"{base}/DASH_AUDIO_128.mp4", f"{base}/DASH_AUDIO_64.mp4", f"{base}/DASH_audio.mp4"] if not rv.get("is_gif") else None
        out.append(dict(type="video", url=vurl, audio=auds, w=int(rv.get("width") or 0), h=int(rv.get("height") or 0),
                        title=title, duration=int(rv.get("duration") or 0)))
        return out
    u = _clean_url(post.get("url_overridden_by_dest") or post.get("url") or "")
    host = host_of(u)
    if u and (post.get("post_hint") == "image" or urlparse(u).path.lower().endswith(_IMG_EXT)) and \
            (host.endswith("redd.it") or host.endswith("redditmedia.com") or host.endswith("imgur.com")):
        img = (post.get("preview") or {}).get("images") or [{}]
        src = (img[0] or {}).get("source") or {}
        gif = urlparse(u).path.lower().endswith(".gif")
        out.append(dict(type="video" if gif else "photo", url=u, audio=None, w=int(src.get("width") or 0),
                        h=int(src.get("height") or 0), title=title))
    return out


def _merge_av(video: str, audio: str, out: str) -> bool:
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    try:
        r = subprocess.run([ff, "-nostdin", "-y", "-v", "error", "-i", video, "-i", audio, "-map", "0:v:0", "-map", "1:a:0",
                            "-c", "copy", "-movflags", "+faststart", out],
                           capture_output=True, timeout=T.val("t_ffmpeg"))
        return r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0
    except (subprocess.TimeoutExpired, OSError):
        return False


async def _reddit_json(url: str) -> dict:
    """JSON پست ردیت؛ چند آدرس امتحان میشه چون ردیت بعضی IPها رو فقط روی یکی از اونا بلاک میکنه."""
    path = urlparse(url).path or ""
    m = _RD_ID.search(path)
    if not m:
        raise DirectError("unsupported")
    pid = m.group(1)
    cands = [f"https://www.reddit.com/comments/{pid}.json?raw_json=1",
             f"https://old.reddit.com/comments/{pid}.json?raw_json=1",
             f"https://api.reddit.com/comments/{pid}?raw_json=1"]
    last = ""
    for cu in cands:
        try:
            code, _, body = await _http_get_text(cu)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            continue
        if code == 200:
            try:
                post = _reddit_post(json.loads(body))
            except ValueError:
                last = "bad json"
                continue
            if post:
                return post
            last = "empty post"
        else:
            last = f"HTTP {code}"
    raise DirectError("login" if last.startswith("HTTP 4") else "failed", f"reddit json: {last}")


async def reddit_media(url: str, work: str, max_bytes: int) -> list:
    """عکس/گالری/گیف/ویدیوی پست ردیت بدون yt-dlp. -> لیست dict مثل ydl_download (kind: photo | video)."""
    post = await _reddit_json(url)
    media = reddit_parse(post)
    if not media:
        raise DirectError("empty")
    out = []
    for i, md in enumerate(media[:10]):
        if md["type"] == "photo":
            dst = os.path.join(work, f"rd_{i}.jpg")
            size = await _http_download(md["url"], dst, max_bytes)
            out.append(dict(path=dst, size=size, kind="photo", thumb=None, title=md["title"], performer=None,
                            duration=0, width=md["w"], height=md["h"]))
            continue
        vpath = os.path.join(work, f"rd_{i}_v.mp4")
        await _http_download(md["url"], vpath, max_bytes)
        final = vpath
        for au in md.get("audio") or []:
            apath = os.path.join(work, f"rd_{i}_a.mp4")
            try:
                await _http_download(au, apath, max_bytes)
            except DirectError as e:
                if e.code == "toobig":
                    raise
                continue  # این نام فایل صدا نبود؛ بعدی
            merged = os.path.join(work, f"rd_{i}.mp4")
            if await asyncio.get_running_loop().run_in_executor(None, _merge_av, vpath, apath, merged):
                final = merged
            break
        size = os.path.getsize(final)
        if size > max_bytes:
            raise DirectError("toobig")
        out.append(dict(path=final, size=size, kind="video", thumb=None, title=md["title"], performer=None,
                        duration=int(md.get("duration") or 0), width=md["w"], height=md["h"]))
    if not out:
        raise DirectError("empty")
    return out


# ====================== به‌روزرسانی خودکار yt-dlp ======================
# سایت‌ها هر چند هفته API/کلاینت‌شون رو عوض می‌کنن (مثلاً client_id ساندکلود) و نسخه‌ی قدیمی yt-dlp از کار میفته.
# اینجا yt-dlp توی پوشه‌ی DATA_DIR/pylibs به آخرین نسخه آپدیت میشه و بدون ری‌استارت جایگزین میشه.
PYLIBS = os.path.join(DATA_DIR, "pylibs")
_upd_lock = threading.Lock()


def use_updated_ytdlp():
    """اگه قبلاً آپدیت شده، اون نسخه اولویت داره (باید قبل از اولین import yt_dlp صدا زده بشه)."""
    if os.path.isdir(PYLIBS) and PYLIBS not in sys.path:
        sys.path.insert(0, PYLIBS)


def ytdlp_version() -> str:
    try:
        import yt_dlp
        return yt_dlp.version.__version__
    except Exception:
        return ""


def update_ytdlp_sync() -> str:
    """-> «old -> new» اگه آپدیت شد، «» اگه نسخه‌ی جدیدی نبود یا آپدیت ممکن نبود. هیچ‌وقت exception نمیده."""
    if os.getenv("YTDLP_AUTOUPDATE", "1") != "1":
        return ""
    with _upd_lock:
        tmp = PYLIBS + "_new"
        try:
            old = ytdlp_version()
            shutil.rmtree(tmp, ignore_errors=True)
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--no-input", "--disable-pip-version-check",
                                "--target", tmp, "yt-dlp[default]"], capture_output=True, timeout=300)
            if r.returncode != 0:
                log.warning("yt-dlp update failed: %s", (r.stderr or b"")[-300:].decode("utf-8", "ignore"))
                return ""
            chk = subprocess.run([sys.executable, "-c", "import yt_dlp;print(yt_dlp.version.__version__)"],
                                 capture_output=True, timeout=60, env={**os.environ, "PYTHONPATH": tmp})
            new = chk.stdout.decode().strip()
            if chk.returncode != 0 or not new:
                log.warning("yt-dlp update: new copy does not import; keeping the old one")
                return ""
            if new == old:
                return ""
            shutil.rmtree(PYLIBS, ignore_errors=True)
            os.replace(tmp, PYLIBS)
            use_updated_ytdlp()
            for name in [n for n in sys.modules if n == "yt_dlp" or n.startswith("yt_dlp.") or n.startswith("yt_dlp_")]:
                sys.modules.pop(name, None)  # import بعدی نسخه‌ی تازه رو میگیره (دانلودهای در حال اجرا دست‌نخورده میمونن)
            log.info("yt-dlp updated: %s -> %s", old, new)
            return f"{old or '?'} → {new}"
        except Exception as e:
            log.warning("yt-dlp update error: %r", e)
            return ""
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


async def update_ytdlp() -> str:
    return await asyncio.get_running_loop().run_in_executor(None, update_ytdlp_sync)


use_updated_ytdlp()
