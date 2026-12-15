"""مدیریت گروه — رجیستری تنظیمات.

هر تنظیم دو لایه داره:
  1) «پیش‌فرض کلی»  → کلید `gm_<name>` تو جدول settings (از پنل ← 🛡 مدیریت گروه ← 🌍 پیش‌فرض همه‌ی گروه‌ها)
  2) «تنظیم همین گروه» → کلید `gmc:<chat_id>:<name>` (از پنل ← 🛡 مدیریت گروه ← 👥 تنظیمات هر گروه)
اولویت: تنظیم گروه ← پیش‌فرض کلی ← مقدار اولیه‌ی همین فایل.
چون همه چیز تو جدول settings میره، تو بکاپ/بازیابی پنل هم خودکار هست و خوندنش بدون await و بسیار سریعه (db.cache)."""
from db import db

# ---------------- مجازات‌ها ----------------
ACTS = {"del": "🗑 فقط حذف پیام", "warn": "⚠️ اخطار", "mute": "🔇 سکوت", "kick": "👢 اخراج", "ban": "⛔️ بن"}
ACT_NAME = {"del": "حذف پیام", "warn": "اخطار", "mute": "سکوت", "kick": "اخراج", "ban": "بن"}
# مجازات رسیدن به سقف اخطار / نرسیدن به کپچا
HARD_ACTS = {"mute": "🔇 سکوت", "kick": "👢 اخراج", "ban": "⛔️ بن"}
CATS = {  # دسته‌ی تخلف -> (برچسب، دلیل پیش‌فرض)
    "link": ("🔗 لینک", "ارسال لینک"),
    "word": ("🤬 کلمات فیلتر", "استفاده از کلمات فیلترشده"),
    "flood": ("🌊 فلود", "ارسال پیام‌های پشت‌سرهم (فلود)"),
    "lock": ("🔒 قفل‌ها", "{reason}"),
    "fj": ("📢 جوین اجباری", "عضو نبودن در کانال(های) اجباری گروه"),
}
# متن پیش‌فرض اعلام برای هر مجازات ({reason} = دلیل تخلف)
ACT_TPL = {
    "del": "🚫 {mention} به دلیل {reason} پیامتان حذف شد.",
    "warn": "⚠️ کاربر {id} شما به دلیل {reason} یک اخطار گرفتید ({warns}/{max}).",
    "mute": "🔇 کاربر {id} شما به دلیل {reason} به مدت {minutes} دقیقه سکوت شدید.",
    "kick": "👢 کاربر {id} شما به دلیل {reason} از گروه اخراج شدید.",
    "ban": "⛔️ کاربر {id} شما به دلیل {reason} از گروه مسدود شدید.",
}

# ---------------- قفل‌ها ----------------
LOCKS = [  # (کلید، برچسب دکمه، دلیل تو اعلام)
    ("lk_photo", "🖼 عکس", "ارسال عکس"), ("lk_video", "🎬 ویدیو", "ارسال ویدیو"),
    ("lk_gif", "🎞 گیف", "ارسال گیف"), ("lk_sticker", "😀 استیکر", "ارسال استیکر"),
    ("lk_voice", "🎤 ویس", "ارسال ویس"), ("lk_audio", "🎵 موزیک", "ارسال موزیک"),
    ("lk_doc", "📎 فایل", "ارسال فایل"), ("lk_vnote", "⭕️ ویدیو مسیج", "ارسال ویدیو مسیج"),
    ("lk_contact", "👤 مخاطب", "ارسال مخاطب"), ("lk_loc", "📍 لوکیشن", "ارسال لوکیشن"),
    ("lk_poll", "📊 نظرسنجی", "ارسال نظرسنجی"), ("lk_dice", "🎲 بازی تلگرام", "ارسال بازی/تاس"),
    ("lk_story", "📖 استوری", "ارسال استوری"), ("lk_fwd", "↪️ فوروارد", "فوروارد پیام"),
    ("lk_inline", "🤖 اینلاین ربات", "استفاده از ربات اینلاین"), ("lk_user", "🔖 یوزرنیم/منشن", "ارسال یوزرنیم یا منشن"),
    ("lk_hashtag", "#️⃣ هشتگ", "ارسال هشتگ"), ("lk_cmd", "⌨️ دستورات (/)", "ارسال دستور"),
    ("lk_en", "🔤 متن انگلیسی", "ارسال متن انگلیسی"), ("lk_fa", "🔠 متن فارسی", "ارسال متن فارسی"),
    ("lk_text", "💬 پیام متنی", "ارسال پیام متنی"), ("lk_botadd", "🤖 افزودن ربات", "افزودن ربات"),
    ("lk_service", "🧹 پیام سرویسی", "پیام سرویسی"), ("lk_edit", "✏️ ویرایش پیام", "ویرایش پیام"),
    ("lk_nouser", "🆔 بدون یوزرنیم", "نداشتن یوزرنیم"),
    # (v24)
    ("lk_channel", "📢 پیام با هویت کانال", "ارسال پیام با هویت کانال"), ("lk_phone", "📞 شماره تلفن", "ارسال شماره تلفن"),
    ("lk_email", "📧 ایمیل", "ارسال ایمیل"), ("lk_spoiler", "🫥 اسپویلر", "ارسال اسپویلر"),
    ("lk_ar", "🕌 متن عربی", "ارسال متن عربی"), ("lk_ru", "🇷🇺 متن روسی", "ارسال متن روسی"),
    ("lk_zh", "🇨🇳 متن چینی/ژاپنی/کره‌ای", "ارسال متن چینی/ژاپنی/کره‌ای"), ("lk_code", "💻 کد/مونواسپیس", "ارسال متن کد"),
    ("lk_caption", "📝 رسانه با کپشن", "ارسال رسانه همراه کپشن"), ("lk_reply", "↩️ ریپلای", "ارسال ریپلای"),
]
# لینک (v24): قفل‌های ریزتر ضدلینک
LINK_WHY = {
    "lk_invite": "ارسال لینک دعوت گروه/کانال", "lk_hidden": "ارسال لینک مخفی پشت متن", "lk_short": "ارسال لینک کوتاه‌شده",
    "lk_linkbtn": "ارسال دکمه‌ی لینک‌دار", "link_name": "لینک یا یوزرنیم تو نام کاربر",
}
LOCK_WHY = {k: why for k, _l, why in LOCKS}
LOCK_LABEL = {k: lbl for k, lbl, _w in LOCKS}
LOCK_LABEL.update({"lk_link": "🔗 لینک", "lk_invite": "🎫 لینک دعوت", "lk_hidden": "🕵️ لینک مخفی", "lk_short": "✂️ لینک کوتاه",
                   "lk_linkbtn": "🔘 دکمه‌ی لینک‌دار"})
