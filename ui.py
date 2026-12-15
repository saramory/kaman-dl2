"""ابزارهای مشترک: دکمه‌ها، انیمیشن تایپ، لودینگ، انتخاب کیفیت."""
import re
import asyncio
import collections
import contextvars
import html as H
import json
import logging
import secrets
import time

from aiogram import BaseMiddleware, Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.enums import ChatMemberStatus as CMS
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyParameters

import timing as T
from config import OWNER_IDS
from db import DEFAULTS, db
from i18n import LANGS, active_langs, picker_enabled, t, tr
from utils import (build_frames, clamp, clean_label, compose_button, fill, is_back_label, loading_text, parse_frames, parse_size_mb, quality_key,
                   quality_name, strip_anim, strip_tags, visible_len)

log = logging.getLogger("ui")
BG: set = set()
STYLE = {"blue": "primary", "green": "success", "red": "danger"}
COLORS = [("blue", "🔵", "آبی"), ("green", "🟢", "سبز"), ("red", "🔴", "قرمز"), ("none", "⚪️", "بدون رنگ")]
COLOR_DOT = {"blue": "🔵", "green": "🟢", "red": "🔴", "none": "⚪️"}
SCOPES = {
    "pv": "💬 خوش‌آمد پیوی",
    "grp": "👋 خوش‌آمد گروه",
    "media": "🎞 زیر مدیای دانلودی",
    "choice": "🎬 زیر انتخاب کیفیت",
    "help": "📖 زیر پیام راهنما",
    "auto": "🤖 زیر پاسخ خودکار",
    "all": "🌍 همه‌جا",
}


def spawn(coro):
    t = asyncio.create_task(coro)
    BG.add(t)
    t.add_done_callback(BG.discard)
    return t


def is_owner(uid: int) -> bool:
    return uid in OWNER_IDS


_MGR_CACHE: dict = {"raw": None, "ids": frozenset()}


def mgr_ids() -> frozenset:
    """(v24) «مدیران ربات»: کسایی که اونر تعیین کرده؛ تو پیوی فقط به پنل 🛡 مدیریت گروه دسترسی دارن و تو همه‌ی گروه‌ها
    مثل اونر دستورهای مدیریتی میزنن (ولی به بقیه‌ی پنل/تنظیمات ربات دسترسی ندارن). ذخیره: کلید `bot_mgrs` تو جدول settings."""
    raw = db.cache.get("bot_mgrs") or ""
    if raw != _MGR_CACHE["raw"]:
        _MGR_CACHE["raw"] = raw
        _MGR_CACHE["ids"] = frozenset(int(x) for x in re.findall(r"\d+", raw))
    return _MGR_CACHE["ids"]


def is_mgr(uid: int) -> bool:
    return uid in mgr_ids() and uid not in OWNER_IDS


def is_staff(uid: int) -> bool:
    """اونر ربات یا مدیر ربات."""
    return uid in OWNER_IDS or uid in mgr_ids()


def btn(text, cb=None, url=None, color=None):
    kw = {}
    if color in STYLE:
        kw["style"] = STYLE[color]  # دکمه‌ی رنگی (Bot API 9.4+)
    return InlineKeyboardButton(text=text, callback_data=cb, url=url, **kw)


def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def rp_of(reply_to):
    return ReplyParameters(message_id=reply_to, allow_sending_without_reply=True) if reply_to else None


# ====================== دکمه‌های سفارشی و اصلی ======================
async def ad_rows(scope: str):
    if not await db.gb("show_btns"):
        return []
    rows = []
    for t, u, s, same in await db.q(
        "SELECT text,url,style,same_row FROM btns WHERE scope IN (?, 'all') ORDER BY pos,id", scope
    ):
        b = btn(t, url=u, color=s)
        if same and rows and len(rows[-1]) < 3:
            rows[-1].append(b)
        else:
            rows.append([b])
    return rows


async def lang_picker_kb():
    """دکمه‌های پرچم‌دار انتخاب زبان (دو‌تا تو هر ردیف)؛ رنگ هر کدوم از پنل."""
    rows, row = [], []
    for code in await active_langs():
        flag, name = LANGS[code]
        label = ((await db.get("ln_" + code)) or "").strip() or f"{flag} {name}"   # متن دکمه‌ی زبان از پنل قابل‌تغییره
        row.append(btn(label[:60], f"lg:{code}", color=await db.get("lc_" + code)))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return kb(rows)


# ====================== چیدمان دکمه‌های منوی شروع ======================
START_ITEMS = {  # id -> برچسب برای پنل
    "add": "➕ افزودن ربات به گروه",
    "help": "📖 راهنما",
    "adult_help": "📖 راهنمای +۱۸",
    "mhelp": "🎵 راهنمای دانلود موزیک",
    "gmhelp": "🛡 راهنمای مدیریت گروه",
    "ghelp": "🎮 راهنمای بازی‌ها",
    "adult": "🔞 بخش +۱۸",
    "lang": "🌐 زبان",
    "panel": "🎛 پنل مدیریت (فقط اونر)",
    "custom": "🧩 دکمه‌های سفارشی (لینک‌دار)",
}
DEFAULT_LAYOUT = [
    {"id": "add", "same": 0}, {"id": "help", "same": 0}, {"id": "lang", "same": 1},
    {"id": "adult_help", "same": 0}, {"id": "mhelp", "same": 0}, {"id": "gmhelp", "same": 0}, {"id": "ghelp", "same": 0},
    {"id": "adult", "same": 0},
    {"id": "custom", "same": 0}, {"id": "panel", "same": 0},
]
MAX_PER_ROW = 3  # حداکثر دکمه تو یه ردیف منوی شروع


async def get_layout() -> list:
    """چیدمان ذخیره‌شده‌ی منوی شروع؛ داده‌ی خراب نادیده گرفته میشه و آیتم‌های جدیدِ نسخه‌های بعدی خودکار اضافه میشن."""
    try:
        data = json.loads(await db.get("start_layout") or "[]")
    except ValueError:
        data = []
    out, seen = [], set()
    if isinstance(data, list):
        for it in data:
            if isinstance(it, dict) and it.get("id") in START_ITEMS and it["id"] not in seen:
                seen.add(it["id"])
                out.append({"id": it["id"], "same": 1 if it.get("same") else 0})
    for d in DEFAULT_LAYOUT:
        if d["id"] not in seen:
            pos = next((i for i, x in enumerate(out) if x["id"] in ("custom", "panel")), len(out))
            out.insert(pos, dict(d))
            seen.add(d["id"])
    if not await db.get("layout_panel_last"):  # (v24) یک‌بار: دکمه‌ی پنل میره آخر همه‌ی دکمه‌ها؛ بعدش از «چیدمان منوی شروع» آزادانه جابجا میشه
        out = [x for x in out if x["id"] != "panel"] + [{"id": "panel", "same": 0}]
        await save_layout(out)
        await db.set("layout_panel_last", "1")
    return out


