"""هسته‌ی مشترک بازی‌های جدید: بازیکن، گزارش به اونرها، ثبت آمار، دعوت/لابی بازی‌های دونفره و ابزارهای ارسال/ادیت."""
import asyncio
import html as H
import logging
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus as CMS
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import CallbackQuery

import mgcfg as C
from db import db
from i18n import ctx_lang
from ui import btn, is_owner, kb, notify_owners, rp_of, spawn
from utils import now_local, strip_tags

log = logging.getLogger("mg")
router = Router()
ANON = 1087968824


# ====================== بازیکن ======================
def P(u) -> dict:
    """بازیکن از یه کاربر aiogram."""
    return dict(id=u.id, name=u.full_name or "کاربر", un=u.username or "", bot=False)


def BOT(name: str) -> dict:
    return dict(id=0, name=name, un="", bot=True)


def pm(p: dict) -> str:
    """نام بازیکن (برای ربات: متن ساده؛ برای آدم‌ها: لینک‌دار)."""
    n = H.escape(p["name"])
    return n if p.get("bot") else f'<a href="tg://user?id={p["id"]}">{n}</a>'


def pn(p: dict) -> str:
    return H.escape(p["name"])


async def is_admin(bot: Bot, chat_id: int, uid: int) -> bool:
    if is_owner(uid):
        return True
    try:
        mem = await bot.get_chat_member(chat_id, uid)
        return mem.status in (CMS.CREATOR, CMS.ADMINISTRATOR)
    except Exception:
        return False


# ====================== ارسال / ادیت امن ======================
async def put(bot: Bot, g: dict, text: str, markup=None):
    """اگه پیام بازی هنوز نیست می‌فرسته، وگرنه ادیتش می‌کنه."""
    try:
        if g.get("mid"):
            await bot.edit_message_text(text, chat_id=g["chat"], message_id=g["mid"], reply_markup=markup)
        else:
            msg = await bot.send_message(g["chat"], text, reply_markup=markup, message_thread_id=g.get("thread"),
                                         reply_parameters=rp_of(g.get("reply")))
            g["mid"] = msg.message_id
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            log.info("mg edit failed: %s", e)
    except TelegramRetryAfter as e:
        await asyncio.sleep(min(e.retry_after + 1, 20))
    except TelegramForbiddenError:
        pass


async def pop(cb: CallbackQuery, text: str, alert: bool = True):
    try:
        await cb.answer(strip_tags(text)[:190], show_alert=alert)
    except Exception:
        pass


def token() -> str:
    return secrets.token_urlsafe(5)[:6].replace("_", "x").replace("-", "y")


# ====================== آمار ======================
async def log_game(chat_id: int, gid: str, results):
    """results = [(user_id, win 0/1, value)] → جدول game_log (برای /top). ربات (id=0) ثبت نمیشه."""
    now = int(time.time())
    try:
        for uid, win, val in results:
            if uid:
                await db.x("INSERT INTO game_log(ts,chat_id,user_id,gid,value,win) VALUES(?,?,?,?,?,?)",
                           now, chat_id, uid, gid, val, 1 if win else 0)
    except Exception:
        log.exception("game_log insert failed")


# ====================== گزارش شروع بازی برای اونرها ======================
REP_LAST: dict = {}


async def report(bot: Bot, user, chat, game: str, kind: str = "", extra: str = ""):
    """اسم، یوزرنیم، آیدی عددی، بازی و چت کسی که بازی/دوئل شروع کرده → پیوی اونرها (کلید پنل ← اعلان‌ها)."""
    try:
        if user is None or user.id == ANON or is_owner(user.id) or not await db.gb("notify_games"):
            return
        now = time.time()
        k = (user.id, chat.id, game, kind)
        if now - REP_LAST.get(k, 0) < 20:  # اسپم پشت‌سرهم یه نفر
            return
        REP_LAST[k] = now
        if len(REP_LAST) > 2000:
            for kk in [kk for kk, v in REP_LAST.items() if now - v > 600]:
                REP_LAST.pop(kk, None)
        uname = f"@{H.escape(user.username)}" if getattr(user, "username", None) else "ندارد"
        private = chat.type == "private"
        where = "💬 پیوی ربات" if private else f"👥 گروه: <b>{H.escape(chat.title or '')}</b> (<code>{chat.id}</code>)"
        lines = ["🎮 <b>شروع بازی</b>" if not kind.startswith("دوئل") else "⚔️ <b>شروع دوئل</b>", "┄┄┄┄┄┄┄┄┄┄┄┄",
                 f'👤 نام: <a href="tg://user?id={user.id}">{H.escape(user.full_name or "—")}</a>',
                 f"🔖 یوزرنیم: {uname}", f"🆔 آیدی عددی: <code>{user.id}</code>",
                 f"🎲 بازی: <b>{H.escape(game)}</b>"]
        if kind:
            lines.append(f"🔰 نوع: {H.escape(kind)}")
        if extra:
            lines.append(extra)
        lines += [where, "🕐 " + now_local().strftime("%Y/%m/%d  %H:%M")]
        spawn(notify_owners(bot, "\n".join(lines)))
    except Exception:
        log.exception("game report failed")


def who_line(label: str, u) -> str:
    """خط «حریف/هدف» تو گزارش."""
    un = f"@{H.escape(u.username)}" if getattr(u, "username", None) else "ندارد"
    return f'{label}: <a href="tg://user?id={u.id}">{H.escape(u.full_name or "—")}</a> | {un} | <code>{u.id}</code>'


# ====================== دعوت / لابی بازی‌های دونفره ======================
INV: dict = {}      # token -> دعوت باز
MAX_OPEN = 3        # حداکثر دعوت/بازی باز هم‌زمان تو هر گروه (برای هر نوع)


