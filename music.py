"""🎵 آهنگ‌یاب (v19).

- `/search اسم آهنگ` (یا متن ساده تو پیوی): جستجو تو یوتیوب، ساندکلود، اسپاتیفای (با کلید) و Deezer ← لیست دکمه‌های رنگی ← دانلود
- روی لینک / ویدیو / ویس / آهنگ ریپلای کن و `/search` (یا `/search@بات`) بزن ← آهنگ شناسایی میشه (Shazam / AudD) ← لیست دانلود
  (آهنگ پیدا نشد ← پیام «پیدا نشد» + دکمه‌ی «دریافت صدای ویدیو»)
- تو پیوی ویدیو/ویس/آهنگ بفرستی خودکار شناسایی میشه (از پنل قابل خاموش‌کردنه)
- حالت اینلاین: `@بات اسم آهنگ` (تو BotFather باید /setinline روشن باشه)
- همه‌ی متن‌ها و رنگ دکمه‌ها از پنل ← 🎵 آهنگ‌یاب قابل تغییرن.
"""
import asyncio
import base64
import hashlib
import html as H
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Optional
from urllib.parse import quote

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramServerError
from aiogram.types import (CallbackQuery, InlineQuery, InlineQueryResultArticle, InlineQueryResultCachedAudio,
                           InputTextMessageContent, Message)

import directdl
import handlers as HD
import timing as T
from config import AUDD_TOKEN, SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, TMP_DIR, YTDLP_PROXY
from db import db
from i18n import ctx_lang, t, tr
from routes import is_spotify
from ui import (PENDING, ad_rows, alert_owner, btn, ephemeral, fail_status, is_owner, join_rows, kb, notify_owners, pending_put,
                release_live, rp_of, safe_delete, send_animated, spawn, start_loading, stop_task)
from userbot import Item, userbot
from utils import msg_link, cache_key, extract_urls, fill, now_local, platform_of, strip_tags

log = logging.getLogger("music")
router = Router()

SRC_KEYS = ("sp", "dz", "yt", "sc")   # ترتیب نمایش تو لیست (کاتالوگ‌های تمیز اول)
SRC_LABEL = {"yt": "YouTube", "sc": "SoundCloud", "sp": "Spotify", "dz": "Deezer"}
SRC_ICON = {"yt": "▶️", "sc": "☁️", "sp": "🎧", "dz": "🎶"}
TG_DL_LIMIT = 20 * 1024 * 1024        # سقف دانلود فایل از تلگرام برای ربات

LAST_MUSIC: dict = {}                 # uid -> زمان آخرین جستجو/شناسایی (کولداون)
LAST_Q: dict = {}                     # uid -> آخرین متن اینلاین (برای نادیده‌گرفتن تایپ‌های وسط)
ACTIVE: set = set()                   # (chat_id, token): دانلودِ در حال انجام (جلوگیری از دوبار کلیک)
_cleanup_n = [0]


class MusicError(Exception):
    """code: nokeys | nolib | timeout | failed | noaudio | login"""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


# ====================== کمکی‌ها ======================
def fmt_dur(sec) -> str:
    sec = int(sec or 0)
    if sec <= 0:
        return ""
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def res_token(r: dict) -> str:
    return hashlib.sha1(f"{r['src']}|{r.get('id') or r.get('url')}".encode()).hexdigest()[:12]


def label_of(r: dict, tpl: str) -> str:
    """متن دکمه‌ی یه نتیجه از قالب پنل ({title} {artist} {dur} {src} {icon})."""
    title, artist = r["title"], r.get("artist") or ""
    if artist and artist.lower() in title.lower():  # «Masih - Goli» و خواننده‌ی Masih: دوبار نیاد
        artist = ""
    text = (tpl or "{title} — {artist}")
    for k, v in (("{icon}", SRC_ICON.get(r["src"], "🎵")), ("{src}", SRC_LABEL.get(r["src"], "")),
                 ("{dur}", fmt_dur(r.get("dur"))), ("{artist}", artist), ("{title}", title)):
        text = text.replace(k, v)
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"\s{2,}", " ", text).strip(" \t-–—|·:,/•")
    return (text or title)[:64]


def fill_text(tpl: str, **kw) -> str:
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", H.escape(str(v or "")))
    return tpl


def norm_key(s: str) -> str:
    return re.sub(r"[\W_]+", "", (s or "").lower())


async def sources_on() -> list:
    return [k for k in SRC_KEYS if await db.gb("music_src_" + k)]


async def save_results(results: list):
    now = int(time.time())
    for r in results:
        r["tok"] = res_token(r)
        await db.c.execute("INSERT OR REPLACE INTO music_res(token,data,ts) VALUES(?,?,?)",
                           (r["tok"], json.dumps(r, ensure_ascii=False), now))
    await db.c.commit()
    _cleanup_n[0] += 1
    if _cleanup_n[0] % 25 == 0:  # نتیجه‌های قدیمی‌تر از ۳۰ روز پاک بشن
        await db.x("DELETE FROM music_res WHERE ts<?", now - 30 * 86400)


async def load_res(tok: str) -> Optional[dict]:
    row = await db.one("SELECT data FROM music_res WHERE token=?", tok)
    if not row:
        return None
    try:
        return json.loads(row[0])
    except ValueError:
        return None


# ====================== جستجوی فارسی ======================
_FA_FIX = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "ؤ": "و", "أ": "ا", "إ": "ا", "ٱ": "ا",
                         "\u200c": " ", "\u200f": "", "\u200e": "", "\u202a": "", "\u202b": "", "\u202c": "", "\u2066": "",
                         "\u2067": "", "\u2068": "", "\u2069": "", "ـ": ""})
_DIAC = re.compile("[\u064b-\u065f\u0670\u06d6-\u06ed]")  # اعراب و علامت‌ها
_FA_LAT = {"ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ث": "s", "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d",
           "ذ": "z", "ر": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "a",
           "غ": "gh", "ف": "f", "ق": "gh", "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "و": "v", "ه": "h", "ی": "i",
           "ء": "", "ئ": "i", "‌": " "}


def norm_query(q: str) -> str:
    """متن جستجو: حروف عربی ← فارسی، حذف اعراب/کاراکترهای نامرئی، فاصله‌ی اضافه."""
    q = _DIAC.sub("", (q or "").translate(_FA_FIX))
    return re.sub(r"\s+", " ", q).strip()


def is_persian(q: str) -> bool:
    return bool(re.search("[\u0600-\u06ff]", q or ""))


def fa_to_latin(q: str) -> str:
    """رونویسی ساده‌ی فارسی به لاتین (گل خشخاش → gl khshkhash)؛ فقط وقتی جستجوی فارسی هیچی نداد امتحان میشه."""
    out = "".join(_FA_LAT.get(c, c) for c in q)
    return re.sub(r"\s+", " ", out).strip()


# ====================== گزارش برای ادمین‌ها ======================
async def report_owners(bot, user, header: str, platform: str, label: str, value: str, chat=None, msg_id: int = 0):
    """مثل گزارش دانلود لینک‌ها: وقتی کسی تو پیوی بات آهنگ می‌خواد، اونرها می‌فهمن چی و کی."""
    if user is None or user.id == HD.ANON_ADMIN or is_owner(user.id) or not await db.gb("notify_dl"):
        return
    uname = f"@{H.escape(user.username)}" if getattr(user, "username", None) else "ندارد"
    lines = [header, "┄┄┄┄┄┄┄┄┄┄┄┄",
             f'👤 نام: <a href="tg://user?id={user.id}">{H.escape(user.full_name or "—")}</a>',
             f"🔖 یوزرنیم: {uname}", f"🆔 آیدی عددی: <code>{user.id}</code>",
             f"🌐 پلتفرم: <code>{H.escape(platform)}</code>", f"{label} {H.escape(value)}"]
    if chat is not None and getattr(chat, "type", "private") != "private":  # (v22) درخواست‌های گروه هم گزارش میشن
        gun = f" @{H.escape(chat.username)}" if getattr(chat, "username", None) else ""
        lines.append(f"👥 گروه: <b>{H.escape(chat.title or '—')}</b>{gun} (<code>{chat.id}</code>)")
        ml = msg_link(chat, msg_id)
        if ml:
            lines.append(f"📌 پیام: {H.escape(ml)}")
    lines.append("🕐 " + now_local().strftime("%Y/%m/%d  %H:%M"))
    await notify_owners(bot, "\n".join(lines))


async def delete_later(bot, chat_id: int, mid: int, sec: int):
    if sec <= 0:
        return
    await asyncio.sleep(sec)
    await safe_delete(bot, chat_id, mid)


async def music_err_text(code: str, lang: str) -> str:
    """متن خطای دانلود/شناسایی آهنگ از روی علت. «بلاک» متن جدا و قابل‌ویرایش خودش رو داره (پنل ← آهنگ‌یاب ← متن‌ها)."""
    return await HD.audio_err_text(code, lang)


async def err_msg(bot, status, text: str):
    """متن خطای آهنگ‌یاب (از پنل قابل‌ویرایش) و بعد از «زمان حذف خطا» (پنل؛ ۰ = پاک نشه) خودش پاک میشه."""
    if not status:
        return
    ok = await fail_status(status, text)
    ttl = await db.gi("music_err_ttl", 0, 3600)
    if ok and ttl:
        spawn(delete_later(bot, status.chat.id, status.message_id, ttl))


# ====================== جستجو ======================
def _from_entry(src: str, e: dict) -> Optional[dict]:
    """یه نتیجه‌ی yt-dlp (extract_flat) -> dict استاندارد. ساندکلود گاهی عنوان نداره؛ از اسلاگ لینک ساخته میشه."""
    if not e:
        return None
    url = e.get("url") or e.get("webpage_url") or ""
    vid = str(e.get("id") or "")
    if src == "yt":
        if not vid or len(vid) != 11:
            return None
        url = f"https://www.youtube.com/watch?v={vid}"
    elif not url.startswith("http"):
        return None
    title = (e.get("track") or e.get("title") or "").strip()
    artist = (e.get("artist") or e.get("uploader") or e.get("channel") or "").strip()
    if not title and src == "sc":
        parts = [p for p in url.split("?")[0].split("/")[3:] if p]
        if len(parts) >= 2:
            title = parts[1].replace("-", " ").replace("_", " ").title()
            artist = artist or parts[0].replace("-", " ").replace("_", " ")
    if not title:
        return None
    artist = re.sub(r"\s*-\s*Topic$", "", artist)
    thumb = e.get("thumbnail")
    if not thumb and isinstance(e.get("thumbnails"), list) and e["thumbnails"]:
        thumb = (e["thumbnails"][-1] or {}).get("url")
    return dict(src=src, id=vid or url, url=url, title=title[:200], artist=artist[:100],
                dur=int(e.get("duration") or 0), thumb=thumb or "", cover="")