async def save_layout(layout: list):
    await db.set("start_layout", json.dumps([{"id": x["id"], "same": 1 if x.get("same") else 0} for x in layout]))


async def start_item_hidden(iid: str, scope: str = "pv", owner: bool = True) -> str:
    """'' = دکمه نمایش داده میشه | وگرنه دلیل پنهان‌بودن (برای نمایش تو پنل)."""
    pv = scope == "pv"
    if iid == "add":
        return "" if (pv and await db.gb("bi_add_on")) else "خاموش یا فقط پیوی"
    if iid == "help":
        return "" if await db.gb("bi_help_on") else "خاموش"
    if iid == "adult_help":
        return "" if (pv and await db.gb("adult_on") and await db.gb("adult_help_on")) else "بخش +۱۸ یا دکمه‌ی راهنمایش خاموشه"
    if iid == "mhelp":
        ms = await db.get("music_scope")
        if not (await db.gb("music_on") and await db.gb("bi_mhelp_on")):
            return "آهنگ‌یاب یا این دکمه خاموشه"
        return "" if not ((ms == "pv" and not pv) or (ms == "grp" and pv)) else "محدوده‌ی آهنگ‌یاب این‌جا مجاز نیست"
    if iid == "gmhelp":
        return "" if await db.gb("bi_gmhelp_on") else "خاموش"
    if iid == "ghelp":
        return "" if (await db.gb("games_on") and await db.gb("bi_ghelp_on")) else "بازی‌ها یا این دکمه خاموشه"
    if iid == "adult":
        return "" if (pv and await db.gb("adult_on") and await db.gb("adult_btn_on")) else "بخش +۱۸ یا دکمه‌اش خاموشه"
    if iid == "lang":
        return "" if (await db.gb("lang_btn_on") and await picker_enabled()) else "خاموش یا فقط یه زبان فعاله"
    if iid == "panel":
        return "" if (owner and pv) else "فقط برای اونر تو پیوی"
    return ""


async def start_button(bot: Bot, iid: str, lang: str, preview: bool = False, mgr: bool = False):
    """یکی از دکمه‌های داخلیِ منوی شروع؛ preview = همه‌ی callbackها بی‌اثر (فقط نمایش)."""
    def cb(data):
        return "ly:pv" if preview else data
    if iid == "add":
        me = await bot.me()
        return btn(await tr("bi_add_text", lang), url=f"https://t.me/{me.username}?startgroup=true",
                   color=await db.get("bi_add_color"))
    if iid == "help":
        return btn(await tr("bi_help_text", lang), cb("help"), color=await db.get("bi_help_color"))
    if iid == "adult_help":
        return btn(await tr("adult_help_btn_text", lang), cb("ad:help"), color=await db.get("adult_help_btn_color"))
    if iid == "mhelp":
        return btn(await tr("bi_mhelp_text", lang), cb("mg:help"), color=await db.get("bi_mhelp_color"))
    if iid == "gmhelp":
        return btn(await tr("bi_gmhelp_text", lang), cb("gx:gm"), color=await db.get("bi_gmhelp_color"))
    if iid == "ghelp":
        return btn(await tr("bi_ghelp_text", lang), cb("gx:g"), color=await db.get("bi_ghelp_color"))
    if iid == "adult":
        return btn(await tr("adult_btn_text", lang), cb("ad:open"), color=await db.get("adult_btn_color"))
    if iid == "lang":
        return btn(t("lang_btn", lang), cb("lgm"), color=await db.get("lang_btn_color"))
    if iid == "panel":
        # مدیر ربات (نه اونر) فقط به پنل مدیریت گروه میره
        return btn(await db.get("bi_panel_text"), cb("gmx:open" if mgr else "m:main"), color=await db.get("bi_panel_color"))
    return None


async def start_rows(bot: Bot, scope: str = "pv", owner: bool = False, lang: str = "fa", preview: bool = False, mgr: bool = False):
    """ردیف‌های دکمه‌ی منوی شروع (بعد از انتخاب زبان) طبق چیدمان پنل: ترتیب + کنار هم/ردیف جدا."""
    rows, cur = [], None  # cur = اندیس ردیفی که دکمه‌ی داخلیِ بعدی می‌تونه کنارش بیاد
    for it in await get_layout():
        iid = it["id"]
        if iid == "custom":
            rows += await ad_rows(scope)
            cur = None
            continue
        if await start_item_hidden(iid, scope, owner):
            continue
        b = await start_button(bot, iid, lang, preview, mgr)
        if b is None:
            continue
        if it["same"] and cur is not None and len(rows[cur]) < MAX_PER_ROW:
            rows[cur].append(b)
        else:
            rows.append([b])
            cur = len(rows) - 1
    return rows


async def welcome_kb(bot: Bot, scope: str = "pv", owner: bool = False, lang: str = "fa", preview: bool = False, mgr: bool = False):
    rows = await start_rows(bot, scope, owner, lang, preview, mgr)
    return kb(rows) if rows else None


async def join_rows(missing, lang: str):
    """دکمه‌های جوین اجباری: یه دکمه برای هر کانال + «عضو شدم»؛ متن/رنگ‌ها از پنل."""
    tpl = (await db.get("join_ch_tpl")) or "📢 {title}"
    cc, bc = await db.get("join_ch_color"), await db.get("join_btn_color")
    rows = [[btn(tpl.replace("{title}", title or "")[:60], url=link, color=cc)] for title, link in missing]
    rows.append([btn(t("join_btn", lang), "chk", color=bc)])
    return rows


# ====================== انیمیشن تایپ ======================
ANIM_TARGETS = {"pv": "💬 خوش‌آمد پیوی", "grp": "👋 خوش‌آمد گروه", "help": "📖 راهنما", "auto": "🤖 پاسخ خودکار"}


async def anim_params(target=None):
    """سرعت/فریم هر انیمیشن؛ اگه برای اون هدف جدا تنظیم نشده باشه، مقدار کلی استفاده میشه."""
    async def pick(key):
        if target:
            v = await db.get(f"{key}_{target}")
            if v not in ("", None):
                try:
                    return float(v)
                except ValueError:
                    pass
        return await db.gf(key)
    return clamp(await pick("type_delay"), 0.2, 10), int(clamp(await pick("type_frames"), 2, 40))


