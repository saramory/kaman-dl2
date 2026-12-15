"""🛡 مدیریت گروه: قفل‌ها، ضدلینک، فیلتر کلمات، ضدفلود، اخطار، سکوت/بن/اخراج، خوش‌آمد، کپچا، قفل شبانه و دستورهای ادمین.

ساختار:
  • GroupModMiddleware  — روی همه‌ی پیام‌های گروه قبل از بقیه‌ی هندلرها اجرا میشه؛ پیام متخلف پاک میشه و دیگه به دانلودر/بازی‌ها نمیرسه.
  • router              — دستورهای ادمین (/mute، «سکوت»، /ban، ...) و دکمه‌ی کپچا.
  • janitor             — کپچاهای منقضی‌شده رو اخراج می‌کنه (بعد از ری‌استارت هم ادامه داره؛ ردیف‌ها تو دیتابیس‌ان).
تنظیمات (پیش‌فرض کلی + تنظیم هر گروه) تو gmcfg.py تعریف شده و از پنل ← 🛡 مدیریت گروه (gmpanel.py) عوض میشه."""
import asyncio
import html as H
import logging
import re
import time
from collections import deque
from urllib.parse import urlparse
from functools import lru_cache

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatMemberStatus as CMS
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart, Filter
from aiogram.types import CallbackQuery, ChatPermissions, Message, User

import gmcfg as C
from db import db
from ui import btn, is_mgr, is_owner, is_staff, kb, mgr_ids, notify_owners, rp_of, safe_delete, spawn
from utils import URL_RE, extract_urls, fill, match_words, norm_text, now_local, platform_of, strip_tags

log = logging.getLogger("gm")
router = Router()
GROUPS = (ChatType.GROUP, ChatType.SUPERGROUP)
ANON_ADMIN = 1087968824  # «GroupAnonymousBot»
SERVICE = {"new_chat_members", "left_chat_member", "new_chat_title", "new_chat_photo", "delete_chat_photo", "pinned_message",
           "video_chat_started", "video_chat_ended", "video_chat_participants_invited", "video_chat_scheduled",
           "message_auto_delete_timer_changed"}
_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# ====================== حافظه‌ی موقت ======================
ADM: dict = {}          # chat -> (زمان، {ids}, creator_id)
APR: dict = {}          # (chat, uid) -> (زمان، تأییدشده؟)
FL: dict = {}           # (chat, uid) -> deque زمان پیام‌ها (فلود)
RP: dict = {}           # (chat, uid) -> (هش پیام، تعداد، زمان) (تکرار)
THROTTLE: dict = {}     # کلید -> زمان آخرین اعلام
NORIGHTS: dict = {}     # chat -> زمانی که فهمیدیم بات دسترسی حذف/محدودیت نداره
LAST_WELCOME: dict = {}  # chat -> message_id آخرین خوش‌آمد
JOINS: dict = {}        # chat -> deque[(زمان، uid)] ورودی‌های اخیر (ضدرید)
RAID: dict = {}         # chat -> تا چه زمانی حالت ضدرید فعاله
GBAN: set | None = None  # آیدی‌های بن سراسری (lazy)
_ME: dict = {}


def _prune(d: dict, limit: int = 6000):
    if len(d) > limit:
        for k in list(d)[: len(d) - limit // 2]:
            d.pop(k, None)


def throttle(key, secs: float) -> bool:
    """True = اجازه‌ی اعلام (از آخرین اعلام با همین کلید secs ثانیه گذشته)."""
    now = time.time()
    if now - THROTTLE.get(key, 0) < secs:
        return False
    THROTTLE[key] = now
    _prune(THROTTLE)
    return True


async def get_me(bot: Bot):
    if "u" not in _ME:
        _ME["u"] = await bot.me()
    return _ME["u"]


def thr(m: Message):
    return m.message_thread_id if m.is_topic_message else None


# ====================== ابزار تلگرام ======================
def _norights(e: Exception) -> bool:
    low = str(e).lower()
    return any(k in low for k in ("not enough rights", "chat_admin_required", "administrator rights", "need to be admin",
                                  "not an administrator", "have no rights"))


async def try_delete(bot: Bot, cid: int, mid: int) -> bool:
    try:
        await bot.delete_message(cid, mid)
        return True
    except TelegramBadRequest as e:
        if _norights(e):
            NORIGHTS[cid] = time.time()
    except TelegramForbiddenError:
        NORIGHTS[cid] = time.time()
    except Exception:
        pass
    return False


async def say(bot: Bot, cid: int, text: str, thread=None, ttl=None, reply_to=None, markup=None):
    kw = dict(message_thread_id=thread, reply_parameters=rp_of(reply_to), reply_markup=markup)
    try:
        sent = await bot.send_message(cid, text, **kw)
    except TelegramBadRequest:  # متن سفارشیِ اونر HTML خراب داشت
        try:
            sent = await bot.send_message(cid, strip_tags(text), parse_mode=None, **kw)
        except Exception:
            return None
    except Exception:
        return None
    if ttl:
        async def later():
            await asyncio.sleep(ttl)
            await safe_delete(bot, cid, sent.message_id)
        spawn(later())
    return sent


def ttl_of(cid) -> int:
    return C.i(cid, "notice_ttl") or 0


async def admin_info(bot: Bot, cid: int):
    now = time.time()
    hit = ADM.get(cid)
    if hit and now - hit[0] < 90:
        return hit[1], hit[2]
    try:
        lst = await bot.get_chat_administrators(cid)
        ids = {a.user.id for a in lst}
        creator = next((a.user.id for a in lst if a.status == CMS.CREATOR), 0)
        users = [(a.user.id, a.user.full_name) for a in lst if not a.user.is_bot]
    except Exception:
        ids, creator, users = (hit[1], hit[2], hit[3]) if hit else (set(), 0, [])
    ADM[cid] = (now, ids, creator, users)
    _prune(ADM, 3000)
    return ids, creator


async def admin_users(bot: Bot, cid: int) -> list:
    await admin_info(bot, cid)
    return ADM.get(cid, (0, set(), 0, []))[3]


async def is_admin(bot: Bot, cid: int, uid: int) -> bool:
    if is_staff(uid) or uid == ANON_ADMIN:
        return True
    return uid in (await admin_info(bot, cid))[0]


async def is_exempt(bot: Bot, cid: int, uid: int) -> bool:
    if is_staff(uid) or uid == ANON_ADMIN:
        return True
    if await approved(cid, uid):
        return True
    ids, creator = await admin_info(bot, cid)
    return uid in ids if C.b(cid, "ex_admin") else uid == creator


async def bot_status(bot: Bot, cid: int) -> dict:
    """دسترسی‌های بات تو گروه (برای /gm و پنل)."""
    me = await get_me(bot)
    try:
        mem = await bot.get_chat_member(cid, me.id)
    except Exception as e:
        return dict(ok=False, err=str(e)[:120])
    adm = mem.status in (CMS.ADMINISTRATOR, CMS.CREATOR)
    own = mem.status == CMS.CREATOR

    def g(k):
        return adm and (own or bool(getattr(mem, k, False)))
    return dict(ok=True, admin=adm, delete=g("can_delete_messages"), restrict=g("can_restrict_members"),
                pin=g("can_pin_messages"), invite=g("can_invite_users"))


# ====================== دیتابیس: اخطار، تأییدشده‌ها، آمار ======================
async def warn_get(cid, uid) -> int:
    row = await db.one("SELECT warns FROM gm_users WHERE chat_id=? AND user_id=?", cid, uid)
    return row[0] if row else 0


async def warn_set(cid, uid, n: int) -> int:
    n = max(0, n)
    await db.x("INSERT INTO gm_users(chat_id,user_id,warns) VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET warns=excluded.warns",
               cid, uid, n)
    return n


async def warn_add(cid, uid, delta: int = 1) -> int:
    return await warn_set(cid, uid, await warn_get(cid, uid) + delta)


async def approved(cid, uid) -> bool:
    now = time.time()
    hit = APR.get((cid, uid))
    if hit and now - hit[0] < 120:
        return hit[1]
    row = await db.one("SELECT approved FROM gm_users WHERE chat_id=? AND user_id=?", cid, uid)
    val = bool(row and row[0])
    APR[(cid, uid)] = (now, val)
    _prune(APR)
    return val


async def approve_set(cid, uid, val: bool):
    await db.x("INSERT INTO gm_users(chat_id,user_id,approved) VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET approved=excluded.approved",
               cid, uid, 1 if val else 0)
    APR.pop((cid, uid), None)


async def gban_ids() -> set:
    global GBAN
    if GBAN is None:
        GBAN = {r[0] for r in await db.q("SELECT user_id FROM gm_gban")}
    return GBAN


# ====================== اقدام‌ها (سکوت/بن/اخراج) ======================
MUTE_PERMS = ChatPermissions(can_send_messages=False)
PERM_FIELDS = ["can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos", "can_send_videos",
               "can_send_video_notes", "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
               "can_add_web_page_previews", "can_change_info", "can_invite_users", "can_pin_messages", "can_manage_topics"]


async def restore_perms(bot: Bot, cid: int, uid: int, force_send: bool = False):
    """مجوزهای پیش‌فرض گروه رو به کاربر برمی‌گردونه (رفع سکوت)."""
    ch = await bot.get_chat(cid)
    p = getattr(ch, "permissions", None)
    kw = {}
    for f in PERM_FIELDS:
        if f not in ChatPermissions.model_fields:
            continue
        v = getattr(p, f, None) if p else None
        if f.startswith("can_send") or f == "can_add_web_page_previews":
            kw[f] = True if (v is None or force_send) else bool(v)
        else:
            kw[f] = bool(v) if v is not None else (f == "can_invite_users")
    await bot.restrict_chat_member(cid, uid, permissions=ChatPermissions(**kw))


async def do_action(bot: Bot, cid: int, uid: int, act: str, minutes: int = 0):
    """None = موفق | رشته = متن خطا."""
    try:
        if act == "mute":
            until = int(time.time()) + minutes * 60 if minutes and minutes > 0 else None
            await bot.restrict_chat_member(cid, uid, permissions=MUTE_PERMS, until_date=until)
        elif act == "unmute":
            await restore_perms(bot, cid, uid, force_send=True)
        elif act == "ban":
            await bot.ban_chat_member(cid, uid)
        elif act == "unban":
            await bot.unban_chat_member(cid, uid, only_if_banned=True)
        elif act == "kick":
            await bot.ban_chat_member(cid, uid)
            await bot.unban_chat_member(cid, uid, only_if_banned=True)
        return None
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        if _norights(e):
            NORIGHTS[cid] = time.time()
        log.warning("gm action %s on %s/%s failed: %s", act, cid, uid, e)
        return str(e)[:160]
    except Exception as e:  # noqa: BLE001
        log.exception("gm action failed")
        return str(e)[:160]


def pseudo_user(uid: int, name: str = "", username: str = "") -> User:
    return User(id=uid, is_bot=False, first_name=name or "کاربر", username=username or None)


def mention(uid: int, name: str = "") -> str:
    return f'<a href="tg://user?id={uid}">{H.escape(name or "کاربر")}</a>'


async def log_action(bot: Bot, chat, u, cat: str, why: str, act: str, mins: int = 0):
    cid = chat.id
    try:
        await db.x("INSERT INTO gm_log(ts,chat_id,user_id,cat,act) VALUES(?,?,?,?,?)", int(time.time()), cid, u.id, cat, act)
    except Exception:
        log.exception("gm_log insert failed")
    want_chat = C.b(cid, "log_on") and C.s(cid, "log_chat").lstrip("-").isdigit()
    want_owner = C.b(cid, "owner_report")
    if not (want_chat or want_owner):
        return
    line = (f"🛡 <b>{H.escape(chat.title or '')}</b>\n👤 {mention(u.id, getattr(u, 'full_name', ''))} (<code>{u.id}</code>)\n"
            f"📌 {H.escape(why)} ← <b>{C.ACT_NAME.get(act, act)}</b>" + (f" ({mins} دقیقه)" if act == "mute" and mins else ""))

    async def send():
        if want_chat:
            try:
                await bot.send_message(int(C.s(cid, "log_chat")), line)
            except Exception as e:  # noqa: BLE001
                log.warning("gm log chat failed: %s", e)
        if want_owner:
            await notify_owners(bot, line)
    spawn(send())


async def give_warn(bot: Bot, cid: int, uid: int):
    """(تعداد اخطار، سقف، مجازات سخت یا None، مدت، خطا)."""
    n = await warn_add(cid, uid)
    mx = C.i(cid, "warn_max")
    if n < mx:
        return n, mx, None, 0, None
    await warn_set(cid, uid, 0)
    act, mins = C.s(cid, "warn_act"), C.i(cid, "warn_min")
    return n, mx, act, mins, await do_action(bot, cid, uid, act, mins)


def _render(tpl: str, chat, u, **extra) -> str:
    rep = {"{" + k + "}": v for k, v in extra.items()}
    return fill(tpl, user=u, chat=chat, extra=rep)


async def apply_penalty(bot: Bot, chat, u, cat: str, why: str, thread=None, markup=None):
    """مجازات یه تخلف (delete قبلاً انجام شده)؛ اعلام و لاگ هم اینجاست."""
    cid = chat.id
    act, mins = C.s(cid, f"{cat}_act"), C.i(cid, f"{cat}_min")
    warns, mx, final, err = 0, C.i(cid, "warn_max"), act, None
    why_txt = why
    if act == "warn":
        warns, mx, hard, hmin, err = await give_warn(bot, cid, u.id)
        if hard:
            final, mins = hard, hmin
            tpl = C.s(cid, "txt_warnmax")
            if not tpl:
                tpl, why_txt = C.ACT_TPL[final], f"رسیدن به سقف اخطار ({mx})"
        else:
            tpl = C.s(cid, f"txt_{cat}_warn")
    elif act in ("mute", "kick", "ban"):
        err = await do_action(bot, cid, u.id, act, mins)
        tpl = C.s(cid, f"txt_{cat}_{act}")
    else:
        tpl = C.s(cid, f"txt_{cat}_del")
    if err:  # بات دسترسی نداشت؛ اعلام «سکوت شدید» دروغه
        return
    await log_action(bot, chat, u, cat, why, final, mins)
    if C.b(cid, f"{cat}_notice") and throttle(("n", cid, u.id, cat), 8):
        text = _render(tpl, chat, u, minutes=mins, reason=why_txt, warns=warns, max=mx, action=C.ACT_NAME.get(final, final))
        await say(bot, cid, text, thread, ttl=ttl_of(cid) or None, markup=markup)


# ====================== تشخیص تخلف ======================
@lru_cache(maxsize=256)
def _words(raw: str) -> tuple:
    return tuple(w for w in (norm_text(x) for x in raw.split("\n")) if w)


_SQUASH = re.compile(r"[\s‌_.\-*+~`'\"،؛:;!?؟|/\\]+")
_TG = re.compile(r"(?<![\w/])(?:t\.me|telegram\.me|telegram\.dog)/[^\s<>\"']+", re.I)
_EN = re.compile(r"[A-Za-z]")
_FA = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_AT = re.compile(r"@\w+")
_PHONE = re.compile(r"(?<!\d)(?:\+\d[\d\s-]{8,16}\d|0?9\d{2}[\s-]?\d{3}[\s-]?\d{4})(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_AR = re.compile("[ةىيكأإؤٱ\u064b-\u0652]")
_RU = re.compile("[\u0400-\u04ff]")
_ZH = re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F1E6-\U0001F1FF]")


def word_hit(text: str, cid: int) -> bool:
    raw = C.s(cid, "words")
    if not raw or not text:
        return False
    ws = _words(raw)
    if not ws:
        return False
    t = norm_text(text)
    mode = C.s(cid, "word_mode")
    if match_words(t, ws, mode):
        return True
    if mode == "contains" and C.b(cid, "word_squash"):
        sq = _SQUASH.sub("", t)
        return any(w.replace(" ", "") in sq for w in ws)
    return False


def _dom(x: str) -> str:
    x = x.strip().lower()
    x = re.sub(r"^[a-z]+://", "", x)
    x = x[4:] if x.startswith("www.") else x
    return x.split("/")[0]


_LINK_LOCKS = ("lk_link", "lk_invite", "lk_hidden", "lk_short", "lk_linkbtn")
_INV = re.compile(r"(?:t\.me|telegram\.me|telegram\.dog)/(?:\+|joinchat/)[\w-]+", re.I)
_TGHOSTS = ("t.me", "telegram.me", "telegram.dog", "telegram.org")
_SHORT = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "shorturl.at", "ow.ly", "buff.ly", "tiny.cc", "s.id",
          "lnkd.in", "v.gd", "clck.ru", "u.to", "qr.ae", "rebrand.ly", "bl.ink", "t.ly", "shorturl.asia", "l.instagram.com", "lnk.to"}
