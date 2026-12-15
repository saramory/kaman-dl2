"""پنل بازی‌های جدید (🎮 بازی‌ها ← 🧩 بازی‌های جدید): هر بازی یه صفحه‌ی تنظیمات، یه صفحه‌ی «دکمه‌ها و رنگ‌ها» و یه صفحه‌ی «متن‌ها» داره.
ویرایش از همون ساز و کار پنل اصلیه (f: متن/عدد، c: رنگ، t: کلید روشن/خاموش) فقط ثبت‌شدن فیلدها اینجا انجام میشه."""
import functools
import html as H
import json

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import mg_quiz
import mgcfg as C
from db import db
from i18n import tr
from ui import COLOR_DOT, btn, is_owner, kb

router = Router()
NOTIFY_KEY = "notify_games"


def _fid(gid, kind, name):
    return C.key(gid, kind, name)


def register(FIELDS: dict, TOGGLES: dict, COLOR_MENU: dict, PARENT: dict):
    """فیلدها، کلیدها، رنگ‌ها و مسیر breadcrumb همه‌ی بازی‌های جدید رو تو ساختار پنل ثبت می‌کنه."""
    TOGGLES[NOTIFY_KEY] = "notif"
    PARENT["mg"] = ("games", "🧩 بازی‌های جدید")
    PARENT["mg_qbank"] = ("mg_quiz", "🧠 بانک سؤال")
    for gid, g in C.REG.items():
        page = f"mg_{gid}"
        PARENT[page] = ("mg", g["fa"])
        PARENT[page + "_txt"] = (page, "💬 متن‌ها")
        PARENT[page + "_btn"] = (page, "🔘 دکمه‌ها و رنگ‌ها")
        TOGGLES[f"mg_{gid}_on"] = page
        FIELDS[f"mg_{gid}_words"] = dict(key=f"mg_{gid}_words", kind="text", menu=page, maxlen=200, prompt=(
            f"✏️ <b>کلمه‌های شروع {g['fa']}</b>\nچند کلمه/عبارت بفرست و با کاما (،) جدا کن. هر کی دقیقاً یکی‌شون رو بنویسه بازی شروع میشه.\n"
            f"بعضی بازی‌ها آرگومان هم می‌گیرن (مثلاً «قرعه ۳» یا «کوییز ۱۰» یا «حدس عدد ۵۰۰»).\nمثال: <code>{g['words']}</code>"))
        FIELDS[f"mg_{gid}_label"] = dict(key=f"mg_{gid}_label", kind="text", menu=page, maxlen=30, clear=True, prompt=(
            f"🏷 <b>نام نمایشی {g['fa']}</b> (جای <code>{{game}}</code> تو متن‌ها، جدول برترین‌ها و گزارش‌ها میاد).\nبرای برگشت به پیش‌فرض بنویس: <code>حذف</code>"))
        for n in g["nums"]:
            k = _fid(gid, "n", n["name"])
            FIELDS[k] = dict(key=k, kind="num", menu=page, lo=n["lo"], hi=n["hi"], integer=n["integer"],
                             prompt=f"<b>{n['label']}</b>\n{n['prompt']}\nعدد بین {n['lo']} و {n['hi']} بفرست.")
        for s in g["syms"]:
            k = _fid(gid, "s", s["name"])
            FIELDS[k] = dict(key=k, kind="text", menu=page + "_btn", maxlen=120, prompt=f"<b>{s['label']}</b>\n{s['prompt']}")
        for o in g["opts"]:
            TOGGLES[_fid(gid, "o", o["name"])] = page
        for b in g["btns"]:
            k = _fid(gid, "b", b["name"])
            FIELDS[k] = dict(key=k, kind="text", menu=page + "_btn", maxlen=60, prompt=(
                f"✏️ <b>{b['label']}</b>\nمتن جدید دکمه رو بفرست (ایموجی هم می‌تونی بذاری)."
                + ("\nجایگذاری: <code>{game}</code> = نام فیلتر" if gid == "top" and b["name"] == "filter" else "")))
            COLOR_MENU[_fid(gid, "c", b["name"])] = page + "_btn"
        for c in g["cols"]:
            COLOR_MENU[_fid(gid, "c", c["name"])] = page + "_btn"
        for t in g["texts"]:
            k = _fid(gid, "t", t["name"])
            ph = ("\n\n<b>جایگذاری‌ها:</b>\n<code>{icon}</code> = ایموجی بازی | <code>{game}</code> = نام بازی\n" + t["ph"]) if t["ph"] else ""
            FIELDS[k] = dict(key=k, kind=t["kind"], menu=page + "_txt", maxlen=300 if t["kind"] == "text" else 4000,
                             clear=(t["name"] == "footer"), prompt=f"<b>{t['label']}</b>\nمتن جدید رو بفرست." + (" (فرمت‌دار هم میشه)" if t["kind"] == "html" else " (متن ساده)") + ph)


