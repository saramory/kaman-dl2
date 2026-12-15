"""ذخیره‌ی پایدار دیتابیس (کاربران، گروه‌ها، کانال‌ها، تنظیمات، آمار) بدون Volume.

مشکل: روی Railway (و هاست‌های مشابه) بدون Volume، پوشه‌ی دیتا با هر دیپلوی پاک میشه و ربات همه‌چیز رو فراموش می‌کنه.
راه‌حل: نسخه‌ی فشرده‌ی دیتابیس هر چند دقیقه (فقط اگه چیزی عوض شده باشه) و موقع خاموشی تو «Saved Messages» اکانت یوزربات
ذخیره میشه؛ اگه موقع استارت فایل دیتابیس نبود، آخرین نسخه از همونجا برمی‌گرده.
(راه بهتر و رسمی‌تر: Volume با Mount Path = /data؛ اگه Volume داری این بکاپ فقط یه نسخه‌ی اضافه‌ست.)
"""
import asyncio
import gzip
import logging
import os
import shutil
import sqlite3
import tempfile
import time

from config import BACKUP_CHAT, DB_PATH, TMP_DIR
from db import db
from userbot import userbot

log = logging.getLogger("persist")
PREFIX = "botdb-"
PREFIX_JSON = "botsettings-"
TAG = "#BOTDB"
STATE = {"last_ts": 0, "last_ok": None, "last_err": "", "last_size": 0, "changes": -1, "fresh_done": 0.0}
_lock = asyncio.Lock()


async def resolve_dest(raw: str):
    """مقصد بکاپ: «me» (Saved Messages) یا یه چت/کانال که یوزربات توشه (@یوزرنیم، لینک t.me یا آیدی عددی)."""
    raw = (raw or "").strip()
    if not raw or raw.lower() in ("me", "saved"):
        return "me"
    raw = raw.replace("https://t.me/", "").replace("http://t.me/", "").replace("t.me/", "")
    key = int(raw) if raw.lstrip("-").isdigit() else raw
    c = userbot.client
    try:
        return await c.get_entity(key)
    except Exception:
        await c.get_dialogs(limit=300)  # سشن رشته‌ای کش ندارد؛ با گرفتن دیالوگ‌ها چت‌های خصوصی هم شناخته میشن
        return await c.get_entity(key)


async def _dest(restore: bool = False):
    """مقصد فعلی؛ موقع ریستور (دیتابیس هنوز نیست) فقط از متغیر BACKUP_CHAT، وگرنه تنظیم پنل."""
    raw = BACKUP_CHAT if restore else ((await db.get("backup_tg_chat")) or BACKUP_CHAT)
    try:
        return await resolve_dest(raw)
    except Exception as e:
        log.warning("persist: backup chat %r unavailable (%s); using Saved Messages", raw, e)
        return "me"


def needs_restore() -> bool:
    """اولین استارت بعد از دیپلوی روی دیسک موقت: فایل دیتابیس نیست."""
    return not os.path.isfile(DB_PATH) or os.path.getsize(DB_PATH) < 4096


async def _find_latest():
    """آخرین پیام بکاپ تو مقصد (جدیدترین اول)."""
    c = userbot.client
    async for msg in c.iter_messages(await _dest(restore=True), limit=300):
        name = getattr(getattr(msg, "file", None), "name", "") or ""
        if name.startswith(PREFIX) and name.endswith(".gz"):
            return msg
    return None


