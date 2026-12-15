"""🔢 حدس عدد: ربات یه عدد پنهان انتخاب می‌کنه؛ اعضا عدد می‌نویسن و ربات میگه بالاتر/پایین‌تر. اولین نفرِ درست برنده‌ست."""
import asyncio
import random
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

import mgcfg as C
from mgcore import P, is_admin, log_game, pm, pop, put, report, token
from ui import btn, kb, spawn

router = Router()
GAMES: dict = {}  # chat_id -> بازی
_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_int(text: str):
    t = (text or "").translate(_DIG).strip()
    return int(t) if t.isdigit() and len(t) <= 9 else None


async def start(m, rest, private, lang):
    cid = m.chat.id
    if cid in GAMES:
        return await m.reply(await C.T("guess", "busy", lang))
    hi_cap = int(C.NUMS[("guess", "max_def")][1])
    hi = parse_int(rest.split()[0]) if rest.split() else None
    hi = max(10, min(hi_cap, hi)) if hi else await C.NI("guess", "max_def")
    secs = await C.NI("guess", "secs")
    g = dict(gid="guess", chat=cid, thread=m.message_thread_id if m.is_topic_message else None, lang=lang, mid=None, reply=m.message_id,
             secret=random.randint(1, hi), lo=1, hi=hi, cur_lo=1, cur_hi=hi, tries=0, players={}, last={}, creator=m.from_user.id,
             token=token(), done=False, started=time.time())
    GAMES[cid] = g
    stop_t, stop_c = await C.B("guess", "stop", lang)
    await put(m.bot, g, await C.T("guess", "start", lang, lo="1", hi=str(hi), secs=str(secs), number="?", tries="0"),
              kb([[btn(stop_t, f"gs:{g['token']}", color=stop_c)]]))
    await report(m.bot, m.from_user, m.chat, await C.label("guess", "fa"), "", f"🔢 بازه: 1 تا {hi}")
    spawn(expire(m.bot, g))


async def expire(bot, g):
    await asyncio.sleep(await C.NI("guess", "secs"))
    if GAMES.get(g["chat"]) is g and not g["done"]:
        await close(bot, g, "timeout")


async def close(bot, g, why: str, winner=None):
    g["done"] = True
    GAMES.pop(g["chat"], None)
    lang = g["lang"]
    kw = dict(number=str(g["secret"]), tries=str(g["tries"]), lo=str(g["cur_lo"]), hi=str(g["cur_hi"]))
    if why == "win":
        text = await C.T("guess", "win", lang, winner=pm(winner), **kw)
    else:
        text = await C.T("guess", "timeout" if why == "timeout" else "stopped", lang, **kw)
    await put(bot, g, text, None)  # پیام اصلی با نتیجه جایگزین میشه (دکمه‌ی پایان هم برمی‌داره)
    await log_game(g["chat"], "guess", [(uid, 1 if (winner and uid == winner["id"]) else 0, n) for uid, n in g["players"].items()])


async def on_text(m, text) -> bool:
    """هر پیام عددیِ چتی که بازی باز داره = یه حدس. True = مصرف شد."""
    g = GAMES.get(m.chat.id)
    if not g or g["done"]:
        return False
    n = parse_int(text)
    if n is None or not (g["lo"] <= n <= g["hi"]):
        return False
    u, lang, now = m.from_user, g["lang"], time.time()
    if now - g["last"].get(u.id, 0) < await C.N("guess", "cd"):
        return True
    g["last"][u.id] = now
    mx = await C.NI("guess", "max_tries")
    if mx and g["players"].get(u.id, 0) >= mx:
        await m.reply(await C.T("guess", "no_tries", lang, user=pm(P(u))))
        return True
    g["players"][u.id] = g["players"].get(u.id, 0) + 1
    g["tries"] += 1
    if n == g["secret"]:
        g["done"] = True  # قبل از هر await دیگه: دو نفر هم‌زمان درست نزنن
        await close(m.bot, g, "win", P(u))
        return True
    if n < g["secret"]:
        g["cur_lo"] = max(g["cur_lo"], n + 1)
        key = "higher"
    else:
        g["cur_hi"] = min(g["cur_hi"], n - 1)
        key = "lower"
    try:
        await m.reply(await C.T("guess", key, lang, lo=str(g["cur_lo"]), hi=str(g["cur_hi"]), tries=str(g["tries"]), number="?"))
    except TelegramBadRequest:
        pass
    return True


@router.callback_query(F.data.regexp(r"^gs:\w+$"))
async def cb_stop(cb: CallbackQuery):
    tk = cb.data.split(":")[1]
    g = GAMES.get(cb.message.chat.id)
    if not g or g["token"] != tk or g["done"]:
        return await pop(cb, await C.T("guess", "p_over", "fa"))
    if cb.from_user.id != g["creator"] and not await is_admin(cb.bot, g["chat"], cb.from_user.id):
        return await pop(cb, await C.T("guess", "p_nostop", g["lang"]))
    await cb.answer()
    await close(cb.bot, g, "stopped")