def _ytdlp_search_sync(prefix: str, q: str, n: int) -> list:
    try:
        import yt_dlp
    except ImportError:
        raise directdl.DirectError("nolib")
    o = directdl.base_opts()
    o.update({"extract_flat": "in_playlist", "skip_download": True, "noplaylist": False})
    o["allowed_extractors"] = ["default"]  # جستجو extractor مخصوص خود سایت رو می‌خواد (generic خاموشه)
    try:
        with yt_dlp.YoutubeDL(o) as ydl:
            info = ydl.extract_info(f"{prefix}{n}:{q}", download=False)
    except yt_dlp.utils.DownloadError as e:
        raise directdl.DirectError(directdl.classify_error(str(e)), str(e)[:300])
    except Exception as e:
        raise directdl.DirectError("failed", repr(e)[:300])
    return [e for e in (info or {}).get("entries") or [] if e]


async def _http_json(method: str, url: str, **kw):
    import aiohttp
    timeout = aiohttp.ClientTimeout(total=T.val("t_music_search"))
    async with aiohttp.ClientSession(timeout=timeout, headers={"User-Agent": directdl.UA}) as s:
        async with s.request(method, url, proxy=YTDLP_PROXY or None, **kw) as r:
            data = await r.json(content_type=None)
            return r.status, data


_SP = {"tok": "", "exp": 0.0}


async def _spotify_search(q: str, n: int) -> list:
    if not (SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET):
        raise MusicError("nokeys")
    if not _SP["tok"] or time.time() > _SP["exp"] - 30:
        auth = base64.b64encode(f"{SPOTIFY_CLIENT_ID}:{SPOTIFY_CLIENT_SECRET}".encode()).decode()
        code, js = await _http_json("POST", "https://accounts.spotify.com/api/token",
                                    data={"grant_type": "client_credentials"}, headers={"Authorization": f"Basic {auth}"})
        if code != 200 or not isinstance(js, dict) or "access_token" not in js:
            raise MusicError("failed", f"spotify token HTTP {code}")
        _SP["tok"], _SP["exp"] = js["access_token"], time.time() + int(js.get("expires_in") or 3000)
    code, js = await _http_json("GET", "https://api.spotify.com/v1/search",
                                params={"q": q, "type": "track", "limit": str(max(1, min(n, 10)))},
                                headers={"Authorization": f"Bearer {_SP['tok']}"})
    if code == 401:
        _SP["tok"] = ""
    if code != 200 or not isinstance(js, dict):
        raise MusicError("failed", f"spotify search HTTP {code}")
    out = []
    for tk in ((js.get("tracks") or {}).get("items") or []):
        if not tk or not tk.get("id") or not tk.get("name"):
            continue
        imgs = (tk.get("album") or {}).get("images") or []
        cover = imgs[0].get("url") if imgs else ""
        out.append(dict(src="sp", id=tk["id"], url=(tk.get("external_urls") or {}).get("spotify", ""),
                        title=tk["name"][:200], artist=", ".join(a.get("name", "") for a in tk.get("artists") or [])[:100],
                        dur=int((tk.get("duration_ms") or 0) // 1000), thumb=cover or "", cover=cover or ""))
    return out


async def _deezer_search(q: str, n: int) -> list:
    code, js = await _http_json("GET", "https://api.deezer.com/search", params={"q": q, "limit": str(max(1, min(n, 25)))})
    if code != 200 or not isinstance(js, dict):
        raise MusicError("failed", f"deezer HTTP {code}")
    if js.get("error"):
        raise MusicError("failed", f"deezer: {str(js['error'])[:120]}")
    out = []
    for tk in js.get("data") or []:
        if not tk or not tk.get("id") or not tk.get("title"):
            continue
        alb = tk.get("album") or {}
        cover = alb.get("cover_big") or alb.get("cover_medium") or ""
        out.append(dict(src="dz", id=str(tk["id"]), url=tk.get("link") or "", title=tk["title"][:200],
                        artist=((tk.get("artist") or {}).get("name") or "")[:100], dur=int(tk.get("duration") or 0),
                        thumb=alb.get("cover_medium") or cover, cover=cover))
    return out


async def search_source(k: str, q: str, n: int) -> list:
    """نتیجه‌های یه منبع. خطا: MusicError."""
    try:
        if k in ("yt", "sc"):
            entries = await directdl._run_blocking(_ytdlp_search_sync, threading.Event(),
                                                   "ytsearch" if k == "yt" else "scsearch", q, n,
                                                   timeout=T.val("t_music_search"))
            return [r for r in (_from_entry(k, e) for e in entries) if r]
        if k == "sp":
            return await asyncio.wait_for(_spotify_search(q, n), T.val("t_music_search"))
        if k == "dz":
            return await asyncio.wait_for(_deezer_search(q, n), T.val("t_music_search"))
    except MusicError:
        raise
    except directdl.DirectError as e:
        raise MusicError(e.code, e.detail)
    except asyncio.TimeoutError:
        raise MusicError("timeout")
    except Exception as e:
        raise MusicError("failed", repr(e)[:300])
    raise MusicError("failed", "unknown source")


_BAD_WORDS = ("cover", "karaoke", "instrumental", "slowed", "sped up", "speed up", "reverb", "8d", "nightcore", "remix", "reaction",
              "tutorial", "lyric video", "lyrics video", "full album", "mashup", "bass boosted", "کاور", "ریمیکس", "کارائوکه", "کارآوکه",
              "اسلو", "بی کلام", "بی‌کلام", "مشاپ")
_TOK = re.compile(r"[^\W_]+", re.U)


def _tokens(s: str) -> set:
    return {t for t in _TOK.findall(norm_query(s).lower()) if len(t) > 1 or t.isdigit()}


def relevance(q: str, r: dict) -> float:
    """(v24) امتیاز شباهت نتیجه به متن جستجو: پوشش کلمه‌ها (عنوان+خواننده)، تطبیق دقیق، جریمه‌ی کاور/ریمیکس/کارائوکه/اسلو (مگه اینکه
    خودِ کاربر نوشته باشه)، طول منطقی آهنگ و منبع‌های متادیتای تمیز (اسپاتیفای/دیزر)."""
    qt = _tokens(q)
    if not qt:
        return 0.0
    title, artist = r.get("title") or "", r.get("artist") or ""
    full = _tokens(title + " " + artist)
    s = 10.0 * len(qt & full) / len(qt) + 3.0 * len(qt & _tokens(title)) / len(qt)
    qk, tk, fk = norm_key(q), norm_key(title), norm_key(title + artist)
    if qk and qk in fk:
        s += 4
    elif tk and len(tk) > 2 and tk in qk:
        s += 2
    ql, tl = q.lower(), (title + " " + artist).lower()
    for w in _BAD_WORDS:
        if w in tl and w not in ql:
            s -= 3
    d = r.get("dur") or 0
    if 100 <= d <= 450:
        s += 1
    elif d > 600:
        s -= 2
    if r.get("src") in ("sp", "dz"):
        s += 1.5
    elif r.get("src") == "yt" and re.search(r"official (audio|video)|\bvevo\b", tl):
        s += 0.5
    return s


async def search_all(query: str, total: int, sources: list = None, _retry: bool = False):
    """همه‌ی منبع‌های روشن به‌صورت موازی؛ نتیجه‌ها بر اساس شباهت به متن جستجو مرتب میشن (v24؛ قبلاً فقط نوبتی بود) و تکراری‌ها حذف میشن.
    -> (results, {منبع: MusicError})."""
    srcs = sources or await sources_on()
    if not srcs:
        return [], {}
    q = norm_query(query)
    per = max(8, math.ceil(total / len(srcs)) + 6)
    outs = await asyncio.gather(*(search_source(k, q, per) for k in srcs), return_exceptions=True)
    max_dur = await db.gi("music_max_min", 0, 600) * 60
    errors, lists = {}, []
    for k, o in zip(srcs, outs):
        if isinstance(o, BaseException):
            if isinstance(o, asyncio.CancelledError):
                raise o
            errors[k] = o if isinstance(o, MusicError) else MusicError("failed", repr(o)[:200])
            log.warning("music search %s failed: %s", k, errors[k].detail or errors[k].code)
            continue
        lists.append([r for r in o if not (r["dur"] and (r["dur"] < 20 or (max_dur and r["dur"] > max_dur)))])
    flat, i = [], 0  # اول نوبتی (ترتیب پایه)، بعد sort پایدار با امتیاز
    while any(i < len(l) for l in lists):
        for l in lists:
            if i < len(l):
                flat.append(l[i])
        i += 1
    flat.sort(key=lambda r: -relevance(q, r))
    seen, results = set(), []
    for r in flat:
        key = norm_key(r["title"]) + "|" + norm_key(r.get("artist", ""))[:12]
        if key not in seen:
            seen.add(key)
            results.append(r)
        if len(results) >= total:
            break
    if not results and is_persian(q) and not _retry and len(errors) < len(srcs):
        return await search_all(fa_to_latin(q), total, srcs, _retry=True)  # فارسی چیزی نداد؛ یه بار با رونویسی لاتین
    if results:
        await save_results(results)
    return results, errors


# ====================== دکمه‌های لیست ======================
async def list_rows(token: str, results: list, page: int, per: int, lang: str, audio_tok: str = None):
    tpl = await db.get("music_btn_tpl")
    start = page * per
    rows = []
    for r in results[start:start + per]:
        rows.append([btn(label_of(r, tpl), f"ms:{r['tok']}", color=await db.get("music_c_" + r["src"]))])
    nav = []
    if page > 0:
        nav.append(btn(await tr("music_prev_btn", lang), f"mm:{token}:{page - 1}", color=await db.get("music_c_prev")))
    if start + per < len(results):
        nav.append(btn(await tr("music_more_btn", lang), f"mm:{token}:{page + 1}", color=await db.get("music_c_more")))
    if nav:
        rows.append(nav)
    if audio_tok:
        rows.append([btn(await tr("music_audio_btn_text", lang), f"ma:{audio_tok}", color=await db.get("music_c_audio"))])
    return rows


async def send_list(bot, ctx: dict, query: str, results: list, text: str, audio_tok: str = None):
    lang = ctx["lang"]
    per = await db.gi("music_count", 3, 16)
    token = pending_put(dict(kind="music", ctx=dict(ctx), q=query, results=results, per=per, audio_tok=audio_tok, mid=None))
    markup = kb(await list_rows(token, results, 0, per, lang, audio_tok))
    kw = dict(reply_markup=markup, reply_parameters=rp_of(ctx["reply_id"]), message_thread_id=ctx["thread"])
    try:
        msg = await bot.send_message(ctx["chat_id"], text, **kw)
    except TelegramBadRequest:
        msg = await bot.send_message(ctx["chat_id"], strip_tags(text), parse_mode=None, **kw)
    PENDING[token]["mid"] = msg.message_id
    return msg


async def preview_rows(lang: str):
    """نمونه‌ی لیست برای «👁 پیش‌نمایش» پنل (دکمه‌ها فقط نمایشی‌ان)."""
    sample = [dict(src="sp", title="Goli", artist="Masih", dur=195, tok="preview"),
              dict(src="yt", title="Gole Khoshk — Majid Kharatha", artist="Majid Kharatha", dur=228, tok="preview"),
              dict(src="sc", title="Saboori", artist="Mohsen Chavoshi", dur=251, tok="preview"),
              dict(src="dz", title="Gule Khushboo", artist="Hamed Akbari", dur=204, tok="preview"),
              dict(src="yt", title="Harmophonic", artist="Gol Khashkhash", dur=187, tok="preview")]
    rows = await list_rows("preview", sample * 2, 0, 5, lang, "preview")
    return rows


# ====================== دسترسی و محدودیت‌ها ======================
async def gate(bot, user, chat_id: int, private: bool, lang: str, cool: bool = True, limit: bool = False):
    """None = اجازه هست | (متن, کیبورد) = رد شد (متن خالی = ساکت)."""
    if not await db.gb("music_on"):
        return ("", None)
    scope = await db.get("music_scope")
    if (scope == "pv" and not private) or (scope == "grp" and private):
        return ("", None)
    uid = user.id
    if uid == HD.ANON_ADMIN:
        return None
    if not is_owner(uid):
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if row and row[0]:
            return (await tr("msg_ban", lang) if private else "", None)
        if not await db.gb("enabled"):
            return (await tr("msg_off", lang) if private else "", None)
    if not private:
        crow = await db.one("SELECT enabled FROM chats WHERE id=?", chat_id)
        if crow and not crow[0]:
            return ("", None)
    if is_owner(uid):
        return None
    missing = await HD.check_join(bot, uid)
    if missing:
        return (await tr("msg_join", lang), kb(await join_rows(missing, lang)))
    if limit:
        lim = await db.gi("daily_limit", 0, 100000)
        if lim:
            n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid, int(time.time()) - 86400))[0]
            if n >= lim:
                return ((await tr("msg_limit", lang)).replace("{n}", str(lim)), None)
    if cool:
        cd = await db.gi("music_cd", 0, 3600)
        wait = LAST_MUSIC.get(uid, 0) + cd - time.time()
        if wait > 0:
            return ((await tr("msg_wait", lang)).replace("{sec}", str(int(wait) + 1)), None)
        LAST_MUSIC[uid] = time.time()
        HD.prune(LAST_MUSIC)
    return None


async def reject(bot, m: Message, rej, private: bool):
    text, markup = rej
    if not text:
        return
    if private or markup:
        await m.reply(text, reply_markup=markup)
    else:
        await ephemeral(bot, m.chat.id, text, m.message_id, m.message_thread_id if m.is_topic_message else None)


def mk_ctx_msg(m: Message, lang: str) -> dict:
    ctx = HD.mkctx(m)
    ctx["lang"] = lang
    ctx["user"] = m.from_user
    ctx["chat"] = m.chat
    return ctx


async def report_ctx(bot, ctx: dict, header: str, platform: str, label: str, value: str):
    """گزارش برای اونرها (پیوی و گروه، مثل گزارش دانلود لینک‌ها)."""
    if ctx.get("user"):
        await report_owners(bot, ctx["user"], header, platform, label, value, chat=ctx.get("chat"), msg_id=ctx.get("reply_id") or 0)


async def report_pick(bot, ctx: dict, r: dict):
    await report_ctx(bot, ctx, "🎵 <b>درخواست دانلود آهنگ</b>", "music:" + r["src"], "🎵",
                     f"{r['title']}" + (f" — {r['artist']}" if r.get("artist") else "") + (f"\n🔗 {r['url']}" if r.get("url") else ""))


# ====================== شناسایی آهنگ ======================
def media_of(m: Optional[Message]) -> Optional[dict]:
    """ویس / آهنگ / ویدیو / ویدیو‌مسیج / فایل صوتی-تصویری یه پیام. -> dict(kind, fid, size, dur) یا None."""
    if not m:
        return None
    for kind in ("voice", "audio", "video", "video_note"):
        obj = getattr(m, kind, None)
        if obj:
            return dict(kind=kind, fid=obj.file_id, size=obj.file_size or 0, dur=getattr(obj, "duration", 0) or 0,
                        title=(getattr(obj, "title", None) or "").strip(), performer=(getattr(obj, "performer", None) or "").strip())
    d = m.document
    if d and (d.mime_type or "").startswith(("audio/", "video/")):
        return dict(kind="video" if d.mime_type.startswith("video/") else "audio", fid=d.file_id, size=d.file_size or 0, dur=0)
    return None


async def url_of(msg: Optional[Message]) -> Optional[str]:
    if not msg:
        return None
    domains = [d for d in (await db.get("domains")).split(",") if d]
    for u in extract_urls(msg.text or msg.caption or "", msg.entities or msg.caption_entities):
        if platform_of(u, domains):
            return u
    return None


def _run(cmd: list, timeout: int) -> bool:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _duration(path: str) -> float:
    fp = shutil.which("ffprobe")
    if not fp:  # بدون ffprobe (مثلاً ffmpeg پکیجی): مدت‌زمان رو از خروجی خود ffmpeg می‌خونیم
        ff = shutil.which("ffmpeg")
        if not ff:
            return 0.0
        try:
            r = subprocess.run([ff, "-nostdin", "-hide_banner", "-i", path], capture_output=True, timeout=30, text=True)
            mm = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
            return int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + float(mm.group(3)) if mm else 0.0
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return 0.0
    try:
        r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, timeout=30, text=True)
        return float((r.stdout or "0").strip().split("\n")[0] or 0)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return 0.0


