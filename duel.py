"""دوئل دو نفره و چندنفره برای همه‌ی بازی‌های تلگرام (تاس، دارت، فوتبال، بسکتبال، بولینگ، کازینو).

دو حالت:
  ⚔️ دو نفره  : روی پیام یه نفر ریپلای کن و بنویس «دوئل» یا «دوئل دارت» → اون نفر دکمه‌ی «قبول» رو میزنه.
  👥 چندنفره  : بدون ریپلای بنویس «دوئل تاس» → لابی باز میشه؛ هر کی خواست دکمه‌ی «شرکت می‌کنم» رو میزنه
               (حداقل ۲ نفر). سازنده «شروع» رو میزنه یا بعد از چند ثانیه خودکار شروع میشه.

هر نفر ایموجی بازی رو می‌اندازه (عدد رو خودِ تلگرام رندوم میده)؛ بالاترین امتیاز برنده‌ست.
اگه چند نفر بالاترین امتیاز رو مشترک بیارن، فقط همون‌ها دوباره می‌اندازن (تا ۳ دور).

تنظیمات از پنل ← 🎮 بازی‌ها: روشن/خاموش دوئل، حداکثر بازیکن، مهلت پیوستن، متن برنده.
وضعیت دوئل‌های باز تو حافظه‌ست (با ری‌استارت بات دوئل‌های باز لغو میشن).
"""
import asyncio
import html as H
import logging
import secrets
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery

from db import db
from games import ANON_ADMIN, GAME_NAMES, GAMES, build_text, get_cfg, label_of
from i18n import ctx_lang, tr
from mgcore import report as game_report, who_line
from ui import btn, is_owner, kb, rp_of, spawn
from utils import fill, norm_text

log = logging.getLogger("duel")
router = Router()

DUEL_WORDS = {"دوئل", "دوعل", "دوئیل", "دوییل", "duel"}
DEFAULT_WIN = "🏆 {username} برنده‌ی دوئل {emoji} {game} شد!"
MAX_ROUNDS = 3        # بعد از چند دورِ مساوی، دوئل بی‌برنده تموم میشه
MAX_OPEN_PER_CHAT = 3  # حداکثر دوئل باز هم‌زمان تو هر گروه

DUELS: dict = {}  # token -> state


