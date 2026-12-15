"""✊ سنگ‌کاغذقیچی: هر نفر مخفیانه با دکمه انتخاب می‌کنه و بعد نتیجه اعلام میشه؛ دونفره یا با ربات."""
import asyncio
import random

from aiogram import F, Router
from aiogram.types import CallbackQuery

import mgcfg as C
from mgcore import BOT, log_game, pm, pop, put, start_two, token
from ui import btn, kb, spawn

router = Router()
GAMES: dict = {}
CH = ("r", "p", "s")
NAME = {"r": "rock", "p": "paper", "s": "scissors"}
BEATS = {"r": "s", "p": "r", "s": "p"}  # کی کی رو می‌بره


async def label_of(ch: str, lang: str) -> str:
    return (await C.B("rps", NAME[ch], lang))[0]


async def render(bot, g, last="", end=None):
    lang, (a, b) = g["lang"], g["players"]
    wa, wb = g["wins"]
    kw = dict(a=pm(a), b=pm(b), sa=str(wa), sb=str(wb), target=str(g["target"]), last=last)
    if end is None:
        done, wait = await C.T("rps", "st_done", lang), await C.T("rps", "st_wait", lang)
        sta = done if a["id"] in g["picks"] or a["bot"] else wait
        stb = done if b["id"] in g["picks"] or b["bot"] else wait
        text = await C.T("rps", "round", lang, sta=sta, stb=stb, **kw)
        row = []
        for ch in CH:
            t, c = await C.B("rps", NAME[ch], lang)
            row.append(btn(t, f"rp:{g['token']}:{ch}", color=c))
        return await put(bot, g, text, kb([row]))
    kind, idx = end
    if kind == "final":
        text = await C.T("rps", "final", lang, winner=pm(g["players"][idx]), **kw)
    elif kind == "timeout":
        text = await C.T("rps", "timeout", lang, winner=pm(g["players"][1 - idx]), loser=pm(g["players"][idx]), **kw)
    else:
        text = await C.T("rps", "idle", lang)
    await put(bot, g, text, None)


async def finish(bot, g, end):
    g["done"] = True
    GAMES.pop(g["token"], None)
    await render(bot, g, g.get("last", ""), end)
    if end[0] == "idle":
        return
    winner = end[1] if end[0] == "final" else 1 - end[1]
    gid = "rps_bot" if g["vs_bot"] else "rps"
    await log_game(g["chat"], gid, [(p["id"], 1 if winner == i else 0, 0) for i, p in enumerate(g["players"]) if not p["bot"]])


async def begin(bot, base, players, vs_bot):
    lang = base["lang"]
    if vs_bot:
        players = [players[0], BOT(await C.T("rps", "botname", lang))]
    g = dict(base, players=players, picks={}, wins=[0, 0], target=await C.NI("rps", "target"), token=token(), vs_bot=vs_bot,
             rnd=0, lock=asyncio.Lock(), done=False, last="")
    GAMES[g["token"]] = g
    await render(bot, g)
    spawn(watch(bot, g["token"], g["rnd"]))


async def watch(bot, tk, rnd):
    g = GAMES.get(tk)
    if not g:
        return
    await asyncio.sleep(await C.NI("rps", "pick_secs"))
    g = GAMES.get(tk)
    if not g or g["rnd"] != rnd:
        return
    async with g["lock"]:
        if g["done"] or g["rnd"] != rnd:
            return
        picked = [i for i, p in enumerate(g["players"]) if p["id"] in g["picks"]]
        if len(picked) == 1:
            await finish(bot, g, ("timeout", 1 - picked[0]))
        else:
            await finish(bot, g, ("idle", None))


async def resolve(bot, g):
    lang, (a, b) = g["lang"], g["players"]
    ca, cb_ = g["picks"][a["id"]], g["picks"][b["id"]]
    pa, pb = await label_of(ca, lang), await label_of(cb_, lang)
    g["picks"] = {}
    g["rnd"] += 1
    if ca == cb_:
        g["last"] = await C.T("rps", "r_draw", lang, pa=pa, pb=pb)
    else:
        i = 0 if BEATS[ca] == cb_ else 1
        g["wins"][i] += 1
        g["last"] = await C.T("rps", "r_win", lang, pa=pa, pb=pb, winner=pm(g["players"][i]))
        if g["wins"][i] >= g["target"]:
            return await finish(bot, g, ("final", i))
    await render(bot, g, g["last"])
    spawn(watch(bot, g["token"], g["rnd"]))


async def start(m, rest, private, lang):
    await start_two(m, "rps", lang, private, begin, True)


@router.callback_query(F.data.regexp(r"^rp:\w+:[rps]$"))
async def cb_rps(cb: CallbackQuery):
    _, tk, ch = cb.data.split(":")
    g = GAMES.get(tk)
    if not g:
        return await pop(cb, await C.T("rps", "p_over", "fa"))
    lang = g["lang"]
    me = next((p for p in g["players"] if not p["bot"] and p["id"] == cb.from_user.id), None)
    if not me:
        return await pop(cb, await C.T("rps", "p_notplayer", lang))
    async with g["lock"]:
        if g["done"]:
            return await pop(cb, await C.T("rps", "p_over", lang))
        if me["id"] in g["picks"]:
            return await pop(cb, await C.T("rps", "p_again", lang), False)
        g["picks"][me["id"]] = ch
        await pop(cb, await C.T("rps", "p_picked", lang, pick=await label_of(ch, lang)), False)
        for p in g["players"]:
            if p["bot"]:
                g["picks"][p["id"]] = random.choice(CH)
        if all(p["id"] in g["picks"] for p in g["players"]):
            await resolve(cb.bot, g)
        else:
            await render(cb.bot, g, g["last"])