def _mean_volume(path: str) -> float:
    """میانگین بلندی صدا (dB)؛ تکه‌ی تقریباً ساکت به شناسایی داده نمیشه."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return 0.0
    try:
        r = subprocess.run([ff, "-nostdin", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, timeout=60, text=True)
        mm = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr or "")
        return float(mm.group(1)) if mm else 0.0
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return 0.0


def make_clips(src: str, work: str, variant: int = 0) -> list:
    """(v24) variant 0: تا ۵ تکه‌ی ۱۵ ثانیه‌ای از جاهای مختلف فایل (٪۰، ۲۰، ۴۰، ۶۰، ۸۵) با بلندکردن خودکار صدای کم.
    variant 1 (تلاش دوم اگه پیدا نشد): تکه‌های ۲۰ ثانیه‌ای از نقطه‌های دیگه (٪۱۰، ۳۰، ۵۰، ۷۰) با نویزگیر (afftdn) و فیلتر باند صدا؛
    تکه‌های ساکت حذف میشن."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise MusicError("nolib", "ffmpeg نصب نیست")
    dur = _duration(src)
    L = 20 if variant else 15
    fr = (0.1, 0.3, 0.5, 0.7) if variant else (0, 0.2, 0.4, 0.6, 0.85)
    if dur and dur <= L + 2:
        offsets = [0]
    elif dur:
        span = max(0.0, dur - L)
        offsets = sorted({int(span * f) for f in fr})
    else:
        offsets = [5, 25, 50] if variant else [0, 20, 45]
    af = ("highpass=f=80,lowpass=f=9000,afftdn=nf=-25,dynaudnorm=f=150:g=15" if variant else "highpass=f=60,dynaudnorm=f=150:g=15")
    clips = []
    for i, off in enumerate(offsets[:5]):
        out = os.path.join(work, f"clip{variant}_{i}.wav")
        ok = _run([ff, "-nostdin", "-y", "-v", "error", "-ss", str(off), "-t", str(L), "-i", src, "-vn", "-ac", "1",
                   "-ar", "44100", "-af", af, "-c:a", "pcm_s16le", out], 120)
        if ok and os.path.isfile(out) and os.path.getsize(out) > 40000 and _mean_volume(out) > -55:
            clips.append(out)
    return clips


def to_mp3(src: str, dst: str) -> bool:
    ff = shutil.which("ffmpeg")
    return bool(ff) and _run([ff, "-nostdin", "-y", "-v", "error", "-i", src, "-vn", "-c:a", "libmp3lame", "-q:a", "3", dst], 300) \
        and os.path.isfile(dst) and os.path.getsize(dst) > 0


_SHZ = None


async def _shazam(path: str) -> Optional[dict]:
    global _SHZ
    try:
        from shazamio import Shazam
    except Exception as e:  # نصب نیست یا وابستگی‌ها ناسازگارن
        raise MusicError("nolib", f"shazamio: {e!r}"[:200])
    if _SHZ is None:
        _SHZ = Shazam()
    fn = getattr(_SHZ, "recognize", None) or getattr(_SHZ, "recognize_song", None)  # نسخه‌ی جدید / قدیم
    if fn is None:
        raise MusicError("nolib", "shazamio: API ناشناخته")
    try:
        out = await asyncio.wait_for(fn(path), T.val("t_music_recog"))
    except asyncio.TimeoutError:
        raise MusicError("timeout")
    except Exception as e:
        raise MusicError("failed", f"shazam: {e!r}"[:200])
    tk = (out or {}).get("track") or {}
    if not tk.get("title"):
        return None
    return dict(title=tk["title"], artist=tk.get("subtitle") or "", cover=((tk.get("images") or {}).get("coverart") or ""))


