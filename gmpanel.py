"""🛡 پنل «مدیریت گروه» (فقط اونر): /panel ← 🛡 مدیریت گروه.

دو سطح تنظیم:
  🌍 پیش‌فرض همه‌ی گروه‌ها    — scope = "g"
  👥 تنظیمات یه گروه خاص      — scope = آیدی چت (فقط مواردی که اینجا عوض بشن «override» میشن؛ بقیه از پیش‌فرض کلی میان، 🔸 = override)
همه‌ی صفحه‌ها از روی رجیستری gmcfg.py ساخته میشن (دکمه‌ی روشن/خاموش، چرخشی، عدد، متن، لیست)."""
import functools
import html as H
import re
import time

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import gm
import gmcfg as C
from db import db
from ui import btn, is_owner, is_staff, kb
from utils import fill, strip_tags

router = Router()
RESET_WORDS = {"حذف", "delete", "reset", "default", "پیش‌فرض", "پیش فرض", "ریست"}
EMPTY_WORDS = {"خالی", "empty", "none", "هیچ"}
_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PER_PAGE = 8
PAGE_OF = {}
for _p in C.PAGES:
    for _k in C.page_keys(_p):
        PAGE_OF[_k] = _p
PAGE_OF["on"] = "home"
CAT_LABEL = {**{k: v[0] for k, v in C.CATS.items()}, "cmd": "⌨️ دستورها", "raid": "🚨 ضدرید", "gban": "🚫 بن سراسری"}


# ====================== ابزار ======================
async def can(bot, uid: int, scope: str) -> bool:
    """اونر ربات: همه‌چی | ادمین گروه: فقط scope گروه خودش (اگه اونر اجازه داده باشه)."""
    if is_staff(uid):  # اونر یا «مدیر ربات»
        return True
    if scope == "g" or not re.fullmatch(r"-?\d+", scope):
        return False
    cid = int(scope)
    return C.b(cid, "adm_panel") and uid in (await gm.admin_info(bot, cid))[0]


def _chat(scope: str):
    return None if scope == "g" else int(scope)


def _tg(on, label, cb):
    return btn(f"{'✅' if on else '❌'} {label}", cb, color="green" if on else "red")


def _short(v: str, n: int = 24) -> str:
    v = strip_tags(v or "").replace("\n", " ").strip()
    return (v[:n] + "…") if len(v) > n else (v or "—")


async def scope_title(scope: str) -> str:
    if scope == "g":
        return "🌍 <b>پیش‌فرض همه‌ی گروه‌ها</b>"
    row = await db.one("SELECT title FROM chats WHERE id=?", int(scope))
    return f"👥 <b>{H.escape((row[0] if row and row[0] else '') or 'گروه')}</b> <code>{scope}</code>"


def _val_label(chat, name: str, spec: dict) -> str:
    v, t = C.raw(chat, name), spec["t"]
    if t == "bool":
        return "✅ روشن" if v == "1" else "❌ خاموش"
    if t == "enum":
        return spec["opts"].get(v, v)
    if t == "num":
        return f"{v} {spec.get('unit', '')}".strip()
    if t in ("list", "pairs"):
        n = len([w for w in v.split("\n") if w.strip()])
        return f"{n} مورد" if n else "خالی"
    return _short(v, 22)


def _mark(chat, name: str) -> str:
    if chat is not None:
        return " 🔸" if C.overridden(chat, name) else ""
    return " 🔸" if C.has_global(name) else ""


# ====================== صفحه‌ها ======================
async def screen(scope: str = "g", page: str = "home", n: int = 0, bot=None, owner: bool = True, real: bool = True):
    """owner = دسترسی کامل به بخش مدیریت گروه (اونر یا مدیر ربات)؛ real = خودِ اونر ربات (فقط اونه که دکمه‌ی برگشت به پنل اصلی داره)."""
    if scope == "g" and not owner:
        scope = "g"  # ادمین گروه به پیش‌فرض کلی دسترسی نداره (کال‌بک‌ها قبلاً رد میشن)
    if page == "home":
        return await _home(scope, bot, owner, real)
    if page == "gl" and owner:
        return await _groups(n)
    if page == "stats":
        return await _stats(scope, owner)
    if page in C.PAGES:
        return await _page(scope, page, owner)
    return await _home(scope, bot, owner)


