"""بخش کاربران: استارت، راهنما، دانلود، انتخاب کیفیت، گروه‌ها."""
import asyncio
import html as H
import logging
import os
import secrets
import shutil
import tempfile
import time

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatMemberStatus as CMS
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramRetryAfter, TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, ChatMemberUpdated, FSInputFile, InputMediaPhoto, InputMediaVideo,
                           Message)

import adult
import directdl
import duel
import minigames
import games
import timing as T
from config import ADULT_CONCURRENCY, DIRECT_CONCURRENCY, MAX_BYTES, TMP_DIR
from db import db
from ui import (PENDING, join_rows, adult_help_html, adult_sites_html, fail_status, release_live, schedule_delete, jagh_triggers, send_jagh, untrack_msg, ad_rows, adult_choice_rows, alert_owner, btn, can_see_group_messages, choice_rows, ephemeral, is_mgr, is_owner, is_staff, kb,
                lang_picker_kb, notify_owners, direct_choice_rows, pending_put, rp_of, safe_delete, send_animated, send_autoreply, spawn,
                spin_on, start_loading, stop_task, welcome_kb)
from i18n import active_langs, ctx_lang, has_lang, picker_enabled, set_lang, t, tr
from routes import chain_for, host_of, is_reddit, is_spotify, is_twitter, parse_routes
from userbot import Item, Result, userbot
from utils import (balance_html, clean_caption, clean_label, compose_button, cut_html, extract_urls, fill, is_back_label, match_words, norm_text, parse_styles,
                   cache_key, download_report, platform_of, quality_key, start_report, strip_tags, style_caption, visible_len)

log = logging.getLogger("bot")
router = Router()
LAST_REQ: dict = {}


def prune(d: dict, ttl: float = 3600, limit: int = 2000):
    """دیکشنری‌های کولداون با گذشت زمان بزرگ نشن."""
    if len(d) <= limit:
        return
    now = time.time()
    for k in [k for k, v in d.items() if now - v > ttl]:
        d.pop(k, None)


ANON_ADMIN = 1087968824  # «GroupAnonymousBot»: ادمین ناشناس تو گروه
GROUPS = (ChatType.GROUP, ChatType.SUPERGROUP)


# ====================== استارت / راهنما ======================
async def send_lang_picker(bot: Bot, chat_id, private: bool, reply_to=None, thread=None):
    """عکس خوش‌آمد + دکمه‌های زبان (پرچم‌دار)؛ بعد از انتخاب زبان، خوش‌آمد و قابلیت‌ها میان."""
    txt = await db.get("lang_pick_text")
    photo = (await db.get("pv_photo" if private else "group_photo")) or None
    kw = dict(reply_markup=await lang_picker_kb(), reply_parameters=rp_of(reply_to), message_thread_id=thread)
    try:
        if photo and visible_len(txt) <= 1000:
            return await bot.send_photo(chat_id, photo, caption=txt, **kw)
        return await bot.send_message(chat_id, txt, **kw)
    except TelegramBadRequest:
        return await bot.send_message(chat_id, strip_tags(txt), parse_mode=None, **kw)


async def send_pv_welcome(bot: Bot, chat_id: int, user):
    lang = await ctx_lang(True, chat_id, user.id)
    txt = fill(await tr("pv_welcome", lang), user=user, botname=await tr("bot_name", lang))
    photo = (await db.get("pv_photo")) or None
    spawn(send_animated(bot, chat_id, txt, photo, await welcome_kb(bot, "pv", is_staff(user.id), lang, mgr=is_mgr(user.id)), target="pv"))


async def send_group_welcome(bot: Bot, chat, user, admin=False):
    lang = await ctx_lang(False, chat.id)
    txt = fill(await tr("group_welcome", lang), user=user, chat=chat, botname=await tr("bot_name", lang))
    if not admin and not await can_see_group_messages(bot, chat.id):
        txt += "\n\n" + await tr("group_warn", lang)
    photo = (await db.get("group_photo")) or None
    spawn(send_animated(bot, chat.id, txt, photo, await welcome_kb(bot, "grp", False, lang), private=False, target="grp"))


async def group_intro(bot: Bot, chat, user, joined_status=None):
    """بات اضافه شد: اول انتخاب زبان (اگه فعاله)، بعدش خوش‌آمد به همون زبان."""
    if await picker_enabled():
        return await send_lang_picker(bot, chat.id, False)
    await send_group_welcome(bot, chat, user, joined_status == CMS.ADMINISTRATOR)


async def is_group_admin(bot: Bot, chat_id: int, uid: int) -> bool:
    if is_owner(uid) or uid == ANON_ADMIN:  # ادمین ناشناس فقط ادمین‌ها هستن
        return True
    try:
        mem = await bot.get_chat_member(chat_id, uid)
        return mem.status in (CMS.ADMINISTRATOR, CMS.CREATOR)
    except Exception:
        return False


def relay_extract(m: Message):
    """از پیامی که یوزربات به بات فرستاده: (نوع، file_id، حجم)."""
    for kind in ("animation", "video", "audio", "voice", "video_note", "document"):
        obj = getattr(m, kind, None)
        if obj:
            return kind, obj.file_id, int(getattr(obj, "file_size", 0) or 0)
    return None


@router.message(F.func(lambda m: userbot.is_relay_echo(m) and relay_extract(m) is not None))
async def on_relay(m: Message):
    """فایل‌های حجیمی که یوزربات برای بات می‌فرسته؛ file_id رو می‌گیریم و به درخواست منتظر تحویل میدیم.
    فقط مدیای اکانت یوزربات تو بازه‌ی انتقال؛ بقیه‌ی پیام‌های همون اکانت (مثلاً لینک اونر) عادی پردازش میشن.
    (v21) پیام انتقال دیررسیده/اضافه (منتظری نیست) هم بی‌صدا نادیده گرفته میشه تا آهنگ‌یاب یا هندلرهای دیگه
    اون رو «ویدیوی کاربر» حساب نکنن و ویدیوی اصلی گم نشه."""
    got = relay_extract(m)
    if got:
        userbot.resolve_relay(got[0], got[1], got[2])
    return


START_LAST: dict = {}


async def report_start(bot: Bot, user, is_new: bool):
    """گزارش استارت کاربر تو پیوی برای اونر (اسم، یوزرنیم، آیدی عددی)."""
    try:
        if is_owner(user.id) or not await db.gb("notify_start"):
            return
        if await db.gb("notify_new_only") and not is_new:
            return
        now = time.time()
        if now - START_LAST.get(user.id, 0) < 30:  # استارت پشت‌سرهم یه نفر، گزارش تکراری نده
            return
        START_LAST[user.id] = now
        prune(START_LAST)
        total = (await db.one("SELECT COUNT(*) FROM users"))[0]
        await notify_owners(bot, start_report(user, is_new, total, getattr(user, "language_code", "") or ""))
    except Exception:
        log.exception("start report failed")


@router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def start_pv(m: Message):
    known = await db.one("SELECT 1 FROM users WHERE id=?", m.from_user.id)
    await db.add_user(m.from_user)
    spawn(report_start(m.bot, m.from_user, is_new=not known))
    if await picker_enabled() and not await has_lang(True, m.from_user.id):
        return await send_lang_picker(m.bot, m.chat.id, True)  # اول زبان
    await send_pv_welcome(m.bot, m.chat.id, m.from_user)


@router.message(CommandStart(), F.chat.type.in_(set(GROUPS)))
async def start_group(m: Message):
    await db.add_chat(m.chat)
    if await picker_enabled() and not await has_lang(False, m.chat.id):
        return await send_lang_picker(m.bot, m.chat.id, False)
    await send_group_welcome(m.bot, m.chat, m.from_user)


async def send_help(bot: Bot, chat_id, user=None, chat=None, private=True, reply_to=None, thread=None):
    domains = [d.strip() for d in (await db.get("domains")).split(",") if d.strip()]
    lang = await ctx_lang(private, chat_id, user.id if user else 0)
    txt = fill(await tr("help_text", lang), user=user, chat=chat, botname=await tr("bot_name", lang),
               extra={"{platforms}": H.escape(" • ".join(domains))})
    rows = await ad_rows("help")
    spawn(send_animated(bot, chat_id, txt, markup=kb(rows) if rows else None, reply_to=reply_to,
                        thread=thread, private=private, target="help"))


@router.message(Command("help"))
async def help_cmd(m: Message):
    await send_help(m.bot, m.chat.id, m.from_user, m.chat, m.chat.type == ChatType.PRIVATE, m.message_id,
                    m.message_thread_id if m.is_topic_message else None)


@router.callback_query(F.data == "help")
async def cb_help(cb: CallbackQuery):
    await cb.answer()
    ch = cb.message.chat
    await send_help(cb.bot, ch.id, cb.from_user, ch, ch.type == ChatType.PRIVATE)


@router.message(Command("dltest"))
async def dltest_cmd(m: Message):
    """فقط اونر: سلامت موتور دانلود مستقیم (نسخه‌ی yt-dlp، ffmpeg، deno و پوشش هر پلتفرم) بدون اینترنت."""
    if not m.from_user or not is_owner(m.from_user.id):
        return
    txt = await asyncio.get_running_loop().run_in_executor(None, directdl.selfcheck)
    await m.reply("🩺 <b>تست موتور دانلود مستقیم</b>\n\n" + txt)


@router.message(Command("ping"))
async def ping(m: Message):
    lang = await ctx_lang(m.chat.type == ChatType.PRIVATE, m.chat.id, m.from_user.id if m.from_user else 0)
    await m.reply(t("ping", lang))


@router.message(Command("status"), F.chat.type.in_(set(GROUPS)))
async def group_status(m: Message):
    """چک سریع اینکه چرا تو گروه جواب نمیده."""
    if not m.from_user or not await is_group_admin(m.bot, m.chat.id, m.from_user.id):
        return
    me = await m.bot.me()
    bm = await m.bot.get_chat_member(m.chat.id, me.id)
    is_admin = bm.status in (CMS.ADMINISTRATOR, CMS.CREATOR)
    privacy_off = bool(getattr(me, "can_read_all_group_messages", False))
    crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
    ok = is_admin or privacy_off
    txt = (f"🩺 <b>وضعیت تو این گروه</b>\n\n"
         f"{'✅' if is_admin else '❌'} ادمین بودن بات\n"
         f"{'✅' if privacy_off else '❌'} پرایوسی مود خاموش (BotFather)\n"
         f"{'✅' if (not crow or crow[0]) else '❌'} دانلودر تو این گروه فعاله\n"
         f"{'✅' if await db.gb('enabled') else '❌'} بات روشنه\n\n")
    txt += ("✅ همه‌چی درسته؛ لینک بفرستید." if ok else
          "⚠️ الان بات لینک‌های گروه رو <b>نمی‌بینه</b>. یا منو ادمین کنید، یا تو BotFather: "
          "<code>/setprivacy</code> ← Disable (بعدش یه بار بات رو از گروه حذف و دوباره اضافه کنید).")
    await m.reply(txt)