_BARE = re.compile(r"(?<![\w@./:-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|net|org|ir|info|biz|io|me|xyz|top|site|online|shop|store|app|dev|ly|"
                   r"tk|cc|ru|tv|club|link|live|pro|vip|cf|ml|ga|gq|co|ws|click|cloud|digital|bot|fun|icu|work|space|website)\b(?:/[^\s]*)?", re.I)


def _host(u: str) -> str:
    try:
        return (urlparse(u).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


async def link_reason(m: Message, cid: int, text: str, ents) -> str:
    """(v24) دلیل تخلف لینکی یا ''. قفل‌ها: لینک (همه/فقط تلگرام/فقط سایت) | لینک دعوت | لینک مخفی | لینک کوتاه | دکمه‌ی لینک‌دار.
    «لینک فقط برای تازه‌وارد» (link_newbie_min): بعد از اون مدت از ورود عضو، همه‌ی این قفل‌ها براش آزاده."""
    on = {k: C.b(cid, k) for k in _LINK_LOCKS}
    if not any(on.values()):
        return ""
    why = await _link_reason(m, cid, text, ents or [], on)
    if why and C.i(cid, "link_newbie_min") and m.from_user:
        row = await db.one("SELECT joined FROM gm_users WHERE chat_id=? AND user_id=?", cid, m.from_user.id)
        if not (row and row[0] and time.time() - row[0] < C.i(cid, "link_newbie_min") * 60):
            return ""
    return why


async def _link_reason(m: Message, cid: int, text: str, ents, on: dict) -> str:
    if on["lk_linkbtn"]:
        rm = m.reply_markup
        if rm and any(getattr(b_, "url", None) for row in (rm.inline_keyboard or []) for b_ in row):
            return C.LINK_WHY["lk_linkbtn"]
    cands = [u for u in extract_urls(text, ents) if not u.lower().startswith("tg:")]
    cands += ["https://" + x for x in _TG.findall(text)]
    if on["lk_link"] and C.b(cid, "link_bare"):
        cands += ["https://" + mt.group(0).rstrip(".,،") for mt in _BARE.finditer(text)]
    if not cands:
        return ""
    allow = [d for d in (_dom(x) for x in C.lst(cid, "link_allow")) if d]
    dl = [d for d in (await db.get("domains")).split(",") if d.strip()] if C.b(cid, "link_dl_ok") else []
    own = (getattr(m.chat, "username", None) or "").lower() if C.b(cid, "link_own_ok") else ""
    mode = C.s(cid, "link_mode")

    def allowed(u: str) -> bool:
        if allow and platform_of(u, allow):
            return True
        if dl and platform_of(u, dl):
            return True
        return bool(own and re.match(r"https?://(?:t\.me|telegram\.me)/" + re.escape(own) + r"(?:[/?#]|$)", u, re.I))
    if on["lk_hidden"]:
        for e in ents:
            if e.type == "text_link" and e.url and not e.url.lower().startswith("tg:") and not allowed(e.url):
                vis, h = e.extract_from(text).lower(), _host(e.url)
                if h and h not in vis and e.url.lower() not in vis:
                    return C.LINK_WHY["lk_hidden"]
    for u in dict.fromkeys(cands):
        if allowed(u):
            continue
        host = _host(u)
        is_tg = host in _TGHOSTS or host.endswith(".t.me")
        if on["lk_invite"] and _INV.search(u):
            return C.LINK_WHY["lk_invite"]
        if on["lk_short"] and any(host == d or host.endswith("." + d) for d in _SHORT):
            return C.LINK_WHY["lk_short"]
        if on["lk_link"] and (mode == "all" or (mode == "tg" and is_tg) or (mode == "ext" and not is_tg)):
            return C.CATS["link"][1]
    return ""


async def detect(m: Message, cid: int):
    """(دسته، دلیل) یا None. پیام ادمین‌ها اینجا هنوز فیلتر نشده؛ معافیت بعداً چک میشه."""
    text = m.text or m.caption or ""
    ents = (m.entities if m.text is not None else m.caption_entities) or []
    etypes = {e.type for e in ents}
    why = await link_reason(m, cid, text, ents)
    if why:
        return "link", why
    if C.b(cid, "word_on") and word_hit(text, cid):
        return "word", C.CATS["word"][1]

    def lk(key):
        return C.b(cid, key)
    if lk("lk_nouser") and m.from_user and not m.from_user.username:
        return "lock", C.LOCK_WHY["lk_nouser"]
    checks = (
        ("lk_photo", bool(m.photo)), ("lk_video", bool(m.video)), ("lk_gif", bool(m.animation)),
        ("lk_sticker", bool(m.sticker)), ("lk_voice", bool(m.voice)), ("lk_audio", bool(m.audio)),
        ("lk_doc", bool(m.document and not m.animation)), ("lk_vnote", bool(m.video_note)),
        ("lk_contact", bool(m.contact)), ("lk_loc", bool(m.location or m.venue)), ("lk_poll", bool(m.poll)),
        ("lk_dice", bool(m.dice)), ("lk_story", bool(getattr(m, "story", None))),
        ("lk_fwd", bool((m.forward_origin or getattr(m, "forward_date", None)) and not m.is_automatic_forward)),
        ("lk_inline", bool(m.via_bot)),
        ("lk_spoiler", bool("spoiler" in etypes or getattr(m, "has_media_spoiler", None))),
        ("lk_code", bool(etypes & {"code", "pre"})),
        ("lk_caption", bool(m.caption)),
        ("lk_reply", bool(m.reply_to_message and not getattr(m.reply_to_message, "forum_topic_created", None))),
    )
    for key, hit in checks:
        if hit and lk(key):
            return "lock", C.LOCK_WHY[key]
    if text:
        if lk("lk_user") and (etypes & {"mention", "text_mention"} or _AT.search(text)):
            return "lock", C.LOCK_WHY["lk_user"]
        if lk("lk_hashtag") and etypes & {"hashtag", "cashtag"}:
            return "lock", C.LOCK_WHY["lk_hashtag"]
        if lk("lk_cmd") and (text.startswith("/") or "bot_command" in etypes):
            return "lock", C.LOCK_WHY["lk_cmd"]
        if lk("lk_en") or lk("lk_fa"):
            plain = _AT.sub(" ", URL_RE.sub(" ", text))
            if lk("lk_en") and _EN.search(plain):
                return "lock", C.LOCK_WHY["lk_en"]
            if lk("lk_fa") and _FA.search(plain):
                return "lock", C.LOCK_WHY["lk_fa"]
        if lk("lk_phone") and ("phone_number" in etypes or _PHONE.search(text.translate(_DIG))):
            return "lock", C.LOCK_WHY["lk_phone"]
        if lk("lk_email") and ("email" in etypes or _EMAIL.search(text)):
            return "lock", C.LOCK_WHY["lk_email"]
        if lk("lk_ar") and _AR.search(text):
            return "lock", C.LOCK_WHY["lk_ar"]
        if lk("lk_ru") and _RU.search(text):
            return "lock", C.LOCK_WHY["lk_ru"]
        if lk("lk_zh") and _ZH.search(text):
            return "lock", C.LOCK_WHY["lk_zh"]
        ml = C.i(cid, "max_lines")
        if ml and text.count("\n") + 1 > ml:
            return "lock", f"ارسال پیام بیشتر از {ml} خط"
        mx = C.i(cid, "max_len")
        if mx and len(text) > mx:
            return "lock", f"ارسال پیام بلندتر از {mx} کاراکتر"
        mm = C.i(cid, "max_mention")
        if mm and len(_AT.findall(text)) > mm:
            return "lock", f"ارسال بیش از {mm} منشن در یک پیام"
        me_ = C.i(cid, "max_emoji")
        if me_ and len(_EMOJI.findall(text)) > me_:
            return "lock", f"ارسال بیش از {me_} ایموجی در یک پیام"
    if lk("lk_text") and m.text is not None and not (m.photo or m.video or m.document or m.sticker):
        return "lock", C.LOCK_WHY["lk_text"]
    return None


async def newbie_hit(m: Message, cid: int, uid: int):
    """عضو تازه (تو مهلت newbie_min) لینک/فوروارد/رسانه نمیتونه بفرسته."""
    mins = C.i(cid, "newbie_min")
    if not mins:
        return None
    ents = (m.entities if m.text is not None else m.caption_entities) or []
    plain = (m.text is not None and not ({e.type for e in ents} & {"url", "text_link"}) and not m.via_bot
             and not (m.forward_origin and not m.is_automatic_forward) and "://" not in m.text and not _TG.search(m.text))
    if plain:
        return None
    row = await db.one("SELECT joined FROM gm_users WHERE chat_id=? AND user_id=?", cid, uid)
    if row and row[0] and time.time() - row[0] < mins * 60:
        return "lock", f"ارسال لینک/رسانه در {mins} دقیقه‌ی اول عضویت"
    return None


def flood_hit(m: Message, cid: int) -> bool:
    if not C.b(cid, "flood_on"):
        return False
    key, now = (cid, m.from_user.id), time.monotonic()
    n, secs = C.i(cid, "flood_n"), C.i(cid, "flood_s")
    dq = FL.setdefault(key, deque(maxlen=80))
    dq.append(now)
    while dq and now - dq[0] > secs:
        dq.popleft()
    hit = n > 0 and len(dq) >= n
    rep = C.i(cid, "flood_rep")
    txt = m.text or m.caption
    if rep > 0 and txt:
        h = hash(norm_text(txt))
        rec = RP.get(key)
        cnt = rec[1] + 1 if rec and rec[0] == h and now - rec[2] < 60 else 1
        RP[key] = (h, cnt, now)
        hit = hit or cnt >= rep
    if hit:
        dq.clear()
        RP.pop(key, None)
    _prune(FL)
    _prune(RP)
    return hit


def night_active(cid: int) -> bool:
    def mins(v):
        try:
            h, mi = v.split(":")
            return int(h) * 60 + int(mi)
        except (ValueError, AttributeError):
            return None
    a, b = mins(C.s(cid, "night_from")), mins(C.s(cid, "night_to"))
    if a is None or b is None or a == b:
        return False
    n = now_local()
    cur = n.hour * 60 + n.minute
    return a <= cur < b if a < b else (cur >= a or cur < b)


# ====================== میدل‌ور اصلی ======================
async def enforce(m: Message, bot: Bot, edited: bool = False) -> bool:
    """True = پیام متخلف بود و پردازشش تموم شد (بقیه‌ی هندلرها صدا زده نشن)."""
    chat = m.chat
    if chat.type not in GROUPS:
        return False
    cid = chat.id
    if not C.b(cid, "on"):
        return False
    if m.content_type in SERVICE:
        if not edited:
            await on_service(m, bot)
        return False
    u = m.from_user
    sc = m.sender_chat
    if sc and sc.id != cid and not m.is_automatic_forward and C.b(cid, "lk_channel") and time.time() - NORIGHTS.get(cid, 0) >= 300:
        # (v24) پیام با هویت یه کانال (نه ادمین ناشناس خود گروه و نه فوروارد خودکار کانال لینک‌شده)
        if await try_delete(bot, cid, m.message_id) and throttle(("chn", cid, sc.id), 30):
            await say(bot, cid, "🚫 ارسال پیام با هویت کانال تو این گروه ممنوعه.", thr(m), ttl=ttl_of(cid) or None)
        return True
    if not u or m.sender_chat or u.is_bot or u.id == ANON_ADMIN:
        return False
    if time.time() - NORIGHTS.get(cid, 0) < 300:
        return False
    if C.b(cid, "gban_on") and u.id in await gban_ids() and not is_owner(u.id):
        await try_delete(bot, cid, m.message_id)
        if not await do_action(bot, cid, u.id, "ban"):
            await log_action(bot, chat, u, "gban", "کاربر بن سراسری", "ban")
        return True
    viol = None
    if edited and C.b(cid, "lk_edit"):
        viol = ("lock", C.LOCK_WHY["lk_edit"])
    elif C.b(cid, "lockall"):
        viol = ("sys", "lockall")
    elif C.b(cid, "night_on") and night_active(cid):
        viol = ("sys", "night")
    if viol is None and not edited and flood_hit(m, cid):
        viol = ("flood", C.CATS["flood"][1])
    if viol is None:
        viol = await detect(m, cid)
    if viol is None and not edited:
        viol = await newbie_hit(m, cid, u.id)
    if viol is None and not edited and C.b(cid, "fj_on") and C.lst(cid, "fj_chats") and not await is_exempt(bot, cid, u.id):
        if await fj_missing(bot, cid, u.id):  # (v24) جوین اجباری کانال
            viol = ("fj", C.CATS["fj"][1])
    if viol is None:
        return False
    if await is_exempt(bot, cid, u.id):
        return False
    cat, why = viol
    if not await try_delete(bot, cid, m.message_id):
        return False  # نتونستیم پاک کنیم (دسترسی نیست) = تخلفی ثبت نمیشه که الکی مجازات نشه
    if cat == "sys":
        key = "txt_lockall" if why == "lockall" else "txt_night"
        notice = True if why == "lockall" else C.b(cid, "night_notice")
        if notice and throttle(("sys", cid, why), 600):
            text = _render(C.s(cid, key), chat, u, **{"from": C.s(cid, "night_from"), "to": C.s(cid, "night_to")})
            await say(bot, cid, text, thr(m), ttl=ttl_of(cid) or None)
        return True
    await apply_penalty(bot, chat, u, cat, why, thr(m), markup=await fj_markup(bot, cid) if cat == "fj" else None)
    return True


# ====================== جوین اجباری کانال برای اعضای گروه (v24) ======================
FJ: dict = {}        # (chat, uid) -> (زمان، [کانال‌هایی که عضو نیست])
FJ_LINK: dict = {}   # ref -> (url, title)


def _fj_ref(x: str):
    x = (x or "").strip()
    x = re.sub(r"^https?://t\.me/", "@", x)
    if re.fullmatch(r"-?\d{5,20}", x):
        return int(x)
    return x if x.startswith("@") else "@" + x.lstrip("@")


async def fj_missing(bot: Bot, cid: int, uid: int) -> list:
    now = time.time()
    hit = FJ.get((cid, uid))
    if hit and now - hit[0] < 60:
        return hit[1]
    miss = []
    for raw in C.lst(cid, "fj_chats")[:5]:
        try:
            cm = await bot.get_chat_member(_fj_ref(raw), uid)
            st = getattr(cm.status, "value", cm.status)
            if st in ("left", "kicked") or (st == "restricted" and getattr(cm, "is_member", True) is False):
                miss.append(raw)
        except Exception as e:  # noqa: BLE001  — ربات تو اون کانال ادمین نیست/کانال پیدا نشد: اون کانال چک نمیشه
            if throttle(("fjerr", cid, raw), 600):
                log.warning("forced join check failed for %s: %s", raw, e)
    FJ[(cid, uid)] = (now, miss)
    _prune(FJ, 6000)
    return miss


async def fj_markup(bot: Bot, cid: int):
    rows, label = [], C.s(cid, "fj_btn") or "📢 عضویت تو کانال"
    for raw in C.lst(cid, "fj_chats")[:5]:
        ref = _fj_ref(raw)
        info = FJ_LINK.get(ref)
        if not info:
            url, title = (f"https://t.me/{ref[1:]}" if isinstance(ref, str) else ""), ""
            try:
                ch = await bot.get_chat(ref)
                title = ch.title or ""
                url = f"https://t.me/{ch.username}" if ch.username else (ch.invite_link or url)
            except Exception:  # noqa: BLE001
                pass
            info = FJ_LINK[ref] = (url, title)
            _prune(FJ_LINK, 500)
        if info[0]:
            rows.append([btn((f"{label}: {info[1]}" if info[1] else label)[:60], url=info[0], color="blue")])
    rows.append([btn("✅ عضو شدم", f"fjc:{cid}", color="green")])
    return kb(rows)


@router.callback_query(F.data.startswith("fjc:"))
async def cb_fj_check(cb: CallbackQuery):
    try:
        cid = int(cb.data.split(":")[1])
    except ValueError:
        return await cb.answer()
    FJ.pop((cid, cb.from_user.id), None)
    miss = await fj_missing(cb.bot, cid, cb.from_user.id)
    await cb.answer("✅ عضویتت تأیید شد؛ می‌تونی پیام بدی." if not miss else "❌ هنوز تو همه‌ی کانال‌ها عضو نشدی.", show_alert=True)
    if not miss and cb.message:
        await try_delete(cb.bot, cb.message.chat.id, cb.message.message_id)


class GroupModMiddleware(BaseMiddleware):
    def __init__(self, edited: bool = False):
        self.edited = edited

    async def __call__(self, handler, event, data):
        if isinstance(event, Message) and event.chat.type in GROUPS:
            try:
                if await enforce(event, data["bot"], self.edited):
                    return None
            except Exception:  # noqa: BLE001  — خطا تو مدیریت گروه نباید کل ربات رو از کار بندازه
                log.exception("gm enforce failed")
        return await handler(event, data)


# ====================== پیام‌های سرویسی: خوش‌آمد، کپچا، خداحافظی ======================
async def send_welcome(bot: Bot, chat, user, thread=None):
    cid = chat.id
    tpl = C.s(cid, "txt_welcome")
    if not (C.b(cid, "wl_on") and tpl):
        return
    extra = {}
    if "{count}" in tpl:
        try:
            extra["count"] = await bot.get_chat_member_count(cid)
        except Exception:
            extra["count"] = ""
    if C.b(cid, "wl_prev"):
        prev = LAST_WELCOME.pop(cid, None)
        if prev:
            await try_delete(bot, cid, prev)
    sent = await say(bot, cid, _render(tpl, chat, user, **extra), thread, ttl=C.i(cid, "wl_ttl") or None)
    if sent:
        LAST_WELCOME[cid] = sent.message_id
        _prune(LAST_WELCOME, 3000)


async def start_captcha(bot: Bot, m: Message, u: User) -> bool:
    cid = m.chat.id
    if await do_action(bot, cid, u.id, "mute", 0):
        return False  # دسترسی نیست؛ بدون کپچا ادامه بده
    secs = C.i(cid, "cap_sec")
    text = _render(C.s(cid, "txt_captcha"), m.chat, u, sec=secs)
    mk = kb([[btn(C.s(cid, "cap_btn"), f"gmc:{cid}:{u.id}", color="green")]])
    sent = await say(bot, cid, text, thr(m), markup=mk)
    if not sent:
        await do_action(bot, cid, u.id, "unmute")
        return False
    await db.x("INSERT OR REPLACE INTO gm_pending(chat_id,user_id,mid,deadline) VALUES(?,?,?,?)", cid, u.id, sent.message_id, int(time.time()) + secs)
    return True


async def raid_note(bot: Bot, m: Message, u: User) -> bool:
    """ورود مشکوک دسته‌جمعی؟ True = همین عضو مجازات شد و خوش‌آمد/کپچا نمی‌خواد."""
    cid, now = m.chat.id, time.time()
    dq = JOINS.setdefault(cid, deque(maxlen=300))
    dq.append((now, u.id))
    secs, mins, act = C.i(cid, "raid_s"), C.i(cid, "raid_min"), C.s(cid, "raid_act")
    while dq and now - dq[0][0] > secs:
        dq.popleft()
    _prune(JOINS, 3000)
    if RAID.get(cid, 0) <= now:
        if len(dq) < C.i(cid, "raid_n"):
            return False
        RAID[cid] = now + mins * 60
        await say(bot, cid, _render(C.s(cid, "txt_raid"), m.chat, u, minutes=mins), thr(m), ttl=ttl_of(cid) or None)
        for _t, vid in list(dq):
            if vid != u.id and not await do_action(bot, cid, vid, act, mins):
                await log_action(bot, m.chat, pseudo_user(vid), "raid", "ورود دسته‌جمعی مشکوک (ضدرید)", act, mins)
    if await do_action(bot, cid, u.id, act, mins):
        return False
    await log_action(bot, m.chat, u, "raid", "ورود دسته‌جمعی مشکوک (ضدرید)", act, mins)
    return True


def _name_has_link(u: User) -> bool:
    txt = f"{u.full_name or ''} {u.username or ''}"
    return bool(URL_RE.search(txt) or _TG.search(txt) or "@" in (u.full_name or "") or _BARE.search(txt))


async def on_service(m: Message, bot: Bot):
    cid, chat = m.chat.id, m.chat
    ct = m.content_type
    try:
        if ct == "new_chat_members":
            me = await get_me(bot)
            adder = m.from_user
            for u in (m.new_chat_members or [])[:6]:
                if u.id == me.id:
                    continue
                await db.x("INSERT INTO gm_users(chat_id,user_id,joined) VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET joined=excluded.joined",
                           cid, u.id, int(time.time()))
                if C.b(cid, "gban_on") and u.id in await gban_ids():
                    if not await do_action(bot, cid, u.id, "ban"):
                        await log_action(bot, chat, u, "gban", "کاربر بن سراسری", "ban")
                    continue
                if u.is_bot:
                    if (C.b(cid, "lk_botadd") and adder and adder.id != u.id and not await is_exempt(bot, cid, adder.id)
                            and not await is_exempt(bot, cid, u.id)):
                        if not await do_action(bot, cid, u.id, "ban"):
                            await say(bot, cid, _render(C.s(cid, "txt_botadd"), chat, adder), thr(m), ttl=ttl_of(cid) or None)
                    continue
                if not await is_exempt(bot, cid, u.id):
                    if C.b(cid, "raid_on") and not (adder and adder.id != u.id and await is_exempt(bot, cid, adder.id)) \
                            and await raid_note(bot, m, u):
                        continue
                    if C.b(cid, "link_name") and _name_has_link(u):
                        await apply_penalty(bot, chat, u, "link", C.LINK_WHY["link_name"], thr(m))
                        if C.s(cid, "link_act") in ("mute", "kick", "ban"):
                            continue
                    if C.b(cid, "word_name") and word_hit(f"{u.full_name} {u.username or ''}", cid):
                        await apply_penalty(bot, chat, u, "word", "نام یا یوزرنیم نامناسب", thr(m))
                        if C.s(cid, "word_act") in ("mute", "kick", "ban"):
                            continue
                if C.b(cid, "cap_on") and not await is_exempt(bot, cid, u.id) and await start_captcha(bot, m, u):
                    continue
                await send_welcome(bot, chat, u, thr(m))
        elif ct == "left_chat_member":
            u = m.left_chat_member
            if u and not u.is_bot and C.b(cid, "bye_on") and C.s(cid, "txt_bye"):
                await say(bot, cid, _render(C.s(cid, "txt_bye"), chat, u), thr(m), ttl=ttl_of(cid) or None)
    except Exception:  # noqa: BLE001
        log.exception("gm service handling failed")
    if C.b(cid, "lk_service"):
        await try_delete(bot, cid, m.message_id)


@router.callback_query(F.data.startswith("gmc:"))
async def cb_captcha(cb: CallbackQuery):
    try:
        _, cid_s, uid_s = cb.data.split(":")
        cid, uid = int(cid_s), int(uid_s)
    except ValueError:
        return await cb.answer()
    if cb.from_user.id != uid:
        return await cb.answer("⛔️ این دکمه مال شما نیست.", show_alert=True)
    row = await db.one("SELECT mid FROM gm_pending WHERE chat_id=? AND user_id=?", cid, uid)
    if not row:
        return await cb.answer("⌛️ مهلتت تموم شده.", show_alert=True)
    try:
        await restore_perms(cb.bot, cid, uid)  # کپچا: مجوز پیش‌فرض خود گروه برگرده
    except Exception as e:  # noqa: BLE001
        return await cb.answer("⚠️ خطا: " + str(e)[:150], show_alert=True)
    await db.x("DELETE FROM gm_pending WHERE chat_id=? AND user_id=?", cid, uid)
    await cb.answer("✅ تأیید شدی؛ خوش اومدی!")
    await try_delete(cb.bot, cid, row[0])
    chat = cb.message.chat if cb.message else None
    if chat:
        await send_welcome(cb.bot, chat, cb.from_user, cb.message.message_thread_id if cb.message.is_topic_message else None)


async def janitor(bot: Bot):
    """هر ۱۵ ثانیه: کپچاهای منقضی ← اخراج/بن؛ هر ساعت: پاک‌سازی لاگ قدیمی."""
    last_clean = 0.0
    while True:
        try:
            now = int(time.time())
            for cid, uid, mid in await db.q("SELECT chat_id,user_id,mid FROM gm_pending WHERE deadline<=?", now):
                await db.x("DELETE FROM gm_pending WHERE chat_id=? AND user_id=?", cid, uid)
                await do_action(bot, cid, uid, C.s(cid, "cap_act") if C.s(cid, "cap_act") in ("kick", "ban") else "kick")
                await try_delete(bot, cid, mid)
            if time.time() - last_clean > 3600:
                last_clean = time.time()
                await db.x("DELETE FROM gm_log WHERE ts<?", now - 30 * 86400)
        except Exception:  # noqa: BLE001
            log.exception("gm janitor failed")
        await asyncio.sleep(15)


# ====================== دستورهای ادمین ======================
SLASH = {"mute": "mute", "unmute": "unmute", "ban": "ban", "unban": "unban", "kick": "kick", "warn": "warn", "unwarn": "unwarn",
         "resetwarns": "resetwarns", "warns": "warns", "del": "del", "purge": "purge", "approve": "approve", "unapprove": "unapprove",
         "approved": "approved", "lock": "lock", "unlock": "unlock", "filter": "filter", "unfilter": "unfilter", "filters": "filters",
         "setwelcome": "setwelcome", "setrules": "setrules", "rules": "rules", "pin": "pin", "unpin": "unpin", "gm": "status",
         "report": "report", "info": "info", "settings": "settings", "gmsettings": "settings",
         "id": "id", "admins": "admins", "stats": "stats", "link": "link", "unpinall": "unpinall", "promote": "promote", "demote": "demote",
         "addreply": "addreply", "delreply": "delreply", "replies": "replies", "close": "close", "open": "open",
         "addmgr": "addmgr", "delmgr": "delmgr", "mgrs": "mgrs"}
PUBLIC_CMDS = {"id", "admins"}   # (v24) برای همه‌ی اعضا (اگه «دستورهای عمومی» روشن باشه)
MGR_CMDS = {"addmgr", "delmgr", "mgrs"}  # فقط اونر ربات
PERSIAN = sorted([
    ("رفع سکوت", "unmute"), ("حذف سکوت", "unmute"), ("رفع بن", "unban"), ("حذف بن", "unban"), ("حذف اخطار", "unwarn"),
    ("ریست اخطار", "resetwarns"), ("لغو تایید", "unapprove"), ("لغو تأیید", "unapprove"), ("حذف فیلتر", "unfilter"),
    ("باز کردن", "unlock"), ("بازکردن", "unlock"), ("تنظیم قوانین", "setrules"), ("تنظیم خوشامد", "setwelcome"),
    ("تنظیم خوش آمد", "setwelcome"), ("حذف پین", "unpin"), ("سکوت", "mute"), ("بیصدا", "mute"), ("بی صدا", "mute"), ("بن", "ban"),
    ("اخراج", "kick"), ("اخطارها", "warns"), ("اخطار", "warn"), ("پاکسازی", "purge"), ("حذف", "del"), ("پاک", "del"),
    ("تایید", "approve"), ("تأیید", "approve"), ("معاف", "approve"), ("قفل", "lock"), ("فیلترها", "filters"), ("فیلتر", "filter"),
    ("قوانین", "rules"), ("پین", "pin"), ("وضعیت گروه", "status"), ("ریپورت", "report"), ("گزارش", "report"),
    ("اطلاعات", "info"), ("تنظیمات", "settings"),
    ("آیدی", "id"), ("ادمین‌ها", "admins"), ("ادمین ها", "admins"), ("آمار گروه", "stats"), ("لینک گروه", "link"),
    ("حذف همه پین", "unpinall"), ("ارتقا", "promote"), ("عزل", "demote"), ("افزودن پاسخ", "addreply"), ("حذف پاسخ", "delreply"),
    ("پاسخ‌ها", "replies"), ("پاسخ ها", "replies"), ("بستن چت", "close"), ("بازشدن چت", "open"),
    ("افزودن مدیر ربات", "addmgr"), ("مدیر ربات", "addmgr"), ("حذف مدیر ربات", "delmgr"), ("لغو مدیر ربات", "delmgr"), ("مدیران ربات", "mgrs"),
], key=lambda x: -len(x[0]))
_SLASH_RE = re.compile(r"^/([A-Za-z_]+)(?:@(\w+))?(?:[ \t\r\n]+(.*))?$", re.S)


def parse_cmd(text: str, botname: str):
    t = (text or "").strip()
    if not t:
        return None
    if t.startswith("/"):
        mt = _SLASH_RE.match(t)
        if not mt:
            return None
        cmd = SLASH.get(mt.group(1).lower())
        if not cmd or (mt.group(2) and mt.group(2).lower() != (botname or "").lower()):
            return None
        return cmd, (mt.group(3) or "").strip()
    for alias, cmd in PERSIAN:
        if t == alias or t.startswith(alias + " ") or t.startswith(alias + "\n"):
            return cmd, t[len(alias):].strip()
    return None


class GmCmd(Filter):
    async def __call__(self, m: Message, bot: Bot):
        if m.chat.type not in GROUPS or not m.text or not m.from_user:
            return False
        cid = m.chat.id
        if not C.b(cid, "on"):
            return False
        p = parse_cmd(m.text, (await get_me(bot)).username)
        if not p:
            return False
        cmd, args = p
        if cmd == "rules":
            return {"gm_cmd": cmd, "gm_args": args} if C.b(cid, "rules_on") and C.s(cid, "txt_rules") else False
        if cmd == "report":
            return {"gm_cmd": cmd, "gm_args": args} if C.b(cid, "report_on") and m.reply_to_message else False
        if cmd in PUBLIC_CMDS and C.b(cid, "pub_cmds") and (m.text.startswith("/") or not args):
            return {"gm_cmd": cmd, "gm_args": args}  # فارسی فقط وقتی کل پیام همون کلمه باشه (حرف عادیِ «آیدی ...» دستور حساب نشه)
        uid = m.from_user.id
        ok = is_staff(uid) or uid == ANON_ADMIN or (C.b(cid, "cmd_admin") and await is_admin(bot, cid, uid))
        return {"gm_cmd": cmd, "gm_args": args} if ok else False


_UNITS = {"m": 1, "min": 1, "دقیقه": 1, "h": 60, "hr": 60, "ساعت": 60, "d": 1440, "روز": 1440, "w": 10080, "هفته": 10080}
_DUR = re.compile(r"^(\d+)\s*(m|min|h|hr|d|w|دقیقه|ساعت|روز|هفته)?\b\s*", re.I)
FOREVER = ("دائم", "همیشه", "forever", "perm", "نامحدود")


def parse_dur(args: str, default: int):
    """(دقیقه، بقیه‌ی متن)؛ دقیقه=0 یعنی همیشه."""
    a = (args or "").translate(_DIG).strip()
    low = a.lower()
    for w in FOREVER:
        if low.startswith(w):
            return 0, a[len(w):].strip()
    mt = _DUR.match(a)
    if not mt:
        return default, a
    n = int(mt.group(1))
    unit = _UNITS.get((mt.group(2) or "m").lower(), 1)
    mins = n * unit
    return (0 if n == 0 else max(1, min(mins, 525600))), a[mt.end():].strip()


async def name_of(cid: int, uid: int) -> str:
    row = await db.one("SELECT name FROM group_members WHERE chat_id=? AND user_id=?", cid, uid) or await db.one(
        "SELECT name FROM users WHERE id=?", uid)
    return (row[0] if row else "") or "کاربر"


async def get_target(m: Message, args: str, use_reply: bool = True):
    """(uid, نام، بقیه‌ی آرگومان‌ها)؛ uid=None یعنی پیدا نشد."""
    cid = m.chat.id
    r = m.reply_to_message if use_reply else None
    if r and r.from_user and r.from_user.id != ANON_ADMIN and not r.sender_chat:
        return r.from_user.id, r.from_user.full_name, args
    parts = (args or "").translate(_DIG).split(None, 1)
    if not parts:
        return None, "", args
    first, rest = parts[0], (parts[1] if len(parts) > 1 else "")
    if first.lstrip("-").isdigit():
        uid = int(first)
        return uid, await name_of(cid, uid), rest
    if first.startswith("@") and len(first) > 2:
        un = first[1:].lower()
        row = (await db.one("SELECT user_id,name FROM group_members WHERE lower(username)=? ORDER BY (chat_id=?) DESC, ts DESC LIMIT 1", un, cid)
               or await db.one("SELECT id,name FROM users WHERE lower(username)=? LIMIT 1", un))
        if row:
            return row[0], row[1], rest
    return None, "", args


async def say_cmd(m: Message, bot: Bot, text: str):
    cid = m.chat.id
    await say(bot, cid, text, thr(m), ttl=ttl_of(cid) or None)
    if C.b(cid, "cmd_del"):
        await try_delete(bot, cid, m.message_id)


async def cmd_text(m: Message, bot: Bot, key: str, uid: int, name: str, **extra):
    cid = m.chat.id
    u = pseudo_user(uid, name)
    base = {"minutes": "", "reason": "-", "warns": "", "max": C.i(cid, "warn_max")}
    base.update(extra)
    return _render(C.s(cid, f"txt_cmd_{key}"), m.chat, u, **base)


NEED_TARGET = "↩️ روی پیام کاربر ریپلای کن (یا آیدی عددی/یوزرنیمش رو بعد از دستور بنویس)."


async def guard(bot: Bot, cid: int, uid: int):
    """متن خطا اگه نباید روی این کاربر اجرا بشه."""
    if uid == (await get_me(bot)).id:
        return "😅 منو که نمی‌تونی!"
    if await is_admin(bot, cid, uid):
        return "⛔️ روی ادمین‌ها قابل اجرا نیست."
    return None


async def _fail(m, bot, err):
    await say_cmd(m, bot, "⚠️ انجام نشد؛ ربات باید ادمین باشه و دسترسی «محدودکردن اعضا» داشته باشه.\n<code>" + H.escape(err or "")[:150] + "</code>")


async def c_punish(m, bot, cmd, args):
    cid = m.chat.id
    uid, name, rest = await get_target(m, args)
    if uid is None:
        return await say_cmd(m, bot, NEED_TARGET)
    if cmd in ("mute", "ban", "kick"):
        g = await guard(bot, cid, uid)
        if g:
            return await say_cmd(m, bot, g)
    mins = 0
    if cmd == "mute":
        mins, _ = parse_dur(rest, C.i(cid, "cmd_min"))
    err = await do_action(bot, cid, uid, cmd, mins)
    if err:
        return await _fail(m, bot, err)
    key = "mute_forever" if cmd == "mute" and mins == 0 else cmd
    if cmd == "unban":
        await warn_set(cid, uid, 0)
    await log_action(bot, m.chat, pseudo_user(uid, name), "cmd", f"دستور /{cmd} توسط {m.from_user.full_name}", cmd, mins)
    await say_cmd(m, bot, await cmd_text(m, bot, key, uid, name, minutes=mins))


async def c_warn(m, bot, cmd, args):
    cid = m.chat.id
    uid, name, rest = await get_target(m, args)
    if uid is None:
        return await say_cmd(m, bot, NEED_TARGET)
    mx = C.i(cid, "warn_max")
    if cmd == "warns":
        return await say_cmd(m, bot, await cmd_text(m, bot, "unwarn", uid, name, warns=await warn_get(cid, uid)))
    if cmd == "resetwarns":
        await warn_set(cid, uid, 0)
        return await say_cmd(m, bot, await cmd_text(m, bot, "resetwarns", uid, name))
    if cmd == "unwarn":
        n = await warn_add(cid, uid, -1)
        return await say_cmd(m, bot, await cmd_text(m, bot, "unwarn", uid, name, warns=n))
    g = await guard(bot, cid, uid)
    if g:
        return await say_cmd(m, bot, g)
    reason = rest.strip() or "-"
    n, mx, hard, hmin, err = await give_warn(bot, cid, uid)
    await log_action(bot, m.chat, pseudo_user(uid, name), "cmd", f"اخطار دستوری: {reason}", hard or "warn", hmin)
    if not hard:
        return await say_cmd(m, bot, await cmd_text(m, bot, "warn", uid, name, warns=n, reason=H.escape(reason)))
    if err:
        return await _fail(m, bot, err)
    tpl = C.s(cid, "txt_warnmax")
    if tpl:
        text = _render(tpl, m.chat, pseudo_user(uid, name), minutes=hmin, reason=H.escape(reason), warns=n, max=mx, action=C.ACT_NAME[hard])
    else:
        text = _render(C.ACT_TPL[hard], m.chat, pseudo_user(uid, name), minutes=hmin, reason=f"رسیدن به سقف اخطار ({mx})", warns=n, max=mx)
    await say_cmd(m, bot, text)


async def c_del(m, bot, cmd, args):
    cid, r = m.chat.id, m.reply_to_message
    if not r:
        return await say_cmd(m, bot, "↩️ روی پیامی که می‌خوای پاک بشه ریپلای کن.")
    await try_delete(bot, cid, r.message_id)
    await try_delete(bot, cid, m.message_id)


async def c_purge(m, bot, cmd, args):
    cid, r = m.chat.id, m.reply_to_message
    if not r:
        return await say_cmd(m, bot, "↩️ روی اولین پیامی که می‌خوای پاک بشه ریپلای کن؛ از اون پیام تا همین دستور پاک میشه (حداکثر ۳۰۰).")
    ids = list(range(r.message_id, m.message_id + 1))[:300]
    for i in range(0, len(ids), 100):
        try:
            await bot.delete_messages(cid, ids[i:i + 100])
        except TelegramBadRequest as e:
            if _norights(e):
                NORIGHTS[cid] = time.time()
                return await _fail(m, bot, str(e))
        except Exception:  # noqa: BLE001
            pass
    await say(bot, cid, f"🧹 تا {len(ids)} پیام پاک شد.", thr(m), ttl=ttl_of(cid) or 10)


async def c_approve(m, bot, cmd, args):
    cid = m.chat.id
    if cmd == "approved":
        rows = await db.q("SELECT user_id FROM gm_users WHERE chat_id=? AND approved=1", cid)
        if not rows:
            return await say_cmd(m, bot, "📭 هیچ کاربر تأییدشده‌ای نیست.")
        lines = [mention(r[0], await name_of(cid, r[0])) for r in rows[:60]]
        return await say_cmd(m, bot, "✅ <b>کاربران تأییدشده (معاف از قفل‌ها):</b>\n" + "\n".join(lines))
    uid, name, _ = await get_target(m, args)
    if uid is None:
        return await say_cmd(m, bot, NEED_TARGET)
    await approve_set(cid, uid, cmd == "approve")
    await say_cmd(m, bot, await cmd_text(m, bot, cmd, uid, name))


def _lock_names(cid) -> str:
    on = [C.LOCK_LABEL[k] for k, _l, _w in C.LOCKS if C.b(cid, k)]
    for k in ("lk_linkbtn", "lk_short", "lk_hidden", "lk_invite", "lk_link"):
        if C.b(cid, k):
            on.insert(0, C.LOCK_LABEL[k])
    return "، ".join(on) or "هیچ‌کدوم"


async def c_lock(m, bot, cmd, args):
    cid = m.chat.id
    name = (args or "").strip().lower().replace(" ", "")
    if not name:
        return await say_cmd(m, bot, f"🔒 <b>قفل‌های فعال:</b> {_lock_names(cid)}\n\nمثال: <code>قفل لینک</code> | <code>بازکردن عکس</code> | "
                                     "<code>قفل همه</code> | <code>قفل شبانه</code>\nنام‌ها: " + "، ".join(sorted({k for k in C.LOCK_ALIASES if not k.isascii()})))
    val = "1" if cmd == "lock" else "0"
    if name in ("همه", "all", "گروه"):
        await C.put(cid, "lockall", val)
        return await say_cmd(m, bot, "🔒 گروه قفل شد؛ فقط ادمین‌ها می‌تونن پیام بدن." if val == "1" else "🔓 قفل گروه باز شد.")
    if name in ("شبانه", "شب", "night"):
        await C.put(cid, "night_on", val)
        return await say_cmd(m, bot, f"🌙 قفل شبانه {'روشن' if val == '1' else 'خاموش'} شد ({C.s(cid, 'night_from')} تا {C.s(cid, 'night_to')}).")
    if name in ("چت", "chat", "گفتگو"):
        return await c_chat_perm(m, bot, val == "0")
    key = C.LOCK_ALIASES.get(name)
    if not key:
        return await say_cmd(m, bot, "❓ این قفل رو نمی‌شناسم. فقط <code>قفل</code> بنویس تا فهرست رو ببینی.")
    await C.put(cid, key, val)
    label = C.LOCK_LABEL[key]
    await say_cmd(m, bot, f"{'🔒' if val == '1' else '🔓'} قفل {label} {'فعال' if val == '1' else 'غیرفعال'} شد.")


def _split_words(s: str) -> list:
    return [w.strip() for w in re.split(r"[,\n،]+", s or "") if w.strip()]


async def c_filter(m, bot, cmd, args):
    cid = m.chat.id
    cur = C.lst(cid, "words")
    if cmd == "filters":
        return await say_cmd(m, bot, ("🤬 <b>کلمات فیلتر:</b>\n" + "، ".join(f"<code>{H.escape(w)}</code>" for w in cur[:80])) if cur else "📭 لیست فیلتر خالیه.")
    words = _split_words(args)
    if not words:
        return await say_cmd(m, bot, "✏️ کلمه رو بعد از دستور بنویس. مثال: <code>فیلتر کلمه1، کلمه2</code>")
    if cmd == "filter":
        have = {norm_text(w) for w in cur}
        cur += [w for w in dict.fromkeys(words) if norm_text(w) not in have]
        await C.put(cid, "words", "\n".join(cur))
        extra = ""
        if not C.b(cid, "word_on"):
            await C.put(cid, "word_on", "1")
            extra = "\n🟢 فیلتر کلمات هم روشن شد."
        return await say_cmd(m, bot, f"✅ فیلتر شد ({len(cur)} کلمه تو لیست).{extra}")
    rm = {norm_text(w) for w in words}
    new = [w for w in cur if norm_text(w) not in rm]
    await C.put(cid, "words", "\n".join(new))
    await say_cmd(m, bot, f"✅ از فیلتر خارج شد ({len(new)} کلمه باقی موند).")


def _body_html(m: Message, args: str) -> str:
    """متن فرمت‌دار بعد از دستور (یا متن پیام ریپلای‌شده)."""
    r = m.reply_to_message
    if not args.strip() and r and (r.text or r.caption):
        return r.html_text
    html = m.html_text or ""
    html = re.sub(r"^\s*/\w+(?:@\w+)?\s*", "", html, count=1)
    for alias, _c in PERSIAN:
        if html.startswith(alias):
            html = html[len(alias):]
            break
    return html.strip()


async def c_set(m, bot, cmd, args):
    cid = m.chat.id
    body = _body_html(m, args)
    if not body:
        return await say_cmd(m, bot, "✏️ متن رو بعد از دستور بنویس (یا روی یه پیام متنی ریپلای کن).")
    if cmd == "setrules":
        await C.put(cid, "txt_rules", body)
        await C.put(cid, "rules_on", "1")
        return await say_cmd(m, bot, "✅ قوانین ذخیره شد. با «قوانین» یا /rules نمایش داده میشه.")
    await C.put(cid, "txt_welcome", body)
    await C.put(cid, "wl_on", "1")
    await say_cmd(m, bot, "✅ متن خوش‌آمد ذخیره و خوش‌آمدگویی روشن شد.")


async def c_rules(m, bot, cmd, args):
    cid = m.chat.id
    tpl = C.s(cid, "txt_rules")
    if not tpl:
        raise SkipHandler()
    await say(bot, cid, _render(tpl, m.chat, m.from_user), thr(m), reply_to=m.message_id)


async def c_pin(m, bot, cmd, args):
    cid, r = m.chat.id, m.reply_to_message
    try:
        if cmd == "pin":
            if not r:
                return await say_cmd(m, bot, "↩️ روی پیامی که می‌خوای پین بشه ریپلای کن.")
            await bot.pin_chat_message(cid, r.message_id, disable_notification=True)
        else:
            await bot.unpin_chat_message(cid, r.message_id if r else None)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        return await say_cmd(m, bot, "⚠️ نشد؛ ربات باید دسترسی «پین کردن پیام» داشته باشه.\n<code>" + H.escape(str(e))[:120] + "</code>")
    if C.b(cid, "cmd_del"):
        await try_delete(bot, cid, m.message_id)


async def c_status(m, bot, cmd, args):
    cid = m.chat.id
    st = await bot_status(bot, cid)
    ok = lambda v: "✅" if v else "❌"  # noqa: E731
    lines = ["🛡 <b>وضعیت مدیریت گروه</b>", "┄┄┄┄┄┄┄┄┄┄┄┄"]
    if st["ok"]:
        lines += [f"{ok(st['admin'])} ربات ادمینه", f"{ok(st['delete'])} حذف پیام", f"{ok(st['restrict'])} محدودکردن/بن اعضا", f"{ok(st['pin'])} پین"]
    else:
        lines.append("⚠️ وضعیت ربات رو نتونستم بگیرم.")
    lines += ["", f"{ok(C.b(cid, 'on'))} مدیریت گروه روشن",
              f"🔒 قفل‌ها: {_lock_names(cid)}",
              f"{ok(C.b(cid, 'word_on'))} فیلتر کلمات ({len(C.lst(cid, 'words'))} کلمه) | {ok(C.b(cid, 'flood_on'))} ضدفلود",
              f"{ok(C.b(cid, 'cap_on'))} کپچا | {ok(C.b(cid, 'wl_on'))} خوش‌آمد | {ok(C.b(cid, 'night_on'))} قفل شبانه | {ok(C.b(cid, 'lockall'))} قفل کامل",
              f"⚠️ سقف اخطار: {C.i(cid, 'warn_max')} ← {C.ACT_NAME[C.s(cid, 'warn_act')]}"]
    await say_cmd(m, bot, "\n".join(lines))


def msg_link(chat, mid: int) -> str:
    if getattr(chat, "username", None):
        return f"https://t.me/{chat.username}/{mid}"
    return f"https://t.me/c/{str(chat.id).replace('-100', '', 1)}/{mid}"


async def c_report(m, bot, cmd, args):
    cid, r = m.chat.id, m.reply_to_message
    if not r or not r.from_user:
        return
    if not throttle(("rep", cid, m.from_user.id), 60):
        return await try_delete(bot, cid, m.message_id)
    admins = await admin_users(bot, cid)
    tags = " ".join(mention(i, n) for i, n in admins[:6]) or "—"
    extra = {"target": mention(r.from_user.id, r.from_user.full_name), "link": msg_link(m.chat, r.message_id), "admins": tags,
             "reason": H.escape(args or "-")}
    await say(bot, cid, _render(C.s(cid, "txt_report"), m.chat, m.from_user, **extra), thr(m), reply_to=r.message_id)
    if C.b(cid, "cmd_del"):
        await try_delete(bot, cid, m.message_id)


async def c_info(m, bot, cmd, args):
    cid = m.chat.id
    uid, name, _ = await get_target(m, args)
    if uid is None:
        uid, name = m.from_user.id, m.from_user.full_name
    row = await db.one("SELECT username FROM group_members WHERE chat_id=? AND user_id=?", cid, uid)
    try:
        st = (await bot.get_chat_member(cid, uid)).status
        st = getattr(st, "value", st)
    except Exception:  # noqa: BLE001
        st = "؟"
    lines = ["👤 <b>اطلاعات کاربر</b>", "┄┄┄┄┄┄┄┄┄┄┄┄", f"نام: {mention(uid, name)}", f"🆔 <code>{uid}</code>",
             f"🔖 یوزرنیم: {('@' + H.escape(row[0])) if row and row[0] else '—'}", f"📌 وضعیت تو گروه: <code>{st}</code>",
             f"⚠️ اخطار: {await warn_get(cid, uid)}/{C.i(cid, 'warn_max')}",
             f"✅ تأییدشده (معاف): {'بله' if await approved(cid, uid) else 'خیر'}",
             f"🚫 بن سراسری: {'بله' if uid in await gban_ids() else 'خیر'}"]
    await say_cmd(m, bot, "\n".join(lines))


async def c_settings(m, bot, cmd, args):
    cid = m.chat.id
    if not C.b(cid, "adm_panel") and not is_staff(m.from_user.id):
        return await say_cmd(m, bot, "⛔️ پنل تنظیمات برای ادمین‌های این گروه غیرفعاله.")
    me = await get_me(bot)
    url = f"https://t.me/{me.username}?start=gm_{str(cid).replace('-', 'm')}"
    await say(bot, cid, "⚙️ برای تنظیم مدیریت این گروه (قفل‌ها، فیلتر، متن‌ها و ...) دکمه‌ی زیر رو بزن؛ پنل تو پیوی ربات باز میشه.",
              thr(m), ttl=ttl_of(cid) or 60, markup=kb([[btn("⚙️ باز کردن تنظیمات گروه", url=url)]]))
    if C.b(cid, "cmd_del"):
        await try_delete(bot, cid, m.message_id)


_SEND = ("can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos", "can_send_videos", "can_send_video_notes",
         "can_send_voice_notes", "can_send_polls", "can_send_other_messages", "can_add_web_page_previews")


async def c_chat_perm(m: Message, bot: Bot, open_: bool):
    """(v24) قفل/بازکردن واقعی چت: مجوز ارسال پیام همه‌ی اعضا تو تنظیمات تلگرامِ گروه عوض میشه (فرق با «قفل همه» که ربات پیام‌ها رو پاک میکنه)."""
    cid = m.chat.id
    perms = {f: open_ for f in _SEND}
    if open_:
        perms["can_invite_users"] = True
    try:
        await bot.set_chat_permissions(cid, ChatPermissions(**perms))
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        return await say_cmd(m, bot, "⚠️ نشد؛ ربات باید ادمین باشه و دسترسی «تغییر اطلاعات گروه» داشته باشه.\n<code>" + H.escape(str(e))[:120] + "</code>")
    await say_cmd(m, bot, "🔓 چت باز شد؛ همه می‌تونن پیام بدن." if open_ else "🔒 چت بسته شد؛ فقط ادمین‌ها می‌تونن پیام بدن (مجوز اعضا تو تنظیمات گروه عوض شد).")


async def c_chat(m, bot, cmd, args):
    await c_chat_perm(m, bot, cmd == "open")


async def c_id(m, bot, cmd, args):
    cid = m.chat.id
    if not throttle(("id", cid, m.from_user.id), 5):
        return
    r = m.reply_to_message
    t = r.from_user if r and r.from_user else m.from_user
    await say(bot, cid, f"👤 {mention(t.id, t.full_name)}: <code>{t.id}</code>\n💬 آیدی گروه: <code>{cid}</code>", thr(m),
              ttl=ttl_of(cid) or None, reply_to=m.message_id)


async def c_admins(m, bot, cmd, args):
    cid = m.chat.id
    if not throttle(("adm", cid), 20):
        return
    ids, creator = await admin_info(bot, cid)
    users = await admin_users(bot, cid)
    lines = [("👑 " if i == creator else "👮 ") + mention(i, n) for i, n in users[:40]]
    await say(bot, cid, "👮 <b>ادمین‌های گروه:</b>\n" + ("\n".join(lines) if lines else "—"), thr(m), ttl=ttl_of(cid) or None, reply_to=m.message_id)


async def c_stats(m, bot, cmd, args):
    cid, now = m.chat.id, int(time.time())
    out = ["📊 <b>آمار مدیریت این گروه</b>", "┄┄┄┄┄┄┄┄┄┄┄┄"]
    for label, secs in (("۲۴ ساعت اخیر", 86400), ("۷ روز اخیر", 7 * 86400)):
        rows = await db.q("SELECT cat,COUNT(*) FROM gm_log WHERE chat_id=? AND ts>? GROUP BY cat ORDER BY 2 DESC", cid, now - secs)
        out.append(f"🕐 <b>{label}:</b> {sum(r[1] for r in rows)} اقدام")
        out += [f"   {k}: <b>{n}</b>" for k, n in rows]
    try:
        out.append(f"👥 اعضا: <b>{await bot.get_chat_member_count(cid)}</b>")
    except Exception:  # noqa: BLE001
        pass
    await say_cmd(m, bot, "\n".join(out))


async def c_link(m, bot, cmd, args):
    cid = m.chat.id
    try:
        url = f"https://t.me/{m.chat.username}" if m.chat.username else await bot.export_chat_invite_link(cid)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        return await say_cmd(m, bot, "⚠️ نشد؛ ربات باید دسترسی «دعوت کاربران» داشته باشه.\n<code>" + H.escape(str(e))[:120] + "</code>")
    await say_cmd(m, bot, f"🔗 لینک گروه:\n{url}")


async def c_unpinall(m, bot, cmd, args):
    try:
        await bot.unpin_all_chat_messages(m.chat.id)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        return await say_cmd(m, bot, "⚠️ نشد؛ ربات باید دسترسی «پین کردن پیام» داشته باشه.\n<code>" + H.escape(str(e))[:120] + "</code>")
    await say_cmd(m, bot, "📌 همه‌ی پین‌ها برداشته شد.")


async def c_promote(m, bot, cmd, args):
    """ارتقا/عزل ادمین؛ فقط اونر/مدیر ربات یا سازنده‌ی گروه (چون دادن ادمینی حساسه)."""
    cid, uid0 = m.chat.id, m.from_user.id
    ids, creator = await admin_info(bot, cid)
    if not (is_staff(uid0) or uid0 == creator or uid0 == ANON_ADMIN):
        return await say_cmd(m, bot, "⛔️ فقط سازنده‌ی گروه یا مدیر ربات می‌تونه ادمین اضافه/حذف کنه.")
    uid, name, _ = await get_target(m, args)
    if uid is None:
        return await say_cmd(m, bot, NEED_TARGET)
    on = cmd == "promote"
    try:
        await bot.promote_chat_member(cid, uid, can_delete_messages=on, can_restrict_members=on, can_pin_messages=on,
                                      can_invite_users=on, can_manage_video_chats=on, can_manage_chat=on)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        return await say_cmd(m, bot, "⚠️ نشد؛ ربات باید دسترسی «افزودن ادمین» داشته باشه.\n<code>" + H.escape(str(e))[:120] + "</code>")
    ADM.pop(cid, None)
    await say_cmd(m, bot, f"👮 {mention(uid, name)} ادمین شد." if on else f"✅ ادمینی {mention(uid, name)} برداشته شد.")


# --- پاسخ خودکار گروه ---
async def c_reply(m, bot, cmd, args):
    cid = m.chat.id
    cur = C.pairs(cid, "replies")
    if cmd == "replies":
        return await say_cmd(m, bot, ("💬 <b>پاسخ‌های خودکار:</b>\n" + "\n".join(f"• <code>{H.escape(k)}</code>" for k, _v in cur[:80])) if cur else "📭 پاسخ خودکاری ثبت نشده.")
    body = _body_html(m, args)
    if cmd == "delreply":
        key = norm_text(strip_tags(body))
        new = [(k, v) for k, v in cur if norm_text(k) != key]
        if len(new) == len(cur):
            return await say_cmd(m, bot, "❓ این کلمه تو لیست پاسخ‌ها نیست. مثال: <code>حذف پاسخ سلام</code>")
        await C.put(cid, "replies", "\n".join(C.pair_line(k, v) for k, v in new))
        return await say_cmd(m, bot, f"✅ پاسخ حذف شد ({len(new)} مورد باقی موند).")
    trig, sep, txt = body.partition("|")
    r = m.reply_to_message
    if not sep and r and (r.text or r.caption):
        trig, txt = body, r.html_text
    trig, txt = strip_tags(trig).strip(), txt.strip()
    if not trig or not txt or len(trig) > 60:
        return await say_cmd(m, bot, "✏️ مثال: <code>افزودن پاسخ قیمت | قیمت‌ها تو کانال هست</code>\nیا روی یه پیام ریپلای کن و بنویس: <code>افزودن پاسخ قیمت</code>")
    new = [(k, v) for k, v in cur if norm_text(k) != norm_text(trig)] + [(trig, txt)]
    await C.put(cid, "replies", "\n".join(C.pair_line(k, v) for k, v in new[:200]))
    extra = ""
    if not C.b(cid, "rep_on"):
        await C.put(cid, "rep_on", "1")
        extra = "\n🟢 پاسخ خودکار گروه هم روشن شد."
    await say_cmd(m, bot, f"✅ ذخیره شد ({len(new)} پاسخ).{extra}")


class RepHit(Filter):
    async def __call__(self, m: Message, bot: Bot):
        if m.chat.type not in GROUPS or not m.text or not m.from_user or m.from_user.is_bot:
            return False
        cid = m.chat.id
        if not (C.b(cid, "on") and C.b(cid, "rep_on")):
            return False
        prs = C.pairs(cid, "replies")
        if not prs:
            return False
        t, mode = norm_text(m.text), C.s(cid, "rep_mode")
        for trig, txt in prs:
            if match_words(t, (norm_text(trig),), mode):
                return {"rep_text": txt, "rep_key": norm_text(trig)}
        return False


@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), RepHit())
async def on_auto_reply(m: Message, bot: Bot, rep_text: str, rep_key: str):
    cid = m.chat.id
    if throttle(("rep", cid, rep_key), C.i(cid, "rep_cool")):
        await say(bot, cid, _render(rep_text, m.chat, m.from_user), thr(m), ttl=C.i(cid, "rep_del") or None, reply_to=m.message_id)
    raise SkipHandler()  # بقیه‌ی هندلرها (بازی/دانلودر) هم پیام رو ببینن


