"""پنل مدیریت (فقط اونر): همه‌ی تنظیمات از اینجا عوض میشن."""
import asyncio
import functools
import html as H
import json
import logging
import sys
import time

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramMigrateToChat, TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import ckpanel
import games
import gmpanel
import mgpanel
import music
import persist
from db import db
from games import GAMES, WIN_HINT
from i18n import LANG_ORDER, LANGS, TRANSLATABLE, active_langs, default_lang, lkey, tr
from ui import (START_ITEMS, MAX_PER_ROW, get_layout, save_layout, start_item_hidden, ANIM_TARGETS, adult_help_html, jagh_save, jagh_triggers, send_jagh, BG, COLOR_DOT, COLORS, PENDING, SCOPES, btn, adult_choice_rows, choice_rows, is_mgr, is_owner, kb, lang_picker_kb, loading_interval, safe_delete, send_animated,
                send_autoreply, spawn, start_loading, stop_task, welcome_kb)
import timing as T
from routes import DEFAULT_ROUTES, format_routes, host_of, norm_domain, parse_routes
from userbot import Btn, Choice, userbot
from utils import (AR_MODES, AR_SCOPES, CAP_PRESETS, KIND_ICON, LOAD_PRESETS, STYLE_NAMES, STYLE_ORDER, clamp, fill,
                   norm_text, norm_url, now_local, parse_frames, parse_styles, download_report, parse_when, start_report, strip_tags,
                   style_caption)

log = logging.getLogger("panel")
router = Router()
DELETE_WORDS = {"حذف", "delete", "remove", "clear", "خاموش", "off"}


class S(StatesGroup):
    wait = State()


# ====================== تعریف فیلدهای قابل ویرایش ======================
PH = ("\n\n<b>جایگذاری‌ها:</b> <code>{botname} {name} {mention} {username} {group} {date} {time}</code>\n"
      "<b>انیمیشن تایپ:</b> <code>{animationtext}متن شما{/animationtext}</code> (هر چی بینشون باشه تایپ میشه)")
FIELDS = {
    "name": dict(key="bot_name", kind="html", menu="content",
                 prompt="🏷 اسم جدید ربات رو بفرست.\nبا خود تلگرام بولد/ایتالیک/ایموجی و... فرمتش کن؛ همونطور که بفرستی ذخیره میشه."),
    "src": dict(key="source_bot", kind="src", menu="dlhub",
                prompt="🤖 یوزرنیم بات منبع رو بفرست (مثلاً <code>@MegaSaverBot</code>)."),
    "pw": dict(key="pv_welcome", kind="html", menu="texts", prompt="💬 متن خوش‌آمد پیوی رو بفرست (فرمت‌دار)." + PH),
    "gw": dict(key="group_welcome", kind="html", menu="texts", prompt="👋 متن خوش‌آمد گروه رو بفرست (فرمت‌دار)." + PH),
    "gwarn": dict(key="group_warn", kind="html", menu="texts",
                  prompt="⚠️ متنی که وقتی بات ادمین نیست (و لینک‌های گروه رو نمی‌بینه) به خوش‌آمد گروه اضافه میشه."),
    "help": dict(key="help_text", kind="html", menu="texts",
                 prompt="📖 متن راهنما رو بفرست (فرمت‌دار؛ بولد، نقل‌قول و ... همه‌چی ذخیره میشه)." + PH +
                        "\n<code>{platforms}</code> = لیست پلتفرم‌های پشتیبانی‌شده"),
    "pphoto": dict(key="pv_photo", kind="photo", menu="texts", prompt="🖼 عکس خوش‌آمد پیوی رو بفرست."),
    "gphoto": dict(key="group_photo", kind="photo", menu="texts", prompt="🖼 عکس خوش‌آمد گروه رو بفرست."),
    "foot": dict(key="footer", kind="html", menu="dl", clear=True,
                 prompt="📝 متنی که زیر کپشن همه‌ی مدیاها اضافه میشه رو بفرست (فرمت‌دار)."),
    "domains": dict(key="domains", kind="domains", menu="dlhub",
                    prompt="🌐 لیست دامنه‌های پشتیبانی‌شده رو بفرست (با کاما یا خط جدید)، مثلاً:\n<code>instagram.com, tiktok.com</code>"),
    "cd": dict(key="cooldown", kind="num", menu="access", lo=0, hi=3600, integer=True,
               prompt="⏱ فاصله‌ی مجاز بین دو درخواست هر کاربر (ثانیه). 0 = بدون محدودیت"),
    "cursor": dict(key="cursor", kind="text", menu="anim", clear=True, maxlen=8,
                   prompt="⌨️ نشانگر تایپ رو بفرست؛ هر کاراکتر/ایموجی‌ای که دوست داری (مثلاً <code>▌</code> یا <code>|</code> یا <code>✏️</code> یا <code>_</code>)."),
    "tdelay": dict(key="type_delay", kind="num", menu="speed", lo=0.2, hi=10,
                   prompt="⚡ فاصله‌ی بین هر فریم تایپ (ثانیه) رو بفرست؛ مثلاً <code>0.5</code>. کمتر = سریع‌تر."),
    "tframes": dict(key="type_frames", kind="num", menu="speed", lo=2, hi=40, integer=True,
                    prompt="🎞 حداکثر تعداد فریم تایپ رو بفرست (۲ تا ۴۰). بیشتر = نرم‌تر ولی ادیت بیشتر."),
    "ltext": dict(key="load_text", kind="html", menu="anim",
                  prompt="⏳ متن لودینگ رو بفرست (فرمت‌دار). بخش ثابت همین متنه.\n"
                         "جای بخش متحرک بنویس <code>{anim}</code> (اگه ننویسی آخر متن میاد).\n"
                         "<code>{sec}</code> = ثانیه‌ی سپری‌شده.\nمثال: <code>⏳ <b>در حال دریافت از سرور</b> {anim}</code>"),
    "lframes": dict(key="load_frames", kind="frames", menu="lframes",
                    prompt="🔄 فریم‌های بخش متحرک لودینگ رو بفرست؛ با <code>|</code> یا خط جدید جدا کن.\n"
                           "مثال: <code>▫️▫️▫️|◾️▫️▫️|◾️◾️▫️|◾️◾️◾️</code>"),
    "lint": dict(key="load_interval", kind="num", menu="speed", lo=0.3, hi=30,
                 prompt="⏱ فاصله‌ی تغییر فریم لودینگ (ثانیه، حداقل ۰.۳؛ مثلاً ۰.۵) رو بفرست.\n📍 تو <b>پیوی</b> همیشه اعمال میشه؛ تو گروه‌ها فقط اگه «سرعت انیمیشن لودینگ تو گروه‌ها» (✨ انیمیشن‌ها) روشن باشه. تو گروه کمترین مقدار ۰.۳ ثانیه‌ست (محدودیت فلود تلگرام)."),
    "qtpl": dict(key="q_tpl", kind="text", menu="qual", maxlen=40,
                 prompt="🏷 قالب متن دکمه‌های کیفیت.\n<code>{label}</code> = متن اصلی بات منبع\n<code>{q}</code> = فقط کیفیت (مثلاً 720p یا Audio)\n"
                        "مثال: <code>🎬 {q}</code>"),
    "qbig": dict(key="q_big_mb", kind="num", menu="qual", lo=0, hi=100000, integer=True,
                 prompt="⚖️ حد حجم (مگابایت) رو بفرست. دکمه‌هایی که حجمشون <b>از این بیشتر</b> باشه علامت می‌گیرن (مثلاً ⏳).\n"
                        "<code>0</code> = خاموش (رفتار عادی: متن دکمه همونی که بات منبع داده یا با «حذف ⏳»).\n"
                        "⚠️ حجم رو از خود متن دکمه‌ی بات منبع می‌خونم (مثل <code>720p (85MB)</code>)؛ اگه اون بات حجم ننویسه، چیزی برای مقایسه نیست."),
    "qmark": dict(key="q_big_mark", kind="text", menu="qual", maxlen=8,
                  prompt="🏷 علامتی که کنار دکمه‌های حجیم میاد رو بفرست (مثلاً <code>⏳</code> یا <code>⚠️</code> یا <code>📦</code>)."),
    "qhuge": dict(key="q_huge_mb", kind="num", menu="qual", lo=0, hi=100000, integer=True,
                  prompt="🚨 حد پله‌ی دوم (مگابایت) رو بفرست. دکمه‌هایی که حجمشون <b>از این بیشتر</b> باشه «علامت خیلی حجیم» می‌گیرن "
                         "(جای علامت پله‌ی اول).\nمثلاً پله‌ی اول <code>50</code> (⏳) و پله‌ی دوم <code>500</code> (🔴).\n"
                         "<code>0</code> = خاموش."),
    "qhmark": dict(key="q_huge_mark", kind="text", menu="qual", maxlen=8,
                   prompt="🏷 علامت پله‌ی دوم (خیلی حجیم) رو بفرست (مثلاً <code>🔴</code> یا <code>🚨</code> یا <code>🐘</code>)."),
    "lpick": dict(key="lang_pick_text", kind="html", menu="lang",
                  prompt="🌐 متنی که بالای دکمه‌های انتخاب زبان (زیر عکس خوش‌آمد) میاد.\n"
                         "پیشنهاد: اسم همه‌ی زبان‌ها رو یه جا بنویس تا کاربر ببینه."),
    "qhint": dict(key="choice_hint", kind="html", menu="qual", clear=True,
                  prompt="💬 <b>متن منوی کیفیت/فرمت</b>\nمتنی که زیر عنوان پیام انتخاب کیفیت میاد (مثلاً «کیفیت یا فرمت مورد نظر را انتخاب کنید»)."),
    "qhint2": dict(key="choice_hint_sub", kind="html", menu="qual", clear=True,
                   prompt="🌐 <b>متن منوی زبان</b>\nمتنی که وقتی بات منبع بعد از کیفیت، منوی «زبان» (زبان صدا و ...) میاره، زیر عنوان پیام نشون داده میشه "
                          "(مثلاً «زبان مورد نظر را انتخاب کنید»).\nبرای هر زبان رباتی جدا ذخیره میشه."),
    "bia": dict(key="bi_add_text", kind="text", menu="bi", maxlen=60, prompt="➕ متن دکمه‌ی «افزودن به گروه» رو بفرست."),
    "bih": dict(key="bi_help_text", kind="text", menu="bi", maxlen=60, prompt="📖 متن دکمه‌ی «راهنما» رو بفرست."),
    "bip": dict(key="bi_panel_text", kind="text", menu="bi", maxlen=60, prompt="🎛 متن دکمه‌ی «پنل مدیریت» رو بفرست."),
    # --- بخش +۱۸ ---
    "aload": dict(key="adult_load_text", kind="html", menu="adult_txt", clear=True,
                  prompt="⏳ <b>متن لودینگ دانلود +۱۸</b>\nمتنی که موقع دانلود ویدیو (بخش +۱۸) نشون داده میشه.\n"
                         "جای بخش متحرک بنویس <code>{anim}</code> (اگه ننویسی آخر متن میاد).\n"
                         "<code>{sec}</code> = ثانیه‌ی سپری‌شده.\nمثال: <code>🔞 <b>در حال دریافت ویدیو</b> {anim}</code>"),
    "awelcome": dict(key="adult_welcome", kind="html", menu="adult_txt",
                     prompt="📝 <b>متن معرفی بخش +۱۸</b> (وقتی کاربر دکمه‌ی بخش یا /adult رو می‌زنه).\n"
                            "جای فهرست سایت‌ها بنویس <code>{sites}</code>."),
    "aage": dict(key="adult_age_text", kind="html", menu="adult_txt",
                 prompt="🔞 <b>سؤال سن بعد از فرستادن لینک</b>\nفقط وقتی کاربر <b>لینک +۱۸</b> می‌فرسته نشون داده میشه؛ با «بله» همون لینک دانلود میشه "
                        "(دکمه‌های «بله/نه» خودکار اضافه میشن).\nفرمت‌دار بفرست (بولد، مونو، نقل‌قول و ...)."),
    "ahage": dict(key="adult_help_age_text", kind="html", menu="adult_txt",
                  prompt="📖 <b>سؤال سن موقع زدن دکمه‌ی راهنمای +۱۸</b>\nچیزی دانلود نمیشه؛ فقط برای دیدن راهنماست (دکمه‌های «بله/نه» خودکار اضافه میشن).\n"
                         "مثال: <code>🔞 <b>این بخش فقط برای افراد بالای ۱۸ سال است.</b>\nآیا ۱۸ سال دارید و می‌خواهید راهنمای دانلود را ببینید؟</code>"),
    "aenter": dict(key="adult_enter_age_text", kind="html", menu="adult_txt",
                   prompt="🚪 <b>سؤال سن موقع ورود به بخش +۱۸</b>\nوقتی کاربر دکمه‌ی بخش +۱۸ یا دستور /adult رو می‌زنه و هنوز سنش تأیید نشده."),
    "aoff": dict(key="adult_off_text", kind="html", menu="adult_txt",
                 prompt="🚫 <b>متنی که وقتی بخش +۱۸ خاموشه</b> برای لینک‌های اون سایت‌ها نشون داده میشه."),
    "abtn": dict(key="adult_btn_text", kind="text", menu="adult_txt", maxlen=60,
                 prompt="🔘 متن دکمه‌ی بخش +۱۸ تو منوی شروع رو بفرست."),
    "adom": dict(key="adult_domains", kind="domains", menu="adult",
                 prompt="🌐 <b>سایت‌های مجاز بخش +۱۸</b>\nدامنه‌ها رو بفرست (با کاما یا خط جدید جدا کن). فقط همین دامنه‌ها دانلود میشن.\n"
                        "مثال: <code>pornhub.com, xvideos.com</code>"),
    "amaxh": dict(key="adult_max_h", kind="num", menu="adult", lo=144, hi=2160, integer=True,
                  prompt="📺 حداکثر کیفیت دانلود (ارتفاع تصویر؛ مثلاً 480، 720 یا 1080). کیفیت بالاتر = حجم بیشتر."),
    "amaxmb": dict(key="adult_max_mb", kind="num", menu="adult", lo=10, hi=4000, integer=True,
                   prompt="💾 حداکثر حجم هر ویدیو (مگابایت). بزرگ‌تر از این دانلود نمیشه."),
    "aqtpl": dict(key="adult_q_tpl", kind="text", menu="adult_q", maxlen=40,
                  prompt="🏷 قالب متن دکمه‌های کیفیت +۱۸.\n<code>{label}</code> = کیفیت و حجم (مثلاً 720p (85MB))\n"
                         "<code>{q}</code> = فقط کیفیت (720p)\n<code>{size}</code> = فقط حجم\nمثال: <code>🎬 {label}</code>"),
    "aqhint": dict(key="adult_q_hint", kind="html", menu="adult_q",
                   prompt="💬 <b>متن بالای دکمه‌های کیفیت +۱۸</b>\nمتنی که قبل از دانلود، همراه دکمه‌های کیفیت نشون داده میشه."),
    "ahelpbtn": dict(key="adult_help_btn_text", kind="text", menu="adult_txt", maxlen=60,
                     prompt="📖 متن دکمه‌ی «راهنمای دانلود +۱۸» رو بفرست (تو منوی شروع پیوی برای کاربرها نمایش داده میشه)."),
    "ahelp": dict(key="adult_help_text", kind="html", menu="adult_txt",
                  prompt="📖 <b>متن راهنمای دانلود +۱۸</b> (وقتی کاربر دکمه‌ی راهنما رو می‌زنه).\n"
                         "جای فهرست سایت‌ها بنویس <code>{sites}</code>."),
    "ayes": dict(key="adult_yes_text", kind="text", menu="adult_txt", maxlen=60,
                 prompt="✅ متن دکمه‌ی «بله» تو تأیید سن رو بفرست."),
    "ano": dict(key="adult_no_text", kind="text", menu="adult_txt", maxlen=60,
                prompt="❌ متن دکمه‌ی «خیر» تو تأیید سن رو بفرست."),
    "ban": dict(kind="ban", menu="access", prompt="🚫 آیدی عددی کاربر رو بفرست (بن/آنبن میشه)."),
    "chadd": dict(kind="chadd", menu="chs",
                  prompt="🔒 یوزرنیم یا آیدی کانال رو بفرست (مثلاً <code>@mychannel</code>).\nبات باید توی اون کانال ادمین باشه."),
}
SYS_MSGS = [
    ("m_nolink", "msg_nolink", "🔗 بدون لینک"), ("m_off", "msg_off", "🔴 ربات خاموش"),
    ("m_ban", "msg_ban", "🚫 کاربر بن‌شده"), ("m_wait", "msg_wait", "⏱ کولداون"),
    ("m_join", "msg_join", "🔒 جوین اجباری"), ("m_fail", "msg_fail", "❌ دانلود نشد"),
    ("m_toobig", "msg_toobig", "📦 فایل حجیم"), ("m_error", "msg_error", "⚠️ خطای کلی"),
    ("m_notyours", "msg_notyours", "⛔️ دکمه‌ی دیگران"), ("m_expired", "msg_expired", "⌛️ انتخاب منقضی"),
    ("m_limit", "msg_limit", "📊 سقف روزانه"), ("m_relay", "msg_relay", "📤 انتقال فایل حجیم"),
    ("m_timeout", "msg_timeout", "⌛️ منبع دیر جواب داد"), ("m_slow", "msg_slow", "🐢 لینک سنگینه (صبر کن)"),
    ("m_fallback", "msg_fallback", "🔁 رفتن به راه دیگه"), ("m_dload", "direct_load_text", "⏳ لودینگ دانلود مستقیم"),
    ("m_unsup", "msg_unsupported", "🚫 لینک پشتیبانی نمیشه"), ("m_login", "msg_login", "🔐 سایت سرور رو بلاک کرده"),
    ("m_private", "msg_private", "🔒 محتوای خصوصی"), ("m_unavail", "msg_unavailable", "🚫 محتوا حذف شده/در دسترس نیست"),
    ("m_upcoming", "msg_upcoming", "⏳ پخش زنده/پریمیر شروع نشده"), ("m_flood", "msg_flood", "⏳ فلود تلگرام (شلوغی)"), ("m_spprog", "msg_sp_progress", "🎵 پیشرفت پلی‌لیست اسپاتیفای"),
    ("m_spdone", "msg_sp_done", "✅ پایان پلی‌لیست اسپاتیفای"),
]
for fid, key, label in SYS_MSGS:
    _anim = "\n<code>{anim}</code> = بخش متحرک | <code>{sec}</code> = ثانیه‌ی سپری‌شده"
    extra = {"msg_wait": "\n<code>{sec}</code> = ثانیه‌ی باقی‌مانده", "msg_toobig": "\n<code>{mb}</code> = حد مجاز به مگابایت",
             "msg_limit": "\n<code>{n}</code> = سقف روزانه", "msg_slow": _anim, "msg_fallback": _anim,
             "direct_load_text": _anim,
             "msg_sp_progress": "\n<code>{i}</code> = شماره‌ی آهنگ | <code>{n}</code> = تعداد کل | <code>{title}</code> = نام آهنگ | <code>{anim}</code> = بخش متحرک",
             "msg_sp_done": "\n<code>{ok}</code> = ارسال‌شده | <code>{n}</code> = کل | <code>{fail}</code> = ناموفق"}.get(key, "")
    FIELDS[fid] = dict(key=key, kind="html", menu="sys", prompt=f"{label}\nمتن جدید رو بفرست (فرمت‌دار)." + extra)

UI_TEXTS = [  # (fid, کلید، برچسب، نوع)  — همه برای هر زبان جدا ذخیره میشن
    ("u_ping", "ping", "🏓 جواب /ping", "html"),
    ("u_gon", "grp_on", "🟢 پیام فعال‌شدن تو گروه", "html"),
    ("u_goff", "grp_off", "🔴 پیام غیرفعال‌شدن تو گروه", "html"),
    ("u_jok", "join_ok_msg", "✅ پیام بعد از تأیید عضویت", "html"),
    ("u_jbtn", "join_btn", "🔘 دکمه‌ی «عضو شدم»", "text"),
    ("u_jnot", "join_not", "❌ پاپ‌آپ «هنوز عضو نشدی»", "text"),
    ("u_jalert", "join_ok_alert", "✅ پاپ‌آپ تأیید عضویت", "text"),
    ("u_busy", "busy", "⏳ پاپ‌آپ «در حال دریافت»", "text"),
    ("u_den", "adult_denied", "🔞 پاپ‌آپ «زیر ۱۸ سال»", "text"),
    ("u_aok", "adult_ok_msg", "🔞 پاپ‌آپ تأیید سن", "text"),
    ("u_lbtn", "lang_btn", "🌐 دکمه‌ی «زبان»", "text"),
    ("u_lsaved", "lang_saved", "✅ پاپ‌آپ «زبان تنظیم شد»", "text"),
    ("u_ladm", "lang_admin_only", "⛔️ پاپ‌آپ «فقط ادمین‌ها»", "text"),
]
for fid, key, label, kind in UI_TEXTS:
    FIELDS[fid] = dict(key=key, kind=kind, menu="sys2", maxlen=190,
                       prompt=f"{label}\nمتن جدید رو بفرست" + (" (فرمت‌دار)." if kind == "html" else " (متن ساده؛ پاپ‌آپ تلگرام فرمت نمی‌گیره، حداکثر ۱۹۰ کاراکتر)."))

ROUTE_ENGINES = ["source", "direct"]


def eng_label(e: str) -> str:
    return {"source": "بات منبع", "direct": "مستقیم"}.get(e, e)


FIELDS["rtdom"] = dict(kind="rtdom", menu="routes", prompt="🌐 دامنه‌ی پلتفرم رو بفرست (مثلاً <code>tiktok.com</code>).")
FIELDS["routes"] = dict(kind="routes", menu="routes", key="routes", prompt=(
    "🧭 <b>مسیر دانلود هر پلتفرم</b>\nهر خط: <code>دامنه = موتور۱, موتور۲</code> (به ترتیب امتحان میشن)\n\n"
    "موتورها:\n• <code>source</code> = بات منبع پیش‌فرض\n• <code>@MyBot</code> = یه بات منبع جدا فقط برای همین پلتفرم\n"
    "• <code>direct</code> = دانلود مستقیم روی خود سرور (yt-dlp)\n\nمثال:\n<code>youtube.com = @MyYoutubeBot, direct\n"
    "instagram.com = @MyInstaBot\nx.com = direct, source</code>\n\nپلتفرمی که اینجا نیست: بات منبع پیش‌فرض (و اگه «فال‌بک» روشنه، بعدش مستقیم).\n"
    "برای برگشت به پیش‌فرض بنویس: <code>حذف</code>"))
FIELDS["slowafter"] = dict(key="slow_after", kind="num", menu="routes", lo=0, hi=3600, integer=True,
                          prompt="🐢 بعد از چند ثانیه متن «لینک سنگینه؛ صبر کن» نشون داده بشه؟ (۰ = خاموش)")
FIELDS["dmaxh"] = dict(key="direct_max_h", kind="num", menu="routes", lo=144, hi=2160, integer=True,
                       prompt="📺 حداکثر کیفیت دانلود مستقیم (ارتفاع تصویر؛ مثلاً 480، 720 یا 1080).")
FIELDS["dmaxmb"] = dict(key="direct_max_mb", kind="num", menu="routes", lo=10, hi=4000, integer=True,
                        prompt="💾 حداکثر حجم هر فایل تو دانلود مستقیم (مگابایت). بالای ۵۰MB از طریق یوزربات فرستاده میشه.")
FIELDS["spmax"] = dict(key="sp_max_tracks", kind="num", menu="routes", lo=1, hi=500, integer=True,
                       prompt="🎵 حداکثر تعداد آهنگ یه پلی‌لیست/آلبوم اسپاتیفای که دانلود میشه.")
FIELDS["daudio"] = dict(key="direct_audio_domains", kind="domains", menu="routes",
                        prompt="🎧 سایت‌هایی که تو دانلود مستقیم همیشه به <b>mp3</b> تبدیل میشن (با کاما یا خط جدید).\n"
                               "مثال: <code>soundcloud.com, music.youtube.com</code>")
FIELDS["spcancel"] = dict(key="sp_cancel_text", kind="text", menu="routes", maxlen=40,
                          prompt="⛔️ متن دکمه‌ی «لغو» تو دانلود پلی‌لیست اسپاتیفای.")
for _k, (_d, _lo, _hi, _int, _g, _title, _help) in T.TIMINGS.items():  # همه‌ی زمان‌ها: فیلد خودکار
    FIELDS["T_" + _k] = dict(key=_k, kind="num", menu=f"times_{_g}", lo=_lo, hi=_hi, integer=_int, clear=True,
                             prompt=f"⏱ <b>{_title}</b>\n{_help}\n\nپیش‌فرض: <code>{_d}</code> | بازه‌ی مجاز: <code>{_lo}</code> تا <code>{_hi}</code>"
                                    f"\nبرای برگشت به پیش‌فرض بنویس: <code>حذف</code>")
FIELDS["dlim"] = dict(key="daily_limit", kind="num", menu="access", lo=0, hi=100000, integer=True,
                      prompt="📊 سقف دانلود هر کاربر در ۲۴ ساعت (۰ = نامحدود).")
FIELDS["arcd"] = dict(key="ar_cooldown", kind="num", menu="ar", lo=0, hi=3600, integer=True,
                      prompt="⏱ فاصله‌ی حداقلی بین دو پاسخ خودکار یکسان در هر چت (ثانیه). ۰ = بدون محدودیت")
FIELDS["jfr"] = dict(key="jagh_frames", kind="frames", menu="jagh", prompt=(
    "🎞 <b>فریم‌های انیمیشن حالت جق</b>\nهر فریم یه خط (یا با <code>|</code> جدا کن). بات به ترتیب ادیتشون می‌کنه.\n"
    "حداکثر ۴۰ فریم. مثال:\n<code>8✊===D\n8=✊==D\n8==✊=D</code>"))
FIELDS["jfin"] = dict(key="jagh_final", kind="html", menu="jagh", clear=True, prompt=(
    "📝 <b>متن بعد از انیمیشن</b>\nبعد از آخرین فریم نشون داده میشه (فرمت‌دار).\n"
    "<code>{mention}</code> = اسم کاربر | <code>{name}</code> | <code>{username}</code> | <code>{group}</code>"))
FIELDS["jdl"] = dict(key="jagh_delay", kind="num", menu="jagh", lo=0.4, hi=10,
                     prompt="⚡ فاصله‌ی بین فریم‌ها (ثانیه)؛ مثلاً <code>0.7</code>.\nکمتر از ۰.۴ مجاز نیست (محدودیت ادیت تلگرام تو گروه).")
FIELDS["jgd"] = dict(key="jagh_group_delay", kind="num", menu="jagh", lo=0.3, hi=10,
                     prompt="👥 سرعت فریم‌ها تو <b>گروه</b> (ثانیه)؛ مثلاً <code>1</code>.\nتو گروه فاصله‌ی فریم‌ها از این کمتر نمیشه. کمتر = سریع‌تر ولی ریسک فلود/وقفه‌ی تلگرام بیشتر. (تو پیوی همون «فاصله» بالا اعمال میشه)")
FIELDS["jcd"] = dict(key="jagh_cooldown", kind="num", menu="jagh", lo=0, hi=3600, integer=True,
                     prompt="⏱ فاصله‌ی حداقلی بین دو اجرای انیمیشن تو هر چت (ثانیه). ۰ = بدون محدودیت")
FIELDS["jadd"] = dict(kind="jadd", menu="jagh_tr", prompt=(
    "➕ <b>کلمه‌ی محرک جدید</b>\nیه یا چند کلمه بفرست (با کاما یا خط جدید جدا کن). هر وقت کسی هرجای جمله بنویسه، انیمیشن پخش میشه."))
FIELDS["gwin"] = dict(key="games_win_text", kind="html", menu="games", clear=True, prompt=(
    "🏆 <b>متن برنده شدن</b> (برای همه‌ی بازی‌ها؛ هر بازی می‌تونه متن مخصوص خودش هم داشته باشه)\n"
    "فرمت‌دار بفرست (بولد، نقل‌قول، ایموجی و ...).\n\n"
    "<b>جایگذاری‌ها:</b>\n<code>{username}</code> = @یوزرنیم برنده (اگه یوزرنیم نداشت، اسمش به‌صورت لینک)\n"
    "<code>{mention}</code> = اسم برنده (لینک‌دار) | <code>{name}</code> | <code>{id}</code> = آیدی عددی\n"
    "<code>{value}</code> = عددی که اومد | <code>{game}</code> = اسم بازی | <code>{emoji}</code> = ایموجی بازی | <code>{group}</code>\n\n"
    "مثال: <code>{username} تو برنده شدی! 🎉</code>\n\nبرای برگشت به متن پیش‌فرض بنویس: <code>حذف</code>"))
FIELDS["glose"] = dict(key="games_lose_text", kind="html", menu="games", clear=True, prompt=(
    "💬 <b>متن باختن</b>\nوقتی کسی نبرد این متن میاد. اگه نمی‌خوای بات چیزی بگه، بنویس <code>حذف</code>.\n"
    "جایگذاری‌ها مثل متن برد: <code>{username} {mention} {name} {id} {value} {game} {emoji}</code>\n\n"
    "مثال: <code>{mention} این دفعه نشد 😅</code>"))