@router.message(Command(commands=["on", "off"]), F.chat.type.in_(set(GROUPS)))
async def group_toggle(m: Message):
    if not m.from_user or not await is_group_admin(m.bot, m.chat.id, m.from_user.id):
        return
    on = m.text.startswith("/on")
    await db.add_chat(m.chat)
    await db.x("UPDATE chats SET enabled=? WHERE id=?", 1 if on else 0, m.chat.id)
    lang = await ctx_lang(False, m.chat.id)
    await m.reply(t("grp_on" if on else "grp_off", lang))


@router.message(Command("lang"))
async def lang_cmd(m: Message):
    """/lang : تغییر زبان (تو گروه فقط ادمین‌ها)."""
    if not await picker_enabled() or not m.from_user:
        return
    private = m.chat.type == ChatType.PRIVATE
    if not private and not await is_group_admin(m.bot, m.chat.id, m.from_user.id):
        return
    await send_lang_picker(m.bot, m.chat.id, private, m.message_id, m.message_thread_id if m.is_topic_message else None)


@router.callback_query(F.data == "lgm")
async def cb_lang_menu(cb: CallbackQuery):
    """دکمه‌ی «🌐 زبان» زیر پیام خوش‌آمد."""
    ch = cb.message.chat
    private = ch.type == ChatType.PRIVATE
    if not await picker_enabled():
        return await cb.answer()
    if not private and not await is_group_admin(cb.bot, ch.id, cb.from_user.id):
        lang = await ctx_lang(False, ch.id)
        return await cb.answer(t("lang_admin_only", lang), show_alert=True)
    await cb.answer()
    await send_lang_picker(cb.bot, ch.id, private)


@router.callback_query(F.data.startswith("lg:"))
async def cb_lang(cb: CallbackQuery):
    """کاربر/گروه زبان رو انتخاب کرد: ذخیره، پاک‌کردن پیام انتخاب، و فرستادن خوش‌آمد به همون زبان."""
    code = cb.data[3:]
    if code not in await active_langs():
        return await cb.answer()
    ch = cb.message.chat
    private = ch.type == ChatType.PRIVATE
    if private:
        await db.add_user(cb.from_user)
        await set_lang(True, cb.from_user.id, code)
    else:
        if not await is_group_admin(cb.bot, ch.id, cb.from_user.id):
            lang = await ctx_lang(False, ch.id)
            return await cb.answer(t("lang_admin_only", lang), show_alert=True)
        await db.add_chat(ch)
        await set_lang(False, ch.id, code)
    await cb.answer(t("lang_saved", code))
    await safe_delete(cb.bot, ch.id, cb.message.message_id)
    if private:
        await send_pv_welcome(cb.bot, ch.id, cb.from_user)
    else:
        await send_group_welcome(cb.bot, ch, cb.from_user)


@router.callback_query(F.data == "chk")
async def cb_check(cb: CallbackQuery):
    lang = await cb_lang_of(cb)
    if await check_join(cb.bot, cb.from_user.id):
        return await cb.answer(t("join_not", lang), show_alert=True)
    await cb.answer(t("join_ok_alert", lang), show_alert=True)
    try:
        await cb.message.edit_text(t("join_ok_msg", lang))
    except Exception:
        pass


async def cb_lang_of(cb: CallbackQuery) -> str:
    ch = cb.message.chat
    return await ctx_lang(ch.type == ChatType.PRIVATE, ch.id, cb.from_user.id)


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer(t("busy", await cb_lang_of(cb)))


async def check_join(bot: Bot, uid: int):
    missing = []
    for chat, title, link in await db.q("SELECT chat,title,link FROM channels"):
        try:
            ref = int(chat) if chat.lstrip("-").isdigit() else chat
            mem = await bot.get_chat_member(ref, uid)
            if mem.status in (CMS.LEFT, CMS.KICKED):
                missing.append((title, link))
        except Exception:
            continue
    return missing


# ====================== اضافه/حذف شدن بات از گروه ======================
@router.my_chat_member()
async def on_my_chat_member(ev: ChatMemberUpdated, bot: Bot):
    chat, new, old = ev.chat, ev.new_chat_member.status, ev.old_chat_member.status
    if chat.type == ChatType.PRIVATE:
        await db.x("UPDATE users SET active=? WHERE id=?", 1 if new == CMS.MEMBER else 0, chat.id)
        return
    if chat.type == ChatType.CHANNEL:  # کانال‌هایی که بات توشون عضو/ادمینه هم ثبت میشن (و با بکاپ دیتابیس بعد از دیپلوی می‌مونن)
        if new in (CMS.MEMBER, CMS.ADMINISTRATOR):
            await db.add_chat(chat)
            if old in (CMS.LEFT, CMS.KICKED) and await db.gb("notify_group_add"):
                await notify_owners(bot, f"📢 <b>بات به یه کانال اضافه شد</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n📢 کانال: <b>{H.escape(chat.title or '')}</b>\n"
                                         f"🆔 آیدی: <code>{chat.id}</code>"
                                         + (f"\n🔖 @{H.escape(chat.username)}" if getattr(chat, "username", None) else ""))
        else:
            await db.x("UPDATE chats SET active=0 WHERE id=?", chat.id)
        return
    if chat.type not in GROUPS:
        return
    if new in (CMS.MEMBER, CMS.ADMINISTRATOR):
        await db.add_chat(chat)
        if old in (CMS.LEFT, CMS.KICKED):
            await set_lang(False, chat.id, "")  # هر بار که بات دوباره اضافه میشه، زبان از نو پرسیده میشه
            await group_intro(bot, chat, ev.from_user, new)
            if await db.gb("notify_group_add"):
                seen = await can_see_group_messages(bot, chat.id) or new == CMS.ADMINISTRATOR
                who = ev.from_user
                uname = f"@{H.escape(who.username)}" if who.username else "ندارد"
                members_info = ""
                try:  # بات فقط تعداد اعضا و ادمین‌ها رو می‌تونه ببینه؛ فهرست کامل از پنل ← پیام همگانی ← مشاهده‌ی گروه
                    cnt = await bot.get_chat_member_count(chat.id)
                    adm = [f"@{H.escape(a.user.username)}" for a in await bot.get_chat_administrators(chat.id)
                           if a.user.username and not a.user.is_bot]
                    members_info = f"👥 تعداد اعضا: <b>{cnt}</b>\n" + (f"👮 ادمین‌ها: {' '.join(adm[:15])}\n" if adm else "")
                except Exception:
                    pass
                await notify_owners(
                    bot, f"➕ <b>بات به یه گروه اضافه شد</b>\n┄┄┄┄┄┄┄┄┄┄┄┄\n"
                         f"👥 گروه: <b>{H.escape(chat.title or '')}</b>\n🆔 آیدی گروه: <code>{chat.id}</code>\n"
                         f"👤 توسط: <a href=\"tg://user?id={who.id}\">{H.escape(who.full_name)}</a>\n"
                         f"🔖 یوزرنیم: {uname}\n🆔 آیدی عددی: <code>{who.id}</code>\n" + members_info
                         + ("" if seen else "\n⚠️ ادمین نیستم و پرایوسی مود روشنه؛ لینک‌ها رو نمی‌بینم."))
    else:
        await db.x("UPDATE chats SET active=0 WHERE id=?", chat.id)


# ====================== ارسال مدیا ======================
def final_caption(raw: str, footer: str, styles) -> str:
    """کپشن اصلی (با فرمت انتخابی پنل) + فوتر؛ زیر ~۱۰۰۰ کاراکتر نگه داشته میشه."""
    budget = 1000 - (visible_len(footer) + 2 if footer else 0)
    if raw and visible_len(raw) > max(budget, 0):
        raw = cut_html(raw, max(budget, 0))
    raw = style_caption(balance_html(raw), styles) if raw else ""
    cap = raw
    if footer:
        cap = (cap + "\n\n" if cap else "") + footer
    return cap


async def with_recog_btn(markup, kind: str, lang: str):
    """زیر ویدیوهای دانلودی دکمه‌ی «🎵 شناسایی آهنگ» (از پنل ← 🎵 آهنگ‌یاب قابل خاموش‌کردنه)."""
    if kind != "video" or not (await db.gb("music_on") and await db.gb("music_recog_on") and await db.gb("music_recog_btn")):
        return markup
    row = [btn(await tr("music_recog_btn_text", lang), "mr:go", color=await db.get("music_c_recog"))]
    return kb([row] + (list(markup.inline_keyboard) if markup else []))


async def send_item(bot, chat_id, it, cap, markup, rp, thread, lang="fa"):
    markup = await with_recog_btn(markup, it.kind, lang)
    f = it.file_id or FSInputFile(it.path)  # file_id = فایل حجیمِ منتقل‌شده (بدون آپلود)
    th = FSInputFile(it.thumb) if it.thumb and os.path.exists(it.thumb) else None
    common = dict(chat_id=chat_id, reply_markup=markup, reply_parameters=rp, message_thread_id=thread)

    async def go(c, pm):
        kw = dict(caption=c, parse_mode=pm, **common) if it.kind != "video_note" else dict(**common)
        if it.kind == "photo":
            return await bot.send_photo(photo=f, **kw)
        if it.kind == "video":
            return await bot.send_video(video=f, duration=it.duration, width=it.width, height=it.height,
                                        thumbnail=th, supports_streaming=True, **kw)
        if it.kind == "audio":
            return await bot.send_audio(audio=f, duration=it.duration, title=it.title, performer=it.performer,
                                        thumbnail=th, **kw)
        if it.kind == "voice":
            return await bot.send_voice(voice=f, duration=it.duration, **kw)
        if it.kind == "animation":
            return await bot.send_animation(animation=f, duration=it.duration, width=it.width, height=it.height,
                                            thumbnail=th, **kw)
        if it.kind == "video_note":
            return await bot.send_video_note(video_note=f, duration=it.duration, **kw)
        return await bot.send_document(document=f, thumbnail=th, **kw)

    try:
        return await go(cap or None, "HTML")
    except TelegramBadRequest as e:
        if any(w in str(e).lower() for w in ("parse", "entit", "tag")):
            return await go(strip_tags(cap) or None, None)
        raise