def open_count(chat_id: int, gid: str) -> int:
    return sum(1 for d in INV.values() if d["chat"] == chat_id and d["gid"] == gid)


async def start_two(m, gid: str, lang: str, private: bool, begin, with_bot: bool):
    """شروع یه بازی دونفره.
    begin(bot, g, players, vs_bot): کار اصلی بازی؛ g = دیکشنری پایه با کلیدهای chat/thread/mid/lang/gid.
    ریپلای روی یه نفر → دعوت مستقیم | بدون ریپلای → لابی باز | تو پیوی → فقط با ربات."""
    u = m.from_user
    thread = m.message_thread_id if m.is_topic_message else None
    base = dict(gid=gid, chat=m.chat.id, chat_obj=m.chat, thread=thread, lang=lang, mid=None, reply=m.message_id)
    bot_ok = with_bot and await C.O(gid, "bot_on")
    gname = await C.label(gid, "fa")
    if private:
        if bot_ok:
            await report(m.bot, u, m.chat, gname, "با ربات")
            return await begin(m.bot, dict(base, reply=None), [P(u)], True)
        await m.reply(await C.T(gid, "gonly", lang))
        return
    if open_count(m.chat.id, gid) >= MAX_OPEN:
        await m.reply(await C.T(gid, "busy", lang))
        return
    if any(d["creator"]["id"] == u.id and d["gid"] == gid and d["chat"] == m.chat.id for d in INV.values()):
        return
    rt = m.reply_to_message
    target = rt.from_user if (rt and rt.from_user and not rt.from_user.is_bot and rt.from_user.id not in (u.id, ANON)) else None
    secs = await C.NI(gid, "invite_secs")
    tk = token()
    d = dict(base, creator=P(u), target=P(target) if target else None, state="open", begin=begin, bot_ok=bot_ok, secs=secs, ts=time.time())
    kw = dict(creator=pm(d["creator"]), target=pm(d["target"]) if target else "", secs=str(secs))
    if target:
        text = await C.T(gid, "invite", lang, **kw)
        rows = [[await _b(gid, "accept", lang, f"mj:{tk}:acc"), await _b(gid, "decline", lang, f"mj:{tk}:no")]]
    else:
        text = await C.T(gid, "lobby", lang, **kw)
        row = [await _b(gid, "join", lang, f"mj:{tk}:join")]
        if bot_ok:
            row.append(await _b(gid, "bot", lang, f"mj:{tk}:bot"))
        rows = [row, [await _b(gid, "cancel", lang, f"mj:{tk}:no")]]
    try:
        msg = await m.bot.send_message(m.chat.id, text, reply_markup=kb(rows), reply_parameters=rp_of(m.message_id), message_thread_id=thread)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("invite failed in %s: %s", m.chat.id, e)
        return
    d["mid"] = msg.message_id
    INV[tk] = d
    extra = who_line("🎯 حریف", target) if target else ""
    await report(m.bot, u, m.chat, gname, "دعوت مستقیم" if target else "لابی باز", extra)
    spawn(_expire(m.bot, tk))


async def _b(gid, name, lang, cb):
    text, color = await C.B(gid, name, lang)
    return btn(text, cb, color=color)


async def _expire(bot: Bot, tk: str):
    d = INV.get(tk)
    if not d:
        return
    await asyncio.sleep(d["secs"])
    d = INV.get(tk)
    if d and d["state"] == "open":
        INV.pop(tk, None)
        await put(bot, d, await C.T(d["gid"], "expired", d["lang"]), None)


@router.callback_query(F.data.regexp(r"^mj:\w+:(acc|join|bot|no)$"))
async def cb_invite(cb: CallbackQuery):
    _, tk, act = cb.data.split(":")
    d = INV.get(tk)
    if not d or d["state"] != "open":
        lang = await ctx_lang(False, cb.message.chat.id)
        return await pop(cb, await C.T("xo", "p_over", lang))
    gid, lang, u, bot = d["gid"], d["lang"], cb.from_user, cb.bot
    me = P(u)
    if act == "no":
        if u.id == d["creator"]["id"] or is_owner(u.id):
            INV.pop(tk, None)
            await cb.answer()
            return await put(bot, d, await C.T(gid, "cancelled", lang), None)
        if d["target"] and u.id == d["target"]["id"]:
            INV.pop(tk, None)
            await cb.answer()
            return await put(bot, d, await C.T(gid, "declined", lang, user=pm(me)), None)
        return await pop(cb, await C.T(gid, "p_nocancel", lang))
    if act == "acc":
        if not d["target"] or u.id != d["target"]["id"]:
            return await pop(cb, await C.T(gid, "p_notyou", lang))
        players, vs_bot = [d["creator"], me], False
    elif act == "join":
        if d["target"]:
            return await pop(cb, await C.T(gid, "p_notyou", lang))
        if u.id == d["creator"]["id"]:
            return await pop(cb, await C.T(gid, "p_self", lang))
        players, vs_bot = [d["creator"], me], False
    else:  # bot
        if u.id != d["creator"]["id"] or not d["bot_ok"]:
            return await pop(cb, await C.T(gid, "p_nocancel", lang))
        players, vs_bot = [d["creator"]], True
    d["state"] = "run"
    INV.pop(tk, None)
    await cb.answer("🎮")
    base = {k: d[k] for k in ("gid", "chat", "chat_obj", "thread", "lang", "mid", "reply")}
    spawn(d["begin"](bot, base, players, vs_bot))


_UN: dict = {}


async def bot_username(bot: Bot) -> str:
    if "u" not in _UN:
        _UN["u"] = (await bot.me()).username or ""
    return _UN["u"]
