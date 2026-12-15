"""🍪 صفحه‌ی «کوکی‌ها» تو پنل: /panel ← 🍪 کوکی‌ها (صفحه‌ی اصلی)، یا ⬇️ دانلود ← 🍪 کوکی‌ها، یا دستور /cookies.

یوتیوب/اینستاگرام/فیسبوک و سایت‌های سن‌دار از IP سرور (دیتاسنتر) «Sign in to confirm you're not a bot» / لاگین‌خواهی میدن؛
راه‌حل واقعی کوکی یه اکانت لاگین‌شده‌ست. اینجا اونر فایل cookies.txt (Netscape) یا خروجی JSON افزونه رو مستقیم تو بات می‌فرسته
(بدون ری‌دیپلوی/متغیر محیطی) و تو دیتابیس ذخیره میشه؛ همه‌ی دانلودها (مستقیم، آهنگ، +۱۸) ازش استفاده می‌کنن."""
import base64
import datetime
import functools
import html as H
import json
import logging
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import directdl
from config import COOKIES_B64, COOKIES_FILE, YTDLP_PROXY
from db import db
from ui import btn, is_owner, kb

log = logging.getLogger("ckpanel")
router = Router()
TEST_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # اولین ویدیوی یوتیوب؛ همیشه هست
MAX_BYTES = 1_000_000


def to_netscape(text: str):
    """متن کوکی → (متن Netscape، تعداد). فرمت‌های قابل‌قبول: Netscape (cookies.txt) و JSON افزونه‌ها (EditThisCookie/Cookie-Editor)."""
    t = (text or "").lstrip("\ufeff").strip()
    if not t:
        raise ValueError("متن خالیه.")
    if t[0] in "[{":
        try:
            data = json.loads(t)
        except Exception:
            raise ValueError("JSON معتبر نیست.")
        if isinstance(data, dict):
            data = data.get("cookies") or []
        lines = ["# Netscape HTTP Cookie File"]
        n = 0
        for c in data:
            if not isinstance(c, dict) or not c.get("name") or not c.get("domain"):
                continue
            dom = str(c["domain"])
            exp = int(float(c.get("expirationDate") or c.get("expires") or 0)) if not c.get("session") else 0
            lines.append("\t".join([("#HttpOnly_" if c.get("httpOnly") else "") + dom, "TRUE" if dom.startswith(".") else "FALSE",
                                    c.get("path") or "/", "TRUE" if c.get("secure") else "FALSE", str(max(exp, 0)), str(c["name"]), str(c.get("value", ""))]))
            n += 1
        if not n:
            raise ValueError("کوکی‌ای تو JSON پیدا نشد.")
        return "\n".join(lines) + "\n", n
    n = 0
    out = []
    for ln in t.splitlines():
        s = ln.rstrip("\r")
        raw = s[len("#HttpOnly_"):] if s.startswith("#HttpOnly_") else s
        if raw.strip() and not raw.startswith("#") and len(raw.split("\t")) >= 7:
            n += 1
        out.append(s)
    if not n:
        raise ValueError("فرمت Netscape نیست (هر خط باید ۷ ستون جداشده با Tab داشته باشه).")
    if not out[0].startswith("#"):
        out.insert(0, "# Netscape HTTP Cookie File")
    return "\n".join(out) + "\n", n


def _owner(fn):
    @functools.wraps(fn)
    async def w(cb: CallbackQuery, *a, **kw):
        if not is_owner(cb.from_user.id):
            return await cb.answer("⛔️ فقط اونر", show_alert=True)
        return await fn(cb, *a, **kw)
    return w


def _ts(ts: int) -> str:
    return datetime.datetime.fromtimestamp(ts).strftime("%Y/%m/%d") if ts else "—"


async def menu():
    b64 = (db.cache.get("cookies_b64") or "").strip()
    info = directdl.cookie_info(b64) if b64 else None
    lines = ["🍪 <b>کوکی‌ها</b>", "┄┄┄┄┄┄┄┄┄┄┄┄"]
    if info:
        top = "، ".join(f"{d}({c})" for d, c in sorted(info["domains"].items(), key=lambda x: -x[1])[:5])
        lines.append(f"✅ کوکی پنل: <b>{info['count']}</b> کوکی\n🌐 {H.escape(top)}")
        if info["expires"]:
            lines.append(f"{'⚠️ <b>منقضی شده!</b>' if info['expired'] else '⏳ انقضای کوکی لاگین'}: <code>{_ts(info['expires'])}</code>")
    else:
        lines.append("➖ کوکی پنل: ندارد")
    env_ck = bool(COOKIES_FILE or COOKIES_B64)
    lines.append(f"{'✅' if env_ck else '➖'} کوکی متغیر محیطی (COOKIES_FILE/COOKIES_B64){' — کوکی پنل اولویت داره' if env_ck and info else ''}")
    rt = directdl.js_runtime()
    lines.append(f"{'✅' if rt else '❌'} JS runtime برای یوتیوب: <code>{H.escape(rt[0]) if rt else 'نصب نیست (پکیج deno)'}</code>")
    lines.append(f"{'✅' if directdl.impersonate_target() else '❌'} امپرسونیت مرورگر (برای ۴۰۳/کلودفلر): "
                 f"<code>{'curl_cffi' if directdl.impersonate_target() else 'نصب نیست'}</code>")
    lines.append(f"{'✅' if YTDLP_PROXY else '➖'} پراکسی (YTDLP_PROXY)")
    try:
        import yt_dlp
        lines.append(f"📦 yt-dlp <code>{yt_dlp.version.__version__}</code>")
    except Exception:
        pass
    lines += ["",
              "<b>راهنما:</b> تو یه پنجره‌ی <b>ناشناس (Incognito)</b> وارد یوتیوب (ترجیحاً با یه اکانت فرعی) شو، با افزونه‌ی "
              "<i>Get cookies.txt LOCALLY</i> کوکی‌های youtube.com رو Export کن و فایل رو همین‌جا بفرست؛ بعدش پنجره رو ببند "
              "(یوتیوب کوکی رو می‌چرخونه و نسخه‌ی تو مرورگر باز بمونه از کار می‌افته). فایل متنی یا JSON افزونه هم قبوله."]
    rows = [[btn("📤 ثبت/جایگزینی کوکی", "ck:set", color="green"), btn("🧪 تست یوتیوب", "ck:test", color="blue")]]
    if info:
        rows.append([btn("🗑 حذف کوکی پنل", "ck:del", color="red")])
    rows.append([btn("🔙 برگشت", "m:dlhub", color="blue")])
    return "\n".join(lines), kb(rows)