async def deliver(bot, ctx, items, markup, footer, src):
    chat_id, thread = ctx["chat_id"], ctx["thread"]
    rp = rp_of(ctx["reply_id"]) if (not ctx["private"] or await db.gb("reply_pv")) else None
    styles = parse_styles(await db.get("caption_style"))
    show_cap = await db.gb("show_caption")
    groups, seen, sent = [], {}, []
    for it in items:
        if it.group and it.group in seen:
            seen[it.group].append(it)
        else:
            lst = [it]
            groups.append(lst)
            if it.group:
                seen[it.group] = lst
    for g in groups:
        raw = ""
        if show_cap:
            raw = next((clean_caption(i.caption, src) for i in g if i.caption and clean_caption(i.caption, src)), "")
        cap = final_caption(raw, footer, styles)
        if len(g) > 1 and all(i.kind in ("photo", "video") for i in g):
            for s in range(0, len(g), 10):
                media = []
                for idx, it in enumerate(g[s:s + 10]):
                    c = cap if (idx == 0 and s == 0) else None
                    if it.kind == "photo":
                        media.append(InputMediaPhoto(media=it.file_id or FSInputFile(it.path), caption=c, parse_mode="HTML"))
                    else:
                        media.append(InputMediaVideo(media=it.file_id or FSInputFile(it.path), caption=c, parse_mode="HTML",
                                                     duration=it.duration, width=it.width, height=it.height,
                                                     supports_streaming=True))
                try:
                    sent += await bot.send_media_group(chat_id, media, reply_parameters=rp, message_thread_id=thread)
                except TelegramBadRequest as e:
                    if "parse" not in str(e).lower() and "entit" not in str(e).lower():
                        raise
                    for md in media:
                        md.caption = strip_tags(md.caption) if md.caption else None
                        md.parse_mode = None
                    sent += await bot.send_media_group(chat_id, media, reply_parameters=rp, message_thread_id=thread)
            if markup:
                await bot.send_message(chat_id, "⬇️", reply_markup=markup, message_thread_id=thread)
        else:
            for idx, it in enumerate(g):
                sent.append(await send_item(bot, chat_id, it, cap if idx == 0 else "", markup if idx == len(g) - 1 else None,
                                            rp, thread, ctx.get("lang", "fa")))
    return sent


async def bookkeep(bot, ctx):
    """شمارنده‌ی دانلود کاربر/گروه + حذف لینک تو گروه (اگه تنظیم شده)."""
    uid, chat_id = ctx["uid"], ctx["chat_id"]
    if uid != ANON_ADMIN:
        await db.x("UPDATE users SET downloads=downloads+1 WHERE id=?", uid)
    if not ctx["private"]:
        await db.x("UPDATE chats SET downloads=downloads+1 WHERE id=?", chat_id)
        if await db.gb("del_link"):
            await safe_delete(bot, chat_id, ctx["reply_id"])


async def finish(bot, ctx, res, status, work, src, platform):
    """
    نتیجه‌ی بات منبع رو تحویل کاربر میده.
    خروجی: "ok" | "choice" | "fail"  (روی شکست، پیام خطا رو صدا‌زننده نشون میده؛ علتش تو res.fail)
    """
    chat_id = ctx["chat_id"]
    lang = ctx.get("lang", "fa")
    if res.choice:  # بات منبع دوباره دکمه داد (مثلاً منوی بعدی)
        await present_choice(bot, ctx, res.choice, src)
        await safe_delete(bot, chat_id, status.message_id)
        return "choice"
    items = res.items
    pending_relay = [i for i in items if i.relay_msg and not i.file_id]
    if pending_relay:
        await _edit_status(status, await tr("msg_relay", lang))
        for i in pending_relay:
            await userbot.relay(i)
    def _fsize(p):  # (v22) فایلی که وسط کار پاک/جابه‌جا شده getsize رو با FileNotFoundError می‌ترکوند و کل دانلود بی‌جواب می‌موند
        try:
            return os.path.getsize(p)
        except OSError:
            return -1

    big = [i for i in items if not i.file_id and (not i.path or _fsize(i.path) > MAX_BYTES)]
    items = [i for i in items if i.file_id or (i.path and 0 <= _fsize(i.path) <= MAX_BYTES)]
    if not items:
        if big and any(i.relay_msg for i in big):  # انتقال فایل حجیم تلاش شد ولی نشد
            res.fail = "error"
        elif big:
            res.fail = "toobig_tg"
        else:  # فایل‌ها وجود ندارن
            res.fail = res.fail or "error"
        return "fail"
    markup_rows = await ad_rows("media")
    await deliver(bot, ctx, items, kb(markup_rows) if markup_rows else None, await tr("footer", lang), src)
    await safe_delete(bot, chat_id, status.message_id)
    await bookkeep(bot, ctx)
    return "ok"


async def _edit_status(status, text):
    try:
        await status.edit_text(text)
    except TelegramBadRequest:
        try:
            await status.edit_text(strip_tags(text), parse_mode=None)
        except Exception:
            pass
    except Exception:
        pass


async def present_choice(bot, ctx, choice, src):
    """پیام انتخاب کیفیت (عکس + عنوان + دکمه‌ها) رو مثل بات منبع برای کاربر می‌فرسته."""
    title = clean_caption(choice.title, src)
    lang = ctx.get("lang", "fa")
    # منوی اول (کیفیت/فرمت) و منوی بعدی (زبان صدا و ...) هر کدوم متن جدای قابل‌ویرایش دارن
    hint = await tr("choice_hint_sub" if getattr(choice, "level", 0) > 0 else "choice_hint", lang)
    cap = title
    if hint:
        cap = (cap + "\n\n" if cap else "") + hint
    cap = cap or "👇"
    if visible_len(cap) > 1000:
        cap = cut_html(cap, 1000)
    token = pending_put(dict(ctx=dict(ctx), choice=choice, src=src, mid=None, photo=bool(choice.thumb)))
    rows = await choice_rows(token, choice) + await ad_rows("choice")
    markup = kb(rows)
    rp = rp_of(ctx["reply_id"])
    kw = dict(reply_markup=markup, reply_parameters=rp, message_thread_id=ctx["thread"])
    try:
        if choice.thumb and os.path.exists(choice.thumb):
            msg = await bot.send_photo(ctx["chat_id"], FSInputFile(choice.thumb), caption=cap, **kw)
        else:
            msg = await bot.send_message(ctx["chat_id"], cap, **kw)
    except TelegramBadRequest as e:
        if "parse" not in str(e).lower() and "entit" not in str(e).lower():
            PENDING.pop(token, None)
            raise
        plain = strip_tags(cap)
        if choice.thumb and os.path.exists(choice.thumb):
            msg = await bot.send_photo(ctx["chat_id"], FSInputFile(choice.thumb), caption=plain, parse_mode=None, **kw)
        else:
            msg = await bot.send_message(ctx["chat_id"], plain, parse_mode=None, **kw)
    PENDING[token]["mid"] = msg.message_id


def mkctx(m: Message):
    return dict(
        chat_id=m.chat.id, reply_id=m.message_id, uid=m.from_user.id if m.from_user else 0,
        thread=m.message_thread_id if m.is_topic_message else None,
        private=m.chat.type == ChatType.PRIVATE,
    )


# ====================== موتور دانلود مستقیم (فال‌بک / توییتر / اسپاتیفای) ======================
DIRECT_SEM = asyncio.Semaphore(max(1, DIRECT_CONCURRENCY))
CANCELS: dict = {}  # token -> (Event, uid): لغو دانلود پلی‌لیست اسپاتیفای

ERR_TEXT = {"toobig": "msg_toobig", "toobig_tg": "msg_toobig", "timeout": "msg_timeout", "login": "msg_login", "private": "msg_private",
            "unsupported": "msg_unsupported", "error": "msg_error", "unavailable": "msg_unavailable", "upcoming": "msg_upcoming",
            "network": "msg_error", "flood": "msg_flood"}

# خطاهایی که «به خاطر خودِ اون لینک» هستن (نه مشکل سرور) و نباید برای اونر هشدار بفرستن
BENIGN_ERRS = ("private", "unavailable", "upcoming", "unsupported", "toobig", "toobig_tg", "timeout")


def hint_for(code: str, detail: str = "") -> str:
    """راهنمای رفع برای پیام هشدار اونر؛ بر اساس علت واقعی بلاک."""
    if code != "login":
        return ""
    d = (detail or "").lower()
    if "not a bot" in d or "sign in to confirm" in d:
        return ("\n💡 یوتیوب IP سرور رو «ربات» تشخیص داده. راه‌حل: پنل ← 🍪 کوکی‌ها (یا دستور /cookies) ← کوکی یه اکانت یوتیوب (ترجیحاً اکانت فرعی) رو بذار؛ "
                "یا YTDLP_PROXY (پراکسی مسکونی) رو تنظیم کن.")
    if "age" in d and ("restrict" in d or "confirm your age" in d):
        return "\n💡 محتوای سن‌دار: بدون کوکی اکانتِ لاگین‌شده (پنل ← 🍪 کوکی‌ها) قابل دانلود نیست."
    if any(k in d for k in ("403", "forbidden", "cloudflare", "429", "too many", "unable to download webpage")):
        return ("\n💡 سایت درخواست سرور رو بلاک کرده (کلودفلر/محدودیت IP). امپرسونیت مرورگر خودکار امتحان میشه (نیازمند curl_cffi)؛ "
                "اگه باز هم نشد: کوکی (پنل ← 🍪 کوکی‌ها) یا YTDLP_PROXY.")
    return "\n💡 سایت بلاک کرده؛ کوکی (پنل ← 🍪 کوکی‌ها) یا YTDLP_PROXY رو تنظیم کن."


async def err_text(code: str, lang: str) -> str:
    """متن خطای قابل‌ویرایش (پنل ← پیام‌های سیستمی) بر اساس علت شکست."""
    key = ERR_TEXT.get(code, "msg_fail")
    txt = await tr(key, lang)
    if key == "msg_toobig":  # toobig = سقف دانلود مستقیم (پنل)؛ toobig_tg = سقف آپلود تلگرام
        mb = await db.gi("direct_max_mb", 10, 4000) if code == "toobig" else MAX_BYTES // 1048576
        txt = txt.replace("{mb}", str(mb))
    return txt


async def audio_err_text(code: str, lang: str) -> str:
    """مثل err_text ولی برای آهنگ: «سایت بلاک کرده» متن جدای خودش رو داره (پنل ← آهنگ‌یاب ← متن‌ها)."""
    if code == "login":
        return (await tr("music_blocked_text", lang)).replace("{title}", "")
    return await err_text(code, lang)


async def final_fail(status, text: str, audio: bool):
    """متن خطای نهایی. برای آهنگ بعد از «زمان حذف خطا» (پنل ← آهنگ‌یاب؛ ۰ = پاک نشه) خودش پاک میشه."""
    ok = await fail_status(status, text)
    if audio and ok:
        ttl = await db.gi("music_err_ttl", 0, 3600)
        if ttl:
            schedule_delete(status.bot, status.chat.id, status.message_id, ttl)


async def engine_chain(url: str) -> list:
    routes, _ = parse_routes(await db.get("routes"))
    return chain_for(url, routes, await db.gb("fallback_direct"))


async def resolve_src(eng: str) -> str:
    return await db.get("source_bot") if eng == "source" else eng


async def audio_domain(url: str) -> bool:
    host = host_of(url)
    doms = [d.strip().lower() for d in (await db.get("direct_audio_domains")).split(",") if d.strip()]
    return any(host == d or host.endswith("." + d) for d in doms)


async def cache_send(bot: Bot, ctx: dict, key: str) -> bool:
    """مدیای مستقیمِ قبلاً ارسال‌شده: با file_id، بدون دانلود دوباره. (از همون جدول کش +۱۸ استفاده میشه)"""
    if not await db.gb("direct_cache_on"):
        return False
    row = await db.one("SELECT file_id,kind,title,duration,width,height,size FROM adult_cache WHERE k=?", key)
    if not row:
        return False
    item = Item(path="", kind=row[1] or "document", caption="", duration=row[3] or None, width=row[4] or None,
                height=row[5] or None, size=row[6] or 0, file_id=row[0])
    rows = list(ctx.get("extra_rows") or []) + await ad_rows("media")
    try:
        await deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", ctx["lang"]), "")
    except TelegramBadRequest as e:
        msg = str(e).lower()
        if not any(w in msg for w in ("file identifier", "wrong file", "file reference", "http url", "wrong remote")):
            raise
        await db.x("DELETE FROM adult_cache WHERE k=?", key)
        return False
    return True


