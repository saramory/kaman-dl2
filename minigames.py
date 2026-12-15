"""بازی‌های جدید: دوز، سنگ‌کاغذقیچی، حدس عدد، قرعه‌کشی، کوییز، شطرنج، اونو و جدول برترین‌ها (/top).

نقطه‌ی ورود: maybe_minigame(m, text, private) از handlers.on_message صدا زده میشه (مثل games.maybe_game)،
و router (دکمه‌ها، /top، پاسخ کوییز، لینک عمیق اونو) تو main.py قبل از هندلر عمومی ثبت میشه.
همه‌ی تنظیمات (کلمه‌ها، متن‌ها، دکمه‌ها، رنگ‌ها، عددها) از پنل ← 🎮 بازی‌ها ← 🧩 بازی‌های جدید."""
import logging
import time

from aiogram import Router

import mg_chess
import mg_guess
import mg_lot
import mg_quiz
import mg_rps
import mg_top
import mg_uno
import mg_xo
import mgcfg as C
import mgcore
from db import db
from i18n import ctx_lang
from ui import is_owner, spawn
from utils import norm_text

log = logging.getLogger("minigames")
router = Router()
# ترتیب مهمه: دکمه‌های اختصاصی اول، دستور /top (که فقط /top رو برمی‌داره) و بقیه بعدش
for _r in (mgcore.router, mg_xo.router, mg_rps.router, mg_guess.router, mg_chess.router, mg_uno.router, mg_quiz.router, mg_top.router):
    router.include_router(_r)

START = {"xo": mg_xo.start, "rps": mg_rps.start, "guess": mg_guess.start, "lot": mg_lot.start, "quiz": mg_quiz.start,
         "chess": mg_chess.start, "uno": mg_uno.start, "top": mg_top.start}
LAST: dict = {}


def match(t: str, text: str, words: list, mode: str):
    """(طول کلمه، باقی‌متن) یا None. «قرعه ۳» = کلمه + آرگومان؛ تو حالت word/contains کلمه هرجای جمله هم قبوله."""
    best = None
    for w in words:
        rest = None
        if t == w:
            rest = ""
        elif t.startswith(w + " "):
            nw = len(w.split())
            raw = text.split()
            rest = " ".join(raw[nw:]) if norm_text(" ".join(raw[:nw])) == w else t[len(w) + 1:]
        elif mode == "word" and f" {w} " in f" {t} ":
            rest = ""
        elif mode == "contains" and w in t:
            rest = ""
        if rest is not None and (best is None or len(w) > best[0]):
            best = (len(w), rest)
    return best


async def maybe_minigame(m, text: str, private: bool) -> bool:
    """True = پیام مصرف شد (شروع یکی از بازی‌ها یا یه حدس تو «حدس عدد»)."""
    if not await db.gb("games_on"):
        return False
    u = m.from_user
    if not u or u.id == mgcore.ANON:
        return False
    scope = await db.get("games_scope")
    if (scope == "pv" and not private) or (scope == "grp" and private):
        return False
    if m.chat.id in mg_guess.GAMES and await mg_guess.on_text(m, text):
        return True
    t = norm_text(text)
    if not t:
        return False
    mode = await db.get("games_mode") or "exact"
    hit = None
    for gid in C.ORDER:
        if not await C.on(gid):
            continue
        b = match(t, text, C.words_of(await db.get(f"mg_{gid}_words")), mode)
        if b and (hit is None or b[0] > hit[0]):
            hit = (b[0], gid, b[1])
    if not hit:
        return False
    _, gid, rest = hit
    if not private:
        crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
        if crow and not crow[0]:
            return False
    key, now = (m.chat.id, u.id, gid), time.time()
    if not is_owner(u.id):
        if now - LAST.get(key, 0) < await db.gi("games_cooldown", 0, 3600):
            return True
    LAST[key] = now
    if len(LAST) > 5000:
        for k in [k for k, v in LAST.items() if now - v > 3600]:
            LAST.pop(k, None)
    lang = await ctx_lang(private, m.chat.id, u.id)
    spawn(_run(START[gid], m, rest, private, lang, gid))
    return True


async def _run(fn, m, rest, private, lang, gid):
    try:
        await fn(m, rest, private, lang)
    except Exception:
        log.exception("minigame %s failed", gid)