# اگه True باشه FloodRetry خودش صبر نمیکنه و خطا رو بالا میده (برای انیمیشن‌های ادیتی که خودشون مدیریت میکنن)
NO_FLOOD_WAIT = contextvars.ContextVar("no_flood_wait", default=False)


DELIVERY_METHODS = {"SendVideo", "SendAudio", "SendDocument", "SendPhoto", "SendAnimation", "SendVoice", "SendMediaGroup",
                    "SendVideoNote", "SendMessage", "SendSticker", "CopyMessage", "SendPoll"}
FLOOD_DELIVERY_MAX = 150   # ارسال نتیجه‌ی دانلود تا این‌قدر ثانیه صبر می‌کنه (فایل رو دانلود کردیم؛ نباید به‌خاطر فلود دور ریخته بشه)
GROUP_WINDOW_MAX = 17      # سقف تلگرام برای هر گروه ≈ ۲۰ پیام/دقیقه؛ پایین‌ترش نگه می‌داریم
PACE: dict = {}            # chat_id -> زمان آخرین ارسال/ادیت‌ها (۶۰ ثانیه‌ی اخیر)


async def _pace(method):
    """(v22) تلگرام تو گروه‌ها ≈ ۲۰ ارسال/ادیت در دقیقه اجازه میده. وقتی چند دانلود هم‌زمان با انیمیشن لودینگ تو یه گروه بودن،
    سقف پر میشد و ارسالِ خودِ ویدیو با «Flood control exceeded … retry in 36s» خطا می‌خورد. حالا هر گروه شمارنده‌ی خودش رو داره:
    ادیت‌های انیمیشن (قابل‌صرف‌نظر) وقتی نصف ظرفیت پره رد میشن، و ارسال‌های مهم تا آزاد شدن جا صبر می‌کنن."""
    cid = getattr(method, "chat_id", None)
    if not isinstance(cid, int) or cid >= 0:
        return
    name = type(method).__name__
    edit = name.startswith("Edit")
    if not (edit or name.startswith("Send") or name in ("CopyMessage", "ForwardMessage")):
        return
    q = PACE.setdefault(cid, collections.deque())
    now = time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if edit and NO_FLOOD_WAIT.get():
        if len(q) >= GROUP_WINDOW_MAX // 2:
            raise TelegramRetryAfter(method=method, message="local pacing", retry_after=3)
    elif len(q) >= GROUP_WINDOW_MAX:
        await asyncio.sleep(min(max(60 - (now - q[0]) + 0.3, 0.3), 65))
        now = time.time()
        while q and now - q[0] > 60:
            q.popleft()
    q.append(time.time())
    if len(PACE) > 3000:
        for k in [k for k, v in PACE.items() if not v or now - v[-1] > 120]:
            PACE.pop(k, None)


class FloodRetry(BaseRequestMiddleware):
    """خطای «Too Many Requests / Flood control» تلگرام رو خودکار صبر می‌کنه و دوباره می‌فرسته (به‌جای خراب شدن دانلود یا منو).
    ارسال نتیجه‌ی دانلود تا FLOOD_DELIVERY_MAX ثانیه صبر می‌کنه (قبلاً سقف ۳۰ ثانیه بود و «retry in 36s» دانلودِ موفق رو هم خراب می‌کرد)؛
    ادیت‌ها و انیمیشن‌ها فقط تا t_flood_max (پنل)."""
    TRIES = 4

    NET_TRIES = 5   # (v24) قطعی موقت شبکه‌ی سرور تا تلگرام: «Cannot connect to host api.telegram.org … Connection reset by peer»
    CONNECT_MARKS = ("cannot connect", "connectorerror", "connection reset", "connection refused", "server disconnected",
                     "name or service not known", "temporary failure", "network is unreachable", "ssl")

    @classmethod
    def _never_sent(cls, e) -> bool:
        """True = خطا قبل از رسیدن درخواست به تلگرام بوده (اتصال برقرار نشد)؛ ارسال دوباره ایمنه و پیام تکراری نمیشه."""
        msg = str(e).lower()
        return any(k in msg for k in cls.CONNECT_MARKS)

    async def __call__(self, make_request, bot, method):
        await _pace(method)
        name = type(method).__name__
        sending = name in DELIVERY_METHODS or name.startswith("Send")
        net_left, flood_n = self.NET_TRIES, 0
        while True:
            try:
                return await make_request(bot, method)
            except TelegramNetworkError as e:
                # فایل دانلودشده نباید به‌خاطر یه قطعی لحظه‌ای دور ریخته بشه؛ با فاصله‌ی افزایشی دوباره می‌فرسته
                net_left -= 1
                if net_left <= 0 or NO_FLOOD_WAIT.get() or not (self._never_sent(e) or not sending):
                    raise
                wait = 1.5 * (self.NET_TRIES - net_left)
                log.warning("network error on %s (%s); retry in %.1fs", name, str(e)[:90], wait)
                await asyncio.sleep(wait)
            except TelegramRetryAfter as e:
                flood_n += 1
                limit = T.val("t_flood_max")
                if sending and not NO_FLOOD_WAIT.get():
                    limit = max(limit, FLOOD_DELIVERY_MAX)
                if flood_n >= self.TRIES or NO_FLOOD_WAIT.get() or e.retry_after > limit:
                    raise
                log.warning("flood control on %s; waiting %ss", name, e.retry_after)
                await asyncio.sleep(e.retry_after + 1)


ANIM: dict = {}   # (chat_id, message_id) -> {"lock", "stop"}؛ انیمیشن‌های در حال اجرا


async def stop_anim(chat_id, mid):
    """وقتی کاربر رو دکمه‌ی همون پیام می‌زنه، انیمیشن تایپ باید متوقف بشه تا پنل/صفحه‌ی جدید رو
    با فریم‌های خوش‌آمد رونویسی نکنه. صبر می‌کنه تا ادیتِ در حال انجام تموم بشه."""
    st = ANIM.get((chat_id, mid))
    if st:
        st["stop"] = True
        async with st["lock"]:
            pass


class StopAnimMiddleware(BaseMiddleware):
    # دکمه‌هایی که پیام خوش‌آمد رو ادیت نمی‌کنن (پیام جدید می‌فرستن)؛ انیمیشن ادامه پیدا می‌کنه
    NO_EDIT = {"help", "lgm", "noop", "chk", "ad:open", "ad:help", "gx:gm", "gx:g"}

    async def __call__(self, handler, event, data):
        m = getattr(event, "message", None)
        d = getattr(event, "data", "") or ""
        if m is not None and d not in self.NO_EDIT and not d.startswith(("q:", "lg:")):
            try:
                await stop_anim(m.chat.id, m.message_id)
            except Exception:
                pass
        return await handler(event, data)