async def cache_put(key: str, sent, title: str, duration: int, width: int, height: int, size: int):
    if not (sent and await db.gb("direct_cache_on")):
        return
    got = relay_extract(sent[0])
    if got:
        await db.x("INSERT OR REPLACE INTO adult_cache(k,file_id,kind,title,duration,width,height,size,ts) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", key, got[1], got[0], title or "", duration or 0, width or 0,
                   height or 0, size or 0, int(time.time()))


def item_of(r: dict, group=None) -> Item:
    kind = r.get("kind") or "video"
    return Item(path=r["path"], kind=kind,
                caption="" if kind == "audio" else H.escape(r.get("title") or ""),
                group=group, width=r.get("width") or None, height=r.get("height") or None,
                duration=r.get("duration") or None,
                title=(r.get("title") or None) if kind == "audio" else None,
                performer=r.get("performer") or None, thumb=r.get("thumb"), size=r.get("size") or 0)


async def relay_big(items: list):
    """فایل‌های بالای ۵۰MB رو یوزربات برای بات می‌فرسته تا با file_id به کاربر برسه. خطا: DirectError('toobig')."""
    for it in items:
        if it.file_id or not it.path or os.path.getsize(it.path) <= MAX_BYTES:
            continue
        got = None
        if await db.gb("big_files"):
            got = await userbot.relay_file(it.path, it.size, it.duration or 0, it.width or 0, it.height or 0)
        if not got:
            raise directdl.DirectError("toobig_tg")
        it.kind, it.file_id = got


async def run_spotify(bot: Bot, ctx: dict, url: str, status, work: str, box: dict):
    """آهنگ/آلبوم/پلی‌لیست اسپاتیفای؛ هر آهنگ به‌محض آماده‌شدن ارسال میشه (نه اینکه همه رو منتظر بمونه).
    -> ("ok"|"fail"|"cancel", کد خطا)"""
    await stop_task(box.get("spin"))
    box["spin"] = None
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    max_bytes = await db.gi("direct_max_mb", 10, 4000) * 1048576
    res = await directdl.spotify_resolve(url)
    tracks = res["tracks"][:await db.gi("sp_max_tracks", 1, 500)]
    n = len(tracks)
    token = secrets.token_urlsafe(5)
    ev = asyncio.Event()
    CANCELS[token] = (ev, ctx["uid"])
    cancel_kb = kb([[btn(await tr("sp_cancel_text", lang), f"cx:{token}", color=await db.get("sp_cancel_color"))]]) if n > 1 else None
    tpl = await tr("msg_sp_progress", lang)
    frames = [x for x in (await db.get("load_frames")).split("|") if x] or ["▫️"]
    cover = res.get("cover") if res["kind"] == "album" else None
    ok_n, fail_n, last_err = 0, 0, "failed"
    try:
        for i, tk in enumerate(tracks, 1):
            if ev.is_set():
                break
            label = f"{tk.get('artists') or ''} - {tk['title']}".strip(" -")
            txt = tpl.replace("{i}", str(i)).replace("{n}", str(n)).replace("{title}", H.escape(label))
            txt = txt.replace("{anim}", frames[i % len(frames)]).replace("{sec}", "0")
            try:
                await bot.edit_message_text(strip_anim_tags(txt), chat_id=chat_id, message_id=status.message_id,
                                            reply_markup=cancel_kb)
            except Exception:
                pass
            ckey = f"sp:{tk['id']}" if tk.get("id") else None
            if ckey and await cache_send(bot, ctx, ckey):
                ok_n += 1
                continue
            tw = tempfile.mkdtemp(dir=work)
            try:
                async with DIRECT_SEM:
                    r = await directdl.spotify_track(tk, tw, max_bytes, cover)
                item = item_of(r)
                await relay_big([item])
                rows = await ad_rows("media")
                sent = await deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", lang), "")
                if ckey:
                    await cache_put(ckey, sent, r["title"], r["duration"], 0, 0, r["size"])
                ok_n += 1
            except directdl.DirectError as e:
                fail_n, last_err = fail_n + 1, e.code
                log.warning("spotify track failed (%s): %s %s", label, e.code, e.detail)
                if e.code == "login":  # سایت سرور رو بلاک کرده؛ ادامه دادن فایده نداره
                    break
            except (TelegramBadRequest, TelegramForbiddenError):
                raise
            finally:
                shutil.rmtree(tw, ignore_errors=True)
            await asyncio.sleep(T.val("t_sp_gap"))
    finally:
        CANCELS.pop(token, None)
    if ev.is_set() and ok_n == 0:
        await safe_delete(bot, chat_id, status.message_id)
        return "cancel", ""
    if ok_n == 0:
        return "fail", last_err
    await safe_delete(bot, chat_id, status.message_id)
    if n > 1 or fail_n:
        done = (await tr("msg_sp_done", lang)).replace("{ok}", str(ok_n)).replace("{n}", str(n)).replace("{fail}", str(fail_n))
        try:
            await bot.send_message(chat_id, done, reply_parameters=rp_of(ctx["reply_id"]), message_thread_id=ctx["thread"])
        except Exception:
            pass
    await bookkeep(bot, ctx)
    return "ok", ""


def strip_anim_tags(t: str) -> str:
    return t.replace("{animationtext}", "").replace("{/animationtext}", "")


DQ_MAX = 8  # حداکثر دکمه‌ی کیفیت ویدیو (بعلاوه‌ی دکمه‌ی صدا)


async def wants_quality_menu(url: str) -> bool:
    """منوی کیفیت فقط برای سایت‌هایی که معمولاً چند کیفیت دارن (سایت‌های تک‌کیفیت مثل اینستاگرام/تیک‌تاک رد میشن)."""
    if not await db.gb("direct_q_on") or is_spotify(url):
        return False
    host = host_of(url)
    skip = [d.strip().lower() for d in (await db.get("direct_q_skip")).split(",") if d.strip()]
    return not any(host == d or host.endswith("." + d) for d in skip)


async def direct_options(url: str, max_h: int, max_bytes: int) -> list:
    """کیفیت‌های قابل‌ارائه برای این لینک (زیر سقف ارتفاع/حجم پنل). خطا/نامشخص = [] (دانلود عادی با سقف پنل)."""
    try:
        info = await directdl.probe(url)
    except directdl.DirectError as e:
        log.info("direct probe skipped (%s): %s %s", url, e.code, e.detail)
        return []
    except Exception:
        log.exception("direct probe failed")
        return []
    opts = [o for o in info["options"] if o["h"] <= max_h and not (o["size"] and o["size"] > max_bytes)]
    return opts[-DQ_MAX:]


async def present_direct_choice(bot: Bot, ctx: dict, url: str, opts: list):
    lang = ctx.get("lang", "fa")
    full = opts + [{"audio": True}]
    token = pending_put(dict(kind="direct", ctx=dict(ctx), url=url, opts=full, mid=None))
    rows = await direct_choice_rows(token, full, t("direct_q_audio", lang)) + await ad_rows("choice")
    kw = dict(reply_markup=kb(rows), reply_parameters=rp_of(ctx["reply_id"]), message_thread_id=ctx["thread"])
    try:
        msg = await bot.send_message(ctx["chat_id"], t("direct_q_hint", lang), **kw)
    except Exception:
        PENDING.pop(token, None)
        raise
    PENDING[token]["mid"] = msg.message_id


async def run_direct(bot: Bot, ctx: dict, url: str, status, work: str, box: dict, audio=None, height=None, fmt=None,
                     ask=False):
    """دانلود مستقیم روی خود سرور. -> ("ok"|"fail"|"cancel"|"choice", کد خطا). روی ok پیام وضعیت پاک و مدیا فرستاده شده.
    ask=True: اگه لینک چند کیفیت داشته باشه دکمه‌های انتخاب کیفیت نشون داده میشه ("choice")؛ تک‌کیفیت = بدون سؤال."""
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    platform = ctx.get("platform") or host_of(url)
    try:
        if is_spotify(url):
            return await run_spotify(bot, ctx, url, status, work, box)
        url = await directdl.expand_short(url)  # pin.it و ... (اکسترکتور generic خاموشه)
        max_h = await db.gi("direct_max_h", 144, 2160)
        max_bytes = await db.gi("direct_max_mb", 10, 4000) * 1048576
        if audio is None:
            audio = await audio_domain(url)
        if ask and not audio and height is None and await wants_quality_menu(url):
            opts = await direct_options(url, max_h, max_bytes)
            if len(opts) > 1:  # چند کیفیت هست؛ از کاربر بپرس
                await stop_task(box.get("spin"))
                box["spin"] = None
                await present_direct_choice(bot, ctx, url, opts)
                await safe_delete(bot, chat_id, status.message_id)
                return "choice", ""
            if len(opts) == 1:  # فقط یه کیفیت: همون دقیق، بدون سؤال
                height, fmt = opts[0]["h"], opts[0].get("fmt")
        if height:
            max_h = max(144, min(int(height), max_h))
        ckey = f"d:{cache_key(url)}|{'a' if audio else 'v' + str(max_h)}"
        if await cache_send(bot, ctx, ckey):
            await stop_task(box.get("spin"))
            box["spin"] = None
            await safe_delete(bot, chat_id, status.message_id)
            await bookkeep(bot, ctx)
            return "ok", ""
        dwork = tempfile.mkdtemp(dir=work)
        try:
            if audio:  # (v21) آهنگ: فال‌بک کامل (کلاینت‌های یوتیوب ← همون آهنگ از ساندکلود/یوتیوب دیگه)
                import music as MU
                results = [await MU.fetch_audio_resilient(url, dwork, max_bytes, timeout=T.val("t_direct"))]
            else:
                async with DIRECT_SEM:
                    results = [await directdl.ydl_download(url, dwork, max_bytes, audio, max_h, fmt)]
        except directdl.DirectError as e:
            fallback = (directdl.twitter_media if is_twitter(url) else directdl.reddit_media if is_reddit(url)
                        else directdl.tiktok_media if directdl.is_tiktok(url) else None)
            if fallback is None or audio or e.code not in ("failed", "unsupported", "nofile", "login", "network"):
                raise
            try:  # توییت/پست ردیت فقط عکس/گیف/گالری داره یا yt-dlp نتونست؛ API عمومی (fxtwitter / JSON ردیت)
                async with DIRECT_SEM:
                    results = await fallback(url, dwork, max_bytes)
            except directdl.DirectError as e2:
                if e2.code == "toobig":
                    raise
                raise e  # خطای اصلی yt-dlp گویاتره
        grp = 1 if len(results) > 1 else None
        items = [item_of(r, grp) for r in results]
        await stop_task(box.get("spin"))
        box["spin"] = None
        if any(i.size > MAX_BYTES for i in items):
            await _edit_status(status, await tr("msg_relay", lang))
        await relay_big(items)
        rows = await ad_rows("media")
        sent = await deliver(bot, ctx, items, kb(rows) if rows else None, await tr("footer", lang), "")
        await safe_delete(bot, chat_id, status.message_id)
        if len(items) == 1 and results[0]["kind"] != "photo":
            r = results[0]
            await cache_put(ckey, sent, r["title"], r["duration"], r["width"], r["height"], r["size"])
        await bookkeep(bot, ctx)
        return "ok", ""
    except directdl.DirectError as e:
        log.warning("direct download failed (%s): %s %s", url, e.code, e.detail)
        if e.code not in BENIGN_ERRS and e.code != "network":
            # مشکلات زیرساختی (بلاک سرور/کتابخونه/ناشناخته) هشدار میگیرن؛ «حذف‌شده/خصوصی/حجم/...» نه.
            # بلاک (login) برای هر پلتفرم ساعتی یه بار (هر دقیقه اسپم نشه)
            await alert_owner(bot, f"⚠️ <b>دانلود مستقیم ناموفق</b> ({H.escape(str(platform))})\n🔗 {H.escape(url)}\n"
                                   f"<code>{H.escape((e.detail or e.code)[:300])}</code>{hint_for(e.code, e.detail)}",
                              key="direct:" + str(platform) + e.code, ttl=3600 if e.code == "login" else 60)
        return "fail", e.code


