import asyncio
import html as H
import logging
import os
import shutil
import signal

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

import directdl
import persist
import timing as T
from config import BOT_TOKEN, TMP_DIR
from db import db
from duel import router as duel_router
from handlers import router as user_router
from minigames import router as minigames_router
from mgpanel import router as mgpanel_router
from ckpanel import router as ckpanel_router
import gm
import gmguide
import gmpanel
import mg_quiz
from music import router as music_router
from panel import router as panel_router, scheduler_loop
from ui import FloodRetry, StopAnimMiddleware, alert_owner, cleanup_live, live_janitor, spawn
from userbot import userbot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def clean_tmp():
    """فایل‌های نیمه‌کاره‌ی اجرای قبلی (کرش/ری‌استارت) پاک میشن."""
    for name in os.listdir(TMP_DIR):
        shutil.rmtree(os.path.join(TMP_DIR, name), ignore_errors=True)


async def ytdlp_updater(bot):
    """yt-dlp رو موقع شروع و بعدش هر ۱۲ ساعت آپدیت می‌کنه (سایت‌ها مدام عوض میشن؛ نسخه‌ی قدیمی = ساندکلود/ردیت/یوتیوب خراب)."""
    while True:
        try:
            changed = await directdl.update_ytdlp()
            if changed:
                await alert_owner(bot, f"🔄 <b>yt-dlp آپدیت شد</b>\n<code>{H.escape(changed)}</code>", key="ytdlp-upd:" + changed)
        except Exception:
            logging.exception("yt-dlp updater failed")
        await asyncio.sleep(12 * 3600)


async def main():
    clean_tmp()
    if persist.needs_restore():  # دیسک موقت بعد از دیپلوی خالیه؛ دیتابیس رو از Saved Messages برگردون
        try:
            await userbot.start()
            if await persist.restore_latest():
                logging.warning("Database restored from Telegram backup.")
        except Exception:
            logging.exception("restore from Telegram backup failed; starting with a fresh database")
    await db.init()
    await mg_quiz.seed()  # چند سؤال نمونه‌ی کوییز (فقط بار اول)
    await userbot.start()
    session = AiohttpSession(timeout=T.val("t_upload"))  # آپلود فایل‌های بزرگ تایم‌اوت نخوره
    session.middleware(FloodRetry())                  # فلود تلگرام: صبر و ارسال دوباره
    bot = Bot(
        BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.callback_query.outer_middleware(StopAnimMiddleware())
    dp.message.outer_middleware(gm.GroupModMiddleware())                  # 🛡 مدیریت گروه: قفل‌ها/فیلتر/فلود قبل از همه‌ی هندلرها
    dp.edited_message.outer_middleware(gm.GroupModMiddleware(edited=True))  # ویرایش پیام برای دور زدن قفل‌ها
    dp.include_router(panel_router)  # پنل باید قبل از هندلر عمومی پیام‌ها بیاد
    dp.include_router(gmpanel.router)  # پنل 🛡 مدیریت گروه
    dp.include_router(duel_router)
    dp.include_router(ckpanel_router)    # صفحه‌ی 🍪 کوکی‌ها
    dp.include_router(mgpanel_router)    # پنل بانک سؤال کوییز و ریست بازی‌ها
    dp.include_router(minigames_router)  # بازی‌های جدید: دکمه‌ها، /top، پاسخ کوییز، لینک عمیق اونو
    dp.include_router(gmguide.router)  # دکمه‌های راهنمای مدیریت گروه/بازی‌ها
    dp.include_router(gm.router)     # 🛡 دستورهای ادمین گروه (سکوت/بن/اخطار/قفل/...) و دکمه‌ی کپچا
    dp.include_router(music_router)  # آهنگ‌یاب: قبل از هندلر عمومی پیام‌ها (دستور /search، اینلاین، شناسایی)
    dp.include_router(user_router)

    async def on_error(event):
        exc = getattr(event, "exception", None)
        logging.error("Unhandled error in update", exc_info=exc)
        await alert_owner(bot, f"⚠️ <b>خطای مدیریت‌نشده</b>\n<code>{H.escape(repr(exc)[:400])}</code>", key="unhandled:" + repr(exc)[:60])
        return True

    dp.errors.register(on_error)

    def _graceful_stop():
        """(v21) Railway/Docker موقع دیپلوی SIGTERM میفرسته؛ قبلاً پروسه همون لحظه می‌مرد و بکاپ آخر (گروه‌ها و
        کاربرای تازه) هیچ‌وقت گرفته نمیشد. حالا پولینگ تمیز بسته میشه و بلوک finally پایین بکاپ نهایی رو می‌گیره."""
        logging.warning("stop signal received; shutting down gracefully")

        async def _stop():
            try:
                await dp.stop_polling()
            except Exception:
                logging.exception("stop_polling failed")
        spawn(_stop())

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _graceful_stop)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    await bot.delete_webhook(drop_pending_updates=True)
    me = await bot.me()
    userbot.bot_username = "@" + me.username  # برای انتقال فایل‌های حجیم از یوزربات به بات
    try:
        await userbot.check_entity(userbot.bot_username)
    except Exception as e:
        logging.warning("userbot can't resolve our bot (%s); big-file relay may fail", e)
    logging.info("Bot @%s started | can_read_all_group_messages=%s", me.username,
                 getattr(me, "can_read_all_group_messages", None))
    spawn(ytdlp_updater(bot))   # آپدیت خودکار yt-dlp (بدون ری‌استارت)
    spawn(scheduler_loop(bot))  # پیام‌های همگانی زمان‌بندی‌شده
    spawn(persist.backup_loop())  # بکاپ خودکار دیتابیس تو Saved Messages (کاربران، گروه‌ها، کانال‌ها، تنظیمات)
    spawn(cleanup_live(bot))    # پیام‌های لودینگِ مانده از اجرای قبلی (ری‌استارت/کرش) پاک بشن
    spawn(gm.janitor(bot))      # 🛡 کپچاهای منقضی‌شده ← اخراج
    spawn(live_janitor(bot))    # و تو حین اجرا هم: لودینگ‌های جامانده (فلود/قطعی) هر ۳۰ ثانیه جارو میشن
    try:
        await dp.start_polling(bot, allowed_updates=["message", "edited_message", "callback_query", "my_chat_member", "inline_query", "poll_answer"])
    finally:  # قبل از بستن: آخرین تغییرات (مثلاً گروه‌ها/کاربرای جدید) هم تو بکاپ بیان؛ وگرنه با دیپلوی بعدی از دست میرن
        try:
            await asyncio.wait_for(persist.backup_now("shutdown"), 12)
        except Exception:
            logging.warning("final backup skipped")
        # خاموشی تمیز: اتصال یوزربات، سشن بات و دیتابیس بسته بشن (جلوگیری از قفل شدن SQLite / سشن معلق)
        for closer in (userbot.client.disconnect, bot.session.close, db.c.close):
            try:
                res = closer()
                if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                    await res
            except Exception:
                logging.exception("shutdown step failed")


if __name__ == "__main__":
    asyncio.run(main())