# ====================== امتیازدهی ======================
def score_of(gid: str, v: int) -> int:
    """امتیاز یه پرتاب (بالاتر = بهتر). ایموجی‌های ۱..۶ و ۱..۵ همون عدد؛ کازینو از روی سه قرقره."""
    if gid != "slot":
        return v
    d = [(v - 1) % 4, ((v - 1) // 4) % 4, ((v - 1) // 16) % 4]  # ۰=BAR ۱=انگور ۲=لیمو ۳=هفت (۷)
    sevens = d.count(3)
    if len(set(d)) == 1:
        return 10 + d[0]               # سه‌تا یکسان؛ ۷۷۷ بهترین (۱۳)
    if len(set(d)) == 2:
        pair = max(set(d), key=d.count)
        return 4 + (1 if pair == 3 else 0)  # دوتا یکسان
    return sevens                     # هیچی؛ فقط تعداد هفت


# ====================== کمکی ======================
def pname(u) -> str:
    return f'<a href="tg://user?id={u.id}">{H.escape(u.full_name or "کاربر")}</a>'


def parse_duel(text_norm: str, cfg: dict):
    """«دوئل» → تاس | «دوئل دارت» → دارت | چیز دیگه → None."""
    toks = text_norm.split()
    if not toks or toks[0] not in DUEL_WORDS:
        return None
    rest = " ".join(toks[1:])
    if not rest:
        return "dice"
    for gid, c in cfg.items():
        names = {norm_text(w) for w in c["words"]} | {norm_text(GAMES[gid]["label"]), norm_text(c.get("label") or ""), norm_text(GAMES[gid]["emoji"])} | {norm_text(v) for v in GAME_NAMES.get(gid, {}).values()}
        if rest in names and c["on"]:
            return gid
    return None


async def dt(key: str, lang: str, **kw) -> str:
    """متن قابل‌ویرایش دوئل (پنل ← 🎮 بازی‌ها ← ⚔️ متن‌ها و دکمه‌های دوئل) با جایگذاری {کلید}ها."""
    return fill(await tr(key, lang), extra={"{" + k + "}": v for k, v in kw.items()})


async def game_vars(d: dict) -> dict:
    g = GAMES[d["gid"]]
    return dict(emoji=g["emoji"], game=await label_of(d["gid"], d.get("lang", "fa")))


async def lobby_text(d: dict) -> str:
    names = "\n".join(f"{i}. {pname(p)}" for i, p in enumerate(d["players"], 1))
    return await dt("duel_lobby", d["lang"], creator=pname(d["creator"]), players=names, n=str(len(d["players"])),
                    max=str(d["max"]), secs=str(d["secs"]), **await game_vars(d))


async def lobby_kb(token: str, lang: str):
    g = db.get
    return kb([[btn(await tr("duel_b_join", lang), f"du:join:{token}", color=await g("duel_c_join")),
                btn(await tr("duel_b_go", lang), f"du:go:{token}", color=await g("duel_c_go"))],
               [btn(await tr("duel_b_cancel", lang), f"du:no:{token}", color=await g("duel_c_cancel"))]])


async def challenge_kb(token: str, lang: str):
    g = db.get
    return kb([[btn(await tr("duel_b_accept", lang), f"du:acc:{token}", color=await g("duel_c_accept")),
                btn(await tr("duel_b_decline", lang), f"du:no:{token}", color=await g("duel_c_decline"))]])


async def edit(bot: Bot, d: dict, text: str, markup=None):
    try:
        await bot.edit_message_text(text, chat_id=d["chat"].id, message_id=d["mid"], reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            log.info("duel edit failed: %s", e)
    except TelegramForbiddenError:
        pass


def close(token: str):
    DUELS.pop(token, None)


# ====================== شروع از پیام ======================
async def maybe_duel(m, text: str, private: bool) -> bool:
    """اگه متن «دوئل ...» بود دوئل رو باز می‌کنه. True = پیام مصرف شد."""
    if not await db.gb("duel_on") or not await db.gb("games_on"):
        return False
    t = norm_text(text)
    if not t or t.split()[0] not in DUEL_WORDS:
        return False
    cfg = await get_cfg()
    gid = parse_duel(t, cfg)
    if not gid:
        return False
    u = m.from_user
    if not u or u.id == ANON_ADMIN:
        return False
    if private:
        await m.reply(await tr("duel_pv", await ctx_lang(True, m.chat.id, u.id)))
        return True
    crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
    if crow and not crow[0]:
        return False
    mine = [d for d in DUELS.values() if d["chat"].id == m.chat.id]
    if any(d["creator"].id == u.id for d in mine):
        return True  # همین الان یه دوئل باز داره
    lang = await ctx_lang(False, m.chat.id)
    if len(mine) >= MAX_OPEN_PER_CHAT:
        await m.reply(await tr("duel_busy", lang))
        return True
    rt = m.reply_to_message
    target = rt.from_user if (rt and rt.from_user and not rt.from_user.is_bot and rt.from_user.id not in (u.id, ANON_ADMIN)) else None
    secs = await db.gi("duel_join_secs", 10, 600)
    token = secrets.token_urlsafe(5)[:6]
    d = dict(gid=gid, chat=m.chat, creator=u, players=[u], target=target, state="open", max=await db.gi("duel_max_players", 2, 20),
             secs=secs, thread=m.message_thread_id if m.is_topic_message else None, mid=None, ts=time.time(), lang=lang)
    if target:
        d["max"] = 2
        text = await dt("duel_invite", lang, creator=pname(u), target=pname(target), secs=str(secs), **await game_vars(d))
        markup = await challenge_kb(token, lang)
    else:
        text, markup = await lobby_text(d), await lobby_kb(token, lang)
    try:
        msg = await m.bot.send_message(m.chat.id, text, reply_markup=markup, reply_parameters=rp_of(m.message_id),
                                       message_thread_id=d["thread"])
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("duel open failed in %s: %s", m.chat.id, e)
        return True
    d["mid"] = msg.message_id
    DUELS[token] = d
    spawn(expire(m.bot, token))
    spawn(game_report(m.bot, u, m.chat, f"{GAMES[gid]['emoji']} {await label_of(gid)}", "دوئل مستقیم" if target else "دوئل باز (لابی)",
                      who_line("🎯 حریف", target) if target else ""))
    return True


async def expire(bot: Bot, token: str):
    """مهلت پیوستن تموم شد: لابی با ≥۲ نفر خودکار شروع میشه؛ وگرنه لغو."""
    d = DUELS.get(token)
    if not d:
        return
    await asyncio.sleep(d["secs"])
    d = DUELS.get(token)
    if not d or d["state"] != "open":
        return
    if len(d["players"]) >= 2:
        await start(bot, token)
    else:
        close(token)
        await edit(bot, d, await tr("duel_expired", d["lang"]))


# ====================== دکمه‌ها ======================
@router.callback_query(F.data.regexp(r"^du:(join|go|acc|no):[\w-]+$"))
async def cb_duel(cb: CallbackQuery):
    _, act, token = cb.data.split(":")
    d = DUELS.get(token)
    if not d or d["state"] != "open":
        return await cb.answer(await tr("duel_p_over", await ctx_lang(False, cb.message.chat.id)), show_alert=True)
    u, bot, lang = cb.from_user, cb.bot, d["lang"]
    creator_or_owner = u.id == d["creator"].id or is_owner(u.id)
    if act == "no":
        if not (creator_or_owner or (d["target"] and u.id == d["target"].id)):
            return await cb.answer(await tr("duel_p_nocancel", lang), show_alert=True)
        close(token)
        await cb.answer()
        return await edit(bot, d, await tr("duel_cancelled", lang) if u.id == d["creator"].id
                          else await dt("duel_declined", lang, user=pname(u)))
    if act == "acc":
        if not d["target"] or u.id != d["target"].id:
            return await cb.answer(await tr("duel_p_notyou", lang), show_alert=True)
        d["players"].append(u)
        await cb.answer("⚔️")
        return await start(bot, token)
    if d["target"]:  # دعوت دونفره؛ join/go نداره
        return await cb.answer()
    if act == "join":
        if any(p.id == u.id for p in d["players"]):
            return await cb.answer(await tr("duel_p_in", lang))
        if len(d["players"]) >= d["max"]:
            return await cb.answer(await tr("duel_p_full", lang), show_alert=True)
        d["players"].append(u)
        await cb.answer(await tr("duel_p_joined", lang))
        if len(d["players"]) >= d["max"]:
            return await start(bot, token)
        return await edit(bot, d, await lobby_text(d), await lobby_kb(token, lang))
    if act == "go":
        if not creator_or_owner:
            return await cb.answer(await tr("duel_p_nostart", lang), show_alert=True)
        if len(d["players"]) < 2:
            return await cb.answer(await tr("duel_p_min2", lang), show_alert=True)
        await cb.answer("⚔️")
        return await start(bot, token)


# ====================== اجرای دوئل ======================
async def start(bot: Bot, token: str):
    d = DUELS.get(token)
    if not d or d["state"] != "open":
        return
    d["state"] = "run"
    try:
        await run_duel(bot, d)
    except Exception:
        log.exception("duel crashed")
        try:
            await bot.send_message(d["chat"].id, await tr("duel_crash", d["lang"]), message_thread_id=d["thread"])
        except Exception:
            pass
    finally:
        close(token)


async def run_duel(bot: Bot, d: dict):
    chat_id, thread, gid, lang = d["chat"].id, d["thread"], d["gid"], d["lang"]
    g = GAMES[gid]
    order = "\n".join(f"{i}. {pname(p)}" for i, p in enumerate(d["players"], 1))
    await edit(bot, d, await dt("duel_started", lang, players=order, **await game_vars(d)))
    alive, rounds, logged, winner, last = list(d["players"]), 0, [], None, []
    while True:
        rounds += 1
        rolls = []
        for p in alive:
            dm = await bot.send_dice(chat_id, emoji=g["emoji"], message_thread_id=thread)
            rolls.append((p, dm.dice.value if dm.dice else 0))
            await asyncio.sleep(0.6)
        await asyncio.sleep(await db.gf("games_delay", 0, 15))  # انیمیشن تموم شه، بعد نتیجه
        last = rolls
        best = max(score_of(gid, v) for _, v in rolls)
        tied = [(p, v) for p, v in rolls if score_of(gid, v) == best]
        board = "\n".join(f"{g['emoji']} {pname(p)}: <b>{v}</b>" for p, v in rolls)
        logged += [(p.id, v, rounds) for p, v in rolls]
        if len(tied) == 1:
            winner = tied[0]
            break
        if rounds >= MAX_ROUNDS:
            break
        alive = [p for p, _ in tied]
        names = "، ".join(pname(p) for p in alive)
        await bot.send_message(chat_id, await dt("duel_retie", lang, board=board, players=names), message_thread_id=thread)
        await asyncio.sleep(1.5)
    board = "\n".join(f"{g['emoji']} {pname(p)}: <b>{v}</b>" for p, v in last)
    if winner:
        tpl = (await db.get("duel_win_text") or "").strip() or DEFAULT_WIN
        win_line = await build_text(tpl, winner[0], d["chat"], gid, winner[1])
        text = f"{board}\n\n{win_line}"
    else:
        text = await dt("duel_nowin", lang, board=board, rounds=str(MAX_ROUNDS))
    try:
        await bot.send_message(chat_id, text, message_thread_id=thread)
    except TelegramBadRequest:  # قالب متن برنده خراب بود؛ پیام ساده
        await bot.send_message(chat_id, f"{board}\n\n🏆 {pname(winner[0])}" if winner else board, message_thread_id=thread)
    now = int(time.time())
    try:
        for uid, v, rd in logged:
            win = 1 if (winner and uid == winner[0].id and rd == rounds) else 0
            await db.x("INSERT INTO game_log(ts,chat_id,user_id,gid,value,win) VALUES(?,?,?,?,?,?)", now, chat_id, uid, "duel_" + gid, v, win)
    except Exception:
        log.exception("duel log insert failed")
