"""🃏 اونو (UNO): ۲ تا ۱۰ نفر. دست هر نفر تو پیوی ربات (دکمه‌ی کارت‌ها)، صفحه‌ی بازی تو گروه.
قوانین: رنگ/عدد یکی باشه؛ 🚫 رد، 🔄 برعکس (دونفره = رد)، +2، 🌈 جوکر (انتخاب رنگ)، +4. اگه کارتِ قابل‌بازی نداری «کارت بکش»؛
کارتِ کشیده‌شده قابل‌بازی بود می‌تونی بندازی یا رد کنی. اولین نفری که کارتش تموم بشه برنده‌ست.
همه‌ی متن‌ها، نمادها، رنگ دکمه‌ی هر رنگ کارت، مهلت‌ها و ... از پنل قابل‌تنظیمه."""
import asyncio
import logging
import random
import time

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, Message

import mgcfg as C
from db import db
from mgcore import P, bot_username, is_admin, log_game, pm, pop, put, report, token
from ui import btn, is_owner, kb, spawn

log = logging.getLogger("mg.uno")
router = Router()
GAMES: dict = {}   # token -> بازی
ORDER = "rygbw"
KORDER = "0123456789SRDWF"


# ====================== کارت‌ها ======================
def new_deck() -> list:
    d = []
    for c in "rygb":
        d.append(c + "0")
        for k in "123456789SRD":
            d += [c + k] * 2
    d += ["wW"] * 4 + ["wF"] * 4
    random.shuffle(d)
    return d


def playable(code: str, top: str, color: str) -> bool:
    c, k = code[0], code[1]
    return c == "w" or c == color or (top is not None and k == top[1])


def sort_hand(hand: list) -> list:
    return sorted(hand, key=lambda x: (ORDER.index(x[0]), KORDER.index(x[1])))


async def symbols():
    cols = [x.strip() for x in (await C.S("uno", "colors")).split(",")]
    syms = [x.strip() for x in (await C.S("uno", "symbols")).split(",")]
    if len(cols) != 4 or not all(cols):
        cols = ["🔴", "🟡", "🟢", "🔵"]
    if len(syms) != 5 or not all(syms):
        syms = ["🚫", "🔄", "+2", "🌈", "+4"]
    return cols, syms


async def card_txt(code: str) -> str:
    cols, syms = await symbols()
    c, k = code
    sym = {"S": syms[0], "R": syms[1], "D": syms[2], "W": syms[3], "F": syms[4]}.get(k, k)
    return sym if c == "w" else cols[ORDER.index(c)] + sym


async def color_txt(c: str) -> str:
    cols, _ = await symbols()
    return cols["rygb".index(c)] if c in "rygb" else "🌈"


# ====================== نمایش ======================
async def board_view(g):
    lang, cur = g["lang"], g["players"][g["cur"]] if g["state"] == "run" else None
    rows = []
    for i, p in enumerate(g["players"]):
        rows.append(await C.T("uno", "player_row", lang, mark="▶️" if i == g["cur"] else "👤", name=pm(p), cards=str(len(g["hands"].get(p["id"], [])))))
    kw = dict(top=await card_txt(g["top"]), color=await color_txt(g["color"]), players="\n".join(rows), last=g["last"],
              turn=pm(cur) if cur else "")
    ht, hc = await C.B("uno", "hand", lang)
    st, sc = await C.B("uno", "stop", lang)
    return await C.T("uno", "board", lang, **kw), kb([[btn(ht, f"un:{g['token']}:h", color=hc)], [btn(st, f"un:{g['token']}:stop", color=sc)]])


