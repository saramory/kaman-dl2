"""دانلود مستقیم ویدیو برای بخش +۱۸ با yt-dlp (بدون استفاده از بات منبع).

- فقط دامنه‌هایی که اونر تو پنل تعریف کرده (فهرست مجاز) دانلود میشن؛ extractor عمومی (generic) خاموشه.
- حجم و زمان محدودن؛ دانلود تو thread جدا انجام میشه تا بات قفل نکنه.
"""
import asyncio
import logging
import os
import shutil
import subprocess
import threading

import timing as T

log = logging.getLogger("adult")


class AdultError(Exception):
    """code: nolib | toobig | timeout | failed | nofile"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


class _Stop(Exception):
    pass


_SKIP = (".part", ".ytdl", ".json", ".jpg", ".jpeg", ".webp", ".png", ".vtt", ".srt")


def pick_file(work: str):
    best = None
    for n in os.listdir(work):
        p = os.path.join(work, n)
        if os.path.isfile(p) and not n.lower().endswith(_SKIP):
            if best is None or os.path.getsize(p) > os.path.getsize(best):
                best = p
    return best


def _moov_first(path: str):
    """True = اتم moov قبل از mdat (از همون اول قابل‌پخش)؛ False = moov آخر فایله؛ None = ساختار mp4 قابل‌خوندن نبود."""
    try:
        size = os.path.getsize(path)
        pos, seen_mdat = 0, False
        with open(path, "rb") as f:
            while pos + 8 <= size:
                f.seek(pos)
                hdr = f.read(8)
                sz, typ = int.from_bytes(hdr[:4], "big"), hdr[4:8]
                if sz == 1:  # اندازه‌ی ۶۴بیتی
                    sz = int.from_bytes(f.read(8), "big")
                elif sz == 0:  # تا آخر فایل
                    sz = size - pos
                if typ == b"moov":
                    return not seen_mdat
                if typ == b"mdat":
                    seen_mdat = True
                if sz < 8:
                    return None
                pos += sz
    except OSError:
        return None
    return None


def make_streamable(path: str, work: str, cancel: threading.Event) -> str:
    """فایل رو به mp4 با moov اول (faststart) تبدیل می‌کنه تا تو تلگرام از همون ثانیه‌ی اول قابل‌پخش باشه و لازم نباشه
    کل فایل دانلود بشه. فقط remux (-c copy)؛ دوباره‌انکود نمیشه پس سریعه و کیفیت عوض نمیشه. اگه نشد، فایل اصلی برمی‌گرده."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or cancel.is_set():
        return path
    ext = os.path.splitext(path)[1].lower()
    if ext in (".mp4", ".m4v", ".mov") and _moov_first(path) is True:
        return path  # از قبل درسته
    out = os.path.join(work, "video_fs.mp4")
    cmd = [ffmpeg, "-nostdin", "-y", "-v", "error", "-i", path, "-map", "0:v:0", "-map", "0:a:0?",
           "-sn", "-dn", "-c", "copy", "-movflags", "+faststart", out]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=T.val("t_ffmpeg"))
        ok = r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0
        if not ok:
            log.warning("faststart remux failed: %s", (r.stderr or b"")[-300:].decode("utf-8", "ignore"))
    except (subprocess.TimeoutExpired, OSError) as e:
        log.warning("faststart remux error: %r", e)
        ok = False
    if not ok:
        try:
            os.remove(out)
        except OSError:
            pass
        return path
    final = os.path.join(work, "video.mp4")
    try:
        os.remove(path)
        os.replace(out, final)
    except OSError:
        return out if os.path.isfile(out) else path
    return final


def _base_opts() -> dict:
    return {
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ignoreconfig": True,
        "socket_timeout": T.val("t_socket"),
        "retries": 3,
        "allowed_extractors": ["default", "-generic"],  # فقط extractor مخصوص خود سایت‌ها
    }


def _probe_sync(url: str) -> list:
    """فهرست کیفیت‌های موجود (بدون دانلود): [{"h": 720, "size": 85000000 | None (فقط حجم دقیقِ سایت)}, ...] از کم به زیاد."""
    try:
        import yt_dlp
    except ImportError:
        raise AdultError("nolib")
    try:
        with yt_dlp.YoutubeDL(_base_opts()) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise AdultError("failed", str(e)[:300])
    except Exception as e:  # خطای غیرمنتظره‌ی extractor/شبکه؛ نباید کل دانلود رو بکشه
        raise AdultError("failed", repr(e)[:300])
    info = info or {}
    if info.get("entries"):
        info = next((e for e in info["entries"] if e), None) or {}
    fmts = info.get("formats") or []
    dur = float(info.get("duration") or 0)

    def size_of(f):
        """حجم بایت فقط وقتی خودِ سایت «دقیق» داده باشه (filesize)؛ تخمین (approx / بیت‌ریت×مدت) عمداً حساب نمیشه
        تا چیزی دانلود یا محاسبه نشه و دکمه‌ی سایتایی که حجم ندارن بدون حجم بمونه."""
        if f and f.get("filesize"):
            return int(f["filesize"])
        return None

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
        if f.get("acodec") in (None, "none"):  # ویدیوی بدون صدا: صدا هم باید ترکیب بشه
            if aud:
                fmt += "+" + str(aud["format_id"])
                sz = sz + a_sz if (sz and a_sz is not None) else None  # حجم صدا معلوم نیست → کل حجم هم نامعلوم
            else:
                fmt = None
        avc = str(f.get("vcodec") or "").startswith(("avc", "h264"))
        rank = (avc, sz or 0)  # h264 (قابل‌پخش همه‌جا) بهتره، بعد بزرگ‌تر
        cur = best.get(int(h))
        if cur is None or rank > cur["rank"]:
            best[int(h)] = {"h": int(h), "size": sz, "fmt": fmt, "rank": rank}
    return [{k: v for k, v in best[h].items() if k != "rank"} for h in sorted(best)]