async def send_animated(bot: Bot, chat_id, html_text, photo=None, markup=None, reply_to=None,
                        thread=None, private=True, target=None):
    """
    ارسال متن با انیمیشن تایپ؛ هر چی بین {animationtext} باشه تایپ میشه.
    دکمه‌ها از همون فریم اول پیام هستن (نه اینکه آخرِ انیمیشن لود بشن).
    """
    typing_on = await db.gb("typing_on")
    cursor = await db.get("cursor")
    delay, max_frames = await anim_params(target)
    if not private:  # محدودیت‌های تلگرام تو گروه سخت‌گیرانه‌ترن
        delay = max(delay, 1.0)
        max_frames = min(max_frames, 12)
    frames = build_frames(html_text, cursor, max_frames) if typing_on else build_frames(
        html_text.replace("{animationtext}", "").replace("{/animationtext}", ""))
    rp = rp_of(reply_to)
    as_photo = bool(photo) and visible_len(html_text) <= 1000
    if photo and not as_photo:
        try:
            await bot.send_photo(chat_id, photo, reply_parameters=rp, message_thread_id=thread)
        except Exception:
            pass
        rp = None

    async def send(text):
        try:
            if as_photo:
                return await bot.send_photo(chat_id, photo, caption=text, reply_markup=markup,
                                            reply_parameters=rp, message_thread_id=thread)
            return await bot.send_message(chat_id, text, reply_markup=markup,
                                          reply_parameters=rp, message_thread_id=thread)
        except TelegramBadRequest as e:
            if "parse" not in str(e).lower() and "entit" not in str(e).lower():
                raise
            plain = strip_tags(text)
            if as_photo:
                return await bot.send_photo(chat_id, photo, caption=plain, parse_mode=None, reply_markup=markup,
                                            reply_parameters=rp, message_thread_id=thread)
            return await bot.send_message(chat_id, plain, parse_mode=None, reply_markup=markup,
                                          reply_parameters=rp, message_thread_id=thread)

    async def edit(msg, text) -> int:
        """1 = ادیت شد | 0 = این فریم رد شد (ادامه بده) | -1 = پیام دیگه قابل ادیت نیست (تمومش کن)"""
        net_fails = 0
        for _ in range(4):
            try:
                if as_photo:
                    await bot.edit_message_caption(chat_id=chat_id, message_id=msg.message_id,
                                                   caption=text, reply_markup=markup)
                else:
                    await bot.edit_message_text(text, chat_id=chat_id, message_id=msg.message_id,
                                                reply_markup=markup)
                return 1
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 0.5)
            except TelegramBadRequest as e:
                s = str(e).lower()
                if "not modified" in s:
                    return 1
                if "not found" in s or "can't be edited" in s:
                    return -1
                return 0  # فریم خراب؛ بریم فریم بعدی
            except TelegramForbiddenError:
                return -1
            except Exception:  # خطای گذرای شبکه: چند بار با مکث کوتاه
                net_fails += 1
                await asyncio.sleep(0.5 * net_fails)
        return 0

    key = None
    try:
        msg = await send(frames[0])
        if len(frames) == 1:
            return msg
        key = (chat_id, msg.message_id)
        st = ANIM[key] = dict(lock=asyncio.Lock(), stop=False)
        last_r = 1
        for f in frames[1:]:
            await asyncio.sleep(delay)
            async with st["lock"]:
                if st["stop"]:  # کاربر دکمه زد؛ دیگه این پیام رو ادیت نکن
                    break
                last_r = await edit(msg, f)
                if last_r < 0:
                    break
        if last_r == 0:  # آخرین فریم رد شد؛ پیام نباید نیمه‌تایپ‌شده بمونه
            async with st["lock"]:
                if not st["stop"]:
                    await edit(msg, frames[-1])
        return msg
    except (TelegramForbiddenError, TelegramBadRequest) as e:
        log.warning("send_animated failed: %s", e)
    finally:
        if key:
            ANIM.pop(key, None)


# ====================== لودینگ «در حال دریافت از سرور» ======================
async def _spinner(bot: Bot, chat_id, mid, tpl, frames, interval, t0, slow_tpl=None, slow_after=0):
    """انیمیشن لودینگ: هر `interval` ثانیه فریم بعدی. خطای گذرای شبکه انیمیشن رو نمی‌کشه (فقط بعد از ۸ خطای پشت‌سرهم
    یا وقتی پیام پاک/غیرقابل‌ویرایش شد تموم میشه)؛ متنِ تکراری دوباره ادیت نمیشه (کمتر فلود)."""
    i, fails, last = 0, 0, None
    NO_FLOOD_WAIT.set(True)  # تسک جداست؛ ادیت انیمیشن نباید پشت فلود معطل بمونه یا جلوی ارسال اصلی رو بگیره
    try:
        while True:
            await asyncio.sleep(interval)
            i += 1
            # بعد از slow_after ثانیه متن «سنگینه؛ صبر کن» جای متن لودینگ میاد (انیمیشن ادامه داره)
            cur = slow_tpl if (slow_tpl and slow_after and time.time() - t0 >= slow_after) else tpl
            txt = loading_text(cur, frames, i, int(time.time() - t0))
            if txt == last:
                continue
            try:
                await bot.edit_message_text(txt, chat_id=chat_id, message_id=mid)
                last, fails = txt, 0
            except TelegramRetryAfter as e:  # فلود: صبر کن و سرعت رو کمی کم کن تا دوباره گیر نکنه
                interval = min(interval * 1.5, 5.0)
                await asyncio.sleep(e.retry_after + 0.5)
            except TelegramBadRequest as e:
                s = str(e).lower()
                if "not modified" in s:
                    last = txt
                    continue
                if "parse" in s or "entit" in s:
                    try:
                        await bot.edit_message_text(strip_tags(txt), chat_id=chat_id, message_id=mid, parse_mode=None)
                        last = txt
                    except Exception:
                        return
                    continue
                return  # پیام پاک شده / قابل ادیت نیست
            except TelegramForbiddenError:
                return
            except Exception:  # قطعی گذرای شبکه / timeout: دوباره تلاش کن
                fails += 1
                if fails >= 8:
                    return
                await asyncio.sleep(min(interval * fails, 5.0))
    except asyncio.CancelledError:
        pass


