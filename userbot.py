import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import List, Optional

from telethon import TelegramClient
from telethon.errors import BotResponseTimeoutError
from telethon.extensions import html as tl_html
from telethon.sessions import StringSession

import timing as T
from config import API_HASH, API_ID, MAX_BYTES, SESSION_STRING, SRC_ERROR_WORDS, SRC_PROGRESS_WORDS

log = logging.getLogger("userbot")
ERR_RE = re.compile(SRC_ERROR_WORDS, re.I)
PROG_RE = re.compile(SRC_PROGRESS_WORDS, re.I)


@dataclass
class Item:
    path: str
    kind: str
    caption: str = ""
    group: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    duration: Optional[int] = None
    title: Optional[str] = None
    performer: Optional[str] = None
    thumb: Optional[str] = None
    msg_id: int = 0
    size: int = 0
    relay_msg: object = None      # فایل حجیم: پیام اصلی تو بات منبع (دانلود نمیشه، منتقل میشه)
    file_id: Optional[str] = None  # file_id سمت بات بعد از انتقال


@dataclass
class Btn:
    idx: int
    label: str
    data: bytes
    row: int
    col: int


@dataclass
class Choice:
    """پیام دکمه‌دار بات منبع (مثلاً انتخاب کیفیت یوتیوب)."""
    src: str
    msg_id: int
    title: str                      # کپشن/متن پیام (HTML)
    thumb: Optional[str]            # عکس پیش‌نمایش
    buttons: List[Btn]
    rows: List[List[int]]           # چیدمان: هر ردیف = لیستی از ایندکس دکمه‌ها
    level: int = 0                  # 0 = منوی کیفیت؛ >0 = منوهای بعدی (زبان صدا، Back و ...)
    inherit: str = ""               # رنگ دکمه‌ی کیفیتی که کاربر زده (برای دکمه‌های منوی بعدی)
    chain: List[int] = field(default_factory=list)  # پیام‌های منوهای قبلی تو بات منبع (برای تشخیص Back)


@dataclass
class Result:
    items: List[Item] = field(default_factory=list)
    choice: Optional[Choice] = None
    note: str = ""                  # آخرین متن/پاسخ بات منبع (برای دیباگ و پیام خطا)
    status: str = "ok"              # ok | timeout (بات منبع جواب نداد/دیر کرد) | error (بات منبع خطا داد) | empty (چیزی نفرستاد)
    fail: str = ""                  # علت شکست بعد از تحویل: toobig | error | "" (handlers.finish پر میکنه)


# ---------------------- تشخیص نوع پیام ----------------------
def has_data_buttons(m) -> bool:
    try:
        rows = m.buttons or []
    except Exception:
        return False
    return any(getattr(b, "data", None) for r in rows for b in r)


def data_sig(m) -> tuple:
    """امضای دکمه‌های callback یه پیام؛ اگه بات منبع پیام رو ادیت کنه و منو عوض بشه، امضا فرق می‌کنه."""
    try:
        return tuple(b.data for r in (m.buttons or []) for b in r if getattr(b, "data", None))
    except Exception:
        return ()


def is_doc_media(m) -> bool:
    """ویدیو/آهنگ/فایل (هر چیزی که document باشه، نه عکس)."""
    return bool(m.document) and not m.sticker


def classify(msgs):
    """پیام‌های ورودی رو به (مدیا، پیام‌های انتخاب) تقسیم می‌کنه."""
    media, choices = [], []
    for m in msgs:
        if m.out:
            continue
        if has_data_buttons(m) and not is_doc_media(m):
            choices.append(m)
        elif (m.photo or m.document) and not m.sticker:
            media.append(m)
    return media, choices


def _kind(m) -> str:
    if m.photo:
        return "photo"
    if m.video_note:
        return "video_note"
    if m.voice:
        return "voice"
    if m.gif:
        return "animation"
    if m.video:
        return "video"
    if m.audio:
        return "audio"
    mime = (getattr(m.file, "mime_type", "") or "") if m.file else ""
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "document"