def _dot(v):
    return COLOR_DOT.get(v if v in COLOR_DOT else "none", "⚪️")


def _tg(on, label, cb):
    return btn(f"{'✅' if on else '❌'} {label}", cb, color="green" if on else "red")


def _back(to):
    return [btn("🔙 برگشت", f"m:{to}", color="blue")]


async def menu(name: str):
    """صفحه‌های mg / mg_<بازی> / mg_<بازی>_btn / mg_<بازی>_txt / mg_qbank؛ None = این صفحه مال ما نیست."""
    if name == "mg":
        return await _hub()
    if name == "mg_qbank":
        return await qbank_view(0)
    rest = name[3:]
    for sfx, fn in (("_btn", _btn_page), ("_txt", _txt_page)):
        if rest.endswith(sfx) and rest[:-len(sfx)] in C.REG:
            return await fn(rest[:-len(sfx)])
    if rest in C.REG:
        return await _game_page(rest)
    return None


async def _hub():
    rows, pair = [], []
    for gid in C.ORDER:
        g, on = C.REG[gid], await C.on(gid)
        pair.append(btn(f"{'✅' if on else '❌'} {g['icon']} {await C.label(gid)}", f"m:mg_{gid}", color="green" if on else "red"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([btn("🧠 بانک سؤال کوییز", "m:mg_qbank", color="blue")])
    rows.append([_tg(await db.gb(NOTIFY_KEY), "گزارش شروع هر بازی/دوئل به اونرها", f"t:{NOTIFY_KEY}@mg")])
    rows.append(_back("games"))
    n = (await db.one("SELECT COUNT(*) FROM quiz_bank WHERE active=1"))[0]
    return ("🧩 <b>بازی‌های جدید</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
            "این بازی‌ها با متن و دکمه ساخته شدن و <b>همه‌چیزشون</b> (کلمه‌ی شروع، متن‌ها، متن و رنگ دکمه‌ها، نمادها، مهلت‌ها) از اینجا قابل تنظیمه.\n"
            "روشن/خاموش‌بودن کلی، حالت تطبیق کلمه، محدوده و فاصله‌ی بازی هر نفر از صفحه‌ی «🎮 بازی‌ها» اعمال میشه.\n\n"
            "❌⭕ دوز • ✊ سنگ‌کاغذقیچی • 🔢 حدس عدد • 🎰 قرعه‌کشی • 🧠 کوییز • ♟ شطرنج • 🃏 اونو • 🏆 جدول برترین‌ها (<code>/top</code>)\n\n"
            f"🧠 سؤال‌های فعال کوییز: <b>{n}</b>\n"
            "📩 با «گزارش شروع بازی» هر وقت کسی (غیر اونر) دوئل یا هر بازی‌ای رو شروع کنه، اسم، یوزرنیم، آیدی عددی، بازی و چتش میاد پیوی اونرها.\n\n"
            "یه بازی رو انتخاب کن 👇", kb(rows))


async def _game_page(gid):
    g = C.REG[gid]
    on = await C.on(gid)
    rows = [[_tg(on, f"{g['icon']} {await C.label(gid)} روشن", f"t:mg_{gid}_on")],
            [btn("✏️ کلمه‌های شروع", f"f:mg_{gid}_words", color="blue"), btn("🏷 نام نمایشی", f"f:mg_{gid}_label", color="blue")]]
    pair = []
    lines = []
    for n in g["nums"]:
        v = await db.get(C.key(gid, "n", n["name"]))
        lines.append(f"• {n['label']}: <code>{H.escape(v)}</code>")
        pair.append(btn(f"{n['label']}: {v}", f"f:{C.key(gid, 'n', n['name'])}"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    for o in g["opts"]:
        k = C.key(gid, "o", o["name"])
        rows.append([_tg(await db.gb(k), o["label"], f"t:{k}")])
    sub = []
    if g["btns"] or g["cols"] or g["syms"]:
        sub.append(btn("🔘 دکمه‌ها و رنگ‌ها", f"m:mg_{gid}_btn", color="green"))
    if g["texts"]:
        sub.append(btn("💬 متن‌ها", f"m:mg_{gid}_txt", color="green"))
    rows.append(sub)
    if gid == "quiz":
        rows.append([btn("🧠 بانک سؤال (افزودن/ویرایش/حذف)", "m:mg_qbank", color="blue")])
    rows.append([btn("♻️ برگشت همه‌ی تنظیمات این بازی به پیش‌فرض", f"mgp:reset:{gid}", color="red")])
    rows.append(_back("mg"))
    words = await db.get(f"mg_{gid}_words")
    return (f"{g['icon']} <b>{await C.label(gid)}</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
            f"{'🟢 روشن' if on else '🔴 خاموش'}\n🔤 کلمه‌های شروع: <code>{H.escape(words)}</code>\n\n"
            + ("\n".join(lines) + "\n\n" if lines else "") + "برای ویرایش روی هر مورد بزن 👇", kb(rows))


async def _lang_note():
    from panel import active_langs, edit_lang, lang_label
    if await edit_lang() != "fa" or len(await active_langs()) > 1:
        return f"🌐 <b>زبان در حال ویرایش: {await lang_label()}</b> (از منوی 🌍 زبان‌ها عوضش کن)\n\n"
    return ""


async def _btn_page(gid):
    g = C.REG[gid]
    rows = []
    for b in g["btns"]:
        v = await tr(C.key(gid, "b", b["name"]), "fa")
        col = await db.get(C.key(gid, "c", b["name"]))
        rows.append([btn(f"✏️ {b['label']}: {v[:24]}", f"f:{C.key(gid, 'b', b['name'])}"), btn(f"🎨 {_dot(col)}", f"c:{C.key(gid, 'c', b['name'])}")])
    for c in g["cols"]:
        col = await db.get(C.key(gid, "c", c["name"]))
        rows.append([btn(f"🎨 {c['label']} {_dot(col)}", f"c:{C.key(gid, 'c', c['name'])}")])
    for s in g["syms"]:
        v = await db.get(C.key(gid, "s", s["name"]))
        rows.append([btn(f"{s['label']}: {v[:24]}", f"f:{C.key(gid, 's', s['name'])}")])
    rows.append(_back(f"mg_{gid}"))
    return (f"🔘 <b>دکمه‌ها و رنگ‌های {await C.label(gid)}</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n" + await _lang_note() +
            "✏️ = متن دکمه | 🎨 = رنگ دکمه (آبی/سبز/قرمز/بدون رنگ)\nروی هر مورد بزن تا عوضش کنی 👇", kb(rows))


async def _txt_page(gid):
    g = C.REG[gid]
    rows, pair = [], []
    for t in g["texts"]:
        pair.append(btn(t["label"][:34], f"f:{C.key(gid, 't', t['name'])}"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append(_back(f"mg_{gid}"))
    return (f"💬 <b>متن‌های {await C.label(gid)}</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n" + await _lang_note() +
            "هر پیام و پاپ‌آپ این بازی رو می‌تونی عوض کنی. تو هر مورد لیست جایگذاری‌ها (مثل <code>{winner}</code>) نوشته شده.\n"
            "برای برگشت یه متن به پیش‌فرض، موقع ویرایش بنویس: <code>حذف</code>", kb(rows))


def _owner(fn):
    @functools.wraps(fn)
    async def w(cb: CallbackQuery, *a, **kw):
        if not is_owner(cb.from_user.id):
            return await cb.answer("⛔️ فقط اونر", show_alert=True)
        return await fn(cb, *a, **kw)
    return w


async def _show(cb: CallbackQuery, text, markup):
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            raise


# ====================== ریست یه بازی ======================
@router.callback_query(F.data.startswith("mgp:"))
@_owner
async def cb_reset(cb: CallbackQuery):
    _, act, gid = cb.data.split(":")
    if gid not in C.REG:
        return await cb.answer()
    if act == "reset":
        await _show(cb, f"♻️ همه‌ی تنظیمات <b>{await C.label(gid)}</b> (کلمه‌ها، متن‌ها، دکمه‌ها، رنگ‌ها، عددها، ترجمه‌ها) به پیش‌فرض برگرده؟",
                    kb([[btn("✅ بله، برگردون", f"mgp:resety:{gid}", color="red"), btn("❌ نه", f"m:mg_{gid}", color="green")]]))
        return await cb.answer()
    if act == "resety":
        pre = f"mg_{gid}_"
        for k in [k for k in list(db.cache) if k.startswith(pre)]:
            await db.unset(k)
        text, mk = await _game_page(gid)
        await _show(cb, "♻️ <i>برگشت به پیش‌فرض انجام شد.</i>\n\n" + text, mk)
        await cb.answer("✅")


# ====================== بانک سؤال کوییز ======================
PAGE = 8


async def qbank_view(page: int = 0):
    items, total = await mg_quiz.bank_list(page * PAGE, PAGE)
    pages = max(1, -(-total // PAGE))
    page = min(page, pages - 1)
    rows = [[btn(f"{'✅' if q['active'] else '⏸'} {q['q'][:34]}", f"qz:v:{q['id']}")] for q in items]
    nav = []
    if page > 0:
        nav.append(btn("◀️", f"qz:pg:{page - 1}"))
    nav.append(btn(f"{page + 1}/{pages}", "noop2"))
    if page < pages - 1:
        nav.append(btn("▶️", f"qz:pg:{page + 1}"))
    rows += [nav, [btn("➕ افزودن سؤال (تکی یا گروهی)", "qz:add", color="green")], _back("mg_quiz")]
    act = (await db.one("SELECT COUNT(*) FROM quiz_bank WHERE active=1"))[0]
    return (f"🧠 <b>بانک سؤال کوییز</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\nکل سؤال‌ها: <b>{total}</b> | فعال: <b>{act}</b>\n"
            "سؤال‌های ⏸ تو کوییز نمیان. روی هر سؤال بزن تا ببینی/ویرایش/حذف کنی.", kb(rows))


def block_of(q) -> str:
    lines = [q["q"]] + [o + (" ✅" if i == q["ans"] else "") for i, o in enumerate(q["opts"])]
    if q["expl"]:
        lines.append("توضیح: " + q["expl"])
    return "\n".join(lines)


FORMAT = ("<b>قالب:</b>\nخط اول = سؤال\nخط‌های بعد = گزینه‌ها (۲ تا ۱۰ تا) — جلوی گزینه‌ی درست <code>✅</code> یا <code>*</code> بذار\n"
          "خط اختیاری آخر: <code>توضیح: ...</code> (بعد از جواب دادن تو نظرسنجی نشون داده میشه)\n"
          "چند سؤال رو با <b>یه خط خالی</b> از هم جدا کن.\n\n<b>مثال:</b>\n<code>پایتخت فرانسه کدومه؟\nلندن\nپاریس ✅\nرم\nتوضیح: پاریس از قرن‌ها پیش پایتخت فرانسه است.</code>")


@router.callback_query(F.data.startswith("qz:"))
@_owner
async def cb_qz(cb: CallbackQuery, state: FSMContext):
    from panel import S
    parts = cb.data.split(":")
    act = parts[1]
    arg = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    if act == "pg":
        await _show(cb, *await qbank_view(arg))
        return await cb.answer()
    if act == "add":
        await state.set_state(S.wait)
        await state.update_data(act="qz_add")
        await _show(cb, "➕ <b>افزودن سؤال</b>\n\n" + FORMAT + "\n\n/cancel برای لغو", kb([_back("mg_qbank")]))
        return await cb.answer()
    q = await mg_quiz.bank_get(arg)
    if not q:
        await _show(cb, *await qbank_view(0))
        return await cb.answer("این سؤال دیگه نیست")
    if act == "t":
        await db.x("UPDATE quiz_bank SET active=1-active WHERE id=?", arg)
        q = await mg_quiz.bank_get(arg)
        act = "v"
    if act == "v":
        opts = "\n".join(f"{'✅' if i == q['ans'] else '▫️'} {H.escape(o)}" for i, o in enumerate(q["opts"]))
        text = (f"🧠 <b>سؤال #{q['id']}</b> — {'✅ فعال' if q['active'] else '⏸ غیرفعال'}\n┄┄┄┄┄┄┄┄┄┄┄┄\n{H.escape(q['q'])}\n\n{opts}"
                + (f"\n\n💡 {H.escape(q['expl'])}" if q["expl"] else ""))
        await _show(cb, text, kb([[btn("⏸ غیرفعال" if q["active"] else "▶️ فعال", f"qz:t:{arg}", color="blue"), btn("🧪 تست", f"qz:test:{arg}", color="green")],
                                  [btn("✏️ ویرایش", f"qz:e:{arg}", color="blue"), btn("🗑 حذف", f"qz:d:{arg}", color="red")],
                                  [btn("🔙 لیست سؤال‌ها", "qz:pg:0", color="blue")]]))
        return await cb.answer()
    if act == "d":
        await _show(cb, f"🗑 سؤال #{arg} حذف بشه؟\n\n{H.escape(q['q'])}", kb([[btn("✅ بله، حذف کن", f"qz:dy:{arg}", color="red"), btn("❌ نه", f"qz:v:{arg}", color="green")]]))
        return await cb.answer()
    if act == "dy":
        await db.x("DELETE FROM quiz_bank WHERE id=?", arg)
        await _show(cb, *await qbank_view(0))
        return await cb.answer("🗑 حذف شد")
    if act == "test":
        try:
            await cb.bot.send_poll(cb.message.chat.id, q["q"][:300], [o[:100] for o in q["opts"]], type="quiz", correct_option_id=q["ans"],
                                   is_anonymous=True, explanation=q["expl"] or None)
        except Exception as e:
            return await cb.answer(f"⚠️ {str(e)[:150]}", show_alert=True)
        return await cb.answer("🧪")
    if act == "e":
        await state.set_state(S.wait)
        await state.update_data(act="qz_edit", qid=arg)
        await _show(cb, f"✏️ <b>ویرایش سؤال #{arg}</b>\nمتن زیر رو کپی کن، تغییر بده و بفرست:\n\n<code>{H.escape(block_of(q))}</code>\n\n" + FORMAT + "\n\n/cancel برای لغو",
                    kb([[btn("🔙 برگشت", f"qz:v:{arg}", color="blue")]]))
        return await cb.answer()
    await cb.answer()


async def on_quiz_text(m: Message, state: FSMContext, data: dict, raw: str):
    """متن ارسالی اونر موقع افزودن/ویرایش سؤال (از panel.on_wait صدا زده میشه)."""
    items, errs = mg_quiz.parse_blocks(raw)
    bk = kb([_back("mg_qbank")])
    err = ("\n\n⚠️ " + "\n⚠️ ".join(errs[:8])) if errs else ""
    if not items:
        return await m.answer("⚠️ سؤال معتبری پیدا نشد." + err + "\n\nدوباره بفرست یا /cancel", reply_markup=bk)
    if data.get("act") == "qz_edit":
        it = items[0]
        await db.x("UPDATE quiz_bank SET q=?,opts=?,ans=?,expl=? WHERE id=?", it["q"], json.dumps(it["opts"], ensure_ascii=False), it["ans"], it["expl"], data.get("qid"))
        await state.clear()
        return await m.answer(f"✅ سؤال #{data.get('qid')} ویرایش شد." + err, reply_markup=bk)
    n = await mg_quiz.bank_add(items)
    await state.clear()
    await m.answer(f"✅ {n} سؤال اضافه شد." + err, reply_markup=bk)