# نام‌های فارسی/انگلیسی برای دستور «قفل <نام>» تو گروه
LOCK_ALIASES = {
    "عکس": "lk_photo", "photo": "lk_photo", "ویدیو": "lk_video", "فیلم": "lk_video", "video": "lk_video",
    "گیف": "lk_gif", "gif": "lk_gif", "استیکر": "lk_sticker", "sticker": "lk_sticker",
    "ویس": "lk_voice", "voice": "lk_voice", "موزیک": "lk_audio", "آهنگ": "lk_audio", "audio": "lk_audio",
    "فایل": "lk_doc", "file": "lk_doc", "document": "lk_doc", "ویدیومسیج": "lk_vnote", "ویدیو_مسیج": "lk_vnote",
    "مخاطب": "lk_contact", "contact": "lk_contact", "لوکیشن": "lk_loc", "location": "lk_loc",
    "نظرسنجی": "lk_poll", "poll": "lk_poll", "تاس": "lk_dice", "بازی": "lk_dice", "dice": "lk_dice",
    "استوری": "lk_story", "story": "lk_story", "فوروارد": "lk_fwd", "forward": "lk_fwd",
    "اینلاین": "lk_inline", "inline": "lk_inline", "یوزرنیم": "lk_user", "منشن": "lk_user", "username": "lk_user",
    "هشتگ": "lk_hashtag", "hashtag": "lk_hashtag", "دستورات": "lk_cmd", "دستور": "lk_cmd", "commands": "lk_cmd",
    "انگلیسی": "lk_en", "english": "lk_en", "فارسی": "lk_fa", "persian": "lk_fa",
    "متن": "lk_text", "text": "lk_text", "ربات": "lk_botadd", "bot": "lk_botadd", "سرویس": "lk_service", "service": "lk_service",
    "لینک": "lk_link", "link": "lk_link", "ویرایش": "lk_edit", "edit": "lk_edit",
    "بدونیوزرنیم": "lk_nouser", "نداشتنیوزرنیم": "lk_nouser",
    "کانال": "lk_channel", "channel": "lk_channel", "شماره": "lk_phone", "تلفن": "lk_phone", "phone": "lk_phone",
    "ایمیل": "lk_email", "email": "lk_email", "اسپویلر": "lk_spoiler", "spoiler": "lk_spoiler",
    "عربی": "lk_ar", "arabic": "lk_ar", "روسی": "lk_ru", "russian": "lk_ru", "چینی": "lk_zh", "chinese": "lk_zh",
    "کد": "lk_code", "code": "lk_code", "کپشن": "lk_caption", "caption": "lk_caption", "ریپلای": "lk_reply", "reply": "lk_reply",
    "لینکدعوت": "lk_invite", "دعوت": "lk_invite", "invite": "lk_invite", "لینکمخفی": "lk_hidden", "مخفی": "lk_hidden",
    "لینککوتاه": "lk_short", "کوتاه": "lk_short", "دکمهلینک": "lk_linkbtn", "دکمه": "lk_linkbtn",
}

