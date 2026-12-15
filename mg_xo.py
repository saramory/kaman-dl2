"""❌⭕ دوز (XO): دونفره با دعوت/لابی، یا با ربات (هوش قابل‌تنظیم). تخته‌ی ۳×۳ با دکمه؛ متن/رنگ/نماد همه از پنل."""
import asyncio
import random

from aiogram import F, Router
from aiogram.types import CallbackQuery

import mgcfg as C
from mgcore import BOT, log_game, pm, pop, put, start_two, token
from ui import btn, kb, spawn

router = Router()
GAMES: dict = {}
LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def win_line(b):
    for a, c, d in LINES:
        if b[a] and b[a] == b[c] == b[d]:
            return b[a], (a, c, d)
    return None


def best_move(b, mark, iq: int):
    """حرکت ربات: با احتمال iq٪ بهترین (minimax)، وگرنه رندوم."""
    empty = [i for i, v in enumerate(b) if not v]
    if not empty:
        return None
    if random.randint(1, 100) > iq:
        return random.choice(empty)
    opp = "o" if mark == "x" else "x"

    def score(bd, turn, depth):
        w = win_line(bd)
        if w:
            return (10 - depth) if w[0] == mark else (depth - 10)
        free = [i for i, v in enumerate(bd) if not v]
        if not free:
            return 0
        res = []
        for i in free:
            bd[i] = turn
            res.append(score(bd, opp if turn == mark else mark, depth + 1))
            bd[i] = None
        return max(res) if turn == mark else min(res)

    scored = []
    for i in empty:
        b[i] = mark
        scored.append((score(b, opp, 1), i))
        b[i] = None
    top = max(s for s, _ in scored)
    return random.choice([i for s, i in scored if s == top])


async def marks(lang):
    (xt, xc), (ot, oc) = await C.B("xo", "x", lang), await C.B("xo", "o", lang)
    return xt, xc, ot, oc


async def render(bot, g, end=None):
    """end = None | ('win', idx, line) | ('draw',) | ('timeout', loser) | ('resign', loser)."""
    lang, pl = g["lang"], g["players"]
    xt, xc, ot, oc = await marks(lang)
    et, ec = await C.B("xo", "empty", lang)
    wc = await C.C("xo", "win")
    win_cells = set(end[2]) if end and end[0] == "win" else set()
    rows = []
    for r in range(3):
        row = []
        for c in range(3):
            i = r * 3 + c
            v = g["board"][i]
            text, color = (xt, xc) if v == "x" else (ot, oc) if v == "o" else (et, ec)
            if i in win_cells:
                color = wc
            row.append(btn(text, "noop2" if end else f"xo:{g['token']}:{i}", color=color))
        rows.append(row)
    kw = dict(xm=xt, om=ot, x=pm(pl[0]), o=pm(pl[1]))
    if end is None:
        turn = pl[g["turn"]]
        rt, rc = await C.B("xo", "resign", lang)
        rows.append([btn(rt, f"xo:{g['token']}:r", color=rc)])
        text = await C.T("xo", "turn", lang, turn=pm(turn), mark=xt if g["turn"] == 0 else ot, **kw)
    elif end[0] == "draw":
        text = await C.T("xo", "draw", lang, **kw)
    elif end[0] == "win":
        text = await C.T("xo", "win", lang, winner=pm(pl[end[1]]), **kw)
    else:
        key = "timeout" if end[0] == "timeout" else "resigned"
        text = await C.T("xo", key, lang, winner=pm(pl[1 - end[1]]), loser=pm(pl[end[1]]), **kw)
    await put(bot, g, text, kb(rows))


async def finish(bot, g, end):
    g["done"] = True
    GAMES.pop(g["token"], None)
    await render(bot, g, end)
    pl = g["players"]
    winner = end[1] if end[0] == "win" else (1 - end[1]) if end[0] in ("timeout", "resign") else None
    gid = "xo_bot" if g["vs_bot"] else "xo"
    await log_game(g["chat"], gid, [(p["id"], 1 if winner == i else 0, 0) for i, p in enumerate(pl) if not p["bot"]])


async def after_move(bot, g, placed_mark):
    """بعد از هر حرکت: برد/مساوی؟ وگرنه نوبت بعد (و حرکت ربات اگه نوبتشه)."""
    while True:
        w = win_line(g["board"])
        if w:
            return await finish(bot, g, ("win", 0 if w[0] == "x" else 1, w[1]))
        if all(g["board"]):
            return await finish(bot, g, ("draw",))
        g["turn"] = 1 - g["turn"]
        g["stamp"] += 1
        cur = g["players"][g["turn"]]
        if not cur["bot"]:
            break
        mark = "x" if g["turn"] == 0 else "o"
        mv = best_move(g["board"], mark, await C.NI("xo", "bot_iq"))
        g["board"][mv] = mark
    await render(bot, g)
    spawn(watch(bot, g["token"], g["stamp"]))


async def begin(bot, base, players, vs_bot):
    lang = base["lang"]
    if vs_bot:
        players = [players[0], BOT(await C.T("xo", "botname", lang))]
        random.shuffle(players)  # کی اول بره رندومه (ربات یا آدم)
    elif await C.O("xo", "random_first"):
        random.shuffle(players)
    g = dict(base, players=players, board=[None] * 9, turn=0, token=token(), stamp=0, vs_bot=vs_bot,
             lock=asyncio.Lock(), done=False)
    GAMES[g["token"]] = g
    if players[0]["bot"]:
        g["board"][best_move(g["board"], "x", await C.NI("xo", "bot_iq"))] = "x"
        g["turn"] = 1
    await render(bot, g)
    spawn(watch(bot, g["token"], g["stamp"]))


async def watch(bot, tk, stamp):
    g = GAMES.get(tk)
    if not g:
        return
    await asyncio.sleep(await C.NI("xo", "move_secs"))
    g = GAMES.get(tk)
    if not g or g["stamp"] != stamp:
        return
    async with g["lock"]:
        if g["done"] or g["stamp"] != stamp:
            return
        await finish(bot, g, ("timeout", g["turn"]))


async def start(m, rest, private, lang):
    await start_two(m, "xo", lang, private, begin, True)


@router.callback_query(F.data.regexp(r"^xo:\w+:(\d|r)$"))
async def cb_xo(cb: CallbackQuery):
    _, tk, a = cb.data.split(":")
    g = GAMES.get(tk)
    if not g:
        return await pop(cb, await C.T("xo", "p_over", "fa"))
    lang = g["lang"]
    idx = next((i for i, p in enumerate(g["players"]) if not p["bot"] and p["id"] == cb.from_user.id), None)
    if idx is None:
        return await pop(cb, await C.T("xo", "p_notplayer", lang))
    async with g["lock"]:
        if g["done"]:
            return await pop(cb, await C.T("xo", "p_over", lang))
        if a == "r":
            await cb.answer("🏳️")
            return await finish(cb.bot, g, ("resign", idx))
        if g["turn"] != idx:
            return await pop(cb, await C.T("xo", "p_notturn", lang), False)
        cell = int(a)
        if g["board"][cell]:
            return await pop(cb, await C.T("xo", "p_taken", lang), False)
        mark = "x" if idx == 0 else "o"
        g["board"][cell] = mark
        await cb.answer()
        await after_move(cb.bot, g, mark)
