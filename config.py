import os


def _ids(v: str):
    return {int(x) for x in v.replace(" ", "").split(",") if x.lstrip("-").isdigit()}


BOT_TOKEN = os.environ["BOT_TOKEN"]
API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION_STRING = os.environ["SESSION_STRING"]
OWNER_IDS = _ids(os.getenv("OWNER_IDS", ""))
DEFAULT_SOURCE = os.getenv("DEFAULT_SOURCE_BOT", "@MegaSaverBot")

DATA_DIR = os.getenv("DATA_DIR") or ("/data" if os.path.isdir("/data") else "./data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "bot.db")
TMP_DIR = os.path.join(DATA_DIR, "tmp")
os.makedirs(TMP_DIR, exist_ok=True)


def _ensure_ffmpeg():
    """اگه ffmpeg روی سیستم نبود (مثلاً Railway با Railpack که nixpacks.toml رو نمی‌خونه)،
    باینری همراه پکیج imageio-ffmpeg رو به اسم ffmpeg تو PATH میذاره تا همه‌ی ماژول‌ها و yt-dlp پیداش کنن."""
    import shutil
    if shutil.which("ffmpeg"):
        return
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        d = os.path.join(DATA_DIR, "bin")
        os.makedirs(d, exist_ok=True)
        link = os.path.join(d, "ffmpeg")
        if os.path.lexists(link):
            os.remove(link)
        try:
            os.symlink(exe, link)
        except OSError:
            shutil.copy2(exe, link)
        os.chmod(link, 0o755)
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    except Exception as e:  # نصب نیست یا پلتفرم پشتیبانی نمیشه
        print(f"[config] ffmpeg fallback failed: {e!r}")


_ensure_ffmpeg()

# --- زمان‌بندی‌ها (همه با متغیر محیطی قابل تغییرن) ---
FETCH_TIMEOUT = int(os.getenv("FETCH_TIMEOUT", "90"))      # حداکثر انتظار برای جواب بات منبع بعد از ارسال لینک
CLICK_TIMEOUT = int(os.getenv("CLICK_TIMEOUT", "180"))     # حداکثر انتظار بعد از زدن دکمه‌ی کیفیت
STABLE_SECS = int(os.getenv("STABLE_SECS", "4"))           # چند ثانیه بدون تغییر = «همه‌ی فایل‌ها رسیدن»
POLL_SECS = float(os.getenv("POLL_SECS", "1.0"))           # هر چند ثانیه یه بار چک کنه
CHOICE_WAIT = int(os.getenv("CHOICE_WAIT", "8"))           # حداکثر صبر برای ثابت شدن متن دکمه‌های کیفیت
GROUP_MIN_INTERVAL = float(os.getenv("GROUP_MIN_INTERVAL", "0.3"))  # کمترین فاصله‌ی ادیت لودینگ تو گروه (ثانیه)؛ کمتر = روان‌تر ولی ریسک فلود
PENDING_TTL = int(os.getenv("PENDING_TTL", "3600"))        # عمر پیام انتخاب کیفیت (ثانیه)
MAX_BYTES = int(os.getenv("MAX_FILE_MB", "50")) * 1024 * 1024
UPLOAD_TIMEOUT = int(os.getenv("UPLOAD_TIMEOUT", "900"))   # تایم‌اوت آپلود فایل‌های بزرگ به تلگرام
RELAY_TIMEOUT = int(os.getenv("RELAY_TIMEOUT", "120"))     # حداکثر انتظار برای انتقال فایل حجیم از یوزربات به بات

# --- بخش +۱۸ (دانلود مستقیم با yt-dlp) ---
ADULT_TIMEOUT = int(os.getenv("ADULT_TIMEOUT", "900"))            # حداکثر زمان دانلود یه ویدیو (ثانیه)
ADULT_CONCURRENCY = int(os.getenv("ADULT_CONCURRENCY", "2"))       # چند دانلود +۱۸ همزمان

# --- صبر و ایمنی انتظار برای بات منبع ---
FETCH_MAX = int(os.getenv("FETCH_MAX", "600"))             # سقف مطلق صبر (ثانیه) وقتی بات منبع نشون میده داره کار می‌کنه (مثلاً یوتیوب سنگین)
DOWNLOAD_TIMEOUT = int(os.getenv("DOWNLOAD_TIMEOUT", "600"))  # سقف دانلود هر فایل از بات منبع به سرور ما
# کلمه‌هایی که تو پیام متنی بات منبع یعنی «خطا» / «در حال کار» (با | جدا کن؛ regex؛ بدون حساسیت به حروف)
SRC_ERROR_WORDS = os.getenv(
    "SRC_ERROR_WORDS",
    r"not found|unsupported|not supported|failed|error|can.?t|cannot|couldn.?t|invalid|private|unavailable|too large|"
    r"ناموفق|خطا|پشتیبانی نمی|نشد|پیدا نشد|не удалось|ошибка|не поддерж|недоступ")
SRC_PROGRESS_WORDS = os.getenv(
    "SRC_PROGRESS_WORDS",
    r"downloading|processing|please wait|wait|uploading|working|loading|⏳|⌛|"
    r"در حال|صبر|لطفا|لطفاً|منتظر|скачива|загруз|подожд|ожида|обработ")

# --- موتور دانلود مستقیم (yt-dlp روی خود سرور) ---
DIRECT_TIMEOUT = int(os.getenv("DIRECT_TIMEOUT", "900"))        # حداکثر زمان یک دانلود مستقیم (ثانیه)
DIRECT_CONCURRENCY = int(os.getenv("DIRECT_CONCURRENCY", "3"))  # چند دانلود مستقیم همزمان
YTDLP_PROXY = os.getenv("YTDLP_PROXY", "")                      # مثلاً http://user:pass@host:port (برای رد شدن از بلاک IP سرور)
COOKIES_FILE = os.getenv("COOKIES_FILE", "")                    # مسیر فایل کوکی Netscape (برای یوتیوب «Sign in to confirm...»، اینستاگرام و ...)
COOKIES_B64 = os.getenv("COOKIES_B64", "")                      # یا خود فایل کوکی به‌صورت base64 (برای Railway راحت‌تره)

# --- آهنگ‌یاب (music.py) ---
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")          # اختیاری: بدون این دو، جستجوی اسپاتیفای خاموشه (Deezer بدون کلید کار می‌کنه)
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "")  # از developer.spotify.com/dashboard (Client Credentials؛ لازم نیست لاگین کاربر باشه)
AUDD_TOKEN = os.getenv("AUDD_TOKEN", "")                        # اختیاری: موتور دوم شناسایی آهنگ (audd.io) اگه shazamio جواب نداد

# --- بکاپ دیتابیس (persist.py) ---
BACKUP_CHAT = os.getenv("BACKUP_CHAT", "")  # اختیاری: یوزرنیم/آیدی چت یا کانال خصوصی برای بکاپ (یوزربات باید عضوش باشه)؛ خالی = Saved Messages