# ---------------- رجیستری ----------------
REG: dict = {}


def add(name, t, d, label, **kw):
    REG[name] = dict(t=t, d=d, label=label, **kw)


PH = ("\n\n<b>جایگذاری‌ها:</b>\n<code>{id}</code> آیدی عددی | <code>{name}</code> نام | <code>{mention}</code> منشن (کلیک‌پذیر) | "
      "<code>{username}</code> یوزرنیم | <code>{group}</code> نام گروه | <code>{date}</code> <code>{time}</code>")
PH_PUN = PH + "\n<code>{reason}</code> دلیل | <code>{minutes}</code> دقیقه‌ی سکوت | <code>{warns}</code> اخطارهای فعلی | <code>{max}</code> سقف اخطار | <code>{action}</code> نام مجازات"

add("on", "bool", "1", "🛡 مدیریت گروه روشن")

# قفل‌ها
for _k, _lbl, _why in LOCKS:
    add(_k, "bool", "0", _lbl)
add("lk_link", "bool", "0", "🔗 قفل لینک")
add("max_len", "num", "0", "📏 حداکثر طول پیام (۰ = خاموش)", lo=0, hi=4000,
    help="پیام‌های بلندتر از این تعداد کاراکتر مجازات میشن. ۰ = خاموش.")

add("max_lines", "num", "0", "📃 حداکثر تعداد خط پیام (۰ = خاموش)", lo=0, hi=200, unit="خط",
    help="پیام‌هایی که بیشتر از این تعداد خط دارن مجازات میشن (ضد پیام‌های شلوغ). ۰ = خاموش.")
add("max_mention", "num", "0", "🔖 حداکثر منشن در پیام (۰ = خاموش)", lo=0, hi=50, unit="منشن")
add("max_emoji", "num", "0", "😀 حداکثر ایموجی در پیام (۰ = خاموش)", lo=0, hi=200, unit="ایموجی")

# مجازات هر دسته
for _c, _lab, _d_act, _d_min, _d_notice in (("link", "لینک", "del", "10", "1"), ("word", "کلمات فیلتر", "mute", "10", "1"),
                                           ("flood", "فلود", "mute", "5", "1"), ("lock", "قفل‌ها", "del", "10", "0"),
                                           ("fj", "جوین اجباری", "del", "10", "1")):
    add(f"{_c}_act", "enum", _d_act, f"⚖️ مجازات {_lab}", opts=ACTS)
    add(f"{_c}_min", "num", _d_min, "⏱ مدت سکوت (دقیقه)", lo=1, hi=525600, unit="دقیقه",
        help="اگه مجازات «سکوت» باشه، به این مدت (دقیقه) سکوت میشه. حداکثر ۳۶۵ روز.")
    add(f"{_c}_notice", "bool", _d_notice, "📢 اعلام پیام بعد از مجازات")
    for _a in ACTS:
        add(f"txt_{_c}_{_a}", "html", ACT_TPL[_a], f"متن اعلام {_lab} ({ACT_NAME[_a]})", ph=PH_PUN, cat=_c, act=_a)

# لینک
add("link_mode", "enum", "all", "🎯 نوع لینکِ ممنوع",
    opts={"all": "🔗 همه‌ی لینک‌ها", "tg": "✈️ فقط لینک تلگرام (t.me)", "ext": "🌐 فقط لینک سایت‌ها (غیر تلگرام)"},
    help="قفل لینک (🔗) فقط روی همین نوع لینک اعمال میشه.")
add("link_dl_ok", "bool", "1", "📥 لینک پلتفرم‌های دانلودر آزاد باشه",
    help="لینک‌هایی که دامنه‌شون تو لیست پلتفرم‌های دانلودر ربات (اینستاگرام، یوتیوب و ...) هست پاک نشن تا دانلودر کار کنه.")
add("link_allow", "list", "", "✅ دامنه‌های مجاز", empty_ok=True,
    help="دامنه‌هایی که لینکشون همیشه مجازه (مثلاً <code>example.com</code>). با کاما یا خط جدید جدا کن.")
add("link_own_ok", "bool", "1", "👥 لینک خودِ همین گروه مجاز باشه",
    help="اگه گروه یوزرنیم عمومی داره، لینک <code>t.me/یوزرنیم‌گروه</code> پاک نمیشه.")
add("link_bare", "bool", "0", "🌐 تشخیص دامنه بدون http (مثل site.com)",
    help="نوشتن دامنه‌ی خالی مثل <code>example.com</code> یا <code>site.ir/abc</code> هم لینک حساب میشه (برای ضدلینک دقیق‌تر).")
add("lk_invite", "bool", "0", "🎫 قفل لینک دعوت گروه/کانال",
    help="لینک‌های دعوت (<code>t.me/+...</code> و <code>joinchat</code>) حتی اگه قفل لینک خاموش باشه پاک میشن.")