async def loading_interval(private: bool) -> float:
    """فاصله‌ی ادیت لودینگ. پیوی: سرعت پنل. گروه: اگه سوییچ «سرعت لودینگ تو گروه‌ها» روشن باشه سرعت پنل،
    وگرنه سرعت پیش‌فرض؛ در هر دو حالت کف ایمنِ GROUP_MIN_INTERVAL (پیش‌فرض ۰.۳ ثانیه) رعایت میشه."""
    if private:
        return clamp(await db.gf("load_interval"), 0.3, 30)
    if await db.gb("load_speed_grp"):
        return max(clamp(await db.gf("load_interval"), 0.3, 30), T.val("t_group_min"))
    return max(float(DEFAULTS["load_interval"]), T.val("t_group_min"))


async def start_loading(bot: Bot, chat_id, reply_to=None, thread=None, private=True, lang="fa", key="load_text",
                        slow=False):
    """پیام لودینگ می‌فرسته و انیمیشنش رو راه میندازه. -> (پیام, تسک)
    slow=True: اگه بیشتر از «slow_after» ثانیه طول کشید متن msg_slow (قابل‌ویرایش از پنل) نشون داده میشه."""
    tpl = await tr(key, lang)
    frames = parse_frames(await db.get("load_frames")) or ["▫️▫️▫️"]
    interval = await loading_interval(private)
    sa = await db.gi("slow_after", 0, 3600) if slow else 0
    slow_tpl = await tr("msg_slow", lang) if sa else None
    t0 = time.time()
    text = loading_text(tpl, frames, 0, 0)
    try:
        msg = await bot.send_message(chat_id, text, message_thread_id=thread, reply_parameters=rp_of(reply_to))
    except TelegramBadRequest:
        msg = await bot.send_message(chat_id, strip_tags(text), parse_mode=None, message_thread_id=thread,
                                     reply_parameters=rp_of(reply_to))
    await track_msg(chat_id, msg.message_id)
    LIVE_ACTIVE.add((chat_id, msg.message_id))
    task = asyncio.create_task(_spinner(bot, chat_id, msg.message_id, tpl, frames, interval, t0, slow_tpl, sa))
    BG.add(task)
    task.add_done_callback(BG.discard)
    return msg, task


async def spin_on(bot: Bot, msg, private=True, lang="fa", key="msg_fallback", slow=False):
    """روی یه پیام لودینگِ موجود، متن جدید (مثلاً «از راه دیگه امتحان می‌کنم») با انیمیشن میذاره. -> تسک"""
    tpl = await tr(key, lang)
    frames = parse_frames(await db.get("load_frames")) or ["▫️▫️▫️"]
    interval = await loading_interval(private)
    sa = await db.gi("slow_after", 0, 3600) if slow else 0
    slow_tpl = await tr("msg_slow", lang) if sa else None
    t0 = time.time()
    txt = loading_text(tpl, frames, 0, 0)
    try:
        await bot.edit_message_text(txt, chat_id=msg.chat.id, message_id=msg.message_id)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            try:
                await bot.edit_message_text(strip_tags(txt), chat_id=msg.chat.id, message_id=msg.message_id, parse_mode=None)
            except Exception:
                pass
    except Exception:
        pass
    task = asyncio.create_task(_spinner(bot, msg.chat.id, msg.message_id, tpl, frames, interval, t0, slow_tpl, sa))
    BG.add(task)
    task.add_done_callback(BG.discard)
    return task


async def stop_task(task):
    if not task:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        if not task.done():  # کنسل شدنِ خودِ صدازننده بوده (نه اسپینر)؛ نباید قورت داده بشه
            raise
    except Exception:
        pass


DEL_RETRY: set = set()  # پیام‌هایی که حذفشون تو پس‌زمینه در حال تکراره
LIVE_ACTIVE: set = set()  # پیام‌های لودینگی که همین الان یه دانلود در حال اجرا مالکشونه (جارو نباید دست بزنه)


def release_live(chat_id, mid):
    """دانلود تموم شد (موفق، خطا یا کنسل)؛ دیگه مالک پیام نیست. ردیفش تو دیتابیس *نمیره*: فقط وقتی پیام واقعاً پاک شد
    یا متن نهایی گرفت پاک میشه؛ اگه هیچکدوم نشد (فلود/قطعی/خاموشی)، جاروی پس‌زمینه پاکش می‌کنه."""
    LIVE_ACTIVE.discard((chat_id, mid))


async def track_msg(chat_id, mid):
    """پیام لودینگِ در حال اجرا رو ثبت می‌کنه تا اگه بات وسط کار ری‌استارت/کرش شد، بعداً پاک بشه."""
    try:
        await db.x("INSERT OR REPLACE INTO live_msgs(chat_id,message_id,ts) VALUES(?,?,?)", chat_id, mid, int(time.time()))
    except Exception:
        pass


async def untrack_msg(chat_id, mid):
    LIVE_ACTIVE.discard((chat_id, mid))  # پیام نهایی شد (پاک شد یا متن خطا گرفت)
    if (chat_id, mid) in DEL_RETRY:
        return
    try:
        await db.x("DELETE FROM live_msgs WHERE chat_id=? AND message_id=?", chat_id, mid)
    except Exception:
        pass


async def _delete_once(bot: Bot, chat_id, mid):
    """0 = پاک شد | None = دیگه فایده نداره (پیام نیست/اجازه نیست) | عدد = این‌قدر ثانیه صبر کن و دوباره امتحان کن."""
    try:
        await bot.delete_message(chat_id, mid)
        return 0
    except TelegramRetryAfter as e:
        return e.retry_after + 1
    except (TelegramBadRequest, TelegramForbiddenError):
        return None
    except Exception:  # قطعی گذرای شبکه / timeout
        return 2


async def _delete_retry(bot: Bot, chat_id, mid, wait):
    key = (chat_id, mid)
    DEL_RETRY.add(key)
    try:
        for _ in range(6):
            await asyncio.sleep(min(wait, 60))
            wait = await _delete_once(bot, chat_id, mid)
            if not wait:
                break
    finally:
        DEL_RETRY.discard(key)
    if not wait:  # پاک شد یا دیگه قابل‌پاک‌شدن نیست
        await untrack_msg(chat_id, mid)


async def safe_delete(bot: Bot, chat_id, mid):
    """پیام رو پاک می‌کنه. اگه فلود تلگرام یا قطعی شبکه مانعش شد، تو پس‌زمینه چند بار دوباره تلاش می‌کنه
    (قبلاً بی‌صدا رها میشد و پیام لودینگ تو گروه می‌موند)."""
    wait = await _delete_once(bot, chat_id, mid)
    if wait:
        spawn(_delete_retry(bot, chat_id, mid, wait))
    else:
        await untrack_msg(chat_id, mid)