FIELDS["dwin"] = dict(key="duel_win_text", kind="html", menu="games", clear=True, prompt=(
    "⚔️ <b>متن برنده‌ی دوئل</b>\nجایگذاری‌ها: <code>{username} {mention} {name} {id} {value} {game} {emoji}</code>\n\n"
    "مثال: <code>{username} دوئل رو برد! 🏆</code>\nبرای برگشت به پیش‌فرض بنویس: <code>حذف</code>"))
FIELDS["dmax"] = dict(key="duel_max_players", kind="num", menu="games", lo=2, hi=20, integer=True,
                      prompt="👥 حداکثر تعداد بازیکن تو دوئل چندنفره (۲ تا ۲۰). پیشنهاد: ۶ (محدودیت پیام تلگرام تو گروه‌ها)")
FIELDS["djoin"] = dict(key="duel_join_secs", kind="num", menu="games", lo=10, hi=600, integer=True,
                       prompt="⏳ مهلت پیوستن به دوئل (ثانیه)؛ بعدش اگه ≥۲ نفر بودن خودکار شروع میشه، وگرنه لغو.")
FIELDS["gcd"] = dict(key="games_cooldown", kind="num", menu="games", lo=0, hi=3600, integer=True,
                     prompt="⏱ فاصله‌ی حداقلی بین دو بازیِ <b>یک نفر</b> تو هر چت (ثانیه). ۰ = بدون محدودیت.\n(اونرها همیشه معاف‌ان.)")
FIELDS["gdel"] = dict(key="games_delay", kind="num", menu="games", lo=0, hi=15,
                      prompt="⏳ چند ثانیه صبر کنه تا انیمیشن ایموجی تموم شه و بعد نتیجه رو اعلام کنه؟\n"
                             "پیش‌فرض <code>4</code>؛ کمتر از ۳ باشه نتیجه قبل از ایستادن تاس لو میره.")
for _t, _label in ANIM_TARGETS.items():
    FIELDS[f"td_{_t}"] = dict(key=f"type_delay_{_t}", kind="num", menu=f"spt_{_t}", lo=0.2, hi=10, clear=True,
                              prompt=f"⚡ سرعت تایپ «{_label}» (ثانیه بین فریم‌ها)؛ مثلاً <code>0.4</code>.\n"
                                     "برای برگشت به مقدار کلی بنویس: <code>حذف</code>")
    FIELDS[f"tf_{_t}"] = dict(key=f"type_frames_{_t}", kind="num", menu=f"spt_{_t}", lo=2, hi=40, integer=True, clear=True,
                              prompt=f"🎞 تعداد فریم تایپ «{_label}» (۲ تا ۴۰).\nبرای برگشت به مقدار کلی بنویس: <code>حذف</code>")

TOGGLES = {  # کلید -> منوی برگشت
    "enabled": "main", "show_btns": "btns", "typing_on": "anim", "q_clean": "qual", "q_keep": "qual",
    "q_owner_only": "qual", "q_unk_mark": "qual", "qc_sub_inherit": "qual", "show_caption": "dl", "reply_pv": "dl", "del_link": "dl",
    "bi_add_on": "bi", "bi_help_on": "bi", "autoreply_on": "ar",
    "games_on": "games", "jagh_on": "jagh", "jagh_final_on": "jagh", "jagh_final_append": "jagh", "big_files": "dl", "owner_alerts": "notif",
    "notify_start": "notif", "notify_new_only": "notif", "notify_group_add": "notif", "load_speed_grp": "anim",
    "adult_on": "adult", "adult_groups": "adult", "adult_age_gate": "adult", "adult_btn_on": "adult_txt", "adult_big": "adult", "adult_q_pick": "adult_q", "adult_age_every": "adult", "adult_age_owner": "adult", "adult_help_on": "adult_txt", "adult_help_age_gate": "adult_txt", "adult_cache_on": "adult",
    "notify_dl": "notif", "fallback_direct": "routes", "direct_cache_on": "routes", "direct_q_on": "routes", "duel_on": "games",
    "lang_on": "lang", "lang_btn_on": "lang", **{f"lang_{c}": "lang" for c in LANG_ORDER},
}
COLOR_MENU = {"qc_360": "qual", "qc_480": "qual", "qc_720": "qual", "qc_1080": "qual", "qc_audio": "qual",
              "qc_other": "qual", "qc_sub": "qual", "qc_back": "qual", **{f"lc_{c}": "lang" for c in LANG_ORDER}, "bi_add_color": "bi", "bi_help_color": "bi", "bi_panel_color": "bi",
              "adult_btn_color": "adult_txt", "adult_yes_color": "adult_txt", "adult_help_btn_color": "adult_txt", "adult_no_color": "adult_txt",
              **{f"aqc_{k}": "adult_q" for k in ("360", "480", "720", "1080", "other")}}
SPEED_KEYS = {"type_delay": (0.2, 10), "load_interval": (0.3, 30), "type_frames": (2, 40)}

# ---- 🎵 آهنگ‌یاب ----
_MP = "\n\n<b>جایگذاری‌ها:</b> "
MUSIC_TEXTS = [  # (fid, کلید، برچسب، نوع، راهنمای جایگذاری)
    ("mlist", "music_list_text", "📋 متن بالای لیست نتایج", "html", "<code>{q}</code> = چیزی که جستجو شده"),
    ("mfound", "music_found_text", "✅ متن «آهنگ شناسایی شد»", "html", "<code>{title}</code> = نام آهنگ | <code>{artist}</code> = خواننده | <code>{q}</code>"),
    ("mfnl", "music_found_nolist", "😕 متن «شناسایی شد ولی لینک دانلود پیدا نشد»", "html", "<code>{title}</code> <code>{artist}</code> <code>{q}</code>"),
    ("mnf", "music_notfound_text", "❌ متن «آهنگ پیدا نشد»", "html", ""),
    ("mnq", "music_noquery_text", "💡 متن راهنما (وقتی /search بدون چیزی زده شد)", "html", ""),
    ("mnr", "music_nores_text", "🔍 متن «نتیجه‌ای نبود»", "html", "<code>{q}</code> = چیزی که جستجو شده"),
    ("mfail", "music_fail_text", "⚠️ متن «دانلود نشد»", "html", "<code>{title}</code> = اسم آهنگ"),
    ("mblk", "music_blocked_text", "🔐 متن «سایت دانلود رو بلاک کرده» (آهنگ)", "html", "<code>{title}</code> = اسم آهنگ (برای لینک‌ها خالیه)"),
    ("mnoa", "music_noaudio_text", "🔇 متن «صدایی تو فایل نبود»", "html", ""),
    ("mun", "music_unavail_text", "🚫 متن «شناسایی فعال نیست»", "html", ""),
    ("mtb", "music_toobig_text", "📦 متن «فایل بیشتر از ۲۰MB»", "html", ""),
    ("msch", "music_search_text", "⏳ لودینگ جستجو", "html", "<code>{anim}</code> = بخش متحرک | <code>{sec}</code> = ثانیه"),
    ("mrec", "music_recog_text", "⏳ لودینگ شناسایی", "html", "<code>{anim}</code> = بخش متحرک | <code>{sec}</code> = ثانیه"),
    ("mdlt", "music_dl_text", "⏳ لودینگ دانلود آهنگ", "html", "<code>{anim}</code> = بخش متحرک | <code>{sec}</code> = ثانیه"),
    ("mbmore", "music_more_btn", "➕ دکمه‌ی «بیشتر»", "text", ""),
    ("mbprev", "music_prev_btn", "⬅️ دکمه‌ی «قبلی»", "text", ""),
    ("mbaud", "music_audio_btn_text", "🎧 دکمه‌ی «دریافت صدای ویدیو»", "text", ""),
    ("mbrec", "music_recog_btn_text", "🎵 دکمه‌ی «شناسایی آهنگ» (زیر ویدیو)", "text", ""),
    ("mbdl", "music_dl_btn_text", "⬇️ دکمه‌ی «دانلود» (اینلاین)", "text", ""),
    ("mcard", "music_card_text", "🎵 متن کارت نتیجه‌ی شناسایی", "html", "<code>{title}</code> <code>{artist}</code> <code>{q}</code>"),
    ("mbart", "music_artist_btn", "🔍 دکمه‌ی «جستجو بر اساس خواننده»", "text", ""),
    ("mbwr", "music_wrong_btn", "❌ دکمه‌ی «آهنگ اشتباهه»", "text", ""),
    ("mblyr", "music_lyrics_btn", "🔤 دکمه‌ی «متن آهنگ» (زیر آهنگ)", "text", ""),
    ("mbg", "music_t_google", "دکمه‌ی Google", "text", ""),
    ("mby", "music_t_ytm", "دکمه‌ی YouTube Music", "text", ""),
    ("mbs", "music_t_spotify", "دکمه‌ی Spotify", "text", ""),
    ("mih", "music_inline_hint", "💬 عنوان راهنمای اینلاین (وقتی هنوز چیزی ننوشتن)", "text", ""),
    ("mihd", "music_inline_hint_desc", "💬 توضیح راهنمای اینلاین", "text", ""),
]
for _fid, _key, _label, _kind, _ph in MUSIC_TEXTS:
    FIELDS[_fid] = dict(key=_key, kind=_kind, menu="music_txt", maxlen=64 if _kind == "text" else 100,
                        prompt=f"{_label}\nمتن جدید رو بفرست" + (" (فرمت‌دار)." if _kind == "html" else ".") + (_MP + _ph if _ph else ""))
FIELDS["mtpl"] = dict(key="music_btn_tpl", kind="text", menu="music_txt", maxlen=60, prompt=(
    "🏷 <b>قالب متن دکمه‌ی هر آهنگ</b>\n<code>{title}</code> = نام آهنگ | <code>{artist}</code> = خواننده | <code>{dur}</code> = مدت (3:15)\n"
    "<code>{src}</code> = اسم منبع (YouTube ...) | <code>{icon}</code> = آیکن منبع\n\nمثال: <code>{icon} {title} — {artist} • {dur}</code>"))
FIELDS["mcount"] = dict(key="music_count", kind="num", menu="music", lo=3, hi=16, integer=True,
                        prompt="🔢 چند آهنگ تو هر صفحه‌ی لیست باشه؟ (۳ تا ۱۶)")
FIELDS["mtotal"] = dict(key="music_total", kind="num", menu="music", lo=4, hi=60, integer=True,
                        prompt="📚 حداکثر کل نتایج یه جستجو (با دکمه‌ی «بیشتر» صفحه‌به‌صفحه دیده میشن). (۴ تا ۶۰)")
FIELDS["minl"] = dict(key="music_inline_count", kind="num", menu="music", lo=3, hi=40, integer=True,
                      prompt="🔢 حداکثر نتیجه تو حالت اینلاین (۳ تا ۴۰)")
FIELDS["mmax"] = dict(key="music_max_min", kind="num", menu="music", lo=0, hi=600, integer=True,
                      prompt="⏱ آهنگ‌های طولانی‌تر از این (دقیقه) تو لیست نیان (میکس‌ها و ...). ۰ = خاموش")
FIELDS["mcd"] = dict(key="music_cd", kind="num", menu="music", lo=0, hi=3600, integer=True,
                     prompt="⏳ فاصله‌ی حداقلی بین دو جستجو/شناسایی هر کاربر (ثانیه). ۰ = بدون محدودیت")
FIELDS["mcmds"] = dict(key="music_cmds", kind="text", menu="music", maxlen=60, prompt=(
    "⌨️ دستورهایی که لیست آهنگ رو باز می‌کنن (بدون /، با کاما جدا کن).\nمثال: <code>search,music,ahang</code>\n"
    "(فقط حروف انگلیسی/عدد/_ ؛ تلگرام دستور فارسی نمی‌شناسه)"))
FIELDS["bkchat"] = dict(kind="bkchat", menu="bk", prompt=(
    "📍 <b>مقصد بکاپ</b>\nیه گروه/کانال خصوصی بساز، یوزربات رو توش عضو کن و یوزرنیم یا آیدی عددیش رو بفرست "
    "(مثلاً <code>@my_backups</code> یا <code>-1001234567890</code>).\nبرای برگشت به Saved Messages بنویس: <code>حذف</code>\n\n"
    "⚠️ برای اینکه بعد از دیپلوی (وقتی دیتابیس نیست) ربات بدونه از کجا بخونه، همین مقدار رو تو متغیرهای Railway هم بذار: "
    "<code>BACKUP_CHAT</code>."))
FIELDS["bkmin"] = dict(key="backup_tg_min", kind="num", menu="bk", lo=5, hi=1440, integer=True,
                       prompt="⏱ هر چند دقیقه یه بار دیتابیس تو Saved Messages بکاپ بشه؟ (فقط اگه چیزی عوض شده باشه) ۵ تا ۱۴۴۰")
FIELDS["bkkeep"] = dict(key="backup_tg_keep", kind="num", menu="bk", lo=1, hi=20, integer=True,
                        prompt="🗂 چند نسخه‌ی آخر بکاپ تو Saved Messages بمونه؟ (۱ تا ۲۰)")
TOGGLES["backup_tg_on"] = "bk"
FIELDS["mhttl"] = dict(key="music_help_ttl", kind="num", menu="music", lo=0, hi=3600, integer=True,
                       prompt="🕐 متن راهنمای آهنگ‌یاب (وقتی /search بدون چیزی زده میشه) بعد از چند ثانیه پاک بشه؟ ۰ = هیچ‌وقت پاک نشه")
FIELDS["mettl"] = dict(key="music_err_ttl", kind="num", menu="music", lo=0, hi=3600, integer=True,
                       prompt=("🕐 پیام خطای آهنگ (دانلود نشد / سایت بلاک کرده / چیزی پیدا نشد / ...) بعد از چند ثانیه پاک بشه؟ ۰ = پاک نشه\n"
                               "شامل خطای دانلود آهنگ از لینک (ساندکلود، اسپاتیفای، موزیک یوتیوب، ...) هم هست.\n"
                               "متن‌ها از «💬 متن‌ها و دکمه‌ها»: ⚠️ «دانلود نشد» و 🔐 «سایت بلاک کرده» (<code>{title}</code> = اسم آهنگ)."))
FIELDS["mtest"] = dict(kind="mtest", menu="music", prompt=(
    "🔎 <b>تست جستجو</b>\nیه اسم آهنگ بفرست تا همه‌ی منبع‌ها (یوتیوب، ساندکلود، اسپاتیفای، Deezer) و موتورهای شناسایی تست بشن "
    "و بگم کدوم کار می‌کنه و کدوم خطا میده."))

TOGGLES.update({  # آهنگ‌یاب
    "music_on": "music", "music_inline_on": "music", "music_recog_on": "music", "music_auto_pv": "music",
    "music_pv_text": "music", "music_auto_send": "music", "music_recog_btn": "music", "music_audio_btn": "music", "music_owner_only": "music",
    **{f"music_src_{k}": "music" for k in music.SRC_KEYS},
})
COLOR_MENU.update({f"music_c_{k}": "music_col" for k in ("yt", "sc", "sp", "dz", "more", "prev", "audio", "recog", "dl", "google", "ytm", "spotify", "artist", "wrong", "lyrics", "search")})


# ====================== v22: دکمه‌ی راهنمای موزیک، چیدمان منوی شروع، دوئل و متن‌های ریز ======================
FIELDS["bimh"] = dict(key="bi_mhelp_text", kind="text", menu="bi", maxlen=60,
                      prompt="🎵 متن دکمه‌ی «راهنمای دانلود موزیک» (زیر پیام شروع) رو بفرست.")
FIELDS["mguide"] = dict(key="music_guide_text", kind="html", menu="music_txt", prompt=(
    "🎵 <b>متن راهنمای دانلود موزیک</b>\nوقتی کاربر دکمه‌ی «راهنمای دانلود موزیک» رو بزنه همین متن براش فرستاده میشه (فرمت‌دار)." + PH +
    "\n<code>{commands}</code> = دستورهای آهنگ‌یاب (مثلاً /search /music) | <code>{sources}</code> = منبع‌های روشن | "
    "<code>{botusername}</code> = یوزرنیم بات"))
FIELDS["apv"] = dict(key="adult_pv_text", kind="html", menu="adult_txt",
                     prompt="🔒 <b>متن «این بخش فقط تو پیوی فعاله»</b>\nوقتی کسی تو گروه لینک +۱۸ می‌فرسته و بخش +۱۸ برای گروه‌ها بسته‌ست.")
FIELDS["dskip"] = dict(key="direct_q_skip", kind="domains", menu="routes", prompt=(
    "🚫 <b>سایت‌های تک‌کیفیت</b>\nدامنه‌هایی که برای دانلود مستقیم، منوی انتخاب کیفیت ندارن و بدون بررسی دانلود میشن "
    "(با کاما یا خط جدید جدا کن)."))
FIELDS["sbtn"] = dict(key="music_search_btn", kind="text", menu="music_txt", maxlen=30,
                      prompt="🔍 متن دکمه‌ی جستجوی کنار «متن آهنگ» (زیر آهنگ) رو بفرست.")
FIELDS["jch"] = dict(key="join_ch_tpl", kind="text", menu="chs", maxlen=40,
                     prompt="🏷 قالب متن دکمه‌ی هر کانال تو جوین اجباری.\n<code>{title}</code> = اسم کانال\nمثال: <code>📢 {title}</code>")
for _c in LANG_ORDER:
    FIELDS["ln_" + _c] = dict(key="ln_" + _c, kind="text", menu="langtxt", clear=True, maxlen=40,
                              prompt=f"🏷 متن دکمه‌ی زبان {LANGS[_c][0]} {LANGS[_c][1]} رو بفرست (مثلاً <code>{LANGS[_c][0]} {LANGS[_c][1]}</code>).")
UI_TEXTS += [
    ("u_dqh", "direct_q_hint", "🎬 متن منوی کیفیت (دانلود مستقیم)", "html"),
    ("u_dqa", "direct_q_audio", "🎵 دکمه‌ی «فقط صدا» (دانلود مستقیم)", "text"),
]
for fid, key, label, kind in UI_TEXTS[-2:]:
    FIELDS[fid] = dict(key=key, kind=kind, menu="sys2", maxlen=190,
                       prompt=f"{label}\nمتن جدید رو بفرست" + (" (فرمت‌دار)." if kind == "html" else "."))

# ⚔️ متن‌ها و دکمه‌های دوئل (برای هر زبان جدا)
_DP = "\n\n<b>جایگذاری‌ها:</b> "
DUEL_TEXTS = [  # (fid, کلید، برچسب، نوع، راهنمای جایگذاری)
    ("dtlobby", "duel_lobby", "👥 متن لابی (چندنفره)", "html",
     "<code>{emoji}</code> <code>{game}</code> <code>{creator}</code> <code>{players}</code> <code>{n}</code> <code>{max}</code> <code>{secs}</code>"),
    ("dtinv", "duel_invite", "⚔️ متن دعوت (دونفره)", "html", "<code>{emoji}</code> <code>{game}</code> <code>{creator}</code> <code>{target}</code> <code>{secs}</code>"),
    ("dtstart", "duel_started", "▶️ متن شروع دوئل", "html", "<code>{emoji}</code> <code>{game}</code> <code>{players}</code>"),
    ("dtretie", "duel_retie", "🤝 متن مساوی (دور بعد)", "html", "<code>{board}</code> = نتیجه‌ها | <code>{players}</code> = کسایی که دوباره می‌اندازن"),
    ("dtnowin", "duel_nowin", "🤝 متن بدون برنده", "html", "<code>{board}</code> <code>{rounds}</code> = تعداد دور"),
    ("dtpv", "duel_pv", "💬 متن «دوئل فقط تو گروه»", "html", ""),
    ("dtbusy", "duel_busy", "⏳ متن «چند دوئل باز هست»", "html", ""),
    ("dtexp", "duel_expired", "⌛ متن منقضی شدن", "html", ""),
    ("dtcan", "duel_cancelled", "❌ متن لغو دوئل", "html", ""),
    ("dtdec", "duel_declined", "❌ متن رد دعوت", "html", "<code>{user}</code> = کسی که رد کرد"),
    ("dtcrash", "duel_crash", "⚠️ متن خطای دوئل", "html", ""),
    ("dpover", "duel_p_over", "پاپ‌آپ: دوئل تموم شده", "text", ""),
    ("dpnocan", "duel_p_nocancel", "پاپ‌آپ: فقط سازنده لغو کنه", "text", ""),
    ("dpnotyou", "duel_p_notyou", "پاپ‌آپ: دعوت برای تو نیست", "text", ""),
    ("dpin", "duel_p_in", "پاپ‌آپ: تو لیستی", "text", ""),
    ("dpfull", "duel_p_full", "پاپ‌آپ: ظرفیت پره", "text", ""),
    ("dpjoin", "duel_p_joined", "پاپ‌آپ: ثبت شدی", "text", ""),
    ("dpnostart", "duel_p_nostart", "پاپ‌آپ: فقط سازنده شروع کنه", "text", ""),
    ("dpmin2", "duel_p_min2", "پاپ‌آپ: حداقل ۲ نفر", "text", ""),
]
for _fid, _key, _label, _kind, _ph in DUEL_TEXTS:
    FIELDS[_fid] = dict(key=_key, kind=_kind, menu="duel_txt", maxlen=190,
                        prompt=f"{_label}\nمتن جدید رو بفرست" + (" (فرمت‌دار)." if _kind == "html" else " (متن ساده، حداکثر ۱۹۰ کاراکتر).") + (_DP + _ph if _ph else ""))
DUEL_BTNS = [  # (fid، کلید متن، کلید رنگ، برچسب)
    ("dbjoin", "duel_b_join", "duel_c_join", "✋ شرکت می‌کنم"), ("dbgo", "duel_b_go", "duel_c_go", "▶️ شروع"),
    ("dbcan", "duel_b_cancel", "duel_c_cancel", "❌ لغو"), ("dbacc", "duel_b_accept", "duel_c_accept", "✅ قبول"),
    ("dbdec", "duel_b_decline", "duel_c_decline", "❌ رد"),
]
for _fid, _key, _ck, _label in DUEL_BTNS:
    FIELDS[_fid] = dict(key=_key, kind="text", menu="duel_txt", maxlen=60, prompt=f"🔘 متن دکمه‌ی «{_label}» دوئل رو بفرست.")
TOGGLES["bi_mhelp_on"] = "bi"
COLOR_MENU.update({"bi_mhelp_color": "bi", "lang_btn_color": "lang", "join_btn_color": "chs", "join_ch_color": "chs",
                   "sp_cancel_color": "routes", **{ck: "duel_txt" for _f, _k, ck, _l in DUEL_BTNS}})
FIELDS["bigm"] = dict(key="bi_gmhelp_text", kind="text", menu="bi", maxlen=60, prompt="🛡 متن دکمه‌ی «راهنمای مدیریت گروه» (زیر پیام شروع) رو بفرست.")
FIELDS["bigd"] = dict(key="bi_ghelp_text", kind="text", menu="bi", maxlen=60, prompt="🎮 متن دکمه‌ی «راهنمای بازی‌ها» (زیر پیام شروع) رو بفرست.")
FIELDS["gmguide"] = dict(key="gm_guide_text", kind="html", menu="bi", prompt="🛡 <b>متن راهنمای مدیریت گروه</b>\nبا زدن دکمه‌ی راهنمای مدیریت گروه همین متن (فرمت‌دار) فرستاده میشه.")
FIELDS["gamesguide"] = dict(key="games_guide_text", kind="html", menu="bi", prompt="🎮 <b>متن راهنمای بازی‌ها</b>\n<code>{games}</code> = فهرست خودکار بازی‌های روشن و کلمه‌ی شروعشون (بذارش تا با تغییر بازی‌ها بروز بمونه).")
TOGGLES["bi_gmhelp_on"] = "bi"
TOGGLES["bi_ghelp_on"] = "bi"
COLOR_MENU.update({"bi_gmhelp_color": "bi", "bi_ghelp_color": "bi"})
PARENT_EXTRA = {"layout": ("btns", "چیدمان منوی شروع"), "langtxt": ("lang", "متن دکمه‌های زبان"), "duel_txt": ("games", "متن‌ها و دکمه‌های دوئل")}



def back(to="main"):
    return [btn("🔙 برگشت", f"m:{to}", color="blue")]


def tg(on, label, cb):
    return btn(f"{'✅' if on else '❌'} {label}", cb, color="green" if on else "red")


def fit(text: str, limit: int = 4000) -> str:
    """متن بیشتر از ۴۰۹۶ کاراکتر تو تلگرام ادیت/ارسال نمیشه (پنل «باز نمیشد»)؛ تگ‌ها رو برمی‌داره و کوتاه می‌کنه."""
    if len(text) <= limit:
        return text
    return strip_tags(text)[:limit - 1] + "…"


def _is_media(msg) -> bool:
    """پیام عکس/ویدیو/گیف/فایله (متن نداره، فقط کپشن)؛ edit_text روش جواب نمیده."""
    return any(getattr(msg, k, None) for k in ("photo", "video", "animation", "document", "audio", "sticker", "video_note"))


async def _replace_with_new(cb: CallbackQuery, text, markup):
    """به‌جای ادیت: صفحه‌ی پنل رو به‌عنوان پیام تازه بفرست و پیام قبلی (مثلاً خوش‌آمدِ عکس‌دار) رو پاک کن."""
    msg = cb.message
    chat_id = msg.chat.id if msg is not None else cb.from_user.id
    try:
        await cb.bot.send_message(chat_id, fit(text), reply_markup=markup)
    except TelegramBadRequest:
        await cb.bot.send_message(chat_id, fit(strip_tags(text)), reply_markup=markup, parse_mode=None)
    if msg is not None:
        try:
            await cb.bot.delete_message(chat_id, msg.message_id)
        except Exception:
            pass


async def show(cb: CallbackQuery, text, markup):
    """نمایش صفحه‌ی پنل با ادیت پیام فعلی.
    (v22) پیام خوش‌آمد اگه عکس داشته باشه «عکس با کپشن» بود و دکمه‌ی «🎛 پنل مدیریت»ش با edit_text خطای
    «there is no text in the message to edit» می‌گرفت که بی‌صدا بلعیده میشد: انیمیشن می‌ایستاد ولی پنل باز نمیشد
    (فقط /panel کار می‌کرد). حالا برای پیام‌های رسانه‌ای/قدیمی/غیرقابل‌ادیت، پنل پیام تازه میشه."""
    msg = cb.message
    if msg is None or not hasattr(msg, "edit_text") or _is_media(msg):
        try:
            return await _replace_with_new(cb, text, markup)
        except Exception as e:
            logging.getLogger("panel").warning("panel send failed: %s", e)
            return
    try:
        await msg.edit_text(fit(text), reply_markup=markup)
    except TelegramBadRequest as e:
        low = str(e).lower()
        if "not modified" in low:
            return
        if any(k in low for k in ("no text in the message", "can't be edited", "can't edit", "not found", "message to edit")):
            try:
                return await _replace_with_new(cb, text, markup)
            except Exception as e2:
                logging.getLogger("panel").warning("panel send failed: %s", e2)
                return
        try:
            await msg.edit_text(fit(strip_tags(text)), reply_markup=markup, parse_mode=None)
        except TelegramBadRequest as e2:
            if "not modified" not in str(e2).lower():
                logging.getLogger("panel").warning("panel edit failed: %s", e2)


async def edit_lang() -> str:
    v = await db.get("edit_lang")
    return v if v in LANGS else "fa"


async def lang_label() -> str:
    flag, name = LANGS[await edit_lang()]
    return f"{flag} {name}"


def short(v, n=900):
    v = v or ""
    return v if len(v) <= n else v[:n] + "…"


# ====================== منوها ======================
HUBS = {"content": "💬 ظاهر و متن‌ها", "dlhub": "⬇️ دانلود", "comm": "📢 ارتباط با کاربران",
        "access": "👥 کاربران و دسترسی", "notif": "🔔 اعلان‌ها", "system": "⚙️ سیستم", "adult": "🔞 بخش +۱۸", "games": "🎮 بازی‌ها", "music": "🎵 آهنگ‌یاب", "gm": "🛡 مدیریت گروه"}
