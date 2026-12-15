"""♟ شطرنج (دونفره، کامل: رکاب، آن‌پاسان، ارتقا، کیش‌مات، پات، مساوی با توافق/تکرار/۵۰ حرکت) با دکمه‌های ۸×۸.
موتور قوانین: پکیج python-chess. انتخاب مهره ← انتخاب مقصد؛ مهره‌ی انتخابی/مقصدها/آخرین حرکت/کیش با رنگ دکمه مشخص میشن."""
import asyncio
import random

import chess
from aiogram import F, Router
from aiogram.types import CallbackQuery

import mgcfg as C
from mgcore import log_game, pm, pop, put, start_two, token
from ui import btn, kb, spawn

router = Router()
GAMES: dict = {}
SYMS = "PNBRQKpnbrqk"
DEFAULT_PIECES = "♙,♘,♗,♖,♕,♔,♟,♞,♝,♜,♛,♚".split(",")
PROMO = {"q": chess.QUEEN, "r": chess.ROOK, "b": chess.BISHOP, "n": chess.KNIGHT}


async def pieces() -> list:
    p = [x.strip() for x in (await C.S("chess", "pieces")).split(",")]
    return p if len(p) == 12 and all(p) else DEFAULT_PIECES


def turn_idx(b) -> int:
    return 0 if b.turn == chess.WHITE else 1


async def render(bot, g, end=None):
    b, lang, tk = g["board"], g["lang"], g["token"]
    pcs = await pieces()
    lt, _ = await C.B("chess", "light", lang)
    dt, _ = await C.B("chess", "dark", lang)
    col = {k: await C.C("chess", k) for k in ("sel", "move", "last", "check")}
    flip = await C.O("chess", "flip") and b.turn == chess.BLACK and end is None
    files = range(7, -1, -1) if flip else range(8)
    ranks = range(8) if flip else range(7, -1, -1)
    targets = {mv.to_square for mv in b.legal_moves if g["sel"] is not None and mv.from_square == g["sel"]}
    king_sq = b.king(b.turn) if b.is_check() else None
    rows = []
    for r in ranks:
        row = []
        for f in files:
            sq = chess.square(f, r)
            pc = b.piece_at(sq)
            text = pcs[SYMS.index(pc.symbol())] if pc else (dt if (f + r) % 2 == 0 else lt)
            color = None
            if sq == g["sel"]:
                color = col["sel"]
            elif sq in targets:
                color = col["move"]
            elif sq == king_sq:
                color = col["check"]
            elif g["last_sq"] and sq in g["last_sq"]:
                color = col["last"]
            row.append(btn(text, "noop2" if (end or g["promo"]) else f"ch:{tk}:{sq}", color=color))
        rows.append(row)
    w, bl = g["players"]
    kw = dict(white=pm(w), black=pm(bl))
    if end is None:
        turn = g["players"][turn_idx(b)]
        if g["promo"]:
            side = 0 if b.turn == chess.WHITE else 6
            prow = [btn(pcs[side + SYMS.upper().index(k.upper())], f"ch:{tk}:p{k}") for k in "qrbn"]
            ct, cc = await C.B("chess", "promo_cancel", lang)
            rows.append(prow + [btn(ct, f"ch:{tk}:pc", color=cc)])
            text = await C.T("chess", "promo", lang, turn=pm(turn), **kw)
        elif g["offer"] is not None:
            yt, yc = await C.B("chess", "draw_yes", lang)
            nt, nc = await C.B("chess", "draw_no", lang)
            rows.append([btn(yt, f"ch:{tk}:dy", color=yc), btn(nt, f"ch:{tk}:dn", color=nc)])
            text = await C.T("chess", "offer", lang, user=pm(g["players"][g["offer"]]), other=pm(g["players"][1 - g["offer"]]), turn=pm(turn), **kw)
        else:
            rt, rc = await C.B("chess", "resign", lang)
            dt_, dc = await C.B("chess", "draw", lang)
            rows.append([btn(rt, f"ch:{tk}:r", color=rc), btn(dt_, f"ch:{tk}:d", color=dc)])
            chk = await C.T("chess", "t_check", lang) if b.is_check() else ""
            last = await C.T("chess", "t_last", lang, move=g["last"]) if g["last"] else ""
            text = await C.T("chess", "turn", lang, turn=pm(turn), check=chk, last=last, **kw)
    else:
        k = end[0]
        if k == "mate":
            text = await C.T("chess", "mate", lang, winner=pm(g["players"][end[1]]), **kw)
        elif k in ("timeout", "resign"):
            text = await C.T("chess", "timeout" if k == "timeout" else "resigned", lang,
                             winner=pm(g["players"][1 - end[1]]), loser=pm(g["players"][end[1]]), **kw)
        else:
            text = await C.T("chess", k, lang, **kw)
    await put(bot, g, text, kb(rows))


