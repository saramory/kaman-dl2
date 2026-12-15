"""(v24) دکمه‌های «🛡 راهنمای مدیریت گروه» و «🎮 راهنمای بازی‌ها» زیر پیام شروع (مثل «راهنمای دانلود موزیک»).
متن/رنگ/نمایش هر دکمه و متن هر راهنما (برای هر زبان جدا) از پنل ← ظاهر و متن‌ها ← دکمه‌ها ← 🧩 دکمه‌های اصلی قابل‌تنظیمه."""
import html as H

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from db import DEFAULTS, db
from i18n import STR, TRANSLATABLE, tr
from ui import ad_rows, kb, send_animated, spawn

router = Router()

GM_FA = (
    "🛡 <b>راهنمای مدیریت گروه</b>\n\n"
    "ربات رو تو گروه <b>ادمین</b> کن (دسترسی «حذف پیام» و «محدودکردن اعضا») تا مدیریت کار کنه.\n\n"
    "🔒 <b>قفل‌ها</b>\nلینک، عکس، ویدیو، گیف، استیکر، ویس، فایل، فوروارد، یوزرنیم، هشتگ، دستورات، متن انگلیسی/فارسی/عربی/روسی، "
    "شماره تلفن، ایمیل، پیام با هویت کانال و ...\n"
    "<code>قفل لینک</code> · <code>بازکردن عکس</code> · <code>قفل همه</code> · <code>قفل شبانه</code> · <code>قفل چت</code> (بستن واقعی چت)\n\n"
    "🔗 <b>ضدلینک پیشرفته</b>\nهمه‌ی لینک‌ها / فقط تلگرام / فقط سایت‌ها، لینک دعوت (<code>قفل دعوت</code>)، لینک مخفی، لینک کوتاه، "
    "دکمه‌ی لینک‌دار، دامنه بدون http، دامنه‌ی مجاز، لینک تو اسم عضو تازه.\n\n"
    "⚖️ <b>مجازات</b>: حذف پیام، اخطار (با سقف)، سکوت، اخراج یا بن؛ متن اعلام هر کدوم قابل‌تغییره.\n\n"
    "👮 <b>دستورهای ادمین</b> (ریپلای یا آیدی/یوزرنیم):\n"
    "<code>سکوت ۱۰m</code> · <code>رفع سکوت</code> · <code>بن</code> · <code>رفع بن</code> · <code>اخراج</code> · <code>اخطار</code> · "
    "<code>حذف اخطار</code> · <code>حذف</code> · <code>پاکسازی</code> · <code>تایید</code> · <code>فیلتر کلمه</code> · <code>پین</code> · "
    "<code>ارتقا</code> · <code>عزل</code> · <code>اطلاعات</code> · <code>آمار گروه</code> · <code>لینک گروه</code>\n\n"
    "📣 <b>برای همه</b>: <code>/id</code> «آیدی» · <code>/admins</code> «ادمین‌ها» · <code>/rules</code> «قوانین» · «ریپورت» (ریپلای روی پیام متخلف)\n\n"
    "✨ <b>امکانات دیگه</b>: فیلتر کلمات • ضدفلود • ضدرید • محدودیت تازه‌وارد • کپچا • خوش‌آمد/خداحافظی • جوین اجباری کانال • "
    "پاسخ خودکار (<code>افزودن پاسخ کلمه | متن</code>) • قفل شبانه • لاگ\n\n"
    "⚙️ <b>تنظیمات</b>: ادمین گروه <code>/settings</code> بزنه تا پنل همون گروه تو پیوی ربات باز بشه."
)
GM_EN = (
    "🛡 <b>Group management guide</b>\n\nMake the bot an <b>admin</b> (delete messages + restrict members) so it can moderate.\n\n"
    "🔒 <b>Locks</b>: links, photos, videos, GIFs, stickers, voice, files, forwards, usernames, hashtags, commands, language filters, phone numbers, "
    "emails, channel-identity posts...\n<code>lock link</code> style commands in Persian: <code>قفل لینک</code>, <code>بازکردن عکس</code>, <code>قفل همه</code>.\n\n"
    "🔗 <b>Advanced anti-link</b>: all / Telegram-only / websites-only, invite links, hidden links, short links, link buttons, bare domains, "
    "allowed domains, links in member names.\n\n⚖️ <b>Penalties</b>: delete, warn (with limit), mute, kick or ban.\n\n"
    "👮 <b>Admin commands</b>: /mute /unmute /ban /unban /kick /warn /unwarn /del /purge /approve /filter /pin /promote /demote /info /stats /link\n\n"
    "📣 <b>For everyone</b>: /id /admins /rules /report\n\n✨ Word filter, anti-flood, anti-raid, captcha, welcome/goodbye, forced channel join, "
    "auto-replies, night lock, logs.\n\n⚙️ Group admins can send /settings to open that group's panel in the bot's private chat."
)
G_FA = ("🎮 <b>راهنمای بازی‌ها</b>\n\nکلمه‌ی بازی رو تو چت بنویس تا ربات شروعش کنه:\n\n{games}\n\n"
        "⚔️ <b>دوئل:</b> روی پیام یه نفر ریپلای کن و بنویس <code>دوئل</code> (یا <code>دوئل دارت</code>)؛ بدون ریپلای = لابی چندنفره.\n"
        "🏆 <b>جدول برترین‌ها:</b> <code>/top</code> یا «جدول».")