# ====================== پردازش لینک ======================
async def process(m: Message, url: str, domains):
    bot = m.bot
    ctx = mkctx(m)
    platform = platform_of(url, domains)
    ctx["platform"] = platform
    ctx["url"] = url
    ctx["lang"] = await ctx_lang(ctx["private"], ctx["chat_id"], ctx["uid"])
    lang = ctx["lang"]
    chain = await engine_chain(url)
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, counted, ok = None, True, False
    box = {"spin": None}
    try:
        status, box["spin"] = await start_loading(bot, ctx["chat_id"], ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="direct_load_text" if chain[0] == "direct" else "load_text", slow=True)
        userbot.relay_big = await db.gb("big_files")
        r, err, res = "fail", "failed", None
        for n, eng in enumerate(chain):
            if n > 0:  # موتور قبلی نشد؛ به کاربر بگو داریم از راه دیگه میریم
                await stop_task(box["spin"])
                box["spin"] = await spin_on(bot, status, ctx["private"], lang,
                                            "msg_fallback" if eng == "direct" else "load_text", slow=True)
            if eng == "direct":
                r, err = await run_direct(bot, ctx, url, status, work, box, ask=True)
                if r in ("ok", "cancel", "choice"):
                    break
                continue
            src = await resolve_src(eng)
            try:
                res = await userbot.fetch(url, src, work)
            except Exception as e:  # بات منبع در دسترس نیست/فلود/بلاک: به‌جای خطای کلی، میریم سراغ موتور بعدی (مستقیم)
                log.warning("source %s fetch crashed: %r", src, e)
                res = Result(note=f"{type(e).__name__}: {e}"[:300], status="error")
            await stop_task(box["spin"])
            box["spin"] = None
            r = await finish(bot, ctx, res, status, work, src, platform)
            if r in ("ok", "choice"):
                break
            err = res.fail or ("timeout" if res.status == "timeout" else "failed")
            if res.note:
                await alert_owner(bot, f"⚠️ <b>بات منبع نشد</b> ({H.escape(src)})\n🔗 {H.escape(url)}\n📨 گفت:\n"
                                       f"<code>{H.escape(res.note[:300])}</code>", key="fail:" + (platform or "") + src)
        await stop_task(box["spin"])
        box["spin"] = None
        ok = r == "ok"
        counted = r not in ("choice", "cancel")
        if r == "fail":
            is_audio = await audio_domain(url) or is_spotify(url)
            await final_fail(status, await (audio_err_text if is_audio else err_text)(err, lang), is_audio)
    except Exception as e:
        flood = isinstance(e, TelegramRetryAfter)
        if flood:
            log.warning("download %s: telegram flood on delivery: %s", url, e)
        else:
            log.exception("download failed")
        await stop_task(box["spin"])
        await alert_owner(bot, f"⚠️ <b>{'فلود تلگرام موقع ارسال' if flood else 'خطا در دانلود'}</b>\n🔗 {H.escape(url)}\n<code>{H.escape(repr(e)[:300])}</code>"
                               + ("\n💡 فایل دانلود شد ولی تلگرام ارسال رو محدود کرده؛ بات تو گروه شلوغ زیاد پیام می‌فرسته." if flood else ""),
                          key="flood" if flood else None, ttl=600 if flood else 60)
        if status:
            await fail_status(status, await tr("msg_flood" if flood else "msg_error", lang))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:  # دیگه مالک پیام نیست؛ اگه پاک/نهایی نشده بود، جاروی لودینگ پاکش می‌کنه (قبلاً برای همیشه می‌موند)
            release_live(ctx["chat_id"], status.message_id)
        if counted:
            await db.x("INSERT INTO dl(ts,user_id,platform,ok,chat_id) VALUES(?,?,?,?,?)",
                       int(time.time()), ctx["uid"], platform, 1 if ok else 0, ctx["chat_id"])


async def process_direct_pick(bot: Bot, ctx: dict, url: str, opt: dict):
    """بعد از زدن دکمه‌ی کیفیت مستقیم: همون کیفیت (یا mp3) دانلود و ارسال میشه."""
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, ok = None, False
    box = {"spin": None}
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  key="direct_load_text", slow=True)
        userbot.relay_big = await db.gb("big_files")
        if opt.get("audio"):
            r, err = await run_direct(bot, ctx, url, status, work, box, audio=True)
        else:
            r, err = await run_direct(bot, ctx, url, status, work, box, audio=False, height=opt.get("h"),
                                      fmt=opt.get("fmt"))
        await stop_task(box["spin"])
        box["spin"] = None
        ok = r == "ok"
        if r == "fail":
            is_audio = bool(opt.get("audio")) or await audio_domain(url) or is_spotify(url)
            await final_fail(status, await (audio_err_text if is_audio else err_text)(err, lang), is_audio)
    except Exception as e:
        log.exception("direct quality download failed")
        await stop_task(box["spin"])
        await alert_owner(bot, f"⚠️ <b>خطا در دانلود کیفیت مستقیم</b>\n🔗 {H.escape(url)}\n<code>{H.escape(repr(e)[:300])}</code>")
        if status:
            await fail_status(status, await tr("msg_error", lang))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)
        await db.x("INSERT INTO dl(ts,user_id,platform,ok,chat_id) VALUES(?,?,?,?,?)",
                   int(time.time()), ctx["uid"], ctx.get("platform") or host_of(url), 1 if ok else 0, chat_id)


@router.callback_query(F.data.startswith("dq:"))
async def cb_direct_quality(cb: CallbackQuery):
    """کاربر یکی از دکمه‌های کیفیت دانلود مستقیم رو زد."""
    try:
        _, token, idx = cb.data.split(":")
        idx = int(idx)
    except ValueError:
        return await cb.answer()
    if token == "preview":
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    pend = PENDING.get(token)
    ok_kind = bool(pend and pend.get("kind") == "direct")
    lang = pend["ctx"].get("lang", "fa") if ok_kind else await cb_lang_of(cb)
    if not ok_kind:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    ctx, uid = pend["ctx"], cb.from_user.id
    if await db.gb("q_owner_only") and uid != ctx["uid"] and ctx["uid"] != ANON_ADMIN and not is_owner(uid):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)
    if not is_owner(uid):
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if row and row[0]:
            return await cb.answer(strip_tags(await tr("msg_ban", lang)), show_alert=True)
        lim = await db.gi("daily_limit", 0, 100000)
        if lim:
            n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid,
                              int(time.time()) - 86400))[0]
            if n >= lim:
                return await cb.answer(strip_tags((await tr("msg_limit", lang)).replace("{n}", str(lim))),
                                       show_alert=True)
    if not (0 <= idx < len(pend["opts"])):
        return await cb.answer()
    if pend["busy"]:
        return await cb.answer(t("busy", lang))
    pend["busy"] = True
    await cb.answer("⏳")
    PENDING.pop(token, None)
    await safe_delete(cb.bot, ctx["chat_id"], pend["mid"])
    spawn(process_direct_pick(cb.bot, ctx, pend["url"], pend["opts"][idx]))


@router.callback_query(F.data.startswith("cx:"))
async def cb_cancel_dl(cb: CallbackQuery):
    """دکمه‌ی «لغو» تو دانلود پلی‌لیست اسپاتیفای."""
    got = CANCELS.get(cb.data[3:])
    if not got:
        return await cb.answer()
    ev, uid = got
    if cb.from_user.id != uid and uid != ANON_ADMIN and not is_owner(cb.from_user.id):
        return await cb.answer(strip_tags(await tr("msg_notyours", await cb_lang_of(cb))), show_alert=True)
    ev.set()
    await cb.answer("⛔️")


