import html as H
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

# ساعت سرور (مثلاً Railway) UTC هست؛ برای گزارش‌ها و {date}/{time} به وقت ایران (یا TZ_NAME) نشون داده میشه
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Tehran"))
except Exception:  # tzdata نصب نیست
    TZ = timezone(timedelta(hours=3, minutes=30))


def now_local() -> datetime:
    return datetime.now(TZ)


# ====================== توکنایزر HTML (برای انیمیشن تایپ) ======================
# هر «حرف» = یک خوشه‌ی گرافیکی (ایموجی با ZWJ، پرچم، حرکات فارسی، نیم‌فاصله و ...) تا وسط ایموجی برش نخوره
_CLUSTER = (
    r"[\U0001F1E6-\U0001F1FF]{2}"
    r"|.[\ufe0f\u20e3\u0300-\u036f\u064b-\u065f\u200c\U0001f3fb-\U0001f3ff]*"
    r"(?:\u200d.[\ufe0f\u20e3\U0001f3fb-\U0001f3ff]*)*"
)
TOKEN_RE = re.compile(r"(\x01|\x02|<[^>]*>|&#?\w+;|" + _CLUSTER + r")", re.S)
TAGNAME = re.compile(r"</?\s*([\w-]+)")


def u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _w(t: str) -> int:
    """طول یک توکن به‌صورت UTF-16 (مثل شمارش تلگرام)؛ &amp; = یک کاراکتر."""
    if len(t) > 1 and t[0] == "&":
        t = H.unescape(t)
    return u16(t)


def tokenize(s: str):
    s = s.replace("{animationtext}", "\x01").replace("{/animationtext}", "\x02")
    toks, anim = [], False
    for t in TOKEN_RE.findall(s):
        if t == "\x01":
            anim = True
            continue
        if t == "\x02":
            anim = False
            continue
        kind = "tag" if (len(t) > 1 and t[0] == "<") else "char"
        toks.append((kind, t, anim))
    return toks


def _render(toks, upto, cursor="", units=False):
    """
    متن رو تا `upto` حرف (یا واحد UTF-16 اگه units=True) رندر می‌کنه و تگ‌های باز رو می‌بنده.
    نشانگر تایپ (cursor) قبل از بسته‌شدن تگ‌ها میاد تا مثلاً تو نقل‌قول بمونه.
    """
    out, stack, n = [], [], 0
    for kind, t, _ in toks:
        if kind == "tag":
            mm = TAGNAME.match(t)
            name = mm.group(1) if mm else None
            if t.startswith("</"):
                if name in stack:
                    while stack and stack.pop() != name:
                        pass
            elif name:
                stack.append(name)
            out.append(t)
        else:
            w = _w(t) if units else 1
            if n + w > upto:
                break
            out.append(t)
            n += w
    if cursor:
        out.append(cursor)
    return "".join(out) + "".join(f"</{x}>" for x in reversed(stack))