async def _audd(path: str) -> Optional[dict]:
    if not AUDD_TOKEN:
        raise MusicError("nolib", "AUDD_TOKEN تنظیم نشده")
    import aiohttp
    try:
        with open(path, "rb") as f:
            data = f.read()
        form = aiohttp.FormData()
        form.add_field("api_token", AUDD_TOKEN)
        form.add_field("file", data, filename="clip.wav", content_type="audio/wav")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=T.val("t_music_recog"))) as s:
            async with s.post("https://api.audd.io/", data=form, proxy=YTDLP_PROXY or None) as r:
                js = await r.json(content_type=None)
    except asyncio.TimeoutError:
        raise MusicError("timeout")
    except Exception as e:
        raise MusicError("failed", f"audd: {e!r}"[:200])
    res = js.get("result") if isinstance(js, dict) else None
    if isinstance(res, dict) and res.get("title"):
        return dict(title=res["title"], artist=res.get("artist") or "", cover="")
    return None


async def _first_hit(eng, clips: list):
    """موتور روی همه‌ی تکه‌ها به‌صورت موازی؛ اولین جواب مثبت برمی‌گرده و بقیه لغو میشن. -> (info|None, ران‌شد؟, آخرین خطا)"""
    if not clips:
        return None, False, None
    tasks = [asyncio.ensure_future(eng(c)) for c in clips]
    ran_ok, last = False, None
    try:
        for fut in asyncio.as_completed(tasks):
            try:
                info = await fut
            except MusicError as e:
                if last is None or e.code != "nolib":
                    last = e
                if e.code == "nolib":
                    break  # این موتور اصلاً در دسترس نیست
                continue
            ran_ok = True
            if info:
                return info, True, None
    finally:
        for t_ in tasks:
            if not t_.done():
                t_.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return None, ran_ok, last


async def _bot_download(bot, fid: str, dst: str, tries: int = 3):
    """دانلود فایل از تلگرام با تلاش مجدد روی خطای شبکه (قبلاً یه قطعی کوتاه کل شناسایی رو با خطا تموم می‌کرد)."""
    for i in range(tries):
        try:
            return await bot.download(fid, destination=dst)
        except (TelegramNetworkError, TelegramServerError, asyncio.TimeoutError):
            if i == tries - 1:
                raise
            await asyncio.sleep(1.5 * (i + 1))


async def recognize(clips: list) -> Optional[dict]:
    """یه بار دیگه هم تلاش می‌کنه اگه همه‌ی موتورها به‌خاطر خطای موقت (نه «پیدا نشد») شکست خورده باشن."""
    try:
        return await _recognize_once(clips)
    except MusicError as e:
        if e.code == "nolib":
            raise
        await asyncio.sleep(2)
        return await _recognize_once(clips)


async def _recognize_once(clips: list) -> Optional[dict]:
    """(v21) Shazam روی همه‌ی تکه‌ها به‌صورت موازی (قبلاً پشت‌سرهم بود و تا ۴×۴۵ ثانیه طول می‌کشید)؛
    اگه نشد AudD روی دو تکه‌ی اول. None = پیدا نشد. خطا (هیچ موتوری کار نکرد): MusicError."""
    ran_ok, last = False, None
    for eng, cl in ((_shazam, clips), (_audd, clips[:3])):
        info, ran, err = await _first_hit(eng, cl)
        if info:
            return info
        ran_ok = ran_ok or ran
        if err is not None and (last is None or err.code != "nolib"):
            last = err
    if not ran_ok and last:
        raise last
    return None


async def fetch_audio_for_url(url: str, work: str, bot=None) -> str:
    """صدای یه لینک (اینستاگرام، تیک‌تاک، یوتیوب و ...) رو با همون مسیرهای دانلود ربات می‌گیره. -> مسیر فایل."""
    url = await directdl.expand_short(url)
    chain = await HD.engine_chain(url)
    last = directdl.DirectError("failed")
    for eng in chain:
        if eng == "direct":
            sub = tempfile.mkdtemp(dir=work)
            try:
                r = await asyncio.wait_for(fetch_audio_resilient(url, sub, 80 * 1048576), T.val("t_music_media"))
                return r["path"]
            except directdl.DirectError as e:
                last = e
            except asyncio.TimeoutError:
                last = directdl.DirectError("timeout")
        else:
            src = await HD.resolve_src(eng)
            try:
                res = await userbot.fetch(url, src, work)
            except Exception as e:
                log.warning("music: source %s fetch crashed: %r", src, e)
                continue
            for it in res.items or []:
                if it.path and os.path.isfile(it.path):
                    return it.path
            last = directdl.DirectError(res.fail or "failed")
    raise last


async def _spotify_info(url: str) -> Optional[dict]:
    res = await directdl.spotify_resolve(url)
    tk = res["tracks"][0]
    return dict(title=tk["title"], artist=tk.get("artists") or "", cover=tk.get("cover") or res.get("cover") or "")


# ====================== کارت نتیجه‌ی شناسایی (مثل @whatsmusicbot) ======================
def _q_of(info: dict) -> str:
    return f"{info.get('artist') or ''} {info.get('title') or ''}".strip()


async def card_rows(ptok: str, info: dict, audio_tok: Optional[str], lang: str) -> list:
    q = quote(_q_of(info), safe="")
    c = db.get
    rows = [[btn(await tr("music_t_google", lang), url=f"https://www.google.com/search?q={q}", color=await c("music_c_google")),
             btn(await tr("music_t_ytm", lang), url=f"https://music.youtube.com/search?q={q}", color=await c("music_c_ytm")),
             btn(await tr("music_t_spotify", lang), url=f"https://open.spotify.com/search/{q}", color=await c("music_c_spotify"))],
            [btn(await tr("music_artist_btn", lang), f"mq:{ptok}:a", color=await c("music_c_artist"))],
            [btn(await tr("music_wrong_btn", lang), f"mq:{ptok}:w", color=await c("music_c_wrong"))]]
    if audio_tok:
        rows.append([btn(await tr("music_audio_btn_text", lang), f"ma:{audio_tok}", color=await c("music_c_audio"))])
    return rows


async def lyrics_rows(ptok: str, info: dict, lang: str) -> list:
    """دکمه‌های زیر خودِ آهنگ: «🔤 متن آهنگ» (جستجوی گوگل) و «🔍» (جستجو بر اساس خواننده)."""
    q = quote(_q_of(info) + " lyrics", safe="")
    return [[btn(await tr("music_lyrics_btn", lang), url=f"https://www.google.com/search?q={q}", color=await db.get("music_c_lyrics")),
             btn((await db.get("music_search_btn")) or "🔍", f"mq:{ptok}:a", color=await db.get("music_c_search"))]]


async def card_preview_rows(lang: str) -> list:
    return await card_rows("preview", dict(title="Bala Paeen", artist="Reza Sadeghi"), "preview", lang)


async def send_card(bot, ctx: dict, info: dict, ptok: str, audio_tok: Optional[str]):
    lang = ctx["lang"]
    text = fill_text(await tr("music_card_text", lang), title=info["title"], artist=info["artist"], q=_q_of(info))
    kw = dict(reply_markup=kb(await card_rows(ptok, info, audio_tok, lang)), reply_parameters=rp_of(ctx["reply_id"]),
              message_thread_id=ctx["thread"])
    if info.get("cover"):
        try:
            return await bot.send_photo(ctx["chat_id"], info["cover"], caption=text, **kw)
        except TelegramBadRequest:
            pass  # کاور/کپشن مشکل داشت؛ متن ساده می‌فرستیم
    try:
        return await bot.send_message(ctx["chat_id"], text, **kw)
    except TelegramBadRequest:
        return await bot.send_message(ctx["chat_id"], strip_tags(text), parse_mode=None, **kw)


async def over_limit(uid: int) -> bool:
    if is_owner(uid):
        return False
    lim = await db.gi("daily_limit", 0, 100000)
    if not lim:
        return False
    n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid, int(time.time()) - 86400))[0]
    return n >= lim


RECOG_ACTIVE: set = set()  # (chat, reply_id): دوبار زدن دکمه‌ی شناسایی، دو شناسایی هم‌زمان نسازه


async def research_variants(info: dict, errs: dict) -> list:
    """جستجوی دوباره‌ی آهنگِ شناسایی‌شده با شکل‌های ساده‌تر اسم (فقط اسم آهنگ / اسم+خواننده‌ی اول / بدون پرانتز)."""
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", info.get("title") or "").strip() or (info.get("title") or "")
    artist = (info.get("artist") or "").split(",")[0].split("&")[0].strip()
    tried = {norm_query(f"{info.get('artist') or ''} {info.get('title') or ''}")}
    for q in (f"{artist} {title}", title, f"{title} {artist} audio"):
        q = norm_query(q)
        if len(q) < 2 or q in tried:
            continue
        tried.add(q)
        try:
            res, _ = await search_all(q, await db.gi("music_total", 4, 60))
        except Exception:
            continue
        if res:
            return res
    return []


async def run_recognition(bot, ctx: dict, media: Optional[dict], url: Optional[str], alt_url: Optional[str] = None):
    """media (ویس/ویدیو/...) یا url رو شناسایی می‌کنه و لیست دانلود آهنگ رو میده.
    alt_url: لینک اصلیِ ویدیو (برای دکمه‌ی زیر ویدیو)؛ اگه خودِ فایل از سقف دانلود بات (۲۰MB) بزرگ‌تر باشه از روی همین لینک صدا گرفته میشه."""
    rkey = (ctx["chat_id"], ctx["reply_id"])
    if rkey in RECOG_ACTIVE:
        return
    RECOG_ACTIVE.add(rkey)
    try:
        await _run_recognition(bot, ctx, media, url, alt_url)
    finally:
        RECOG_ACTIVE.discard(rkey)