PARENT = {  # منو -> (منوی والد، عنوان کوتاه)
    "texts": ("content", "متن‌ها و پیام‌ها"), "sys": ("texts", "پیام‌های سیستمی"), "sys2": ("sys", "متن‌های ریز و پاپ‌آپ‌ها"),
    "anim": ("content", "انیمیشن‌ها"), "speed": ("anim", "سرعت"), "lframes": ("anim", "فریم‌های لودینگ"),
    "spd": ("speed", "هر انیمیشن جدا"), "btns": ("content", "دکمه‌ها"), "bi": ("btns", "دکمه‌های اصلی"),
    "lang": ("content", "زبان‌ها"),
    "routes": ("dlhub", "مسیر دانلود"), "cookies": ("dlhub", "🍪 کوکی‌ها"), "dl": ("dlhub", "کپشن و ارسال"), "times": ("dlhub", "زمان‌ها و وقفه‌ها"),
    **{f"times_{g}": ("times", lbl.split(' ', 1)[-1]) for g, lbl in T.GROUPS.items()},
    **{f"lframes_{i}": ("anim", "فریم‌های لودینگ") for i in range(1, 12)}, "cap": ("dl", "فرمت کپشن"), "qual": ("dlhub", "دکمه‌های کیفیت"),
    "bc": ("comm", "پیام همگانی"), "ar": ("comm", "پاسخ خودکار"),
    "jagh": ("ar", "حالت جق"), "jagh_tr": ("jagh", "کلمه‌های محرک"),
    "chs": ("access", "جوین اجباری"),
    "stats": ("system", "آمار"), "diag": ("system", "وضعیت و دیباگ"), "bk": ("system", "بکاپ و بازیابی"),
    "guide": ("main", "راهنما"), "adult_txt": ("adult", "متن‌ها و دکمه"), "adult_q": ("adult", "کیفیت +۱۸"),
    "stchart": ("stats", "نمودار روزانه"), "sched": ("bc", "زمان‌بندی‌شده‌ها"),
    "music_txt": ("music", "متن‌ها و دکمه‌ها"), "music_col": ("music", "رنگ دکمه‌ها"),
    **PARENT_EXTRA,
}


mgpanel.register(FIELDS, TOGGLES, COLOR_MENU, PARENT)  # بازی‌های جدید: فیلدها/کلیدها/رنگ‌ها/مسیر صفحه‌ها


def crumb(name: str) -> str:
    """مسیر صفحه؛ مثلاً «📍 پنل › ⬇️ دانلود › کپشن و ارسال»."""
    if name.startswith("spt_"):
        parts, n = [ANIM_TARGETS.get(name[4:], "انیمیشن")], "spd"
    elif name.startswith("sttop_"):
        parts, n = ["برترین‌ها"], "stats"
    elif name.startswith("stfail_"):
        parts, n = ["نرخ شکست"], "stats"
    elif name.startswith("rte:") or name == "rtadd":
        parts, n = ["ویرایش مسیر" if name != "rtadd" else "افزودن پلتفرم"], "routes"
    elif name.startswith("game_") and name[5:] in GAMES:
        parts, n = [GAMES[name[5:]]["label"]], "games"
    else:
        parts, n = [], name
    while n in PARENT:
        n_parent, label = PARENT[n]
        parts.append(label)
        n = n_parent
    if n in HUBS:
        parts.append(HUBS[n])
    if not parts and n not in HUBS:
        return ""
    return "📍 <i>" + " › ".join(["پنل"] + parts[::-1]) + "</i>\n\n"


async def menu(name: str, bot: Bot = None):
    """هر صفحه‌ی پنل با مسیرش (breadcrumb) میاد تا معلوم باشه کجایی."""
    text, mk = await _menu(name, bot)
    return crumb(name) + text, mk


