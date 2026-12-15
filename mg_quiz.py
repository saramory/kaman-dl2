"""🧠 کوییز: سؤال‌های چندگزینه‌ای با نظرسنجی کوییزِ خودِ تلگرام؛ بانک سؤال از پنل (🎮 بازی‌ها ← بازی‌های جدید ← 🧠 کوییز) مدیریت میشه."""
import asyncio
import html as H
import json
import logging
import random
import re
import time
from collections import deque

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import PollAnswer

import mgcfg as C
from db import db
from mgcore import P, is_admin, log_game, pm, put, report
from mg_guess import parse_int

log = logging.getLogger("mg.quiz")
router = Router()
SESS: dict = {}     # chat_id -> کوییز در جریان
POLLS: dict = {}    # poll_id -> (chat_id, سؤال، شماره)
RECENT: dict = {}   # chat_id -> آخرین سؤال‌های پرسیده‌شده (تکرار نشن)
LAST: dict = {}
MARK_OK = ("✅", "☑️", "✔️", "*")


# ====================== بانک سؤال ======================
def parse_blocks(raw: str):
    """متن → (لیست سؤال‌های معتبر، لیست خطاها).
    هر بلوک (با خط خالی جدا میشن): خط اول = سؤال؛ خط‌های بعد = گزینه‌ها؛ گزینه‌ی درست با ✅ یا * (اول یا آخر خط)؛
    خطی که با «توضیح:» یا 💡 شروع بشه = توضیح (اختیاری)."""
    out, errs = [], []
    for bi, block in enumerate(re.split(r"\n\s*\n", (raw or "").strip()), 1):
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        q, opts, ans, expl = lines[0], [], None, ""
        for l in lines[1:]:
            if l.startswith(("توضیح:", "توضیح :", "💡")):
                expl = re.sub(r"^(توضیح\s*:|💡)\s*", "", l).strip()
                continue
            ok = False
            for mk in MARK_OK:
                if l.endswith(mk):
                    l, ok = l[:-len(mk)].strip(), True
                    break
                if l.startswith(mk):
                    l, ok = l[len(mk):].strip(), True
                    break
            if not l:
                continue
            if ok:
                if ans is not None:
                    errs.append(f"بلوک {bi}: بیشتر از یه گزینه‌ی درست علامت خورده.")
                    ans = -1
                else:
                    ans = len(opts)
            opts.append(l[:100])
        if ans == -1:
            continue
        if len(q) > 250:
            errs.append(f"بلوک {bi}: سؤال بیشتر از ۲۵۰ کاراکتره.")
        elif not (2 <= len(opts) <= 10):
            errs.append(f"بلوک {bi}: تعداد گزینه‌ها باید ۲ تا ۱۰ باشه.")
        elif ans is None:
            errs.append(f"بلوک {bi}: گزینه‌ی درست رو با ✅ یا * مشخص کن.")
        else:
            out.append(dict(q=q, opts=opts, ans=ans, expl=expl[:190]))
    return out, errs


async def bank_add(items) -> int:
    for it in items:
        await db.x("INSERT INTO quiz_bank(q,opts,ans,expl,active) VALUES(?,?,?,?,1)", it["q"], json.dumps(it["opts"], ensure_ascii=False), it["ans"], it["expl"])
    return len(items)


def _row(r):
    return dict(id=r[0], q=r[1], opts=json.loads(r[2] or "[]"), ans=r[3], expl=r[4] or "", active=r[5])


async def bank_get(qid: int):
    r = await db.one("SELECT id,q,opts,ans,expl,active FROM quiz_bank WHERE id=?", qid)
    return _row(r) if r else None


async def bank_list(offset=0, limit=8):
    rows = await db.q("SELECT id,q,opts,ans,expl,active FROM quiz_bank ORDER BY id DESC LIMIT ? OFFSET ?", limit, offset)
    total = (await db.one("SELECT COUNT(*) FROM quiz_bank"))[0]
    return [_row(r) for r in rows], total