async def hand_view(g, uid):
    lang, tk = g["lang"], g["token"]
    hand = sort_hand(g["hands"].get(uid, []))
    over = g["state"] != "run"
    cur = g["players"][g["cur"]] if not over else None
    mine = cur is not None and cur["id"] == uid
    if over:
        state = await C.T("uno", "st_over", lang)
    elif mine and g["pending"]:
        state = await C.T("uno", "st_color", lang)
    elif mine:
        state = await C.T("uno", "st_drawn" if g["drew"] else "st_turn", lang)
    else:
        state = await C.T("uno", "st_wait", lang, turn=pm(cur))
    text = await C.T("uno", "pv_hand", lang, top=await card_txt(g["top"]), color=await color_txt(g["color"]), n=str(len(hand)), state=state)
    rows = []
    if over:
        return text, None
    if mine and g["pending"]:
        rows.append([btn(await color_txt(c), f"un:{tk}:c{c}", color=await C.C("uno", c)) for c in "rygb"])
        return text, kb(rows)
    row = []
    for code in hand:
        row.append(btn(await card_txt(code), f"un:{tk}:p{code}", color=await C.C("uno", code[0])))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if mine:
        t, c = await C.B("uno", "pass" if g["drew"] else "draw", lang)
        rows.append([btn(t, f"un:{tk}:{'ps' if g['drew'] else 'dr'}", color=c)])
    return text, kb(rows)


async def send_hand(bot, g, uid) -> bool:
    """دست رو برای بازیکن (ادیت یا ارسال تازه). False = نشد (ربات رو بلاک کرده)."""
    text, mk = await hand_view(g, uid)
    mid = g["hmid"].get(uid)
    try:
        if mid:
            await bot.edit_message_text(text, chat_id=uid, message_id=mid, reply_markup=mk)
            return True
    except TelegramBadRequest as e:
        if "not modified" in str(e).lower():
            return True
    except TelegramForbiddenError:
        return False
    try:
        msg = await bot.send_message(uid, text, reply_markup=mk)
        g["hmid"][uid] = msg.message_id
        return True
    except (TelegramForbiddenError, TelegramBadRequest):
        return False


async def refresh(bot, g, uids=()):
    await put(bot, g, *await board_view(g))
    for uid in dict.fromkeys(uids):
        if uid in g["hands"]:
            await send_hand(bot, g, uid)


# ====================== لابی ======================
async def lobby_view(g):
    lang = g["lang"]
    names = "\n".join(f"{i}. {pm(p)}" for i, p in enumerate(g["players"], 1)) or "—"
    jt, jc = await C.B("uno", "join", lang)
    gt, gc = await C.B("uno", "go", lang)
    ct, cc = await C.B("uno", "cancel", lang)
    text = await C.T("uno", "lobby", lang, creator=pm(g["creator"]), players=names, n=str(len(g["players"])), max=str(g["max"]), secs=str(g["secs"]))
    return text, kb([[btn(jt, f"un:{g['token']}:j", color=jc), btn(gt, f"un:{g['token']}:go", color=gc)], [btn(ct, f"un:{g['token']}:x", color=cc)]])


async def try_dm(bot, uid, text) -> bool:
    try:
        await bot.send_message(uid, text)
        return True
    except (TelegramForbiddenError, TelegramBadRequest):
        return False


async def start(m, rest, private, lang):
    if private:
        return await m.reply(await C.T("uno", "gonly", lang))
    if any(g["chat"] == m.chat.id for g in GAMES.values()):
        return await m.reply(await C.T("uno", "busy", lang))
    u = m.from_user
    g = dict(gid="uno", chat=m.chat.id, chat_obj=m.chat, thread=m.message_thread_id if m.is_topic_message else None, lang=lang, mid=None,
             reply=m.message_id, token=token(), state="lobby", creator=P(u), players=[], hands={}, hmid={}, deck=[], disc=[], top=None,
             color="r", cur=0, dir=1, drew=False, drawn=None, pending=None, strikes={}, last="", stamp=0, lock=asyncio.Lock(),
             max=await C.NI("uno", "max_players"), secs=await C.NI("uno", "join_secs"))
    if await try_dm(m.bot, u.id, await C.T("uno", "pv_joined", lang)):  # سازنده فقط وقتی پیوی بازه خودکار وارد میشه
        g["players"].append(P(u))
    GAMES[g["token"]] = g
    await put(m.bot, g, *await lobby_view(g))
    await report(m.bot, u, m.chat, await C.label("uno", "fa"), "لابی باز")
    spawn(lobby_expire(m.bot, g))


async def lobby_expire(bot, g):
    await asyncio.sleep(g["secs"])
    if g["state"] != "lobby" or g["token"] not in GAMES:
        return
    if len(g["players"]) >= 2:
        await begin(bot, g)
    else:
        GAMES.pop(g["token"], None)
        g["state"] = "over"
        await put(bot, g, await C.T("uno", "expired", g["lang"]), None)