async def menu(name: str):
    """ورودی از پنل اصلی (m:gm)."""
    return await screen("g", "home")


async def _home(scope: str, bot=None, owner: bool = True, real: bool = True):
    chat = _chat(scope)
    on = C.b(chat, "on")
    rows = [[_tg(on, "مدیریت گروه روشن", f"gmp:t:{scope}:on")]]
    pair = []
    for p in C.PAGE_ORDER:
        pair.append(btn(C.PAGES[p][0], f"gmp:p:{scope}:{p}", color="green"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([btn("🔐 حالت آماده:", "noop2")] + [btn(lbl, f"gmp:ps:{scope}:{k}", color="blue") for k, (lbl, _v) in C.PRESETS.items()])
    lines = ["🛡 <b>مدیریت گروه</b>", "┄┄┄┄┄┄┄┄┄┄┄┄", await scope_title(scope)]
    if scope == "g":
        n_over = len({k.split(":")[1] for k in db.cache if k.startswith("gmc:")})
        lines += ["این تنظیمات برای <b>همه‌ی گروه‌ها</b> اعمال میشه مگر اینکه برای یه گروه جداگونه عوضش کنی.",
                  f"👥 گروه‌هایی که تنظیم جدا دارن: <b>{n_over}</b>", "",
                  "قابلیت‌ها: قفل انواع پیام (لینک، عکس، فوروارد، ...) • ضدلینک پیشرفته (دعوت، مخفی، کوتاه، دکمه‌ی لینک‌دار) • فیلتر کلمات • "
                  "ضدفلود • اخطار • سکوت/بن/اخراج • خوش‌آمد و کپچا • جوین اجباری کانال • پاسخ خودکار گروه • قفل شبانه • قوانین • "
                  "دستورهای ادمین (<code>/mute</code> <code>سکوت</code> و ...)",
                  "همه‌ی متن‌ها، مدت‌ها و مجازات‌ها قابل تغییره."]
        rows += [[btn("👥 تنظیمات هر گروه", "gmp:p:g:gl", color="blue"), btn("📊 آمار", "gmp:p:g:stats", color="blue")],
                 [btn("♻️ برگشت همه‌ی پیش‌فرض‌های کلی به حالت اولیه", "gmp:ra:g", color="red")]]
        if real:
            rows.append([btn("🔙 برگشت", "m:main", color="blue")])
        else:
            rows.append([btn("🔄 بروزرسانی", "gmx:open", color="blue")])
    else:
        n_over = len(C.overrides_of(chat))
        lines += [f"🔸 تنظیم‌های اختصاصی این گروه: <b>{n_over}</b> (بقیه از پیش‌فرض کلی میان)"]
        if bot is not None:
            st = await gm.bot_status(bot, chat)
            if st["ok"]:
                ok = lambda v: "✅" if v else "❌"  # noqa: E731
                lines.append(f"🤖 ربات: {ok(st['admin'])} ادمین | {ok(st['delete'])} حذف پیام | {ok(st['restrict'])} محدودکردن | {ok(st['pin'])} پین")
                if not (st["delete"] and st["restrict"]):
                    lines.append("⚠️ ربات ادمین با دسترسی «حذف پیام» و «محدودکردن اعضا» نیست؛ قفل‌ها و مجازات‌ها کار نمیکنن.")
            else:
                lines.append("⚠️ وضعیت ربات تو این گروه رو نتونستم بگیرم (شاید دیگه عضو نیست).")
        rows += [[btn("📊 آمار این گروه", f"gmp:p:{scope}:stats", color="blue")],
                 [btn("♻️ برگشت همه‌ی تنظیم‌های این گروه به پیش‌فرض کلی", f"gmp:ra:{scope}", color="red")]]
        if owner:
            rows.append([btn("🔙 لیست گروه‌ها", "gmp:p:g:gl", color="blue")])
    return "\n".join(lines), kb(rows)


async def _groups(n: int):
    rows_db = await db.q("SELECT id,title FROM chats WHERE active=1 AND type IN ('group','supergroup') ORDER BY title COLLATE NOCASE")
    pages = max(1, -(-len(rows_db) // PER_PAGE))
    n = max(0, min(n, pages - 1))
    rows = []
    for cid, title in rows_db[n * PER_PAGE:(n + 1) * PER_PAGE]:
        flags = ("🔸" if C.overrides_of(cid) else "") + ("" if C.b(cid, "on") else "⛔️")
        rows.append([btn(f"{flags} {(title or str(cid))[:34]}".strip(), f"gmp:p:{cid}:home", color="blue")])
    nav = []
    if n > 0:
        nav.append(btn("◀️", f"gmp:p:g:gl:{n - 1}"))
    nav.append(btn(f"{n + 1}/{pages}", "noop2"))
    if n < pages - 1:
        nav.append(btn("▶️", f"gmp:p:g:gl:{n + 1}"))
    rows += [nav, [btn("🔙 برگشت", "gmp:p:g:home", color="blue")]]
    return ("👥 <b>تنظیمات هر گروه</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
            f"گروه‌هایی که ربات توشونه: <b>{len(rows_db)}</b>\n🔸 = تنظیم اختصاصی داره | ⛔️ = مدیریت گروه خاموشه\n\n"
            "یه گروه رو انتخاب کن 👇" + ("" if rows_db else "\n\n(هنوز گروهی ثبت نشده)")), kb(rows)


def _row_for(chat, scope, k, pair_bools):
    """(ردیف یا None، خط بدنه یا None) برای یه کلید ساده."""
    spec = C.REG[k]
    t, label, mk = spec["t"], spec["label"], _mark(chat, k)
    if t == "bool":
        on = C.b(chat, k)
        return _tg(on, f"{label}{mk}", f"gmp:t:{scope}:{k}"), None
    if t == "enum":
        return btn(f"{label}: {_val_label(chat, k, spec)}{mk}"[:62], f"gmp:c:{scope}:{k}", color="blue"), None
    line = None
    if t == "pairs":
        line = f"• {label}: <i>{H.escape(', '.join(k_ for k_, _v in C.pairs(chat, k))[:80]) or 'خالی'}</i>"
    elif t in ("html", "list"):
        line = f"• {label}: <i>{H.escape(_short(C.raw(chat, k), 60))}</i>"
    return btn(f"✏️ {label}: {_val_label(chat, k, spec)}{mk}"[:62], f"gmp:e:{scope}:{k}", color="blue"), line


async def _page(scope: str, page: str, owner: bool = True):
    chat = _chat(scope)
    title, desc, keys = C.PAGES[page]
    rows, body, pair = [], [], []
    for k in keys:
        if k.startswith(C.SLOT):
            if pair:
                rows.append(pair)
                pair = []
            cat = k[len(C.SLOT):]
            act = C.s(chat, f"{cat}_act")
            tk = f"txt_{cat}_{act}"
            rows.append([btn(f"✏️ متن اعلام ({C.ACT_NAME[act]}){_mark(chat, tk)}", f"gmp:e:{scope}:{tk}", color="blue")])
            body.append(f"✉️ متن اعلام ({C.ACT_NAME[act]}): <i>{H.escape(_short(C.raw(chat, tk), 70))}</i>")
            continue
        if k in C.OWNER_ONLY and not owner:
            continue
        b, line = _row_for(chat, scope, k, True)
        if line:
            body.append(line)
        spec = C.REG[k]
        if page == "lk" and spec["t"] == "bool":  # قفل‌ها دوتا تو هر ردیف
            pair.append(b)
            if len(pair) == 2:
                rows.append(pair)
                pair = []
            continue
        if pair:
            rows.append(pair)
            pair = []
        rows.append([b])
        if spec["t"] in ("list", "pairs"):
            rows.append([btn("➕ افزودن", f"gmp:e:{scope}:{k}:add", color="green"), btn("➖ حذف چندتا", f"gmp:e:{scope}:{k}:del", color="red"),
                         btn("🗑 خالی‌کردن", f"gmp:x:{scope}:{k}:empty", color="red")])
    if pair:
        rows.append(pair)
    rows.append([btn("↩️ برگشت این صفحه به " + ("پیش‌فرض کلی" if chat is not None else "مقدار اولیه"), f"gmp:rp:{scope}:{page}", color="red")])
    rows.append([btn("🔙 برگشت", f"gmp:p:{scope}:home", color="blue")])
    head = [f"{title}", "┄┄┄┄┄┄┄┄┄┄┄┄", await scope_title(scope), desc]
    if chat is not None:
        head.append("🔸 = تنظیم اختصاصی این گروه | بدون 🔸 = از پیش‌فرض کلی")
    elif scope == "g":
        head.append("🔸 = تغییر داده‌شده نسبت به مقدار اولیه")
    return "\n".join(head) + ("\n\n" + "\n".join(body) if body else ""), kb(rows)


async def _stats(scope: str, owner: bool = True):
    chat = _chat(scope)
    now = int(time.time())
    w, args = ("", []) if chat is None else (" AND chat_id=?", [chat])
    out = ["📊 <b>آمار مدیریت گروه</b>", "┄┄┄┄┄┄┄┄┄┄┄┄", await scope_title(scope), ""]
    for label, secs in (("۲۴ ساعت اخیر", 86400), ("۷ روز اخیر", 7 * 86400)):
        rows = await db.q(f"SELECT cat,COUNT(*) FROM gm_log WHERE ts>?{w} GROUP BY cat ORDER BY 2 DESC", now - secs, *args)
        total = sum(r[1] for r in rows)
        out.append(f"🕐 <b>{label}:</b> {total} اقدام")
        out += [f"   {CAT_LABEL.get(c, c)}: <b>{n}</b>" for c, n in rows]
        out.append("")
    acts = await db.q(f"SELECT act,COUNT(*) FROM gm_log WHERE ts>?{w} GROUP BY act ORDER BY 2 DESC", now - 7 * 86400, *args)
    if acts:
        out.append("⚖️ مجازات‌ها (۷ روز): " + " | ".join(f"{C.ACT_NAME.get(a, a)} {n}" for a, n in acts))
    top = await db.q(f"SELECT user_id,COUNT(*) c FROM gm_log WHERE ts>?{w} GROUP BY user_id ORDER BY c DESC LIMIT 5", now - 7 * 86400, *args)
    if top:
        out.append("\n🚨 <b>بیشترین تخلف (۷ روز):</b>")
        for uid, c in top:
            row = await db.one("SELECT name FROM users WHERE id=?", uid)
            out.append(f"   {gm.mention(uid, (row[0] if row else '') or str(uid))} — {c}")
    if len(out) <= 6:
        out.append("هنوز اقدامی ثبت نشده.")
    return "\n".join(out), kb([[btn("🔙 برگشت", f"gmp:p:{scope}:home", color="blue")]])


# ====================== کال‌بک‌ها ======================
async def _show(cb: CallbackQuery, text, markup):
    from panel import show
    await show(cb, text, markup)


async def _render_page_of(cb: CallbackQuery, scope: str, key: str):
    page = PAGE_OF.get(key, "home")
    await _show(cb, *await screen(scope, page, bot=cb.bot, owner=is_staff(cb.from_user.id), real=is_owner(cb.from_user.id)))


@router.callback_query(F.data == "noop2")
async def cb_noop2(cb: CallbackQuery):
    await cb.answer()


@router.callback_query(F.data.startswith("gmp:"))
async def cb_gm(cb: CallbackQuery, state: FSMContext):
    from panel import S
    parts = cb.data.split(":")
    act = parts[1]
    scope = parts[2] if len(parts) > 2 else "g"
    if scope != "g" and not re.fullmatch(r"-?\d+", scope):
        return await cb.answer()
    if not await can(cb.bot, cb.from_user.id, scope):
        return await cb.answer("⛔️ دسترسی نداری.", show_alert=True)
    owner = is_staff(cb.from_user.id)  # اونر یا مدیر ربات
    real = is_owner(cb.from_user.id)
    chat = _chat(scope)
    key = parts[3] if len(parts) > 3 else ""
    if key in C.OWNER_ONLY and not owner:
        return await cb.answer("⛔️ فقط اونر ربات.", show_alert=True)
    if act == "p":  # ناوبری: gmp:p:scope:page[:n]
        await state.clear()
        n = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
        await cb.answer()
        return await _show(cb, *await screen(scope, key or "home", n, cb.bot, owner, real))
    if act == "t" and key in C.REG and C.REG[key]["t"] == "bool":
        await C.put(chat, key, "0" if C.b(chat, key) else "1")
        await cb.answer("✅")
        return await _render_page_of(cb, scope, key)
    if act == "c" and key in C.REG and C.REG[key]["t"] == "enum":
        opts = list(C.REG[key]["opts"])
        cur = C.raw(chat, key)
        await C.put(chat, key, opts[(opts.index(cur) + 1) % len(opts)] if cur in opts else opts[0])
        await cb.answer("✅")
        return await _render_page_of(cb, scope, key)
    if act == "x" and key in C.REG:  # خالی‌کردن لیست
        await C.put(chat, key, "")
        await cb.answer("🗑 خالی شد")
        return await _render_page_of(cb, scope, key)
    if act == "e" and key in C.REG:
        mode = parts[4] if len(parts) > 4 else "set"
        spec = C.REG[key]
        await state.set_state(S.wait)
        await state.update_data(act="gm_edit", scope=scope, key=key, mode=mode)
        await cb.answer()
        return await _show(cb, await _prompt(chat, scope, key, spec, mode), kb([[btn("🔙 برگشت", f"gmp:p:{scope}:{PAGE_OF.get(key, 'home')}", color="blue")]]))
    if act == "rp" and key in C.PAGES:
        await C.drop_many(chat, [k for k in C.page_keys(key) if (C.overridden(chat, k) if chat is not None else C.has_global(k))])
        await cb.answer("↩️ برگشت")
        return await _show(cb, *await screen(scope, key, bot=cb.bot, owner=owner, real=real))
    if act == "ps" and key in C.PRESETS:
        for nm, val in C.PRESETS[key][1].items():
            await C.put(chat, nm, val)
        await cb.answer(f"✅ حالت {C.PRESETS[key][0]} اعمال شد", show_alert=True)
        return await _show(cb, *await screen(scope, "home", bot=cb.bot, owner=owner, real=real))
    if act == "ra":
        await cb.answer()
        what = "همه‌ی پیش‌فرض‌های کلی" if chat is None else "همه‌ی تنظیم‌های اختصاصی این گروه"
        return await _show(cb, f"♻️ {what} حذف و به حالت اولیه/پیش‌فرض کلی برگرده؟\n(متن‌ها، لیست کلمات، قفل‌ها و ... همه)",
                           kb([[btn("✅ بله", f"gmp:ray:{scope}", color="red"), btn("❌ نه", f"gmp:p:{scope}:home", color="green")]]))
    if act == "ray":
        names = [k[3:] for k in list(db.cache) if k.startswith("gm_")] if chat is None else C.overrides_of(chat)
        for nm in names:
            await C.drop(chat, nm)
        await cb.answer("♻️ انجام شد")
        return await _show(cb, *await screen(scope, "home", bot=cb.bot, owner=owner, real=real))
    await cb.answer()


async def _prompt(chat, scope: str, key: str, spec: dict, mode: str) -> str:
    t = spec["t"]
    label = spec["label"]
    out = [f"✏️ <b>{label}</b>", "", await scope_title(scope)]
    if spec.get("help"):
        out.append(spec["help"])
    cur = C.raw(chat, key)
    if t == "html":
        out.append(f"\n<b>مقدار فعلی:</b>\n{cur if cur and len(cur) < 1200 else ('—' if not cur else '(طولانی)')}")
        out.append("\nمتن جدید رو بفرست (فرمت‌دار هم میشه: بولد، ایتالیک، لینک و ...)." + spec.get("ph", ""))
    elif t == "pairs":
        items = C.pairs(chat, key)
        out.append("\n<b>مقدار فعلی:</b> " + (("، ".join(f"<code>{H.escape(k_)}</code>" for k_, _v in items[:60])) if items else "—"))
        out.append({"set": "\nلیست <b>جدید کامل</b> رو بفرست (جایگزین قبلی میشه).",
                    "add": "\nپاسخ‌هایی که می‌خوای <b>اضافه/عوض</b> بشن رو بفرست.",
                    "del": "\nکلمه‌هایی که می‌خوای <b>حذف</b> بشن رو بفرست (فقط کلمه، بدون پاسخ)."}.get(mode, "")
                   + "\nهر خط یه پاسخ: <code>کلمه | متن پاسخ</code>\nبرای خط جدید داخل پاسخ <code>\\n</code> بنویس (فرمت HTML مثل &lt;b&gt;بولد&lt;/b&gt; هم قبوله).")
    elif t == "list":
        items = [w for w in cur.split("\n") if w.strip()]
        out.append("\n<b>مقدار فعلی:</b> " + (("، ".join(f"<code>{H.escape(w)}</code>" for w in items[:60])) if items else "—"))
        out.append({"set": "\nلیست <b>جدید کامل</b> رو بفرست (جایگزین قبلی میشه).",
                    "add": "\nکلمه‌هایی که می‌خوای <b>اضافه</b> بشن رو بفرست.",
                    "del": "\nکلمه‌هایی که می‌خوای <b>حذف</b> بشن رو بفرست."}.get(mode, "") + "\nبا کاما (،) یا خط جدید جدا کن.")
    elif t == "num":
        out.append(f"\n<b>مقدار فعلی:</b> <code>{H.escape(cur)}</code>\nیه عدد بین {spec['lo']} تا {spec['hi']} بفرست.")
    elif t == "time":
        out.append(f"\n<b>مقدار فعلی:</b> <code>{H.escape(cur)}</code>\nساعت رو به فرمت <code>HH:MM</code> بفرست؛ مثلاً <code>23:30</code>.")
    elif t == "chatid":
        out.append(f"\n<b>مقدار فعلی:</b> <code>{H.escape(cur) or '—'}</code>\nآیدی عددی چت رو بفرست؛ مثلاً <code>-1001234567890</code>.")
    else:
        out.append(f"\n<b>مقدار فعلی:</b> <code>{H.escape(cur) or '—'}</code>\nمتن جدید رو بفرست.")
    out.append("\n↩️ برای برگشت به " + ("پیش‌فرض کلی" if chat is not None else "مقدار اولیه") + " بنویس: <code>حذف</code>")
    if spec.get("empty_ok"):
        out.append("🧼 برای خالی‌کردن بنویس: <code>خالی</code>")
    out.append("/cancel برای لغو")
    return "\n".join(out)


async def on_input(m: Message, state: FSMContext, data: dict, raw: str):
    """ورودی اونر موقع ویرایش یه تنظیم (از panel.on_wait صدا زده میشه)."""
    scope, key, mode = data.get("scope", "g"), data.get("key", ""), data.get("mode", "set")
    if not await can(m.bot, m.from_user.id, scope) or (key in C.OWNER_ONLY and not is_staff(m.from_user.id)):
        await state.clear()
        return await m.answer("⛔️ دسترسی نداری.")
    spec = C.REG.get(key)
    if not spec:
        await state.clear()
        return await m.answer("⚠️ این تنظیم دیگه نیست.")
    chat = _chat(scope)
    page = PAGE_OF.get(key, "home")
    bk = kb([[btn("🔙 برگشت", f"gmp:p:{scope}:{page}", color="blue")]])
    low = raw.strip().lower()
    t = spec["t"]
    if low in RESET_WORDS:
        await C.drop(chat, key)
        await state.clear()
        return await m.answer("↩️ برگشت به " + ("پیش‌فرض کلی." if chat is not None else "مقدار اولیه."), reply_markup=bk)
    if spec.get("empty_ok") and low in EMPTY_WORDS:
        await C.put(chat, key, "")
        await state.clear()
        return await m.answer("🧼 خالی شد.", reply_markup=bk)
    if not raw:
        return await m.answer("⚠️ مقدار بفرست (یا /cancel).")
    prev = ""
    if t == "num":
        try:
            v = float(raw.translate(_DIG).replace(",", "."))
        except ValueError:
            return await m.answer("⚠️ فقط عدد بفرست.")
        if not (spec["lo"] <= v <= spec["hi"]):
            return await m.answer(f"⚠️ عدد باید بین {spec['lo']} و {spec['hi']} باشه.")
        await C.put(chat, key, str(int(v)))
    elif t == "time":
        mt = re.fullmatch(r"(\d{1,2})[:٫.](\d{2})", raw.translate(_DIG).strip())
        if not mt or int(mt.group(1)) > 23 or int(mt.group(2)) > 59:
            return await m.answer("⚠️ ساعت نامعتبره؛ مثل <code>23:30</code> بفرست.")
        await C.put(chat, key, f"{int(mt.group(1)):02d}:{mt.group(2)}")
    elif t == "chatid":
        v = raw.translate(_DIG).strip()
        if not re.fullmatch(r"-?\d{5,20}", v):
            return await m.answer("⚠️ آیدی عددی نامعتبره؛ مثل <code>-1001234567890</code>.")
        await C.put(chat, key, v)
    elif t == "pairs":
        cur = C.pairs(chat, key)
        if mode == "del":
            rm = {gm.norm_text(w) for w in re.split(r"[,\n،]+", raw) if w.strip()}
            new = [(k_, v_) for k_, v_ in cur if gm.norm_text(k_) not in rm]
        else:
            add = []
            for ln in raw.split("\n"):
                k_, sep, v_ = ln.partition("|")
                if sep and k_.strip() and v_.strip():
                    add.append((k_.strip(), v_.replace("\\n", "\n").strip()))
            if not add:
                return await m.answer("⚠️ هر خط باید به شکل <code>کلمه | متن پاسخ</code> باشه.")
            base = [] if mode == "set" else [(k_, v_) for k_, v_ in cur if gm.norm_text(k_) not in {gm.norm_text(a) for a, _b in add}]
            new = base + add
        await C.put(chat, key, "\n".join(C.pair_line(k_, v_) for k_, v_ in new[:200]))
        prev = f"\nتعداد: <b>{len(new[:200])}</b>"
    elif t == "list":
        words = list(dict.fromkeys(w.strip() for w in re.split(r"[,\n،]+", raw) if w.strip()))
        if not words:
            return await m.answer("⚠️ حداقل یه مورد بفرست.")
        if key == "link_allow":
            words = [gm._dom(w) for w in words if gm._dom(w)]
        cur = C.lst(chat, key)
        if mode == "add":
            have = {w.lower() for w in cur}
            words = cur + [w for w in words if w.lower() not in have]
        elif mode == "del":
            rm = {w.lower() for w in words}
            words = [w for w in cur if w.lower() not in rm]
        await C.put(chat, key, "\n".join(words[:500]))
        prev = f"\nتعداد: <b>{len(words[:500])}</b>"
    elif t == "html":
        await C.put(chat, key, m.html_text)
        sample = fill(m.html_text, user=m.from_user, chat=type("Ch", (), {"title": "گروه نمونه"})(), botname="",
                      extra={"{minutes}": 10, "{reason}": "نمونه", "{warns}": 1, "{max}": 3, "{action}": "سکوت", "{sec}": 60,
                             "{count}": 100, "{from}": "00:00", "{to}": "07:00"})
        prev = "\nپیش‌نمایش:\n\n" + sample
    else:
        mx = spec.get("maxlen", 200)
        await C.put(chat, key, raw[:mx])
    await state.clear()
    try:
        await m.answer("✅ ذخیره شد." + prev, reply_markup=bk)
    except Exception:
        await m.answer("✅ ذخیره شد.", reply_markup=bk)


# ====================== ورود «مدیر ربات» (نه اونر) به این پنل ======================
@router.callback_query(F.data == "gmx:open")
async def cb_gmx_open(cb: CallbackQuery, state: FSMContext):
    if not is_staff(cb.from_user.id):
        return await cb.answer("⛔️ دسترسی نداری.", show_alert=True)
    await state.clear()
    await cb.answer()
    await _show(cb, *await screen("g", "home", bot=cb.bot, owner=True, real=is_owner(cb.from_user.id)))