async def _run_recognition(bot, ctx: dict, media: Optional[dict], url: Optional[str], alt_url: Optional[str] = None):
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, box = None, {"spin": None}
    spawn(report_ctx(bot, ctx, "🎧 <b>درخواست شناسایی آهنگ</b>", "music:recognize", "🔗" if url else "📎",
                     url or {"voice": "ویس", "audio": "آهنگ (فایل)", "video": "ویدیو", "video_note": "ویدیو‌مسیج"}.get(
                         (media or {}).get("kind"), "فایل")))
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="music_recog_text")
        info = None
        has_meta = media and media["kind"] == "audio" and media.get("title") and media.get("performer")
        if media and media["size"] > TG_DL_LIMIT and not has_meta:
            if alt_url:  # (v22) بات نمی‌تونه فایل >۲۰MB رو از تلگرام بگیره؛ صدا رو از روی لینک اصلی می‌گیریم (قبلاً خطای «حجم زیاده» میداد)
                media, url = None, alt_url
            else:
                await stop_task(box["spin"])
                box["spin"] = None
                return await err_msg(bot, status, await tr("music_toobig_text", lang))
        if media and media["kind"] == "audio" and len(media.get("title", "")) >= 2 and len(media.get("performer", "")) >= 2:
            src_path = None  # فایل آهنگ خودش نام و خواننده داره؛ بی‌نیاز از شناسایی صدا
            info = dict(title=media["title"], artist=media["performer"], cover="")
        elif media:
            src_path = os.path.join(work, "in.bin")
            try:
                await _bot_download(bot, media["fid"], src_path)
            except TelegramBadRequest as e:
                if "too big" in str(e).lower() and alt_url:  # حجم فایل تو پیام نبود و تلگرام «too big» داد
                    media, url, src_path = None, alt_url, await fetch_audio_for_url(alt_url, work, bot)
                elif "too big" in str(e).lower():
                    await stop_task(box["spin"])
                    box["spin"] = None
                    return await err_msg(bot, status, await tr("music_toobig_text", lang))
                else:
                    raise
        elif is_spotify(url):
            src_path = None
            info = await _spotify_info(url)
        else:
            src_path = await fetch_audio_for_url(url, work, bot)
        if info is None:
            clips = await asyncio.to_thread(make_clips, src_path, work)
            if not clips:
                await stop_task(box["spin"])
                box["spin"] = None
                return await err_msg(bot, status, await tr("music_noaudio_text", lang))
            info = await recognize(clips)
            if not info and src_path:  # (v24) تلاش دوم: تکه‌های بلندتر از نقطه‌های دیگه + نویزگیر
                clips2 = await asyncio.to_thread(make_clips, src_path, work, 1)
                if clips2:
                    info = await recognize(clips2)
        await stop_task(box["spin"])
        box["spin"] = None
        audio_tok = None
        wants_audio = (media and media["kind"] in ("video", "video_note")) or (url and not is_spotify(url))
        if wants_audio and await db.gb("music_audio_btn"):
            audio_tok = pending_put(dict(kind="music_audio", ctx=dict(ctx), media=media, url=url))
        if not info:
            text = await tr("music_notfound_text", lang)
            if audio_tok:
                markup = kb([[btn(await tr("music_audio_btn_text", lang), f"ma:{audio_tok}", color=await db.get("music_c_audio"))]])
                await bot.send_message(chat_id, text, reply_markup=markup, reply_parameters=rp_of(ctx["reply_id"]),
                                       message_thread_id=ctx["thread"])
            else:
                await bot.send_message(chat_id, text, reply_parameters=rp_of(ctx["reply_id"]), message_thread_id=ctx["thread"])
        else:
            q = f"{info['artist']} {info['title']}".strip()
            results, errs = await search_all(q, await db.gi("music_total", 4, 60))
            want = norm_key(info["title"])
            results.sort(key=lambda r: 0 if want and want in norm_key(r["title"]) else 1)  # sort پایداره؛ بقیه ترتیب قبلی
            fields = dict(title=info["title"], artist=info["artist"], q=q)
            if await db.gb("music_auto_send"):  # مثل @whatsmusicbot: کارت اطلاعات + دکمه‌ها، بعدش خودِ آهنگ
                if not results:  # (v22) جستجوی اول خالی بود (منبع خطا داد/اسم عجیب): با شکل‌های دیگه‌ی اسم دوباره بگرد
                    results = await research_variants(info, errs)
                ptok = pending_put(dict(kind="music_card", ctx=dict(ctx), info=info, q=q, results=results, audio_tok=audio_tok))
                try:
                    await send_card(bot, ctx, info, ptok, audio_tok)
                except Exception as e:  # خراب‌شدن کارت نباید ارسال خودِ آهنگ رو بپرونه
                    log.warning("music card send failed: %r", e)
                await safe_delete(bot, chat_id, status.message_id)
                status = None
                if not results:
                    await bot.send_message(chat_id, fill_text(await tr("music_nores_text", lang), q=q), reply_parameters=rp_of(ctx["reply_id"]),
                                           message_thread_id=ctx["thread"])
                    if errs and len(errs) >= len(await sources_on()):
                        await alert_owner(bot, "⚠️ <b>بعد از شناسایی، جستجوی آهنگ از همه‌ی منبع‌ها خطا داد</b>\n<code>" + H.escape(
                            "\n".join(f"{SRC_LABEL[k]}: {(e.detail or e.code)[:100]}" for k, e in errs.items())) + "</code>", key="music-search-all")
                elif not await over_limit(ctx["uid"]):
                    await report_pick(bot, ctx, results[0])
                    # (v22) فقط نتیجه‌ی اول امتحان میشد؛ اگه دانلودش شکست خورد (بلاک/حذف‌شده) نتیجه‌های بعدی هم امتحان میشن
                    cands = results[:3]
                    for i, cand in enumerate(cands):
                        if await download_track(bot, ctx, cand, extra_rows=await lyrics_rows(ptok, info, lang), silent_fail=i < len(cands) - 1):
                            break
                return
            if results:
                await send_list(bot, ctx, q, results, fill_text(await tr("music_found_text", lang), **fields), audio_tok)
            else:
                text = fill_text(await tr("music_found_nolist", lang), **fields)
                markup = (kb([[btn(await tr("music_audio_btn_text", lang), f"ma:{audio_tok}", color=await db.get("music_c_audio"))]])
                          if audio_tok else None)
                await bot.send_message(chat_id, text, reply_markup=markup, reply_parameters=rp_of(ctx["reply_id"]),
                                       message_thread_id=ctx["thread"])
        await safe_delete(bot, chat_id, status.message_id)
        status = None
    except MusicError as e:
        log.warning("recognition failed: %s %s", e.code, e.detail)
        await stop_task(box["spin"])
        box["spin"] = None
        if e.code == "nolib":
            await alert_owner(bot, "⚠️ <b>شناسایی آهنگ کار نمی‌کنه</b>\n<code>" + H.escape((e.detail or e.code)[:300]) +
                              "</code>\n💡 " + ("ffmpeg روی سرور نیست: <code>imageio-ffmpeg</code> رو به requirements.txt اضافه کن یا ffmpeg نصب کن (Railway: <code>RAILPACK_DEPLOY_APT_PACKAGES=ffmpeg</code>)." if "ffmpeg" in (e.detail or "") else "<code>pip install shazamio</code> (requirements.txt) یا متغیر <code>AUDD_TOKEN</code>."),
                              key="music-nolib")
            if status:
                await err_msg(bot, status, await tr("music_unavail_text", lang))
        else:
            await alert_owner(bot, "⚠️ <b>خطا در شناسایی آهنگ</b>\n<code>" + H.escape((e.detail or e.code)[:300]) + "</code>",
                              key="music-recog:" + e.code)
            if status:
                await err_msg(bot, status, await tr("msg_error", lang))
    except directdl.DirectError as e:
        await stop_task(box["spin"])
        box["spin"] = None
        if status:
            await err_msg(bot, status, await music_err_text(e.code, lang))
    except Exception as e:
        log.exception("recognition crashed")
        await stop_task(box["spin"])
        box["spin"] = None
        await alert_owner(bot, "⚠️ <b>خطای شناسایی آهنگ</b>\n<code>" + H.escape(repr(e)[:300]) + "</code>", key="music-crash")
        if status:
            await err_msg(bot, status, await tr("msg_error", lang))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)


# ====================== جستجوی متنی ======================
async def run_search(bot, ctx: dict, query: str):
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    status, box = None, {"spin": None}
    query = norm_query(query)
    spawn(report_ctx(bot, ctx, "🔎 <b>جستجوی آهنگ</b>", "music:search", "🔎 متن:", query))
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="music_search_text")
        srcs = await sources_on()
        results, errs = await search_all(query, await db.gi("music_total", 4, 60), srcs)
        await stop_task(box["spin"])
        box["spin"] = None
        if not results:
            await err_msg(bot, status, fill_text(await tr("music_nores_text", lang), q=query))
            if srcs and len(errs) >= len(srcs):
                detail = "\n".join(f"{SRC_LABEL[k]}: {(e.detail or e.code)[:120]}" for k, e in errs.items())
                await alert_owner(bot, "⚠️ <b>جستجوی آهنگ از همه‌ی منبع‌ها خطا داد</b>\n<code>" + H.escape(detail) + "</code>",
                                  key="music-search-all")
            status = None
            return
        await safe_delete(bot, chat_id, status.message_id)
        status = None
        await send_list(bot, ctx, query, results, fill_text(await tr("music_list_text", lang), q=query))
    except Exception as e:
        log.exception("music search failed")
        await stop_task(box["spin"])
        box["spin"] = None
        await alert_owner(bot, "⚠️ <b>خطا در جستجوی آهنگ</b>\n<code>" + H.escape(repr(e)[:300]) + "</code>", key="music-search")
        if status:
            await err_msg(bot, status, await tr("msg_error", lang))
            status = None
    finally:
        await stop_task(box["spin"])
        if status:
            release_live(chat_id, status.message_id)


# ====================== دانلود آهنگ انتخاب‌شده ======================
def cache_key_of(r: dict) -> str:
    if r["src"] in ("sp", "dz"):
        return f"{r['src']}:{r['id']}"
    return f"d:{cache_key(r['url'])}|a"   # همون کلیدی که دانلود مستقیم (صدا) استفاده می‌کنه


YT_ALT = {"extractor_args": {"youtube": {"player_client": ["android_vr", "web_embedded", "mweb"]}}}  # کلاینت‌های جایگزین یوتیوب
RETRYABLE = ("login", "failed", "nofile", "timeout", "private", "unsupported")