async def add_player(bot, g, user) -> str:
    """'ok' | 'in' | 'full'."""
    if any(p["id"] == user.id for p in g["players"]):
        return "in"
    if len(g["players"]) >= g["max"]:
        return "full"
    g["players"].append(P(user))
    await put(bot, g, *await lobby_view(g))
    if len(g["players"]) >= g["max"]:
        spawn(begin(bot, g))
    return "ok"


# ====================== شروع بازی ======================
async def begin(bot, g):
    async with g["lock"]:
        if g["state"] != "lobby":
            return
        g["state"] = "run"
        lang = g["lang"]
        random.shuffle(g["players"])
        g["deck"] = new_deck()
        n = await C.NI("uno", "start_cards")
        for p in g["players"]:
            g["hands"][p["id"]] = [g["deck"].pop() for _ in range(n)]
        while True:  # کارت اول میز: عدد (نه ویژه)
            c = g["deck"].pop()
            if c[0] != "w" and c[1] in "0123456789":
                g["top"], g["color"] = c, c[0]
                g["disc"] = [c]
                break
            g["deck"].insert(0, c)
        g["last"] = await C.T("uno", "ev_start", lang)
        dead = [p for p in g["players"] if not await send_hand(bot, g, p["id"])]
        for p in dead:  # پیوی بلاکه؛ از بازی حذف
            g["players"].remove(p)
            g["hands"].pop(p["id"], None)
        if len(g["players"]) < 2:
            GAMES.pop(g["token"], None)
            g["state"] = "over"
            return await put(bot, g, await C.T("uno", "expired", lang), None)
        g["cur"], g["stamp"] = 0, 1
        await refresh(bot, g, [g["players"][0]["id"]])
        spawn(watch(bot, g["token"], g["stamp"]))


# ====================== منطق بازی ======================
def draw_cards(g, n) -> list:
    out = []
    for _ in range(n):
        if not g["deck"]:
            rest = g["disc"][:-1]
            g["disc"] = g["disc"][-1:]
            random.shuffle(rest)
            g["deck"] = rest
        if not g["deck"]:
            break
        out.append(g["deck"].pop())
    return out


def advance(g, steps=1):
    g["cur"] = (g["cur"] + g["dir"] * steps) % len(g["players"])
    g["drew"], g["drawn"], g["pending"] = False, None, None
    g["stamp"] += 1


def nxt(g, steps=1) -> int:
    return (g["cur"] + g["dir"] * steps) % len(g["players"])


async def win(bot, g, winner, key="win"):
    g["state"] = "over"
    GAMES.pop(g["token"], None)
    await put(bot, g, await C.T("uno", key, g["lang"], winner=pm(winner)), None)
    for p in g["players"]:
        await send_hand(bot, g, p["id"])
    await log_game(g["chat"], "uno", [(p["id"], 1 if p["id"] == winner["id"] else 0, 0) for p in g["players"]])


async def play(bot, g, uid, code, color=None):
    """کارت انداخت (با رنگ انتخابی برای جوکر). فراخوانی با قفل بازی."""
    lang, me = g["lang"], g["players"][g["cur"]]
    hand = g["hands"][uid]
    hand.remove(code)
    g["disc"].append(code)
    g["top"] = code
    g["color"] = color or code[0]
    k = code[1]
    ev = [await C.T("uno", "ev_play", lang, user=pm(me), card=await card_txt(code))]
    touched = [uid]
    if code[0] == "w":
        ev.append(await C.T("uno", "ev_color", lang, color=await color_txt(g["color"])))
    if not hand:
        g["last"] = "\n".join(ev)
        return await win(bot, g, me)
    if len(hand) == 1:
        ev.append(await C.T("uno", "ev_uno", lang, user=pm(me)))
    steps = 1
    victim = g["players"][nxt(g)]
    if k == "S":
        ev.append(await C.T("uno", "ev_skip", lang, user=pm(victim)))
        steps = 2
    elif k == "R":
        g["dir"] *= -1
        ev.append(await C.T("uno", "ev_rev", lang))
        if len(g["players"]) == 2:
            steps = 2
    elif k in "DF":
        n = 2 if k == "D" else 4
        g["hands"][victim["id"]] += draw_cards(g, n)
        ev.append(await C.T("uno", "ev_draw_n", lang, user=pm(victim), n=str(n)))
        touched.append(victim["id"])
        steps = 2
    g["strikes"][uid] = 0
    advance(g, steps)
    g["last"] = "\n".join(ev)
    touched.append(g["players"][g["cur"]]["id"])
    await refresh(bot, g, touched)
    spawn(watch(bot, g["token"], g["stamp"]))


