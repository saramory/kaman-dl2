"""بازی‌های تلگرام (تاس، دارت، فوتبال، بسکتبال، بولینگ، کازینو).

کاربر کلمه‌ی بازی (مثلاً «تاس») رو می‌فرسته؛ بات همون ایموجی بازی رو می‌فرسته (نتیجه رو خودِ تلگرام رندوم میده).
اگه عدد اومده بیشتر یا مساوی «حداقل عدد برد» بود، بات کاربر رو با متن برد (قابل تغییر از پنل) تبریک میگه.
همه‌ی کلمه‌ها، عدد برد، متن‌ها، کولداون و ... از پنل ← 🎮 بازی‌ها قابل تغییرن.
"""
import asyncio
import html as H
import json
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter

from db import db
from mgcore import report as game_report
from ui import is_owner, rp_of, spawn
from utils import fill, match_words, norm_text

log = logging.getLogger("games")

ANON_ADMIN = 1087968824

# gid -> مشخصات. max = بیشترین عددی که ایموجی میتونه بیاره | win = حداقل عدد برد پیش‌فرض
# (🎲/🎯/🎳: ۱ تا ۶ | ⚽/🏀: ۱ تا ۵ | 🎰: ۱ تا ۶۴ که ۶۴ = جکپات ۷۷۷)
GAMES = {
    "dice": dict(emoji="🎲", label="تاس", max=6, win=6, words=["تاس", "dice"]),
    "dart": dict(emoji="🎯", label="دارت", max=6, win=6, words=["دارت", "dart"]),
    "football": dict(emoji="⚽", label="فوتبال", max=5, win=3, words=["فوتبال", "football"]),
    "basket": dict(emoji="🏀", label="بسکتبال", max=5, win=4, words=["بسکتبال", "basketball"]),
    "bowling": dict(emoji="🎳", label="بولینگ", max=6, win=6, words=["بولینگ", "bowling"]),
    "slot": dict(emoji="🎰", label="کازینو", max=64, win=64, words=["کازینو"]),
}

WIN_HINT = {
    "dice": "۶ = بیشترین عدد", "dart": "۶ = وسط هدف (بول‌زآی)", "football": "۳ و ۴ و ۵ = گل",
    "basket": "۴ و ۵ = توپ تو سبد", "bowling": "۶ = استرایک (همه‌ی مهره‌ها)", "slot": "۶۴ = جکپات ۷۷۷",
}

DEFAULT_WIN_TEXT = "{username} تو برنده شدی! 🎉"
GAME_LAST: dict = {}  # (chat_id, user_id, gid) -> زمان آخرین بازی


def default_cfg() -> dict:
    return {gid: dict(on=1, words=list(g["words"]), win=g["win"], text="", label="") for gid, g in GAMES.items()}


async def get_cfg() -> dict:
    """تنظیمات هر بازی (ذخیره‌شده روی پیش‌فرض ادغام میشه؛ داده‌ی خراب نادیده گرفته میشه)."""
    cfg = default_cfg()
    try:
        saved = json.loads(await db.get("games_cfg") or "{}")
    except ValueError:
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    for gid, c in cfg.items():
        s = saved.get(gid)
        if not isinstance(s, dict):
            continue
        c["on"] = 1 if s.get("on", 1) else 0
        words = [str(w).strip() for w in (s.get("words") or []) if str(w).strip()]
        if "words" in s:
            c["words"] = words[:30]
        try:
            c["win"] = max(1, min(GAMES[gid]["max"], int(s.get("win", c["win"]))))
        except (TypeError, ValueError):
            pass
        c["text"] = str(s.get("text") or "")
        c["label"] = str(s.get("label") or "")[:30]   # نام نمایشیِ بازی ({game}) — خالی = نام پیش‌فرض
    return cfg


GAME_NAMES = {  # نام پیش‌فرض بازی‌ها برای زبان‌های دیگه (فارسی = GAMES[gid]["label"])
    "dice": {"en": "Dice", "ru": "Кости", "ar": "النرد"}, "dart": {"en": "Darts", "ru": "Дартс", "ar": "السهام"},
    "football": {"en": "Football", "ru": "Футбол", "ar": "كرة القدم"}, "basket": {"en": "Basketball", "ru": "Баскетбол", "ar": "كرة السلة"},
    "bowling": {"en": "Bowling", "ru": "Боулинг", "ar": "البولينغ"}, "slot": {"en": "Casino", "ru": "Казино", "ar": "الكازينو"},
}


async def label_of(gid: str, lang: str = "fa") -> str:
    """نام نمایشی بازی: اگه اونر از پنل عوضش کرده همون (برای همه‌ی زبان‌ها)، وگرنه نام پیش‌فرضِ زبان."""
    custom = ((await get_cfg()).get(gid, {}).get("label") or "").strip()
    return custom or GAME_NAMES.get(gid, {}).get(lang) or GAMES[gid]["label"]


async def save_cfg(cfg: dict):
    await db.set("games_cfg", json.dumps(cfg, ensure_ascii=False))


async def update_game(gid: str, **kw):
    cfg = await get_cfg()
    if gid in cfg:
        cfg[gid].update(kw)
        await save_cfg(cfg)