@router.callback_query(F.data.startswith("q:"))
async def cb_quality(cb: CallbackQuery):
    """کاربر یکی از دکمه‌های کیفیت/صدا رو زد."""
    try:
        _, token, idx = cb.data.split(":")
        idx = int(idx)
    except ValueError:
        return await cb.answer()
    if token == "preview":  # پیش‌نمایش پنل: دکمه‌ها فقط نمایشی‌ان
        return await cb.answer("👁 این فقط پیش‌نمایشه", show_alert=False)
    pend = PENDING.get(token)
    lang = pend["ctx"].get("lang", "fa") if pend else await cb_lang_of(cb)
    if not pend:
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    ctx = pend["ctx"]
    if (await db.gb("q_owner_only") and cb.from_user.id != ctx["uid"] and ctx["uid"] != ANON_ADMIN
            and not is_owner(cb.from_user.id)):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)
    uid = cb.from_user.id
    if not is_owner(uid):  # بن و سقف روزانه فقط موقع ارسال لینک چک میشد؛ با کلیک روی دکمه‌ها دور زده میشد
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if row and row[0]:
            return await cb.answer(strip_tags(await tr("msg_ban", lang)), show_alert=True)
        lim = await db.gi("daily_limit", 0, 100000)
        if lim:
            n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid,
                              int(time.time()) - 86400))[0]
            if n >= lim:
                return await cb.answer(strip_tags((await tr("msg_limit", lang)).replace("{n}", str(lim))),
                                       show_alert=True)
    choice = pend["choice"]
    if not (0 <= idx < len(choice.buttons)):
        return await cb.answer()
    if pend["busy"]:  # چک و ست‌کردن پشت‌سرهم و بدون await؛ وگرنه دو کلیک سریع دو دانلود میساخت
        return await cb.answer(t("busy", lang))
    pend["busy"] = True
    await cb.answer("⏳")
    bot, chat_id = cb.bot, ctx["chat_id"]
    label = choice.buttons[idx].label
    # دکمه‌ها موقتاً قفل میشن تا دوبار نخورن
    if choice.level > 0:  # منوی بعدی: همون منطق رنگ choice_rows
        if is_back_label(label):
            lock_color = await db.get("qc_back")
        elif await db.gb("qc_sub_inherit"):
            lock_color = choice.inherit or await db.get("qc_sub")
        else:
            lock_color = await db.get("qc_sub")
    else:
        lock_color = await db.get("qc_" + quality_key(label))
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=pend["mid"],
                                            reply_markup=kb([[btn(compose_button("{label}", clean_label(label), "", "⏳"), "noop",
                                                                  color=lock_color)]]))
    except Exception:
        pass
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, ok, result = None, False, None
    box = {"spin": None}
    try:
        status, box["spin"] = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                                  slow=True)
        userbot.relay_big = await db.gb("big_files")
        try:
            res = await userbot.click(pend["src"], choice, idx, work)
        except Exception as e:  # کلیک روی دکمه‌ی بات منبع خطا داد؛ فال‌بک مستقیم هنوز میتونه جواب بده
            log.warning("source click crashed: %r", e)
            res = Result(note=f"{type(e).__name__}: {e}"[:300], status="error")
        await stop_task(box["spin"])
        box["spin"] = None
        if res.choice:  # منوی بعدی (زبان صدا، Back و ...): رنگ و مسیر برگشت رو منتقل کن
            nc = res.choice
            if is_back_label(label):
                nc.level, nc.inherit, nc.chain = 0, "", []
            else:
                nc.level = choice.level + 1
                nc.inherit = choice.inherit if choice.level > 0 else await db.get("qc_" + quality_key(label))
                nc.chain = [choice.msg_id] + list(choice.chain)
        result = await finish(bot, ctx, res, status, work, pend["src"], ctx.get("platform"))
        ok = result == "ok"
        if result == "fail":
            err = res.fail or ("timeout" if res.status == "timeout" else "failed")
            url = ctx.get("url")
            if url and err in ("timeout", "failed", "error") and await db.gb("fallback_direct"):
                # بات منبع بعد از کلیک نتونست/دیر کرد؛ همون لینک و همون کیفیت رو خودمون مستقیم دانلود می‌کنیم
                qk = quality_key(label)
                box["spin"] = await spin_on(bot, status, ctx["private"], lang, "msg_fallback", slow=True)
                r2, err = await run_direct(bot, ctx, url, status, work, box, audio=True if qk == "audio" else None,
                                           height=int(qk) if qk.isdigit() else None)
                await stop_task(box["spin"])
                box["spin"] = None
                if r2 == "ok":
                    result, ok = "ok", True
            if result == "fail":
                await fail_status(status, await err_text(err, lang))
    except Exception as e:
        log.exception("quality download failed")
        await stop_task(box["spin"])
        await alert_owner(bot, f"⚠️ <b>خطا در دانلود کیفیت</b>\n<code>{H.escape(repr(e)[:300])}</code>")
        if status:
            await fail_status(status, await tr("msg_error", lang))
    finally:
        await stop_task(box["spin"])
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)
        if result != "choice":
            await db.x("INSERT INTO dl(ts,user_id,platform,ok,chat_id) VALUES(?,?,?,?,?)",
                       int(time.time()), ctx["uid"], ctx.get("platform") or "quality", 1 if ok else 0, ctx["chat_id"])
    # بعد از دانلود: پیام انتخاب پاک میشه (یا اگه تنظیم شده، دکمه‌ها برمی‌گردن)
    if result == "choice" or (ok and not await db.gb("q_keep")):
        await safe_delete(bot, chat_id, pend["mid"])
        PENDING.pop(token, None)
    else:
        pend["busy"] = False
        try:
            await bot.edit_message_reply_markup(
                chat_id=chat_id, message_id=pend["mid"],
                reply_markup=kb(await choice_rows(token, choice) + await ad_rows("choice")))
        except Exception:
            pass


# ====================== پاسخ خودکار ======================
AR_LAST: dict = {}


async def maybe_autoreply(m: Message, text: str, private: bool) -> bool:
    """اگه متن با یکی از کلمه‌های تنظیم‌شده بخونه، جواب (متن/گیف/استیکر/...) رو ریپلای می‌کنه."""
    if not db.ar or not await db.gb("autoreply_on"):
        return False
    t = norm_text(text)
    if not t:
        return False
    for r in db.ar:
        if (r["scope"] == "pv" and not private) or (r["scope"] == "grp" and private):
            continue
        if not match_words(t, r["words"], r["mode"]):
            continue
        key, now = (m.chat.id, r["id"]), time.time()
        if now - AR_LAST.get(key, 0) < await db.gi("ar_cooldown", 0, 3600):
            return True
        AR_LAST[key] = now
        prune(AR_LAST)
        spawn(send_autoreply(m.bot, r, m.chat.id, m.message_id, m.from_user, m.chat,
                             m.message_thread_id if m.is_topic_message else None, private))
        return True
    return False


JAGH_LAST: dict = {}


async def maybe_jagh(m: Message, text: str, private: bool) -> bool:
    """اگه یکی از کلمه‌های روشنِ «حالت جق» هرجای متن بود، انیمیشن رو ریپلای می‌کنه."""
    if not await db.gb("jagh_on"):
        return False
    scope = await db.get("jagh_scope")
    if (scope == "pv" and not private) or (scope == "grp" and private):
        return False
    t = norm_text(text)
    if not t:
        return False
    words = [w for w in (norm_text(x["w"]) for x in await jagh_triggers() if x["on"]) if w]
    if not words or not match_words(t, words, await db.get("jagh_mode") or "word"):
        return False
    if not private:
        crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
        if crow and not crow[0]:
            return False
    now = time.time()
    if now - JAGH_LAST.get(m.chat.id, 0) < await db.gi("jagh_cooldown", 0, 3600):
        return True
    JAGH_LAST[m.chat.id] = now
    prune(JAGH_LAST)
    spawn(send_jagh(m.bot, m.chat.id, m.message_id, m.message_thread_id if m.is_topic_message else None,
                    m.from_user, m.chat))
    return True


# ====================== بخش +۱۸ (دانلود مستقیم، بدون بات منبع) ======================
ADULT_SEM = asyncio.Semaphore(max(1, ADULT_CONCURRENCY))
ADULT_PEND: dict = {}  # uid -> (ctx, url, ts): لینکی که منتظر تأیید سنه


async def adult_domain_list() -> list:
    return [d.strip().lower() for d in (await db.get("adult_domains")).split(",") if d.strip()]


async def adult_welcome_text(lang: str) -> str:
    sites = "\n".join(f"• <code>{H.escape(d)}</code>" for d in await adult_domain_list()) or "—"
    return (await tr("adult_welcome", lang)).replace("{sites}", sites)


async def adult_age_ok(uid: int) -> bool:
    """تأییدِ ذخیره‌شده (برای ورود به بخش)."""
    if not await db.gb("adult_age_gate") or (is_owner(uid) and not await db.gb("adult_age_owner")):
        return True
    row = await db.one("SELECT adult_ok FROM users WHERE id=?", uid)
    return bool(row and row[0])


async def adult_age_needed(uid: int) -> bool:
    """موقع فرستادن لینک +۱۸: اگه «تأیید سن هر بار» روشن باشه، هر بار سؤال میشه."""
    if not await db.gb("adult_age_gate") or (is_owner(uid) and not await db.gb("adult_age_owner")):
        return False
    if await db.gb("adult_age_every"):
        return True
    return not await adult_age_ok(uid)


async def adult_age_kb(lang: str, uid: int, pre: str = "ad"):
    """دکمه‌های بله/خیر؛ آیدی درخواست‌دهنده تو callback هست تا فقط خودش بتونه بزنه (تو گروه).
    pre = «ad» (بعد از لینک / ورود به بخش) یا «ah» (دکمه‌ی راهنما)."""
    return kb([[btn(await tr("adult_yes_text", lang), f"{pre}:yes:{uid}", color=await db.get("adult_yes_color")),
                btn(await tr("adult_no_text", lang), f"{pre}:no:{uid}", color=await db.get("adult_no_color"))]])


async def ask_age(bot: Bot, chat_id, text_key: str, lang: str, uid: int, pre: str = "ad", reply_to=None, thread=None):
    """سؤال «۱۸ سال دارید؟» با متن قابل‌ویرایش؛ اگه جواب داده نشد بعد از t_age_prompt ثانیه پاک میشه."""
    txt = await tr(text_key, lang)
    kw = dict(reply_markup=await adult_age_kb(lang, uid, pre), reply_parameters=rp_of(reply_to), message_thread_id=thread)
    try:
        msg = await bot.send_message(chat_id, txt, **kw)
    except TelegramBadRequest as e:
        if "parse" not in str(e).lower() and "entit" not in str(e).lower():
            raise
        msg = await bot.send_message(chat_id, strip_tags(txt), parse_mode=None, **kw)
    schedule_delete(bot, chat_id, msg.message_id)
    return msg


async def open_adult_section(bot: Bot, chat_id, user, lang: str, private: bool):
    """ورود به بخش +۱۸: خاموش/فقط پیوی/تأیید سن/معرفی بخش."""
    if not await db.gb("adult_on"):
        return await bot.send_message(chat_id, await tr("adult_off_text", lang))
    if not private and not await db.gb("adult_groups"):
        return await bot.send_message(chat_id, await tr("adult_pv_text", lang))
    if not await adult_age_ok(user.id):  # ورود به بخش (دکمه / دستور /adult): متن جدای خودش، نه سؤال «محتوا دانلود بشه؟»
        return await ask_age(bot, chat_id, "adult_enter_age_text", lang, user.id)
    await bot.send_message(chat_id, await adult_welcome_text(lang))


@router.message(Command("adult"))
async def adult_cmd(m: Message):
    if not m.from_user:
        return
    lang = await ctx_lang(m.chat.type == ChatType.PRIVATE, m.chat.id, m.from_user.id)
    await open_adult_section(m.bot, m.chat.id, m.from_user, lang, m.chat.type == ChatType.PRIVATE)


@router.callback_query(F.data == "ad:open")
async def cb_adult_open(cb: CallbackQuery):
    lang = await cb_lang_of(cb)
    await cb.answer()
    await open_adult_section(cb.bot, cb.message.chat.id, cb.from_user, lang, cb.message.chat.type == ChatType.PRIVATE)