async def do_draw(bot, g, uid):
    lang, me = g["lang"], g["players"][g["cur"]]
    cards = draw_cards(g, 1)
    if not cards:  # دسته تموم شده
        g["last"] = await C.T("uno", "ev_pass", lang, user=pm(me))
        advance(g)
        return await refresh(bot, g, [uid, g["players"][g["cur"]]["id"]])
    g["hands"][uid] += cards
    g["strikes"][uid] = 0
    g["last"] = await C.T("uno", "ev_draw", lang, user=pm(me))
    if playable(cards[0], g["top"], g["color"]):
        g["drew"], g["drawn"] = True, cards[0]
        g["stamp"] += 1
        await refresh(bot, g, [uid])
        spawn(watch(bot, g["token"], g["stamp"]))
    else:  # کارت قابل‌بازی نبود: نوبت خودکار رد میشه
        advance(g)
        await refresh(bot, g, [uid, g["players"][g["cur"]]["id"]])
        spawn(watch(bot, g["token"], g["stamp"]))


async def watch(bot, tk, stamp):
    g = GAMES.get(tk)
    if not g:
        return
    await asyncio.sleep(await C.NI("uno", "turn_secs"))
    g = GAMES.get(tk)
    if not g or g["state"] != "run" or g["stamp"] != stamp:
        return
    async with g["lock"]:
        if g["state"] != "run" or g["stamp"] != stamp:
            return
        lang, me = g["lang"], g["players"][g["cur"]]
        uid = me["id"]
        g["strikes"][uid] = g["strikes"].get(uid, 0) + 1
        if g["strikes"][uid] >= 2:  # دو بار پشت‌سرهم دیر کرد: حذف
            g["deck"] = g["deck"] + g["hands"].pop(uid, [])
            random.shuffle(g["deck"])
            i = g["cur"]
            g["players"].pop(i)
            ev = await C.T("uno", "ev_kick", lang, user=pm(me))
            if len(g["players"]) == 1:
                g["last"] = ev
                return await win(bot, g, g["players"][0], "lonely")
            g["cur"] = i % len(g["players"]) if g["dir"] == 1 else (i - 1) % len(g["players"])
            g["drew"], g["drawn"], g["pending"] = False, None, None
            g["stamp"] += 1
            g["last"] = ev
        else:
            if not g["drew"]:
                g["hands"][uid] += draw_cards(g, 1)
            g["last"] = await C.T("uno", "ev_timeout", lang, user=pm(me))
            advance(g)
        await refresh(bot, g, [uid, g["players"][g["cur"]]["id"]])
        spawn(watch(bot, g["token"], g["stamp"]))