add("lk_hidden", "bool", "0", "🕵️ قفل لینک مخفی پشت متن",
    help="متنی که لینک پنهان پشتش گذاشتن (مثلاً «کلیک کن» که به یه سایت میره).")
add("lk_short", "bool", "0", "✂️ قفل لینک کوتاه‌شده",
    help="bit.ly، tinyurl، t.co، cutt.ly و مشابه‌ها.")
add("lk_linkbtn", "bool", "0", "🔘 قفل دکمه‌ی لینک‌دار زیر پیام",
    help="پیام‌هایی (مثلاً از ربات‌های اینلاین) که دکمه‌ی شیشه‌ای لینک‌دار دارن.")
add("link_newbie_min", "num", "0", "🆕 قفل لینک فقط برای تازه‌واردها (دقیقه، ۰ = همه)", lo=0, hi=525600, unit="دقیقه",
    help="مثلاً ۱۴۴۰ = قفل‌های لینک فقط تا ۲۴ ساعت بعد از ورود عضو اعمال میشن؛ بعدش آزاد. ۰ = برای همه.")
add("link_name", "bool", "0", "🏷 لینک/یوزرنیم تو نام کاربر هنگام ورود",
    help="اگه اسم عضو تازه لینک یا @یوزرنیم داشته باشه (اسپمرها)، همون لحظه‌ی ورود طبق «مجازات لینک» مجازات میشه.")

# فیلتر کلمات
add("word_on", "bool", "0", "🤬 فیلتر کلمات روشن")
add("words", "list", "", "📃 لیست کلمات فیلتر", empty_ok=True,
    help="کلمه‌های ممنوعه. با کاما یا خط جدید جدا کن. فارسی/عربی (ی ک ه) خودکار یکسان‌سازی میشه.")
add("word_mode", "enum", "contains", "🔎 نوع تطبیق",
    opts={"contains": "شامل (هرجای متن)", "word": "کلمه‌ی کامل", "exact": "کل پیام"})
add("word_squash", "bool", "0", "🕵️ تشخیص با فاصله/نقطه (مثل ک.س)")
add("word_name", "bool", "0", "🏷 فیلتر نام کاربر هنگام ورود",
    help="اگه اسم یا یوزرنیم عضو تازه شامل کلمه‌های لیست بالا باشه، همون لحظه‌ی ورود مجازات میشه.")

# فلود
add("flood_on", "bool", "0", "🌊 ضدفلود روشن")
add("flood_n", "num", "6", "💬 تعداد پیام", lo=2, hi=50, unit="پیام", help="اگه یه نفر تو بازه‌ی زیر این تعداد پیام بده فلود حساب میشه.")
add("flood_s", "num", "8", "⏳ تو چند ثانیه", lo=2, hi=300, unit="ثانیه")
add("flood_rep", "num", "0", "🔁 تکرار یه پیام (۰ = خاموش)", lo=0, hi=20, unit="بار",
    help="اگه یه پیام عیناً این تعداد بار پشت‌سرهم (تو ۶۰ ثانیه) تکرار بشه مجازات میشه. ۰ = خاموش.")

# اخطار
add("warn_max", "num", "3", "⚠️ سقف اخطار", lo=1, hi=20, unit="اخطار")
add("warn_act", "enum", "mute", "⚖️ مجازات رسیدن به سقف", opts=HARD_ACTS)
add("warn_min", "num", "60", "⏱ مدت سکوت (دقیقه)", lo=1, hi=525600, unit="دقیقه")
add("txt_warnmax", "html", "", "متن رسیدن به سقف اخطار", empty_ok=True, ph=PH_PUN,
    help="خالی = خودکار (بر اساس مجازات انتخابی).")

# ضدرید و تازه‌واردها
add("raid_on", "bool", "0", "🚨 ضدرید (ورود دسته‌جمعی) روشن",
    help="اگه تو بازه‌ی کوتاه تعداد زیادی عضو تازه وارد بشن (حمله‌ی ربات/اکانت فیک)، همه‌شون مجازات میشن و ورودی‌های جدید تا پایان مهلت هم همین‌طور. ورودی‌هایی که ادمین اضافه کرده حساب نمیشن.")
add("raid_n", "num", "5", "👥 تعداد ورود مشکوک", lo=2, hi=100, unit="نفر")
add("raid_s", "num", "30", "⏳ تو چند ثانیه", lo=5, hi=600, unit="ثانیه")
add("raid_min", "num", "10", "🛑 مدت حالت ضدرید (دقیقه)", lo=1, hi=1440, unit="دقیقه")
add("raid_act", "enum", "kick", "⚖️ مجازات ورودی‌های مشکوک", opts={"kick": "👢 اخراج", "ban": "⛔️ بن", "mute": "🔇 سکوت"})
add("txt_raid", "html", "🚨 ورود ناگهانی چند نفر شناسایی شد؛ ورودی‌های جدید تا {minutes} دقیقه‌ی دیگه محدود میشن.",
    "متن هشدار ضدرید", ph=PH + "\n<code>{minutes}</code> مدت حالت ضدرید")