@router.callback_query(F.data.regexp(r"^ad:(yes|no)(:\d+)?$"))
async def cb_adult_age(cb: CallbackQuery):
    lang = await cb_lang_of(cb)
    chat_id, mid = cb.message.chat.id, cb.message.message_id
    parts = cb.data.split(":")
    owner_uid = int(parts[2]) if len(parts) > 2 else 0
    if owner_uid and owner_uid != ANON_ADMIN and owner_uid != cb.from_user.id and not is_owner(cb.from_user.id):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)  # دکمه‌ی دیگران
    if parts[1] == "no":
        await cb.answer(t("adult_denied", lang), show_alert=True)
        return await safe_delete(cb.bot, chat_id, mid)
    await db.add_user(cb.from_user)
    await db.x("UPDATE users SET adult_ok=1 WHERE id=?", cb.from_user.id)
    await cb.answer(t("adult_ok_msg", lang))
    await safe_delete(cb.bot, chat_id, mid)
    pend = ADULT_PEND.pop(cb.from_user.id, None)
    if not await db.gb("adult_on"):  # اونر وسط کار بخش رو خاموش کرده
        return await cb.bot.send_message(chat_id, await tr("adult_off_text", lang))
    if pend and time.time() - pend[2] < 900:  # لینکی که قبل از تأیید فرستاده بود، خودکار ادامه پیدا می‌کنه
        spawn(process_adult(cb.bot, pend[0], pend[1]))
    else:
        await cb.bot.send_message(chat_id, await adult_welcome_text(lang))


ADULT_Q_MAX = 8  # حداکثر تعداد دکمه‌ی کیفیت


async def adult_options(url: str, max_h: int, max_mb: int) -> list:
    """کیفیت‌های قابل‌ارائه (کمتر از سقف ارتفاع و حجم پنل). اگه نشد بخونیم، [] = دانلود مستقیم با سقف پنل."""
    try:
        opts = await adult.probe(url)
    except adult.AdultError as e:
        if e.code == "nolib":
            raise
        return []
    opts = [o for o in opts if o["h"] <= max_h and not (o["size"] and o["size"] > max_mb * 1048576)]
    return opts[-ADULT_Q_MAX:]


async def present_adult_choice(bot: Bot, ctx: dict, url: str, opts: list):
    lang = ctx.get("lang", "fa")
    token = pending_put(dict(kind="adult", ctx=dict(ctx), url=url, opts=opts, mid=None))
    rows = await adult_choice_rows(token, opts) + await ad_rows("choice")
    kw = dict(reply_markup=kb(rows), reply_parameters=rp_of(ctx["reply_id"]), message_thread_id=ctx["thread"])
    text = await tr("adult_q_hint", lang)
    try:
        try:
            msg = await bot.send_message(ctx["chat_id"], text, **kw)
        except TelegramBadRequest as e:
            if "parse" not in str(e).lower() and "entit" not in str(e).lower():
                raise
            msg = await bot.send_message(ctx["chat_id"], strip_tags(text), parse_mode=None, **kw)
    except Exception:
        PENDING.pop(token, None)
        raise
    PENDING[token]["mid"] = msg.message_id


async def adult_cached_send(bot: Bot, ctx: dict, url: str) -> bool:
    """لینکِ قبلاً دانلودشده: همون ویدیو با file_id مستقیم (بدون پرسیدن کیفیت و بدون دانلود دوباره) فرستاده میشه."""
    row = await db.one("SELECT file_id,kind,title,duration,width,height,size FROM adult_cache WHERE k=?", cache_key(url))
    if not row:
        return False
    item = Item(path="", kind=row[1] or "video", caption=H.escape(row[2] or ""), duration=row[3] or None,
                width=row[4] or None, height=row[5] or None, size=row[6] or 0, file_id=row[0])
    rows = await ad_rows("media")
    try:
        await deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", ctx["lang"]), "")
    except TelegramBadRequest as e:
        msg = str(e).lower()
        if not any(w in msg for w in ("file identifier", "wrong file", "file reference", "http url", "wrong remote")):
            raise  # خطای دیگه (مثلاً نبودن دسترسی تو گروه)؛ کش دست‌نخورده میمونه
        log.warning("adult cache entry invalid (%s); dropping", e)  # file_id دیگه معتبر نیست؛ از اول دانلود میشه
        await db.x("DELETE FROM adult_cache WHERE k=?", cache_key(url))
        return False
    return True


async def process_adult(bot: Bot, ctx: dict, url: str, height: int = None, fmt: str = None):
    """height=None: اول کش (لینک تکراری)، بعد اگه «انتخاب کیفیت +۱۸» روشن باشه کیفیت‌ها خونده میشن و دکمه نشون داده میشه؛
    height=عدد: دانلود همون کیفیت (بعد از زدن دکمه)؛ fmt = دقیقاً همون فرمتی که حجمش کنار دکمه بود."""
    lang, chat_id = ctx["lang"], ctx["chat_id"]
    work = tempfile.mkdtemp(dir=TMP_DIR)
    status, spin, ok, counted = None, None, False, True
    max_mb = await db.gi("adult_max_mb", 10, 4000)
    platform = ctx.get("platform")

    async def bookkeeping():
        uid = ctx["uid"]
        if uid != ANON_ADMIN:
            await db.x("UPDATE users SET downloads=downloads+1 WHERE id=?", uid)
        if not ctx["private"]:
            await db.x("UPDATE chats SET downloads=downloads+1 WHERE id=?", chat_id)
            if await db.gb("del_link"):
                await safe_delete(bot, chat_id, ctx["reply_id"])

    try:
        if height is None and await db.gb("adult_cache_on") and await adult_cached_send(bot, ctx, url):
            await bookkeeping()
            ok = True
            return
        status, spin = await start_loading(bot, chat_id, ctx["reply_id"], ctx["thread"], ctx["private"], lang,
                                           key="adult_load_text")
        max_h = await db.gi("adult_max_h", 144, 2160)
        if height is None and await db.gb("adult_q_pick"):
            opts = await adult_options(url, max_h, max_mb)
            if len(opts) > 1:  # فقط وقتی چند کیفیت هست دکمه نشون بده
                await stop_task(spin)
                await present_adult_choice(bot, ctx, url, opts)  # اگه ارسالش خطا بده، لودینگ با پیام خطا جایگزین میشه (قبلاً بی‌صدا می‌موند)
                await safe_delete(bot, chat_id, status.message_id)
                status, counted = None, False
                return
            if len(opts) == 1:  # فقط یه کیفیت هست: همون فرمت دقیق
                height, fmt = opts[0]["h"], opts[0].get("fmt")
        if height is not None:
            max_h = max(144, min(int(height), max_h))
        async with ADULT_SEM:
            res = await adult.download(url, work, max_h, max_mb * 1024 * 1024, fmt)
        await stop_task(spin)
        item = Item(path=res["path"], kind="video", caption=H.escape(res["title"]), width=res["width"] or None,
                    height=res["height"] or None, duration=res["duration"] or None, size=res["size"])
        if res["size"] > MAX_BYTES:  # بات نمی‌تونه آپلود کنه؛ یوزربات برای بات می‌فرسته
            await _edit_status(status, await tr("msg_relay", lang))
            got = None
            if await db.gb("adult_big"):
                got = await userbot.relay_file(res["path"], res["size"], res["duration"], res["width"], res["height"])
            if not got:
                raise adult.AdultError("toobig_tg")
            item.kind, item.file_id = got
        rows = await ad_rows("media")
        sent = await deliver(bot, ctx, [item], kb(rows) if rows else None, await tr("footer", lang), "")
        await safe_delete(bot, chat_id, status.message_id)
        if sent and await db.gb("adult_cache_on"):  # دفعه‌ی بعد که همین لینک اومد، مستقیم فرستاده بشه
            got = relay_extract(sent[0])
            if got:
                await db.x("INSERT OR REPLACE INTO adult_cache(k,file_id,kind,title,duration,width,height,size,ts) "
                           "VALUES(?,?,?,?,?,?,?,?,?)", cache_key(url), got[1], got[0], res["title"], res["duration"],
                           res["width"], res["height"], res["size"], int(time.time()))
        await bookkeeping()
        ok = True
    except adult.AdultError as e:
        await stop_task(spin)
        if e.code == "toobig":
            txt = (await tr("msg_toobig", lang)).replace("{mb}", str(max_mb))
        elif e.code == "toobig_tg":
            txt = (await tr("msg_toobig", lang)).replace("{mb}", str(MAX_BYTES // 1024 // 1024))
        elif e.code == "timeout":
            txt = await tr("msg_error", lang)
        else:
            txt = await err_text(e.code, lang)  # login/private/unavailable/upcoming/network/unsupported هر کدوم متن خودشون
        if e.code in ("nolib", "failed", "nofile", "login"):  # فقط خطاهای قابل‌اقدام برای اونر (نه «حذف‌شده/خصوصی»)
            await alert_owner(bot, f"⚠️ <b>دانلود +۱۸ ناموفق</b> ({H.escape(platform or '?')})\n🔗 {H.escape(url)}\n"
                                   f"<code>{H.escape((e.detail or e.code)[:300])}</code>" + hint_for(e.code, e.detail),
                              key="adult:" + (platform or e.code) + (":login" if e.code == "login" else ""))
        if status:
            await fail_status(status, txt)
    except Exception as e:
        log.exception("adult download failed")
        await stop_task(spin)
        await alert_owner(bot, f"⚠️ <b>خطا در دانلود +۱۸</b>\n🔗 {H.escape(url)}\n<code>{H.escape(repr(e)[:300])}</code>")
        if status:
            await fail_status(status, await tr("msg_error", lang))
    finally:
        await stop_task(spin)
        shutil.rmtree(work, ignore_errors=True)
        if status:
            release_live(chat_id, status.message_id)
        if counted:
            await db.x("INSERT INTO dl(ts,user_id,platform,ok,chat_id) VALUES(?,?,?,?,?)",
                       int(time.time()), ctx["uid"], platform, 1 if ok else 0, chat_id)


async def send_adult_help(bot: Bot, chat_id, lang: str):
    txt = await adult_help_html(lang)  # سایت‌ها تو نقل‌قول جمع‌شده؛ متن کامل از پنل قابل‌تغییره
    try:
        await bot.send_message(chat_id, txt)
    except TelegramBadRequest:
        await bot.send_message(chat_id, strip_tags(txt), parse_mode=None)


@router.callback_query(F.data == "ad:help")
async def cb_adult_help(cb: CallbackQuery):
    """دکمه‌ی «راهنمای دانلود +۱۸» تو پیوی (متن و رنگ از پنل). اول سؤال سنِ مخصوص راهنما: «۱۸ سال دارید و می‌خواهید راهنما رو ببینید؟»"""
    await cb.answer()
    lang, chat_id = await cb_lang_of(cb), cb.message.chat.id
    if not await db.gb("adult_on"):
        return await cb.bot.send_message(chat_id, await tr("adult_off_text", lang))
    if await db.gb("adult_help_age_gate") and await adult_age_needed(cb.from_user.id):
        return await ask_age(cb.bot, chat_id, "adult_help_age_text", lang, cb.from_user.id, "ah")
    await send_adult_help(cb.bot, chat_id, lang)


@router.callback_query(F.data.regexp(r"^ah:(yes|no)(:\d+)?$"))
async def cb_adult_help_age(cb: CallbackQuery):
    lang = await cb_lang_of(cb)
    chat_id, mid = cb.message.chat.id, cb.message.message_id
    parts = cb.data.split(":")
    owner_uid = int(parts[2]) if len(parts) > 2 else 0
    if owner_uid and owner_uid != ANON_ADMIN and owner_uid != cb.from_user.id and not is_owner(cb.from_user.id):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)
    if parts[1] == "no":
        await cb.answer(t("adult_denied", lang), show_alert=True)
        return await safe_delete(cb.bot, chat_id, mid)
    await db.add_user(cb.from_user)
    await db.x("UPDATE users SET adult_ok=1 WHERE id=?", cb.from_user.id)
    await cb.answer(t("adult_ok_msg", lang))
    await safe_delete(cb.bot, chat_id, mid)
    if not await db.gb("adult_on"):
        return await cb.bot.send_message(chat_id, await tr("adult_off_text", lang))
    await send_adult_help(cb.bot, chat_id, lang)


@router.callback_query(F.data.startswith("aq:"))
async def cb_adult_quality(cb: CallbackQuery):
    """کاربر یکی از دکمه‌های کیفیت +۱۸ رو زد."""
    try:
        _, token, idx = cb.data.split(":")
        idx = int(idx)
    except ValueError:
        return await cb.answer()
    if token == "preview":  # پیش‌نمایش پنل
        return await cb.answer("👁 این فقط پیش‌نمایشه")
    pend = PENDING.get(token)
    lang = pend["ctx"].get("lang", "fa") if pend and pend.get("kind") == "adult" else await cb_lang_of(cb)
    if not pend or pend.get("kind") != "adult":
        return await cb.answer(strip_tags(await tr("msg_expired", lang)), show_alert=True)
    ctx, uid = pend["ctx"], cb.from_user.id
    if await db.gb("q_owner_only") and uid != ctx["uid"] and ctx["uid"] != ANON_ADMIN and not is_owner(uid):
        return await cb.answer(strip_tags(await tr("msg_notyours", lang)), show_alert=True)
    if not await db.gb("adult_on"):
        return await cb.answer(strip_tags(await tr("adult_off_text", lang)), show_alert=True)
    if not is_owner(uid):  # بن و سقف روزانه (مثل دکمه‌های کیفیت عادی)
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if row and row[0]:
            return await cb.answer(strip_tags(await tr("msg_ban", lang)), show_alert=True)
        lim = await db.gi("daily_limit", 0, 100000)
        if lim:
            n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid,
                              int(time.time()) - 86400))[0]
            if n >= lim:
                return await cb.answer(strip_tags((await tr("msg_limit", lang)).replace("{n}", str(lim))),
                                       show_alert=True)
    if not (0 <= idx < len(pend["opts"])):
        return await cb.answer()
    if pend["busy"]:  # دو کلیک سریع، دو دانلود نسازه
        return await cb.answer(t("busy", lang))
    pend["busy"] = True
    await cb.answer("⏳")
    PENDING.pop(token, None)
    await safe_delete(cb.bot, ctx["chat_id"], pend["mid"])
    spawn(process_adult(cb.bot, ctx, pend["url"], pend["opts"][idx]["h"], pend["opts"][idx].get("fmt")))