# ====================== دکمه‌ها ======================
@router.callback_query(F.data.regexp(r"^un:\w+:(j|go|x|h|stop|dr|ps|p[rygbw][0-9SRDWF]|c[rygb])$"))
async def cb_uno(cb: CallbackQuery):
    _, tk, a = cb.data.split(":")
    g = GAMES.get(tk)
    bot, u = cb.bot, cb.from_user
    if not g:
        return await pop(cb, await C.T("uno", "p_over", "fa"))
    lang = g["lang"]
    in_game = any(p["id"] == u.id for p in g["players"])
    boss = u.id == g["creator"]["id"] or is_owner(u.id)
    # ---- لابی ----
    if a in ("j", "go", "x"):
        if g["state"] != "lobby":
            return await pop(cb, await C.T("uno", "p_over", lang))
        if a == "x":
            if not (boss or await is_admin(bot, g["chat"], u.id)):
                return await pop(cb, await C.T("uno", "p_nocancel", lang))
            GAMES.pop(tk, None)
            g["state"] = "over"
            await cb.answer()
            return await put(bot, g, await C.T("uno", "cancelled", lang), None)
        if a == "go":
            if not (boss or await is_admin(bot, g["chat"], u.id)):
                return await pop(cb, await C.T("uno", "p_nocancel", lang))
            if len(g["players"]) < 2:
                return await pop(cb, await C.T("uno", "p_min2", lang))
            await cb.answer("🃏")
            return await begin(bot, g)
        if in_game:
            return await pop(cb, await C.T("uno", "p_in", lang), False)
        if not await try_dm(bot, u.id, await C.T("uno", "pv_joined", lang)):
            link = f"https://t.me/{await bot_username(bot)}?start=unoj_{tk}"
            try:
                return await cb.answer(strip(await C.T("uno", "p_start_pm", lang)), url=link)
            except Exception:
                return await pop(cb, await C.T("uno", "p_start_pm", lang))
        res = await add_player(bot, g, u)
        return await pop(cb, await C.T("uno", {"ok": "p_joined", "in": "p_in", "full": "p_full"}[res], lang), False)
    # ---- بازی در جریان ----
    if g["state"] != "run":
        return await pop(cb, await C.T("uno", "p_over", lang))
    if a == "stop":
        if not (boss or await is_admin(bot, g["chat"], u.id)):
            return await pop(cb, await C.T("uno", "p_nocancel", lang))
        g["state"] = "over"
        GAMES.pop(tk, None)
        await cb.answer()
        await put(bot, g, await C.T("uno", "ended", lang), None)
        for p in g["players"]:
            await send_hand(bot, g, p["id"])
        return
    if not in_game:
        return await pop(cb, await C.T("uno", "p_notplayer", lang))
    if a == "h":
        ok = await send_hand(bot, g, u.id)
        return await pop(cb, await C.T("uno", "p_hand_sent" if ok else "p_start_pm", lang), False)
    async with g["lock"]:
        if g["state"] != "run":
            return await pop(cb, await C.T("uno", "p_over", lang))
        cur = g["players"][g["cur"]]
        if cur["id"] != u.id:
            await pop(cb, await C.T("uno", "p_notturn", lang), False)
            return await send_hand(bot, g, u.id)  # دستش بروز بشه
        hand = g["hands"][u.id]
        if a == "dr":
            if g["drew"] or g["pending"]:
                return await cb.answer()
            await cb.answer()
            return await do_draw(bot, g, u.id)
        if a == "ps":
            if not g["drew"]:
                return await cb.answer()
            await cb.answer()
            g["last"] = await C.T("uno", "ev_pass", lang, user=pm(cur))
            advance(g)
            await refresh(bot, g, [u.id, g["players"][g["cur"]]["id"]])
            return spawn(watch(bot, tk, g["stamp"]))
        if a[0] == "c":  # انتخاب رنگ بعد از جوکر
            if not g["pending"]:
                return await cb.answer()
            code, g["pending"] = g["pending"], None
            await cb.answer()
            return await play(bot, g, u.id, code, a[1])
        code = a[1:]  # p<کارت>
        if code not in hand:
            await cb.answer()
            return await send_hand(bot, g, u.id)
        if g["pending"] or (g["drew"] and code != g["drawn"]) or not playable(code, g["top"], g["color"]):
            return await pop(cb, await C.T("uno", "p_cant", lang), False)
        if code[0] == "w":
            g["pending"] = code
            await cb.answer()
            return await send_hand(bot, g, u.id)
        await cb.answer()
        await play(bot, g, u.id, code)


def strip(s):
    from utils import strip_tags
    return strip_tags(s)[:190]


@router.message(F.text.startswith("/start unoj_"), F.chat.type == ChatType.PRIVATE)
async def start_join(m: Message):
    """لینک عمیق دکمه‌ی «شرکت» تو گروه: کاربر پیوی ربات رو باز و استارت می‌کنه؛ همین‌جا به بازی اضافه میشه."""
    tk = (m.text or "").split("unoj_", 1)[1].strip().split()[0]
    g = GAMES.get(tk)
    u = m.from_user
    await db.add_user(u)
    from i18n import ctx_lang
    lang = await ctx_lang(True, m.chat.id, u.id)
    if not g or g["state"] != "lobby":
        return await m.answer(await C.T("uno", "pv_over", lang))
    res = await add_player(m.bot, g, u)
    await m.answer(await C.T("uno", "pv_joined" if res in ("ok", "in") else "p_full", g["lang"]))