async def alt_candidates(r: dict) -> list:
    """همین آهنگ از منبع‌های دیگه (وقتی منبع اصلی، مثلاً یوتیوب، دانلود رو بلاک کرده): ساندکلود و یه ویدیوی دیگه‌ی یوتیوب."""
    q = f"{r.get('artist') or ''} {r['title']}".strip()
    srcs = ["sc", "yt"] if r["src"] in ("yt", "sp", "dz") else ["yt", "sc"]
    try:
        res, _ = await search_all(q, 8, srcs)
    except Exception:
        return []
    out = []
    for c in res:
        if c["url"] == r.get("url") or c["src"] not in ("yt", "sc"):
            continue
        if r.get("dur") and c.get("dur") and abs(c["dur"] - r["dur"]) > 25:
            continue  # طول خیلی فرق داره = احتمالاً آهنگ دیگه/ریمیکس
        out.append(c)
    out.sort(key=lambda c: (c["src"] == r["src"], abs((c.get("dur") or 0) - (r.get("dur") or 0))))  # منبع دیگه اول
    return out[:3]


async def fetch_track(r: dict, tw: str, max_bytes: int) -> dict:
    """دانلود آهنگ با فال‌بک: روش اصلی ← (یوتیوب) کلاینت‌های جایگزین ← همین آهنگ از منبع‌های دیگه. -> dict مثل ydl_download."""
    deadline = time.time() + T.val("t_music_dl")
    last = directdl.DirectError("failed")

    async def attempt(rr: dict, extra=None) -> dict:
        sub = tempfile.mkdtemp(dir=tw)
        left = max(20, deadline - time.time())
        async with HD.DIRECT_SEM:
            if rr["src"] in ("sp", "dz"):  # آهنگ از کاتالوگ: از یوتیوب پیدا و با نام/خواننده/کاور درست تگ میشه
                track = dict(id=rr["id"], title=rr["title"], artists=rr.get("artist") or "", duration=rr.get("dur") or 0,
                             cover=rr.get("cover") or None)
                return await asyncio.wait_for(directdl.spotify_track(track, sub, max_bytes), left)
            return await asyncio.wait_for(directdl.ydl_download(rr["url"], sub, max_bytes, audio=True, extra=extra), left)

    plan = [(r, None)]  # (v21) کلاینت‌های جایگزین یوتیوب داخل directdl.ydl_download امتحان میشن
    tried_alts = False
    i = 0
    while i < len(plan):
        rr, extra = plan[i]
        i += 1
        if time.time() > deadline:
            break
        try:
            res = await attempt(rr, extra)
            res["title"] = (r["title"] or res.get("title") or "")[:200]
            if r.get("artist"):
                res["performer"] = r["artist"][:100]
            return res
        except asyncio.TimeoutError:
            last = directdl.DirectError("timeout")
        except directdl.DirectError as e:
            last = e
            log.info("music attempt failed (%s %s): %s %s", rr["src"], rr.get("url"), e.code, (e.detail or "")[:120])
            if e.code not in RETRYABLE:
                break
        if i >= len(plan) and not tried_alts and time.time() < deadline:
            tried_alts = True
            plan += [(c, None) for c in await alt_candidates(r)]
    raise last


async def download_track(bot, ctx: dict, r: dict, extra_rows: list = None, silent_fail: bool = False) -> bool:
    """silent_fail: شکست رو به کاربر/اونر نشون نده (چون بعدش نتیجه‌ی دیگه‌ای امتحان میشه). خروجی: True اگه آهنگ فرستاده شد."""
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, ok, box = None, False, {"spin": None}
    ckey = cache_key_of(r)
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="music_dl_text", slow=True)
        userbot.relay_big = await db.gb("big_files")
        ctx = dict(ctx, extra_rows=extra_rows or [])  # cache_send/deliver پایین‌تر ازش می‌خونن
        if await HD.cache_send(bot, ctx, ckey):
            await stop_task(box["spin"])
            box["spin"] = None
            await safe_delete(bot, chat_id, status.message_id)
            await HD.bookkeep(bot, ctx)
            ok = True
            return True
        max_bytes = await db.gi("direct_max_mb", 10, 4000) * 1048576
        res = await fetch_track(r, tempfile.mkdtemp(dir=work), max_bytes)
        item = HD.item_of(res)
        await stop_task(box["spin"])
        box["spin"] = None
        await HD.relay_big([item])
        rows = (extra_rows or []) + await ad_rows("media")
        sent = await HD.deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", lang), "")
        await safe_delete(bot, chat_id, status.message_id)
        await HD.cache_put(ckey, sent, res["title"], res["duration"], 0, 0, res["size"])
        await HD.bookkeep(bot, ctx)
        ok = True
    except directdl.DirectError as e:
        log.warning("music download failed (%s): %s %s", r.get("url"), e.code, e.detail)
        await stop_task(box["spin"])
        box["spin"] = None
        if e.code not in HD.BENIGN_ERRS and e.code != "network" and not silent_fail:
            await alert_owner(bot, f"⚠️ <b>دانلود آهنگ ناموفق</b> ({SRC_LABEL.get(r['src'], r['src'])}، همه‌ی فال‌بک‌ها)\n🎵 {H.escape(r['title'])}\n"
                                   f"<code>{H.escape((e.detail or e.code)[:300])}</code>{HD.hint_for(e.code, e.detail)}",
                              key="music-dl:" + r["src"] + e.code, ttl=3600 if e.code == "login" else 60)
        if status and silent_fail:  # status می‌مونه تا finally آزادش کنه (release_live)
            await safe_delete(bot, chat_id, status.message_id)
        elif status:
            if e.code == "toobig":
                txt = await HD.err_text("toobig", lang)
            elif e.code == "login":  # سایت بلاک کرده (بعد از همه‌ی فال‌بک‌ها)
                txt = fill_text(await tr("music_blocked_text", lang), title=r["title"])
            else:
                txt = fill_text(await tr("music_fail_text", lang), title=r["title"])
            await err_msg(bot, status, txt)
    except Exception as e:
        log.exception("music download crashed")
        await stop_task(box["spin"])
        box["spin"] = None
        if not silent_fail:
            await alert_owner(bot, "⚠️ <b>خطا در دانلود آهنگ</b>\n<code>" + H.escape(repr(e)[:300]) + "</code>", key="music-dl-crash")
        if status and silent_fail:
            await safe_delete(bot, chat_id, status.message_id)
        elif status:
            await err_msg(bot, status, fill_text(await tr("music_fail_text", lang), title=r["title"]))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)
        ACTIVE.discard((chat_id, r.get("tok")))
        await db.x("INSERT INTO dl(ts,user_id,platform,ok,chat_id) VALUES(?,?,?,?,?)", int(time.time()), ctx["uid"],
                   "music:" + r["src"], 1 if ok else 0, chat_id)
    return ok


async def title_hint(url: str) -> Optional[dict]:
    """اسم آهنگ یه لینک وقتی دانلودش بلاک شده: یوتیوب از oEmbed (بلاک نمیشه)، بقیه None."""
    if not directdl.is_youtube(url):
        return None
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/)([\w-]{11})", url)
    if not m:
        return None
    try:
        code, js = await _http_json("GET", "https://www.youtube.com/oembed",
                                    params={"url": f"https://www.youtube.com/watch?v={m.group(1)}", "format": "json"})
    except Exception:
        return None
    if code != 200 or not isinstance(js, dict) or not js.get("title"):
        return None
    title = re.sub(r"\s*[\(\[][^\)\]]*(official|lyric|video|audio|clip|music|4k|hd|visualizer)[^\)\]]*[\)\]]", "", js["title"], flags=re.I)
    artist = re.sub(r"\s*-\s*Topic$", "", js.get("author_name") or "")
    return dict(title=title.strip()[:200], artist=artist[:100])


async def fetch_audio_resilient(url: str, work: str, max_bytes: int, timeout: int = None) -> dict:
    """صدای یه لینک (یوتیوب/ساندکلود/...) با فال‌بک: روش عادی ← (یوتیوب) کلاینت‌های جایگزین [داخل ydl_download]
    ← همون آهنگ از ساندکلود/ویدیوی دیگه (با اسم از oEmbed). -> dict مثل ydl_download. خطا: DirectError."""
    total = timeout or T.val("t_music_dl")
    deadline = time.time() + total
    sub = tempfile.mkdtemp(dir=work)
    try:
        async with HD.DIRECT_SEM:
            return await asyncio.wait_for(directdl.ydl_download(url, sub, max_bytes, audio=True), total)
    except asyncio.TimeoutError:
        first = directdl.DirectError("timeout")
    except directdl.DirectError as e:
        first = e
    if first.code not in RETRYABLE or time.time() > deadline:
        raise first
    hint = await title_hint(url)
    if not hint:
        raise first
    r = dict(src="yt" if directdl.is_youtube(url) else "sc", url=url, title=hint["title"], artist=hint["artist"], dur=0)
    for c in await alt_candidates(r):
        if time.time() > deadline:
            break
        try:
            async with HD.DIRECT_SEM:
                res = await asyncio.wait_for(directdl.ydl_download(c["url"], tempfile.mkdtemp(dir=work), max_bytes, audio=True),
                                             max(20, deadline - time.time()))
            res["title"] = r["title"] or res.get("title") or ""
            return res
        except (asyncio.TimeoutError, directdl.DirectError):
            continue
    raise first