# --- مدیران ربات (v24؛ فقط اونر) ---
async def mgr_target(m: Message, args: str):
    """(uid، نام): ریپلای روی پیام شخص (یا روی پیام فورواردشده‌ی اون تو پیوی) | آیدی عددی | @یوزرنیم."""
    r = m.reply_to_message
    if r and not args.strip():
        so = getattr(getattr(r, "forward_origin", None), "sender_user", None)
        if so:
            return so.id, so.full_name
        if r.from_user and not r.from_user.is_bot and r.from_user.id != m.from_user.id and not r.sender_chat and r.from_user.id != ANON_ADMIN:
            return r.from_user.id, r.from_user.full_name
        return None, ""
    uid, name, _ = await get_target(m, args, use_reply=False)
    return uid, name


async def _out(m: Message, bot: Bot, text: str):
    if m.chat.type in GROUPS:
        await say_cmd(m, bot, text)
    else:
        await m.answer(text)


async def c_mgr(m, bot, cmd, args):
    if not is_owner(m.from_user.id):
        raise SkipHandler()
    cur = sorted(mgr_ids())
    if cmd == "mgrs":
        if not cur:
            return await _out(m, bot, "📭 هنوز مدیر رباتی تعیین نشده.\nروی پیام یه نفر ریپلای کن و بنویس <code>مدیر ربات</code> (یا <code>/addmgr آیدی</code>).")
        lines = [f"• {mention(i, await name_of(m.chat.id, i))} <code>{i}</code>" for i in cur]
        return await _out(m, bot, "👮 <b>مدیران ربات:</b>\n" + "\n".join(lines) + "\n\n(دسترسی: فقط پنل 🛡 مدیریت گروه + دستورهای مدیریتی تو همه‌ی گروه‌ها)")
    uid, name = await mgr_target(m, args)
    if uid is None:
        return await _out(m, bot, "↩️ روی پیام اون شخص ریپلای کن (تو پیوی: روی پیام فورواردشده‌ی اون) یا آیدی عددی/یوزرنیمش رو بعد از دستور بنویس.")
    if cmd == "addmgr":
        if is_owner(uid) or uid == (await get_me(bot)).id:
            return await _out(m, bot, "😅 این یکی که خودش دسترسی کامل داره.")
        if uid in cur:
            return await _out(m, bot, f"ℹ️ {mention(uid, name)} از قبل مدیر رباته.")
        await db.set("bot_mgrs", ",".join(str(i) for i in cur + [uid]))
        note = ""
        try:
            await bot.send_message(uid, "👮 <b>شما مدیر ربات شدید.</b>\nبا /panel وارد پنل 🛡 مدیریت گروه بشید؛ تو همه‌ی گروه‌هایی که ربات هست هم می‌تونید دستورهای مدیریتی (سکوت، بن، اخطار، قفل و ...) بزنید.")
        except Exception:  # noqa: BLE001
            note = "\n⚠️ بهش پیام نرسید (باید یه بار ربات رو استارت کنه)؛ بعد از استارت /panel کار میکنه."
        return await _out(m, bot, f"✅ {mention(uid, name)} <code>{uid}</code> مدیر ربات شد.{note}")
    if uid not in cur:
        return await _out(m, bot, "❓ این کاربر مدیر ربات نیست.")
    await db.set("bot_mgrs", ",".join(str(i) for i in cur if i != uid))
    await _out(m, bot, f"✅ {mention(uid, name)} <code>{uid}</code> دیگه مدیر ربات نیست.")