add("newbie_min", "num", "0", "🐣 محدودیت تازه‌وارد (دقیقه، ۰ = خاموش)", lo=0, hi=10080, unit="دقیقه",
    help="عضو تازه تا این مدت بعد از ورود فقط می‌تونه پیام متنیِ ساده بده؛ لینک، فوروارد و رسانه‌اش پاک میشه (ضداسپم).")

# خوش‌آمد، خداحافظی، کپچا
add("wl_on", "bool", "0", "👋 خوش‌آمدگویی روشن")
add("txt_welcome", "html", "👋 {mention} به گروه <b>{group}</b> خوش اومدی!", "متن خوش‌آمد",
    ph=PH + "\n<code>{count}</code> تعداد اعضای گروه")
add("wl_ttl", "num", "0", "🕐 حذف خودکار خوش‌آمد (ثانیه، ۰ = نه)", lo=0, hi=86400, unit="ثانیه")
add("wl_prev", "bool", "1", "♻️ پاک‌شدن خوش‌آمد قبلی")
add("bye_on", "bool", "0", "🚪 پیام خداحافظی روشن")
add("txt_bye", "html", "👋 {name} از گروه رفت.", "متن خداحافظی", ph=PH)
add("cap_on", "bool", "0", "🤖 کپچا (تأیید ربات نبودن) روشن",
    help="عضو تازه تا زدن دکمه نمی‌تونه پیام بده؛ اگه تو مهلت نزنه حذف میشه. ربات باید ادمین با دسترسی «محدودکردن اعضا» باشه.")
add("cap_sec", "num", "120", "⏳ مهلت کپچا (ثانیه)", lo=20, hi=3600, unit="ثانیه")
add("cap_act", "enum", "kick", "⚖️ اگه تأیید نکرد", opts={"kick": "👢 اخراج", "ban": "⛔️ بن"})
add("cap_btn", "text", "✅ من ربات نیستم", "🔘 متن دکمه‌ی کپچا", maxlen=40)
add("txt_captcha", "html", "🤖 {mention} برای اینکه ربات نبودنت ثابت بشه، تا {sec} ثانیه‌ی دیگه روی دکمه‌ی زیر بزن؛ وگرنه از گروه حذف میشی.",
    "متن کپچا", ph=PH + "\n<code>{sec}</code> مهلت (ثانیه)")

# جوین اجباری گروه (v24)
add("fj_on", "bool", "0", "📢 جوین اجباری کانال برای اعضای گروه",
    help="عضوی که تو کانال‌های لیست زیر نیست نمیتونه تو گروه پیام بده؛ پیامش پاک میشه و دکمه‌ی عضویت می‌بینه. "
         "ربات باید تو اون کانال‌ها ادمین باشه (برای چک‌کردن عضویت).")
add("fj_chats", "list", "", "📋 کانال‌های اجباری", empty_ok=True,
    help="یوزرنیم کانال‌ها (مثلاً <code>@mychannel</code>) یا آیدی عددی (<code>-1001234567890</code>). با کاما یا خط جدید جدا کن.")
add("fj_btn", "text", "📢 عضویت تو کانال", "🔘 متن دکمه‌ی عضویت", maxlen=40)

# پاسخ خودکار گروه (v24)
add("rep_on", "bool", "0", "💬 پاسخ خودکار گروه روشن")
add("replies", "pairs", "", "📝 لیست پاسخ‌ها", empty_ok=True,
    help="هر خط یه پاسخ: <code>کلمه | متن پاسخ</code> (برای خط جدید تو پاسخ <code>\\n</code> بنویس). "
         "تو گروه هم میشه: <code>افزودن پاسخ کلمه | متن</code> و <code>حذف پاسخ کلمه</code>.")
add("rep_mode", "enum", "word", "🔎 نوع تطبیق", opts={"exact": "کل پیام", "word": "کلمه‌ی کامل", "contains": "شامل (هرجای متن)"})
add("rep_cool", "num", "20", "⏳ فاصله‌ی دو پاسخِ یکسان (ثانیه)", lo=0, hi=3600, unit="ثانیه")
add("rep_del", "num", "0", "🕐 حذف خودکار پاسخ (ثانیه، ۰ = نه)", lo=0, hi=86400, unit="ثانیه")
add("pub_cmds", "bool", "1", "🆔 دستورهای عمومی برای همه (/id و /admins)",
    help="هر عضو میتونه <code>/id</code> («آیدی») و <code>/admins</code> («ادمین‌ها») بزنه.")

# قوانین
add("rules_on", "bool", "1", "📜 پاسخ به /rules و «قوانین»")
add("txt_rules", "html", "", "متن قوانین گروه", empty_ok=True, ph=PH, help="خالی = ربات به /rules جواب نمیده.")