async def run_audio_extract(bot, ctx: dict, pend: dict):
    """دکمه‌ی «دریافت صدای ویدیو»: صدای خود ویدیو/لینک رو mp3 می‌کنه و می‌فرسته."""
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, ok, box = None, False, {"spin": None}
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="music_dl_text", slow=True)
        media, url = pend.get("media"), pend.get("url")
        if media:
            if media["size"] > TG_DL_LIMIT:
                await stop_task(box["spin"])
                box["spin"] = None
                return await err_msg(bot, status, await tr("music_toobig_text", lang))
            src = os.path.join(work, "in.bin")
            await bot.download(media["fid"], destination=src)
        else:
            src = await fetch_audio_for_url(url, work, bot)
        out = os.path.join(work, "audio.mp3")
        if src.lower().endswith(".mp3"):
            out = src
        elif not await asyncio.to_thread(to_mp3, src, out):
            raise directdl.DirectError("failed", "ffmpeg: تبدیل به mp3 نشد")
        if os.path.getsize(out) > 50 * 1048576:
            raise directdl.DirectError("toobig_tg")
        item = Item(path=out, kind="audio", caption="", title="Audio", duration=int(await asyncio.to_thread(_duration, out)) or None,
                    size=os.path.getsize(out))
        await stop_task(box["spin"])
        box["spin"] = None
        rows = await ad_rows("media")
        await HD.deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", lang), "")
        await safe_delete(bot, chat_id, status.message_id)
        ok = True
    except directdl.DirectError as e:
        await stop_task(box["spin"])
        box["spin"] = None
        if status:
            await err_msg(bot, status, await music_err_text(e.code, lang))
    except Exception as e:
        log.exception("audio extract failed")
        await stop_task(box["spin"])
        box["spin"] = None
        await alert_owner(bot, "⚠️ <b>خطا در گرفتن صدای ویدیو</b>\n<code>" + H.escape(repr(e)[:300]) + "</code>", key="music-audio")
        if status:
            await err_msg(bot, status, await tr("msg_error", lang))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)
        pend["busy"] = False
        if ok:
            await HD.bookkeep(bot, ctx)


# ====================== هندلرها ======================
def parse_cmd(text: str, bot_username: str, cmds: set) -> Optional[str]:
    """«/search@بات  متن» -> «متن» (خالی ممکنه)؛ دستور ما نبود/برای بات دیگه بود -> None."""
    m = re.match(r"^/([A-Za-z0-9_]+)(?:@([A-Za-z0-9_]+))?(?:\s+(.*))?$", (text or "").strip(), re.S)
    if not m:
        return None
    cmd, target, rest = m.group(1).lower(), m.group(2), (m.group(3) or "").strip()
    if cmd not in cmds:
        return None
    if target and target.lower() != (bot_username or "").lower():
        return None
    return rest


def from_relay(m: Message) -> bool:
    """فایل حجیمی که یوزربات برای انتقال به بات می‌فرسته (یا نسخه‌ی دیررسیده‌ش). آهنگ‌یاب نباید بخورتش،
    وگرنه ویدیو هیچ‌وقت به کاربر نمی‌رسید و بات به‌جاش «فایل بیشتر از ۲۰ مگابایته» می‌گفت.
    (v21) فقط «منتظر انتقال بودن» کافی نیست؛ تا ۱۵ دقیقه بعد از هر انتقال، مدیای اکانت یوزربات انتقال حساب میشه."""
    return bool(userbot.is_relay_echo(m) and media_of(m))


@router.message(F.text | F.caption)
async def on_music_cmd(m: Message):
    if not m.from_user or from_relay(m):
        raise SkipHandler()
    text = (m.text or m.caption or "").strip()
    if not text.startswith("/"):
        raise SkipHandler()
    cmds = {c.strip().lower().lstrip("/") for c in (await db.get("music_cmds")).replace(" ", ",").split(",") if c.strip()}
    me = await m.bot.me()
    rest = parse_cmd(text, me.username, cmds)
    if rest is None:
        raise SkipHandler()
    if m.from_user.is_bot and m.from_user.id != HD.ANON_ADMIN:
        return
    private = m.chat.type == ChatType.PRIVATE
    lang = await ctx_lang(private, m.chat.id, m.from_user.id)
    rej = await gate(m.bot, m.from_user, m.chat.id, private, lang)
    if rej is not None:
        return await reject(m.bot, m, rej, private)
    if m.from_user.id != HD.ANON_ADMIN:
        await db.add_user(m.from_user)
    ctx = mk_ctx_msg(m, lang)
    urls = extract_urls(rest, None) if rest else []
    if rest and not urls:  # /search اسم آهنگ
        return await run_search(m.bot, ctx, rest[:100])
    media, url = None, None
    if urls:
        domains = [d for d in (await db.get("domains")).split(",") if d]
        url = next((u for u in urls if platform_of(u, domains)), None)
        if not url:
            return await m.reply(await tr("msg_unsupported", lang))
    else:  # بدون متن: خودِ پیام (کپشن‌دار) یا پیامی که روش ریپلای شده
        media = media_of(m)
        if not media:
            rm = m.reply_to_message
            media = media_of(rm)
            url = None if media else await url_of(rm)
    if media or url:
        if not await db.gb("music_recog_on"):
            return
        return await run_recognition(m.bot, ctx, media, url)
    rm = m.reply_to_message  # ریپلای روی یه متن (فارسی/انگلیسی) = اسم آهنگ
    qtxt = norm_query(((rm.text or rm.caption or "") if rm else "").split("\n")[0])
    if 2 <= len(qtxt) <= 100:
        return await run_search(m.bot, ctx, qtxt)
    txt = await tr("music_noquery_text", lang)
    ttl = await db.gi("music_help_ttl", 0, 3600)
    sent = await m.reply(txt)
    if ttl:
        spawn(delete_later(m.bot, m.chat.id, sent.message_id, ttl))


@router.message(F.chat.type == ChatType.PRIVATE, F.func(lambda m: bool(media_of(m)) and not from_relay(m)))
async def on_pv_media(m: Message):
    """تو پیوی: ویدیو/ویس/آهنگی که بفرستن خودکار شناسایی میشه."""
    if not m.from_user or m.from_user.is_bot or not (await db.gb("music_recog_on") and await db.gb("music_auto_pv")):
        raise SkipHandler()
    lang = await ctx_lang(True, m.chat.id, m.from_user.id)
    rej = await gate(m.bot, m.from_user, m.chat.id, True, lang)
    if rej is not None:
        return await reject(m.bot, m, rej, True)
    await db.add_user(m.from_user)
    await run_recognition(m.bot, mk_ctx_msg(m, lang), media_of(m), None)


async def maybe_pv_search(m: Message, text: str) -> bool:
    """از on_message صدا زده میشه: متن ساده تو پیوی (نه لینک، نه دستور) = جستجوی آهنگ. True = رسیدگی شد."""
    if m.chat.type != ChatType.PRIVATE or not m.from_user or m.from_user.is_bot:
        return False
    if not (await db.gb("music_on") and await db.gb("music_pv_text")):
        return False
    if await db.get("music_scope") == "grp":
        return False
    q = (text or "").strip()
    if len(q) < 2 or len(q) > 100 or "\n" in q or q.startswith("/") or extract_urls(q, m.entities):
        return False
    lang = await ctx_lang(True, m.chat.id, m.from_user.id)
    rej = await gate(m.bot, m.from_user, m.chat.id, True, lang)
    if rej is not None:
        await reject(m.bot, m, rej, True)
        return True
    await db.add_user(m.from_user)
    spawn(run_search(m.bot, mk_ctx_msg(m, lang), q))
    return True


@router.callback_query(F.data == "mr:go")
async def cb_recog_btn(cb: CallbackQuery):
    """دکمه‌ی «🎵 شناسایی آهنگ» زیر ویدیویی که ربات فرستاده."""
    msg = cb.message
    if not msg:
        return await cb.answer()
    lang = await HD.cb_lang_of(cb)
    media = media_of(msg)
    if not media or not (await db.gb("music_on") and await db.gb("music_recog_on")):
        return await cb.answer()
    private = msg.chat.type == ChatType.PRIVATE
    rej = await gate(cb.bot, cb.from_user, msg.chat.id, private, lang)
    if rej is not None:
        return await cb.answer(strip_tags(rej[0]) or "⛔️", show_alert=bool(rej[0]))
    await cb.answer("🎧")
    ctx = dict(chat_id=msg.chat.id, reply_id=msg.message_id, uid=cb.from_user.id, private=private, lang=lang,
               thread=msg.message_thread_id if msg.is_topic_message else None, user=cb.from_user, chat=msg.chat)
    spawn(run_recognition(cb.bot, ctx, media, None, alt_url=await url_of(msg.reply_to_message)))


@router.callback_query(F.data.startswith("ms:"))
async def cb_pick(cb: CallbackQuery):
    """کاربر یکی از آهنگ‌های لیست رو زد."""
    tok = cb.data[3:]
    msg = cb.message
    lang = await HD.cb_lang_of(cb) if msg else "fa"
    if tok == "preview":
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    r = await load_res(tok)
    if not r or not msg:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    uid = cb.from_user.id
    rep = msg.reply_to_message
    if (await db.gb("music_owner_only") and rep and rep.from_user and rep.from_user.id not in (uid, HD.ANON_ADMIN)
            and not is_owner(uid)):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)
    private = msg.chat.type == ChatType.PRIVATE
    rej = await gate(cb.bot, cb.from_user, msg.chat.id, private, lang, cool=False, limit=True)
    if rej is not None:
        return await cb.answer(strip_tags(rej[0]) or "⛔️", show_alert=bool(rej[0]))
    key = (msg.chat.id, tok)
    if key in ACTIVE:
        return await cb.answer(t("busy", lang))
    ACTIVE.add(key)
    await cb.answer("⏳")
    ctx = dict(chat_id=msg.chat.id, reply_id=(rep.message_id if rep else msg.message_id), uid=uid, private=private,
               lang=lang, thread=msg.message_thread_id if msg.is_topic_message else None,
               platform="music:" + r["src"], url=r.get("url", ""), user=cb.from_user, chat=msg.chat)
    spawn(report_pick(cb.bot, ctx, r))
    spawn(download_track(cb.bot, ctx, r))