SEED = """ بزرگ‌ترین سیاره‌ی منظومه‌ی شمسی کدام است؟
زحل
مشتری ✅
نپتون
زمین

پایتخت ژاپن کدام شهر است؟
اوزاکا
کیوتو
توکیو ✅
یوکوهاما

حاصل ۷ × ۸ چند است؟
۵۴
۶۳
۵۶ ✅
۴۸

نماد شیمیایی «Au» مربوط به کدام عنصر است؟
نقره
طلا ✅
آهن
مس

شاهنامه اثر کدام شاعر است؟
سعدی
فردوسی ✅
حافظ
مولوی

بزرگ‌ترین اقیانوس جهان کدام است؟
اطلس
هند
آرام ✅
منجمد شمالی

مجموع زاویه‌های داخلی هر مثلث چند درجه است؟
۹۰
۱۸۰ ✅
۲۷۰
۳۶۰

سریع‌ترین حیوان خشکی کدام است؟
شیر
یوزپلنگ ✅
اسب
غزال

رمان «بوف کور» نوشته‌ی کیست؟
جلال آل‌احمد
بزرگ علوی
صادق هدایت ✅
صمد بهرنگی

بلندترین قله‌ی ایران کدام است؟
علم‌کوه
دماوند ✅
سبلان
زردکوه

کدام سیاره به «سیاره‌ی سرخ» معروف است؟
زهره
عطارد
مریخ ✅
مشتری

اولین انسانی که پا روی ماه گذاشت کیست؟
یوری گاگارین
نیل آرمسترانگ ✅
باز آلدرین
ژان‌لوک پیکار

گاز اصلی تشکیل‌دهنده‌ی هوای زمین کدام است؟
اکسیژن
دی‌اکسید کربن
نیتروژن ✅
آرگون

در شطرنج کدام مهره با حرکت «L» شکل جلو می‌رود؟
فیل
اسب ✅
رخ
وزیر

نقاشی «مونالیزا» اثر کدام هنرمند است؟
پابلو پیکاسو
لئوناردو داوینچی ✅
ونسان ون‌گوگ
میکل‌آنژ

یک تیم فوتبال چند بازیکن در زمین دارد؟
۱۰
۹
۱۱ ✅
۱۲

بلندترین قله‌ی جهان کدام است؟
کی‌تو
اورست ✅
کانچن‌جونگا
دماوند

ماه اول سال شمسی کدام است؟
اردیبهشت
فروردین ✅
مهر
دی

کتاب «قانون در طب» نوشته‌ی کدام دانشمند است؟
زکریای رازی
ابوریحان بیرونی
ابن‌سینا ✅
خیام

خلیج فارس در کدام سمت ایران قرار دارد؟
شمال
شرق
جنوب ✅
غرب
"""


async def seed():
    """بار اول (فقط یه بار) چند سؤال نمونه ریخته میشه تا کوییز از همون اول کار کنه؛ بعدش هر چی اونر پاک کنه برنمی‌گرده."""
    if db.cache.get("quiz_seeded") or (await db.one("SELECT COUNT(*) FROM quiz_bank"))[0]:
        await db.set("quiz_seeded", "1")
        return
    items, _ = parse_blocks(SEED.strip())
    await bank_add(items)
    await db.set("quiz_seeded", "1")


# ====================== اجرای کوییز ======================
async def pick_questions(chat_id: int, n: int):
    rows = [_row(r) for r in await db.q("SELECT id,q,opts,ans,expl,active FROM quiz_bank WHERE active=1")]
    random.shuffle(rows)
    seen = RECENT.setdefault(chat_id, deque(maxlen=60))
    fresh = [r for r in rows if r["id"] not in seen]
    chosen = (fresh + [r for r in rows if r["id"] in seen])[:n]
    for r in chosen:
        seen.append(r["id"])
    return chosen


async def start(m, rest, private, lang):
    cid, u, bot = m.chat.id, m.from_user, m.bot
    if cid in SESS:
        return await m.reply(await C.T("quiz", "busy", lang))
    if await C.O("quiz", "admin_only") and not private and not await is_admin(bot, cid, u.id):
        return await m.reply(await C.T("quiz", "noadmin", lang))
    now = time.time()
    if now - LAST.get(cid, 0) < await C.N("quiz", "cd") and not await is_admin(bot, cid, u.id):
        return
    n = parse_int(rest.split()[0]) if rest.split() else None
    n = max(1, min(int(C.NUMS[("quiz", "n")][1]), n)) if n else await C.NI("quiz", "n")
    qs = await pick_questions(cid, n)
    if not qs:
        return await m.reply(await C.T("quiz", "empty", lang))
    LAST[cid] = now
    s = dict(chat=cid, thread=m.message_thread_id if m.is_topic_message else None, lang=lang, qs=qs, scores={}, cur=None, stop=False)
    SESS[cid] = s
    await report(bot, u, m.chat, await C.label("quiz", "fa"), "", f"❓ تعداد سؤال: {len(qs)}")
    asyncio.create_task(run(bot, s, m.message_id))