# قفل شبانه و قفل کامل
add("night_on", "bool", "0", "🌙 قفل شبانه روشن",
    help="تو بازه‌ی زیر پیام‌های غیرادمین‌ها پاک میشه (بدون تغییر مجوز گروه).")
add("night_from", "time", "00:00", "🌙 شروع قفل شبانه", help="ساعت به فرمت <code>HH:MM</code> (به وقت ربات).")
add("night_to", "time", "07:00", "☀️ پایان قفل شبانه", help="ساعت به فرمت <code>HH:MM</code>.")
add("night_notice", "bool", "1", "📢 اعلام قفل (حداکثر هر ۱۰ دقیقه)")
add("txt_night", "html", "🌙 قفل شبانه فعاله؛ گروه از {from} تا {to} بسته‌ست.", "متن قفل شبانه",
    ph=PH + "\n<code>{from}</code> شروع | <code>{to}</code> پایان")
add("lockall", "bool", "0", "🔒 قفل کامل گروه (فقط ادمین‌ها)")
add("txt_lockall", "html", "🔒 گروه موقتاً قفله و فقط ادمین‌ها می‌تونن پیام بدن.", "متن قفل کامل", ph=PH)

# معافیت و دستورات
add("ex_admin", "bool", "1", "👮 ادمین‌ها معاف باشن", help="اگه خاموش باشه حتی ادمین‌ها (به‌جز سازنده و اونر ربات) هم قفل‌ها رو رعایت می‌کنن.")
add("cmd_admin", "bool", "1", "⌨️ ادمین‌های گروه دستور مدیریتی بدن",
    help="سکوت، بن، اخطار و ... (اونر ربات همیشه مجازه).")
add("cmd_min", "num", "60", "⏱ مدت پیش‌فرض سکوت دستوری (دقیقه)", lo=1, hi=525600, unit="دقیقه")
add("cmd_del", "bool", "1", "🧽 پاک‌شدن پیام دستور بعد از اجرا")
add("notice_ttl", "num", "20", "🕐 حذف خودکار اعلام‌ها (ثانیه، ۰ = نه)", lo=0, hi=3600, unit="ثانیه")
add("log_on", "bool", "0", "📝 ارسال لاگ مجازات‌ها")
add("log_chat", "chatid", "", "📮 چت لاگ (آیدی عددی گروه/کانال)", empty_ok=True,
    help="ربات باید تو اون چت عضو و مجاز به ارسال باشه. مثال: <code>-1001234567890</code>")
add("owner_report", "bool", "0", "📩 گزارش مجازات‌ها برای اونرها")
add("report_on", "bool", "1", "🚨 دستور گزارش (ریپورت) برای اعضا",
    help="عضو روی پیام ریپلای می‌کنه و می‌نویسه /report یا «ریپورت»؛ ربات ادمین‌ها رو صدا می‌زنه.")
add("txt_report", "html", "🚨 <b>گزارش</b>\n👤 گزارش‌دهنده: {mention}\n🎯 کاربر گزارش‌شده: {target}\n🔗 <a href=\"{link}\">مشاهده‌ی پیام</a>\n👮 {admins}",
    "متن گزارش", ph=PH + "\n<code>{target}</code> منشن کاربر گزارش‌شده | <code>{link}</code> لینک پیام | <code>{admins}</code> منشن ادمین‌ها")
add("adm_panel", "bool", "1", "⚙️ ادمین‌های گروه بتونن تنظیمات رو عوض کنن",
    help="ادمین گروه با نوشتن /settings تو گروه، دکمه‌ی ورود به پنل تنظیمات همون گروه (تو پیوی ربات) رو می‌گیره.")
add("gban_on", "bool", "1", "🚫 بن سراسری فعال",
    help="کاربرهایی که اونر با /gban از همه‌ی گروه‌ها بن کرده، تو هر گروهی که بیان یا پیام بدن بن میشن.")
add("txt_botadd", "html", "🤖 افزودن ربات به گروه ممنوعه؛ ربات حذف شد.", "متن افزودن ربات", ph=PH)

# متن نتیجه‌ی دستورهای ادمین
CMD_TXT = {
    "mute": "🔇 {mention} به مدت {minutes} دقیقه سکوت شد.",
    "mute_forever": "🔇 {mention} برای همیشه سکوت شد.",
    "unmute": "🔊 سکوت {mention} برداشته شد.",
    "ban": "⛔️ {mention} از گروه مسدود شد.",
    "unban": "✅ {mention} از بن خارج شد.",
    "kick": "👢 {mention} از گروه اخراج شد.",
    "warn": "⚠️ {mention} یک اخطار گرفت ({warns}/{max}).\n📝 دلیل: {reason}",
    "unwarn": "✅ یک اخطار {mention} برداشته شد ({warns}/{max}).",
    "resetwarns": "✅ اخطارهای {mention} صفر شد.",
    "approve": "✅ {mention} تأیید شد و از قفل‌ها معافه.",
    "unapprove": "❌ تأیید {mention} برداشته شد.",
}
CMD_LABEL = {"mute": "سکوت", "mute_forever": "سکوت همیشگی", "unmute": "رفع سکوت", "ban": "بن", "unban": "رفع بن", "kick": "اخراج",
             "warn": "اخطار", "unwarn": "حذف اخطار", "resetwarns": "ریست اخطار", "approve": "تأیید (معافیت)", "unapprove": "لغو تأیید"}
