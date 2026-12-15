import json
import math
import time

import aiosqlite

from config import DB_PATH, DEFAULT_SOURCE
import timing
from routes import DEFAULT_ROUTES
from utils import norm_text

DEFAULT_DOMAINS = (
    "instagram.com,instagr.am,tiktok.com,youtube.com,youtu.be,twitter.com,x.com,"
    "facebook.com,fb.watch,pinterest.com,pin.it,spotify.com,spotify.link,soundcloud.com,"
    "snapchat.com,threads.net,reddit.com,redd.it,likee.video,twitch.tv,vimeo.com,dailymotion.com,"
    "soundcloud.app.goo.gl,bandcamp.com,streamable.com"
)

DEFAULTS = {
    # ---- عمومی ----
    "bot_name": "ربات دانلودر امیر",
    "source_bot": DEFAULT_SOURCE,
    "enabled": "1",
    "domains": DEFAULT_DOMAINS,
    "cooldown": "8",
    "del_link": "0",
    "reply_pv": "1",
    # ---- متن‌ها ----
    "pv_welcome": (
        "سلام {mention} 👋\n\n"
        "{animationtext}خوش اومدی به {botname} 🌹\nلینکتو بفرست تا برات دانلود کنم 🚀{/animationtext}"
    ),
    "group_welcome": (
        "✅ <b>{botname}</b> با موفقیت نصب شد!\n\n"
        "{animationtext}🚀 لینک اینستاگرام، تیک‌تاک، یوتیوب و ... رو بفرست تا برات دانلود کنم ✨{/animationtext}"
    ),
    "group_warn": "⚠️ <b>توجه:</b> برای اینکه لینک‌های گروه رو ببینم، منو <b>ادمین</b> کن.",
    "help_text": (
        "📖 <b>راهنمای {botname}</b>\n\n"
        "🔗 لینک پست، ریل، ویدیو یا آهنگ رو بفرست تا مدیا رو برات بفرستم.\n"
        "🎬 برای بعضی لینک‌ها (مثل یوتیوب) کیفیت یا فرمت دانلود رو خودت انتخاب می‌کنی.\n\n"
        "🌐 <b>پلتفرم‌های پشتیبانی‌شده:</b>\n<blockquote expandable>{platforms}</blockquote>\n\n"
        "👥 تو گروه هم اضافه‌م کن و لینک بفرستید (بهتره ادمین باشم)."
    ),
    "pv_photo": "",
    "group_photo": "",
    "footer": "",
    # ---- پیام‌های سیستمی ----
    "msg_nolink": "🔗 یه لینک معتبر بفرست.\nبرای دیدن پلتفرم‌های پشتیبانی‌شده /help",
    "msg_off": "🔴 ربات موقتاً خاموشه.",
    "msg_ban": "🚫 دسترسی شما محدود شده.",
    "msg_wait": "⏱ لطفاً {sec} ثانیه دیگه صبر کن.",
    "msg_join": "🔒 برای استفاده از ربات اول تو کانال(های) زیر عضو شو:",
    "msg_fail": "❌ نتونستم این لینک رو دانلود کنم.\nلینک رو چک کن و دوباره امتحان کن.",
    "msg_toobig": "❌ حجم فایل بیشتر از {mb} مگابایته و تلگرام اجازه‌ی ارسالش رو به ربات نمیده.",
    "msg_error": "❌ خطایی پیش اومد؛ چند لحظه‌ی دیگه دوباره امتحان کن.",
    "msg_notyours": "⛔️ این دکمه‌ها برای کسیه که لینک رو فرستاده.",
    "msg_expired": "⌛️ این انتخاب منقضی شده؛ لینک رو دوباره بفرست.",
    # ---- انیمیشن تایپ ----
    "typing_on": "1",
    "cursor": "▌",
    "type_delay": "0.8",
    "type_frames": "14",
    # ---- لودینگ «در حال دریافت از سرور» ----
    "load_text": "⏳ در حال دریافت از سرور {anim}",
    # --- بخش +۱۸ (پیش‌فرض خاموش) ---
    "adult_on": "0", "adult_groups": "0", "adult_age_gate": "1", "adult_btn_on": "1", "adult_big": "1",
    "adult_max_h": "720", "adult_max_mb": "500",
    "adult_domains": "pornhub.com,xvideos.com,xnxx.com,xhamster.com,redtube.com,youporn.com,spankbang.com,eporner.com",
    "adult_btn_text": "🔞 دانلود +۱۸", "adult_btn_color": "red",
    "adult_load_text": "🔞 در حال دریافت ویدیو از سایت {anim}",
    # انتخاب کیفیت قبل از دانلود +۱۸ (دکمه‌ها؛ رنگ هر کیفیت از پنل)
    "adult_q_pick": "1", "adult_q_tpl": "{label}",
    "adult_q_hint": "🎬 <b>کیفیت ویدیو رو انتخاب کن</b>\n👇 هر چی بالاتر باشه حجمش بیشتره",
    "aqc_360": "blue", "aqc_480": "blue", "aqc_720": "green", "aqc_1080": "red", "aqc_other": "none",
    "adult_welcome": ("🔞 <b>بخش دانلود +۱۸</b>\n\nلینک ویدیو رو از یکی از سایت‌های زیر بفرست تا مستقیم دانلودش کنم.\n\n"
                      "🌐 <b>سایت‌های پشتیبانی‌شده:</b>\n{sites}\n\n⚠️ فقط برای افراد بالای ۱۸ سال."),
    "adult_age_text": "🔞 <b>آیا سن شما ۱۸ سال و بالاتر است؟</b>\nاطمینان دارید که این محتوا دانلود شود؟",
    # دو سؤال سن جدا: ۱) بعد از فرستادن لینک (دانلود) ۲) موقع زدن دکمه‌ی راهنما ۳) ورود به بخش (/adult یا دکمه‌ی بخش)
    "adult_help_age_gate": "1",
    "adult_help_age_text": "🔞 <b>این بخش فقط برای افراد بالای ۱۸ سال است.</b>\nآیا ۱۸ سال دارید و می‌خواهید راهنمای دانلود را ببینید؟",
    "adult_enter_age_text": "🔞 <b>بخش +۱۸ فقط برای افراد بالای ۱۸ سال است.</b>\nآیا ۱۸ سال یا بیشتر دارید؟",
    "adult_cache_on": "1",    # لینکِ تکراری: همون ویدیوی قبلی (بدون پرسیدن کیفیت) مستقیم فرستاده بشه
    "adult_help_on": "1", "adult_help_btn_text": "📖 راهنمای دانلود +۱۸", "adult_help_btn_color": "blue",
    "adult_help_text": ("🔞 <b>راهنمای دانلود محتوای +۱۸</b>\n"
                        "\n"
                        "1️⃣ لینک ویدیو رو از یکی از سایت‌های زیر بفرست.\n"
                        "2️⃣ سنت رو تأیید کن (باید ۱۸ سال یا بیشتر داشته باشی).\n"
                        "3️⃣ کیفیت دلخواه رو از دکمه‌ها انتخاب کن (کنار هر دکمه حجم نوشته شده).\n"
                        "4️⃣ ویدیو به‌صورت قابل‌پخش (mp4) برات ارسال میشه.\n"
                        "\n"
                        "🌐 <b>سایت‌های پشتیبانی‌شده:</b>\n"
                        "<blockquote expandable>{sites}</blockquote>\n"
                        "\n"
                        "⚠️ فقط برای افراد بالای ۱۸ سال."),
    "adult_age_owner": "1",   # تأیید سن از اونر هم پرسیده بشه (برای تست؛ خاموش = اونر معاف)
    "adult_age_every": "1",   # تأیید سن «هر بار» که کاربر لینک +۱۸ می‌فرسته (خاموش = فقط بار اول)
    "adult_yes_text": "✅ بله، ۱۸ سال دارم", "adult_no_text": "❌ خیر",
    "adult_yes_color": "green", "adult_no_color": "red",
    "notify_dl": "1",         # گزارش هر دانلودِ کاربران تو پیوی برای اونر (آیدی، اسم، یوزرنیم، لینک)
    "adult_off_text": "🚫 این بخش فعلاً غیرفعاله.",
    "adult_pv_text": "🔒 این بخش فقط تو پیوی ربات فعاله.",
    "load_frames": "▫️▫️▫️|◾️▫️▫️|◾️◾️▫️|◾️◾️◾️",
    "load_interval": "2",
    "load_speed_grp": "0",   # سرعت لودینگ پنل تو گروه‌ها هم اعمال بشه؟ (خاموش = سرعت پیش‌فرض)
    # ---- دکمه‌ها ----
    "show_btns": "1",
    "bi_add_on": "1", "bi_add_text": "➕ افزودن ربات به گروه", "bi_add_color": "green",
    "bi_help_on": "1", "bi_help_text": "📖 راهنما", "bi_help_color": "blue",
    "bi_panel_text": "🎛 پنل مدیریت", "bi_panel_color": "red",
    # دکمه‌ی «راهنمای دانلود موزیک» (زیر بقیه‌ی راهنماها؛ متن/رنگ/نمایش و متن راهنما از پنل)
    "bi_mhelp_on": "1", "bi_mhelp_text": "🎵 راهنمای دانلود موزیک", "bi_mhelp_color": "blue",
    "music_guide_text": (
        "🎵 <b>راهنمای دانلود موزیک</b>\n"
        "\n"
        "🔎 <b>۱) جستجوی اسم آهنگ</b>\n"
        "بعد از دستور {commands} اسم آهنگ یا خواننده رو بنویس؛ مثلاً:\n"
        "<code>/search gole khashkhash</code>\n"
        "تو پیوی ربات لازم نیست دستور بزنی؛ فقط اسم آهنگ رو بفرست.\n"
        "یه لیست دکمه‌ای میاد؛ روی آهنگ دلخواهت بزن تا دانلود و برات ارسال بشه.\n"
        "\n"
        "🎧 <b>۲) شناسایی آهنگ</b>\n"
        "یه <b>لینک / ویدیو / ویس / فایل آهنگ</b> بفرست (یا روش ریپلای کن و {commands} بزن) تا اسم آهنگ رو پیدا کنم و دانلودش کنم.\n"
        "\n"
        "⚡ <b>۳) حالت اینلاین</b>\n"
        "تو هر چتی بنویس: <code>{botusername} اسم آهنگ</code>\n"
        "\n"
        "📡 <b>منبع‌ها:</b> {sources}"
    ),
    # چیدمان دکمه‌های منوی شروع (ترتیب + کنار هم/ردیف جدا)؛ از پنل ← ظاهر و متن‌ها ← دکمه‌ها ← چیدمان منوی شروع
    "start_layout": json.dumps([
        {"id": "add", "same": 0}, {"id": "help", "same": 0}, {"id": "lang", "same": 1},
        {"id": "adult_help", "same": 0}, {"id": "mhelp", "same": 0}, {"id": "adult", "same": 0},
        {"id": "panel", "same": 0}, {"id": "custom", "same": 0},
    ]),
    "lang_btn_color": "blue",                         # رنگ دکمه‌ی «🌐 زبان»
    "join_btn_color": "green", "join_ch_color": "blue", "join_ch_tpl": "📢 {title}",   # جوین اجباری: دکمه‌ی «عضو شدم»، دکمه‌ی کانال‌ها
    "sp_cancel_color": "red",                         # رنگ دکمه‌ی «لغو» پلی‌لیست اسپاتیفای
    "music_search_btn": "🔍",                         # متن دکمه‌ی جستجوی کنار «متن آهنگ»
    "ln_fa": "", "ln_en": "", "ln_ru": "", "ln_ar": "",   # متن دکمه‌ی هر زبان (خالی = 🇮🇷 فارسی و ...)
    # ---- ⚔️ دوئل: متن‌ها و دکمه‌ها (برای هر زبان جدا قابل‌ویرایش) ----
    "duel_b_join": "✋ شرکت می‌کنم", "duel_b_go": "▶️ شروع", "duel_b_cancel": "❌ لغو",
    "duel_b_accept": "✅ قبول", "duel_b_decline": "❌ رد",
    "duel_c_join": "green", "duel_c_go": "blue", "duel_c_cancel": "red", "duel_c_accept": "green", "duel_c_decline": "red",
    "duel_lobby": ("⚔️ <b>دوئل {emoji} {game}</b>\n{creator} دوئل رو باز کرد! هر کی می‌خواد شرکت کنه دکمه‌ی ✋ رو بزنه.\n\n"
                   "👥 <b>بازیکن‌ها ({n}/{max}):</b>\n{players}\n\n⏳ حداقل ۲ نفر لازمه؛ {secs} ثانیه‌ی دیگه خودکار شروع میشه."),
    "duel_invite": ("⚔️ <b>دوئل {emoji} {game}</b>\n{creator} {target} رو به دوئل دعوت کرد!\n"
                    "{target}، قبول می‌کنی؟ ({secs} ثانیه وقت داری)"),
    "duel_started": "⚔️ <b>دوئل {emoji} {game} شروع شد!</b>\nبه ترتیب پرتاب می‌کنن:\n{players}",
    "duel_retie": "{board}\n\n🤝 مساوی شد! فقط {players} دوباره می‌اندازن...",
    "duel_nowin": "{board}\n\n🤝 بعد از {rounds} دور هم مساوی موندین؛ این دوئل برنده نداشت!",
    "duel_pv": "⚔️ دوئل فقط تو گروه کار می‌کنه؛ منو تو یه گروه اضافه کن و با دوستات دوئل کنین 😉",
    "duel_busy": "⏳ چند تا دوئل باز تو این گروه هست؛ یکم صبر کن تموم شه.",
    "duel_expired": "⌛ دوئل منقضی شد؛ کسی شرکت نکرد.",
    "duel_cancelled": "❌ دوئل لغو شد.",
    "duel_declined": "❌ {user} دوئل رو رد کرد.",
    "duel_crash": "⚠️ دوئل وسط کار خطا خورد؛ دوباره امتحان کنین.",
    "duel_p_over": "⌛ این دوئل تموم شده یا منقضی شده.",
    "duel_p_nocancel": "⛔️ فقط سازنده‌ی دوئل می‌تونه لغوش کنه.",
    "duel_p_notyou": "⛔️ این دعوت برای تو نیست.",
    "duel_p_in": "✅ تو تو لیستی!",
    "duel_p_full": "👥 ظرفیت پره!",
    "duel_p_joined": "✋ ثبت شدی!",
    "duel_p_nostart": "⛔️ فقط سازنده می‌تونه شروع کنه.",
    "duel_p_min2": "👥 حداقل ۲ نفر لازمه!",
    # ---- دکمه‌های کیفیت (یوتیوب و ...) ----
    "qc_360": "blue", "qc_480": "blue", "qc_720": "green", "qc_1080": "red",
    "qc_audio": "green", "qc_other": "none",
    "qc_sub_inherit": "1", "qc_sub": "blue", "qc_back": "none",   # دکمه‌های منوی بعدی (زبان صدا و ...) و Back
    "q_clean": "0",
    "q_tpl": "{label}",
    "q_big_mb": "0",
    "q_big_mark": "⏳",
    "q_huge_mb": "0",
    "q_huge_mark": "🔴",
    "q_unk_mark": "0",
    "q_keep": "0",
    "q_owner_only": "1",
    "choice_hint": "👇 کیفیت یا فرمت مورد نظرت رو انتخاب کن",
    "choice_hint_sub": "👇 زبان مورد نظر را انتخاب کنید",   # متن بالای منوی بعدی (زبان صدا و ...)
    # ---- کپشن مدیا ----
    "caption_style": "",
    "show_caption": "1",
    # ---- فایل حجیم (بالای ۵۰MB) ----
    "big_files": "1",
    "msg_relay": "📤 فایل حجیمه؛ در حال ارسال... (ممکنه چند لحظه طول بکشه)",
    # ---- مسیر دانلود، صبر و دانلود مستقیم ----
    "cookies_b64": "",              # کوکی Netscape (base64) که اونر از پنل گذاشته؛ اولویت با اونه
    "routes": DEFAULT_ROUTES,          # هر خط: دامنه = موتور۱, موتور۲ (source | @بات | direct)
    "fallback_direct": "1",            # اگه بات منبع نشد/دیر کرد، خودِ ربات مستقیم دانلود کنه
    "slow_after": "25",                # بعد از چند ثانیه متن «سنگینه، صبر کن» نشون داده بشه (۰ = خاموش)
    "direct_max_h": "720",             # حداکثر کیفیت دانلود مستقیم (ارتفاع تصویر)
    "direct_max_mb": "1500",           # حداکثر حجم دانلود مستقیم
    "direct_cache_on": "1",            # لینک/آهنگ تکراری مستقیم با file_id فرستاده بشه
    "direct_q_on": "1",                # دانلود مستقیم: اگه لینک چند کیفیت داشت دکمه‌ی انتخاب کیفیت (تک‌کیفیت = بدون سؤال)
    "direct_q_skip": "instagram.com,instagr.am,tiktok.com,pinterest.com,pin.it,snapchat.com,threads.net,likee.video,soundcloud.com,bandcamp.com,music.youtube.com",  # سایت‌های تک‌کیفیت: بدون بررسی
    "direct_audio_domains": "soundcloud.com,music.youtube.com,bandcamp.com",  # این سایت‌ها همیشه mp3 میشن
    "sp_max_tracks": "50",             # حداکثر آهنگ یه پلی‌لیست/آلبوم اسپاتیفای
    "msg_timeout": "⌛️ سرور مبدأ برای این لینک خیلی دیر جواب داد و نتونستم دانلودش کنم.\nچند دقیقه دیگه دوباره امتحان کن.",
    "msg_slow": "⏳ این لینک سنگینه (مثلاً ویدیوی یوتیوب)؛ هنوز دارم کار می‌کنم، لطفاً صبور باش... {anim}",
    "msg_fallback": "🔁 از منبع اصلی نشد؛ دارم از راه دیگه دانلودش می‌کنم... {anim}",
    "direct_load_text": "⏳ در حال دانلود مستقیم {anim}",
    "msg_unsupported": "❌ این نوع لینک پشتیبانی نمیشه (مثلاً صفحه‌ی اصلی یا پروفایل).\nلینک خودِ پست یا ویدیو رو بفرست.",
    "msg_login": "🔐 این محتوا الان قابل دانلود نیست (سایت درخواست سرور رو بلاک کرده).\nبعداً دوباره امتحان کن.",
    "msg_private": "🔒 این محتوا خصوصیه یا فقط برای اعضاست و قابل دانلود نیست.",
    "msg_unavailable": "🚫 این ویدیو/پست دیگه در دسترس نیست (حذف شده، خصوصی شده یا تو کشور سرور بلاکه).",
    "msg_upcoming": "⏳ این پخش زنده/پریمیر هنوز شروع نشده؛ بعد از شروع لینک رو دوباره بفرست.",
    "msg_flood": "⏳ تلگرام موقتاً سرعت ارسال ربات رو محدود کرده (شلوغیه).\nیکی دو دقیقه دیگه همین لینک رو دوباره بفرست.",
    "msg_sp_progress": "🎵 <b>{i}/{n}</b>\n{title}\n{anim}",
    "msg_sp_done": "✅ {ok} از {n} آهنگ ارسال شد.",
    "sp_cancel_text": "⛔️ لغو",
    # ---- پاسخ خودکار ----
    "autoreply_on": "1",
    "ar_cooldown": "10",
    # ---- حالت جق (انیمیشن ادیت‌شونده؛ کلمه‌ها قابل خاموش/روشن) ----
    "jagh_on": "1",
    "jagh_triggers": json.dumps([{"w": "جق", "on": 1}, {"w": "kocok", "on": 1}], ensure_ascii=False),
    "jagh_mode": "word",          # word = کلمه‌ی کامل هرجای جمله | contains = داخل هر کلمه | exact = کل پیام
    "jagh_scope": "all",          # all | grp | pv
    "jagh_frames": "8✊===D|8=✊==D|8==✊=D|8===✊D|8===✊D💦|8==✊=D💦💦|8✊===D💦💦💦💦",
    "jagh_delay": "0.7",          # ثانیه بین فریم‌ها
    "jagh_group_delay": "1.0",    # کف فاصله‌ی فریم‌ها تو گروه (ثانیه)
    "jagh_cooldown": "5",         # فاصله‌ی حداقلی بین دو اجرا در هر چت (ثانیه)
    "jagh_final_on": "1",         # متن بعد از انیمیشن
    "jagh_final": "اخ کیروم شیکس",
    "jagh_final_append": "0",     # 0 = جایگزین آخرین فریم | 1 = زیر آخرین فریم اضافه بشه
    # ---- بازی‌ها (تاس، دارت، فوتبال، ...) ----
    "games_on": "1",
    "games_win_text": "{username} تو برنده شدی! 🎉",   # {username} {mention} {name} {id} {value} {game} {emoji} {group}
    "games_lose_text": "",                              # خالی = برای باخت چیزی نگه
    "games_mode": "exact",                              # exact = کل پیام | word = کلمه‌ی کامل هرجا | contains = داخل هر کلمه
    "games_scope": "all",                               # all | grp | pv
    "games_cooldown": "10",                             # فاصله‌ی دو بازی یک نفر تو یک چت (ثانیه)
    "duel_on": "1",                                     # دوئل دونفره/چندنفره (ریپلای + «دوئل تاس» ...)
    "duel_max_players": "6",                            # حداکثر بازیکن دوئل چندنفره
    "duel_join_secs": "45",                             # مهلت پیوستن؛ بعدش با ≥۲ نفر خودکار شروع میشه
    "duel_win_text": "🏆 {username} برنده‌ی دوئل {emoji} {game} شد!",
    "games_delay": "4",                                 # صبر قبل از اعلام نتیجه تا انیمیشن تموم شه (ثانیه)
    # ---- 💾 بکاپ خودکار دیتابیس تو Saved Messages (برای هاست‌های بدون Volume) ----
    "backup_tg_on": "1",         # (v21: پیش‌فرض روشن) بکاپ خودکار تو تلگرام؛ بدون Volume بعد از هر دیپلوی کاربران/گروه‌ها/کانال‌ها از همین برمی‌گردن
    "backup_tg_min": "10",         # هر چند دقیقه (فقط اگه چیزی عوض شده باشه)؛ گروه/کاربر جدید جدا و سریع (~۳۰ ثانیه بعد) بکاپ میشه
    "backup_tg_chat": "",          # مقصد بکاپ: خالی = Saved Messages؛ یا @یوزرنیم / آیدی عددی چت یا کانال خصوصی که یوزربات عضوشه
    "backup_tg_keep": "3",         # چند نسخه‌ی آخر نگه داشته بشه
    # ---- 🎵 آهنگ‌یاب (جستجو، شناسایی از لینک/ویدیو/ویس، حالت اینلاین) ----
    "music_on": "1",
    "music_inline_on": "1",        # حالت اینلاین (@بات اسم آهنگ)؛ تو BotFather هم باید /setinline روشن باشه
    "music_recog_on": "1",         # شناسایی آهنگ از لینک / ویدیو / ویس / آهنگ
    "music_auto_pv": "1",          # تو پیوی: هر ویدیو/ویس/آهنگی که بفرستن خودکار شناسایی بشه (تو گروه فقط با /search)
    "music_pv_text": "1",          # تو پیوی: متن ساده (بدون دستور) = جستجوی آهنگ
    "music_recog_btn": "1",        # دکمه‌ی «شناسایی آهنگ» زیر ویدیوهایی که ربات دانلود می‌کنه
    "music_audio_btn": "1",        # دکمه‌ی «دریافت صدای ویدیو» (مخصوصاً وقتی آهنگ پیدا نشد)
    "music_owner_only": "0",       # دکمه‌های لیست فقط برای کسی که درخواست داده
    "music_scope": "all",          # all | pv | grp
    "music_src_yt": "1", "music_src_sc": "1", "music_src_sp": "1", "music_src_dz": "1",
    "music_count": "8",            # تعداد دکمه تو هر صفحه‌ی لیست
    "music_total": "24",           # حداکثر کل نتایج
    "music_inline_count": "15",    # حداکثر نتیجه تو حالت اینلاین
    "music_max_min": "15",         # آهنگ‌های طولانی‌تر از این (دقیقه) تو لیست نیان (۰ = خاموش)
    "music_cd": "5",               # فاصله‌ی دو جستجو/شناسایی هر کاربر (ثانیه)
    "music_cmds": "search,music",  # دستورهایی که لیست رو باز می‌کنن (بدون /، با کاما)
    "music_btn_tpl": "{title} — {artist}",   # {title} {artist} {dur} {src} {icon}
    "music_c_yt": "red", "music_c_sc": "blue", "music_c_sp": "green", "music_c_dz": "blue",
    "music_c_more": "none", "music_c_prev": "none", "music_c_audio": "green", "music_c_recog": "blue", "music_c_dl": "green",
    "music_auto_send": "1",        # شناسایی موفق: کارت اطلاعات + دکمه‌ها + خودِ آهنگ مستقیم (خاموش = فقط لیست)
    "music_c_google": "none", "music_c_ytm": "none", "music_c_spotify": "none",
    "music_c_artist": "blue", "music_c_wrong": "red", "music_c_lyrics": "blue", "music_c_search": "none",
    "music_t_google": "Google", "music_t_ytm": "YouTube Music", "music_t_spotify": "Spotify",
    "music_card_text": "<code>{title} — {artist}</code>",
    "music_artist_btn": "🔍 جستجو بر اساس خواننده",
    "music_wrong_btn": "❌ آهنگ اشتباهه ❌",
    "music_lyrics_btn": "🔤 متن آهنگ",
    "music_help_ttl": "0",         # ثانیه تا حذف متن راهنما (وقتی /search بدون چیزی زده شد)؛ ۰ = پاک نشه
    "music_err_ttl": "15",         # ثانیه تا حذف پیام خطای آهنگ‌یاب (دانلود نشد، پیدا نشد، ...)؛ ۰ = پاک نشه
    "music_search_text": "🔍 <b>در حال جستجو</b> {anim}",
    "music_recog_text": "🎧 <b>در حال شناسایی آهنگ</b> {anim}",
    "music_dl_text": "⏳ <b>در حال دانلود آهنگ</b> {anim}",
    "music_list_text": "🎵 <b>نتایج برای:</b> {q}\n👇 روی اسم آهنگ بزن تا دانلود و برات بفرستم",
    "music_found_text": "✅ <b>آهنگ شناسایی شد</b>\n🎵 {title}\n👤 {artist}\n\n👇 از لیست زیر یکی رو بزن تا دانلود بشه",
    "music_found_nolist": "✅ <b>آهنگ شناسایی شد</b>\n🎵 {title}\n👤 {artist}\n\n😕 ولی نسخه‌ی قابل‌دانلودش رو پیدا نکردم.",
    "music_notfound_text": "😕 <b>آهنگ پیدا نشد.</b>\nشاید صدای آهنگ تو ویدیو کم بود یا آهنگ ناشناخته‌ست.",
    "music_noquery_text": ("🎵 اسم آهنگ رو بعد از دستور بنویس.\nمثال: <code>/search gole khashkhash</code>\n\n"
                           "یا روی یه <b>لینک / ویدیو / ویس / آهنگ</b> ریپلای کن و <code>/search</code> بزن تا آهنگشو پیدا کنم."),
    "music_nores_text": "😕 چیزی برای «{q}» پیدا نکردم.",
    "music_fail_text": "❌ نتونستم «{title}» رو دانلود کنم؛ یکی دیگه رو امتحان کن.",
    "music_blocked_text": "🔐 این آهنگ الان قابل دانلود نیست (سایت درخواست سرور رو بلاک کرده).\nبعداً دوباره امتحان کن یا آهنگ دیگه‌ای رو بزن.",
    "music_unavail_text": "⚠️ شناسایی آهنگ الان روی این ربات فعال نیست.",
    "music_noaudio_text": "🔇 تو این فایل/لینک صدایی پیدا نکردم.",
    "music_toobig_text": "⚠️ حجم فایل بیشتر از ۲۰ مگابایته و تلگرام اجازه‌ی خوندنش رو به ربات نمیده.",
    "music_more_btn": "➕ بیشتر", "music_prev_btn": "⬅️ قبلی",
    "music_audio_btn_text": "🎧 دریافت صدای ویدیو",
    "music_recog_btn_text": "🎵 شناسایی آهنگ",
    "music_dl_btn_text": "⬇️ دانلود",
    "music_inline_hint": "🎵 اسم آهنگ رو بنویس",
    "music_inline_hint_desc": "مثلاً: gole khashkhash",
    # ---- محدودیت‌ها و هشدارها ----
    "daily_limit": "0",
    "msg_limit": "🚫 سقف دانلود ۲۴ ساعته‌ات ({n}) پر شده؛ بعداً دوباره امتحان کن.",
    "owner_alerts": "1",
    "notify_start": "1",        # گزارش استارتِ کاربران تو پیوی برای اونر
    "notify_new_only": "0",     # فقط کاربران جدید گزارش بشن
    "notify_group_add": "1",    # گزارش اضافه‌شدن بات به گروه
    # ---- زبان‌ها ----
    "lang_on": "1",          # انتخاب زبان موقع استارت/اضافه‌شدن به گروه
    "lang_default": "fa",
    "lang_fa": "1", "lang_en": "1", "lang_ru": "1", "lang_ar": "1",
    "lc_fa": "green", "lc_en": "blue", "lc_ru": "red", "lc_ar": "green",   # رنگ دکمه‌ی هر زبان
    "lang_btn_on": "1",      # دکمه‌ی «🌐 زبان» زیر پیام خوش‌آمد
    "edit_lang": "fa",       # زبانی که پنل الان داره متن‌هاش رو ویرایش می‌کنه
    "lang_pick_text": (
        "🌐 <b>زبان خود را انتخاب کنید</b>\n<b>Choose your language</b>\n"
        "<b>Выберите язык</b>\n<b>اختر لغتك</b>"
    ),
}
OLD_DEFAULTS = {"adult_help_text": '🔞 <b>راهنمای دانلود محتوای +۱۸</b>\n\n1️⃣ لینک ویدیو رو از یکی از سایت\u200cهای زیر بفرست.\n2️⃣ سنت رو تأیید کن (باید ۱۸ سال یا بیشتر داشته باشی).\n3️⃣ کیفیت دلخواه رو از دکمه\u200cها انتخاب کن (کنار هر دکمه حجم نوشته شده).\n4️⃣ ویدیو به\u200cصورت قابل\u200cپخش (mp4) برات ارسال میشه.\n\n🌐 <b>سایت\u200cهای پشتیبانی\u200cشده:</b>\n{sites}\n\n⚠️ فقط برای افراد بالای ۱۸ سال.'}  # اگه ذخیره‌شده‌ی دیتابیس دقیقاً همین متن قدیمیه، به پیش‌فرض جدید (نقل‌قول جمع‌شده) برمی‌گرده
OLD_DEFAULTS.update({  # v17 → v18: پیش‌فرض‌های قدیمیِ مسیرها/دامنه‌ها (فقط اگه اونر دستشون نزده، با پیش‌فرض جدید جایگزین میشن)
    "routes": "x.com = direct, source\ntwitter.com = direct, source\nspotify.com = direct\nspotify.link = direct",
    "domains": ("instagram.com,instagr.am,tiktok.com,youtube.com,youtu.be,twitter.com,x.com,"
                "facebook.com,fb.watch,pinterest.com,pin.it,spotify.com,spotify.link,soundcloud.com,"
                "snapchat.com,threads.net,reddit.com,redd.it,likee.video,twitch.tv,vimeo.com,dailymotion.com"),
})
for _k, _v in timing.defaults().items():  # همه‌ی timeout/وقفه‌ها (قابل‌ویرایش از پنل)
    DEFAULTS.setdefault(_k, _v)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, username TEXT, joined INTEGER,
  banned INTEGER DEFAULT 0, downloads INTEGER DEFAULT 0, active INTEGER DEFAULT 1, lang TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, type TEXT, added INTEGER,
  active INTEGER DEFAULT 1, enabled INTEGER DEFAULT 1, downloads INTEGER DEFAULT 0, lang TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS btns(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, url TEXT, style TEXT,
  scope TEXT DEFAULT 'all', pos INTEGER DEFAULT 0, same_row INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS channels(id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT, title TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS dl(ts INTEGER, user_id INTEGER, platform TEXT, ok INTEGER, chat_id INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_dl_user_ts ON dl(user_id, ts);
CREATE INDEX IF NOT EXISTS idx_dl_ts ON dl(ts);
CREATE TABLE IF NOT EXISTS scheduled(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, target TEXT, owner INTEGER,
  mids TEXT, sel TEXT DEFAULT '[]', status TEXT DEFAULT 'pending', created INTEGER);
CREATE TABLE IF NOT EXISTS adult_cache(k TEXT PRIMARY KEY, file_id TEXT, kind TEXT, title TEXT, duration INTEGER,
  width INTEGER, height INTEGER, size INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS live_msgs(chat_id INTEGER, message_id INTEGER, ts INTEGER, PRIMARY KEY(chat_id, message_id));
CREATE TABLE IF NOT EXISTS group_members(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, ts INTEGER,
  PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS game_log(ts INTEGER, chat_id INTEGER, user_id INTEGER, gid TEXT, value INTEGER, win INTEGER);
CREATE INDEX IF NOT EXISTS idx_game_log_ts ON game_log(ts);
CREATE INDEX IF NOT EXISTS idx_game_log_chat ON game_log(chat_id, ts);
CREATE TABLE IF NOT EXISTS music_res(token TEXT PRIMARY KEY, data TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS quiz_bank(id INTEGER PRIMARY KEY AUTOINCREMENT, q TEXT, opts TEXT, ans INTEGER, expl TEXT DEFAULT '',
  active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS autoreplies(id INTEGER PRIMARY KEY AUTOINCREMENT, words TEXT, kind TEXT, file_id TEXT,
  text TEXT, mode TEXT DEFAULT 'word', scope TEXT DEFAULT 'all', animate INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS gm_users(chat_id INTEGER, user_id INTEGER, warns INTEGER DEFAULT 0, approved INTEGER DEFAULT 0,
  joined INTEGER DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS gm_gban(user_id INTEGER PRIMARY KEY, reason TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS gm_pending(chat_id INTEGER, user_id INTEGER, mid INTEGER, deadline INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS gm_log(ts INTEGER, chat_id INTEGER, user_id INTEGER, cat TEXT, act TEXT);
CREATE INDEX IF NOT EXISTS idx_gm_log_ts ON gm_log(ts);
"""


class DB:
    def __init__(self):
        self.c = None
        self.cache = {}
        self.ar = []  # پاسخ‌های خودکار (کش حافظه)
        self.fresh = 0.0  # زمان آخرین کاربر/گروه/کانال «جدید» (برای بکاپ سریع)

    async def init(self):
        self.c = await aiosqlite.connect(DB_PATH)
        try:
            await self.c.execute("PRAGMA journal_mode=WAL")
            await self.c.execute("PRAGMA synchronous=NORMAL")
        except Exception:
            pass
        await self.c.executescript(SCHEMA)
        # مهاجرت دیتابیس قدیمی (دکمه‌ها قبلاً scope/pos/same_row نداشتن)
        cols = {r[1] for r in await self.q("PRAGMA table_info(btns)")}
        if "scope" not in cols:
            await self.c.execute("ALTER TABLE btns ADD COLUMN scope TEXT DEFAULT 'all'")
        if "pos" not in cols:
            await self.c.execute("ALTER TABLE btns ADD COLUMN pos INTEGER DEFAULT 0")
        if "same_row" not in cols:
            await self.c.execute("ALTER TABLE btns ADD COLUMN same_row INTEGER DEFAULT 0")
        for table in ("users", "chats"):  # مهاجرت: ستون زبان
            tcols = {r[1] for r in await self.q(f"PRAGMA table_info({table})")}
            if "lang" not in tcols:
                await self.c.execute(f"ALTER TABLE {table} ADD COLUMN lang TEXT DEFAULT ''")
        if "chat_id" not in {r[1] for r in await self.q("PRAGMA table_info(dl)")}:  # مهاجرت: آمار گروه‌ها
            await self.c.execute("ALTER TABLE dl ADD COLUMN chat_id INTEGER DEFAULT 0")
        if "adult_ok" not in {r[1] for r in await self.q("PRAGMA table_info(users)")}:  # تأیید سن ۱۸+
            await self.c.execute("ALTER TABLE users ADD COLUMN adult_ok INTEGER DEFAULT 0")
        await self.c.execute("UPDATE btns SET pos=id WHERE pos IS NULL OR pos=0")
        await self.c.commit()
        for k, v in await self.q("SELECT k,v FROM settings"):
            self.cache[k] = v
        for k, old in OLD_DEFAULTS.items():  # مهاجرت متن پیش‌فرض قدیمی (فقط اگه اونر دستش نزده)
            if self.cache.get(k) == old:
                await self.unset(k)
        await self.ar_reload()

    async def q(self, sql, *p):
        async with self.c.execute(sql, p) as cur:
            return await cur.fetchall()

    async def one(self, sql, *p):
        rows = await self.q(sql, *p)
        return rows[0] if rows else None

    async def x(self, sql, *p):
        cur = await self.c.execute(sql, p)
        await self.c.commit()
        return cur.lastrowid

    # ---------- تنظیمات (با کش حافظه؛ سریع) ----------
    async def get(self, k):
        if k in self.cache:
            return self.cache[k]
        return DEFAULTS.get(k, "")

    async def set(self, k, v):
        self.cache[k] = v
        await self.x(
            "INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, v
        )

    async def unset(self, k):
        """برگشت یه تنظیم به مقدار پیش‌فرض (ترجمه‌ی آماده)."""
        self.cache.pop(k, None)
        await self.x("DELETE FROM settings WHERE k=?", k)

    async def gb(self, k) -> bool:
        return (await self.get(k)) == "1"

    async def gf(self, k, lo=None, hi=None) -> float:
        try:
            v = float(str(await self.get(k)).replace(",", "."))
            if not math.isfinite(v):  # «nan» / «inf» نباید وارد محاسبات بشن
                raise ValueError
        except ValueError:
            v = float(DEFAULTS.get(k, "0") or 0)
        if lo is not None:
            v = max(lo, v)
        if hi is not None:
            v = min(hi, v)
        return v

    async def gi(self, k, lo=None, hi=None) -> int:
        return int(await self.gf(k, lo, hi))

    # ---------- پاسخ خودکار ----------
    async def ar_reload(self):
        self.ar = []
        for i, words, kind, fid, text, mode, scope, anim in await self.q(
            "SELECT id,words,kind,file_id,text,mode,scope,animate FROM autoreplies ORDER BY id"
        ):
            ws = [w for w in (norm_text(x) for x in (words or "").split("\n")) if w]
            self.ar.append(dict(id=i, raw=words, words=ws, kind=kind, file_id=fid, text=text or "",
                                mode=mode or "word", scope=scope or "all", animate=anim))

    # ---------- بکاپ / بازیابی ----------
    async def dump(self) -> str:
        data = {
            "v": 3,
            "settings": dict(self.cache),
            "users": [list(r) for r in await self.q("SELECT id,name,username,joined,banned,downloads,active,lang FROM users ORDER BY id")],
            "chats": [list(r) for r in await self.q(  # گروه‌ها و کانال‌هایی که بات توشونه
                "SELECT id,title,type,added,active,enabled,downloads,lang FROM chats ORDER BY id")],
            "btns": [list(r) for r in await self.q("SELECT text,url,style,scope,pos,same_row FROM btns ORDER BY id")],
            "autoreplies": [list(r) for r in await self.q(
                "SELECT words,kind,file_id,text,mode,scope,animate FROM autoreplies ORDER BY id")],
            "channels": [list(r) for r in await self.q("SELECT chat,title,link FROM channels ORDER BY id")],
            "quiz": [list(r) for r in await self.q("SELECT q,opts,ans,expl,active FROM quiz_bank ORDER BY id")],
            "gm_users": [list(r) for r in await self.q("SELECT chat_id,user_id,warns,approved FROM gm_users WHERE warns>0 OR approved=1")],
            "gm_gban": [list(r) for r in await self.q("SELECT user_id,reason,ts FROM gm_gban")],
        }
        return json.dumps(data, ensure_ascii=False, indent=1 if len(data["users"]) < 500 else None, separators=None if len(data["users"]) < 500 else (",", ":"))

    async def restore(self, raw: str) -> str:
        data = json.loads(raw)
        if not isinstance(data, dict) or "settings" not in data:
            raise ValueError("فایل بکاپ معتبر نیست")
        n = {"settings": 0, "btns": 0, "autoreplies": 0, "channels": 0, "users": 0, "chats": 0}
        try:
            return await self._restore(data, n)
        except Exception:
            await self.c.rollback()  # نیمه‌کاره ذخیره نشه
            self.cache = {k: v for k, v in await self.q("SELECT k,v FROM settings")}
            raise

    async def _restore(self, data, n) -> str:
        for k, v in data.get("settings", {}).items():
            if isinstance(k, str) and isinstance(v, str):
                self.cache[k] = v
                await self.c.execute(
                    "INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
                n["settings"] += 1
        if "btns" in data:
            await self.c.execute("DELETE FROM btns")
            for r in data["btns"]:
                await self.c.execute("INSERT INTO btns(text,url,style,scope,pos,same_row) VALUES(?,?,?,?,?,?)", r[:6])
                n["btns"] += 1
        if "autoreplies" in data:
            await self.c.execute("DELETE FROM autoreplies")
            for r in data["autoreplies"]:
                await self.c.execute(
                    "INSERT INTO autoreplies(words,kind,file_id,text,mode,scope,animate) VALUES(?,?,?,?,?,?,?)", r[:7])
                n["autoreplies"] += 1
        if "channels" in data:
            await self.c.execute("DELETE FROM channels")
            for r in data["channels"]:
                await self.c.execute("INSERT INTO channels(chat,title,link) VALUES(?,?,?)", r[:3])
                n["channels"] += 1
        if "quiz" in data:  # بانک سؤال کوییز
            await self.c.execute("DELETE FROM quiz_bank")
            for r in data["quiz"]:
                if isinstance(r, list) and len(r) >= 5:
                    await self.c.execute("INSERT INTO quiz_bank(q,opts,ans,expl,active) VALUES(?,?,?,?,?)", r[:5])
                    n["quiz"] = n.get("quiz", 0) + 1
        for r in data.get("gm_gban") or []:  # بن سراسری
            if isinstance(r, list) and len(r) >= 3:
                await self.c.execute("INSERT OR IGNORE INTO gm_gban(user_id,reason,ts) VALUES(?,?,?)", r[:3])
        for r in data.get("gm_users") or []:  # اخطارها و کاربران تأییدشده‌ی مدیریت گروه (ادغام)
            if isinstance(r, list) and len(r) >= 4:
                await self.c.execute(
                    "INSERT INTO gm_users(chat_id,user_id,warns,approved) VALUES(?,?,?,?) "
                    "ON CONFLICT(chat_id,user_id) DO UPDATE SET warns=MAX(warns,excluded.warns), approved=MAX(approved,excluded.approved)", r[:4])
        for r in data.get("users") or []:  # ادغام (نه جایگزینی): کسی که بعد از بکاپ اومده از دست نمیره
            if isinstance(r, list) and len(r) >= 8:
                await self.c.execute(
                    "INSERT INTO users(id,name,username,joined,banned,downloads,active,lang) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET name=excluded.name, username=excluded.username, banned=MAX(banned,excluded.banned), "
                    "downloads=MAX(downloads,excluded.downloads), lang=CASE WHEN excluded.lang!='' THEN excluded.lang ELSE lang END", r[:8])
                n["users"] += 1
        for r in data.get("chats") or []:
            if isinstance(r, list) and len(r) >= 8:
                await self.c.execute(
                    "INSERT INTO chats(id,title,type,added,active,enabled,downloads,lang) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET title=excluded.title, type=excluded.type, enabled=excluded.enabled, "
                    "downloads=MAX(downloads,excluded.downloads), lang=CASE WHEN excluded.lang!='' THEN excluded.lang ELSE lang END", r[:8])
                n["chats"] += 1
        await self.c.commit()
        await self.ar_reload()
        return (f"تنظیمات: {n['settings']} | دکمه‌ها: {n['btns']} | پاسخ‌های خودکار: {n['autoreplies']} | کانال‌های جوین اجباری: {n['channels']}\n"
                f"👤 کاربران: {n['users']} | 👥 گروه‌ها و کانال‌ها: {n['chats']} | 🧠 سؤال‌های کوییز: {n.get('quiz', 0)}")

    async def add_user(self, u):
        if not await self.one("SELECT 1 FROM users WHERE id=?", u.id):
            self.fresh = time.time()  # کاربر جدید: persist.backup_loop زود بکاپ می‌گیره
        await self.x(
            "INSERT INTO users(id,name,username,joined) VALUES(?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, username=excluded.username, active=1",
            u.id, u.full_name, u.username or "", int(time.time()),
        )

    async def add_chat(self, chat):
        if not await self.one("SELECT 1 FROM chats WHERE id=?", chat.id):
            self.fresh = time.time()  # گروه/کانال جدید: persist.backup_loop زود بکاپ می‌گیره
        await self.x(
            "INSERT INTO chats(id,title,type,added) VALUES(?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title, active=1",
            chat.id, chat.title or "", chat.type, int(time.time()),
        )


db = DB()