class Userbot:
    def __init__(self):
        self.client = TelegramClient(
            StringSession(SESSION_STRING), API_ID, API_HASH,
            receive_updates=False, flood_sleep_threshold=120,
        )
        self.locks = {}                # هر بات منبع قفل خودش رو داره؛ کندیِ یکی بقیه رو معطل نکنه
        self.started = set()
        self.me = None
        self.last_note = ""
        self.relay_big = True          # فایل‌های بالای MAX_BYTES از طریق انتقال به بات فرستاده بشن
        self.bot_username = None       # یوزرنیم بات خودمون (برای انتقال فایل حجیم)
        self.waiters = {}              # size -> [future]
        self.relay_ts = 0.0            # آخرین باری که یه فایل برای انتقال به بات فرستاده شد (برای تشخیص پیام‌های انتقال دیررسیده)
        self.relay_lock = asyncio.Lock()  # هر بار فقط یه انتقال؛ وگرنه دو فایل هم‌حجم ممکنه file_id هم رو بگیرن

    async def start(self):
        await self.client.connect()
        if not await self.client.is_user_authorized():
            raise RuntimeError("SESSION_STRING نامعتبره؛ دوباره با gen_session.py بساز.")
        self.me = await self.client.get_me()
        log.info("Userbot logged in as %s", getattr(self.me, "username", None) or self.me.id)

    async def check_entity(self, username: str):
        return await self.client.get_entity(username)

    # ---------------------- ارسال لینک ----------------------
    def lock_of(self, src: str) -> asyncio.Lock:
        lk = self.locks.get(src)
        if lk is None:
            lk = self.locks[src] = asyncio.Lock()
        return lk

    async def fetch(self, url: str, src: str, workdir: str) -> Result:
        c = self.client
        async with self.lock_of(src):  # یک درخواست در لحظه به هر بات منبع تا جواب‌ها قاطی نشن
            if src not in self.started:
                try:
                    await c.send_message(src, "/start")
                    await asyncio.sleep(T.val("t_start_wait"))
                except Exception:
                    pass
                self.started.add(src)
            sent = await c.send_message(src, url)
            raw = await self._poll(src, sent.id, T.val("t_fetch"))
        return await self._materialize(raw, src, workdir)

    # ---------------------- زدن دکمه‌ی کیفیت ----------------------
    async def click(self, src: str, choice: Choice, idx: int, workdir: str) -> Result:
        c = self.client
        btn = choice.buttons[idx]
        async with self.lock_of(src):
            fresh = await c.get_messages(src, ids=choice.msg_id)
            if not fresh:
                return Result(note="پیام بات منبع پاک شده", status="error")
            target = None
            for row in fresh.buttons or []:
                for b in row:
                    if getattr(b, "data", None) == btn.data:
                        target = b
            if target is None:
                try:
                    target = fresh.buttons[btn.row][btn.col]
                except Exception:
                    target = None
            if target is None:
                return Result(note="دکمه تو بات منبع پیدا نشد", status="error")
            last = await c.get_messages(src, limit=1)
            after = last[0].id if last else choice.msg_id
            # امضای فعلی منوی فعلی و منوهای قبلی؛ اگه بات منبع یکیشون رو ادیت کنه (مثلاً Back) تشخیص میدیم
            watch = {choice.msg_id: data_sig(fresh)}
            for pid in choice.chain:
                try:
                    pm = await c.get_messages(src, ids=pid)
                    if pm:
                        watch[pid] = data_sig(pm)
                except Exception:
                    pass
            timeout, ans_note = T.val("t_click"), ""
            try:
                ans = await target.click()
                if ans is not None and getattr(ans, "message", None):
                    ans_note = ans.message
                    if getattr(ans, "alert", False):
                        timeout = 15  # بات منبع با هشدار جواب داده؛ احتمالاً خطاست
            except BotResponseTimeoutError:
                pass  # بات منبع جواب کال‌بک نداد ولی ممکنه کارشو بکنه
            except Exception as e:
                log.warning("click failed: %s", e)
                return Result(note=str(e), status="error")
            raw = await self._poll(src, after, timeout, watch=watch)
        res = await self._materialize(raw, src, workdir)
        if not res.items and not res.choice and ans_note:
            res.note = ans_note
        return res

    # ---------------------- انتظار برای جواب ----------------------
    async def _poll(self, src, after_id, timeout, watch: Optional[dict] = None):
        """برمی‌گردونه: (پیام‌های مدیا, پیام انتخاب یا None, یادداشت, وضعیت).

        صبر هوشمند: `timeout` یعنی «چند ثانیه سکوتِ بات منبع». هر فعالیتی (پیام/ادیت جدید، تغییر حجم فایل)
        ساعت سکوت رو از نو شروع می‌کنه. اگه بات منبع متنی مثل «در حال دانلود…» بفرسته، تا سقف FETCH_MAX صبر می‌کنیم.
        اگه متن خطا بفرسته (مثلاً «not found»)، به‌جای معطل‌شدن تا آخر زود برمی‌گردیم تا فال‌بک شروع بشه.
        """
        c = self.client
        t0 = time.time()
        # همه‌ی زمان‌ها از پنل قابل‌تغییرن؛ یک‌بار برای هر درخواست خونده میشن
        fetch_max, poll, stable = T.val("t_fetch_max"), T.val("t_poll"), T.val("t_stable")
        poll_slow, slow_after = T.val("t_poll_slow"), T.val("t_poll_slow_after")
        choice_wait, choice_stable, err_grace = T.val("t_choice"), T.val("t_choice_stable"), T.val("t_err_grace")
        hard = t0 + max(fetch_max, timeout)
        end = t0 + timeout
        busy = False
        m_sig, m_since = None, 0.0
        c_sig, c_since, c_first = None, 0.0, 0.0
        note = ""
        seen_txt, err_at = set(), 0.0
        while True:
            now = time.time()
            if now >= (hard if busy else min(end, hard)):
                break
            # بعد از ۲۰ ثانیه کمتر چک کن؛ هم فلود تلگرام کمتر میشه هم یوتیوب‌های طولانی تعداد درخواست نمیسازن
            await asyncio.sleep(poll if now - t0 < slow_after else max(poll, poll_slow))
            msgs = list(await c.get_messages(src, min_id=after_id, limit=30))
            edited = []
            for wid, wsig in (watch or {}).items():
                # بعضی بات‌ها همون پیام دکمه‌دار رو به ویدیو ادیت می‌کنن، یا به منوی دیگه‌ای (زبان صدا / Back)
                try:
                    w = await c.get_messages(src, ids=wid)
                except Exception:
                    continue
                if not w or w.out:
                    continue
                if is_doc_media(w) and not has_data_buttons(w):
                    msgs.append(w)
                elif has_data_buttons(w) and not is_doc_media(w) and data_sig(w) != wsig:
                    edited.append(w)
            seen, uniq = set(), []
            for m in sorted(msgs, key=lambda x: x.id):
                if m.id not in seen:
                    seen.add(m.id)
                    uniq.append(m)
            now = time.time()
            for m in uniq:
                if not m.out and m.message:
                    note = m.message
                # پیام متنیِ ساده (بدون مدیا و دکمه) = وضعیت/خطای بات منبع
                if m.out or not m.message or m.photo or m.document or has_data_buttons(m):
                    continue
                key = (m.id, m.message)
                if key in seen_txt:
                    continue
                seen_txt.add(key)
                end = max(end, now + timeout)          # فعالیت جدید: ساعت سکوت از نو
                if ERR_RE.search(m.message) and not PROG_RE.search(m.message):
                    err_at = err_at or now
                elif PROG_RE.search(m.message):
                    busy, err_at = True, 0.0           # داره کار می‌کنه؛ تا سقف FETCH_MAX صبر کن
            media, choices = classify(uniq)
            ids = {m.id for m in choices}
            choices = [w for w in edited if w.id not in ids] + choices  # پیام جدید از ادیت مهم‌تره

            if choices and not any(m.document for m in media):
                ch = choices[-1]
                sig = (ch.id, tuple(getattr(b, "text", "") for r in (ch.buttons or []) for b in r))
                if sig != c_sig:
                    c_sig, c_since = sig, now
                    c_first = c_first or now
                if now - c_since >= choice_stable or now - c_first >= choice_wait:
                    self.last_note = note
                    return [], ch, note, "ok"
                continue

            if media:
                sig = tuple((m.id, m.file.size if m.file else 0) for m in media)
                multi = len(media) > 1 or any(m.grouped_id for m in media)
                need = stable if multi else max(1, stable - 2)
                if sig != m_sig:
                    m_sig, m_since = sig, now
                    end = max(end, now + timeout)
                elif now - m_since >= need:
                    return media, None, note, "ok"
                continue

            if err_at and now - err_at >= err_grace:  # متن خطا اومد و چیزی بعدش نیومد
                self.last_note = note
                log.warning("source %s answered with an error: %s", src, note[:200])
                return [], None, note, "error"
        self.last_note = note
        log.warning("source %s: timed out (busy=%s); last text: %s", src, busy, note[:200])
        return [], None, note, "timeout"

    # ---------------------- دانلود فایل‌ها (خارج از قفل) ----------------------
    async def _materialize(self, raw, src, workdir) -> Result:
        media, ch, note, status = raw
        if ch is not None:
            return Result(choice=await self._make_choice(ch, src, workdir), note=note)
        items = []
        for m in media:
            kind = _kind(m)
            f = m.file
            size = int(getattr(f, "size", 0) or 0)
            if size > MAX_BYTES and kind != "photo":
                # حجیم‌تر از سقف آپلود بات: دانلود نمی‌کنیم؛ یا منتقل میشه یا پیام «حجیمه» میاد
                items.append(Item(
                    path="", kind=kind, caption=tl_html.unparse(m.message or "", m.entities or []),
                    group=m.grouped_id, width=getattr(f, "width", None), height=getattr(f, "height", None),
                    duration=int(f.duration) if getattr(f, "duration", None) else None,
                    title=getattr(f, "title", None), performer=getattr(f, "performer", None),
                    msg_id=m.id, size=size, relay_msg=m if self.relay_big else None))
                continue
            try:
                path = await asyncio.wait_for(m.download_media(file=workdir + os.sep), T.val("t_dl_src"))
            except asyncio.TimeoutError:
                log.warning("download from source timed out (msg %s)", m.id)
                status = "timeout"
                continue
            if not path:
                continue
            thumb = None
            if kind in ("video", "audio", "animation", "document"):
                try:
                    thumb = await m.download_media(file=os.path.join(workdir, f"th_{m.id}.jpg"), thumb=-1)
                except Exception:
                    thumb = None
            items.append(Item(
                path=path, kind=kind,
                caption=tl_html.unparse(m.message or "", m.entities or []),
                group=m.grouped_id,
                width=getattr(f, "width", None), height=getattr(f, "height", None),
                duration=int(f.duration) if getattr(f, "duration", None) else None,
                title=getattr(f, "title", None), performer=getattr(f, "performer", None),
                thumb=thumb, msg_id=m.id, size=size,
            ))
        if items:
            status = "ok"
        elif status == "ok":
            status = "empty"
        return Result(items=items, note=note, status=status)

    # ---------------------- فایل‌های بالای ۵۰MB ----------------------
    # بات‌ها نمی‌تونن بیشتر از ۵۰MB آپلود کنن، ولی با file_id می‌تونن فایل هر حجمی رو بفرستن.
    # پس یوزربات فایل رو (بدون دانلود/آپلود) برای خود بات می‌فرسته، بات file_id میگیره و به کاربر میده.
    RELAY_GRACE = 900  # ثانیه: بعد از هر انتقال، مدیای اکانت یوزربات تو پیوی بات «انتقال» حساب میشه (حتی اگه دیر برسه)

    def is_relay_echo(self, m) -> bool:
        """پیامی که از خودِ اکانت یوزربات تو پیوی بات رسیده و به‌خاطر انتقال فایل حجیمه (نه درخواست کاربر).
        قبلاً فقط وقتی یه انتقال منتظر بود شناسایی میشد؛ پیام دیررسیده/تکراری به آهنگ‌یاب میرسید و ویدیو نمی‌رسید."""
        if not (self.me and m.from_user and m.from_user.id == self.me.id):
            return False
        return bool(any(self.waiters.values())) or (time.time() - self.relay_ts) < self.RELAY_GRACE

    async def relay_file(self, path: str, size: int, duration: int = 0, width: int = 0, height: int = 0):
        """فایل محلی حجیم (مثلاً دانلود +۱۸) رو یوزربات برای بات می‌فرسته؛ -> (نوع، file_id) یا None."""
        if not (path and self.bot_username):
            return None
        async with self.relay_lock:
            self.relay_ts = time.time()
            fut = asyncio.get_running_loop().create_future()
            self.waiters.setdefault(size, []).append(fut)
            try:
                kw = {}
                if width and height:
                    from telethon.tl.types import DocumentAttributeVideo
                    kw["attributes"] = [DocumentAttributeVideo(duration=int(duration or 0), w=int(width), h=int(height),
                                                               supports_streaming=True)]
                await self.client.send_file(self.bot_username, path, supports_streaming=True, **kw)
                return await asyncio.wait_for(fut, T.val("t_relay"))
            except Exception as e:
                log.warning("relay_file failed: %r", e)
                return None
            finally:
                lst = self.waiters.get(size, [])
                if fut in lst:
                    lst.remove(fut)
                if not lst:
                    self.waiters.pop(size, None)

    async def relay(self, item: Item) -> bool:
        if not (item.relay_msg and self.bot_username):
            return False
        async with self.relay_lock:
            self.relay_ts = time.time()
            fut = asyncio.get_running_loop().create_future()
            self.waiters.setdefault(item.size, []).append(fut)
            try:
                try:
                    await self.client.send_file(self.bot_username, item.relay_msg.media)
                except Exception as e:
                    log.warning("relay send_file failed (%s); trying forward", e)
                    await self.client.forward_messages(self.bot_username, item.relay_msg)
                kind, fid = await asyncio.wait_for(fut, T.val("t_relay"))
                item.kind, item.file_id = kind, fid
                return True
            except Exception as e:
                log.warning("relay failed: %r", e)
                return False
            finally:
                lst = self.waiters.get(item.size, [])
                if fut in lst:
                    lst.remove(fut)
                if not lst:
                    self.waiters.pop(item.size, None)

    def resolve_relay(self, kind: str, file_id: str, size: int) -> bool:
        """وقتی بات فایل منتقل‌شده رو دریافت کرد صدا زده میشه."""
        for fut in self.waiters.get(size, []):
            if not fut.done():
                fut.set_result((kind, file_id))
                return True
        return False

    async def _make_choice(self, m, src, workdir) -> Choice:
        flat, rows = [], []
        for r, row in enumerate(m.buttons or []):
            idxs = []
            for ci, b in enumerate(row):
                data = getattr(b, "data", None)
                if not data:
                    continue  # دکمه‌های لینکی رو نمی‌خوایم
                flat.append(Btn(len(flat), b.text or "", data, r, ci))
                idxs.append(len(flat) - 1)
            if idxs:
                rows.append(idxs)
        thumb = None
        if m.photo:
            try:
                thumb = await m.download_media(file=os.path.join(workdir, f"choice_{m.id}.jpg"))
            except Exception:
                thumb = None
        title = tl_html.unparse(m.message or "", m.entities or [])
        return Choice(src=src, msg_id=m.id, title=title, thumb=thumb, buttons=flat, rows=rows)


userbot = Userbot()