G_EN = ("🎮 <b>Games guide</b>\n\nType a game's keyword in the chat and the bot starts it:\n\n{games}\n\n"
        "⚔️ <b>Duel:</b> reply to someone and type <code>duel</code> (or <code>duel dart</code>); without a reply it opens a multiplayer lobby.\n"
        "🏆 <b>Leaderboard:</b> <code>/top</code>.")

DEFAULTS.setdefault("bi_gmhelp_on", "1")
DEFAULTS.setdefault("bi_gmhelp_text", "🛡 راهنمای مدیریت گروه")
DEFAULTS.setdefault("bi_gmhelp_color", "blue")
DEFAULTS.setdefault("gm_guide_text", GM_FA)
DEFAULTS.setdefault("bi_ghelp_on", "1")
DEFAULTS.setdefault("bi_ghelp_text", "🎮 راهنمای بازی‌ها")
DEFAULTS.setdefault("bi_ghelp_color", "blue")
DEFAULTS.setdefault("games_guide_text", G_FA)
_STR = {
    "bi_gmhelp_text": {"en": "🛡 Group management guide", "ru": "🛡 Управление группой", "ar": "🛡 دليل إدارة المجموعة"},
    "bi_ghelp_text": {"en": "🎮 Games guide", "ru": "🎮 Игры", "ar": "🎮 دليل الألعاب"},
    "gm_guide_text": {"en": GM_EN}, "games_guide_text": {"en": G_EN},
}
TRANSLATABLE.update(_STR)
for _k, _d in _STR.items():
    STR.setdefault(_k, {}).update(_d)


async def games_lines(lang: str) -> str:
    import games as G
    import mgcfg as MC
    out = []
    try:
        cfg = await G.get_cfg()
    except Exception:  # noqa: BLE001
        cfg = {}
    for gid, g in G.GAMES.items():
        c = cfg.get(gid, {})
        if not c.get("on", 1):
            continue
        words = c.get("words") or g["words"]
        out.append(f"{g['emoji']} {c.get('label') or g['label']} — <code>{H.escape(str(words[0]))}</code>")
    for gid in MC.ORDER:
        g = MC.REG.get(gid)
        if not g or not await db.gb(f"mg_{gid}_on"):
            continue
        words = [w.strip() for w in (await db.get(f"mg_{gid}_words") or "").split(",") if w.strip()]
        label = (await db.get(f"mg_{gid}_label")) or (g["fa"] if lang == "fa" else g["en"])
        if words:
            out.append(f"{g['icon']} {label} — <code>{H.escape(words[0])}</code>")
    return "\n".join(out) or "—"


async def guide_html(kind: str, lang: str) -> str:
    if kind == "gm":
        return await tr("gm_guide_text", lang)
    return (await tr("games_guide_text", lang)).replace("{games}", await games_lines(lang))


@router.callback_query(F.data.in_({"gx:gm", "gx:g"}))
async def cb_guide(cb: CallbackQuery):
    await cb.answer()
    kind = "gm" if cb.data == "gx:gm" else "g"
    if kind == "g" and not await db.gb("games_on"):
        return
    import handlers as HD
    ch = cb.message.chat
    lang = await HD.cb_lang_of(cb)
    txt = await guide_html(kind, lang)
    rows = await ad_rows("help")
    thread = cb.message.message_thread_id if getattr(cb.message, "is_topic_message", False) else None
    spawn(send_animated(cb.bot, ch.id, txt, markup=kb(rows) if rows else None, thread=thread,
                        private=ch.type == ChatType.PRIVATE, target="help"))