@router.callback_query(F.data.startswith("mm:"))
async def cb_more(cb: CallbackQuery):
    """«➕ بیشتر» / «⬅️ قبلی»: صفحه‌ی بعدی/قبلی لیست."""
    try:
        _, token, page = cb.data.split(":")
        page = int(page)
    except ValueError:
        return await cb.answer()
    if token == "preview":
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    pend = PENDING.get(token)
    msg = cb.message
    lang = await HD.cb_lang_of(cb) if msg else "fa"
    if not pend or pend.get("kind") != "music" or not msg:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    per, results = pend["per"], pend["results"]
    page = max(0, min(page, (len(results) - 1) // per))
    try:
        await msg.edit_reply_markup(reply_markup=kb(await list_rows(token, results, page, per, pend["ctx"].get("lang", lang),
                                                                    pend.get("audio_tok"))))
    except TelegramBadRequest:
        pass
    await cb.answer()


@router.callback_query(F.data.startswith("ma:"))
async def cb_audio(cb: CallbackQuery):
    """«🎧 دریافت صدای ویدیو»."""
    token = cb.data[3:]
    msg = cb.message
    lang = await HD.cb_lang_of(cb) if msg else "fa"
    if token == "preview":
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    pend = PENDING.get(token)
    if not pend or pend.get("kind") != "music_audio" or not msg:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    private = msg.chat.type == ChatType.PRIVATE
    rej = await gate(cb.bot, cb.from_user, msg.chat.id, private, lang, cool=False, limit=True)
    if rej is not None:
        return await cb.answer(strip_tags(rej[0]) or "⛔️", show_alert=bool(rej[0]))
    if pend["busy"]:
        return await cb.answer(t("busy", lang))
    pend["busy"] = True
    await cb.answer("⏳")
    ctx = dict(pend["ctx"])
    ctx.update(uid=cb.from_user.id, lang=lang, user=cb.from_user)
    spawn(run_audio_extract(cb.bot, ctx, pend))


@router.message(F.chat.type == ChatType.PRIVATE, F.text.regexp(r"^/start(?:@\w+)?\s+dl_[0-9a-f]{12}$"))
async def start_download(m: Message):
    """دکمه‌ی «⬇️ دانلود» زیر نتیجه‌ی اینلاین (لینک عمیق t.me/بات?start=dl_...)."""
    if not m.from_user or m.from_user.is_bot:
        return
    lang = await ctx_lang(True, m.chat.id, m.from_user.id)
    r = await load_res(m.text.rsplit("dl_", 1)[1])
    if not r:
        return await m.reply(await tr("msg_expired", lang))
    rej = await gate(m.bot, m.from_user, m.chat.id, True, lang, cool=False, limit=True)
    if rej is not None:
        return await reject(m.bot, m, rej, True)
    await db.add_user(m.from_user)
    key = (m.chat.id, r["tok"])
    if key in ACTIVE:
        return
    ACTIVE.add(key)
    ctx = mk_ctx_msg(m, lang)
    ctx.update(platform="music:" + r["src"], url=r.get("url", ""))
    spawn(report_pick(m.bot, ctx, r))
    spawn(download_track(m.bot, ctx, r))


@router.callback_query(F.data.startswith("mq:"))
async def cb_card(cb: CallbackQuery):
    """«🔍 جستجو بر اساس خواننده» و «❌ آهنگ اشتباهه» (لیست گزینه‌های دیگه)."""
    try:
        _, token, act = cb.data.split(":")
    except ValueError:
        return await cb.answer()
    if token == "preview":
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    msg = cb.message
    lang = await HD.cb_lang_of(cb) if msg else "fa"
    pend = PENDING.get(token)
    if not pend or pend.get("kind") != "music_card" or not msg:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    private = msg.chat.type == ChatType.PRIVATE
    rej = await gate(cb.bot, cb.from_user, msg.chat.id, private, lang, cool=(act == "a"))
    if rej is not None:
        return await cb.answer(strip_tags(rej[0]) or "⛔️", show_alert=bool(rej[0]))
    ctx = dict(chat_id=msg.chat.id, reply_id=msg.message_id, uid=cb.from_user.id, private=private, lang=lang,
               thread=msg.message_thread_id if msg.is_topic_message else None, user=cb.from_user, chat=msg.chat)
    info, results = pend["info"], pend["results"]
    if act == "w":
        if not results:
            return await cb.answer(strip_tags(fill_text(await tr("music_nores_text", lang), q=pend["q"])), show_alert=True)
        await cb.answer()
        return await send_list(cb.bot, ctx, pend["q"], results, fill_text(await tr("music_list_text", lang), q=pend["q"]),
                               pend.get("audio_tok"))
    await cb.answer("🔍")
    spawn(run_search(cb.bot, ctx, (info.get("artist") or info["title"])[:100]))


# ====================== حالت اینلاین ======================
@router.inline_query()
async def on_inline(q: InlineQuery):
    uid = q.from_user.id
    if not (await db.gb("music_on") and await db.gb("music_inline_on")):
        return await q.answer([], cache_time=5, is_personal=True)
    row = await db.one("SELECT banned FROM users WHERE id=?", uid)
    if row and row[0] and not is_owner(uid):
        return await q.answer([], cache_time=30, is_personal=True)
    lang = await ctx_lang(True, uid, uid)
    query = re.sub(r"\s+", " ", q.query or "").strip()
    if len(query) < 2:
        hint = InlineQueryResultArticle(
            id="hint", title=strip_tags(await tr("music_inline_hint", lang)),
            description=strip_tags(await tr("music_inline_hint_desc", lang)),
            input_message_content=InputTextMessageContent(message_text="🎵", parse_mode=None))
        return await q.answer([hint], cache_time=5, is_personal=True)
    LAST_Q[uid] = query
    await asyncio.sleep(0.6)  # هر حرف تایپ‌شده یه درخواسته؛ فقط آخرین رو جستجو می‌کنیم
    if LAST_Q.get(uid) != query:
        return
    results, _ = await search_all(query, await db.gi("music_inline_count", 3, 40))
    me = await q.bot.me()
    dl_text = strip_tags(await tr("music_dl_btn_text", lang))
    items = []
    for r in results[:50]:
        fid = None
        crow = await db.one("SELECT file_id,kind FROM adult_cache WHERE k=?", cache_key_of(r))
        if crow and crow[1] == "audio" and await db.gb("direct_cache_on"):
            fid = crow[0]
        if fid:  # قبلاً دانلود شده: مستقیم خودِ آهنگ تو چت فرستاده میشه
            items.append(InlineQueryResultCachedAudio(id=r["tok"], audio_file_id=fid))
            continue
        desc = " • ".join(x for x in (r.get("artist"), fmt_dur(r.get("dur")), SRC_LABEL.get(r["src"])) if x)
        link = f"https://t.me/{me.username}?start=dl_{r['tok']}"
        items.append(InlineQueryResultArticle(
            id=r["tok"], title=r["title"][:100], description=desc[:120], thumbnail_url=r.get("thumb") or None,
            input_message_content=InputTextMessageContent(
                message_text=f"🎵 <b>{H.escape(r['title'])}</b>" + (f"\n👤 {H.escape(r['artist'])}" if r.get("artist") else "")
                + (f"\n⏱ {fmt_dur(r['dur'])}" if r.get("dur") else ""), parse_mode="HTML"),
            reply_markup=kb([[btn(dl_text, url=link, color=await db.get("music_c_dl"))]])))
    await q.answer(items, cache_time=30, is_personal=False)


# ====================== تست از پنل ======================
async def diagnose(query: str) -> str:
    """گزارش سلامت همه‌ی منبع‌ها و موتورهای شناسایی (برای «🔎 تست جستجو» تو پنل)."""
    lines = [f"🔎 <b>تست جستجو:</b> <code>{H.escape(query[:60])}</code>"]
    for k in SRC_KEYS:
        if not await db.gb("music_src_" + k):
            lines.append(f"⚪️ {SRC_LABEL[k]}: خاموش")
            continue
        t0 = time.time()
        try:
            res = await search_source(k, query, 5)
            first = f" ← {H.escape(res[0]['title'][:40])}" if res else ""
            lines.append(f"{'✅' if res else '⚠️'} {SRC_LABEL[k]}: {len(res)} نتیجه ({time.time() - t0:.1f}s){first}")
        except MusicError as e:
            if e.code == "nokeys":
                lines.append(f"⚪️ {SRC_LABEL[k]}: کلید تنظیم نشده (<code>SPOTIFY_CLIENT_ID</code> / <code>SPOTIFY_CLIENT_SECRET</code>)")
            else:
                lines.append(f"❌ {SRC_LABEL[k]}: <code>{H.escape((e.detail or e.code)[:140])}</code>")
    try:
        import shazamio  # noqa: F401
        lines.append("✅ شناسایی: shazamio نصبه")
    except Exception as e:
        lines.append(f"❌ shazamio: <code>{H.escape(repr(e)[:100])}</code>")
    lines.append(f"{'✅' if AUDD_TOKEN else '⚪️'} AudD (موتور دوم): {'تنظیم شده' if AUDD_TOKEN else 'AUDD_TOKEN نیست'}")
    lines.append(f"{'✅' if shutil.which('ffmpeg') else '❌'} ffmpeg | {'✅' if shutil.which('ffprobe') else '⚠️'} ffprobe")
    return "\n".join(lines)


# ====================== 🎵 راهنمای دانلود موزیک (دکمه‌ی منوی شروع) ======================
async def music_guide_html(lang: str, bot, user=None, chat=None) -> str:
    """متن راهنمای موزیک (از پنل ← آهنگ‌یاب / متن‌ها) با جایگذاری دستورها، منبع‌های روشن و یوزرنیم بات."""
    cmds = " ".join(f"/{c.strip()}" for c in (await db.get("music_cmds")).split(",") if c.strip()) or "/search"
    srcs = " • ".join([SRC_LABEL[k] for k in SRC_KEYS if await db.gb("music_src_" + k)]) or "—"
    me = await bot.me()
    return fill(await tr("music_guide_text", lang), user=user, chat=chat, botname=await tr("bot_name", lang),
                extra={"{commands}": cmds, "{sources}": srcs, "{botusername}": f"@{me.username}"})


@router.callback_query(F.data == "mg:help")
async def cb_music_guide(cb: CallbackQuery):
    """دکمه‌ی «🎵 راهنمای دانلود موزیک» زیر پیام شروع: متن راهنمای موزیک رو برای کاربر می‌فرسته."""
    await cb.answer()
    if not await db.gb("music_on"):
        return
    ch = cb.message.chat
    private = ch.type == ChatType.PRIVATE
    lang = await HD.cb_lang_of(cb)
    txt = await music_guide_html(lang, cb.bot, cb.from_user, ch)
    rows = await ad_rows("help")  # دکمه‌های سفارشیِ «زیر پیام راهنما» اینجا هم میان
    thread = cb.message.message_thread_id if getattr(cb.message, "is_topic_message", False) else None
    spawn(send_animated(cb.bot, ch.id, txt, markup=kb(rows) if rows else None, thread=thread, private=private, target="help"))