async def finish(bot, g, end):
    g["done"] = True
    GAMES.pop(g["token"], None)
    await render(bot, g, end)
    win = end[1] if end[0] == "mate" else (1 - end[1]) if end[0] in ("timeout", "resign") else None
    await log_game(g["chat"], "chess", [(p["id"], 1 if win == i else 0, 0) for i, p in enumerate(g["players"])])


async def begin(bot, base, players, vs_bot):
    random.shuffle(players)  # رنگ رندوم
    g = dict(base, players=players, board=chess.Board(), sel=None, promo=None, last="", last_sq=None, offer=None,
             token=token(), stamp=0, lock=asyncio.Lock(), done=False)
    GAMES[g["token"]] = g
    await render(bot, g)
    spawn(watch(bot, g["token"], 0))


async def watch(bot, tk, stamp):
    g = GAMES.get(tk)
    if not g:
        return
    await asyncio.sleep(await C.NI("chess", "move_secs"))
    g = GAMES.get(tk)
    if not g or g["stamp"] != stamp:
        return
    async with g["lock"]:
        if g["done"] or g["stamp"] != stamp:
            return
        await finish(bot, g, ("timeout", turn_idx(g["board"])))


async def start(m, rest, private, lang):
    await start_two(m, "chess", lang, private, begin, False)


async def do_move(bot, g, mv):
    b, mover = g["board"], turn_idx(g["board"])
    g["last"] = b.san(mv)
    g["last_sq"] = (mv.from_square, mv.to_square)
    b.push(mv)
    g["sel"] = g["promo"] = g["offer"] = None
    g["stamp"] += 1
    if b.is_checkmate():
        return await finish(bot, g, ("mate", mover))
    for test, kind in ((b.is_stalemate, "stalemate"), (b.is_insufficient_material, "draw_material"),
                       (b.is_fifty_moves, "draw_50"), (lambda: b.is_repetition(3), "draw_rep")):
        if test():
            return await finish(bot, g, (kind,))
    await render(bot, g)
    spawn(watch(bot, g["token"], g["stamp"]))


@router.callback_query(F.data.regexp(r"^ch:\w+:(\d+|r|d|dy|dn|p[qrbnc])$"))
async def cb_chess(cb: CallbackQuery):
    _, tk, a = cb.data.split(":")
    g = GAMES.get(tk)
    if not g:
        return await pop(cb, await C.T("chess", "p_over", "fa"))
    lang, uid = g["lang"], cb.from_user.id
    idx = 0 if uid == g["players"][0]["id"] else 1 if uid == g["players"][1]["id"] else None
    if idx is None:
        return await pop(cb, await C.T("chess", "p_notplayer", lang))
    bot, b = cb.bot, g["board"]
    async with g["lock"]:
        if g["done"]:
            return await pop(cb, await C.T("chess", "p_over", lang))
        if a == "r":
            await cb.answer("🏳️")
            return await finish(bot, g, ("resign", idx))
        if a == "d":
            if g["offer"] is not None:
                return await pop(cb, await C.T("chess", "p_offer_self", lang), False)
            g["offer"] = idx
            await cb.answer("🤝")
            return await render(bot, g)
        if a in ("dy", "dn"):
            if g["offer"] is None or g["offer"] == idx:
                return await pop(cb, await C.T("chess", "p_offer_self", lang), False)
            if a == "dy":
                await cb.answer("🤝")
                return await finish(bot, g, ("draw_agreed",))
            g["offer"] = None
            await pop(cb, await C.T("chess", "p_declined", lang), False)
            return await render(bot, g)
        if turn_idx(b) != idx:
            return await pop(cb, await C.T("chess", "p_notturn", lang), False)
        if a.startswith("p"):  # ارتقای پیاده
            if not g["promo"]:
                return await cb.answer()
            if a == "pc":
                g["promo"] = None
                await cb.answer()
                return await render(bot, g)
            fr, to = g["promo"]
            mv = chess.Move(fr, to, promotion=PROMO[a[1]])
            if mv not in b.legal_moves:
                return await pop(cb, await C.T("chess", "p_illegal", lang), False)
            await cb.answer()
            return await do_move(bot, g, mv)
        if g["promo"]:
            return await cb.answer()
        sq, sel = int(a), g["sel"]
        piece = b.piece_at(sq)
        if sel is not None and sq != sel:
            cand = [mv for mv in b.legal_moves if mv.from_square == sel and mv.to_square == sq]
            if cand:
                await cb.answer()
                if len(cand) > 1:  # ارتقا: مهره رو بپرس
                    g["promo"] = (sel, sq)
                    return await render(bot, g)
                return await do_move(bot, g, cand[0])
        if piece and piece.color == b.turn:
            if sq == sel:
                g["sel"] = None
            elif any(mv.from_square == sq for mv in b.legal_moves):
                g["sel"] = sq
            else:
                return await pop(cb, await C.T("chess", "p_mine", lang), False)
            await cb.answer()
            return await render(bot, g)
        await pop(cb, await C.T("chess", "p_illegal" if sel is not None else "p_mine", lang), False)