async def _menu(name: str, bot: Bot = None):
    g = db.get
    if name == "cookies":  # 🍪 کوکی‌ها (ckpanel.py)
        return await ckpanel.menu()
    if name == "gm":  # 🛡 مدیریت گروه (gmpanel.py)
        return await gmpanel.menu(name)
    if name == "mg" or name.startswith("mg_"):  # بازی‌های جدید (mgpanel.py)
        r = await mgpanel.menu(name)
        if r:
            return r
    if name == "main":
        en = await db.gb("enabled")
        u = await db.one("SELECT COUNT(*) FROM users")
        gr = await db.one("SELECT COUNT(*) FROM chats WHERE active=1")
        d24 = await db.one("SELECT COUNT(*) FROM dl WHERE ts>?", int(time.time()) - 86400)
        return (f"🎛 <b>پنل مدیریت</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                f"🏷 نام: {await g('bot_name')}\n"
                f"🤖 بات منبع: <code>{H.escape(await g('source_bot'))}</code>\n"
                f"{'🟢 ربات روشنه' if en else '🔴 ربات خاموشه'}\n\n"
                f"👤 کاربران: <b>{u[0]}</b>  |  👥 گروه‌ها: <b>{gr[0]}</b>\n"
                f"📥 دانلود ۲۴ ساعت اخیر: <b>{d24[0]}</b>\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄\nیه بخش رو انتخاب کن 👇", kb([
                    [btn("💬 ظاهر و متن‌ها", "m:content", color="green"), btn("⬇️ دانلود", "m:dlhub", color="green")],
                    [btn("📢 ارتباط با کاربران", "m:comm", color="blue"), btn("👥 کاربران و دسترسی", "m:access", color="blue")],
                    [btn("🔔 اعلان‌ها", "m:notif", color="blue"), btn("⚙️ سیستم", "m:system", color="blue")],
                    [btn("🎵 آهنگ‌یاب", "m:music", color="green"), btn("🎮 بازی‌ها", "m:games", color="green")],
                    [btn("🛡 مدیریت گروه", "m:gm", color="green"), btn("🍪 کوکی‌ها", "m:cookies", color="green")],
                    [btn("🔞 بخش +۱۸", "m:adult", color="red")],
                    [tg(en, "ربات روشن", "t:enabled")],
                    [btn("❓ راهنمای پنل", "m:guide")],
                ]))
    if name == "guide":
        return ("❓ <b>راهنمای پنل</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                "💬 <b>ظاهر و متن‌ها</b> — نام ربات، متن خوش‌آمد و راهنما، عکس‌ها، انیمیشن تایپ و لودینگ، دکمه‌ها و زبان‌ها\n"
                "⬇️ <b>دانلود</b> — بات منبع، پلتفرم‌ها، <b>مسیر دانلود هر پلتفرم</b> (بات منبع جدا / دانلود مستقیم / فال‌بک)، متن‌های صبر و خطا، دکمه‌های کیفیت، کپشن و فوتر\n"
                "📢 <b>ارتباط با کاربران</b> — پیام همگانی (فوری یا زمان‌بندی‌شده)، دیدن پیام‌های گروه‌ها، پاسخ خودکار\n"
                "👥 <b>کاربران و دسترسی</b> — کولداون، سقف روزانه، جوین اجباری، بن/آنبن\n"
                "🔔 <b>اعلان‌ها</b> — گزارش استارت کاربران، اضافه‌شدن به گروه، هشدار خطاها\n"
                "⚙️ <b>سیستم</b> — آمار پیشرفته، وضعیت و دیباگ، بکاپ و بازیابی\n"
                "🔞 <b>بخش +۱۸</b> — دانلود مستقیم ویدیو (بدون بات منبع)، سایت‌ها، متن لودینگ، تأیید سن\n"
                "🎮 <b>بازی‌ها</b> — تاس، دارت، فوتبال، بسکتبال، بولینگ، کازینو: کلمه‌ها، عدد برد، متن برنده شدن، کولداون\n"
                "🛡 <b>مدیریت گروه</b> — قفل لینک/عکس/فوروارد/...، فیلتر کلمات (با سکوت و متن دلخواه)، ضدفلود، اخطار، خوش‌آمد و کپچا، قفل شبانه، قوانین و دستورهای ادمین؛ هم پیش‌فرض کلی هم تنظیم جدا برای هر گروه\n"
                "🎵 <b>آهنگ‌یاب</b> — /search، شناسایی آهنگ از لینک/ویدیو/ویس، حالت اینلاین، منبع‌ها، رنگ دکمه‌ها و متن‌ها\n\n"
                "🧱 <b>چیدمان منوی شروع</b> — ظاهر و متن‌ها ← دکمه‌ها ← چیدمان: ترتیب، کنار هم/ردیف جدا، دکمه‌ی راهنمای موزیک\n\n"
                "💡 بالای هر صفحه «مسیر» نوشته شده (مثلاً <i>پنل › دانلود › کپشن و ارسال</i>) و 🔙 یه مرحله برمیگرده.\n"
                "✅/❌ = روشن/خاموش (با یه کلیک عوض میشه) | 🎨 = رنگ دکمه | 👁 = پیش‌نمایش\n"
                "✏️ موقع وارد کردن متن یا عدد، /cancel لغو می‌کنه.", kb([back()]))
    if name == "content":
        langs = " ".join(LANGS[c][0] for c in await active_langs())
        return ("💬 <b>ظاهر و متن‌ها</b>\nهر چیزی که کاربر می‌بینه: اسم ربات، متن‌ها، انیمیشن‌ها، دکمه‌ها و زبان‌ها.\n\n"
                f"🏷 نام: {await g('bot_name')}\n🌍 زبان‌های فعال: {langs}", kb([
                    [btn("🏷 نام ربات", "f:name", color="blue"), btn("💬 متن‌ها و پیام‌ها", "m:texts", color="green")],
                    [btn("✨ انیمیشن‌ها", "m:anim", color="green"), btn("🔘 دکمه‌ها", "m:btns", color="green")],
                    [btn("🌍 زبان‌ها", "m:lang", color="green")],
                    back()]))
    if name == "dlhub":
        n_dom = len([d for d in (await g("domains")).split(",") if d.strip()])
        big = await g("q_big_mb")
        return ("⬇️ <b>دانلود</b>\nبات منبع، پلتفرم‌های پشتیبانی‌شده، دکمه‌های کیفیت و نحوه‌ی ارسال مدیا.\n\n"
                f"🤖 بات منبع: <code>{H.escape(await g('source_bot'))}</code>\n"
                f"🌐 پلتفرم‌ها: <b>{n_dom}</b> دامنه\n"
                f"⚖️ علامت حجم: {('بیشتر از ' + big + ' مگابایت') if big != '0' else 'خاموش'}\n"
                f"🎨 فرمت کپشن: {await cap_label()}", kb([
                    [btn("🤖 بات منبع", "f:src", color="blue"), btn("🌐 پلتفرم‌ها", "f:domains", color="blue")],
                    [btn("🧭 مسیر دانلود و صبر", "m:routes", color="green"), btn("⏱ زمان‌ها و وقفه‌ها", "m:times", color="green")],
                    [btn("🎬 دکمه‌های کیفیت", "m:qual", color="green"), btn("🎞 کپشن و ارسال", "m:dl", color="green")],
                    [btn("🍪 کوکی‌ها (رفع «Sign in to confirm you're not a bot»)", "m:cookies", color="green")],
                    back()]))
    if name.startswith("rte:"):
        doms = list(parse_routes(await g("routes"))[0])
        try:
            i = int(name[4:])
            dom = doms[i]
        except (ValueError, IndexError):
            return ("⚠️ این مسیر دیگه نیست.", kb([back("routes")]))
        routes = parse_routes(await g("routes"))[0]
        chain = routes[dom]
        avail = ROUTE_ENGINES + sorted({e for lst in routes.values() for e in lst if e.startswith("@")})
        rows = []
        for pos, e in enumerate(chain):
            rows.append([btn("⬆️" if pos else "▫️", f"rt:u:{i}:{pos}" if pos else "noop2", color="blue"),
                         btn(f"{pos + 1}. {eng_label(e)}", "noop2", color="green"), btn("🗑", f"rt:x:{i}:{pos}", color="red")])
        add = [btn(f"➕ {eng_label(e)}", f"rt:t:{i}:{j}", color="blue") for j, e in enumerate(avail) if e not in chain]
        if add:
            rows.append(add[:3])
            if len(add) > 3:
                rows.append(add[3:6])
        rows += [[btn("⚡️ فقط مستقیم", f"rt:p:{i}:d", color="green"), btn("🤖 فقط بات منبع", f"rt:p:{i}:s", color="green")],
                 [btn("مستقیم ➜ بات منبع", f"rt:p:{i}:ds", color="blue"), btn("بات منبع ➜ مستقیم", f"rt:p:{i}:sd", color="blue")],
                 [btn("🗑 حذف این مسیر (برگرده به حالت پیش‌فرض)", f"rt:del:{i}", color="red")], back("routes")]
        return (f"🧭 <b>مسیر <code>{H.escape(dom)}</code></b>\n"
                "موتورها <b>به ترتیب</b> امتحان میشن؛ اگه اولی نشد، بعدی.\n"
                "• <b>مستقیم</b> = دانلود با yt-dlp روی خود سرور\n• <b>بات منبع</b> = ارسال لینک به بات منبع با یوزربات\n\n"
                "⬆️ بالا بردن | 🗑 حذف موتور | ➕ اضافه کردن موتور | یا یکی از حالت‌های آماده‌ی پایین.", kb(rows))
    if name == "rtadd":
        routes = parse_routes(await g("routes"))[0]
        doms = [norm_domain(d) for d in (await g("domains")).split(",") if d.strip()]
        rows, pair = [], []
        for j, d in enumerate(doms):
            if d in routes:
                continue
            pair.append(btn(d[:28], f"rt:a:{j}", color="blue"))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        rows += [[btn("✏️ دامنه‌ی دیگه", "f:rtdom", color="green")], back("routes")]
        return ("➕ <b>افزودن پلتفرم به مسیرها</b>\nیکی از پلتفرم‌های پشتیبانی‌شده رو بزن تا مسیر اختصاصی بگیره "
                "(اولش «بات منبع ➜ مستقیم» میشه؛ بعد می‌تونی عوضش کنی).", kb(rows))
    if name == "routes":
        routes, _ = parse_routes(await g("routes"))
        fb = await db.gb("fallback_direct")
        table = "\n".join(f"• <code>{H.escape(d)}</code> ← {H.escape(' ، '.join(e))}" for d, e in routes.items()) or "—"
        return ("🧭 <b>مسیر دانلود و صبر</b>\nبرای هر پلتفرم مشخص کن از کدوم موتور (بات منبع جدا / دانلود مستقیم) و با چه ترتیبی دانلود بشه.\n"
                "روی هر پلتفرم بزن تا مسیرش رو با دکمه عوض کنی (لازم نیست چیزی تایپ کنی).\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                f"🔁 فال‌بک: {'روشن (اگه بات منبع نشد/دیر کرد → دانلود مستقیم)' if fb else 'خاموش'}\n"
                f"🐢 متن «صبر کن» بعد از <code>{await g('slow_after')}</code> ثانیه | 📺 کیفیت مستقیم: <code>{await g('direct_max_h')}p</code> | "
                f"💾 <code>{await g('direct_max_mb')}MB</code> | 🎵 سقف پلی‌لیست: <code>{await g('sp_max_tracks')}</code> آهنگ", kb([
                    *[[btn(f"🌐 {d[:22]}: {' ➜ '.join(eng_label(x) for x in e)}"[:60], f"m:rte:{i}", color="blue")]
                      for i, (d, e) in enumerate(routes.items())],
                    [btn("➕ افزودن پلتفرم", "m:rtadd", color="green"), btn("↩️ برگشت به پیش‌فرض", "rt:reset", color="red")],
                    [btn("✏️ ویرایش متنی (پیشرفته)", "f:routes", color="blue")],
                    [tg(fb, "فال‌بک به دانلود مستقیم", "t:fallback_direct"), tg(await db.gb("direct_cache_on"), "کش (ارسال سریع تکراری)", "t:direct_cache_on")],
                    [tg(await db.gb("direct_q_on"), "دکمه‌ی انتخاب کیفیت (مستقیم)", "t:direct_q_on")],
                    [btn("🐢 زمان متن «صبر کن»", "f:slowafter", color="blue"), btn("🎵 سقف پلی‌لیست", "f:spmax", color="blue")],
                    [btn("📺 کیفیت مستقیم", "f:dmaxh", color="blue"), btn("💾 حجم مستقیم", "f:dmaxmb", color="blue")],
                    [btn("🎧 سایت‌های صوتی (mp3)", "f:daudio", color="blue"), btn("⛔️ متن دکمه‌ی لغو", "f:spcancel", color="blue")],
                    [btn("🚫 سایت‌های تک‌کیفیت", "f:dskip", color="blue"), btn("🎨 رنگ دکمه‌ی لغو", "c:sp_cancel_color", color=await g("sp_cancel_color"))],
                    [btn("🗂 متن پیام‌ها (صبر/خطا)", "m:sys", color="blue"), btn("⏱ همه‌ی زمان‌ها", "m:times", color="blue")],
                    [btn("🍪 کوکی‌ها (یوتیوب/اینستاگرام/...)", "m:cookies", color="green")],
                    back("dlhub")]))
    if name == "comm":
        return ("📢 <b>ارتباط با کاربران</b>\nپیام دادن به کاربران/گروه‌ها و جواب خودکار به کلمه‌ها.\n\n"
                f"🤖 پاسخ‌های خودکار: <b>{len(db.ar)}</b> ({'روشن' if await db.gb('autoreply_on') else 'خاموش'})", kb([
                    [btn("📢 پیام همگانی", "m:bc", color="red"), btn("🤖 پاسخ خودکار", "m:ar", color="green")],
                    back()]))
    if name == "access":
        n_ch = (await db.one("SELECT COUNT(*) FROM channels"))[0]
        n_ban = (await db.one("SELECT COUNT(*) FROM users WHERE banned=1"))[0]
        dlim = await g("daily_limit")
        return ("👥 <b>کاربران و دسترسی</b>\nچه کسی و چقدر می‌تونه دانلود کنه.\n\n"
                f"⏱ کولداون: <code>{await g('cooldown')}</code> ثانیه\n"
                f"📊 سقف روزانه: {('<code>' + dlim + '</code> دانلود') if dlim != '0' else 'نامحدود'}\n"
                f"🔒 کانال‌های جوین اجباری: <b>{n_ch}</b>\n🚫 کاربران بن‌شده: <b>{n_ban}</b>", kb([
                    [btn("⏱ کولداون", "f:cd", color="blue"), btn("📊 سقف روزانه", "f:dlim", color="blue")],
                    [btn("🔒 جوین اجباری", "m:chs", color="blue"), btn("🚫 بن/آنبن کاربر", "f:ban", color="red")],
                    back()]))
    if name == "notif":
        return ("🔔 <b>اعلان‌ها</b>\nچه چیزهایی تو پیوی برای <b>اونر</b> فرستاده بشه:\n\n"
                "• <b>استارت کاربران</b> — هر کی تو پیوی ربات رو استارت کنه: اسم، یوزرنیم و آیدی عددی\n"
                "• <b>فقط کاربران جدید</b> — استارت‌های تکراری گزارش نشن\n"
                "• <b>دانلود کاربران</b> — هر لینکی که کسی تو پیوی بفرسته: اسم، یوزرنیم، آیدی عددی و لینک\n"
                "• <b>اضافه‌شدن به گروه</b> — اسم گروه و کسی که اضافه‌ش کرده\n"
                "• <b>شروع بازی/دوئل</b> — هر کی (غیر اونر) بازی یا دوئلی رو شروع کنه: اسم، یوزرنیم، آیدی عددی، بازی و چت\n"
                "• <b>هشدار خطاها</b> — خطاهای ربات و دانلودهای ناموفق", kb([
                    [tg(await db.gb("notify_start"), "گزارش استارت کاربران", "t:notify_start")],
                    [tg(await db.gb("notify_new_only"), "فقط کاربران جدید", "t:notify_new_only")],
                    [tg(await db.gb("notify_dl"), "گزارش دانلود کاربران (پیوی + گروه‌ها، با لینک)", "t:notify_dl")],
                    [tg(await db.gb("notify_group_add"), "گزارش اضافه‌شدن به گروه", "t:notify_group_add")],
                    [tg(await db.gb("notify_games"), "گزارش شروع بازی/دوئل (اسم، آیدی، بازی)", "t:notify_games")],
                    [tg(await db.gb("owner_alerts"), "هشدار خطاها", "t:owner_alerts")],
                    [btn("👁 نمونه‌ی گزارش استارت", "pv:notify", color="green"),
                     btn("👁 نمونه‌ی گزارش دانلود", "pv:notify_dl", color="green")],
                    back()]))
    if name == "system":
        return ("⚙️ <b>سیستم</b>\nآمار، سلامت ربات و نسخه‌ی پشتیبان.", kb([
                    [btn("📊 آمار", "m:stats", color="green"), btn("🩺 وضعیت و دیباگ", "m:diag", color="blue")],
                    [btn("💾 بکاپ و بازیابی", "m:bk", color="blue")],
                    back()]))
    if name == "adult":
        on = await db.gb("adult_on")
        n_dom = len([d for d in (await g("adult_domains")).split(",") if d.strip()])
        return ("🔞 <b>بخش +۱۸</b>\nدانلود مستقیم ویدیو از سایت‌ها با yt-dlp (بدون استفاده از بات منبع). "
                "فایل‌های بالای ۵۰MB از طریق یوزربات منتقل میشن.\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                f"{'🟢 فعال' if on else '🔴 خاموش (پیش‌فرض)'}\n"
                f"🌐 سایت‌ها: <b>{n_dom}</b> دامنه\n"
                f"📺 حداکثر کیفیت: <code>{await g('adult_max_h')}p</code> | 💾 حداکثر حجم: <code>{await g('adult_max_mb')}MB</code>\n"
                f"🔞 تأیید سن: {'روشن' if await db.gb('adult_age_gate') else 'خاموش'} | "
                f"👥 گروه‌ها: {'مجاز' if await db.gb('adult_groups') else 'فقط پیوی'}\n"
                f"♻️ کش لینک تکراری: {'روشن' if await db.gb('adult_cache_on') else 'خاموش'} "
                f"(<b>{(await db.one('SELECT COUNT(*) FROM adult_cache'))[0]}</b> ویدیو)\n"
                f"🎬 انتخاب کیفیت: {'روشن' if await db.gb('adult_q_pick') else 'خاموش'} | "
                f"🔁 تأیید سن: {'هر بار' if await db.gb('adult_age_every') else 'فقط بار اول'}\n\n"
                "ℹ️ پیشنهاد: تأیید سن رو روشن و گروه‌ها رو «فقط پیوی» نگه دار.", kb([
                    [tg(on, "بخش +۱۸", "t:adult_on")],
                    [btn("🌐 سایت‌های مجاز", "f:adom", color="blue"), btn("📝 متن‌ها و دکمه", "m:adult_txt", color="green")],
                    [btn("📺 حداکثر کیفیت", "f:amaxh", color="blue"), btn("💾 حداکثر حجم", "f:amaxmb", color="blue")],
                    [tg(await db.gb("adult_age_gate"), "تأیید سن ۱۸+", "t:adult_age_gate"),
                     tg(await db.gb("adult_age_every"), "هر بار بپرس", "t:adult_age_every")],
                    [tg(await db.gb("adult_age_owner"), "از اونر هم بپرس (تست)", "t:adult_age_owner")],
                    [tg(await db.gb("adult_cache_on"), "ارسال مستقیم لینک تکراری", "t:adult_cache_on"),
                     btn("🗑 پاک‌کردن کش", "acl:clear", color="red")],
                    [btn("🎬 دکمه‌های کیفیت +۱۸", "m:adult_q", color="blue")],
                    [tg(await db.gb("adult_groups"), "مجاز بودن تو گروه‌ها", "t:adult_groups")],
                    [tg(await db.gb("adult_big"), "ارسال فایل‌های بالای ۵۰MB", "t:adult_big")],
                    [btn("👁 لودینگ +۱۸ (پیوی)", "pv:adult", color="green"),
                     btn("👁 لودینگ +۱۸ (گروه)", "pv:adult_g", color="green")],
                    back()]))
    if name == "adult_q":
        async def acb(k, label):
            return btn(label, f"c:{k}", color=await g(k))
        return ("🎬 <b>انتخاب کیفیت دانلود +۱۸</b>\nوقتی کاربر لینک می‌فرسته و چند کیفیت وجود داره، اول این دکمه‌ها نشون داده میشه.\n"
                "فقط کیفیت‌های کمتر از «حداکثر کیفیت» و «حداکثر حجم» پنل نمایش داده میشن.\n\n"
                "روی هر دکمه بزن تا رنگش عوض بشه:", kb([
                    [tg(await db.gb("adult_q_pick"), "انتخاب کیفیت قبل از دانلود", "t:adult_q_pick")],
                    [await acb("aqc_360", "🎬 ≤360p"), await acb("aqc_480", "🎬 ≤480p")],
                    [await acb("aqc_720", "🎬 ≤720p"), await acb("aqc_1080", "🎬 ≤1080p")],
                    [await acb("aqc_other", "🎬 بالاتر")],
                    [btn("🏷 قالب متن دکمه", "f:aqtpl", color="blue"), btn("💬 متن بالای دکمه‌ها", "f:aqhint", color="blue")],
                    [btn("👁 پیش‌نمایش دکمه‌ها", "pv:aquality", color="green")],
                    back("adult")]))
    if name == "adult_txt":
        return ("📝 <b>متن‌ها و دکمه‌ی بخش +۱۸</b>\nهمه‌ی متن‌ها برای هر زبان ربات جدا ذخیره میشن (زبان در حال ویرایش از «🌍 زبان‌ها»).\n\n"
                f"⏳ لودینگ: {await g('adult_load_text')}\n🔘 دکمه: {await g('adult_btn_text')}", kb([
                    [btn("⏳ متن لودینگ دانلود", "f:aload", color="blue"), btn("👁 پیش‌نمایش", "pv:adult", color="green")],
                    [btn("📝 متن معرفی بخش", "f:awelcome", color="blue"), btn("🚫 متن خاموش بودن", "f:aoff", color="blue")],
                    [btn("🔒 متن «فقط تو پیوی»", "f:apv", color="blue")],
                    [btn("🔞 سؤال سن (بعد از لینک)", "f:aage", color="blue"), btn("👁", "pv:aage", color="green")],
                    [btn("📖 سؤال سن (راهنما)", "f:ahage", color="blue"), btn("👁", "pv:ahage", color="green"),
                     tg(await db.gb("adult_help_age_gate"), "پرسیده بشه", "t:adult_help_age_gate")],
                    [btn("🚪 سؤال سن (ورود به بخش)", "f:aenter", color="blue"), btn("👁", "pv:aenter", color="green")],
                    [btn(await g("adult_help_btn_text"), "f:ahelpbtn", color=await g("adult_help_btn_color")),
                     btn("🎨", "c:adult_help_btn_color", color="blue"),
                     tg(await db.gb("adult_help_on"), "نمایش دکمه", "t:adult_help_on")],
                    [btn("📖 متن راهنمای +۱۸", "f:ahelp", color="blue"), btn("👁 پیش‌نمایش راهنما", "pv:adulthelp", color="green")],
                    [btn(await g("adult_yes_text"), "f:ayes", color=await g("adult_yes_color")), btn("🎨", "c:adult_yes_color", color="blue"),
                     btn(await g("adult_no_text"), "f:ano", color=await g("adult_no_color")), btn("🎨", "c:adult_no_color", color="blue")],
                    [btn(await g("adult_btn_text"), "f:abtn", color=await g("adult_btn_color")), btn("🎨", "c:adult_btn_color", color="blue"),
                     tg(await db.gb("adult_btn_on"), "نمایش دکمه", "t:adult_btn_on")],
                    back("adult")]))
    if name == "layout":
        lay = await get_layout()
        vis_rows, cur = [], None
        for it in lay:  # همون الگوریتم ساخت منوی واقعی (برای نمایش متنی)
            if it["id"] == "custom":
                vis_rows.append([START_ITEMS["custom"]])
                cur = None
                continue
            if await start_item_hidden(it["id"], "pv", True):
                continue
            lbl = START_ITEMS[it["id"]]
            if it["same"] and cur is not None and len(vis_rows[cur]) < MAX_PER_ROW:
                vis_rows[cur].append(lbl)
            else:
                vis_rows.append([lbl])
                cur = len(vis_rows) - 1
        grid = "\n".join("▫️ " + "  ┃  ".join(r) for r in vis_rows) or "—"
        rows = []
        for i, it in enumerate(lay):
            hid = it["id"] != "custom" and await start_item_hidden(it["id"], "pv", True)
            nm = ("⚪️ " if hid else "") + START_ITEMS[it["id"]].split(" (")[0]
            rows.append([
                btn("⬆️" if i else "▫️", f"ly:u:{i}" if i else "noop2", color="blue"),
                btn("⬇️" if i < len(lay) - 1 else "▫️", f"ly:d:{i}" if i < len(lay) - 1 else "noop2", color="blue"),
                btn(nm[:22], "noop2", color="green" if not hid else None),
                btn("↔️ کنار قبلی" if it["same"] else "⏎ ردیف جدا", f"ly:s:{i}" if it["id"] != "custom" and i else "noop2",
                    color="green" if it["same"] else None)])
        rows += [[btn("👁 پیش‌نمایش منو", "ly:pvk", color="green"), btn("↩️ برگشت به چیدمان پیش‌فرض", "ly:reset", color="red")],
                 [btn("🧩 متن/رنگ دکمه‌ها", "m:bi", color="blue")], back("btns")]
        return (f"🧱 <b>چیدمان منوی شروع</b>\nدکمه‌های زیر پیام خوش‌آمد (بعد از انتخاب زبان). با ⬆️⬇️ ترتیب رو عوض کن؛ "
                f"دکمه‌ی آخر هر ردیف مشخص می‌کنه این دکمه <b>↔️ کنار دکمه‌ی قبلی</b> بیاد یا <b>⏎ تو ردیف جدا</b> (تا {MAX_PER_ROW} دکمه تو هر ردیف).\n"
                "⚪️ = الان نمایش داده نمیشه (خاموشه یا فقط برای اونره). «دکمه‌های سفارشی» همون دکمه‌های لینک‌داره که از «🔘 دکمه‌ها» اضافه کردی.\n"
                f"┄┄┄┄┄┄┄┄┄┄┄┄\n<b>چیدمان فعلی (پیوی):</b>\n{grid}", kb(rows))
    if name == "langtxt":
        rows = []
        for c in LANG_ORDER:
            cur = ((await g("ln_" + c)) or "").strip() or f"{LANGS[c][0]} {LANGS[c][1]}"
            rows.append([btn(cur[:40], f"f:ln_{c}", color=await g("lc_" + c)), btn("🎨", f"c:lc_{c}", color="blue")])
        return ("🏷 <b>متن دکمه‌های زبان</b>\nمتن دکمه‌ی هر زبان تو صفحه‌ی انتخاب زبان. برای برگشت به پیش‌فرض بنویس «حذف».",
                kb(rows + [[btn("👁 پیش‌نمایش", "pv:lang", color="green")], back("lang")]))
    if name == "duel_txt":
        rows = []
        for fid, key, ck, label in DUEL_BTNS:
            rows.append([btn((await tr(key, await edit_lang()))[:40], f"f:{fid}", color=await g(ck)), btn("🎨", f"c:{ck}", color="blue")])
        pair = []
        for fid, _k, label, _kind, _ph in DUEL_TEXTS:
            pair.append(btn(label[:34], f"f:{fid}", color="blue"))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        rows.append([btn("🏆 متن برنده‌ی دوئل", "f:dwin", color="green")])
        rows.append(back("games"))
        return ("⚔️ <b>متن‌ها و دکمه‌های دوئل</b>\nدکمه‌ها (متن + 🎨 رنگ) بالا، متن پیام‌ها و پاپ‌آپ‌ها پایین. "
                f"همه برای هر زبان جدا ذخیره میشن.\n🌐 زبان در حال ویرایش: <b>{await lang_label()}</b>", kb(rows))
    if name == "lang":
        el, dflt, on = await edit_lang(), await default_lang(), await db.gb("lang_on")
        rows = [[tg(on, "انتخاب زبان موقع استارت / اضافه‌شدن به گروه", "t:lang_on")]]
        for c in LANG_ORDER:
            flag, nm = LANGS[c]
            rows.append([tg(await db.gb("lang_" + c), f"{flag} {nm}", f"t:lang_{c}"),
                         btn("🎨 رنگ دکمه", f"c:lc_{c}", color=await db.get("lc_" + c))])
        rows.append([btn("⭐️ پیش‌فرض:", "noop2")] + [
            btn(("✓ " if dflt == c else "") + LANGS[c][0], f"ld:{c}", color="green" if dflt == c else "blue")
            for c in LANG_ORDER])
        rows.append([btn("✏️ ویرایش متن‌ها:", "noop2")] + [
            btn(("✓ " if el == c else "") + LANGS[c][0], f"el:{c}", color="green" if el == c else "blue")
            for c in LANG_ORDER])
        rows.append([tg(await db.gb("lang_btn_on"), "دکمه‌ی «🌐 زبان» زیر پیام خوش‌آمد", "t:lang_btn_on"),
                     btn("🎨", "c:lang_btn_color", color=await db.get("lang_btn_color"))])
        rows.append([btn("🏷 متن دکمه‌های زبان", "m:langtxt", color="blue")])
        rows.append([btn("✏️ متن بالای انتخاب زبان", "f:lpick", color="blue"),
                     btn("👁 پیش‌نمایش", "pv:lang", color="green")])
        rows.append([btn("💬 متن‌ها", "m:texts", color="blue"), btn("🗂 پیام‌های سیستمی", "m:sys", color="blue")])
        rows.append(back("content"))
        return ("🌍 <b>زبان‌ها</b>\n\n"
                "وقتی کاربری تو پیوی استارت می‌زنه یا بات به گروه اضافه میشه، اول زیر عکس خوش‌آمد دکمه‌های زبان میاد؛ "
                "بعد از انتخاب، خوش‌آمد و قابلیت‌ها به همون زبان نشون داده میشه (تو گروه فقط ادمین‌ها می‌تونن انتخاب کنن).\n\n"
                "✅/❌ روشن/خاموش‌کردن هر زبان | 🎨 رنگ دکمه‌ی همون زبان\n"
                "⭐️ <b>پیش‌فرض:</b> زبان کسایی که هنوز انتخاب نکردن\n"
                f"✏️ <b>ویرایش متن‌ها:</b> الان متن‌ها و پیام‌ها برای <b>{await lang_label()}</b> ویرایش میشن "
                "(اگه برای یه زبان چیزی ننویسی، ترجمه‌ی آماده استفاده میشه؛ تو ویرایش با نوشتن «حذف» برمی‌گرده)."), kb(rows)
    if name == "texts":
        return ("💬 <b>متن‌ها و پیام‌ها</b>\nهمه‌ی متن‌ها فرمت‌دار ذخیره میشن (بولد، نقل‌قول، اسپویلر و ...).", kb([
            [btn("💬 خوش‌آمد پیوی", "f:pw", color="green"), btn("👋 خوش‌آمد گروه", "f:gw", color="green")],
            [btn("📖 متن راهنما", "f:help", color="blue"), btn("⚠️ هشدار ادمین‌نبودن", "f:gwarn", color="blue")],
            [btn("🖼 عکس پیوی", "f:pphoto", color="blue"), btn("🖼 عکس گروه", "f:gphoto", color="blue")],
            [btn("🎵 راهنمای دانلود موزیک", "f:mguide", color="blue"), btn("🔞 راهنمای +۱۸", "f:ahelp", color="blue")],
            [btn("🗂 پیام‌های سیستمی", "m:sys", color="blue")],
            [btn(f"🌐 زبان در حال ویرایش: {await lang_label()}", "m:lang", color="blue")],
            back("content")]))
    if name == "sys":
        rows, row = [], []
        for fid, key, label in SYS_MSGS:
            row.append(btn(label, f"f:{fid}", color="blue"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        return (f"🗂 <b>پیام‌های سیستمی</b>\nمتن خطاها و هشدارها. یکی رو انتخاب کن:\n🌐 زبان در حال ویرایش: <b>{await lang_label()}</b>",
                kb(rows + [[btn("🧩 متن‌های ریز و پاپ‌آپ‌ها", "m:sys2", color="green")],
                           [btn("🌐 عوض‌کردن زبان ویرایش", "m:lang", color="blue")], back("texts")]))
    if name == "sys2":
        rows, row = [], []
        for fid, key, label, kind in UI_TEXTS:
            row.append(btn(label, f"f:{fid}", color="blue"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        return (f"🧩 <b>متن‌های ریز و پاپ‌آپ‌ها</b>\nپیام /ping، فعال/غیرفعال‌شدن گروه، جوین اجباری، پاپ‌آپ‌های تأیید سن و ...\n"
                f"🌐 زبان در حال ویرایش: <b>{await lang_label()}</b>",
                kb(rows + [[btn("🌐 عوض‌کردن زبان ویرایش", "m:lang", color="blue")], back("sys")]))
    if name == "anim":
        on = await db.gb("typing_on")
        cur = await g("cursor")
        return ("✨ <b>انیمیشن‌ها</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                f"⌨️ <b>انیمیشن تایپ</b> (خوش‌آمد، راهنما، پاسخ خودکار)\n"
                f"   {'🟢 روشن' if on else '🔴 خاموش'} | نشانگر: <code>{H.escape(cur) or '—'}</code> | "
                f"سرعت: <code>{await g('type_delay')}s</code> | فریم: <code>{await g('type_frames')}</code>\n\n"
                f"⏳ <b>لودینگ «در حال دریافت از سرور»</b>\n   {await g('load_text')}\n"
                f"   فریم‌ها: <code>{H.escape(await g('load_frames'))}</code> | هر <code>{await g('load_interval')}s</code>\n"
                f"   📍 پیوی: هر <code>{await loading_interval(True)}s</code> | گروه: هر <code>{await loading_interval(False)}s</code> "
                f"({'با سرعت پنل' if await db.gb('load_speed_grp') else 'سرعت پیش‌فرض'}؛ کف گروه ۰.۳ ثانیه)", kb([
                    [tg(on, "انیمیشن تایپ", "t:typing_on"), btn("⌨️ نشانگر تایپ", "f:cursor", color="blue")],
                    [btn("⚡ سرعت و فریم", "m:speed", color="blue"), btn("👁 پیش‌نمایش تایپ", "pv:typing", color="green")],
                    [btn("⏳ متن لودینگ", "f:ltext", color="blue"), btn("🔄 فریم‌های لودینگ", "m:lframes", color="blue")],
                    [btn("👁 لودینگ (پیوی)", "pv:loading", color="green"), btn("👁 لودینگ (گروه)", "pv:loading_g", color="green")],
                    [tg(await db.gb("load_speed_grp"), "سرعت انیمیشن لودینگ تو گروه‌ها", "t:load_speed_grp")],
                    back("content")]))
    if name == "speed":
        d = await g("type_delay")
        return (f"⚡ <b>سرعت انیمیشن</b>\n\nتایپ: هر <code>{d}</code> ثانیه | حداکثر فریم: <code>{await g('type_frames')}</code>\n"
                f"لودینگ: هر <code>{await g('load_interval')}</code> ثانیه (پیوی) | گروه: <code>{await loading_interval(False)}</code>\n\nسرعت تایپ:", kb([
                    [btn("🐢 کند ۱.۵", "sv:type_delay:1.5", color="blue"), btn("🚶 عادی ۰.۸", "sv:type_delay:0.8", color="blue")],
                    [btn("🏃 تند ۰.۵", "sv:type_delay:0.5", color="green"), btn("⚡ خیلی تند ۰.۳", "sv:type_delay:0.3", color="green")],
                    [btn("✏️ سرعت دلخواه", "f:tdelay", color="blue"), btn("🎞 تعداد فریم", "f:tframes", color="blue")],
                    [btn("🐢 لودینگ ۲s", "sv:load_interval:2", color="blue"), btn("🚶 لودینگ ۱s", "sv:load_interval:1", color="blue")],
                    [btn("🏃 لودینگ ۰.۶s", "sv:load_interval:0.6", color="green"), btn("⚡ لودینگ ۰.۴s", "sv:load_interval:0.4", color="green")],
                    [btn("⏱ سرعت دلخواه لودینگ", "f:lint", color="blue")],
                    [btn("👁 لودینگ (پیوی)", "pv:loading", color="green"), btn("👁 لودینگ (گروه)", "pv:loading_g", color="green")],
                    [btn("👁 پیش‌نمایش تایپ", "pv:typing", color="green")],
                    [btn("🎯 سرعت و فریم هر انیمیشن جدا", "m:spd", color="green")],
                    back("anim")]))
    if name == "lframes" or name.startswith("lframes_"):
        page = int(name.split("_", 1)[1]) if "_" in name else 0
        items = list(LOAD_PRESETS.items())
        per = 12
        pages = max(1, (len(items) + per - 1) // per)
        page = max(0, min(page, pages - 1))
        rows, row = [], []
        for pid, (label, _) in items[page * per:(page + 1) * per]:
            row.append(btn(label, f"lp:{pid}:{page}", color="green"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        nav = []
        if page > 0:
            nav.append(btn("◀️ قبلی", "m:lframes" if page == 1 else f"m:lframes_{page - 1}", color="blue"))
        nav.append(btn(f"{page + 1}/{pages}", "noop2"))
        if page < pages - 1:
            nav.append(btn("بعدی ▶️", f"m:lframes_{page + 1}", color="blue"))
        cur = parse_frames(await g("load_frames"))
        return (f"🔄 <b>فریم‌های لودینگ</b> ({len(items)} حالت آماده)\n\nفعلی ({len(cur)} فریم): <code>{H.escape(' ▸ '.join(cur[:24]))}</code>\n\n"
                "یکی از حالت‌های آماده رو بزن یا فریم دلخواهت رو بفرست (تا ۶۰ فریم، با | یا خط جدید جدا کن):",
                kb(rows + [nav, [btn("✏️ فریم دلخواه", "f:lframes", color="blue"), btn("👁 پیش‌نمایش", "pv:loading", color="green")],
                           [btn("⏱ سرعت لودینگ", "m:speed", color="blue")], back("anim")]))
    if name == "times":
        rows = [[btn(f"{lbl} ({sum(1 for v in T.TIMINGS.values() if v[4] == gk)})", f"m:times_{gk}", color="blue")]
                for gk, lbl in T.GROUPS.items()]
        dflt, changed = T.defaults(), 0
        for k in T.TIMINGS:
            if str(await db.get(k)) != dflt[k]:
                changed += 1
        return ("⏱ <b>زمان‌ها و وقفه‌ها</b>\nهمه‌ی timeoutها و مکث‌های ربات اینجا قابل‌تنظیمه. پیش‌فرض‌ها همون مقدار قبلیِ ربات‌ان؛ "
                "تغییرات از درخواست بعدی اعمال میشن (بدون ری‌استارت) و هر مقدار به یه بازه‌ی امن محدود میشه.\n"
                f"🔧 تغییر داده‌شده: <code>{changed}</code> از <code>{len(T.TIMINGS)}</code>",
                kb(rows + [[btn(lbl, f"f:{fid}", color="blue")] for fid, lbl in T.RELATED_FIELDS] +
                   [[btn("↩️ برگشت همه به پیش‌فرض", "trs:all", color="red")], back("dlhub")]))
    if name.startswith("times_"):
        gk = name[6:]
        if gk not in T.GROUPS:
            return await _menu("times", bot)
        lines, rows = [], []
        for k, (d, lo, hi, is_int, g2, title, hlp) in T.TIMINGS.items():
            if g2 != gk:
                continue
            cur = T.val(k)
            mark = "" if str(cur) == str(int(d) if is_int else float(d)) else " ✏️"
            lines.append(f"• {title}: <code>{cur}</code>{mark}  <i>(پیش‌فرض {d})</i>")
            rows.append([btn(f"{title}: {cur}{mark}", f"f:T_{k}", color="blue")])
        return (f"{T.GROUPS[gk]}\n┄┄┄┄┄┄┄┄┄┄┄┄\n" + "\n".join(lines) + "\n┄┄┄┄┄┄┄┄┄┄┄┄\nروی هر مورد بزن تا مقدار جدید بدی (ثانیه).",
                kb(rows + [[btn("↩️ پیش‌فرض این بخش", f"trs:{gk}", color="red")], back("times")]))
    if name == "btns":
        items = [btn(label, f"bl:{sc}", color="blue") for sc, label in SCOPES.items()]
        rows = [items[i:i + 2] for i in range(0, len(items), 2)]
        return ("🔘 <b>دکمه‌ها</b>\nدکمه‌ی شیشه‌ای زیر پیام‌ها. هر دکمه: متن، لینک، رنگ، محل نمایش و ترتیب قابل تغییره.\n"
                "اول محل نمایش رو انتخاب کن:\n\n"
                "ℹ️ دکمه‌های کیفیت از بخش «⬇️ دانلود» قابل تنظیمه.", kb(rows + [
                    [btn("🧱 چیدمان منوی شروع (ترتیب / کنار هم)", "m:layout", color="green")],
                    [btn("🧩 دکمه‌های اصلی (افزودن/راهنما/موزیک/پنل)", "m:bi", color="green")],
                    [tg(await db.gb("show_btns"), "دکمه‌های سفارشی", "t:show_btns")],
                    back("content")]))
    if name == "bi":
        return ("🧩 <b>دکمه‌های اصلی</b>\nدکمه‌های خود ربات زیر پیام خوش‌آمد (متن/رنگ/نمایش):", kb([
            [btn(await g("bi_add_text"), "f:bia", color=await g("bi_add_color")),
             btn("🎨", "c:bi_add_color", color="blue"), tg(await db.gb("bi_add_on"), "نمایش", "t:bi_add_on")],
            [btn(await g("bi_help_text"), "f:bih", color=await g("bi_help_color")),
             btn("🎨", "c:bi_help_color", color="blue"), tg(await db.gb("bi_help_on"), "نمایش", "t:bi_help_on")],
            [btn(await g("bi_mhelp_text"), "f:bimh", color=await g("bi_mhelp_color")),
             btn("🎨", "c:bi_mhelp_color", color="blue"), tg(await db.gb("bi_mhelp_on"), "نمایش", "t:bi_mhelp_on")],
            [btn("🎵 متن راهنمای موزیک", "f:mguide", color="green"), btn("👁", "pv:mguide", color="green")],
            [btn(await g("bi_gmhelp_text"), "f:bigm", color=await g("bi_gmhelp_color")),
             btn("🎨", "c:bi_gmhelp_color", color="blue"), tg(await db.gb("bi_gmhelp_on"), "نمایش", "t:bi_gmhelp_on")],
            [btn("🛡 متن راهنمای مدیریت گروه", "f:gmguide", color="green"), btn("👁", "pv:gmguide", color="green")],
            [btn(await g("bi_ghelp_text"), "f:bigd", color=await g("bi_ghelp_color")),
             btn("🎨", "c:bi_ghelp_color", color="blue"), tg(await db.gb("bi_ghelp_on"), "نمایش", "t:bi_ghelp_on")],
            [btn("🎮 متن راهنمای بازی‌ها", "f:gamesguide", color="green"), btn("👁", "pv:gamesguide", color="green")],
            [btn(await g("bi_panel_text"), "f:bip", color=await g("bi_panel_color")),
             btn("🎨", "c:bi_panel_color", color="blue")],
            [btn("🧱 چیدمان و ترتیب دکمه‌های منوی شروع", "m:layout", color="green")],
            back("btns")]))
    if name == "qual":
        async def cbtn(k, label):
            return btn(label, f"c:{k}", color=await g(k))
        rows = [[await cbtn("qc_360", "🎬 360p"), await cbtn("qc_480", "🎬 480p")],
                [await cbtn("qc_720", "🎬 720p"), await cbtn("qc_1080", "🎬 1080p")],
                [await cbtn("qc_audio", "🎶 Audio"), await cbtn("qc_other", "سایر")]]
        return ("🎬 <b>دکمه‌های کیفیت</b>\nوقتی بات منبع (مثل یوتیوب) کیفیت می‌پرسه، همین دکمه‌ها برای کاربر میاد.\n"
                "روی هر دکمه بزن تا رنگش عوض بشه:", kb(rows + [
                    [btn("🏷 قالب متن", "f:qtpl", color="blue")],
                    [btn("💬 متن منوی کیفیت", "f:qhint", color="blue"), btn("🌐 متن منوی زبان", "f:qhint2", color="blue")],
                    [tg(await db.gb("q_clean"), "حذف ⏳ از متن دکمه", "t:q_clean")],
                    [tg(await db.gb("qc_sub_inherit"), "منوی بعدی هم‌رنگ کیفیت انتخابی", "t:qc_sub_inherit")],
                    [btn("🎨 رنگ ثابت منوی بعدی", "c:qc_sub", color=await g("qc_sub")),
                     btn("🎨 رنگ دکمه‌ی Back", "c:qc_back", color=await g("qc_back"))],
                    [btn(f"⚖️ علامت فقط برای حجم بیشتر از: {await g('q_big_mb') if await g('q_big_mb') != '0' else 'خاموش'}",
                         "f:qbig", color="blue"), btn(f"🏷 علامت: {await g('q_big_mark')}", "f:qmark", color="blue")],
                    [btn(f"🚨 پله‌ی دوم (خیلی حجیم) از: {await g('q_huge_mb') if await g('q_huge_mb') != '0' else 'خاموش'}",
                         "f:qhuge", color="blue"), btn(f"🏷 علامت: {await g('q_huge_mark')}", "f:qhmark", color="blue")],
                    [tg(await db.gb("q_unk_mark"), "علامت برای حجم نامشخص", "t:q_unk_mark")],
                    [btn("👁 پیش‌نمایش دکمه‌های کیفیت", "pv:quality", color="green")],
                    [tg(await db.gb("q_keep"), "نگه‌داشتن دکمه‌ها بعد از دانلود", "t:q_keep")],
                    [tg(await db.gb("q_owner_only"), "فقط درخواست‌دهنده بزنه", "t:q_owner_only")],
                    back("dlhub")]))
    if name == "dl":
        return ("🎞 <b>کپشن و ارسال</b>\nچطور مدیای دانلودشده برای کاربر فرستاده بشه.\n\n"
                f"📝 فوتر: {'تنظیم شده ✅' if await g('footer') else 'ندارد'}\n"
                f"🎨 فرمت کپشن: {await cap_label()}", kb([
                    [btn("🎨 فرمت کپشن مدیا", "m:cap", color="green"), btn("📝 فوتر کپشن", "f:foot", color="blue")],
                    [tg(await db.gb("show_caption"), "نمایش کپشن اصلی", "t:show_caption")],
                    [tg(await db.gb("reply_pv"), "ریپلای به لینک در پیوی", "t:reply_pv")],
                    [tg(await db.gb("del_link"), "حذف لینک در گروه", "t:del_link")],
                    [tg(await db.gb("big_files"), "ارسال فایل‌های بالای ۵۰MB", "t:big_files")],
                    back("dlhub")]))
    if name == "cap":
        st = parse_styles(await g("caption_style"))
        sample = style_caption("🎬 نمونه‌ی کپشن دانلودشده\nخط دوم کپشن", st)
        rows, row = [], []
        for s in STYLE_ORDER:
            row.append(tg(s in st, STYLE_NAMES[s], f"cs:{s}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        prow, p = [], []
        for pid, (label, _) in CAP_PRESETS.items():
            p.append(btn(label, f"cp:{pid}", color="blue"))
            if len(p) == 2:
                prow.append(p)
                p = []
        return (f"🎨 <b>فرمت کپشن مدیا</b>\nچند تا رو با هم بزن تا ترکیب بشن (مثلاً بولد + نقل‌قول).\n\n"
                f"<b>پیش‌نمایش:</b>\n{sample}\n\n<b>حالت‌های آماده:</b>", kb(prow + [[btn("— ترکیب دلخواه —", "noop2")]] + rows + [back("dl")]))
    if name == "spd":
        rows = []
        for t, label in ANIM_TARGETS.items():
            d, fr = await g(f"type_delay_{t}"), await g(f"type_frames_{t}")
            own = f"{d or '·'}s / {fr or '·'}" if (d or fr) else "کلی"
            rows.append([btn(f"{label} ({own})", f"m:spt_{t}", color="blue")])
        return ("🎯 <b>سرعت و فریم هر انیمیشن</b>\nبرای هر انیمیشن جدا تنظیم کن. «کلی» یعنی همون مقدار «سرعت و فریم تایپ».\n"
                f"کلی: <code>{await g('type_delay')}s</code> / <code>{await g('type_frames')}</code> فریم",
                kb(rows + [back("speed")]))
    if name.startswith("spt_") and name[4:] in ANIM_TARGETS:
        t = name[4:]
        d, fr = await g(f"type_delay_{t}"), await g(f"type_frames_{t}")
        cd = d or "کلی (" + str(await g("type_delay")) + ")"
        cf = fr or "کلی (" + str(await g("type_frames")) + ")"
        return (f"🎯 <b>{ANIM_TARGETS[t]}</b>\n\nسرعت: <code>{cd}</code>\nفریم: <code>{cf}</code>", kb([
                    [btn("🐢 ۱.۵", f"svt:{t}:1.5", color="blue"), btn("🚶 ۰.۸", f"svt:{t}:0.8", color="blue"),
                     btn("🏃 ۰.۵", f"svt:{t}:0.5", color="green"), btn("⚡ ۰.۳", f"svt:{t}:0.3", color="green")],
                    [btn("✏️ سرعت دلخواه", f"f:td_{t}", color="blue"), btn("🎞 تعداد فریم", f"f:tf_{t}", color="blue")],
                    [btn("↩️ برگشت به مقدار کلی", f"svr:{t}", color="red")],
                    back("spd")]))
    if name == "ar":
        k = []
        for r in db.ar:
            first = (r["raw"] or "").split("\n")[0][:22]
            k.append([btn(f"{KIND_ICON.get(r['kind'], '💬')} {first}", f"ard:{r['id']}", color="blue")])
        return ("🤖 <b>پاسخ خودکار</b>\nچند کلمه تعیین کن؛ هر وقت کسی (پیوی یا گروه) اون کلمه رو نوشت، بات جواب بده:\n"
                "متن (حتی با انیمیشن تایپ)، گیف، استیکر، عکس، ویدیو و ...\n\n"
                f"تعداد: <b>{len(db.ar)}</b> | فاصله‌ی تکرار: <code>{await g('ar_cooldown')}s</code>",
                kb(k + [[btn("➕ افزودن پاسخ", "ar:add", color="green")],
                        [tg(await db.gb("jagh_on"), "حالت جق", "t:jagh_on@ar"), btn("🎞 تنظیمات حالت جق", "m:jagh", color="red")],
                        [tg(await db.gb("autoreply_on"), "پاسخ خودکار روشن", "t:autoreply_on"),
                         btn("⏱ فاصله‌ی تکرار", "f:arcd", color="blue")],
                        back("comm")]))
    if name == "jagh":
        trs = await jagh_triggers()
        fr = [x for x in (await g("jagh_frames")).replace("\n", "|").split("|") if x.strip()]
        fin = (await g("jagh_final")) if await db.gb("jagh_final_on") else ""
        return ("🎞 <b>حالت جق</b>\nهر وقت یکی از کلمه‌های محرک هرجای پیام (پیوی یا گروه) نوشته بشه، بات روی همون پیام ریپلای می‌زنه، "
                "انیمیشن رو پخش می‌کنه و آخرش متن پایانی میاد.\n\n"
                f"🔤 کلمه‌ها: <b>{sum(1 for x in trs if x['on'])}</b> روشن از {len(trs)}\n"
                f"🎞 فریم‌ها: <b>{len(fr)}</b> | ⚡ فاصله: <code>{await g('jagh_delay')}s</code> | ⏱ تکرار: <code>{await g('jagh_cooldown')}s</code>\n"
                f"👥 فاصله‌ی فریم تو گروه: <code>{await g('jagh_group_delay')}s</code>\n"
                f"📝 متن پایانی: {H.escape(short(strip_tags(fin), 80)) if fin else '—'}\n"
                f"🔀 تطبیق: {AR_MODES.get(await g('jagh_mode'), '—')} | 📍 محدوده: {AR_SCOPES.get(await g('jagh_scope'), '—')}",
                kb([[tg(await db.gb("jagh_on"), "حالت جق روشن", "t:jagh_on")],
                    [btn("🔤 کلمه‌های محرک (خاموش/روشن)", "m:jagh_tr", color="blue")],
                    [btn("🐢 کندتر", "jsp:+", color="blue"), btn(f"⏱ {await g('jagh_delay')}s", "f:jdl", color="blue"),
                     btn("⚡ سریع‌تر", "jsp:-", color="green")],
                    [btn("🐢 ۱.۵", "jsp:1.5", color="blue"), btn("🚶 ۰.۹", "jsp:0.9", color="blue"),
                     btn("🏃 ۰.۶", "jsp:0.6", color="green"), btn("⚡ ۰.۴", "jsp:0.4", color="green")],
                    [btn(f"👥 سرعت فریم گروه: {await g('jagh_group_delay')}s", "f:jgd", color="blue")],
                    [btn("🎞 فریم‌های انیمیشن", "f:jfr", color="blue")],
                    [tg(await db.gb("jagh_final_on"), "متن بعد از انیمیشن", "t:jagh_final_on"),
                     btn("✏️ ویرایش متن", "f:jfin", color="blue")],
                    [tg(await db.gb("jagh_final_append"), "متن زیر آخرین فریم بیاد (نه جایگزین)", "t:jagh_final_append")],
                    [btn(f"🔀 {AR_MODES.get(await g('jagh_mode'), '?')}", "jc:mode", color="blue"),
                     btn(f"📍 {AR_SCOPES.get(await g('jagh_scope'), '?')}", "jc:scope", color="blue")],
                    [btn("⏱ فاصله‌ی تکرار", "f:jcd", color="blue"), btn("👁 تست", "jtest", color="green")],
                    back("ar")]))
    if name == "music":
        srcs = []
        for k in music.SRC_KEYS:
            note = ""
            if k == "sp" and not (music.SPOTIFY_CLIENT_ID and music.SPOTIFY_CLIENT_SECRET):
                note = " ⚠️ کلید نیست"
            srcs.append(f"{'✅' if await db.gb('music_src_' + k) else '❌'} {music.SRC_LABEL[k]}{note}")
        inl = ""
        if bot is not None:
            try:
                me = await bot.me()
                inl = ("✅ اینلاین تو BotFather روشنه" if getattr(me, "supports_inline_queries", False)
                       else "⚠️ اینلاین تو BotFather خاموشه: <code>/setinline</code> رو برای بات بزن")
            except Exception:
                inl = ""
        try:
            import shazamio  # noqa: F401
            rec = "✅ shazamio"
        except Exception:
            rec = "❌ shazamio نصب نیست"
        rec += " | " + ("✅ AudD" if music.AUDD_TOKEN else "⚪️ AudD (اختیاری)")
        cmds = " ".join(f"/{c.strip()}" for c in (await g("music_cmds")).split(",") if c.strip())
        return ("🎵 <b>آهنگ‌یاب</b>\n"
                "• <code>/search اسم آهنگ</code> (یا متن ساده تو پیوی) ← لیست دکمه‌ای از چند منبع ← دانلود\n"
                "• ریپلای روی <b>لینک / ویدیو / ویس / آهنگ</b> + <code>/search</code> ← شناسایی آهنگ ← لیست دانلود\n"
                "• حالت اینلاین: <code>@بات اسم آهنگ</code>\n\n"
                f"📡 منبع‌ها: {' | '.join(srcs)}\n🎧 شناسایی: {rec}\n{inl}\n"
                f"⌨️ دستورها: {cmds or '—'} | 📍 محدوده: {AR_SCOPES.get(await g('music_scope'), '—')}\n"
                f"🔢 هر صفحه: <code>{await g('music_count')}</code> | کل: <code>{await g('music_total')}</code> | "
                f"اینلاین: <code>{await g('music_inline_count')}</code>\n"
                f"⏱ حداکثر طول: <code>{await g('music_max_min')}</code> دقیقه | ⏳ فاصله: <code>{await g('music_cd')}s</code>\n"
                f"🕐 حذف راهنما: <code>{await g('music_help_ttl')}s</code> | حذف خطا: <code>{await g('music_err_ttl')}s</code> (۰ = پاک نشه)",
                kb([[tg(await db.gb("music_on"), "آهنگ‌یاب روشن", "t:music_on")],
                    [tg(await db.gb("music_inline_on"), "حالت اینلاین", "t:music_inline_on"),
                     tg(await db.gb("music_recog_on"), "شناسایی آهنگ", "t:music_recog_on")],
                    [tg(await db.gb("music_auto_pv"), "شناسایی خودکار تو پیوی", "t:music_auto_pv"),
                     tg(await db.gb("music_pv_text"), "متن ساده تو پیوی = جستجو", "t:music_pv_text")],
                    [tg(await db.gb("music_recog_btn"), "دکمه‌ی شناسایی زیر ویدیو", "t:music_recog_btn"),
                     tg(await db.gb("music_audio_btn"), "دکمه‌ی صدای ویدیو", "t:music_audio_btn")],
                    [tg(await db.gb("music_auto_send"), "کارت + ارسال خودکار آهنگ بعد از شناسایی", "t:music_auto_send")],
                    [tg(await db.gb("music_owner_only"), "دکمه‌ها فقط برای درخواست‌دهنده", "t:music_owner_only")],
                    [tg(await db.gb("music_src_" + k), music.SRC_LABEL[k], "t:music_src_" + k) for k in music.SRC_KEYS[:2]],
                    [tg(await db.gb("music_src_" + k), music.SRC_LABEL[k], "t:music_src_" + k) for k in music.SRC_KEYS[2:]],
                    [btn(f"📍 {AR_SCOPES.get(await g('music_scope'), '?')}", "mc:scope", color="blue"),
                     btn("⌨️ دستورها", "f:mcmds", color="blue")],
                    [btn("🔢 تعداد هر صفحه", "f:mcount", color="blue"), btn("📚 کل نتایج", "f:mtotal", color="blue")],
                    [btn("🔢 نتایج اینلاین", "f:minl", color="blue"), btn("⏱ حداکثر طول آهنگ", "f:mmax", color="blue")],
                    [btn("⏳ فاصله‌ی درخواست", "f:mcd", color="blue"), btn("🕐 زمان حذف راهنما", "f:mhttl", color="blue")],
                    [btn("🕐 زمان حذف پیام خطا", "f:mettl", color="blue")],
                    [btn("💬 متن‌ها و دکمه‌ها", "m:music_txt", color="green"), btn("🎨 رنگ دکمه‌ها", "m:music_col", color="green")],
                    [btn("👁 پیش‌نمایش لیست", "pv:music", color="green"), btn("🔎 تست جستجو", "f:mtest", color="green")],
                    back()]))
    if name == "music_txt":
        rows = [[btn("🏷 قالب متن دکمه‌ی آهنگ", "f:mtpl", color="green"), btn("👁", "pv:music", color="green")],
                [btn("🎵 متن راهنمای دانلود موزیک", "f:mguide", color="green"), btn("👁", "pv:mguide", color="green")],
                [btn("🔍 متن دکمه‌ی جستجو (زیر آهنگ)", "f:sbtn", color="blue")]]
        pair = []
        for fid, _key, label, _kind, _ph in MUSIC_TEXTS:
            pair.append(btn(label[:34], f"f:{fid}", color="blue"))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        rows.append(back("music"))
        return ("📝 <b>متن‌ها و دکمه‌های آهنگ‌یاب</b>\nهمه برای هر زبان ربات جدا ذخیره میشن (زبان در حال ویرایش از «🌍 زبان‌ها»). "
                f"قالب فعلی دکمه: <code>{H.escape(await g('music_btn_tpl'))}</code>", kb(rows))
    if name == "music_col":
        names = {"yt": "▶️ YouTube", "sc": "☁️ SoundCloud", "sp": "🎧 Spotify", "dz": "🎶 Deezer", "more": "➕ بیشتر",
                 "prev": "⬅️ قبلی", "audio": "🎧 صدای ویدیو", "recog": "🎵 شناسایی (زیر ویدیو)", "dl": "⬇️ دانلود (اینلاین)",
                 "google": "Google", "ytm": "YouTube Music", "spotify": "Spotify (کارت)", "artist": "🔍 بر اساس خواننده",
                 "wrong": "❌ آهنگ اشتباهه", "lyrics": "🔤 متن آهنگ", "search": "🔍 زیر آهنگ"}
        rows, pair = [], []
        for k, label in names.items():
            pair.append(btn(f"🎨 {label}", f"c:music_c_{k}", color=await g(f"music_c_{k}")))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        rows.append(back("music"))
        return ("🎨 <b>رنگ دکمه‌های آهنگ‌یاب</b>\nروی هر دکمه بزن و رنگش رو انتخاب کن (رنگ هر منبع = رنگ دکمه‌ی آهنگ‌های همون منبع تو لیست).", kb(rows))
    if name == "games":
        cfg = await games.get_cfg()
        on = await db.gb("games_on")
        win_t = (await g("games_win_text")).strip() or games.DEFAULT_WIN_TEXT
        lose_t = (await g("games_lose_text")).strip()
        rows, pair = [], []
        for gid, G in GAMES.items():
            c = cfg[gid]
            pair.append(btn(f"{'✅' if c['on'] else '❌'} {G['emoji']} {G['label']}", f"m:game_{gid}", color="green" if c["on"] else "red"))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        return ("🎮 <b>بازی‌ها</b>\nهر کی کلمه‌ی یه بازی (مثلاً «تاس») رو بفرسته، بات همون ایموجی بازی رو می‌فرسته و نتیجه رو خودِ تلگرام "
                "رندوم میده. اگه عدد به «عدد برد» رسید، بات اون آدم رو صدا می‌زنه و میگه برنده شد.\n\n"
                f"{await games.games_stats()}\n"
                f"🏆 متن برد: {H.escape(short(strip_tags(win_t), 70)) if win_t else '—'}\n"
                f"💬 متن باخت: {H.escape(short(strip_tags(lose_t), 70)) if lose_t else 'خاموش (چیزی نمی‌گه)'}\n"
                f"🔀 تطبیق کلمه: {AR_MODES.get(await g('games_mode'), '—')} | 📍 محدوده: {AR_SCOPES.get(await g('games_scope'), '—')}\n"
                f"⏱ فاصله‌ی بازی هر نفر: <code>{await g('games_cooldown')}s</code> | ⏳ صبر نتیجه: <code>{await g('games_delay')}s</code>\n\n"
                "برای تنظیم کلمه‌ها و عدد برد هر بازی، روی اسمش بزن 👇",
                kb([[tg(on, "بازی‌ها روشن", "t:games_on"), tg(await db.gb("duel_on"), "دوئل روشن", "t:duel_on")]] + rows + [
                    [btn("🏆 متن برنده شدن", "f:gwin", color="green"), btn("💬 متن باخت", "f:glose", color="blue")],
                    [btn(f"🔀 {AR_MODES.get(await g('games_mode'), '?')}", "gm:mode", color="blue"),
                     btn(f"📍 {AR_SCOPES.get(await g('games_scope'), '?')}", "gm:scope", color="blue")],
                    [btn("⏱ فاصله‌ی بازی", "f:gcd", color="blue"), btn("⏳ صبر نتیجه", "f:gdel", color="blue")],
                    [btn("⚔️ متن برنده‌ی دوئل", "f:dwin", color="green"), btn("👥 حداکثر بازیکن", "f:dmax", color="blue")],
                    [btn("⏳ مهلت پیوستن دوئل", "f:djoin", color="blue")],
                    [btn("⚔️ متن‌ها و دکمه‌های دوئل", "m:duel_txt", color="green")],
                    [btn("🧩 بازی‌های جدید: دوز، سنگ‌کاغذقیچی، شطرنج، اونو، کوییز، قرعه، حدس عدد، /top", "m:mg", color="green")],
                    back()]))
    if name.startswith("game_") and name[5:] in GAMES:
        gid = name[5:]
        G, c = GAMES[gid], (await games.get_cfg())[gid]
        words = "، ".join(f"<code>{H.escape(w)}</code>" for w in c["words"]) or "— (بدون کلمه؛ بازی کار نمی‌کنه)"
        own = c["text"].strip()
        own_label = (c.get("label") or "").strip()
        return (f"{G['emoji']} <b>بازی {G['label']}</b>\n\n"
                f"🏷 نام نمایشی ({{game}}): <b>{H.escape(own_label) if own_label else G['label'] + ' (پیش‌فرض)'}</b>\n"
                f"🔤 کلمه‌ها: {words}\n"
                f"🎯 برنده میشه اگه عدد: <b>{games.win_values(gid, c['win'])}</b> (عدد ممکن: ۱ تا {G['max']})\n"
                f"💡 {WIN_HINT[gid]}\n"
                f"🏆 متن برد: {H.escape(short(strip_tags(own), 90)) if own else 'همون متن کلیِ بازی‌ها'}",
                kb([[tg(c["on"], f"بازی {G['label']} روشن", f"gm:t:{gid}")],
                    [btn("🔤 ویرایش کلمه‌ها", f"gm:words:{gid}", color="blue"), btn("🏷 نام بازی", f"gm:lbl:{gid}", color="blue")],
                    [btn("➖", f"gm:w:{gid}:-", color="red"), btn(f"🎯 عدد برد: {c['win']}", "noop2"),
                     btn("➕", f"gm:w:{gid}:+", color="green")],
                    [btn("🏆 متن برد مخصوص این بازی", f"gm:txt:{gid}", color="green"), btn("↩️ متن کلی", f"gm:txtclr:{gid}", color="blue")],
                    [btn("👁 تست", f"gm:test:{gid}", color="green"), btn("♻️ پیش‌فرض", f"gm:reset:{gid}", color="red")],
                    back("games")]))
    if name == "jagh_tr":
        trs = await jagh_triggers()
        k = [[tg(x["on"], x["w"][:22], f"jt:{i}"), btn("🗑", f"jtd:{i}", color="red")] for i, x in enumerate(trs)]
        return ("🔤 <b>کلمه‌های محرک حالت جق</b>\nروی هر کلمه بزن تا خاموش/روشن بشه؛ 🗑 برای حذف.\n\n"
                + ("" if trs else "هیچ کلمه‌ای نیست؛ یکی اضافه کن."),
                kb(k + [[btn("➕ افزودن کلمه", "f:jadd", color="green")], back("jagh")]))
    if name == "bk":
        return ("💾 <b>بکاپ و بازیابی</b>\n\n"
                "☁️ <b>(اختیاری) بکاپ خودکار دیتابیس تو تلگرام</b>\nکاربران، گروه‌ها، کانال‌ها، تنظیمات و آمار هر چند دقیقه (و موقع خاموشی/دیپلوی) "
                "به‌صورت فایل فشرده تو «مقصد بکاپ» (پیش‌فرض Saved Messages؛ می‌تونی گروه/کانال خصوصی بذاری) ذخیره میشه؛ اگه بعد از دیپلوی دیتابیس نبود "
                "(هاست بدون Volume)، خودکار از همونجا برمی‌گرده.\n"
                f"📍 مقصد: <code>{H.escape((await g('backup_tg_chat')) or 'Saved Messages')}</code> | هر بکاپ کنارش یه فایل JSON تنظیمات هم میاد\n"
                f"{persist.status_line()}\n⏱ هر <code>{await g('backup_tg_min')}</code> دقیقه | 🗂 <code>{await g('backup_tg_keep')}</code> نسخه\n"
                "💡 راه بهتر: تو Railway یه Volume با Mount Path = <code>/data</code> بساز.\n\n"
                "📤 <b>بکاپ JSON (اصلی)</b>: همه‌چیز تو یه فایل: تنظیمات، دکمه‌ها، پاسخ‌های خودکار، کانال‌های جوین اجباری، "
                "<b>کاربران، گروه‌ها و کانال‌ها</b>. بعد از هر دیپلوی همین فایل رو «📥 بازیابی از فایل» کن (ادغام میشه؛ کسی از دست نمیره).", kb([
                    [btn("📤 دریافت بکاپ کامل (JSON)", "bk:dump", color="green"), btn("📥 بازیابی از فایل", "bk:load", color="red")],
                    [tg(await db.gb("backup_tg_on"), "بکاپ خودکار تو تلگرام (اختیاری)", "t:backup_tg_on")],
                    [btn("☁️ الان بکاپ بگیر", "bk:tg", color="green"), btn("📍 مقصد بکاپ", "f:bkchat", color="blue")],
                    [btn("⏱ فاصله‌ی بکاپ", "f:bkmin", color="blue"), btn("🗂 تعداد نسخه", "f:bkkeep", color="blue")],
                    back("system")]))
    if name == "chs":
        rows = await db.q("SELECT id,title FROM channels ORDER BY id")
        k = [[btn(f"🗑 {t}", f"chdel:{i}", color="red")] for i, t in rows]
        k.append([btn("➕ افزودن کانال", "f:chadd", color="green")])
        k += [[btn("🔘 متن دکمه‌ی «عضو شدم»", "f:u_jbtn", color=await g("join_btn_color")), btn("🎨", "c:join_btn_color", color="blue")],
              [btn("🏷 قالب دکمه‌ی کانال‌ها", "f:jch", color=await g("join_ch_color")), btn("🎨", "c:join_ch_color", color="blue")],
              [btn("💬 متن پیام جوین اجباری", "f:m_join", color="blue")]]
        return "🔒 <b>جوین اجباری</b>\nکاربر قبل از دانلود باید تو این کانال‌ها عضو باشه.", kb(k + [back("access")])
    if name == "bc":
        npend = (await db.one("SELECT COUNT(*) FROM scheduled WHERE status='pending'"))[0]
        return "📢 <b>پیام همگانی</b>\nبه کی ارسال بشه؟", kb([
            [btn("👤 کاربران", "bc:users", color="blue"), btn("👥 گروه‌ها", "bc:groups", color="blue")],
            [btn("🌍 همه", "bc:all", color="green")],
            [btn("🎯 گروه‌های انتخابی", "bc:pick", color="blue")],
            [btn("📜 دیدن پیام‌های اخیر گروه", "bc:view", color="green")],
            [btn("👥 دیدن اعضای گروه (اسم، یوزرنیم، آیدی)", "bc:members", color="green")],
            [btn(f"⏰ زمان‌بندی‌شده‌ها ({npend})", "m:sched", color="blue")], back("comm")])
    if name == "sched":
        rows = await db.q("SELECT id,ts,target,mids FROM scheduled WHERE status='pending' ORDER BY ts LIMIT 15")
        lines = [f"• <b>#{i}</b> — {datetime_fa(ts)} — {TARGET_FA.get(tg_, tg_)} — {len(json.loads(mids))} پیام"
                 for i, ts, tg_, mids in rows]
        return ("⏰ <b>پیام‌های همگانی زمان‌بندی‌شده</b>\n(ساعت به وقت ایران)\n\n" + ("\n".join(lines) if lines else "هیچ پیامی تو صف نیست.") +
                "\n\nℹ️ برای زمان‌بندی: «📢 پیام همگانی» ← مخاطب ← پیام‌ها ← «⏰ زمان‌بندی». "
                "پیام‌ها رو از چت با ربات پاک نکن (از همون‌جا کپی میشن).", kb(
                    [[btn(f"🗑 لغو #{i}", f"bs:del:{i}", color="red")] for i, *_ in rows] + [back("bc")]))
    if name == "stats":
        return await stats_text(), kb([
            [btn("📈 نمودار ۱۴ روز اخیر", "m:stchart", color="green"), btn("🏆 برترین‌ها", "m:sttop_30", color="green")],
            [btn("⚠️ نرخ شکست پلتفرم‌ها", "m:stfail_30", color="blue"), btn("🔄 بروزرسانی", "m:stats", color="blue")],
            back("system")])
    if name == "stchart":
        return await stats_chart_text(), kb([[btn("🔄 بروزرسانی", "m:stchart", color="blue")], back("stats")])
    if name.startswith("sttop_") or name.startswith("stfail_"):
        kind, _, d = name.partition("_")
        days = int(d) if d.isdigit() else 30
        text = await (stats_top_text(days) if kind == "sttop" else stats_fail_text(days))
        per = [(7, "۷ روز"), (30, "۳۰ روز"), (0, "کل")]
        return text, kb([[btn(f"{'✓ ' if days == v else ''}{lab}", f"m:{kind}_{v}", color="green" if days == v else "blue")
                          for v, lab in per], back("stats")])
    if name == "diag":
        return await diag_text(bot), kb([[btn("🔄 بروزرسانی", "m:diag", color="green")], back("system")])
    return "؟", kb([back()])


async def cap_label():
    st = parse_styles(await db.get("caption_style"))
    return " + ".join(STYLE_NAMES[s].split(" ", 1)[1] for s in st) if st else "ساده"


TARGET_FA = {"users": "👤 کاربران", "groups": "👥 گروه‌ها", "all": "🌍 همه", "sel": "🎯 گروه‌های انتخابی"}


def datetime_fa(ts: int) -> str:
    from datetime import datetime
    from utils import TZ
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d %H:%M")


def _bar(v: int, mx: int, width: int = 10) -> str:
    n = 0 if mx <= 0 else round(v / mx * width)
    return "█" * n + "░" * (width - n)


def _tz_offset() -> int:
    return int(now_local().utcoffset().total_seconds())


async def stats_chart_text() -> str:
    """نمودار متنی دانلود روزانه‌ی ۱۴ روز اخیر + ساعت‌های پرکار (به وقت ایران)."""
    from datetime import timedelta
    off = _tz_offset()
    today = now_local().date()
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    since = int(time.time()) - 14 * 86400
    rows = await db.q("SELECT (ts+?)/86400 d, COUNT(*), SUM(ok) FROM dl WHERE ts>? GROUP BY d", off, since)
    from datetime import date
    by_day = {date.fromordinal(date(1970, 1, 1).toordinal() + int(d)): (int(c), int(o or 0)) for d, c, o in rows}
    mx = max([v[0] for v in by_day.values()] or [0])
    lines = []
    for d in days:
        c, o = by_day.get(d, (0, 0))
        lines.append(f"<code>{d.strftime('%m/%d')}</code> {_bar(c, mx)} <b>{c}</b>" + (f" (✅ {o})" if c else ""))
    hours = await db.q("SELECT ((ts+?)%86400)/3600 h, COUNT(*) c FROM dl WHERE ts>? GROUP BY h ORDER BY c DESC LIMIT 3", off, since)
    tot = sum(v[0] for v in by_day.values())
    t = f"📈 <b>دانلود روزانه (۱۴ روز اخیر)</b>\nمجموع: <b>{tot}</b> درخواست\n\n" + "\n".join(lines)
    if hours:
        t += "\n\n⏰ <b>ساعت‌های پرکار:</b> " + " | ".join(f"{int(h):02d}:00 ({c})" for h, c in hours)
    return t


def _since(days: int) -> int:
    return 0 if days == 0 else int(time.time()) - days * 86400


async def stats_top_text(days: int) -> str:
    since = _since(days)
    period = "کل زمان" if days == 0 else f"{days} روز اخیر"
    plat = await db.q("SELECT platform, COUNT(*) c FROM dl WHERE ok=1 AND ts>? GROUP BY platform ORDER BY c DESC LIMIT 5", since)
    users = await db.q("SELECT d.user_id, COUNT(*) c, u.name, u.username FROM dl d LEFT JOIN users u ON u.id=d.user_id "
                       "WHERE d.ok=1 AND d.ts>? GROUP BY d.user_id ORDER BY c DESC LIMIT 10", since)
    groups = await db.q("SELECT d.chat_id, COUNT(*) c, ch.title FROM dl d LEFT JOIN chats ch ON ch.id=d.chat_id "
                        "WHERE d.ok=1 AND d.chat_id<0 AND d.ts>? GROUP BY d.chat_id ORDER BY c DESC LIMIT 5", since)
    medal = ["🥇", "🥈", "🥉"]
    rk = lambda i: medal[i] if i < 3 else f"{i + 1}."
    t = f"🏆 <b>برترین‌ها</b> — {period}\n"
    t += "\n🌐 <b>پلتفرم‌ها</b>\n" + ("\n".join(f"{rk(i)} {H.escape(p or '?')}: <b>{c}</b>" for i, (p, c) in enumerate(plat)) or "—")
    ulines = []
    for i, (uid, c, name, uname) in enumerate(users):
        who = H.escape(name or str(uid)) + (f" (@{H.escape(uname)})" if uname else "")
        ulines.append(f"{rk(i)} {who} — <code>{uid}</code>: <b>{c}</b>")
    t += "\n\n👤 <b>فعال‌ترین کاربرها</b>\n" + ("\n".join(ulines) or "—")
    t += "\n\n👥 <b>فعال‌ترین گروه‌ها</b>\n" + ("\n".join(f"{rk(i)} {H.escape(title or str(cid))}: <b>{c}</b>"
                                                   for i, (cid, c, title) in enumerate(groups)) or "— (آمار گروه‌ها از این نسخه به بعد ثبت میشه)")
    return t


async def stats_fail_text(days: int) -> str:
    since = _since(days)
    period = "کل زمان" if days == 0 else f"{days} روز اخیر"
    rows = await db.q("SELECT platform, COUNT(*) n, SUM(ok) o FROM dl WHERE ts>? GROUP BY platform ORDER BY (n-o) DESC, n DESC LIMIT 15", since)
    tot = sum(r[1] for r in rows)
    bad = sum(r[1] - int(r[2] or 0) for r in rows)
    t = f"⚠️ <b>نرخ شکست پلتفرم‌ها</b> — {period}\n"
    t += f"کل: <b>{tot}</b> | ناموفق: <b>{bad}</b> ({(bad / tot * 100 if tot else 0):.0f}٪)\n\n"
    lines = []
    for p, n, o in rows:
        f = n - int(o or 0)
        pct = f / n * 100 if n else 0
        icon = "🔴" if pct > 30 else "🟡" if pct > 10 else "🟢"
        lines.append(f"{icon} {H.escape(p or '?')}: <b>{pct:.0f}٪</b> ({f} از {n})")
    return t + ("\n".join(lines) or "هنوز داده‌ای نیست.") + "\n\n🔴 بیشتر از ۳۰٪ | 🟡 بیشتر از ۱۰٪ | 🟢 سالم"


async def stats_text():
    now = int(time.time())
    day = now - 86400
    u = await db.one("SELECT COUNT(*), SUM(active), SUM(banned) FROM users")
    g = await db.one("SELECT COUNT(*), SUM(active) FROM chats")
    d = await db.one("SELECT COUNT(*), SUM(ok) FROM dl")
    d24 = await db.one("SELECT COUNT(*), SUM(ok) FROM dl WHERE ts>?", day)
    top = await db.q("SELECT platform, COUNT(*) c FROM dl WHERE ok=1 GROUP BY platform ORDER BY c DESC LIMIT 5")
    n = lambda x: int(x or 0)
    t = (f"📊 <b>آمار ربات</b>\n\n👤 کاربران: <b>{n(u[0])}</b> (فعال: {n(u[1])} | بن: {n(u[2])})\n"
         f"👥 گروه‌ها: <b>{n(g[0])}</b> (فعال: {n(g[1])})\n\n"
         f"📥 کل درخواست‌ها: <b>{n(d[0])}</b> (موفق: {n(d[1])})\n"
         f"🕐 ۲۴ ساعت اخیر: <b>{n(d24[0])}</b> (موفق: {n(d24[1])})")
    if top:
        t += "\n\n🔥 <b>پرطرفدارها:</b>\n" + "\n".join(f"• {H.escape(p or '?')}: {c}" for p, c in top)
    return t


async def diag_text(bot: Bot):
    import aiogram
    import telethon
    from aiogram.types import InlineKeyboardButton as IKB
    me = await bot.me()
    ok = lambda b: "✅" if b else "❌"
    ub_ok, ub_name, src_ok = False, "-", False
    try:
        ub_ok = userbot.client.is_connected() and await userbot.client.is_user_authorized()
        m = await userbot.client.get_me()
        ub_name = f"@{m.username}" if m.username else str(m.id)
    except Exception as e:
        ub_name = f"خطا: {e}"
    src = await db.get("source_bot")
    try:
        await userbot.check_entity(src)
        src_ok = True
    except Exception:
        pass
    style_ok = "style" in getattr(IKB, "model_fields", {})
    privacy_off = bool(getattr(me, "can_read_all_group_messages", False))
    note = H.escape((userbot.last_note or "—")[:150])
    import shutil
    try:
        import yt_dlp
        ytv = yt_dlp.version.__version__
    except Exception:
        ytv = None
    import directdl
    routes, _ = parse_routes(await db.get("routes"))
    extra_src = sorted({e for lst in routes.values() for e in lst if e.startswith("@")})
    return (f"🩺 <b>وضعیت و دیباگ</b>\n\n"
            f"{ok(ytv)} yt-dlp (دانلود مستقیم): <code>{ytv or 'نصب نیست'}</code>\n"
            f"{ok(shutil.which('ffmpeg'))} ffmpeg (mp3 و ویدیوی قابل‌پخش)\n"
            f"{'✅' if directdl.cookie_file() else '➖'} کوکی (COOKIES_B64/COOKIES_FILE) | "
            f"{'✅' if directdl.YTDLP_PROXY else '➖'} پراکسی (YTDLP_PROXY)\n"
            f"🔁 فال‌بک مستقیم: {'روشن' if await db.gb('fallback_direct') else 'خاموش'}"
            + (f" | بات‌های منبع جدا: <code>{H.escape(' '.join(extra_src))}</code>" if extra_src else "") + "\n\n"
            f"🤖 بات: @{me.username}\n"
            f"{ok(ub_ok)} یوزربات: <code>{H.escape(ub_name)}</code>\n"
            f"{ok(src_ok)} بات منبع: <code>{H.escape(src)}</code>\n"
            f"{ok(privacy_off)} پرایوسی مود خاموش (برای دیدن لینک‌ها تو گروه؛ اگه ❌ بود بات باید <b>ادمین</b> باشه "
            f"یا تو BotFather: /setprivacy ← Disable)\n"
            f"{ok(style_ok)} دکمه‌های رنگی توسط aiogram پشتیبانی میشه\n\n"
            f"⏳ تسک‌های فعال: <b>{len(BG)}</b> | 🎬 انتخاب‌های باز: <b>{len(PENDING)}</b>\n"
            f"📨 آخرین متن بات منبع: <code>{note}</code>\n\n"
            f"aiogram {aiogram.__version__} | telethon {telethon.__version__} | python {sys.version.split()[0]}")


# ====================== دستورات و ناوبری ======================
@router.message(Command("panel"), F.chat.type == ChatType.PRIVATE)
async def panel_cmd(m: Message, state: FSMContext):
    if not is_owner(m.from_user.id):
        if is_mgr(m.from_user.id):  # (v24) «مدیر ربات»: فقط پنل 🛡 مدیریت گروه
            await state.clear()
            text, mk = await gmpanel.screen("g", "home", bot=m.bot, owner=True, real=False)
            await m.answer(fit(text), reply_markup=mk)
        return
    await state.clear()
    text, mk = await menu("main")
    try:
        await m.answer(fit(text), reply_markup=mk)
    except TelegramBadRequest:
        await m.answer(fit(strip_tags(text)), reply_markup=mk, parse_mode=None)


@router.message(Command("cancel"))
async def cancel_cmd(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("❎ لغو شد.")


async def safe_answer(cb: CallbackQuery, text: str = None, alert: bool = False):
    """جواب به callback بدون اینکه «query is too old» و امثالش هندلر رو بترکونن."""
    try:
        await cb.answer(text, show_alert=alert)
    except Exception:
        pass


def owner_only(fn):
    @functools.wraps(fn)  # aiogram با inspect.unwrap آرگومان‌های هندلر اصلی رو تشخیص میده
    async def w(cb: CallbackQuery, *a, **kw):
        if not is_owner(cb.from_user.id):
            return await safe_answer(cb, "⛔️ فقط اونر", True)
        try:
            return await fn(cb, *a, **kw)
        except SkipHandler:
            raise
        except Exception as e:
            # (v22) قبلاً اگه تو هندلر خطایی میومد (مثلاً ادیت پیام به‌خاطر فلود/قطعی)، به callback هیچ‌وقت جواب داده نمی‌شد و
            # دکمه تا ابد «در حال لود» می‌موند. حالا همیشه جواب میگیره و خطا هم لاگ/گزارش میشه.
            if not isinstance(e, (TelegramNetworkError, TelegramRetryAfter, TelegramServerError)):
                await safe_answer(cb, "⚠️ خطایی پیش اومد؛ دوباره امتحان کن.", True)
                raise
            logging.getLogger("panel").warning("panel callback %r failed: %r", cb.data, e)
            await safe_answer(cb, "⚠️ تلگرام جواب نداد؛ چند ثانیه بعد دوباره بزن.", True)
    return w


@router.callback_query(F.data == "noop2")
async def cb_noop2(cb: CallbackQuery):
    await cb.answer()


@router.callback_query(F.data.startswith("m:"))
@owner_only
async def cb_menu(cb: CallbackQuery, state: FSMContext):
    await safe_answer(cb)  # اول جواب بده: ساختن بعضی صفحه‌ها (آمار/کوئری‌ها) ثانیه‌ها طول می‌کشه و کلاینت منتظر می‌مونه
    await state.clear()
    text, mk = await menu(cb.data[2:], cb.bot)
    await show(cb, text, mk)


@router.callback_query(F.data.startswith("t:"))
@owner_only
async def cb_toggle(cb: CallbackQuery):
    key, _, ret = cb.data[2:].partition("@")  # «کلید@منو» = بعد از تغییر به اون منو برگرد
    if key in TOGGLES:
        if key.startswith("lang_") and key[5:] in LANGS and await db.gb(key) and len(await active_langs()) <= 1:
            return await cb.answer("⚠️ حداقل یه زبان باید روشن بمونه.", show_alert=True)
        await db.set(key, "0" if await db.gb(key) else "1")
        await safe_answer(cb, "✅")
        text, mk = await menu(ret or TOGGLES[key], cb.bot)
        await show(cb, text, mk)
        return
    await safe_answer(cb, "✅")


@router.callback_query(F.data == "acl:clear")
@owner_only
async def cb_adult_cache_clear(cb: CallbackQuery):
    await db.x("DELETE FROM adult_cache")
    text, mk = await menu("adult", cb.bot)
    await show(cb, text, mk)
    await cb.answer("🗑 کش پاک شد")


@router.callback_query(F.data.startswith("c:"))
@owner_only
async def cb_color(cb: CallbackQuery):
    key = cb.data[2:]
    if key not in COLOR_MENU:
        return await cb.answer()
    cur = await db.get(key)
    rows = [[btn(f"{dot} {name}{' ✓' if cur == c else ''}", f"sc:{key}:{c}", color=c) for c, dot, name in COLORS[:2]],
            [btn(f"{dot} {name}{' ✓' if cur == c else ''}", f"sc:{key}:{c}", color=c) for c, dot, name in COLORS[2:]],
            back(COLOR_MENU[key])]
    await show(cb, "🎨 <b>رنگ دکمه رو انتخاب کن</b>", kb(rows))
    await cb.answer()


@router.callback_query(F.data.startswith("sc:"))
@owner_only
async def cb_setcolor(cb: CallbackQuery):
    _, key, color = cb.data.split(":")
    if key in COLOR_MENU and color in COLOR_DOT:
        await db.set(key, color)
        text, mk = await menu(COLOR_MENU[key], cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("sv:"))
@owner_only
async def cb_setval(cb: CallbackQuery):
    _, key, val = cb.data.split(":")
    if key in SPEED_KEYS:
        lo, hi = SPEED_KEYS[key]
        await db.set(key, str(clamp(float(val), lo, hi)))
        text, mk = await menu("speed", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("ld:"))
@owner_only
async def cb_lang_default(cb: CallbackQuery):
    c = cb.data[3:]
    if c in LANGS:
        await db.set("lang_default", c)
        if not await db.gb("lang_" + c):
            await db.set("lang_" + c, "1")  # زبان پیش‌فرض باید روشن باشه
        text, mk = await menu("lang", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("el:"))
@owner_only
async def cb_edit_lang(cb: CallbackQuery):
    c = cb.data[3:]
    if c in LANGS:
        await db.set("edit_lang", c)
        text, mk = await menu("lang", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("lp:"))
@owner_only
async def cb_lpreset(cb: CallbackQuery):
    parts = cb.data[3:].split(":")
    p = LOAD_PRESETS.get(parts[0])
    if p:
        await db.set("load_frames", p[1])
        page = parts[1] if len(parts) > 1 and parts[1].isdigit() else "0"
        text, mk = await menu("lframes" if page == "0" else f"lframes_{page}", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("trs:"))
@owner_only
async def cb_times_reset(cb: CallbackQuery):
    """برگشت زمان‌های یه بخش (یا همه) به پیش‌فرض."""
    gk = cb.data[4:]
    keys = [k for k, v in T.TIMINGS.items() if gk == "all" or v[4] == gk]
    for k in keys:
        await db.unset(k)
    if "t_upload" in keys:
        try:
            cb.bot.session.timeout = T.val("t_upload")
        except Exception:
            pass
    text, mk = await menu("times" if gk == "all" else f"times_{gk}", cb.bot)
    await show(cb, text, mk)
    await cb.answer("↩️ پیش‌فرض شد")


@router.callback_query(F.data.startswith("cs:"))
@owner_only
async def cb_capstyle(cb: CallbackQuery):
    s = cb.data[3:]
    if s in STYLE_ORDER:
        st = set(parse_styles(await db.get("caption_style")))
        st.symmetric_difference_update({s})
        if s == "quote":
            st.discard("xquote")
        if s == "xquote":
            st.discard("quote")
        await db.set("caption_style", ",".join(x for x in STYLE_ORDER if x in st))
        text, mk = await menu("cap", cb.bot)
        await show(cb, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("cp:"))
@owner_only
async def cb_cappreset(cb: CallbackQuery):
    p = CAP_PRESETS.get(cb.data[3:])
    if p:
        await db.set("caption_style", ",".join(p[1]))
        text, mk = await menu("cap", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("pv:"))
@owner_only
async def cb_preview(cb: CallbackQuery):
    await cb.answer("👁")
    bot, chat_id = cb.bot, cb.message.chat.id
    if cb.data == "pv:lang":
        await bot.send_message(chat_id, await db.get("lang_pick_text"), reply_markup=await lang_picker_kb())
    elif cb.data == "pv:quality":
        labels = ["360p (12MB)", "720p (85MB) ⏳", "1080p (310MB)", "4K (1.2GB)", "Audio MP3 (4MB)", "Best (بدون حجم)"]
        fake = Choice(src="preview", msg_id=0, title="", thumb=None,
                      buttons=[Btn(i, t, b"", i // 2, i % 2) for i, t in enumerate(labels)],
                      rows=[[0, 1], [2, 3], [4, 5]])
        await bot.send_message(chat_id, "👁 <b>پیش‌نمایش دکمه‌های کیفیت</b>\n(با تنظیمات فعلی؛ دکمه‌ها فقط نمایشی‌ان)",
                               reply_markup=kb(await choice_rows("preview", fake)))
        fake2 = Choice(src="preview", msg_id=0, title="", thumb=None, level=1, inherit=await db.get("qc_720"),
                       buttons=[Btn(i, t, b"", i, 0) for i, t in enumerate(["🇬🇧 English", "🇷🇺 Русский", "🌍 Original", "⬅️ Back"])],
                       rows=[[0, 1], [2], [3]])
        await bot.send_message(chat_id, "👁 <b>پیش‌نمایش منوی بعدی</b> (مثلاً بعد از زدن کیفیت ۷۲۰)",
                               reply_markup=kb(await choice_rows("preview", fake2)))
    elif cb.data == "pv:notify":
        total = (await db.one("SELECT COUNT(*) FROM users"))[0]
        await bot.send_message(chat_id, "👁 <b>نمونه‌ی گزارشی که برات میاد</b> (با اطلاعات خودت):\n\n" +
                               start_report(cb.from_user, True, total, cb.from_user.language_code or ""))
    elif cb.data == "pv:notify_dl":
        await bot.send_message(chat_id, "👁 <b>نمونه‌ی گزارش دانلود</b> (با اطلاعات خودت):\n\n" +
                               download_report(cb.from_user, "https://example.com/video/123", "example.com"))
    elif cb.data == "pv:adulthelp":
        el = await edit_lang()
        txt = await adult_help_html(el)
        try:
            await bot.send_message(chat_id, txt)
        except TelegramBadRequest:
            await bot.send_message(chat_id, strip_tags(txt), parse_mode=None)
    elif cb.data in ("pv:aage", "pv:ahage", "pv:aenter"):
        el = await edit_lang()
        key = {"pv:aage": "adult_age_text", "pv:ahage": "adult_help_age_text", "pv:aenter": "adult_enter_age_text"}[cb.data]
        txt = await tr(key, el)
        mk = kb([[btn(await tr("adult_yes_text", el), "aq:preview:0", color=await db.get("adult_yes_color")),
                  btn(await tr("adult_no_text", el), "aq:preview:0", color=await db.get("adult_no_color"))]])
        try:
            await bot.send_message(chat_id, txt, reply_markup=mk)
        except TelegramBadRequest:
            await bot.send_message(chat_id, strip_tags(txt), reply_markup=mk, parse_mode=None)
    elif cb.data == "pv:aquality":
        opts = [{"h": 360, "size": 24 << 20}, {"h": 480, "size": 41 << 20}, {"h": 720, "size": 85 << 20},
                {"h": 1080, "size": 190 << 20}, {"h": 1440, "size": 420 << 20}]
        await bot.send_message(chat_id, (await tr("adult_q_hint", await edit_lang())) + "\n\n👁 <i>پیش‌نمایش (دکمه‌ها فقط نمایشی‌ان)</i>",
                               reply_markup=kb(await adult_choice_rows("preview", opts)))
    elif cb.data in ("pv:adult", "pv:adult_g"):
        async def run_adult():
            msg, task = await start_loading(bot, chat_id, private=cb.data == "pv:adult", lang=await edit_lang(),
                                            key="adult_load_text")
            await asyncio.sleep(T.val("t_preview"))
            await stop_task(task)
            await safe_delete(bot, chat_id, msg.message_id)
        spawn(run_adult())
    elif cb.data == "pv:music":
        el = await edit_lang()
        txt = fill_music_preview(await tr("music_list_text", el))
        await bot.send_message(chat_id, "👁 <b>پیش‌نمایش لیست آهنگ‌یاب</b> (دکمه‌ها فقط نمایشی‌ان)\n\n" + txt,
                               reply_markup=kb(await music.preview_rows(el)))
        card = fill_music_preview(await tr("music_card_text", el)).replace("gole khashkhash", "Bala Paeen — Reza Sadeghi")
        await bot.send_message(chat_id, "👁 <b>پیش‌نمایش کارت بعد از شناسایی</b>\n\n" + card,
                               reply_markup=kb(await music.card_preview_rows(el)))
    elif cb.data in ("pv:gmguide", "pv:gamesguide"):
        import gmguide
        txt = await gmguide.guide_html("gm" if cb.data == "pv:gmguide" else "g", await edit_lang())
        try:
            await bot.send_message(chat_id, txt)
        except TelegramBadRequest:
            await bot.send_message(chat_id, strip_tags(txt), parse_mode=None)
    elif cb.data == "pv:mguide":
        el = await edit_lang()
        txt = await music.music_guide_html(el, bot, cb.from_user, None)
        try:
            await bot.send_message(chat_id, txt)
        except TelegramBadRequest:
            await bot.send_message(chat_id, strip_tags(txt), parse_mode=None)
    elif cb.data == "pv:typing":
        el = await edit_lang()
        txt = fill(await tr("pv_welcome", el), user=cb.from_user, botname=await tr("bot_name", el))
        spawn(send_animated(bot, chat_id, txt, None, await welcome_kb(bot, "pv", True, el), target="pv"))
    else:
        async def run():
            msg, task = await start_loading(bot, chat_id, private=cb.data != "pv:loading_g", lang=await edit_lang())
            await asyncio.sleep(T.val("t_preview"))
            await stop_task(task)
            await safe_delete(bot, chat_id, msg.message_id)
        spawn(run())


# ====================== ویرایش فیلدها (متن/عدد/عکس/...) ======================
@router.callback_query(F.data.startswith("ly:"))
@owner_only
async def cb_layout(cb: CallbackQuery):
    """چیدمان منوی شروع: ⬆️⬇️ جابه‌جایی، ↔️/⏎ کنار هم یا ردیف جدا، بازنشانی و پیش‌نمایش."""
    parts = cb.data.split(":")
    act = parts[1]
    if act == "pv":  # دکمه‌های پیش‌نمایش فقط نمایشی‌ان
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    if act == "pvk":
        el = await edit_lang()
        mk = await welcome_kb(cb.bot, "pv", True, el, preview=True)
        await cb.bot.send_message(cb.message.chat.id, "👁 <b>پیش‌نمایش منوی شروع</b> (با تنظیمات فعلی؛ دکمه‌ها فقط نمایشی‌ان)",
                                  reply_markup=mk)
        return await cb.answer("👁")
    lay = await get_layout()
    if act == "reset":
        await db.unset("start_layout")
    else:
        try:
            i = int(parts[2])
            assert 0 <= i < len(lay)
        except (IndexError, ValueError, AssertionError):
            return await cb.answer()
        if act == "u" and i > 0:
            lay[i - 1], lay[i] = lay[i], lay[i - 1]
        elif act == "d" and i < len(lay) - 1:
            lay[i + 1], lay[i] = lay[i], lay[i + 1]
        elif act == "s" and lay[i]["id"] != "custom":
            lay[i]["same"] = 0 if lay[i]["same"] else 1
        else:
            return await cb.answer()
        await save_layout(lay)
    text, mk = await menu("layout", cb.bot)
    await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("f:"))
@owner_only
async def cb_field(cb: CallbackQuery, state: FSMContext):
    fid = cb.data[2:]
    f = FIELDS.get(fid)
    if not f:
        return await cb.answer()
    cur = ""
    key = f.get("key")
    if key and f["kind"] == "photo":
        cur = f"\n\n<b>وضعیت:</b> {'✅ تنظیم شده' if await db.get(key) else '❌ تنظیم نشده'}\nبرای حذف بنویس: <code>حذف</code>"
    elif key:
        tkey = key in TRANSLATABLE
        v = await tr(key, await edit_lang()) if tkey else await db.get(key)
        if f["kind"] == "html":
            cur = f"\n\n<b>مقدار فعلی:</b>\n{v}" if v and len(v) < 1500 else ("\n\n<b>مقدار فعلی:</b> —" if not v else "")
        else:
            cur = f"\n\n<b>مقدار فعلی:</b> <code>{H.escape(short(v))}</code>"
    if f.get("clear"):
        cur += "\nبرای حذف/خاموش‌کردن بنویس: <code>حذف</code>"
    prefix = ""
    if key in TRANSLATABLE and (await edit_lang() != "fa" or len(await active_langs()) > 1):
        prefix = f"🌐 <b>زبان در حال ویرایش: {await lang_label()}</b> (از منوی 🌍 زبان‌ها عوضش کن)\n\n"
        if not f.get("clear"):
            cur += "\nبرای برگشت به متن پیش‌فرض/ترجمه‌ی آماده بنویس: <code>حذف</code>"
    await state.set_state(S.wait)
    await state.update_data(act=fid)
    await show(cb, crumb(f["menu"]).rstrip() + " › ✏️ ویرایش\n\n" + prefix + f["prompt"] + cur + "\n\n/cancel برای لغو",
               kb([back(f["menu"])]))
    await cb.answer()


@router.message(S.wait, F.chat.type == ChatType.PRIVATE)
async def on_wait(m: Message, state: FSMContext, bot: Bot):
    if not is_owner(m.from_user.id):
        data = await state.get_data()  # ادمین گروه که از /settings اومده (فقط ویرایش تنظیمات گروه خودش)
        if data.get("act") != "gm_edit":
            return
        if (m.text or "").startswith("/"):
            await state.clear()
            raise SkipHandler()
        return await gmpanel.on_input(m, state, data, (m.text or "").strip())
    data = await state.get_data()
    act = data.get("act")
    raw = (m.text or m.caption or "").strip()
    if (m.text or "").startswith("/"):  # دستور (مثل /start) وسط ویرایش: لغو کن و بذار هندلر خودش کارش رو بکنه
        await state.clear()
        raise SkipHandler()
    try:
        if act in FIELDS:
            await save_field(m, state, act, FIELDS[act], raw)
        elif act == "gm_edit":  # 🛡 مدیریت گروه
            await gmpanel.on_input(m, state, data, raw)
        elif act == "ck_set":  # کوکی (فایل یا متن)
            await ckpanel.on_cookie_input(m, state, bot)
        elif act in ("qz_add", "qz_edit"):  # بانک سؤال کوییز
            await mgpanel.on_quiz_text(m, state, data, raw)
        elif act == "bw_text":
            if not raw:
                return await m.answer("⚠️ متن دکمه رو بفرست.")
            await state.update_data(text=raw[:60], act="bw_url")
            await m.answer(f"🔗 <b>مرحله ۲ از ۴</b> — لینک دکمه رو بفرست.\n"
                           f"(<code>https://...</code> یا <code>@username</code> یا <code>t.me/...</code>)\n\n"
                           f"متن دکمه: <b>{H.escape(raw[:60])}</b>\n/cancel برای لغو")
        elif act == "bw_url":
            url = norm_url(raw)
            if not url:
                return await m.answer("⚠️ لینک معتبر نیست. دوباره بفرست.")
            await state.update_data(url=url, act="bw_color")
            await m.answer("🎨 <b>مرحله ۳ از ۴</b> — رنگ دکمه رو انتخاب کن:", reply_markup=kb([
                [btn(f"{dot} {name}", f"wz:c:{c}", color=c) for c, dot, name in COLORS[:2]],
                [btn(f"{dot} {name}", f"wz:c:{c}", color=c) for c, dot, name in COLORS[2:]]]))
        elif act == "be_text":
            bid = data["bid"]
            if not raw:
                return await m.answer("⚠️ متن بفرست.")
            await db.x("UPDATE btns SET text=? WHERE id=?", raw[:60], bid)
            await state.clear()
            await m.answer("✅ ذخیره شد.", reply_markup=kb([[btn("🔘 برگشت به دکمه", f"bd:{bid}", color="blue")]]))
        elif act == "be_url":
            bid = data["bid"]
            url = norm_url(raw)
            if not url:
                return await m.answer("⚠️ لینک معتبر نیست.")
            await db.x("UPDATE btns SET url=? WHERE id=?", url, bid)
            await state.clear()
            await m.answer("✅ ذخیره شد.", reply_markup=kb([[btn("🔘 برگشت به دکمه", f"bd:{bid}", color="blue")]]))
        elif act == "vw_n":
            try:
                n = int(raw.replace(",", ""))
            except ValueError:
                return await m.answer("⚠️ فقط عدد بفرست.")
            if not (1 <= n <= 2000):
                return await m.answer("⚠️ عدد باید بین ۱ تا ۲۰۰۰ باشه.")
            sel = list(data.get("sel") or [])
            if not sel:
                await state.clear()
                return await m.answer("⚠️ گروهی انتخاب نشده؛ از اول شروع کن.")
            await state.clear()
            status = await m.answer("📜 دارم پیام‌ها رو میارم...")
            spawn(run_view(bot, status, m.from_user.id, sel, n))
        elif act == "bc":
            mids = list(data.get("mids", []))
            if len(mids) >= 50:
                return await m.answer("⚠️ حداکثر ۵۰ پیام تو هر ارسال همگانی.")
            mids.append(m.message_id)
            await state.update_data(mids=mids)
            await m.answer(f"✅ پیام {len(mids)} اضافه شد.\nهر چندتا دیگه خواستی بفرست (عکس، متن، گیف، استیکر، ویدیو...) یا ارسال رو بزن.",
                           reply_markup=bc_kb(len(mids)))
        elif act == "bc_time":
            dt = parse_when(raw)
            now = now_local()
            if dt is None:
                return await m.answer("⚠️ فرمت زمان نامعتبره. مثال: <code>30m</code> یا <code>21:30</code> یا <code>2026-11-20 21:30</code>")
            if (dt - now).total_seconds() < 30:
                return await m.answer("⚠️ زمان باید حداقل ۳۰ ثانیه بعد باشه.")
            if (dt - now).days > 60:
                return await m.answer("⚠️ حداکثر ۶۰ روز بعد.")
            mids, target = list(data.get("mids") or []), data.get("target")
            if not mids or not target:
                await state.clear()
                return await m.answer("⚠️ پیامی برای ارسال نیست؛ از اول شروع کن.")
            sid = await db.x("INSERT INTO scheduled(ts,target,owner,mids,sel,status,created) VALUES(?,?,?,?,?,'pending',?)",
                             int(dt.timestamp()), target, m.from_user.id, json.dumps(mids), json.dumps(list(data.get("sel") or [])),
                             int(time.time()))
            await state.clear()
            await m.answer(f"⏰ <b>زمان‌بندی شد</b> (#{sid})\n📅 {dt.strftime('%Y-%m-%d %H:%M')} (به وقت ایران)\n"
                           f"🎯 {TARGET_FA.get(target, target)} — {len(mids)} پیام",
                           reply_markup=kb([[btn("📋 زمان‌بندی‌شده‌ها", "m:sched", color="blue")], back("bc")]))
        elif act == "ar_words":
            words = [w.strip() for w in raw.replace("،", ",").replace("\n", ",").split(",") if norm_text(w)]
            if not words:
                return await m.answer("⚠️ حداقل یک کلمه بفرست.")
            await state.update_data(words="\n".join(words[:30]), act="ar_content")
            await m.answer("🤖 <b>مرحله ۲ از ۲</b> — حالا جوابی که بات بده رو بفرست:\n"
                           "• متن (فرمت‌دار؛ با <code>{animationtext}متن{/animationtext}</code> انیمیشن تایپ میشه)\n"
                           "• یا هر مدیا: گیف، استیکر، عکس، ویدیو، آهنگ، ویس و ... (کپشن هم میشه)\n"
                           "جایگذاری‌ها: <code>{name} {mention} {username} {group} {botname}</code>\n/cancel برای لغو")
        elif act in ("ar_content", "are_content"):
            got = extract_content(m)
            if not got:
                return await m.answer("⚠️ این نوع پیام پشتیبانی نمیشه؛ متن/عکس/گیف/استیکر/ویدیو و ... بفرست.")
            kind, fid, html_txt = got
            if act == "ar_content":
                rid = await db.x("INSERT INTO autoreplies(words,kind,file_id,text,mode,scope,animate) VALUES(?,?,?,?,?,?,?)",
                                 data["words"], kind, fid, html_txt, "word", "all", 1)
            else:
                rid = data["rid"]
                await db.x("UPDATE autoreplies SET kind=?,file_id=?,text=? WHERE id=?", kind, fid, html_txt, rid)
            await db.ar_reload()
            await state.clear()
            await m.answer("✅ پاسخ خودکار ذخیره شد.", reply_markup=kb([[btn("🤖 مشاهده", f"ard:{rid}", color="green")]]))
        elif act == "are_words":
            words = [w.strip() for w in raw.replace("،", ",").replace("\n", ",").split(",") if norm_text(w)]
            if not words:
                return await m.answer("⚠️ حداقل یک کلمه بفرست.")
            await db.x("UPDATE autoreplies SET words=? WHERE id=?", "\n".join(words[:30]), data["rid"])
            await db.ar_reload()
            await state.clear()
            await m.answer("✅ کلمات ذخیره شد.", reply_markup=kb([[btn("🤖 مشاهده", f"ard:{data['rid']}", color="green")]]))
        elif act == "gm_words":
            gid = data.get("gid")
            if gid not in GAMES:
                await state.clear()
                return await m.answer("⚠️ بازی مشخص نیست؛ از منوی بازی‌ها دوباره شروع کن.")
            words = [w.strip() for w in raw.replace("،", ",").replace("\n", ",").split(",") if norm_text(w)]
            if not words:
                return await m.answer("⚠️ حداقل یک کلمه بفرست.")
            words = list(dict.fromkeys(words))[:30]
            await games.update_game(gid, words=words)
            await state.clear()
            await m.answer("✅ کلمه‌ها ذخیره شد: " + "، ".join(f"<code>{H.escape(w)}</code>" for w in words),
                           reply_markup=kb([back(f"game_{gid}")]))
        elif act == "gm_label":
            gid = data.get("gid")
            if gid not in GAMES:
                await state.clear()
                return await m.answer("⚠️ بازی مشخص نیست؛ از منوی بازی‌ها دوباره شروع کن.")
            if not raw:
                return await m.answer("⚠️ یه اسم بفرست (یا بنویس: حذف).")
            await games.update_game(gid, label="" if raw.lower() in DELETE_WORDS else raw[:30])
            await state.clear()
            await m.answer("✅ ذخیره شد.", reply_markup=kb([back(f"game_{gid}")]))
        elif act == "gm_text":
            gid = data.get("gid")
            if gid not in GAMES:
                await state.clear()
                return await m.answer("⚠️ بازی مشخص نیست؛ از منوی بازی‌ها دوباره شروع کن.")
            if not raw:
                return await m.answer("⚠️ متن بفرست (یا بنویس: حذف).")
            clear = raw.lower() in DELETE_WORDS
            await games.update_game(gid, text="" if clear else m.html_text)
            await state.clear()
            if clear:
                return await m.answer("↩️ متن این بازی پاک شد؛ از متن کلی استفاده میشه.", reply_markup=kb([back(f"game_{gid}")]))
            prev = await games.build_text(m.html_text, m.from_user, None, gid, GAMES[gid]["win"])
            await m.answer("✅ ذخیره شد. پیش‌نمایش:\n\n" + prev, reply_markup=kb([back(f"game_{gid}")]))
        elif act == "restore":
            if not m.document:
                return await m.answer("⚠️ فایل بکاپ (JSON) رو بفرست.")
            buf = await m.bot.download(m.document)
            data = buf.read()
            if data[:2] == b"\x1f\x8b":  # فایل .gz
                import gzip
                data = gzip.decompress(data)
            summary = await db.restore(data.decode("utf-8"))
            try:  # timeout آپلود بعد از بازیابی بدون ری‌استارت اعمال بشه
                m.bot.session.timeout = T.val("t_upload")
            except Exception:
                pass
            await state.clear()
            await m.answer(f"✅ بازیابی شد.\n{summary}", reply_markup=kb([back("bk")]))
    except TelegramBadRequest as e:
        await m.answer(f"⚠️ خطا: <code>{H.escape(str(e))}</code>")
    except Exception as e:
        log.exception("panel input")
        await m.answer(f"⚠️ خطا: <code>{H.escape(str(e))}</code>")


async def save_field(m: Message, state: FSMContext, fid: str, f: dict, raw: str):
    kind, key = f["kind"], f.get("key")
    bk = kb([back(f["menu"])])
    wants_clear = raw.lower() in DELETE_WORDS
    if key in TRANSLATABLE:  # متن‌های چندزبانه: برای زبان در حال ویرایش ذخیره میشن (فارسی = کلید اصلی)
        key = lkey(key, await edit_lang())
        if wants_clear and not f.get("clear"):
            await db.unset(key)
            await state.clear()
            return await m.answer("↩️ برگشت به متن پیش‌فرض/ترجمه‌ی آماده.", reply_markup=bk)
    if kind == "html":
        if wants_clear and f.get("clear"):
            await db.set(key, "")
            await state.clear()
            return await m.answer("✅ حذف شد.", reply_markup=bk)
        if not raw:
            return await m.answer("⚠️ متن بفرست.")
        await db.set(key, m.html_text)
        await state.clear()
        prev = fill(m.html_text, user=m.from_user, botname=await db.get("bot_name"),
                    extra={"{platforms}": "instagram.com • tiktok.com • youtube.com"})
        prev = prev.replace("{animationtext}", "").replace("{/animationtext}", "").replace("{anim}", "▫️▫️▫️").replace("{sec}", "3")
        await m.answer("✅ ذخیره شد. پیش‌نمایش:\n\n" + prev, reply_markup=bk)
    elif kind == "text":
        if wants_clear and f.get("clear"):
            await db.set(key, "")
        elif not raw:
            return await m.answer("⚠️ متن بفرست.")
        elif key == "q_tpl" and "{label}" not in raw and "{q}" not in raw:
            return await m.answer("⚠️ قالب باید حداقل یکی از <code>{label}</code> یا <code>{q}</code> رو داشته باشه "
                                  "وگرنه همه‌ی دکمه‌ها یه متن میشن. دوباره بفرست.")
        else:
            await db.set(key, raw[:f.get("maxlen", 100)])
        await state.clear()
        await m.answer("✅ ذخیره شد.", reply_markup=bk)
    elif kind == "num":
        if wants_clear and f.get("clear"):
            await db.set(key, "")
            await state.clear()
            return await m.answer("✅ برگشت به مقدار کلی.", reply_markup=bk)
        try:
            v = float(raw.replace(",", "."))
        except ValueError:
            return await m.answer("⚠️ فقط عدد بفرست.")
        if not (f["lo"] <= v <= f["hi"]):
            return await m.answer(f"⚠️ عدد باید بین {f['lo']} و {f['hi']} باشه.")
        await db.set(key, str(int(v)) if f.get("integer") else str(v))
        if key == "t_upload":  # timeout آپلود بدون ری‌استارت اعمال بشه
            try:
                m.bot.session.timeout = T.val("t_upload")
            except Exception:
                pass
        await state.clear()
        await m.answer("✅ ذخیره شد.", reply_markup=bk)
    elif kind == "frames":
        fr = parse_frames(raw)
        if not fr:
            return await m.answer("⚠️ حداقل یک فریم بفرست.")
        await db.set(key, "|".join(fr[:60]))
        await state.clear()
        await m.answer("✅ ذخیره شد. فریم‌ها: <code>" + H.escape(" ▸ ".join(fr[:60])) + "</code>", reply_markup=bk)
    elif kind == "jadd":
        new = [w.strip() for w in raw.replace("\n", ",").split(",") if w.strip()]
        if not new:
            return await m.answer("⚠️ حداقل یه کلمه بفرست.")
        cur = await jagh_triggers()
        have = {x["w"].lower() for x in cur}
        added = [w for w in dict.fromkeys(new) if w.lower() not in have][:30]
        if len(cur) + len(added) > 60:
            return await m.answer("⚠️ حداکثر ۶۰ کلمه‌ی محرک مجازه.")
        await jagh_save(cur + [{"w": w, "on": 1} for w in added])
        await state.clear()
        await m.answer(f"✅ {len(added)} کلمه اضافه شد." if added else "ℹ️ همه‌ی این کلمه‌ها از قبل بودن.", reply_markup=bk)
    elif kind == "photo":
        if m.photo:
            await db.set(key, m.photo[-1].file_id)
        elif wants_clear:
            await db.set(key, "")
        else:
            return await m.answer("⚠️ یه عکس بفرست یا بنویس: حذف")
        await state.clear()
        await m.answer("✅ ذخیره شد.", reply_markup=bk)
    elif kind == "src":
        u = raw.replace("https://t.me/", "").replace("t.me/", "").lstrip("@").strip()
        if not u:
            return await m.answer("⚠️ یوزرنیم معتبر بفرست.")
        try:
            await userbot.check_entity("@" + u)
        except Exception:
            return await m.answer("⚠️ این یوزرنیم پیدا نشد. دوباره بفرست.")
        await db.set("source_bot", "@" + u)
        userbot.started.discard("@" + u)
        await state.clear()
        await m.answer(f"✅ بات منبع شد: <code>@{u}</code>", reply_markup=bk)
    elif kind == "routes":
        if wants_clear:
            await db.unset("routes")
            await state.clear()
            return await m.answer("↩️ مسیرها به پیش‌فرض برگشت.", reply_markup=bk)
        routes, errors = parse_routes(raw)
        if errors:
            return await m.answer("⚠️ این خط‌ها معتبر نیستن (فرمت: <code>دامنه = source, @بات, direct</code>):\n<code>"
                                  + H.escape("\n".join(errors[:8])) + "</code>\nدوباره بفرست.")
        if not routes:
            return await m.answer("⚠️ حداقل یه خط بفرست.")
        for eng in dict.fromkeys(e for lst in routes.values() for e in lst if e.startswith("@")):
            try:
                await userbot.check_entity(eng)
            except Exception:
                return await m.answer(f"⚠️ بات <code>{H.escape(eng)}</code> پیدا نشد. یوزرنیم رو چک کن و دوباره بفرست.")
        await db.set("routes", format_routes(routes))
        await state.clear()
        await m.answer(f"✅ {len(routes)} مسیر ذخیره شد:\n<code>{H.escape(format_routes(routes))}</code>", reply_markup=bk)
    elif kind == "domains":
        parts = [p.strip().lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
                 for p in raw.replace("\n", ",").replace(" ", ",").split(",")]
        parts = [p for p in parts if "." in p]
        if not parts:
            return await m.answer("⚠️ دامنه‌ی معتبر بفرست.")
        await db.set(f.get("key", "domains"), ",".join(dict.fromkeys(parts)))
        await state.clear()
        await m.answer(f"✅ {len(parts)} دامنه ذخیره شد.", reply_markup=bk)
    elif kind == "bkchat":
        if wants_clear or raw.strip() in ("-", "me"):
            await db.set("backup_tg_chat", "")
            await state.clear()
            return await m.answer("↩️ مقصد بکاپ: Saved Messages. (اگه متغیر BACKUP_CHAT گذاشتی، حذفش کن.)", reply_markup=bk)
        try:
            dest = await persist.resolve_dest(raw)
            await userbot.client.send_message(dest, "✅ مقصد بکاپ ربات تنظیم شد.")
        except Exception as e:
            return await m.answer("⚠️ نشد: یوزربات باید عضو اون چت/کانال باشه (و بتونه توش پیام بفرسته).\n<code>"
                                  + H.escape(repr(e)[:200]) + "</code>\nدوباره بفرست.")
        await db.set("backup_tg_chat", raw.strip())
        await state.clear()
        await m.answer(f"✅ مقصد بکاپ: <code>{H.escape(raw.strip())}</code>\n💡 همین مقدار رو تو Railway به‌عنوان <code>BACKUP_CHAT</code> هم بذار "
                       "تا بعد از دیپلوی ربات بدونه از کجا دیتابیس رو برگردونه.", reply_markup=bk)
    elif kind == "rtdom":
        dom = norm_domain(raw)
        if "." not in dom or " " in dom:
            return await m.answer("⚠️ دامنه معتبر نیست؛ مثل <code>tiktok.com</code> بفرست.")
        routes = parse_routes(await db.get("routes"))[0]
        routes.setdefault(dom, ["source", "direct"])
        await db.set("routes", format_routes(routes))
        await state.clear()
        await m.answer(f"✅ مسیر <code>{H.escape(dom)}</code> اضافه شد (بات منبع ➜ مستقیم). برای تغییرش از «🧭 مسیر دانلود» روش بزن.",
                       reply_markup=bk)
    elif kind == "mtest":
        await state.clear()
        wait = await m.answer("⏳ در حال تست...")
        try:
            rep = await music.diagnose(raw[:80] or "gole khashkhash")
        except Exception as e:
            rep = f"❌ تست خطا داد: <code>{H.escape(repr(e)[:300])}</code>"
        try:
            await wait.edit_text(rep, reply_markup=bk)
        except TelegramBadRequest:
            await wait.edit_text(strip_tags(rep), reply_markup=bk, parse_mode=None)
    elif kind == "chadd":
        ref = raw.replace("https://t.me/", "@").replace("t.me/", "@")
        if not (ref.startswith("@") or ref.lstrip("-").isdigit()):
            return await m.answer("⚠️ یوزرنیم (با @) یا آیدی عددی بفرست.")
        chat = await m.bot.get_chat(ref if ref.startswith("@") else int(ref))
        link = f"https://t.me/{chat.username}" if chat.username else (
            chat.invite_link or await m.bot.export_chat_invite_link(chat.id))
        await db.x("INSERT INTO channels(chat,title,link) VALUES(?,?,?)", str(chat.id), chat.title or ref, link)
        await state.clear()
        await m.answer("✅ کانال اضافه شد.", reply_markup=bk)
    elif kind == "ban":
        if not raw.lstrip("-").isdigit():
            return await m.answer("⚠️ آیدی عددی بفرست.")
        uid = int(raw)
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if not row:
            return await m.answer("⚠️ این کاربر تو دیتابیس نیست.")
        nb = 0 if row[0] else 1
        await db.x("UPDATE users SET banned=? WHERE id=?", nb, uid)
        try:  # کش بن هندلر پیام‌ها فوراً بی‌اعتبار بشه
            import handlers as _hd
            _hd.BAN_CACHE.pop(uid, None)
        except Exception:
            pass
        await state.clear()
        await m.answer("🚫 بن شد." if nb else "✅ آنبن شد.", reply_markup=bk)


# ====================== دکمه‌های سفارشی: لیست / ویزارد / ویرایش ======================
async def btn_list(scope: str):
    rows = await db.q("SELECT id,text,style FROM btns WHERE scope=? ORDER BY pos,id", scope)
    k = [[btn(t, f"bd:{i}", color=s)] for i, t, s in rows]
    k.append([btn("➕ افزودن دکمه", f"ba:{scope}", color="green")])
    k.append(back("btns"))
    head = f"📍 <b>{SCOPES[scope]}</b>\n"
    head += ("روی هر دکمه بزن تا ویرایشش کنی (متن، لینک، رنگ، ترتیب، حذف)." if rows else
             "هنوز دکمه‌ای نداری. با «افزودن دکمه» بساز.")
    if scope != "all":
        head += "\n(دکمه‌های «همه‌جا» هم اینجا نمایش داده میشن.)"
    return head, kb(k)


@router.callback_query(F.data.startswith("bl:"))
@owner_only
async def cb_blist(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    scope = cb.data[3:]
    if scope in SCOPES:
        text, mk = await btn_list(scope)
        await show(cb, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("ba:"))
@owner_only
async def cb_badd(cb: CallbackQuery, state: FSMContext):
    scope = cb.data[3:]
    if scope not in SCOPES:
        return await cb.answer()
    await state.set_state(S.wait)
    await state.update_data(act="bw_text", scope=scope)
    await show(cb, f"🔘 <b>دکمه‌ی جدید</b> ({SCOPES[scope]})\n\n<b>مرحله ۱ از ۴</b> — متن دکمه رو بفرست "
                   f"(ایموجی هم میشه).\n/cancel برای لغو", kb([back("btns")]))
    await cb.answer()


@router.callback_query(F.data.startswith("wz:c:"))
@owner_only
async def cb_wz_color(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if d.get("act") != "bw_color":
        return await cb.answer("منقضی شد؛ از اول شروع کن.", show_alert=True)
    color = cb.data[5:]
    await state.update_data(color=color)
    has_prev = await db.one("SELECT 1 FROM btns WHERE scope=? LIMIT 1", d["scope"])
    if not has_prev:
        return await finish_wizard(cb, state, same_row=0)
    await show(cb, "📐 <b>مرحله ۴ از ۴</b> — جای دکمه:", kb([[
        btn("⬇️ ردیف جدید", "wz:r:0", color="blue"), btn("↔️ کنار دکمه‌ی قبلی", "wz:r:1", color="blue")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("wz:r:"))
@owner_only
async def cb_wz_row(cb: CallbackQuery, state: FSMContext):
    await finish_wizard(cb, state, same_row=int(cb.data[5:] == "1"))


async def finish_wizard(cb: CallbackQuery, state: FSMContext, same_row: int):
    d = await state.get_data()
    if not d.get("text") or not d.get("url"):
        return await cb.answer("منقضی شد؛ از اول شروع کن.", show_alert=True)
    nxt = (await db.one("SELECT COALESCE(MAX(pos),0)+1 FROM btns"))[0]
    await db.x("INSERT INTO btns(text,url,style,scope,pos,same_row) VALUES(?,?,?,?,?,?)",
               d["text"], d["url"], d.get("color", "none"), d["scope"], nxt, same_row)
    await state.clear()
    text, mk = await btn_list(d["scope"])
    await show(cb, "✅ دکمه اضافه شد.\n\n" + text, mk)
    await cb.answer("✅")


async def btn_detail(bid: int):
    r = await db.one("SELECT text,url,style,scope,same_row FROM btns WHERE id=?", bid)
    if not r:
        return None
    t, u, s, sc, same = r
    text = (f"🔘 <b>{H.escape(t)}</b>\n\n🔗 {H.escape(u)}\n🎨 رنگ: {COLOR_DOT.get(s, '⚪️')}\n"
            f"📍 محل: {SCOPES.get(sc, sc)}\n↔️ هم‌ردیف با قبلی: {'بله' if same else 'نه'}")
    return text, kb([
        [btn("✏️ متن", f"be:{bid}:text", color="blue"), btn("🔗 لینک", f"be:{bid}:url", color="blue")],
        [btn("🎨 رنگ", f"bcol:{bid}", color=s), btn("📍 محل نمایش", f"bm:{bid}:scope", color="blue")],
        [tg(bool(same), "هم‌ردیف", f"bm:{bid}:row"), btn("⬆️", f"bm:{bid}:up", color="blue"),
         btn("⬇️", f"bm:{bid}:down", color="blue")],
        [btn("🗑 حذف", f"bx:{bid}", color="red")],
        [btn("🔙 برگشت", f"bl:{sc}", color="blue")]])


@router.callback_query(F.data.startswith("bd:"))
@owner_only
async def cb_bdetail(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    r = await btn_detail(int(cb.data[3:]))
    if r:
        await show(cb, *r)
    await cb.answer()


@router.callback_query(F.data.startswith("be:"))
@owner_only
async def cb_bedit(cb: CallbackQuery, state: FSMContext):
    _, bid, what = cb.data.split(":")
    await state.set_state(S.wait)
    await state.update_data(act=f"be_{what}", bid=int(bid))
    await show(cb, "✏️ متن جدید دکمه رو بفرست." if what == "text" else "🔗 لینک جدید رو بفرست.",
               kb([[btn("🔙 برگشت", f"bd:{bid}", color="blue")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("bcol:"))
@owner_only
async def cb_bcol(cb: CallbackQuery):
    bid = int(cb.data[5:])
    await show(cb, "🎨 <b>رنگ دکمه رو انتخاب کن</b>", kb([
        [btn(f"{dot} {name}", f"bcs:{bid}:{c}", color=c) for c, dot, name in COLORS[:2]],
        [btn(f"{dot} {name}", f"bcs:{bid}:{c}", color=c) for c, dot, name in COLORS[2:]],
        [btn("🔙 برگشت", f"bd:{bid}", color="blue")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("bcs:"))
@owner_only
async def cb_bcolset(cb: CallbackQuery):
    _, bid, color = cb.data.split(":")
    if color in COLOR_DOT:
        await db.x("UPDATE btns SET style=? WHERE id=?", color, int(bid))
    r = await btn_detail(int(bid))
    if r:
        await show(cb, *r)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("bm:"))
@owner_only
async def cb_bmove(cb: CallbackQuery):
    _, bid, act = cb.data.split(":")
    bid = int(bid)
    r = await db.one("SELECT scope,pos,same_row FROM btns WHERE id=?", bid)
    if not r:
        return await cb.answer()
    scope, pos, same = r
    if act == "row":
        await db.x("UPDATE btns SET same_row=? WHERE id=?", 0 if same else 1, bid)
    elif act == "scope":
        keys = list(SCOPES)
        await db.x("UPDATE btns SET scope=? WHERE id=?", keys[(keys.index(scope) + 1) % len(keys)] if scope in keys else "all", bid)
    elif act in ("up", "down"):
        q = ("SELECT id,pos FROM btns WHERE scope=? AND (pos<? OR (pos=? AND id<?)) ORDER BY pos DESC,id DESC LIMIT 1"
             if act == "up" else
             "SELECT id,pos FROM btns WHERE scope=? AND (pos>? OR (pos=? AND id>?)) ORDER BY pos,id LIMIT 1")
        nb = await db.one(q, scope, pos, pos, bid)
        if nb:
            await db.x("UPDATE btns SET pos=? WHERE id=?", nb[1], bid)
            await db.x("UPDATE btns SET pos=? WHERE id=?", pos, nb[0])
            if nb[1] == pos:  # هم‌پوزیشن بودن؛ جداشون کن
                await db.x("UPDATE btns SET pos=pos+? WHERE id=?", 1 if act == "down" else -1, bid)
    rr = await btn_detail(bid)
    if rr:
        await show(cb, *rr)
    await cb.answer()


@router.callback_query(F.data.startswith("bx:"))
@owner_only
async def cb_bdelask(cb: CallbackQuery):
    bid = int(cb.data[3:])
    await show(cb, "🗑 این دکمه حذف بشه؟", kb([[btn("✅ آره حذف کن", f"bxy:{bid}", color="red"),
                                              btn("❎ نه", f"bd:{bid}", color="green")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("bxy:"))
@owner_only
async def cb_bdel(cb: CallbackQuery):
    bid = int(cb.data[4:])
    r = await db.one("SELECT scope FROM btns WHERE id=?", bid)
    await db.x("DELETE FROM btns WHERE id=?", bid)
    text, mk = await btn_list(r[0] if r else "all")
    await show(cb, text, mk)
    await cb.answer("🗑")


@router.callback_query(F.data.startswith("chdel:"))
@owner_only
async def cb_chdel(cb: CallbackQuery):
    await db.x("DELETE FROM channels WHERE id=?", int(cb.data[6:]))
    text, mk = await menu("chs", cb.bot)
    await show(cb, text, mk)
    await cb.answer()


# ====================== پاسخ خودکار: ویزارد و ویرایش ======================
def extract_content(m: Message):
    """از پیام اونر: (نوع، file_id، متن/کپشن HTML) یا None."""
    cap = m.html_text if (m.text or m.caption) else ""
    if m.sticker:
        return "sticker", m.sticker.file_id, ""
    if m.animation:
        return "animation", m.animation.file_id, cap
    if m.photo:
        return "photo", m.photo[-1].file_id, cap
    if m.video:
        return "video", m.video.file_id, cap
    if m.video_note:
        return "video_note", m.video_note.file_id, ""
    if m.voice:
        return "voice", m.voice.file_id, cap
    if m.audio:
        return "audio", m.audio.file_id, cap
    if m.document:
        return "document", m.document.file_id, cap
    if m.text:
        return "text", "", m.html_text
    return None


async def ar_detail(rid: int):
    r = next((x for x in db.ar if x["id"] == rid), None)
    if not r:
        return None
    words = "، ".join(H.escape(w) for w in (r["raw"] or "").split("\n"))
    prev = strip_tags(r["text"])[:150] if r["text"] else "—"
    text = (f"🤖 <b>پاسخ خودکار</b>\n\n🔤 کلمات: {words}\n{KIND_ICON.get(r['kind'], '💬')} نوع پاسخ: <code>{r['kind']}</code>\n"
            f"🔀 تطبیق: {AR_MODES.get(r['mode'], r['mode'])}\n📍 محدوده: {AR_SCOPES.get(r['scope'], r['scope'])}\n"
            f"📝 متن/کپشن: {H.escape(prev)}")
    return text, kb([
        [btn("✏️ کلمات", f"are:{rid}:words", color="blue"), btn("🔄 تغییر پاسخ", f"are:{rid}:content", color="blue")],
        [btn(f"🔀 {AR_MODES.get(r['mode'])}", f"arm:{rid}:mode", color="blue"),
         btn(f"📍 {AR_SCOPES.get(r['scope'])}", f"arm:{rid}:scope", color="blue")],
        [btn("👁 تست", f"arp:{rid}", color="green"), btn("🗑 حذف", f"arx:{rid}", color="red")],
        [btn("🔙 برگشت", "m:ar", color="blue")]])


@router.callback_query(F.data.startswith("jt:"))
@owner_only
async def cb_jagh_toggle(cb: CallbackQuery):
    lst = await jagh_triggers()
    i = int(cb.data[3:])
    if 0 <= i < len(lst):
        lst[i]["on"] = 0 if lst[i]["on"] else 1
        await jagh_save(lst)
    text, mk = await menu("jagh_tr", cb.bot)
    await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("jtd:"))
@owner_only
async def cb_jagh_del(cb: CallbackQuery):
    lst = await jagh_triggers()
    i = int(cb.data[4:])
    if 0 <= i < len(lst):
        lst.pop(i)
        await jagh_save(lst)
    text, mk = await menu("jagh_tr", cb.bot)
    await show(cb, text, mk)
    await cb.answer("🗑")


@router.callback_query(F.data.startswith("jc:"))
@owner_only
async def cb_jagh_cycle(cb: CallbackQuery):
    what = cb.data[3:]
    key, table = ("jagh_mode", AR_MODES) if what == "mode" else ("jagh_scope", AR_SCOPES)
    keys, cur = list(table), await db.get(key)
    await db.set(key, keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0])
    text, mk = await menu("jagh", cb.bot)
    await show(cb, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("jsp:"))
@owner_only
async def cb_jagh_speed(cb: CallbackQuery):
    arg, cur = cb.data[4:], await db.gf("jagh_delay", 0.4, 10)
    try:
        v = cur + 0.1 if arg == "+" else cur - 0.1 if arg == "-" else float(arg)
    except ValueError:
        return await cb.answer()
    v = round(clamp(v, 0.4, 10), 1)
    await db.set("jagh_delay", str(v))
    text, mk = await menu("jagh", cb.bot)
    await show(cb, text, mk)
    await cb.answer(f"⏱ {v}s")


@router.callback_query(F.data.startswith("gm:"))
@owner_only
async def cb_games(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split(":")
    act = parts[1]
    if act in ("mode", "scope"):
        key, table = ("games_mode", AR_MODES) if act == "mode" else ("games_scope", AR_SCOPES)
        keys, cur = list(table), await db.get(key)
        await db.set(key, keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0])
        text, mk = await menu("games", cb.bot)
        await show(cb, text, mk)
        return await cb.answer()
    gid = parts[2] if len(parts) > 2 else ""
    if gid not in GAMES:
        return await cb.answer()
    G, c = GAMES[gid], (await games.get_cfg())[gid]
    page, note = f"game_{gid}", "✅"
    if act == "t":
        await games.update_game(gid, on=0 if c["on"] else 1)
    elif act == "w":
        win = max(1, min(G["max"], c["win"] + (1 if parts[3] == "+" else -1)))
        await games.update_game(gid, win=win)
        note = f"🎯 {win}"
    elif act == "txtclr":
        await games.update_game(gid, text="")
        note = "↩️"
    elif act == "reset":
        cfg = await games.get_cfg()
        cfg[gid] = games.default_cfg()[gid]
        await games.save_cfg(cfg)
        note = "♻️"
    elif act == "test":
        spawn(games.play_game(cb.bot, gid, cb.message.chat, cb.from_user))
        return await cb.answer(f"{G['emoji']} تست شروع شد")
    elif act in ("words", "txt", "lbl"):
        await state.set_state(S.wait)
        await state.update_data(act={"words": "gm_words", "txt": "gm_text", "lbl": "gm_label"}[act], gid=gid)
        if act == "lbl":
            await show(cb, f"🏷 <b>نام نمایشی بازی {G['label']}</b>\nاسمی که تو متن برنده/دوئل جای <code>{{game}}</code> میاد.\n"
                           f"فعلی: <b>{H.escape(c.get('label') or G['label'])}</b>\nبرای برگشت به نام پیش‌فرض بنویس: <code>حذف</code>\n/cancel برای لغو",
                       kb([back(page)]))
        elif act == "words":
            await show(cb, f"🔤 <b>کلمه‌های بازی {G['label']}</b>\nکلمه‌ها رو بفرست (با کاما یا خط جدید جدا کن)؛ هرکی یکیش رو بنویسه بازی شروع میشه.\n"
                           f"کلمه‌های جدید جای قبلی‌ها رو می‌گیرن. حداکثر ۳۰ کلمه.\n\n<b>فعلی:</b> "
                           + ("، ".join(f"<code>{H.escape(w)}</code>" for w in c["words"]) or "—") +
                           f"\n\nمثال: <code>{G['label']}, {G['emoji']}, {G['words'][-1]}</code>\n/cancel برای لغو", kb([back(page)]))
        else:
            await show(cb, f"🏆 <b>متن برد مخصوص بازی {G['label']}</b>\nفرمت‌دار بفرست. جایگذاری‌ها: "
                           "<code>{username} {mention} {name} {id} {value} {game} {emoji} {group}</code>\n"
                           "برای برگشت به متن کلی بنویس: <code>حذف</code>\n/cancel برای لغو", kb([back(page)]))
        return await cb.answer()
    text, mk = await menu(page, cb.bot)
    await show(cb, text, mk)
    await cb.answer(note)


@router.callback_query(F.data.startswith("rt:"))
@owner_only
async def cb_route(cb: CallbackQuery):
    """ویرایش مسیر دانلود با دکمه (جایگزین تایپ دستی متن مسیرها)."""
    parts = cb.data.split(":")
    act = parts[1]
    routes = parse_routes(await db.get("routes"))[0]
    doms = list(routes)

    async def save():
        await db.set("routes", format_routes(routes) or "#")

    async def go(name):
        text, mk = await menu(name, cb.bot)
        await show(cb, text, mk)
        await cb.answer("✅")

    try:
        if act == "reset":
            await db.unset("routes")
            return await go("routes")
        if act == "a":
            domains = [norm_domain(d) for d in (await db.get("domains")).split(",") if d.strip()]
            dom = domains[int(parts[2])]
            routes.setdefault(dom, ["source", "direct"])
            await save()
            return await go(f"rte:{list(routes).index(dom)}")
        i = int(parts[2])
        dom = doms[i]
    except (ValueError, IndexError):
        return await cb.answer("⚠️ منقضی شده؛ دوباره باز کن.", show_alert=True)
    chain = list(routes[dom])
    if act == "del":
        routes.pop(dom)
        await save()
        return await go("routes")
    if act == "u":
        pos = int(parts[3])
        if 0 < pos < len(chain):
            chain[pos - 1], chain[pos] = chain[pos], chain[pos - 1]
    elif act == "x":
        pos = int(parts[3])
        if len(chain) <= 1:
            return await cb.answer("⚠️ حداقل یه موتور باید بمونه (یا کل مسیر رو حذف کن).", show_alert=True)
        if 0 <= pos < len(chain):
            chain.pop(pos)
    elif act == "t":
        avail = ROUTE_ENGINES + sorted({e for lst in routes.values() for e in lst if e.startswith("@")})
        e = avail[int(parts[3])]
        if e not in chain:
            chain.append(e)
    elif act == "p":
        chain = {"d": ["direct"], "s": ["source"], "ds": ["direct", "source"], "sd": ["source", "direct"]}.get(parts[3], chain)
    routes[dom] = chain
    await save()
    await go(f"rte:{i}")


def fill_music_preview(t_: str) -> str:
    return t_.replace("{q}", "gole khashkhash")


@router.callback_query(F.data == "mc:scope")
@owner_only
async def cb_music_scope(cb: CallbackQuery):
    keys, cur = list(AR_SCOPES), await db.get("music_scope")
    await db.set("music_scope", keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0])
    text, mk = await menu("music", cb.bot)
    await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data == "jtest")
@owner_only
async def cb_jagh_test(cb: CallbackQuery):
    spawn(send_jagh(cb.bot, cb.message.chat.id, None, None, cb.from_user, None))
    await cb.answer("👁")


@router.callback_query(F.data == "ar:add")
@owner_only
async def cb_ar_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(S.wait)
    await state.update_data(act="ar_words")
    await show(cb, "🤖 <b>پاسخ خودکار جدید</b>\n\n<b>مرحله ۱ از ۲</b> — کلمه(ها)ی محرک رو بفرست.\n"
                   "چند کلمه با کاما یا خط جدید جدا کن؛ هر کدوم رو بنویسن، بات جواب میده.\n"
                   "مثال: <code>سلام, درود, hi</code>\n/cancel برای لغو", kb([back("ar")]))
    await cb.answer()


@router.callback_query(F.data.startswith("ard:"))
@owner_only
async def cb_ar_detail(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    r = await ar_detail(int(cb.data[4:]))
    if r:
        await show(cb, *r)
    await cb.answer()


@router.callback_query(F.data.startswith("are:"))
@owner_only
async def cb_ar_edit(cb: CallbackQuery, state: FSMContext):
    _, rid, what = cb.data.split(":")
    await state.set_state(S.wait)
    await state.update_data(act=f"are_{what}", rid=int(rid))
    await show(cb, "✏️ کلمات جدید رو بفرست (با کاما یا خط جدید جدا کن)." if what == "words" else
               "🔄 پاسخ جدید رو بفرست (متن/گیف/استیکر/عکس/ویدیو/...).",
               kb([[btn("🔙 برگشت", f"ard:{rid}", color="blue")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("arm:"))
@owner_only
async def cb_ar_cycle(cb: CallbackQuery):
    _, rid, what = cb.data.split(":")
    rid = int(rid)
    r = next((x for x in db.ar if x["id"] == rid), None)
    if r:
        table, field = (AR_MODES, "mode") if what == "mode" else (AR_SCOPES, "scope")
        keys = list(table)
        nxt = keys[(keys.index(r[field]) + 1) % len(keys)] if r[field] in keys else keys[0]
        await db.x(f"UPDATE autoreplies SET {field}=? WHERE id=?", nxt, rid)
        await db.ar_reload()
        res = await ar_detail(rid)
        if res:
            await show(cb, *res)
    await cb.answer()


@router.callback_query(F.data.startswith("arp:"))
@owner_only
async def cb_ar_preview(cb: CallbackQuery):
    r = next((x for x in db.ar if x["id"] == int(cb.data[4:])), None)
    if r:
        spawn(send_autoreply(cb.bot, r, cb.message.chat.id, None, cb.from_user, None, None, True))
    await cb.answer("👁")


@router.callback_query(F.data.startswith("arx:"))
@owner_only
async def cb_ar_delask(cb: CallbackQuery):
    rid = int(cb.data[4:])
    await show(cb, "🗑 این پاسخ خودکار حذف بشه؟", kb([[btn("✅ آره حذف کن", f"arxy:{rid}", color="red"),
                                                    btn("❎ نه", f"ard:{rid}", color="green")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("arxy:"))
@owner_only
async def cb_ar_del(cb: CallbackQuery):
    await db.x("DELETE FROM autoreplies WHERE id=?", int(cb.data[5:]))
    await db.ar_reload()
    text, mk = await menu("ar", cb.bot)
    await show(cb, text, mk)
    await cb.answer("🗑")


# ====================== سرعت هر انیمیشن ======================
@router.callback_query(F.data.startswith("svt:"))
@owner_only
async def cb_speed_target(cb: CallbackQuery):
    _, t, val = cb.data.split(":")
    if t in ANIM_TARGETS:
        await db.set(f"type_delay_{t}", str(clamp(float(val), 0.2, 10)))
        text, mk = await menu(f"spt_{t}", cb.bot)
        await show(cb, text, mk)
    await cb.answer("✅")


@router.callback_query(F.data.startswith("svr:"))
@owner_only
async def cb_speed_reset(cb: CallbackQuery):
    t = cb.data[4:]
    if t in ANIM_TARGETS:
        await db.set(f"type_delay_{t}", "")
        await db.set(f"type_frames_{t}", "")
        text, mk = await menu(f"spt_{t}", cb.bot)
        await show(cb, text, mk)
    await cb.answer("↩️")


# ====================== بکاپ ======================
@router.callback_query(F.data.startswith("bk:"))
@owner_only
async def cb_backup(cb: CallbackQuery, state: FSMContext):
    if cb.data == "bk:tg":
        await cb.answer("⏳ در حال بکاپ...")
        ok = await persist.backup_now("manual", force=True)
        text, mk = await menu("bk", cb.bot)
        await show(cb, text, mk)
        return await cb.message.answer("✅ بکاپ تو Saved Messages ذخیره شد." if ok else f"❌ بکاپ نشد: <code>{H.escape(persist.STATE['last_err'] or '؟')}</code>")
    if cb.data == "bk:dump":
        raw = (await db.dump()).encode("utf-8")
        name = f"bot-backup-{time.strftime('%Y%m%d-%H%M')}.json"
        if len(raw) > 4 * 1024 * 1024:  # بات‌های پرکاربر: فشرده بفرست (محدودیت دانلود فایل برای بات ۲۰MB ـه)
            import gzip
            raw, name = gzip.compress(raw, 6), name + ".gz"
        await cb.message.answer_document(BufferedInputFile(raw, filename=name),
                                         caption="💾 بکاپ کامل: تنظیمات، دکمه‌ها، پاسخ‌های خودکار، کانال‌های جوین اجباری، "
                                                 "کاربران، گروه‌ها و کانال‌ها. برای بازیابی همین فایل رو از «📥 بازیابی» بفرست.")
        await cb.answer("✅")
    else:
        await state.set_state(S.wait)
        await state.update_data(act="restore")
        await show(cb, "📥 فایل بکاپ (JSON) رو بفرست.\n⚠️ تنظیمات، دکمه‌ها، پاسخ‌های خودکار و کانال‌های فعلی با محتوای فایل جایگزین میشن.\n/cancel برای لغو",
                   kb([back("bk")]))
        await cb.answer()


# ====================== پیام همگانی (چندپیامی) ======================
def bc_kb(n: int):
    return kb([[btn(f"🚀 ارسال ({n} پیام)", "bc:go", color="green"), btn("🧪 تست برای خودم", "bc:test", color="blue")],
               [btn("⏰ زمان‌بندی ارسال", "bc:sched", color="blue")],
               [btn("🗑 پاک‌کردن پیام‌ها", "bc:clear", color="red"), btn("❎ لغو", "m:main", color="red")]])


async def copy_all(bot: Bot, to_chat, from_chat, mids):
    """همه‌ی پیام‌ها با ترتیب (آلبوم‌ها هم یکجا) کپی میشن."""
    try:
        await bot.copy_messages(to_chat, from_chat, mids)
    except (TelegramRetryAfter, TelegramForbiddenError):
        raise
    except TelegramBadRequest:
        for mid in mids:  # fallback: تک‌تک
            await bot.copy_message(to_chat, from_chat, mid)


@router.callback_query(F.data.startswith("bc:"))
@owner_only
async def cb_bc(cb: CallbackQuery, state: FSMContext):
    arg = cb.data[3:]
    d = await state.get_data()
    if arg in ("pick", "view", "members"):  # pick: ارسال به گروه‌های انتخابی | view: دیدن پیام‌های اخیر | members: فقط فهرست اعضا
        await state.update_data(sel=[], act=None, mode=arg)
        return await bg_show(cb, state, 0)
    if arg == "sched":
        if not d.get("mids"):
            return await cb.answer("اول پیام‌هات رو بفرست.", show_alert=True)
        await state.set_state(S.wait)
        await state.update_data(act="bc_time")
        await show(cb, "⏰ <b>زمان ارسال</b> رو بفرست (به وقت ایران):\n"
                       "• بعد از مدتی: <code>30m</code> (دقیقه)، <code>2h</code> (ساعت)، <code>1d</code> (روز)\n"
                       "• ساعت امروز/فردا: <code>21:30</code>\n"
                       "• تاریخ و ساعت: <code>2026-11-20 21:30</code>\n\n"
                       "⚠️ پیام‌ها رو از چت با ربات پاک نکن؛ موقع ارسال از همین‌جا کپی میشن.\n/cancel برای لغو", kb([back("bc")]))
        return await cb.answer()
    if arg in ("go", "test", "clear"):
        mids = d.get("mids") or []
        if not mids:
            return await cb.answer("اول پیام‌هات رو بفرست.", show_alert=True)
        if arg == "clear":
            await state.update_data(mids=[])
            await show(cb, "🗑 پاک شد. پیام‌های جدید رو بفرست.", kb([back("bc")]))
            return await cb.answer()
        if arg == "test":
            try:
                await copy_all(cb.bot, cb.from_user.id, cb.from_user.id, mids)
            except Exception as e:
                return await cb.answer(f"خطا: {e}"[:190], show_alert=True)
            return await cb.answer("🧪 ارسال شد")
        await state.clear()
        await show(cb, "🚀 ارسال شروع شد...", None)
        spawn(run_broadcast(cb.bot, cb.message, cb.from_user.id, mids, d["target"], d.get("sel")))
    else:
        await state.set_state(S.wait)
        await state.update_data(act="bc", target=arg, mids=[])
        await show(cb, "✉️ پیام‌هات رو <b>یکی‌یکی</b> بفرست: متن، عکس (با کپشن)، گیف، استیکر، ویدیو، ... هر چندتا خواستی.\n"
                       "همه با همون ترتیب و فرمت برای مخاطب‌ها ارسال میشن.\n\n/cancel برای لغو", kb([back("bc")]))
    await cb.answer()


@router.callback_query(F.data.startswith("bs:del:"))
@owner_only
async def cb_sched_del(cb: CallbackQuery):
    sid = cb.data.rsplit(":", 1)[1]
    if sid.isdigit():
        await db.x("UPDATE scheduled SET status='cancelled' WHERE id=? AND status='pending'", int(sid))
    text, mk = await menu("sched", cb.bot)
    await show(cb, text, mk)
    await cb.answer("🗑 لغو شد")


async def run_scheduled_one(bot: Bot, sid, owner, target, mids_json, sel_json, overdue: int):
    try:
        if overdue > 6 * 3600:  # بات خیلی وقت خاموش بوده؛ ارسال دیرهنگام نکن
            await db.x("UPDATE scheduled SET status='missed' WHERE id=?", sid)
            return await bot.send_message(owner, f"⚠️ ارسال زمان‌بندی‌شده <b>#{sid}</b> از دست رفت (بات موقع ارسال خاموش بود). اگه لازمه دوباره ارسال کن.")
        status = await bot.send_message(owner, f"⏰ ارسال زمان‌بندی‌شده <b>#{sid}</b> شروع شد...")
        await run_broadcast(bot, status, owner, json.loads(mids_json), target, json.loads(sel_json or "[]"))
        await db.x("UPDATE scheduled SET status='done' WHERE id=?", sid)
    except Exception:
        log.exception("scheduled broadcast %s failed", sid)
        await db.x("UPDATE scheduled SET status='failed' WHERE id=?", sid)


async def run_due_schedules(bot: Bot):
    now = int(time.time())
    for sid, ts, target, owner, mids, sel in await db.q(
            "SELECT id,ts,target,owner,mids,sel FROM scheduled WHERE status='pending' AND ts<=? ORDER BY ts", now):
        await db.x("UPDATE scheduled SET status='running' WHERE id=? AND status='pending'", sid)  # قفل: دوبار اجرا نشه
        spawn(run_scheduled_one(bot, sid, owner, target, mids, sel, now - ts))


async def scheduler_loop(bot: Bot):
    """هر ۲۰ ثانیه پیام‌های همگانی زمان‌بندی‌شده‌ی رسیده رو ارسال می‌کنه."""
    await db.x("UPDATE scheduled SET status='pending' WHERE status='running'")  # اجرای نیمه‌کاره‌ی قبل از ری‌استارت
    while True:
        try:
            await run_due_schedules(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler loop error")
        await asyncio.sleep(T.val("t_sched"))


BG_PAGE = 8


async def bg_show(cb: CallbackQuery, state: FSMContext, page: int):
    """لیست گروه‌های فعال با تیک انتخاب (صفحه‌بندی‌شده)."""
    d = await state.get_data()
    sel = set(d.get("sel") or [])
    groups = await db.q("SELECT id,title,type FROM chats WHERE active=1 ORDER BY type, title COLLATE NOCASE")
    if not groups:
        await show(cb, "🎯 هنوز هیچ گروه فعالی نیست. بات رو تو گروه‌ها اضافه کن.", kb([back("bc")]))
        return await cb.answer()
    pages = max(1, (len(groups) + BG_PAGE - 1) // BG_PAGE)
    page = max(0, min(page, pages - 1))
    rows = []
    for cid, title, ctype in groups[page * BG_PAGE:(page + 1) * BG_PAGE]:
        name = ("📢 " if ctype == "channel" else "") + (title or str(cid)).strip()[:30]
        rows.append([btn(f"{'✅' if cid in sel else '⬜️'} {name}", f"bg:t:{cid}:{page}", color="green" if cid in sel else "none")])
    nav = []
    if page > 0:
        nav.append(btn("◀️", f"bg:p:{page - 1}", color="blue"))
    nav.append(btn(f"{page + 1}/{pages}", "bg:x", color="none"))
    if page < pages - 1:
        nav.append(btn("▶️", f"bg:p:{page + 1}", color="blue"))
    rows.append(nav)
    rows.append([btn("☑️ انتخاب همه", f"bg:a:{page}", color="blue"), btn("🧹 پاک‌کردن انتخاب", f"bg:n:{page}", color="blue")])
    rows.append([btn(f"➡️ ادامه ({len(sel)} گروه)", "bg:ok", color="green")])
    rows.append(back("bc"))
    what = {"view": "گروه‌هایی که می‌خوای پیام‌های اخیرشون رو ببینی",
            "members": "گروه‌هایی که می‌خوای فهرست اعضاشون رو ببینی"}.get(d.get("mode"), "گروه‌هایی که می‌خوای پیام برسه")
    await show(cb, f"🎯 <b>گروه‌های انتخابی</b>\n{what} رو تیک بزن. ({len(groups)} گروه فعال)", kb(rows))
    await cb.answer()


@router.callback_query(F.data.startswith("bg:"))
@owner_only
async def cb_bg(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split(":")
    act = parts[1]
    d = await state.get_data()
    sel = list(d.get("sel") or [])
    page = 0
    if act == "x":
        return await cb.answer()
    if act == "t":
        cid, page = int(parts[2]), int(parts[3])
        sel = [c for c in sel if c != cid] if cid in sel else sel + [cid]
    elif act == "p":
        page = int(parts[2])
    elif act == "a":
        page = int(parts[2])
        sel = [r[0] for r in await db.q("SELECT id FROM chats WHERE active=1")]
    elif act == "n":
        page = int(parts[2])
        sel = []
    elif act == "ok":
        if not sel:
            return await cb.answer("اول حداقل یه گروه انتخاب کن.", show_alert=True)
        if d.get("mode") == "members":
            await state.clear()
            await show(cb, "👥 دارم فهرست اعضا رو میارم...", None)
            spawn(run_view(cb.bot, cb.message, cb.from_user.id, sel, 0, msgs=False))
            return await cb.answer()
        if d.get("mode") == "view":
            await state.update_data(sel=sel)
            await show(cb, f"📜 از <b>{len(sel)}</b> گروه، چندتا پیام آخر رو بیارم؟\n"
                           "(پیام‌ها با همون ترتیب و نوع اصلیشون — متن، گیف، عکس، ویدیو و ... — برای خودت فوروارد میشن.)\n\n"
                           "👥 <b>دیدن اعضای گروه</b>: بات اسم، یوزرنیم و آیدی عددی اعضا رو تو یه لیست نقل‌قولِ جمع‌شده و بولد میاره. "
                           "اگه گروه فهرست اعضا رو محدود کرده باشه، حداقل ادمین‌ها میان. "
                           "بعد از هر بار آوردن پیام‌ها هم فهرست اعضا خودکار میاد.", kb([
                [btn("👥 دیدن اعضای گروه (بدون پیام)", "vw:members", color="green")],
                [btn("۵۰", "vw:50", color="blue"), btn("۱۰۰", "vw:100", color="blue"), btn("۲۰۰", "vw:200", color="blue")],
                [btn("۳۰۰", "vw:300", color="blue"), btn("۵۰۰", "vw:500", color="blue"), btn("✏️ عدد دلخواه", "vw:custom", color="green")],
                [btn("🔙 برگشت به لیست", "bg:p:0", color="blue")]]))
            return await cb.answer()
        await state.set_state(S.wait)
        await state.update_data(act="bc", target="sel", sel=sel, mids=[])
        await show(cb, f"✉️ ارسال برای <b>{len(sel)}</b> گروه انتخابی.\n"
                       "پیام‌هات رو <b>یکی‌یکی</b> بفرست: متن، عکس (با کپشن)، گیف، استیکر، ویدیو، ... هر چندتا خواستی.\n"
                       "همه با همون ترتیب و فرمت ارسال میشن.\n\n/cancel برای لغو", kb([back("bc")]))
        return await cb.answer()
    await state.update_data(sel=sel)
    await bg_show(cb, state, page)


@router.callback_query(F.data.startswith("vw:"))
@owner_only
async def cb_view(cb: CallbackQuery, state: FSMContext):
    arg = cb.data[3:]
    d = await state.get_data()
    sel = list(d.get("sel") or [])
    if not sel:
        return await cb.answer("اول گروه انتخاب کن.", show_alert=True)
    if arg == "custom":
        await state.set_state(S.wait)
        await state.update_data(act="vw_n")
        await show(cb, "✏️ تعداد پیام آخر رو بفرست (عدد بین ۱ تا ۲۰۰۰).\n/cancel برای لغو", kb([back("bc")]))
        return await cb.answer()
    await state.clear()
    if arg == "members":
        await show(cb, "👥 دارم فهرست اعضا رو میارم...", None)
        spawn(run_view(cb.bot, cb.message, cb.from_user.id, sel, 0, msgs=False))
    else:
        await show(cb, "📜 دارم پیام‌ها رو میارم...", None)
        spawn(run_view(cb.bot, cb.message, cb.from_user.id, sel, int(arg)))
    await cb.answer()


async def fwd_chunk(bot: Bot, to_chat, from_chat, ids):
    """تا ۱۰۰ پیام رو با فرستنده‌ی اصلی فوروارد می‌کنه (اگه گروه محافظت‌شده بود، کپی). تعداد رسیده رو برمی‌گردونه."""
    try:
        res = await bot.forward_messages(to_chat, from_chat, ids)
    except TelegramBadRequest as e:
        s = str(e).lower()
        if "protected" in s or "can't be forwarded" in s or "restricted" in s:
            res = await bot.copy_messages(to_chat, from_chat, ids)
        else:
            raise
    return len(res)


async def collect_members(bot: Bot, cid: int):
    """-> (منبع، فهرست اعضا (بدون بات)، تعداد کل اعضا یا None، تعداد بات‌ها).
    منبع: userbot = فهرست کامل | userbot_admins = گروه فهرست رو محدود کرده، فقط ادمین‌ها | bot = ادمین‌ها + دیده‌شده‌ها.
    ۱) یوزربات (Telethon): اگه عضو اون گروه باشه فهرست رو می‌خونه (برای گروه‌های بزرگ حالت aggressive هم امتحان میشه).
    ۲) اگه گروه فهرست رو نمیده: ادمین‌ها از یوزربات.
    ۳) همیشه اضافه میشه: ادمین‌ها از بات (با نقش) + هر کسی که بات تو گروه پیامش/جوینش رو دیده (بات API فهرست کامل نمیده)."""
    users: dict = {}
    src = "bot"

    def put(uid, name, uname, is_bot=False, role=""):
        cur = users.get(uid)
        if cur is None:
            users[uid] = dict(id=uid, username=uname or "", name=(name or "").strip(), bot=bool(is_bot), role=role)
            return
        if role and not cur["role"]:
            cur["role"] = role
        if uname and not cur["username"]:
            cur["username"] = uname
        if name and not cur["name"]:
            cur["name"] = name.strip()

    async def utb(**kw):
        async for u in userbot.client.iter_participants(cid, limit=T.val("t_members_limit"), **kw):
            if getattr(u, "deleted", False):
                continue
            put(u.id, " ".join(x for x in (u.first_name, u.last_name) if x), u.username, bool(u.bot))

    total = None
    try:
        total = await bot.get_chat_member_count(cid)
    except Exception:
        pass
    try:
        await asyncio.wait_for(utb(), 240)
        if users:
            src = "userbot"
            if total and len(users) < total * 0.9:  # گروه بزرگه؛ تلگرام اولش فقط ~۲۰۰ نفر میده
                try:
                    await asyncio.wait_for(utb(aggressive=True), 240)
                except Exception as e:
                    log.info("aggressive members failed for %s: %r", cid, e)
    except Exception as e:
        log.info("members via userbot failed for %s: %r", cid, e)
    if not users:  # لیست کامل بسته‌ست؛ حداقل ادمین‌ها
        try:
            from telethon.tl.types import ChannelParticipantsAdmins
            await asyncio.wait_for(utb(filter=ChannelParticipantsAdmins()), 60)
            if users:
                src = "userbot_admins"
        except Exception as e:
            log.info("admins via userbot failed for %s: %r", cid, e)
    try:
        for a in await bot.get_chat_administrators(cid):
            put(a.user.id, a.user.full_name, a.user.username, a.user.is_bot,
                "creator" if a.status == "creator" else "admin")
    except Exception as e:
        log.info("admins of %s unavailable: %r", cid, e)
    for uid, name, uname in await db.q("SELECT user_id,name,username FROM group_members WHERE chat_id=?", cid):
        put(uid, name, uname)
    humans = [u for u in users.values() if not u["bot"]]
    return src, humans, total, len(users) - len(humans)


ROLE_ICON = {"creator": "👑", "admin": "⭐"}


def member_entry(i: int, u: dict) -> str:
    """یه عضو: اسم، یوزرنیم، آیدی عددی (همه بولد؛ آیدی با یه تپ کپی میشه)."""
    name = H.escape(u["name"] or "بدون نام")
    uname = f"@{H.escape(u['username'])}" if u["username"] else "ندارد"
    return f"<b>{i}. {ROLE_ICON.get(u['role'], '👤')} {name}\n🔖 {uname}\n🆔 <code>{u['id']}</code></b>"


def chunk_members(entries, per_msg: int = 40, max_chars: int = 3400):
    """تلگرام تو هر پیام حداکثر ۱۰۰ فرمت (entity) و ۴۰۹۶ حرف قبول می‌کنه؛ هر عضو ۲ فرمت داره، پس ۴۰ عضو/پیام."""
    chunks, cur, size = [], [], 0
    for e in entries:
        if cur and (len(cur) >= per_msg or size + len(e) + 2 > max_chars):
            chunks.append(cur)
            cur, size = [], 0
        cur.append(e)
        size += len(e) + 2
    if cur:
        chunks.append(cur)
    return chunks


async def send_members_report(bot: Bot, owner_id: int, cid: int, title: str):
    """فهرست اعضا (اسم، یوزرنیم، آیدی عددی) رو تو نقل‌قول جمع‌شده‌ی بولد برای اونر می‌فرسته. -> خط خلاصه برای گزارش پایانی"""
    src, users, total, nbots = await collect_members(bot, cid)
    rank = {"creator": 0, "admin": 1}
    users.sort(key=lambda u: (rank.get(u["role"], 2), (u["name"] or u["username"] or "").lower()))
    with_u = sum(1 for u in users if u["username"])
    src_txt = {"userbot": "یوزربات (فهرست کامل)",
               "userbot_admins": "یوزربات (گروه فهرست اعضا رو محدود کرده؛ فقط ادمین‌ها دیده میشن) + دیده‌شده‌ها",
               "bot": "ادمین‌ها + اعضایی که بات پیامشون/جوینشون رو دیده"}[src]
    head = (f"👥 <b>اعضای {H.escape(title)}</b>\n📡 منبع: {src_txt}\n"
            + (f"👤 کل اعضای گروه: <b>{total}</b>\n" if total else "")
            + f"📋 تو فهرست: <b>{len(users)}</b> | 🔖 دارای یوزرنیم: <b>{with_u}</b> | بدون یوزرنیم: <b>{len(users) - with_u}</b>"
            + (f" | 🤖 بات: {nbots} (نمایش داده نمیشن)" if nbots else "")
            + "\n👑 سازنده | ⭐ ادمین | 👤 عضو")
    if src == "bot":
        head += ("\n\n💡 تلگرام به بات‌ها فهرست کامل اعضا رو نمیده. برای فهرست کامل، اکانت یوزربات رو تو همین گروه عضو کن؛ "
                 "تا اون موقع ادمین‌ها و کسانی که تو گروه پیام دادن یا جوین شدن (از وقتی بات اومده) دیده میشن.")
    elif src == "userbot_admins":
        head += "\n\n⚠️ این گروه اعضاش رو برای بقیه مخفی کرده؛ فقط ادمین‌ها (و اعضای دیده‌شده) قابل دیدنن."
    elif total and len(users) + nbots < total * 0.9:
        head += "\n\n⚠️ تلگرام همه‌ی اعضای این گروه بزرگ رو به یوزربات نداد؛ همین تعداد قابل دیدن بود."
    await bot.send_message(owner_id, head)
    if not users:
        return "👥 عضوی پیدا نشد" + (f" (کل: {total})" if total else "")
    chunks = chunk_members([member_entry(i, u) for i, u in enumerate(users, 1)])
    cap, shown = 12, 0
    for ch in chunks[:cap]:
        for attempt in range(3):
            try:
                await bot.send_message(owner_id, "<blockquote expandable>" + "\n\n".join(ch) + "</blockquote>")
                break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
        shown += len(ch)
        await asyncio.sleep(0.4)
    if len(users) > 40 or shown < len(users):  # کپی کامل برای فهرست‌های بلند
        txt = "ID\tUsername\tName\tRole\n" + "\n".join(
            f"{u['id']}\t{('@' + u['username']) if u['username'] else '-'}\t{u['name'] or '-'}\t{u['role'] or 'member'}" for u in users)
        await bot.send_document(owner_id, BufferedInputFile(txt.encode("utf-8"), filename=f"members_{abs(cid)}.txt"),
                                caption="📄 فهرست کامل: آیدی عددی ⇥ یوزرنیم ⇥ نام ⇥ نقش"
                                        + (f"\n(تو پیام‌ها فقط {shown} نفر اول نشون داده شد.)" if shown < len(users) else ""))
    return f"👥 {len(users)} عضو ثبت‌شده، {with_u} تا با یوزرنیم" + (f" (کل: {total})" if total else "")


async def run_view(bot: Bot, status: Message, owner_id: int, chat_ids, n: int, msgs: bool = True, members: bool = True):
    """آخرین n پیام هر گروه + فهرست یوزرنیم اعضا رو برای اونر می‌فرسته. بات تاریخچه رو نمی‌خونه، پس یه پیام کوتاه تو گروه
    می‌فرسته (و فوراً پاکش می‌کنه) تا شماره‌ی آخرین پیام رو بدونه، بعد پیام‌های قبلش رو با شماره فوروارد می‌کنه.
    msgs=False: فقط فهرست اعضا (هیچ پیامی تو گروه فرستاده نمیشه)."""
    report = []
    for cid in chat_ids:
        row = await db.one("SELECT title FROM chats WHERE id=?", cid)
        title = (row[0] if row and row[0] else str(cid))
        if msgs:
            try:
                probe = await bot.send_message(cid, "·", disable_notification=True)  # پیام کوتاه بی‌صدا؛ فوراً پاک میشه
                last = probe.message_id
                await safe_delete(bot, cid, last)
            except Exception as e:
                report.append(f"❌ {H.escape(title)}: نتونستم تو گروه پیام بفرستم ({H.escape(str(e)[:80])})")
                last = None
            if last:
                start = max(1, last - n)
                ids = list(range(start, last))
                await bot.send_message(owner_id, f"📜 <b>{H.escape(title)}</b> — آخرین {n} پیام (تا قبل از پیام {last})")
                got = 0
                for i in range(0, len(ids), 100):
                    chunk = ids[i:i + 100]
                    for attempt in range(3):
                        try:
                            got += await fwd_chunk(bot, owner_id, cid, chunk)
                            break
                        except TelegramRetryAfter as e:
                            await asyncio.sleep(e.retry_after + 1)
                        except Exception as e:
                            log.warning("view chunk failed: %r", e)
                            break
                    await asyncio.sleep(1)
                report.append(f"✅ {H.escape(title)}: {got} پیام")
        if members:
            try:
                report.append(f"{H.escape(title)} ← " + await send_members_report(bot, owner_id, cid, title))
            except Exception as e:
                log.warning("members report failed for %s: %r", cid, e)
                report.append(f"❌ {H.escape(title)}: فهرست اعضا نیومد ({H.escape(str(e)[:80])})")
    try:
        await status.edit_text("📜 <b>تموم شد</b>\n" + "\n".join(report) +
                               ("\n\n(پیام‌های پاک‌شده و سرویسی مثل جوین/لفت جا افتادن، پس ممکنه کمتر از عدد خواسته‌شده باشه.)" if msgs else ""),
                               reply_markup=kb([back("bc")]))
    except Exception:
        pass


async def run_broadcast(bot: Bot, status: Message, owner_id: int, mids, target: str, only=None):
    ids = []
    if target == "sel":
        ids = list(only or [])
    if target in ("users", "all"):
        ids += [r[0] for r in await db.q("SELECT id FROM users WHERE active=1 AND banned=0")]
    if target in ("groups", "all"):
        ids += [r[0] for r in await db.q("SELECT id FROM chats WHERE active=1")]
    ok = fail = 0
    for i, cid in enumerate(ids, 1):
        for attempt in range(3):
            try:
                await copy_all(bot, cid, owner_id, mids)
                ok += 1
                break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
                if attempt == 2:
                    fail += 1  # بعد از چند بار فلود هنوز نرفت؛ تو آمار گم نشه
            except TelegramForbiddenError:
                fail += 1
                await db.x("UPDATE chats SET active=0 WHERE id=?" if cid < 0 else "UPDATE users SET active=0 WHERE id=?", cid)
                break
            except TelegramMigrateToChat as e:  # گروه به سوپرگروه تبدیل شده: آیدی قدیمی دیگه کار نمیکنه
                await db.x("UPDATE chats SET active=0 WHERE id=?", cid)
                try:
                    await copy_all(bot, e.migrate_to_chat_id, owner_id, mids)
                    ok += 1
                except Exception:
                    fail += 1
                break
            except TelegramBadRequest as e:
                fail += 1
                low = str(e).lower()
                if any(k in low for k in ("chat not found", "peer_id_invalid", "user not found", "user is deactivated", "chat_id is empty")):
                    # (v22) چتِ دیگه‌وجودنداشته قبلاً فعال می‌موند و تو هر پخش همگانی دوباره «ناموفق» حساب میشد
                    await db.x("UPDATE chats SET active=0 WHERE id=?" if cid < 0 else "UPDATE users SET active=0 WHERE id=?", cid)
                break
            except Exception:
                fail += 1
                break
        if i % 25 == 0:
            try:
                await status.edit_text(f"📤 در حال ارسال... {i}/{len(ids)}")
            except Exception:
                pass
        await asyncio.sleep(0.05)
    try:
        await status.edit_text(f"✅ ارسال همگانی تموم شد\n\n📬 موفق: <b>{ok}</b>\n❌ ناموفق: <b>{fail}</b>\n🎯 مجموع: {len(ids)}",
                               reply_markup=kb([back()]))
    except Exception:
        pass