async def fail_status(status, text: str) -> bool:
    """متن نهایی (خطا) رو جای پیام لودینگ می‌ذاره. قبلاً هر خطایی (فلود، قطعی شبکه) بی‌صدا قورت داده میشد و متن لودینگ
    برای همیشه تو چت می‌موند. حالا: چند بار با صبر امتحان می‌کنه؛ اگه نشد، پیام لودینگ رو پاک می‌کنه و خطا رو پیام جدید می‌فرسته."""
    bot, cid, mid = status.bot, status.chat.id, status.message_id
    plain = False
    for attempt in range(4):
        try:
            if plain:
                await bot.edit_message_text(strip_tags(text), chat_id=cid, message_id=mid, parse_mode=None)
            else:
                await bot.edit_message_text(text, chat_id=cid, message_id=mid)
            await untrack_msg(cid, mid)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(e.retry_after, 30) + 1)
        except TelegramBadRequest as e:
            s = str(e).lower()
            if "not modified" in s:
                await untrack_msg(cid, mid)
                return True
            if "not found" in s or "can't be edited" in s:  # پیام دیگه نیست
                await untrack_msg(cid, mid)
                return False
            if ("parse" in s or "entit" in s) and not plain:
                plain = True
                continue
            break
        except TelegramForbiddenError:
            break
        except Exception:  # قطعی گذرای شبکه
            await asyncio.sleep(1 + attempt)
    # ادیت نشد: لودینگ پاک بشه (با تلاش مجدد پس‌زمینه) و خطا به‌صورت پیام جدید بره
    await safe_delete(bot, cid, mid)
    rp = getattr(status, "reply_to_message", None)
    try:
        await bot.send_message(cid, text, reply_parameters=rp_of(rp.message_id if rp else None),
                               message_thread_id=getattr(status, "message_thread_id", None) if getattr(status, "is_topic_message", False) else None)
    except Exception:
        try:
            await bot.send_message(cid, strip_tags(text), parse_mode=None)
        except Exception:
            pass
    return False


async def live_janitor(bot: Bot):
    """جاروی همیشگی: پیام لودینگی که تو دیتابیس «در حال اجرا» ثبت شده ولی هیچ دانلودی دیگه مالکش نیست
    (فلود، قطعی، کرش یه تسک، خاموشی) بعد از t_live_stale ثانیه پاک میشه. قبلاً فقط موقع استارت بعدی پاک میشدن."""
    while True:
        try:
            await asyncio.sleep(30)
            cutoff = int(time.time()) - T.val("t_live_stale")
            for cid, mid in await db.q("SELECT chat_id,message_id FROM live_msgs WHERE ts<?", cutoff):
                if (cid, mid) in LIVE_ACTIVE or (cid, mid) in DEL_RETRY:
                    continue
                await safe_delete(bot, cid, mid)
                await asyncio.sleep(0.3)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("live janitor error")


def schedule_delete(bot: Bot, chat_id, mid, ttl=None):
    """پیام (مثلاً سؤال تأیید سن) اگه کسی جوابش نداد بعد از چند ثانیه پاک بشه؛ ttl=۰ یعنی پاک نشه (پنل ← زمان‌ها)."""
    ttl = T.val("t_age_prompt") if ttl is None else ttl
    if not ttl:
        return

    async def later():
        await asyncio.sleep(ttl)
        await safe_delete(bot, chat_id, mid)
    spawn(later())


async def adult_sites_html() -> str:
    return "\n".join(f"• <code>{H.escape(d.strip().lower())}</code>"
                     for d in (await db.get("adult_domains")).split(",") if d.strip()) or "—"


async def adult_help_html(lang: str) -> str:
    """متن راهنمای +۱۸ با فهرست سایت‌ها (فهرست خودش داخل نقل‌قول جمع‌شده‌ی پیش‌فرض متنه؛ از پنل قابل‌تغییر)."""
    return (await tr("adult_help_text", lang)).replace("{sites}", await adult_sites_html())


async def cleanup_live(bot: Bot):
    """بعد از استارت: پیام‌های لودینگی که اجرای قبلی (کرش/ری‌استارت) نیمه‌کاره گذاشته پاک میشن."""
    try:
        await db.x("DELETE FROM live_msgs WHERE ts<?", int(time.time()) - 7 * 86400)
        rows = await db.q("SELECT chat_id,message_id FROM live_msgs")
    except Exception:
        return
    for cid, mid in rows:
        await safe_delete(bot, cid, mid)
        await asyncio.sleep(0.2)


async def ephemeral(bot: Bot, chat_id, text, reply_to=None, thread=None, ttl=None):
    """پیام کوتاه که بعد از چند ثانیه پاک میشه (برای کولداون تو گروه)."""
    try:
        m = await bot.send_message(chat_id, text, reply_parameters=rp_of(reply_to), message_thread_id=thread)
    except Exception:
        return

    async def later():
        await asyncio.sleep(ttl or T.val("t_ephemeral"))
        await safe_delete(bot, chat_id, m.message_id)
    spawn(later())


# ====================== انتخاب کیفیت (پیام دکمه‌دار بات منبع) ======================
PENDING: dict = {}


def pending_put(data: dict) -> str:
    now = time.time()
    for k in [k for k, v in PENDING.items() if now - v["ts"] > T.val("t_pending")]:
        PENDING.pop(k, None)
    token = secrets.token_urlsafe(6)[:8]
    data["ts"] = now
    data["busy"] = False
    PENDING[token] = data
    return token


def mark_for(label: str, big_mb: float, huge_mb: float, unk: bool, bmark: str, hmark: str) -> str:
    """علامت حجم: دو پله (حجیم / خیلی حجیم). حجم از متن دکمه‌ی بات منبع خونده میشه."""
    sz = parse_size_mb(label)
    if sz is None:
        return bmark if (big_mb > 0 and unk) else ""
    if huge_mb > 0 and sz > huge_mb:
        return hmark
    if big_mb > 0 and sz > big_mb:
        return bmark
    return ""