def build_frames(html_text: str, cursor: str = "▌", max_frames: int = 14):
    """لیست فریم‌ها؛ آخری متن کامل بدون نشانگره."""
    toks = tokenize(html_text)
    full = _render(toks, 10 ** 9)
    chars = [t for t in toks if t[0] == "char"]
    anim_pos = [i + 1 for i, t in enumerate(chars) if t[2]]
    if not anim_pos:
        return [full]
    step = max(1, -(-len(anim_pos) // max(1, max_frames)))
    cuts = anim_pos[::step]
    if cuts[-1] != anim_pos[-1]:
        cuts.append(anim_pos[-1])
    frames = [_render(toks, c, cursor) for c in cuts] + [full]
    out = []
    for f in frames:
        if not out or f != out[-1]:
            out.append(f)
    return out


def visible_len(html_text: str) -> int:
    return sum(_w(t) for k, t, _ in tokenize(html_text) if k == "char")


def cut_html(html_text: str, n: int) -> str:
    return _render(tokenize(html_text), n, units=True)


def strip_tags(s: str) -> str:
    return H.unescape(re.sub(r"<[^>]+>", "", s))


def strip_anim(s: str) -> str:
    return s.replace("{animationtext}", "").replace("{/animationtext}", "")


def balance_html(s: str) -> str:
    """تگ‌های بسته‌نشده رو می‌بنده و تگ‌های بسته‌ی اضافه رو حذف می‌کنه."""
    out, stack = [], []
    for kind, t, _ in tokenize(s):
        if kind == "tag":
            mm = TAGNAME.match(t)
            name = mm.group(1) if mm else None
            if t.startswith("</"):
                if name in stack:
                    while stack:
                        top = stack.pop()
                        out.append(f"</{top}>")
                        if top == name:
                            break
                continue
            if name:
                stack.append(name)
        out.append(t)
    return "".join(out) + "".join(f"</{x}>" for x in reversed(stack))


# ====================== جایگذاری متغیرها ======================
def fill(tpl: str, user=None, chat=None, botname: str = "", extra: dict = None) -> str:
    rep = {
        "{botname}": botname,
        "{date}": now_local().strftime("%Y/%m/%d"),
        "{time}": now_local().strftime("%H:%M"),
    }
    if user is not None:
        name = H.escape(user.full_name or "کاربر")
        rep.update({
            "{name}": name,
            "{id}": str(user.id),
            "{username}": f"@{user.username}" if user.username else "-",
            "{mention}": f'<a href="tg://user?id={user.id}">{name}</a>',
        })
    else:
        rep.update({"{name}": "", "{id}": "", "{username}": "", "{mention}": ""})
    rep["{group}"] = H.escape(chat.title or "") if chat is not None else ""
    if extra:
        rep.update(extra)
    # یک‌بار عبور: اگه اسم کاربر یا عنوان گروه خودش شبیه «{date}» یا «{id}» بود، دوباره جایگذاری نشه
    pat = re.compile("|".join(re.escape(k) for k in sorted(rep, key=len, reverse=True)))
    return pat.sub(lambda mt: str(rep[mt.group(0)]), tpl)


# ====================== لینک‌ها ======================
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)


# (v22) علامت‌های فارسی/عربی، گیومه، ایموجی و کاراکترهای نامرئی (ZWNJ، RLM، ...) که چسبیده به لینک نوشته میشن «جزو لینک» حساب نمیشدن؛
# مثلاً «https://youtu.be/abc؟» یا «https://youtu.be/abc😀» یا «…/status/123،بعدی» → لینک خراب و دانلود ناموفق (یا یه لینک دوبار پردازش).
_URL_CUT = re.compile("[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00a0،؛؟»«“”‘’…٬٫\u2600-\u27bf\ufe0f\U0001F000-\U0001FAFF]")


def clean_url(u: str) -> str:
    m = _URL_CUT.search(u or "")
    return (u[:m.start()] if m else (u or "")).strip()


def extract_urls(text: str, entities) -> list:
    urls = []
    for e in entities or []:
        if e.type == "url":
            urls.append(e.extract_from(text))
        elif e.type == "text_link" and e.url:
            urls.append(e.url)
    urls += URL_RE.findall(text or "")
    seen, out = set(), []
    for u in urls:
        u = clean_url(u).rstrip(".,،!?;:")
        while u.endswith(")") and u.count(")") > u.count("("):  # فقط پرانتز اضافه حذف بشه؛ لینک‌هایی مثل .../Song_(remix) سالم بمونن
            u = u[:-1].rstrip(".,،")
        if "://" not in u:
            u = "https://" + u
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def platform_of(url: str, domains):
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return None
    for d in domains:
        d = d.strip().lower()
        if d and (host == d or host.endswith("." + d)):
            return d
    return None


def cache_key(url: str) -> str:
    """کلید یکتای لینک برای کش دانلود: دامنه + مسیر + query (بدون #fragment و اسلش آخر)."""
    try:
        u = urlparse((url or "").strip())
    except Exception:
        return (url or "").strip().lower()
    host = (u.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{host}{u.path.rstrip('/')}" + (f"?{u.query}" if u.query else "")


def norm_url(s: str):
    """ورودی دکمه رو به لینک معتبر تبدیل می‌کنه؛ اگه معتبر نبود None."""
    s = (s or "").strip()
    if not s or " " in s:
        return None
    if s.startswith(("http://", "https://", "tg://")):
        return s
    if s.startswith("@"):
        return "https://t.me/" + s[1:]
    if s.startswith(("t.me/", "telegram.me/")):
        return "https://" + s
    if "." in s:
        return "https://" + s
    if re.fullmatch(r"\w{4,32}", s):
        return "https://t.me/" + s
    return None


# ====================== کپشن ======================
def clean_caption(cap_html: str, src_username: str) -> str:
    """خطوطی که اسم/لینک بات منبع توشونه حذف میشه؛ بقیه‌ی کپشن اصلی میمونه."""
    if not cap_html:
        return ""
    key = src_username.lstrip("@").lower()
    lines = [ln for ln in cap_html.split("\n") if not (key and key in ln.lower())]
    return balance_html("\n".join(lines).strip()).strip()


STYLE_ORDER = ["quote", "xquote", "spoiler", "b", "i", "u", "s", "mono"]
STYLE_TAGS = {
    "b": ("<b>", "</b>"),
    "i": ("<i>", "</i>"),
    "u": ("<u>", "</u>"),
    "s": ("<s>", "</s>"),
    "spoiler": ("<tg-spoiler>", "</tg-spoiler>"),
    "mono": ("<code>", "</code>"),
    "quote": ("<blockquote>", "</blockquote>"),
    "xquote": ("<blockquote expandable>", "</blockquote>"),
}
STYLE_NAMES = {
    "b": "𝗕 بولد", "i": "𝘐 ایتالیک", "u": "U زیرخط", "s": "S خط‌خورده",
    "spoiler": "🫥 اسپویلر", "mono": "⌨️ مونو", "quote": "❝ نقل‌قول", "xquote": "❝ نقل‌قول بازشو",
}


def parse_styles(s: str):
    got = [x for x in (s or "").split(",") if x in STYLE_TAGS]
    if "quote" in got and "xquote" in got:
        got.remove("quote")
    return [x for x in STYLE_ORDER if x in got]


def style_caption(body_html: str, styles) -> str:
    """فرمت انتخابی پنل رو دور کپشن می‌پیچه. ترتیب: نقل‌قول > اسپویلر > بولد > ایتالیک > زیرخط > خط‌خورده > مونو"""
    if not body_html or not styles:
        return body_html
    if "mono" in styles:  # مونو نمی‌تونه تگ دیگه‌ای تو خودش داشته باشه
        body_html = H.escape(strip_tags(body_html))
    pre = "".join(STYLE_TAGS[s][0] for s in styles)
    post = "".join(STYLE_TAGS[s][1] for s in reversed(styles))
    return pre + body_html + post


# ====================== کیفیت‌ها (دکمه‌های یوتیوب و ...) ======================
_HOURGLASS = re.compile(r"\(\s*[⏳⌛️⌛]\s*\)|[⏳⌛]\ufe0f?")
_AUDIO = re.compile(r"audio|🎵|🎶|🎧|mp3|music|voice|صدا|موزیک|آهنگ", re.I)
_QUAL = re.compile(r"(\d{3,4})\s*p\b", re.I)
QUALITY_KEYS = ("360", "480", "720", "1080")


_SIZE = re.compile(
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)\s*(KB|MB|GB|کیلوبایت|مگابایت|گیگابایت|کیلو|مگ|گیگ)(?![A-Za-z/])", re.I)
_UNIT_MB = {"kb": 1 / 1024, "کیلوبایت": 1 / 1024, "کیلو": 1 / 1024, "mb": 1, "مگابایت": 1, "مگ": 1,
            "gb": 1024, "گیگابایت": 1024, "گیگ": 1024}


def parse_size_mb(label: str):
    """حجم نوشته‌شده تو متن دکمه (مثلاً «720p (85MB)») به مگابایت؛ اگه نبود None."""
    m = _SIZE.search(label or "")
    if not m:
        return None
    num = m.group(1)
    num = num.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", num) else num.replace(",", ".")
    return float(num) * _UNIT_MB[m.group(2).lower()]


def clean_label(label: str) -> str:
    s = _HOURGLASS.sub("", label or "")
    s = re.sub(r"\(\s*\)", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def compose_button(tpl: str, label: str, qname: str, suffix: str = "", limit: int = 60) -> str:
    """متن نهایی دکمه: قالب + علامت (⏳ و ...) آخرش. اگه از حد تلگرام بلندتر شد، خود متن کوتاه میشه نه علامت."""
    tail = f" {suffix}" if suffix else ""

    def build(lb: str) -> str:
        return (tpl.replace("{label}", lb).replace("{q}", qname).strip() + tail).strip()

    text = build(label)
    over = len(text) - limit
    if over > 0 and len(label) > over + 1:
        text = build(label[: len(label) - over - 1].rstrip() + "…")
    return text[:limit] or "▶️"


_BACK = re.compile(r"back|بازگشت|برگشت|назад|retour|atr[aá]s|zur[uü]ck|🔙|⬅|◀|↩|←", re.I)


def is_back_label(label: str) -> bool:
    """دکمه‌ی «برگشت» بات منبع (Back / برگشت / Назад / 🔙 ...)."""
    return bool(_BACK.search(label or ""))


def quality_key(label: str) -> str:
    if _AUDIO.search(label or ""):
        return "audio"
    m = _QUAL.search(label or "")
    if m and m.group(1) in QUALITY_KEYS:
        return m.group(1)
    return "other"


def quality_name(label: str) -> str:
    if _AUDIO.search(label or ""):
        return "Audio"
    m = _QUAL.search(label or "")
    return f"{m.group(1)}p" if m else clean_label(label)


# ====================== انیمیشن لودینگ ======================
def parse_frames(s: str):
    return [x.strip() for x in re.split(r"[|\n]", s or "") if x.strip()]


def loading_text(tpl: str, frames, i: int, sec: int = 0) -> str:
    anim = H.escape(frames[i % len(frames)]) if frames else ""
    t = strip_anim(tpl).replace("{sec}", str(sec))
    if "{anim}" in t:
        return t.replace("{anim}", anim)
    return (t + " " + anim).strip()


LOAD_PRESETS = {
    # --- پایه ---
    "sq": ("▫️ مربع", "▫️▫️▫️|◾️▫️▫️|◾️◾️▫️|◾️◾️◾️"),
    "dot": ("⚪ نقطه", "·|··|···|····"),
    "bar": ("▰ نوار", "▱▱▱▱▱|▰▱▱▱▱|▰▰▱▱▱|▰▰▰▱▱|▰▰▰▰▱|▰▰▰▰▰"),
    "moon": ("🌙 ماه", "🌑|🌒|🌓|🌔|🌕|🌖|🌗|🌘"),
    "clock": ("🕐 ساعت", "🕐|🕑|🕒|🕓|🕔|🕕|🕖|🕗|🕘|🕙|🕚|🕛"),
    "spin": ("⠋ اسپینر", "⠋|⠙|⠹|⠸|⠼|⠴|⠦|⠧|⠇|⠏"),
    # --- اسپینرهای متنی ---
    "spin2": ("⣾ اسپینر ۲", "⣾|⣽|⣻|⢿|⡿|⣟|⣯|⣷"),
    "braille": ("⠁ نقطه‌پرش", "⠁|⠂|⠄|⡀|⢀|⠠|⠐|⠈"),
    "circle": ("◐ دایره", "◐|◓|◑|◒"),
    "quarter": ("◴ ربع", "◴|◷|◶|◵"),
    "tri": ("◢ مثلث", "◢|◣|◤|◥"),
    "pulse": ("○ پالس", "○|◔|◑|◕|●|◕|◑|◔"),
    # --- نوارها ---
    "thin": ("▏ نوار نازک", "▏|▎|▍|▌|▋|▊|▉|█|▉|▊|▋|▌|▍|▎"),
    "eq": ("▁ اکولایزر", "▁|▂|▃|▄|▅|▆|▇|█|▇|▆|▅|▄|▃|▂"),
    "bracket": ("[■] براکت", "[▫▫▫▫▫]|[■▫▫▫▫]|[■■▫▫▫]|[■■■▫▫]|[■■■■▫]|[■■■■■]"),
    "signal": ("📶 آنتن", "▂▁▁▁|▂▄▁▁|▂▄▆▁|▂▄▆█|▂▄▆▁|▂▄▁▁"),
    "percent": ("📊 درصد", "0%|10%|20%|30%|40%|50%|60%|70%|80%|90%|100%"),
    "scan": ("▮ اسکن", "▮▯▯▯▯|▯▮▯▯▯|▯▯▮▯▯|▯▯▯▮▯|▯▯▯▯▮|▯▯▯▮▯|▯▯▮▯▯|▯▮▯▯▯"),
    "arrows": ("› فلش", "›|››|›››|››››|›››››"),
    "play": ("► پخش", "►|►►|►►►|►►►►"),
    # --- ایموجی ---
    "earth": ("🌍 زمین", "🌍|🌎|🌏"),
    "heart": ("❤️ قلب", "❤️|🧡|💛|💚|💙|💜"),
    "star": ("✨ ستاره", "✨|⭐|🌟|💫"),
    "fire": ("🔥 آتش", "🔥|🔥🔥|🔥🔥🔥|🔥🔥|🔥"),
    "bolt": ("⚡ برق", "⚡|⚡⚡|⚡⚡⚡|⚡⚡"),
    "wave": ("🌊 موج", "🌊|🌊🌊|🌊🌊🌊|🌊🌊"),
    "music": ("🎵 موزیک", "🎵|🎶|🎼|🎶"),
    "ball": ("🔴 توپ رنگی", "🔴|🟠|🟡|🟢|🔵|🟣"),
    "block": ("🟥 مربع رنگی", "🟥|🟧|🟨|🟩|🟦|🟪"),
    "arrow8": ("🧭 فلش چرخان", "⬆️|↗️|➡️|↘️|⬇️|↙️|⬅️|↖️"),
    "weather": ("⛅ آب‌وهوا", "☁️|⛅|🌤|☀️|🌤|⛅"),
    "grow": ("🌱 رشد", "🌱|🌿|🍀|🌳|🌲"),
    "dl": ("📥 دانلود", "⬇️|⏬|📥|📦"),
    "film": ("🎬 کلاکت", "🎬|🎥|📽|🎞"),
    "sat": ("📡 ماهواره", "📡|🛰|📡|🛰"),
    "robot": ("🤖 ربات", "🤖|⚙️|🔧|⚙️"),
    "hourglass": ("⏳ ساعت شنی", "⏳|⌛"),
    "search": ("🔍 ذره‌بین", "🔍|🔎"),
    "chat": ("💬 تایپ چت", "💬|💬.|💬..|💬..."),
    # --- حرکتی ---
    "run": ("🏃 دویدن", "🏃···|·🏃··|··🏃·|···🏃"),
    "rocket": ("🚀 موشک", "🚀····|·🚀···|··🚀··|···🚀·|····🚀"),
    "fish": ("🐟 ماهی", "🐟···|·🐟··|··🐟·|···🐟|··🐟·|·🐟··"),
    "car": ("🚗 ماشین", "🚗····|·🚗···|··🚗··|···🚗·|····🚗"),
    # ===== فقط متنی (بدون ایموجی؛ همه‌جا یکسان نمایش داده میشن) =====
    "shade": ("░ سایه", "░|▒|▓|█|▓|▒"),
    "shade_bar": ("█ نوار سایه", "░░░░░|█░░░░|██░░░|███░░|████░|█████"),
    "shade_bar2": ("▒ نوار پُر", "▒▒▒▒▒|█▒▒▒▒|██▒▒▒|███▒▒|████▒|█████"),
    "bar_pct": ("▰ نوار + درصد", "|".join("▰" * i + "▱" * (10 - i) + f" {i * 10}%" for i in range(11))),
    "blk_pct": ("█ بلوک + درصد", "|".join("█" * i + "░" * (10 - i) + f" {i * 10}%" for i in range(11))),
    "knight": ("▰ رفت‌وبرگشت", "▰▱▱▱▱|▱▰▱▱▱|▱▱▰▱▱|▱▱▱▰▱|▱▱▱▱▰|▱▱▱▰▱|▱▱▰▱▱|▱▰▱▱▱"),
    "knight2": ("● اسکنر", "[●····]|[·●···]|[··●··]|[···●·]|[····●]|[···●·]|[··●··]|[·●···]"),
    "sine": ("∿ موج صوتی", "▁▂▃▄▅▆▇█|▂▃▄▅▆▇█▇|▃▄▅▆▇█▇▆|▄▅▆▇█▇▆▅|▅▆▇█▇▆▅▄|▆▇█▇▆▅▄▃|▇█▇▆▅▄▃▂|█▇▆▅▄▃▂▁"),
    "tilde": ("≈ موج", "∿|∼|≈|≋|≈|∼"),
    "quad": ("▖ ربع‌ها", "▖|▘|▝|▗"),
    "quad2": ("▙ ربع‌ها ۲", "▙|▛|▜|▟"),
    "quad3": ("▚ ضربدری", "▚|▞"),
    "arc": ("◜ کمان", "◜|◝|◞|◟"),
    "arc2": ("◠ لبخند", "◠|◡"),
    "halfc": ("◖ نیم‌دایره", "◖|◗"),
    "ring": ("◌ حلقه", "◌|◍|◎|◉|◎|◍"),
    "target": ("◎ هدف", "○|◎|◉|●|◉|◎"),
    "diamond": ("◇ الماس", "◇|◈|◆|◈"),
    "sqpulse": ("□ مربع پالس", "□|▢|▣|■|▣|▢"),
    "hex": ("⬡ شش‌ضلعی", "⬡|⬢"),
    "corner": ("⌜ گوشه", "⌜|⌝|⌟|⌞"),
    "boxspin": ("┤ جعبه", "┤|┘|┴|└|├|┌|┬|┐"),
    "linespin": ("─ خط چرخان", "─|╲|│|╱"),
    "bounce": ("∙ توپ پرنده", "●∙∙|∙●∙|∙∙●|∙●∙"),
    "dotload": ("● نقطه‌چین", "∙∙∙|●∙∙|●●∙|●●●"),
    "dotwave": ("• نقطه موجی", "·|∙|•|●|•|∙"),
    "tri2": ("▹ مثلث‌ها", "▹▹▹▹▹|▸▹▹▹▹|▹▸▹▹▹|▹▹▸▹▹|▹▹▹▸▹|▹▹▹▹▸"),
    "tri3": ("▸ مثلث پُر", "▹▹▹|▸▹▹|▸▸▹|▸▸▸"),
    "chev": ("❯ فلش", "❯|❯❯|❯❯❯|❯❯❯❯"),
    "tarrows": ("↗ جهت‌ها", "←|↖|↑|↗|→|↘|↓|↙"),
    "rot": ("↻ بازنشانی", "↻|↺"),
    "sunx": ("✢ گل", "✢|✣|✤|✥"),
    "starx": ("✶ ستاره متنی", "✶|✷|✸|✷"),
    "plus": ("+ جمع", "+|⊕|×|⊗"),
    "bfill": ("⣿ بریل پُر", "⣀|⣄|⣤|⣦|⣶|⣷|⣿"),
    "bgrow": ("⡇ بریل رشد", "⠄|⠆|⠇|⡇|⣇|⣧|⣷|⣿|⣷|⣧|⣇|⡇|⠇|⠆"),
    "bsnake": ("⠚ بریل مار", "⠋|⠙|⠚|⠞|⠖|⠦|⠴|⠲|⠳|⠓"),
    "circled": ("① اعداد دایره‌ای", "①|②|③|④|⑤|⑥|⑦|⑧|⑨"),
    "roman": ("Ⅳ رومی", "Ⅰ|Ⅱ|Ⅲ|Ⅳ|Ⅴ|Ⅵ|Ⅶ|Ⅷ|Ⅸ|Ⅹ"),
    "a_bar": ("[=] ASCII نوار", "[-----]|[=----]|[==---]|[===--]|[====-]|[=====]"),
    "a_hash": ("# ASCII هش", "#----|##---|###--|####-|#####"),
    "a_eq": ("= مساوی", "=|==|===|====|====="),
    "a_bounce": ("o ASCII توپ", "o----|-o---|--o--|---o-|----o|---o-|--o--|-o---"),
    "a_circle": ("(o) ASCII دایره", "(.)|(o)|(O)|(o)"),
}

# ---------- فریم‌های متنیِ ساخته‌شده با کد (فقط کاراکتر متنی؛ بدون ایموجی) ----------
def _fill_drain(on: str, off: str, n: int) -> str:
    """پر شدن از چپ و بعد خالی شدن از چپ؛ مثل ●●●○○ ← ○○●●●"""
    fr = [on * i + off * (n - i) for i in range(0, n + 1)] + [off * i + on * (n - i) for i in range(1, n)]
    return "|".join(fr)


def _sparkwave(width: int = 10, steps: int = 16) -> str:
    import math
    ch = "▁▂▃▄▅▆▇█"
    out = []
    for t in range(steps):
        out.append("".join(ch[min(7, int((math.sin(2 * math.pi * (x / width + t / steps)) + 1) / 2 * 8))]
                           for x in range(width)))
    return "|".join(out)


def _lcg(seed: int):
    while True:
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        yield seed >> 8


def _equalizer(bars: int = 9, frames: int = 14) -> str:
    ch, rnd, cur, out = "▁▂▃▄▅▆▇█", _lcg(7), [3] * bars, []
    for _ in range(frames):
        cur = [max(0, min(7, h + (next(rnd) % 7) - 3)) for h in cur]
        out.append("".join(ch[h] for h in cur))
    return "|".join(out)


def _stream(alphabet: str, width: int, frames: int, seed: int) -> str:
    rnd = _lcg(seed)
    return "|".join("".join(alphabet[next(rnd) % len(alphabet)] for _ in range(width)) for _ in range(frames))


def _prefixes(word: str, tail: str = "") -> str:
    return "|".join(word[:i] for i in range(1, len(word) + 1)) + tail


_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


LOAD_PRESETS.update({
    # ===== متنیِ جذاب (۲) =====
    "t_fill_c": ("●○ دایره پر/خالی", _fill_drain("●", "○", 6)),
    "t_fill_s": ("■□ مربع پر/خالی", _fill_drain("■", "□", 6)),
    "t_fill_d": ("◆◇ الماس پر/خالی", _fill_drain("◆", "◇", 5)),
    "t_fill_t": ("▰▱ نوار پر/خالی", _fill_drain("▰", "▱", 8)),
    "t_fill_b": ("█░ بلوک پر/خالی", _fill_drain("█", "░", 8)),
    "t_fill_st": ("★☆ ستاره پر/خالی", _fill_drain("★", "☆", 5)),
    "t_fill_tr": ("▸▹ مثلث پر/خالی", _fill_drain("▸", "▹", 6)),
    "t_fill_br": ("⣿⣀ بریل پر/خالی", _fill_drain("⣿", "⣀", 6)),
    "t_grad": ("▓ گرادیان", "░░░░░|▒░░░░|▓▒░░░|█▓▒░░|██▓▒░|███▓▒|████▓|█████"),
    "t_grad2": ("▒ گرادیان رفت‌وبرگشت", "█▓▒░░░|░█▓▒░░|░░█▓▒░|░░░█▓▒|░░░░█▓|░░░█▓▒|░░█▓▒░|░█▓▒░░"),
    "t_wave": ("∿ موج روان", _sparkwave(10, 16)),
    "t_wave2": ("≋ موج کوتاه", _sparkwave(6, 12)),
    "t_eq": ("▇ اکولایزر زنده", _equalizer(9, 14)),
    "t_eq2": ("▅ اکولایزر ۵ تایی", _equalizer(5, 12)),
    "t_stairs": ("▂ پله‌ای", "▁▂▃▄|▂▃▄▅|▃▄▅▆|▄▅▆▇|▅▆▇█|▆▇█▇|▇█▇▆|█▇▆▅|▇▆▅▄|▆▅▄▃|▅▄▃▂|▄▃▂▁"),
    "t_bin": ("01 باینری", _stream("01", 8, 12, 3)),
    "t_hex": ("A3 هگز", _stream("0123456789ABCDEF", 6, 12, 11)),
    "t_matrix": ("⡀ باران بریل", "⡀⠄⠂⠁|⠄⠂⠁⡀|⠂⠁⡀⠄|⠁⡀⠄⠂"),
    "t_braille_w": ("⣾ موج بریل", "⣀⣤⣶⣿|⣤⣶⣿⣶|⣶⣿⣶⣤|⣿⣶⣤⣀|⣶⣤⣀⣤|⣤⣀⣤⣶"),
    "t_vfill": ("⡇ پر شدن عمودی", "⠁|⠉|⠋|⠛|⠟|⠿|⡿|⣿|⣾|⣶|⣦|⣆|⡄|⠄"),
    "t_zig": ("╱ زیگزاگ", "╱╲╱╲╱╲|╲╱╲╱╲╱"),
    "t_corner2": ("┏ گوشه جعبه", "┏|┓|┛|┗"),
    "t_pattern": ("▦ الگو", "▢|▣|▤|▥|▦|▧|▨|▩"),
    "t_sq4": ("◰ مربع چرخان", "◰|◳|◲|◱"),
    "t_dots_run": ("●○○ نقطه دونده", "●○○○|○●○○|○○●○|○○○●|○○●○|○●○○"),
    "t_dots4": ("⁘ نقطه‌چین", "⋅|⁘|⁙|⁛|⁙|⁘"),
    "t_cursor": ("▮ مکان‌نما", "▮|▯"),
    "t_chev2": ("» دو فلش", "»|»»|»»»|»»»»|»»»»»"),
    "t_pulse2": ("° پالس ساده", ".|o|O|°|O|o"),
    "t_dice": ("⚀ تاس", "⚀|⚁|⚂|⚃|⚄|⚅"),
    "t_chess": ("♔ شطرنج", "♔|♕|♖|♗|♘|♙"),
    "t_notes": ("♪ نت موسیقی", "♩|♪|♫|♬|♫|♪"),
    "t_tri": ("☰ هشت‌گان", "☰|☱|☲|☳|☴|☵|☶|☷"),
    "t_math": ("∑ ریاضی", "∑|∏|∫|∂|∇|∆"),
    "t_greek": ("α یونانی", "α|β|γ|δ|ε|ζ|η|θ"),
    "t_type_en": ("Abc تایپ انگلیسی", _prefixes("Downloading", "|Downloading.|Downloading..|Downloading...")),
    "t_load_en": ("... Loading", "Loading|Loading.|Loading..|Loading..."),
    "t_type_fa": ("دانلود تایپ فارسی", _prefixes("دانلود")),
    "t_wait_fa": ("لطفاً صبر ... فارسی", "لطفاً صبر کنید|لطفاً صبر کنید.|لطفاً صبر کنید..|لطفاً صبر کنید..."),
    "t_fa_digits": ("۱۲۳ ارقام فارسی", "۰|۱|۲|۳|۴|۵|۶|۷|۸|۹"),
    "t_fa_pct": ("۵۰٪ درصد فارسی", "|".join(f"{i * 10}٪".translate(_FA_DIGITS) for i in range(11))),
})

CAP_PRESETS = {
    "none": ("ساده", []),
    "b": ("بولد", ["b"]),
    "q": ("نقل‌قول", ["quote"]),
    "bq": ("بولد + نقل‌قول", ["quote", "b"]),
    "m": ("مونو", ["mono"]),
    "bm": ("بولد + مونو", ["b", "mono"]),
    "qm": ("نقل‌قول + مونو", ["quote", "mono"]),
    "ub": ("زیرخط + بولد", ["b", "u"]),
}


# ====================== پاسخ خودکار: نرمال‌سازی و تطبیق ======================
_AR_MAP = str.maketrans({"ي": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "\u200c": " "})
_PUNCT = re.compile(r"[!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~،؛؟«»…]")
AR_MODES = {"word": "کلمه‌ی کامل", "contains": "شامل باشه", "exact": "کل پیام"}
AR_SCOPES = {"all": "همه‌جا", "pv": "فقط پیوی", "grp": "فقط گروه"}
KIND_ICON = {"text": "💬", "photo": "🖼", "animation": "🎞", "sticker": "🎭", "video": "🎬", "audio": "🎵",
             "voice": "🎤", "video_note": "⭕", "document": "📄"}


def norm_text(s: str) -> str:
    s = (s or "").translate(_AR_MAP).lower()
    s = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", s)  # اعراب و کشیده
    return " ".join(_PUNCT.sub(" ", s).split())


def match_words(text_norm: str, words, mode: str) -> bool:
    for w in words:
        if not w:
            continue
        if mode == "exact":
            hit = text_norm == w
        elif mode == "contains":
            hit = w in text_norm
        else:
            hit = f" {w} " in f" {text_norm} "
        if hit:
            return True
    return False


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_REL = re.compile(r"^\s*(\d+)\s*(m|min|h|hr|d|دقیقه|ساعت|روز)\s*$", re.I)


def parse_when(s: str, now=None):
    """زمان ارسال زمان‌بندی‌شده (به وقت ایران): «30m» «2h» «1d» | «21:30» | «2026-11-20 21:30». نامعتبر -> None."""
    now = now or now_local()
    s = (s or "").translate(_DIGITS).strip().replace("T", " ").replace("/", "-")
    m = _REL.match(s)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        if n <= 0 or n > 100000:
            return None
        secs = 60 if unit in ("m", "min", "دقیقه") else 3600 if unit in ("h", "hr", "ساعت") else 86400
        return now + timedelta(seconds=n * secs)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt).replace(tzinfo=TZ)
            return d if fmt.endswith("%M") else d.replace(hour=9)
        except ValueError:
            pass
    try:
        hh, mm = datetime.strptime(s, "%H:%M").hour, datetime.strptime(s, "%H:%M").minute
    except ValueError:
        return None
    d = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return d if d > now else d + timedelta(days=1)


def start_report(user, is_new: bool, total: int, lang_code: str = "") -> str:
    """گزارش استارت یه کاربر تو پیوی برای اونر: اسم، یوزرنیم، آیدی عددی و ..."""
    name = H.escape(user.full_name or "—")
    uname = f"@{H.escape(user.username)}" if getattr(user, "username", None) else "ندارد"
    head = "🆕 <b>کاربر جدید استارت زد</b>" if is_new else "🔁 <b>استارت مجدد</b>"
    lines = [
        head, "┄┄┄┄┄┄┄┄┄┄┄┄",
        f'👤 نام: <a href="tg://user?id={user.id}">{name}</a>',
        f"🔖 یوزرنیم: {uname}",
        f"🆔 آیدی عددی: <code>{user.id}</code>",
    ]
    if lang_code:
        lines.append(f"🌐 زبان تلگرام: <code>{H.escape(lang_code)}</code>")
    lines.append(f"📊 تعداد کل کاربران: <b>{total}</b>")
    lines.append("🕐 " + now_local().strftime("%Y/%m/%d  %H:%M"))
    return "\n".join(lines)


def msg_link(chat, msg_id: int) -> str:
    """لینک پیام تو گروه/سوپرگروه (عمومی با یوزرنیم، خصوصی با آیدی)؛ برای پیوی خالی."""
    if not chat or not msg_id or getattr(chat, "type", "private") == "private":
        return ""
    un = getattr(chat, "username", None)
    if un:
        return f"https://t.me/{un}/{msg_id}"
    cid = str(chat.id)
    return f"https://t.me/c/{cid[4:]}/{msg_id}" if cid.startswith("-100") else ""


def download_report(user, url: str, platform: str = "", adult: bool = False, chat=None, msg_id: int = 0) -> str:
    """گزارش درخواست دانلودِ یه کاربر (تو پیوی یا گروه) برای اونر: اسم، یوزرنیم، آیدی عددی و لینک؛
    اگه تو گروه بوده اسم/آیدی گروه و لینک پیام هم میاد."""
    name = H.escape(user.full_name or "—")
    uname = f"@{H.escape(user.username)}" if getattr(user, "username", None) else "ندارد"
    lines = [
        "🔞 <b>درخواست دانلود +۱۸</b>" if adult else "📥 <b>درخواست دانلود</b>", "┄┄┄┄┄┄┄┄┄┄┄┄",
        f'👤 نام: <a href="tg://user?id={user.id}">{name}</a>',
        f"🔖 یوزرنیم: {uname}",
        f"🆔 آیدی عددی: <code>{user.id}</code>",
    ]
    if platform:
        lines.append(f"🌐 پلتفرم: <code>{H.escape(platform)}</code>")
    lines.append(f"🔗 لینک: {H.escape(url)}")
    if chat is not None and getattr(chat, "type", "private") != "private":
        gun = f" @{H.escape(chat.username)}" if getattr(chat, "username", None) else ""
        lines.append(f"👥 گروه: <b>{H.escape(chat.title or '—')}</b>{gun} (<code>{chat.id}</code>)")
        ml = msg_link(chat, msg_id)
        if ml:
            lines.append(f"📌 پیام: {H.escape(ml)}")
    lines.append("🕐 " + now_local().strftime("%Y/%m/%d  %H:%M"))
    return "\n".join(lines)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def human_size(n: int) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f}{u}" if u == "B" else f"{n:.1f}{u}"
        n /= 1024