async def _show(cb: CallbackQuery, text, markup):
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            raise


@router.message(Command("cookies"), F.chat.type == ChatType.PRIVATE)
async def cmd_cookies(m: Message, state: FSMContext):
    """میانبر: /cookies صفحه‌ی کوکی‌ها رو باز می‌کنه (فقط اونر)."""
    if not m.from_user or not is_owner(m.from_user.id):
        return
    await state.clear()
    text, mk = await menu()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data.startswith("ck:"))
@_owner
async def cb_ck(cb: CallbackQuery, state: FSMContext):
    from panel import S, safe_answer
    act = cb.data.split(":")[1]
    if act == "set":
        await state.set_state(S.wait)
        await state.update_data(act="ck_set")
        await _show(cb, "📤 <b>ثبت کوکی</b>\nفایل <code>cookies.txt</code> (Netscape) یا خروجی JSON افزونه رو به‌صورت <b>فایل</b> یا <b>متن</b> بفرست.\n\n"
                        "⚠️ کوکی مثل پسورد اکانته؛ فقط اکانت فرعی بذار. /cancel برای لغو", kb([[btn("🔙 برگشت", "m:cookies", color="blue")]]))
        return await safe_answer(cb)
    if act == "del":
        await _show(cb, "🗑 کوکی پنل حذف بشه؟ (کوکی متغیر محیطی، اگه باشه، سر جاشه)",
                    kb([[btn("✅ بله، حذف کن", "ck:dely", color="red"), btn("❌ نه", "m:cookies", color="green")]]))
        return await safe_answer(cb)
    if act == "dely":
        await db.set("cookies_b64", "")
        await _show(cb, *await menu())
        return await safe_answer(cb, "🗑 حذف شد")
    if act == "test":
        await safe_answer(cb, "⏳ در حال تست...")
        t0 = time.time()
        try:
            r = await directdl.probe(TEST_URL)
            res = f"✅ یوتیوب جواب داد: {len(r['options'])} کیفیت پیدا شد ({time.time() - t0:.1f}s)"
        except directdl.DirectError as e:
            res = f"❌ <b>{e.code}</b> ({time.time() - t0:.1f}s)\n<code>{H.escape((e.detail or '')[:400])}</code>"
        text, mk = await menu()
        await _show(cb, text + "\n\n🧪 <b>نتیجه‌ی تست:</b>\n" + res, mk)


async def on_cookie_input(m: Message, state: FSMContext, bot: Bot):
    """فایل یا متن کوکی از اونر (از panel.on_wait صدا زده میشه)."""
    text = (m.text or "").strip()
    if m.document:
        if (m.document.file_size or 0) > MAX_BYTES:
            return await m.answer("⚠️ فایل بزرگ‌تر از ۱MB؛ فایل کوکی باید کوچیک باشه.")
        import io
        buf = io.BytesIO()
        await bot.download(m.document.file_id, destination=buf)
        text = buf.getvalue().decode("utf-8", "ignore")
    if not text:
        return await m.answer("⚠️ فایل یا متنِ کوکی رو بفرست. /cancel برای لغو")
    try:
        netscape, n = to_netscape(text)
    except ValueError as e:
        return await m.answer(f"⚠️ {H.escape(str(e))}\nدوباره بفرست یا /cancel")
    b64 = base64.b64encode(netscape.encode("utf-8")).decode()
    await db.set("cookies_b64", b64)
    await state.clear()
    info = directdl.cookie_info(b64)
    cookie_txt, mk = await menu()
    warn = "\n⚠️ <b>کوکی‌های لاگین منقضی شدن</b>؛ دوباره Export کن." if info["expired"] else ""
    login_ok = any(d.endswith(("youtube.com", "google.com")) for d in info["domains"])
    await m.answer(f"✅ <b>{n}</b> کوکی ذخیره شد و از همین الان برای همه‌ی دانلودها استفاده میشه.{warn}"
                   + ("" if login_ok else "\nℹ️ کوکی youtube/google تو فایل نبود؛ فقط برای همون سایت‌هایی که تو فایل هست اثر داره."))
    try:
        await m.delete()  # پیامی که کوکی توشه از چت پاک بشه
    except Exception:
        pass
    await m.answer(cookie_txt, reply_markup=mk)