async def restore_latest() -> bool:
    """قبل از db.init صدا زده میشه. True = دیتابیس برگشت."""
    try:
        msg = await _find_latest()
        if not msg:
            log.info("persist: no backup found in Saved Messages")
            return False
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        tmp_gz = os.path.join(TMP_DIR, "restore.sqlite.gz")
        await userbot.client.download_media(msg, file=tmp_gz)
        tmp_db = DB_PATH + ".restore"
        with gzip.open(tmp_gz, "rb") as fi, open(tmp_db, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        con = sqlite3.connect(tmp_db)  # قبل از جایگزینی مطمئن شو فایل سالمه
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            chats = con.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
        finally:
            con.close()
        if not ok:
            os.remove(tmp_db)
            log.error("persist: downloaded backup is corrupt")
            return False
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(DB_PATH + suffix)
            except OSError:
                pass
        os.replace(tmp_db, DB_PATH)
        os.remove(tmp_gz)
        log.warning("persist: database restored from Telegram backup (users=%s, chats=%s)", users, chats)
        return True
    except Exception:
        log.exception("persist: restore failed")
        return False


def _backup_sync(dst: str):
    """نسخه‌ی سازگار با API بکاپ خود SQLite از یه اتصال جدا (تو thread): اتصال اصلی بات (و پنل و دکمه‌ها) قفل نمیشه."""
    src = sqlite3.connect(DB_PATH, timeout=30)
    out = sqlite3.connect(dst)
    try:
        src.backup(out, pages=400, sleep=0.005)  # تکه‌تکه؛ بین هر تکه نوشتن‌های بات پیش میره
    finally:
        out.close()
        src.close()


def _gzip_sync(src: str, dst: str):
    with open(src, "rb") as fi, gzip.open(dst, "wb", compresslevel=6) as fo:
        shutil.copyfileobj(fi, fo)


async def _snapshot(dst: str):
    """نسخه‌ی سازگار از دیتابیس در حال استفاده (بدون قفل کردن بات).
    (v22) قبلاً `VACUUM INTO` رو روی اتصال اصلی اجرا می‌کرد؛ تا تموم‌شدنش همه‌ی کوئری‌های بات (حتی باز شدن پنل) تو صف می‌موندن."""
    await db.c.commit()
    try:
        await asyncio.to_thread(_backup_sync, dst)
        return
    except Exception as e:
        log.info("persist: online backup failed (%s); falling back to copy", e)
        try:
            os.remove(dst)
        except OSError:
            pass
    try:
        await db.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        pass
    await asyncio.to_thread(shutil.copyfile, DB_PATH, dst)


async def backup_now(reason: str = "auto", force: bool = False) -> bool:
    """بکاپ فشرده تو Saved Messages؛ اگه از بکاپ قبلی چیزی عوض نشده بود (و force نیست) کاری نمی‌کنه."""
    if not force and not await db.gb("backup_tg_on"):
        return False
    async with _lock:
        changes = db.c.total_changes
        if not force and changes == STATE["changes"]:
            return False
        work = tempfile.mkdtemp(dir=TMP_DIR)
        try:
            snap = os.path.join(work, "snap.sqlite")
            await _snapshot(snap)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            gz = os.path.join(work, f"{PREFIX}{stamp}.sqlite.gz")
            await asyncio.to_thread(_gzip_sync, snap, gz)  # فشرده‌سازی دیتابیس چند ثانیه CPU میگیره؛ نباید event loop رو قفل کنه
            users = (await db.one("SELECT COUNT(*) FROM users"))[0]
            chats = (await db.one("SELECT COUNT(*) FROM chats"))[0]
            cap = f"{TAG} {stamp} ({reason})\nusers={users} chats={chats}\nاین فایل رو پاک نکن؛ ربات بعد از هر دیپلوی دیتابیسش رو از همین می‌گیره."
            dest = await _dest()
            await userbot.client.send_file(dest, gz, caption=cap, force_document=True)
            try:  # کنارش نسخه‌ی خوانا/قابل‌بازیابی از پنل (تنظیمات، دکمه‌ها، پاسخ‌های خودکار، کانال‌های جوین اجباری)
                js = os.path.join(work, f"{PREFIX_JSON}{stamp}.json")
                with open(js, "w", encoding="utf-8") as f:
                    f.write(await db.dump())
                await userbot.client.send_file(dest, js, caption=f"{TAG}-SETTINGS {stamp}\nبازیابی: پنل ← سیستم ← بکاپ ← «📥 بازیابی از فایل»",
                                               force_document=True)
            except Exception:
                log.exception("persist: settings json backup failed")
            STATE.update(last_ts=int(time.time()), last_ok=True, last_err="", last_size=os.path.getsize(gz), changes=changes)
            await _prune()
            return True
        except Exception as e:
            STATE.update(last_ok=False, last_err=repr(e)[:200])
            log.exception("persist: backup failed")
            return False
        finally:
            shutil.rmtree(work, ignore_errors=True)


async def _prune():
    keep = await db.gi("backup_tg_keep", 1, 20)
    dest = await _dest()
    groups = {PREFIX: [], PREFIX_JSON: []}
    async for msg in userbot.client.iter_messages(dest, limit=400):
        name = getattr(getattr(msg, "file", None), "name", "") or ""
        for pre, lst in groups.items():
            if name.startswith(pre):
                lst.append(msg.id)
    for ids in groups.values():
        if len(ids) > keep:
            try:
                await userbot.client.delete_messages(dest, ids[keep:])
            except Exception as e:
                log.warning("persist: prune failed: %s", e)


async def backup_loop():
    """بکاپ دوره‌ای (هر «backup_tg_min» دقیقه، فقط اگه چیزی عوض شده) + (v21) بکاپ سریع ~۳۰ ثانیه بعد از اضافه‌شدن
    کاربر/گروه/کانال جدید؛ تا اگه ربات درست همون موقع دیپلوی/ری‌استارت شد، گروه تازه‌ای از دست نره."""
    await asyncio.sleep(90)  # بعد از استارت کمی صبر؛ فوراً بکاپ از دیتابیس تازه‌ریستورشده لازم نیست
    last_try = 0.0
    while True:
        try:
            now = time.time()
            interval = max(5, await db.gi("backup_tg_min", 5, 1440)) * 60
            fresh = bool(db.fresh and db.fresh > STATE["fresh_done"] and now - db.fresh >= 30 and now - last_try >= 120)
            if fresh or now - last_try >= interval:
                last_try = now
                if fresh:
                    STATE["fresh_done"] = db.fresh
                await backup_now("new-chat" if fresh else "auto")
        except Exception:
            log.exception("persist loop")
        await asyncio.sleep(20)


def status_line() -> str:
    if STATE["last_ok"] is None:
        return "⏳ هنوز بکاپی گرفته نشده (اولین بکاپ ~۲ دقیقه بعد از استارت)."
    when = time.strftime("%Y/%m/%d %H:%M", time.localtime(STATE["last_ts"])) if STATE["last_ts"] else "—"
    if STATE["last_ok"]:
        return f"✅ آخرین بکاپ: {when} ({STATE['last_size'] // 1024} KB)"
    return f"❌ آخرین تلاش خطا داد: {STATE['last_err']}"