def win_values(gid: str, win: int) -> str:
    mx = GAMES[gid]["max"]
    return str(win) if win >= mx else f"{win} تا {mx}"


async def game_user_vars(user) -> dict:
    """{username}: اگه یوزرنیم داشت @یوزرنیم، وگرنه اسمش (لینک‌دار)؛ تا همیشه کسی که برده تگ/مشخص بشه."""
    name = H.escape(user.full_name or "کاربر")
    mention = f'<a href="tg://user?id={user.id}">{name}</a>'
    return {"{username}": f"@{user.username}" if user.username else mention}


async def build_text(tpl: str, user, chat, gid: str, value: int) -> str:
    g = GAMES[gid]
    extra = await game_user_vars(user)
    extra.update({"{value}": str(value), "{max}": str(g["max"]), "{game}": await label_of(gid), "{emoji}": g["emoji"]})
    return fill(tpl, user=user, chat=chat, botname=await db.get("bot_name"), extra=extra)


async def maybe_game(m, text: str, private: bool) -> bool:
    """اگه متن یکی از کلمه‌های بازیِ روشن بود، بازی رو شروع می‌کنه. True = پیام مصرف شد."""
    if not await db.gb("games_on"):
        return False
    scope = await db.get("games_scope")
    if (scope == "pv" and not private) or (scope == "grp" and private):
        return False
    u = m.from_user
    if not u or u.id == ANON_ADMIN:  # ادمین ناشناس هویت نداره؛ نمیشه تبریک گفت
        return False
    t = norm_text(text)
    if not t:
        return False
    mode = await db.get("games_mode") or "exact"
    hit = None
    for gid, c in (await get_cfg()).items():
        words = [w for w in (norm_text(x) for x in c["words"]) if w]
        if c["on"] and words and match_words(t, words, mode):
            hit = gid
            break
    if not hit:
        return False
    if not private:
        crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
        if crow and not crow[0]:
            return False
    key, now = (m.chat.id, u.id, hit), time.time()
    if not is_owner(u.id):
        cd = await db.gi("games_cooldown", 0, 3600)
        if now - GAME_LAST.get(key, 0) < cd:
            return True  # خیلی زود تکرار کرد؛ بی‌صدا نادیده
    GAME_LAST[key] = now
    if len(GAME_LAST) > 5000:
        for k in [k for k, v in GAME_LAST.items() if now - v > 3600]:
            GAME_LAST.pop(k, None)
    _c = (await get_cfg())[hit]
    spawn(game_report(m.bot, u, m.chat, f"{GAMES[hit]['emoji']} {(_c.get('label') or '').strip() or GAMES[hit]['label']}", "تک‌نفره (ایموجی)"))
    spawn(play_game(m.bot, hit, m.chat, u, m.message_id, m.message_thread_id if m.is_topic_message else None))
    return True


async def play_game(bot: Bot, gid: str, chat, user, reply_to=None, thread=None):
    """ایموجی بازی رو می‌فرسته، صبر می‌کنه انیمیشن تموم شه، بعد نتیجه (برد/باخت) رو اعلام می‌کنه. -> (عدد، برد؟)"""
    g = GAMES[gid]
    cfg = (await get_cfg())[gid]
    try:
        dm = await bot.send_dice(chat.id, emoji=g["emoji"], reply_parameters=rp_of(reply_to), message_thread_id=thread)
    except TelegramRetryAfter as e:
        await asyncio.sleep(min(e.retry_after + 1, 30))
        return None
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("send_dice failed in %s: %s", chat.id, e)
        return None
    value = dm.dice.value if dm.dice else 0
    won = value >= cfg["win"]
    await asyncio.sleep(await db.gf("games_delay", 0, 15))  # انیمیشن تاس ~۳-۴ ثانیه‌ست؛ قبلش نتیجه لو نره
    tpl = (cfg["text"].strip() or (await db.get("games_win_text")).strip() or DEFAULT_WIN_TEXT) if won else await db.get("games_lose_text")
    if tpl and tpl.strip():
        try:
            await bot.send_message(chat.id, await build_text(tpl, user, chat, gid, value),
                                   reply_parameters=rp_of(dm.message_id), message_thread_id=thread)
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(e.retry_after + 1, 30))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("game result send failed in %s: %s", chat.id, e)
    try:
        await db.x("INSERT INTO game_log(ts,chat_id,user_id,gid,value,win) VALUES(?,?,?,?,?,?)",
                   int(time.time()), chat.id, user.id, gid, value, 1 if won else 0)
    except Exception:
        log.exception("game_log insert failed")
    return value, won


async def games_stats() -> str:
    """آمار کوتاه برای پنل: امروز / کل."""
    since = int(time.time()) - 86400
    a = await db.one("SELECT COUNT(*), COALESCE(SUM(win),0) FROM game_log WHERE ts>?", since)
    b = await db.one("SELECT COUNT(*), COALESCE(SUM(win),0) FROM game_log")
    return f"📊 ۲۴ ساعت اخیر: <b>{a[0]}</b> بازی ({a[1]} برد) | کل: <b>{b[0]}</b> بازی ({b[1]} برد)"