for _k, _v in CMD_TXT.items():
    add(f"txt_cmd_{_k}", "html", _v, f"متن دستور «{CMD_LABEL[_k]}»", ph=PH_PUN, cmd=_k)

# ---------------- صفحه‌های پنل ----------------
SLOT = "@txt:"  # «متن اعلام» دسته (متن مجازات فعلی)
PAGES = {
    "lk": ("🔒 قفل‌ها", "هر قفل که روشن باشه، پیام اون نوع از غیرادمین‌ها پاک میشه و طبق «مجازات قفل‌ها» پایین عمل میشه.",
           [k for k, _l, _w in LOCKS] + ["max_len", "max_lines", "max_mention", "max_emoji", "lock_act", "lock_min", "lock_notice", SLOT + "lock"]),
    "link": ("🔗 ضدلینک", "لینک شامل http/https، t.me، لینک‌های مخفی پشت متن و دامنه‌هاییه که تلگرام لینک تشخیص میده؛ با قفل‌های ریزتر برای لینک دعوت، لینک کوتاه، دکمه‌ی لینک‌دار و ....",
             ["lk_link", "link_mode", "lk_invite", "lk_hidden", "lk_short", "lk_linkbtn", "link_bare", "link_own_ok", "link_dl_ok", "link_allow",
              "link_newbie_min", "link_name", "link_act", "link_min", "link_notice", SLOT + "link"]),
    "word": ("🤬 فیلتر کلمات", "کلمه‌های ممنوعه رو بده؛ هر کی ازش استفاده کنه پیامش پاک میشه و مجازات میشه.",
             ["word_on", "words", "word_mode", "word_squash", "word_name", "word_act", "word_min", "word_notice", SLOT + "word"]),
    "flood": ("🌊 ضدفلود", "پیام‌های پشت‌سرهم و تکراری رو مهار می‌کنه.",
              ["flood_on", "flood_n", "flood_s", "flood_rep", "flood_act", "flood_min", "flood_notice", SLOT + "flood"]),
    "warn": ("⚠️ اخطارها", "وقتی مجازات یه دسته «اخطار» باشه یا ادمین /warn بزنه، اخطار ثبت میشه؛ با رسیدن به سقف مجازات سخت‌تر اجرا میشه.",
             ["warn_max", "warn_act", "warn_min", "txt_warnmax"]),
    "join": ("🚨 ضدرید و تازه‌وارد‌ها", "محافظت از گروه تو برابر ورود دسته‌جمعی ربات/اکانت فیک و اسپمرهای تازه‌وارد.",
             ["raid_on", "raid_n", "raid_s", "raid_min", "raid_act", "txt_raid", "newbie_min"]),
    "wl": ("👋 خوش‌آمد و کپچا", "پیام خوش‌آمد/خداحافظی و تأیید ربات‌نبودن اعضای تازه.",
           ["wl_on", "txt_welcome", "wl_ttl", "wl_prev", "bye_on", "txt_bye", "cap_on", "cap_sec", "cap_act", "cap_btn", "txt_captcha", "txt_botadd"]),
    "fj": ("📢 جوین اجباری گروه", "اعضا باید تو کانال‌های لیست عضو باشن تا بتونن پیام بدن.",
           ["fj_on", "fj_chats", "fj_btn", "fj_act", "fj_min", "fj_notice", SLOT + "fj"]),
    "rep": ("💬 پاسخ خودکار گروه", "وقتی عضو یه کلمه‌ی لیست رو بنویسه ربات خودکار جواب میده (مثل «قیمت»، «لینک»، «ساعت کاری»).",
            ["rep_on", "replies", "rep_mode", "rep_cool", "rep_del"]),
    "rules": ("📜 قوانین", "با /rules یا نوشتن «قوانین» تو گروه فرستاده میشه.", ["rules_on", "txt_rules"]),
    "night": ("🌙 قفل شبانه و قفل کامل", "قفل زمان‌بندی‌شده یا فوری: پیام همه‌ی غیرادمین‌ها پاک میشه.",
              ["night_on", "night_from", "night_to", "night_notice", "txt_night", "lockall", "txt_lockall"]),
    "ex": ("🛠 دستورها و لاگ", "معافیت ادمین‌ها، دستورهای مدیریتی، حذف خودکار اعلام‌ها و لاگ.",
           ["ex_admin", "cmd_admin", "cmd_min", "cmd_del", "notice_ttl", "report_on", "txt_report", "adm_panel", "gban_on",
            "log_on", "log_chat", "owner_report", "pub_cmds"]),
    "cmdtxt": ("🧾 متن نتیجه‌ی دستورها", "پیامی که بعد از /mute و /ban و ... فرستاده میشه.",
               [f"txt_cmd_{k}" for k in CMD_TXT]),
}
PAGE_ORDER = ["lk", "link", "word", "flood", "warn", "join", "wl", "fj", "rep", "rules", "night", "ex", "cmdtxt"]
# تنظیم‌هایی که فقط اونر ربات می‌تونه عوض کنه (ادمین گروه تو پنل نمی‌بینه)
OWNER_ONLY = {"owner_report", "adm_panel", "gban_on"}
# حالت‌های آماده (اعمال روی «همه‌ی گروه‌ها» یا یه گروه)
_LK_OFF = {k: "0" for k, _l, _w in LOCKS}
_LK_OFF["lk_link"] = "0"
PRESETS = {
    "strict": ("🔴 سخت‌گیر", {**_LK_OFF, "lk_link": "1", "lk_fwd": "1", "lk_user": "1", "lk_inline": "1", "lk_botadd": "1", "lk_service": "1",
                            "word_on": "1", "flood_on": "1", "raid_on": "1", "newbie_min": "30", "cap_on": "1", "wl_on": "1"}),
    "mid": ("🟡 متوسط", {**_LK_OFF, "lk_link": "1", "lk_fwd": "1", "lk_botadd": "1", "word_on": "1", "flood_on": "1", "raid_on": "1",
                        "newbie_min": "0", "cap_on": "0"}),
    "free": ("🟢 آزاد", {**_LK_OFF, "word_on": "0", "flood_on": "0", "raid_on": "0", "newbie_min": "0", "cap_on": "0",
                        "lockall": "0", "night_on": "0"}),
}
# همه‌ی کلیدهای هر صفحه (برای «بازگشت صفحه به پیش‌فرض»)؛ شامل متن‌های همه‌ی مجازات‌ها