async def run(bot, s, reply_to):
    cid, lang, qs = s["chat"], s["lang"], s["qs"]
    secs = await C.NI("quiz", "secs")
    try:
        await bot.send_message(cid, await C.T("quiz", "start", lang, n=str(len(qs)), secs=str(secs), bonus=str(await C.NI("quiz", "bonus"))),
                               message_thread_id=s["thread"])
        for i, q in enumerate(qs, 1):
            title = (await C.T("quiz", "q_title", lang, i=str(i), n=str(len(qs)), q=q["q"]))[:300]
            try:
                pm_ = await bot.send_poll(cid, title, [o[:100] for o in q["opts"]], type="quiz", correct_option_id=q["ans"], is_anonymous=False,
                                          open_period=secs, explanation=(q["expl"] or None), message_thread_id=s["thread"])
            except TelegramBadRequest as e:
                log.warning("quiz poll failed (q=%s): %s", q["id"], e)
                continue
            s["cur"] = dict(first=None, n=0, q=q)
            POLLS[pm_.poll.id] = (cid, s, i)
            await asyncio.sleep(secs + 1.5)
            POLLS.pop(pm_.poll.id, None)
            cur, s["cur"] = s["cur"], None
            if await C.O("quiz", "show_answer"):
                ans = H.escape(q["opts"][q["ans"]])
                if cur["first"]:
                    t = await C.T("quiz", "answer", lang, answer=ans, first=pm(cur["first"]))
                else:
                    t = await C.T("quiz", "answer_none", lang, answer=ans)
                await bot.send_message(cid, t, message_thread_id=s["thread"])
            if i < len(qs):
                await asyncio.sleep(await C.NI("quiz", "pause"))
        await finish(bot, s)
    except TelegramForbiddenError:
        pass
    except Exception:
        log.exception("quiz crashed")
    finally:
        SESS.pop(cid, None)


async def finish(bot, s):
    lang = s["lang"]
    ranked = sorted(s["scores"].values(), key=lambda x: (-x["pts"], -x["correct"]))
    medals = ((await db.get("mg_top_s_medals")) or "🥇,🥈,🥉").split(",")
    rows, winners = [], []
    top = ranked[0]["pts"] if ranked else 0
    for i, e in enumerate(ranked[:15]):
        medal = medals[i].strip() if i < len(medals) else f"{i + 1}."
        rows.append(await C.T("quiz", "row", lang, medal=medal, name=H.escape(e["name"]), pts=str(e["pts"]), correct=str(e["correct"])))
    winners = [e for e in ranked if top > 0 and e["pts"] == top]
    wtxt = "، ".join(pm(P_(e)) for e in winners) if winners else await C.T("quiz", "nowin", lang)
    await bot.send_message(s["chat"], await C.T("quiz", "board", lang, rows="\n".join(rows) or await C.T("quiz", "nowin", lang), winner=wtxt),
                           message_thread_id=s["thread"])
    await log_game(s["chat"], "quiz", [(uid, 1 if e["pts"] == top and top > 0 else 0, e["pts"]) for uid, e in s["scores"].items()])


def P_(e):
    return dict(id=e["id"], name=e["name"], un="", bot=False)


@router.poll_answer()
async def on_poll_answer(pa: PollAnswer):
    info = POLLS.get(pa.poll_id)
    if not info or not pa.user:
        return
    cid, s, i = info
    cur = s.get("cur")
    if not cur:
        return
    u = pa.user
    e = s["scores"].setdefault(u.id, dict(id=u.id, name=u.full_name or "کاربر", pts=0, correct=0))
    if cur["q"]["ans"] in (pa.option_ids or []):
        e["pts"] += 1
        e["correct"] += 1
        if cur["first"] is None:
            cur["first"] = P(u)
            e["pts"] += await C.NI("quiz", "bonus")