async def choice_rows(token: str, choice):
    """دکمه‌های کیفیت با چیدمان خود بات منبع، با رنگ/متن تنظیم‌شده."""
    clean = await db.gb("q_clean")
    tpl = await db.get("q_tpl") or "{label}"
    big_mb = await db.gf("q_big_mb", 0, 100000)     # >0: علامت فقط برای فایل‌های بزرگ‌تر از این حد (MB)
    huge_mb = await db.gf("q_huge_mb", 0, 100000)   # >0: علامت پله‌ی دوم (خیلی حجیم)
    bmark = (await db.get("q_big_mark")) or "⏳"
    hmark = (await db.get("q_huge_mark")) or "🔴"
    unk = await db.gb("q_unk_mark")                 # حجم نامشخص هم علامت بخوره؟
    sub = getattr(choice, "level", 0) > 0   # منوی بعدی (زبان صدا، Back، ...)
    if sub:
        inherit_on = await db.gb("qc_sub_inherit")
        fixed, back_color = await db.get("qc_sub"), await db.get("qc_back")
    rows = []
    for idxs in choice.rows:
        row = []
        for i in idxs:
            b = choice.buttons[i]
            if sub:
                if is_back_label(b.label):
                    color = back_color
                else:
                    color = (choice.inherit or fixed) if inherit_on else fixed
                text = (clean_label(b.label) if (clean or big_mb > 0 or huge_mb > 0) else b.label) or "▶️"
                row.append(btn(text[:60], f"q:{token}:{i}", color=color))
                continue
            # وقتی علامت خودمون فعاله، ⏳ خود بات منبع همیشه حذف میشه تا دوبار نیفته
            label = clean_label(b.label) if (clean or big_mb > 0 or huge_mb > 0) else b.label
            suffix = mark_for(b.label, big_mb, huge_mb, unk, bmark, hmark)
            text = compose_button(tpl, label, quality_name(b.label), suffix) if (label or suffix) else "▶️"
            row.append(btn(text, f"q:{token}:{i}", color=await db.get("qc_" + quality_key(b.label))))
        rows.append(row)
    return rows


def fmt_size(n) -> str:
    if not n:
        return ""
    mb = n / 1048576
    return f"{mb / 1024:.1f}GB" if mb >= 1024 else f"{max(1, round(mb))}MB"


def aq_key(h: int) -> str:
    """کیفیت ارتفاع h به کدوم دسته‌ی رنگیِ پنل تعلق داره (aqc_360/480/720/1080/other)."""
    for b in (360, 480, 720, 1080):
        if h <= b:
            return f"aqc_{b}"
    return "aqc_other"


async def adult_choice_rows(token: str, opts: list):
    """دکمه‌های انتخاب کیفیت بخش +۱۸؛ متن از قالب پنل، رنگ هر کیفیت از پنل. دو‌تا تو هر ردیف."""
    tpl = (await db.get("adult_q_tpl")) or "{label}"
    rows, row = [], []
    for i, o in enumerate(opts):
        q = f"{o['h']}p"
        sz = fmt_size(o.get("size"))
        label = f"{q} ({sz})" if sz else q
        text = tpl.replace("{label}", label).replace("{q}", q).replace("{size}", sz)
        if not sz:  # حجم نیست: پرانتز خالی و جداکننده‌های آویزون قالب (مثل «720p - ») پاک بشن
            text = re.sub(r"\(\s*\)|\[\s*\]", "", text).strip(" \t-–—|·:,/")
        row.append(btn(text[:60] or label, f"aq:{token}:{i}", color=await db.get(aq_key(o["h"]))))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def dq_key(o: dict) -> str:
    """رنگ دکمه‌ی کیفیت مستقیم از همون رنگ‌های «دکمه‌های کیفیت» پنل (qc_*)."""
    if o.get("audio"):
        return "qc_audio"
    h = o.get("h") or 0
    for b in (360, 480, 720, 1080):
        if h <= b:
            return f"qc_{b}"
    return "qc_other"


async def direct_choice_rows(token: str, opts: list, audio_label: str = "🎵 MP3"):
    """دکمه‌های انتخاب کیفیت دانلود مستقیم (همه‌ی پلتفرم‌ها)؛ دو‌تا تو هر ردیف، دکمه‌ی صدا آخر."""
    rows, row = [], []
    for i, o in enumerate(opts):
        if o.get("audio"):
            label = audio_label
        else:
            sz = fmt_size(o.get("size"))
            label = f"{o['h']}p ({sz})" if sz else f"{o['h']}p"
        row.append(btn(label[:60], f"dq:{token}:{i}", color=await db.get(dq_key(o))))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


async def can_see_group_messages(bot: Bot, chat_id: int) -> bool:
    """بات تو گروه فقط وقتی لینک‌ها رو می‌بینه که پرایوسی خاموش باشه یا ادمین باشه."""
    me = await bot.me()
    if getattr(me, "can_read_all_group_messages", False):
        return True
    try:
        mem = await bot.get_chat_member(chat_id, me.id)
        return mem.status in (CMS.ADMINISTRATOR, CMS.CREATOR)
    except Exception:
        return False


# ====================== هشدار به اونر ======================
ALERT_LAST: dict = {}


async def notify_owners(bot: Bot, text: str):
    """گزارش (مثل استارت کاربر / اضافه‌شدن به گروه) برای همه‌ی اونرها؛ بدون محدودیت تکرار."""
    for oid in OWNER_IDS:
        try:
            await bot.send_message(oid, text[:3900])
        except Exception as e:
            log.warning("notify_owners(%s) failed: %s", oid, e)


async def alert_owner(bot: Bot, text: str, key: str = None, ttl: int = 60):
    """خطاها رو برای اونر می‌فرسته (هر پیام مشابه حداکثر هر `ttl` ثانیه یک بار؛ پیش‌فرض دقیقه‌ای)."""
    if not await db.gb("owner_alerts"):
        return
    key = key or text[:80]
    now = time.time()
    if now - ALERT_LAST.get(key, 0) < ttl:
        return
    ALERT_LAST[key] = now
    if len(ALERT_LAST) > 500:  # دیکشنری بی‌نهایت بزرگ نشه
        for k in [k for k, v in ALERT_LAST.items() if now - v > 4000]:
            ALERT_LAST.pop(k, None)
    for oid in OWNER_IDS:
        try:
            await bot.send_message(oid, text[:3900])
        except Exception:
            pass