def page_keys(page: str) -> list:
    out = []
    for k in PAGES[page][2]:
        if k.startswith(SLOT):
            cat = k[len(SLOT):]
            out += [f"txt_{cat}_{a}" for a in ACTS]
        else:
            out.append(k)
    return out


# ---------------- خواندن/نوشتن ----------------
def kg(name: str) -> str:
    return f"gm_{name}"


def kc(chat, name: str) -> str:
    return f"gmc:{chat}:{name}"


def raw(chat, name: str) -> str:
    """مقدار مؤثر: تنظیم گروه ← پیش‌فرض کلی ← مقدار اولیه."""
    cache = db.cache
    if chat is not None:
        v = cache.get(kc(chat, name))
        if v is not None:
            return v
    v = cache.get(kg(name))
    if v is not None:
        return v
    return REG[name]["d"]


def overridden(chat, name: str) -> bool:
    return chat is not None and kc(chat, name) in db.cache


def has_global(name: str) -> bool:
    return kg(name) in db.cache


def b(chat, name: str) -> bool:
    return raw(chat, name) == "1"


def s(chat, name: str) -> str:
    return raw(chat, name)


def i(chat, name: str) -> int:
    try:
        return int(float(raw(chat, name)))
    except (TypeError, ValueError):
        try:
            return int(float(REG[name]["d"]))
        except (TypeError, ValueError):
            return 0


def pairs(chat, name: str) -> list:
    """[(کلمه، متن)] از تنظیم نوع pairs (هر خط «کلمه|متن»؛ خط جدید داخل متن = U+2028)."""
    out = []
    for ln in raw(chat, name).split("\n"):
        if "|" in ln:
            k, v = ln.split("|", 1)
            if k.strip() and v.strip():
                out.append((k.strip(), v.replace("\u2028", "\n").strip()))
    return out


def pair_line(k: str, v: str) -> str:
    return f"{k.strip().replace('|', ' ')}|{v.strip().replace(chr(13), '').replace(chr(10), chr(0x2028))}"


def lst(chat, name: str) -> list:
    return [w.strip() for w in raw(chat, name).split("\n") if w.strip()]


async def put(chat, name: str, value: str):
    await db.set(kc(chat, name) if chat is not None else kg(name), value)


async def drop(chat, name: str):
    """برگشت به پیش‌فرض (برای گروه = ارث‌بری از پیش‌فرض کلی)."""
    await db.unset(kc(chat, name) if chat is not None else kg(name))


def overrides_of(chat) -> list:
    pre = f"gmc:{chat}:"
    return [k[len(pre):] for k in list(db.cache) if k.startswith(pre)]


async def drop_many(chat, names):
    for n in names:
        await drop(chat, n)
