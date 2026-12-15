"""🎰 قرعه‌کشی: «قرعه» یا «قرعه ۳ جایزه» ← از اعضای دیده‌شده‌ی گروه (جدول group_members) برنده انتخاب میشه."""
import asyncio
import html as H
import random
import time

from aiogram.enums import ChatMemberStatus as CMS

import mgcfg as C
from mgcore import is_admin, report
from mg_guess import parse_int

LAST: dict = {}


def _mention(uid, name):
    return f'<a href="tg://user?id={uid}">{H.escape(name or "کاربر")}</a>'


async def start(m, rest, private, lang):
    if private:
        return await m.reply(await C.T("lot", "gonly", lang))
    bot, cid, u = m.bot, m.chat.id, m.from_user
    if await C.O("lot", "admin_only") and not await is_admin(bot, cid, u.id):
        return await m.reply(await C.T("lot", "noadmin", lang))
    now = time.time()
    if not (await is_admin(bot, cid, u.id)) and now - LAST.get(cid, 0) < await C.N("lot", "cd"):
        return
    LAST[cid] = now
    parts = rest.split(None, 1)
    n = 1
    prize = ""
    if parts and parse_int(parts[0]):
        n = parse_int(parts[0])
        prize = parts[1] if len(parts) > 1 else ""
    elif rest:
        prize = rest
    n = max(1, min(await C.NI("lot", "max_winners"), n))
    prize_txt = (await C.T("lot", "prize", lang, prize=H.escape(prize[:100]))) if prize else ""
    thread = m.message_thread_id if m.is_topic_message else None
    await report(bot, u, m.chat, await C.label("lot", "fa"), "", f"🏆 تعداد برنده: {n}" + (f" | 🎁 {H.escape(prize[:100])}" if prize else ""))
    q = "SELECT user_id,name,username FROM group_members WHERE chat_id=?"
    args = [cid]
    days = await C.NI("lot", "days")
    if days:
        q += " AND ts>?"
        args.append(int(time.time()) - days * 86400)
    if await C.O("lot", "exclude_self"):
        q += " AND user_id!=?"
        args.append(u.id)
    from db import db
    cands = [r for r in await db.q(q, *args)]
    if not cands:
        return await m.reply(await C.T("lot", "empty", lang))
    random.shuffle(cands)
    frames = await C.NI("lot", "frames")
    msg = await m.reply(await C.T("lot", "spin", lang, name=H.escape(random.choice(cands)[1] or "…"), prize=prize_txt)) if frames else None
    delay = await C.N("lot", "delay")
    for _ in range(frames):
        await asyncio.sleep(delay)
        try:
            await msg.edit_text(await C.T("lot", "spin", lang, name=H.escape(random.choice(cands)[1] or "…"), prize=prize_txt))
        except Exception:
            pass
    winners = []
    for uid, name, un in cands:  # فقط کسایی که هنوز تو گروهن
        if len(winners) >= n:
            break
        try:
            st = (await bot.get_chat_member(cid, uid)).status
        except Exception:
            continue
        if st in (CMS.LEFT, CMS.KICKED):
            await db.x("DELETE FROM group_members WHERE chat_id=? AND user_id=?", cid, uid)
            continue
        winners.append((uid, name, un))
    if not winners:
        text = await C.T("lot", "empty", lang)
    else:
        rows = []
        for i, (uid, name, un) in enumerate(winners, 1):
            rows.append(await C.T("lot", "row", lang, rank=str(i), mention=_mention(uid, name), name=H.escape(name or ""), username=f"@{un}" if un else ""))
        text = await C.T("lot", "result", lang, winners="\n".join(rows), prize=prize_txt, n=str(len(winners)))
        if len(winners) < n:
            text += await C.T("lot", "few", lang, n=str(len(winners)))
    if msg:
        try:
            return await msg.edit_text(text)
        except Exception:
            pass
    await bot.send_message(cid, text, message_thread_id=thread)