# ====================== پاسخ خودکار ======================
async def send_by_id(bot: Bot, kind, file_id, chat_id, caption, markup, rp, thread):
    """ارسال هر نوع مدیا با file_id (استیکر/گیف/عکس/ویدیو/...)."""
    kw = dict(chat_id=chat_id, reply_markup=markup, reply_parameters=rp, message_thread_id=thread)
    if kind == "sticker":
        return await bot.send_sticker(sticker=file_id, **kw)
    if kind == "video_note":
        return await bot.send_video_note(video_note=file_id, **kw)
    cap = dict(caption=caption or None)
    send = {"photo": ("photo", bot.send_photo), "animation": ("animation", bot.send_animation),
            "video": ("video", bot.send_video), "audio": ("audio", bot.send_audio),
            "voice": ("voice", bot.send_voice)}.get(kind, ("document", bot.send_document))
    try:
        return await send[1](**{send[0]: file_id}, **cap, **kw)
    except TelegramBadRequest as e:
        if "parse" in str(e).lower() or "entit" in str(e).lower():
            return await send[1](**{send[0]: file_id}, caption=strip_tags(caption) or None, parse_mode=None, **kw)
        raise


async def send_autoreply(bot: Bot, row: dict, chat_id, reply_to, user=None, chat=None, thread=None, private=True):
    txt = fill(row["text"], user=user, chat=chat, botname=await db.get("bot_name")) if row["text"] else ""
    rows = await ad_rows("auto")
    markup = kb(rows) if rows else None
    kind = row["kind"]
    try:
        if kind == "text":
            return await send_animated(bot, chat_id, txt or "…", None, markup, reply_to, thread, private, target="auto")
        if kind == "photo" and txt and "{animationtext}" in txt:
            return await send_animated(bot, chat_id, txt, row["file_id"], markup, reply_to, thread, private, target="auto")
        return await send_by_id(bot, kind, row["file_id"], chat_id, strip_anim(txt), markup, rp_of(reply_to), thread)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("autoreply failed: %s", e)


# ====================== حالت جق (انیمیشن ادیت‌شونده) ======================
async def jagh_triggers() -> list:
    """کلمه‌های محرک: [{'w': کلمه, 'on': 0/1}]"""
    try:
        data = json.loads(await db.get("jagh_triggers") or "[]")
    except ValueError:
        data = []
    out = []
    for x in data if isinstance(data, list) else []:
        if isinstance(x, dict) and str(x.get("w", "")).strip():
            out.append({"w": str(x["w"]).strip(), "on": 1 if x.get("on", 1) else 0})
    return out


async def jagh_save(lst: list):
    await db.set("jagh_triggers", json.dumps(lst, ensure_ascii=False))


async def send_jagh(bot: Bot, chat_id, reply_to=None, thread=None, user=None, chat=None):
    """ریپلای می‌زنه، فریم‌های انیمیشن رو ادیت می‌کنه، آخرش متن پایانی (قابل تنظیم) میاد.
    ضدِ‌وقفه: فاصله‌ها با ساعت واقعی حساب میشن (زمان خودِ ادیت از فاصله کم میشه)، تو گروه کفِ قابل‌تنظیم (پیش‌فرض ۱ ثانیه)،
    و اگه تلگرام فلود داد به‌جای ایستادن وسطِ انیمیشن، فریم‌های میانی رد میشن و مستقیم فریم آخر/متن پایانی میاد."""
    NO_FLOOD_WAIT.set(True)  # این تسک جداست (spawn)، پس فقط خودش تأثیر میگیره
    frames = [H.escape(f) for f in parse_frames(await db.get("jagh_frames"))][:40]
    if not frames:
        return None
    private = bool(chat is None or getattr(chat, "type", "private") == "private")
    delay = await db.gf("jagh_delay", 0.4, 10)
    if not private:
        delay = max(delay, await db.gf("jagh_group_delay", 0.3, 10))
    rp = rp_of(reply_to)
    final = ""
    if await db.gb("jagh_final_on"):
        final = fill(await db.get("jagh_final"), user=user, chat=chat, botname=await db.get("bot_name"))
        final = strip_anim(final).strip()
    seq = list(frames)
    if final:
        seq.append(frames[-1] + "\n\n" + final if await db.gb("jagh_final_append") else final)
    # فریم‌های پشت‌سرهمِ تکراری ادیت نمیشن (وقت تلف نکنن)
    seq = [f for i, f in enumerate(seq) if i == 0 or f != seq[i - 1]]

    async def edit(msg, text):
        """1 = ادیت شد | 0 = فریم رد شد | -1 = پیام دیگه قابل ادیت نیست | ('flood', ثانیه) = فلود تلگرام"""
        for _ in range(3):
            try:
                await bot.edit_message_text(text, chat_id=chat_id, message_id=msg.message_id)
                return 1
            except TelegramRetryAfter as e:
                return ("flood", float(e.retry_after))
            except TelegramBadRequest as e:
                s = str(e).lower()
                if "not modified" in s:
                    return 1
                if "not found" in s or "can't be edited" in s:
                    return -1
                if "parse" in s or "entit" in s:
                    try:
                        await bot.edit_message_text(strip_tags(text), chat_id=chat_id, message_id=msg.message_id,
                                                    parse_mode=None)
                        return 1
                    except TelegramRetryAfter as e2:
                        return ("flood", float(e2.retry_after))
                    except Exception:
                        return 0
                return 0
            except TelegramForbiddenError:
                return -1
            except Exception:
                await asyncio.sleep(0.3)
        return 0

    try:
        try:
            msg = await bot.send_message(chat_id, seq[0], reply_parameters=rp, message_thread_id=thread)
        except TelegramBadRequest as e:
            if "parse" not in str(e).lower() and "entit" not in str(e).lower():
                raise
            msg = await bot.send_message(chat_id, strip_tags(seq[0]), parse_mode=None,
                                         reply_parameters=rp, message_thread_id=thread)
        loop = asyncio.get_running_loop()
        next_t = loop.time()
        i = 1
        while i < len(seq):
            next_t += delay
            wait = next_t - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            else:
                next_t = loop.time()  # عقب افتادیم؛ تند‌تند جبران نکن (فلود میده)
            r = await edit(msg, seq[i])
            if isinstance(r, tuple):  # فلود: فریم‌های میانی رو ول کن، فقط آخرین حالت رو برسون
                if i >= len(seq) - 1:
                    await asyncio.sleep(min(r[1], T.val("t_flood_max")) + 0.3)
                    r = await edit(msg, seq[-1])
                    break
                await asyncio.sleep(min(r[1], T.val("t_flood_max")) + 0.3)
                log.info("jagh: flood %.1fs, skipping to last frame", r[1])
                i = len(seq) - 1
                next_t = loop.time()
                continue
            if r < 0:
                break
            i += 1
        return msg
    except (TelegramForbiddenError, TelegramBadRequest, TelegramRetryAfter) as e:
        log.warning("send_jagh failed: %s", e)