# ====================== ثبت اعضای دیده‌شده تو گروه (برای «مشاهده‌ی گروه» تو پنل) ======================
SEEN_MEMBER: dict = {}


async def note_user(chat_id: int, u):
    """یه کاربر رو (حداکثر ساعتی یه بار) تو فهرست اعضای دیده‌شده‌ی اون گروه ثبت می‌کنه."""
    if not u or u.is_bot or u.id == ANON_ADMIN:
        return
    key, now = (chat_id, u.id), time.time()
    if now - SEEN_MEMBER.get(key, 0) < 3600:
        return
    SEEN_MEMBER[key] = now
    prune(SEEN_MEMBER, 3600, 20000)
    try:
        await db.x("INSERT INTO group_members(chat_id,user_id,name,username,ts) VALUES(?,?,?,?,?) "
                   "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name, username=excluded.username, ts=excluded.ts",
                   chat_id, u.id, u.full_name, u.username or "", int(now))
    except Exception:
        log.exception("note_member failed")


async def note_member(m: Message):
    """هر کسی که تو گروه پیام می‌فرسته (یا تازه جوین میشه) ثبت میشه تا اونر بتونه فهرست اعضا رو ببینه."""
    await note_user(m.chat.id, m.from_user)
    for u in m.new_chat_members or []:
        await note_user(m.chat.id, u)


# ====================== پیام‌های کاربر ======================
BAN_CACHE: dict = {}  # uid -> (زمان، بن؟)


async def is_banned_cached(uid: int) -> bool:
    now = time.time()
    hit = BAN_CACHE.get(uid)
    if hit and now - hit[0] < 60:
        return hit[1]
    row = await db.one("SELECT banned FROM users WHERE id=?", uid)
    val = bool(row and row[0])
    BAN_CACHE[uid] = (now, val)
    if len(BAN_CACHE) > 5000:
        for k in [k for k, v in BAN_CACHE.items() if now - v[0] > 300]:
            BAN_CACHE.pop(k, None)
    return val


@router.message(F.text | F.caption)
async def on_message(m: Message):
    if not m.from_user:
        return
    anon = m.from_user.id == ANON_ADMIN
    if m.from_user.is_bot and not anon:
        return
    text = m.text or m.caption or ""
    if text.startswith("/"):
        return
    private = m.chat.type == ChatType.PRIVATE
    if not private:
        await note_member(m)
    lang = await ctx_lang(private, m.chat.id, m.from_user.id)
    domains = [d for d in (await db.get("domains")).split(",") if d]
    all_urls = extract_urls(text, m.entities or m.caption_entities)
    adom = await adult_domain_list()
    adult_on = await db.gb("adult_on")
    aurls = [u for u in all_urls if platform_of(u, adom)][:1]
    urls = [u for u in all_urls if platform_of(u, domains) and not (adult_on and u in aurls)][:3]
    off_hit = bool(aurls) and not adult_on  # لینک +۱۸ ولی بخش خاموشه
    if off_hit:
        aurls = []
    # (v22) بازی/دوئل/جاغ/پاسخ خودکار قبلاً قبل از چک بن و «ربات خاموش» اجرا میشدن؛ کاربر بن‌شده هنوز بازی می‌کرد
    # (و گزارش بازی هم به اونرها می‌رفت) و با ربات خاموش هم بازی‌ها جواب می‌دادن. بن با کش ۶۰ ثانیه‌ای (کوئری سنگین نشه).
    blocked = (not anon and not is_owner(m.from_user.id)
               and (not await db.gb("enabled") or await is_banned_cached(m.from_user.id)))
    replied = (False if blocked else
               (await duel.maybe_duel(m, text, private) or await games.maybe_game(m, text, private)
                or await minigames.maybe_minigame(m, text, private)
                or await maybe_jagh(m, text, private)
                or await maybe_autoreply(m, text, private)))
    if not urls and not aurls:
        if private and not replied:
            import music  # آهنگ‌یاب: متن ساده تو پیوی = اسم آهنگ (اگه از پنل روشن باشه)
            if not off_hit and await music.maybe_pv_search(m, text):
                return
            await m.reply(await tr("adult_off_text" if off_hit else "msg_nolink", lang))
        return
    uid = m.from_user.id
    if not anon:
        await db.add_user(m.from_user)
        row = await db.one("SELECT banned FROM users WHERE id=?", uid)
        if row and row[0] and not is_owner(uid):
            if private:
                await m.reply(await tr("msg_ban", lang))
            return
    if not await db.gb("enabled") and not is_owner(uid) and not anon:
        if private:
            await m.reply(await tr("msg_off", lang))
        return
    if not private:
        await db.x("INSERT OR IGNORE INTO chats(id,title,type,added) VALUES(?,?,?,?)",
                   m.chat.id, m.chat.title or "", m.chat.type, int(time.time()))
        crow = await db.one("SELECT enabled FROM chats WHERE id=?", m.chat.id)
        if crow and not crow[0]:
            return
    thread = m.message_thread_id if m.is_topic_message else None
    if aurls and not private and not await db.gb("adult_groups"):  # بخش +۱۸ پیش‌فرض فقط پیوی
        await ephemeral(m.bot, m.chat.id, await tr("adult_pv_text", lang), m.message_id, thread)
        aurls = []
        if not urls:
            return
    if not is_owner(uid) and not anon:
        missing = await check_join(m.bot, uid)
        if missing:
            return await m.reply(await tr("msg_join", lang), reply_markup=kb(await join_rows(missing, lang)))
        cd = await db.gi("cooldown", 0, 3600)
        wait = LAST_REQ.get(uid, 0) + cd - time.time()
        if wait > 0:
            txt = (await tr("msg_wait", lang)).replace("{sec}", str(int(wait) + 1))
            if private:
                await m.reply(txt)
            else:  # تو گروه هم جواب بده ولی بعد چند ثانیه پاکش کن
                await ephemeral(m.bot, m.chat.id, txt, m.message_id, thread)
            return
        lim = await db.gi("daily_limit", 0, 100000)
        if lim:
            n = (await db.one("SELECT COUNT(*) FROM dl WHERE user_id=? AND ok=1 AND ts>?", uid, int(time.time()) - 86400))[0]
            if n >= lim:
                return await m.reply((await tr("msg_limit", lang)).replace("{n}", str(lim)))
        LAST_REQ[uid] = time.time()
        prune(LAST_REQ)
    report = not anon and not is_owner(uid) and await db.gb("notify_dl")  # (v22) گروه‌ها هم مثل پیوی گزارش میشن
    for u in urls:
        if report:
            spawn(notify_owners(m.bot, download_report(m.from_user, u, platform_of(u, domains), chat=m.chat, msg_id=m.message_id)))
        spawn(process(m, u, domains))
    for u in aurls:
        if report:
            spawn(notify_owners(m.bot, download_report(m.from_user, u, platform_of(u, adom), adult=True, chat=m.chat, msg_id=m.message_id)))
        ctx = mkctx(m)
        ctx["lang"], ctx["platform"] = lang, platform_of(u, adom)
        if await adult_age_needed(uid):  # اول تأیید سن؛ بعد از تأیید همین لینک خودکار دانلود میشه
            ADULT_PEND[uid] = (ctx, u, time.time())
            if len(ADULT_PEND) > 500:
                for k in [k for k, v in ADULT_PEND.items() if time.time() - v[2] > 900]:
                    ADULT_PEND.pop(k, None)
            await ask_age(m.bot, m.chat.id, "adult_age_text", lang, uid, "ad", m.message_id, thread)
            continue
        spawn(process_adult(m.bot, ctx, u))


@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def on_group_other(m: Message):
    """پیام‌های غیرمتنی (عکس، استیکر، ویس، جوین عضو جدید و ...): فقط برای فهرست اعضا ثبت میشن.
    کسی که از گروه رفته/اخراج شده از فهرست حذف میشه (وگرنه تا ابد تو «دیدن اعضا» می‌موند)."""
    left = m.left_chat_member
    if left:
        SEEN_MEMBER.pop((m.chat.id, left.id), None)
        try:
            await db.x("DELETE FROM group_members WHERE chat_id=? AND user_id=?", m.chat.id, left.id)
        except Exception:
            log.exception("remove left member failed")
        if m.from_user and m.from_user.id != left.id:  # اخراج‌کننده (ادمین) هنوز عضوه
            await note_user(m.chat.id, m.from_user)
        return
    await note_member(m)