class PvMgrCmd(Filter):
    async def __call__(self, m: Message, bot: Bot):
        if m.chat.type != ChatType.PRIVATE or not m.text or not m.from_user or not is_owner(m.from_user.id):
            return False
        p = parse_cmd(m.text, (await get_me(bot)).username)
        return {"gm_cmd": p[0], "gm_args": p[1]} if p and p[0] in MGR_CMDS else False


@router.message(PvMgrCmd())
async def on_pv_mgr(m: Message, bot: Bot, gm_cmd: str, gm_args: str):
    await c_mgr(m, bot, gm_cmd, gm_args)


HANDLERS = {
    "report": c_report, "info": c_info, "settings": c_settings,
    "mute": c_punish, "unmute": c_punish, "ban": c_punish, "unban": c_punish, "kick": c_punish,
    "warn": c_warn, "unwarn": c_warn, "resetwarns": c_warn, "warns": c_warn,
    "del": c_del, "purge": c_purge, "approve": c_approve, "unapprove": c_approve, "approved": c_approve,
    "lock": c_lock, "unlock": c_lock, "filter": c_filter, "unfilter": c_filter, "filters": c_filter,
    "setwelcome": c_set, "setrules": c_set, "rules": c_rules, "pin": c_pin, "unpin": c_pin, "status": c_status,
    "id": c_id, "admins": c_admins, "stats": c_stats, "link": c_link, "unpinall": c_unpinall, "promote": c_promote, "demote": c_promote,
    "addreply": c_reply, "delreply": c_reply, "replies": c_reply, "close": c_chat, "open": c_chat,
    "addmgr": c_mgr, "delmgr": c_mgr, "mgrs": c_mgr,
}