async def probe(url: str) -> list:
    """(v22) از همون موتور مقاومِ directdl استفاده میشه (امپرسونیت مرورگر برای ۴۰۳/کلودفلر، تلاش دوباره، کوکی پنل)."""
    import directdl
    try:
        r = await asyncio.wait_for(directdl.probe(url), T.val("t_adult_probe") + 30)
        return r["options"]
    except asyncio.TimeoutError:
        raise AdultError("timeout")
    except directdl.DirectError as e:
        raise AdultError(e.code, e.detail)


def build_opts(work: str, max_h: int, max_bytes: int, cancel: threading.Event, state: dict, fmt: str = None) -> dict:
    h = int(max_h)

    def hook(d):
        if cancel.is_set():
            state["why"] = "cancel"
            raise _Stop()
        if d.get("status") == "downloading" and (d.get("downloaded_bytes") or 0) > max_bytes:
            state["why"] = "toobig"
            raise _Stop()

    opts = _base_opts()
    opts.update({
        # اول فایل تک‌تکه (بدون نیاز به ffmpeg)، بعد ترکیب تصویر+صدا
        # اگه کاربر کیفیت مشخص زده، دقیقاً همون فرمتی که حجمش کنار دکمه بود دانلود میشه (fmt)؛ بعد حالت‌های جایگزین
        "format": ((f"{fmt}/" if fmt else "") +
                   f"b[height<={h}][ext=mp4]/b[height<={h}]/"
                   f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b"),
        "outtmpl": os.path.join(work, "video.%(ext)s"),
        "merge_output_format": "mp4",
        "restrictfilenames": True,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "max_filesize": max_bytes,
        "progress_hooks": [hook],
    })
    if shutil.which("ffmpeg"):  # خروجی همیشه mp4 (قابل‌پخش تو تلگرام، نه فایل) + شروع سریع پخش
        opts["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}]
        opts["postprocessor_args"] = {"merger": ["-movflags", "+faststart"], "videoremuxer": ["-movflags", "+faststart"]}
    return opts


def _download_sync(url: str, work: str, max_h: int, max_bytes: int, cancel: threading.Event, fmt: str = None) -> dict:
    try:
        import yt_dlp
    except ImportError:
        raise AdultError("nolib")
    state = {}
    try:
        with yt_dlp.YoutubeDL(build_opts(work, max_h, max_bytes, cancel, state, fmt)) as ydl:
            info = ydl.extract_info(url, download=True)
    except _Stop:
        raise AdultError("toobig" if state.get("why") == "toobig" else "timeout")
    except yt_dlp.utils.DownloadError as e:
        msg = str(e)
        if "larger than" in msg.lower():
            raise AdultError("toobig")
        raise AdultError("failed", msg[:300])
    except AdultError:
        raise
    except Exception as e:
        raise AdultError("failed", repr(e)[:300])
    info = info or {}
    if info.get("entries"):  # پلی‌لیست: فقط اولی
        info = next((e for e in info["entries"] if e), None) or {}
    path = None
    for rd in info.get("requested_downloads") or []:
        if rd.get("filepath") and os.path.isfile(rd["filepath"]):
            path = rd["filepath"]
    path = path or pick_file(work)
    if not path:
        raise AdultError("nofile")
    path = make_streamable(path, work, cancel)  # moov اول فایل: تو تلگرام بدون دانلود کامل پخش میشه
    size = os.path.getsize(path)
    if size > max_bytes:
        raise AdultError("toobig")
    return dict(path=path, size=size, title=(info.get("title") or "")[:200],
                duration=int(info.get("duration") or 0), width=int(info.get("width") or 0),
                height=int(info.get("height") or 0))


async def download(url: str, work: str, max_h: int, max_bytes: int, fmt: str = None) -> dict:
    """(v22) قبلاً اینجا یه yt-dlp جدا بود که روی ۴۰۳ (اسپنگ‌بنگ/کلودفلر) هیچ‌کاری نمی‌کرد، کوکی نداشت، تلاش دوباره نداشت و
    سقف حجم رو بی‌صدا رد می‌کرد؛ حالا همون موتور directdl.ydl_download استفاده میشه."""
    import directdl
    try:
        r = await asyncio.wait_for(directdl.ydl_download(url, work, max_bytes, False, max_h, fmt), T.val("t_adult"))
    except asyncio.TimeoutError:
        raise AdultError("timeout")
    except directdl.DirectError as e:
        raise AdultError(e.code, e.detail)
    return dict(path=r["path"], size=r["size"], title=r["title"], duration=r["duration"], width=r["width"], height=r["height"])
