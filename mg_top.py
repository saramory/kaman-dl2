"""🏆 جدول برترین‌ها: «/top» (یا کلمه‌ی جدول) ← بیشترین بردهای هر گروه از جدول game_log؛ با دکمه‌ی بازه (امروز/هفته/همیشه) و فیلتر بازی."""
import html as H
import time

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message

import mgcfg as C
from db import db
from games import GAMES as SOLO
from i18n import ctx_lang
from mgcore import pop, report
from ui import btn, kb, rp_of

router = Router()
PERIODS = {"d": ("p_day", "per_day", 86400), "w": ("p_week", "per_week", 7 * 86400), "a": ("p_all", "per_all", 0)}
_ME = {}


def _where(flt: str, count_bot: bool):
    """شرط SQL فیلتر بازی → (sql, args)."""
    parts, args = [], []
    if flt == "solo":
        parts.append("gid IN (%s)" % ",".join("?" * len(SOLO)))
        args += list(SOLO)
    elif flt == "duel":
        parts.append("gid LIKE 'duel!_%' ESCAPE '!'")
    elif flt != "all":
        parts.append("(gid=? OR gid=?)" if count_bot else "gid=?")
        args += [flt] + ([flt + "_bot"] if count_bot else [])
    if flt == "all" and not count_bot:
        parts.append("gid NOT LIKE '%!_bot' ESCAPE '!'")
    return (" AND " + " AND ".join(parts)) if parts else "", args


async def filter_name(flt: str, lang: str) -> str:
    if flt in ("all", "solo", "duel"):
        return await C.T("top", "f_" + flt, lang)
    return await C.label(flt, lang)


async def board(chat, lang: str, per: str = "a", fi: int = 0):
    flt = C.TOP_FILTERS[fi % len(C.TOP_FILTERS)]
    pb, pk, secs = PERIODS[per]
    n, mg = await C.NI("top", "n"), await C.NI("top", "min_games")
    where, wargs = _where(flt, await C.O("top", "count_bot"))
    since = " AND ts>?" if secs else ""
    sargs = [int(time.time()) - secs] if secs else []
    rows = await db.q(
        "SELECT gl.user_id, SUM(gl.win) w, COUNT(*) c, COALESCE(gm.name,u.name,''), COALESCE(gm.username,u.username,'') "
        "FROM game_log gl LEFT JOIN group_members gm ON gm.chat_id=gl.chat_id AND gm.user_id=gl.user_id "
        "LEFT JOIN users u ON u.id=gl.user_id WHERE gl.chat_id=?" + where.replace("gid", "gl.gid") + since.replace("ts", "gl.ts") +
        " GROUP BY gl.user_id HAVING c>=? ORDER BY w DESC, c ASC LIMIT ?", chat.id, *wargs, *sargs, mg, n)
    medals = [x.strip() for x in (await C.S("top", "medals")).split(",") if x.strip()]
    ph = dict(group=H.escape(chat.title or ""), period=await C.T("top", pk, lang), game=await filter_name(flt, lang))
    lines = [await C.T("top", "title", lang, **ph)]
    rows = [r for r in rows if r[1] > 0]  # فقط کسایی که حداقل یه برد دارن
    for i, (uid, w, c, name, un) in enumerate(rows):
        nm = H.escape(name or f"#{uid}")
        lines.append(await C.T("top", "row", lang, medal=medals[i] if i < len(medals) else f"{i + 1}.", name=nm, username=f"@{un}" if un else "",
                               mention=f'<a href="tg://user?id={uid}">{nm}</a>', wins=str(w), games=str(c), rate=str(round(100 * w / c) if c else 0)))
    if not rows:
        lines.append(await C.T("top", "empty", lang))
    foot = await C.T("top", "footer", lang, **ph)
    if foot.strip():
        lines.append("\n" + foot)
    # دکمه‌ها
    prow = []
    for k, (bk, _pk, _s) in PERIODS.items():
        t, c = await C.B("top", bk, lang)
        prow.append(btn(("• " if k == per else "") + t, f"tp:{k}:{fi % len(C.TOP_FILTERS)}", color=await C.C("top", "sel") if k == per else c))
    ft, fc = await C.B("top", "filter", lang, game=await filter_name(flt, lang))
    nxt = (fi + 1) % len(C.TOP_FILTERS)
    return "\n".join(lines), kb([prow, [btn(ft, f"tp:{per}:{nxt}", color=fc)]])


async def personal(user, lang: str) -> str:
    rows = await db.q("SELECT gid, SUM(win), COUNT(*) FROM game_log WHERE user_id=? GROUP BY gid ORDER BY 3 DESC", user.id)
    if not rows:
        return await C.T("top", "pv_title", lang) + await C.T("top", "pv_empty", lang)
    names = {k: v["label"] for k, v in SOLO.items()}
    out = [await C.T("top", "pv_title", lang)]
    for gid, w, c in rows[:25]:
        base = gid[:-4] if gid.endswith("_bot") else gid
        nm = names.get(base) or (("⚔️ " + names.get(base[5:], base[5:])) if base.startswith("duel_") else (await C.label(base, lang) if base in C.REG else base))
        out.append(await C.T("top", "pv_row", lang, game=H.escape(nm) + (" 🤖" if gid.endswith("_bot") else ""), wins=str(w), games=str(c)))
    return "\n".join(out)


async def show(m: Message, lang: str, private: bool):
    if private:
        return await m.reply(await personal(m.from_user, lang))
    text, mk = await board(m.chat, lang)
    await m.bot.send_message(m.chat.id, text, reply_markup=mk, reply_parameters=rp_of(m.message_id),
                             message_thread_id=m.message_thread_id if m.is_topic_message else None)
    await report(m.bot, m.from_user, m.chat, await C.label("top", "fa"), "")


async def start(m, rest, private, lang):  # فراخوانی از کلمه‌ی «جدول»
    await show(m, lang, private)


async def _botname(bot):
    if "u" not in _ME:
        _ME["u"] = ((await bot.me()).username or "").lower()
    return _ME["u"]


@router.message(F.text.startswith("/"))
async def cmd_top(m: Message):
    """/top یا /top@بات (اسم دستورها از پنل عوض میشه)؛ بقیه‌ی دستورها به هندلرهای بعدی میرسن."""
    head = (m.text or "").split(None, 1)[0][1:]
    name, _, at = head.partition("@")
    cmds = {c.strip().lower().lstrip("/") for c in (await C.S("top", "cmds")).replace(" ", ",").split(",") if c.strip()}
    if name.lower() not in cmds or not await C.on("top") or not await db.gb("games_on"):
        raise SkipHandler()
    if at and at.lower() != await _botname(m.bot):
        raise SkipHandler()
    private = m.chat.type == ChatType.PRIVATE
    await show(m, await ctx_lang(private, m.chat.id, m.from_user.id if m.from_user else 0), private)


@router.callback_query(F.data.regexp(r"^tp:[dwa]:\d+$"))
async def cb_top(cb: CallbackQuery):
    _, per, fi = cb.data.split(":")
    chat = cb.message.chat
    lang = await ctx_lang(False, chat.id)
    text, mk = await board(chat, lang, per, int(fi))
    try:
        await cb.message.edit_text(text, reply_markup=mk)
    except Exception:
        pass
    await cb.answer()