@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), GmCmd())
async def on_gm_cmd(m: Message, bot: Bot, gm_cmd: str, gm_args: str):
    fn = HANDLERS.get(gm_cmd)
    if not fn:
        raise SkipHandler()
    try:
        await fn(m, bot, gm_cmd, gm_args)
    except SkipHandler:
        raise
    except Exception:  # noqa: BLE001
        log.exception("gm command %s failed", gm_cmd)


# ====================== بن سراسری (فقط اونر ربات؛ تو گروه یا پیوی) ======================
async def _all_groups() -> list:
    return [r[0] for r in await db.q("SELECT id FROM chats WHERE active=1 AND type IN ('group','supergroup')")]


@router.message(Command("gban", "ungban", "gbans"))
async def on_gban(m: Message, bot: Bot, command: CommandObject):
    global GBAN
    if not m.from_user or not is_owner(m.from_user.id):
        raise SkipHandler()
    cmd, args = command.command.lower(), (command.args or "")
    ids = await gban_ids()
    if cmd == "gbans":
        rows = await db.q("SELECT user_id,reason FROM gm_gban ORDER BY ts DESC LIMIT 40")
        if not rows:
            return await m.reply("📭 لیست بن سراسری خالیه.")
        return await m.reply("🚫 <b>بن سراسری (" + str(len(ids)) + " نفر):</b>\n" + "\n".join(
            f"• <code>{u}</code> — {H.escape(r or '-')}" for u, r in rows))
    uid, name, rest = await get_target(m, args)
    if uid is None:
        return await m.reply("↩️ روی پیام کاربر ریپلای کن یا آیدی عددی/یوزرنیمش رو بعد از دستور بنویس.")
    if is_owner(uid) or uid == (await get_me(bot)).id:
        return await m.reply("😅 این یکی نه.")
    groups = await _all_groups()
    if cmd == "gban":
        await db.x("INSERT OR REPLACE INTO gm_gban(user_id,reason,ts) VALUES(?,?,?)", uid, rest[:200] or "", int(time.time()))
        ids.add(uid)
        act = "ban"
    else:
        await db.x("DELETE FROM gm_gban WHERE user_id=?", uid)
        ids.discard(uid)
        act = "unban"
    ok = 0
    for g in groups:
        if not await do_action(bot, g, uid, act):
            ok += 1
        await asyncio.sleep(0.05)
    await m.reply(f"{'🚫 بن سراسری شد' if cmd == 'gban' else '✅ از بن سراسری خارج شد'}: {mention(uid, name)} (<code>{uid}</code>)\n"
                  f"📊 تو {ok} از {len(groups)} گروه اعمال شد.")


@router.message(CommandStart(deep_link=True), F.chat.type == ChatType.PRIVATE)
async def start_gm_panel(m: Message, bot: Bot, command: CommandObject):
    """ادمین گروه از دکمه‌ی /settings میاد پیوی: /start gm_<chat_id> ← پنل تنظیمات همون گروه."""
    arg = command.args or ""
    if not arg.startswith("gm_"):
        raise SkipHandler()
    try:
        cid = int(arg[3:].replace("m", "-"))
    except ValueError:
        raise SkipHandler()
    import gmpanel
    uid = m.from_user.id
    if not (is_staff(uid) or (C.b(cid, "adm_panel") and uid in (await admin_info(bot, cid))[0])):
        return await m.answer("⛔️ فقط ادمین‌های اون گروه می‌تونن تنظیماتش رو ببینن.")
    text, mk = await gmpanel.screen(str(cid), "home", bot=bot, owner=is_staff(uid), real=is_owner(uid))
    await m.answer(text, reply_markup=mk)
