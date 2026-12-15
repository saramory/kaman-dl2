"""چندزبانه: فارسی / English / Русский / العربية.

- متن‌های قابل‌ویرایش از پنل (خوش‌آمد، راهنما، پیام‌های سیستمی و ...) برای هر زبان جدا ذخیره میشن:
  فارسی با کلید خودش (مثلاً pv_welcome) و بقیه با کلید «کلید@زبان» (مثلاً pv_welcome@en).
  اگه اونر برای یه زبان چیزی ننوشته باشه، ترجمه‌ی آماده‌ی همین فایل (STR) استفاده میشه.
- متن‌های ثابت داخل کد (دکمه‌ی «عضو شدم»، پینگ و ...) تو UI هستن و با t() خونده میشن.
"""
from db import DEFAULTS, db

LANGS = {
    "fa": ("🇮🇷", "فارسی"),
    "en": ("🇬🇧", "English"),
    "ru": ("🇷🇺", "Русский"),
    "ar": ("🇸🇦", "العربية"),
}
LANG_ORDER = ["fa", "en", "ru", "ar"]

# کلیدهایی که از پنل برای هر زبان جدا قابل ویرایشن
TRANSLATABLE = {
    "bot_name", "pv_welcome", "group_welcome", "group_warn", "help_text", "footer",
    "msg_nolink", "msg_off", "msg_ban", "msg_wait", "msg_join", "msg_fail", "msg_toobig", "msg_error",
    "msg_notyours", "msg_expired", "msg_relay", "msg_limit", "load_text", "choice_hint", "choice_hint_sub",
    "bi_add_text", "bi_help_text",
    "adult_btn_text", "adult_load_text", "adult_welcome", "adult_age_text", "adult_off_text", "adult_pv_text", "adult_q_hint",
    "adult_yes_text", "adult_no_text", "adult_help_btn_text", "adult_help_text",
    "adult_help_age_text", "adult_enter_age_text",
    # متن‌های ریز و پاپ‌آپ‌ها (مقدار پیش‌فرضشون پایین‌تر تو UI هست)
    "ping", "grp_on", "grp_off", "join_btn", "join_not", "join_ok_alert", "join_ok_msg", "busy",
    "adult_denied", "adult_ok_msg", "lang_btn", "lang_saved", "lang_admin_only",
    "msg_timeout", "msg_slow", "msg_fallback", "direct_load_text", "msg_unsupported", "msg_login", "msg_private",
    "msg_unavailable", "msg_upcoming", "msg_flood",
    "msg_sp_progress", "msg_sp_done", "sp_cancel_text",
    "direct_q_hint", "direct_q_audio",
}

# ترجمه‌ی آماده‌ی متن‌های پیش‌فرض (فارسی همون DEFAULTS تو db.py هست)
STR = {
    "bot_name": {
        "en": "Amir Downloader Bot", "ru": "Загрузчик Амира", "ar": "بوت أمير للتحميل",
    },
    "pv_welcome": {
        "en": "Hello {mention} 👋\n\n{animationtext}Welcome to {botname} 🌹\nSend me your link and I'll download it for you 🚀{/animationtext}",
        "ru": "Привет, {mention} 👋\n\n{animationtext}Добро пожаловать в {botname} 🌹\nОтправь ссылку, и я скачаю её для тебя 🚀{/animationtext}",
        "ar": "مرحباً {mention} 👋\n\n{animationtext}أهلاً بك في {botname} 🌹\nأرسل رابطك وسأقوم بتحميله لك 🚀{/animationtext}",
    },
    "group_welcome": {
        "en": "✅ <b>{botname}</b> was installed successfully!\n\n{animationtext}🚀 Send an Instagram, TikTok, YouTube... link and I'll download it for you ✨{/animationtext}",
        "ru": "✅ <b>{botname}</b> успешно установлен!\n\n{animationtext}🚀 Отправьте ссылку из Instagram, TikTok, YouTube и др., и я скачаю её для вас ✨{/animationtext}",
        "ar": "✅ تم تثبيت <b>{botname}</b> بنجاح!\n\n{animationtext}🚀 أرسلوا رابطاً من إنستغرام أو تيك توك أو يوتيوب وغيرها وسأحمّله لكم ✨{/animationtext}",
    },
    "group_warn": {
        "en": "⚠️ <b>Note:</b> please make me an <b>admin</b> so I can see the links in this group.",
        "ru": "⚠️ <b>Внимание:</b> сделайте меня <b>администратором</b>, чтобы я видел ссылки в группе.",
        "ar": "⚠️ <b>تنبيه:</b> اجعلوني <b>مشرفاً</b> حتى أتمكن من رؤية الروابط في المجموعة.",
    },
    "help_text": {
        "en": ("📖 <b>{botname} help</b>\n\n🔗 Send a post, reel, video or music link and I'll send you the media.\n"
               "🎬 For some links (like YouTube) you choose the quality or format yourself.\n\n"
               "🌐 <b>Supported platforms:</b>\n<blockquote expandable>{platforms}</blockquote>\n\n"
               "👥 Add me to your group and send links there (it's best if I'm an admin)."),
        "ru": ("📖 <b>Справка {botname}</b>\n\n🔗 Отправь ссылку на пост, рилс, видео или музыку, и я пришлю медиа.\n"
               "🎬 Для некоторых ссылок (например, YouTube) качество или формат выбираешь ты.\n\n"
               "🌐 <b>Поддерживаемые платформы:</b>\n<blockquote expandable>{platforms}</blockquote>\n\n"
               "👥 Добавь меня в группу и отправляйте ссылки там (лучше, если я администратор)."),
        "ar": ("📖 <b>مساعدة {botname}</b>\n\n🔗 أرسل رابط منشور أو ريلز أو فيديو أو أغنية وسأرسل لك الوسائط.\n"
               "🎬 لبعض الروابط (مثل يوتيوب) تختار الجودة أو الصيغة بنفسك.\n\n"
               "🌐 <b>المنصات المدعومة:</b>\n<blockquote expandable>{platforms}</blockquote>\n\n"
               "👥 أضفني إلى مجموعتك وأرسلوا الروابط هناك (الأفضل أن أكون مشرفاً)."),
    },
    "msg_nolink": {
        "en": "🔗 Send a valid link.\nSee the supported platforms with /help",
        "ru": "🔗 Отправь корректную ссылку.\nСписок платформ: /help",
        "ar": "🔗 أرسل رابطاً صالحاً.\nلعرض المنصات المدعومة: /help",
    },
    "msg_off": {
        "en": "🔴 The bot is temporarily off.", "ru": "🔴 Бот временно отключён.", "ar": "🔴 البوت متوقف مؤقتاً.",
    },
    "msg_ban": {
        "en": "🚫 Your access has been restricted.", "ru": "🚫 Ваш доступ ограничен.", "ar": "🚫 تم تقييد وصولك.",
    },
    "msg_wait": {
        "en": "⏱ Please wait {sec} more seconds.", "ru": "⏱ Подожди ещё {sec} сек.", "ar": "⏱ يرجى الانتظار {sec} ثانية أخرى.",
    },
    "msg_join": {
        "en": "🔒 To use the bot, first join the channel(s) below:",
        "ru": "🔒 Чтобы пользоваться ботом, сначала подпишись на канал(ы):",
        "ar": "🔒 لاستخدام البوت اشترك أولاً في القناة/القنوات التالية:",
    },
    "msg_fail": {
        "en": "❌ I couldn't download this link.\nCheck the link and try again.",
        "ru": "❌ Не удалось скачать по этой ссылке.\nПроверь ссылку и попробуй снова.",
        "ar": "❌ لم أستطع تحميل هذا الرابط.\nتحقق من الرابط وحاول مرة أخرى.",
    },
    "msg_toobig": {
        "en": "❌ The file is larger than {mb} MB and Telegram doesn't let bots send it.",
        "ru": "❌ Файл больше {mb} МБ, Telegram не позволяет боту его отправить.",
        "ar": "❌ حجم الملف أكبر من {mb} ميغابايت ولا يسمح تيليغرام للبوت بإرساله.",
    },
    "msg_error": {
        "en": "❌ Something went wrong; try again in a moment.",
        "ru": "❌ Произошла ошибка; повтори попытку чуть позже.",
        "ar": "❌ حدث خطأ؛ حاول مرة أخرى بعد قليل.",
    },
    "msg_notyours": {
        "en": "⛔️ These buttons belong to the person who sent the link.",
        "ru": "⛔️ Эти кнопки принадлежат тому, кто отправил ссылку.",
        "ar": "⛔️ هذه الأزرار لمن أرسل الرابط.",
    },
    "msg_expired": {
        "en": "⌛️ This choice has expired; send the link again.",
        "ru": "⌛️ Выбор устарел; отправь ссылку снова.",
        "ar": "⌛️ انتهت صلاحية هذا الاختيار؛ أرسل الرابط مرة أخرى.",
    },
    "msg_relay": {
        "en": "📤 It's a large file; sending... (this may take a moment)",
        "ru": "📤 Файл большой; отправляю... (может занять время)",
        "ar": "📤 الملف كبير؛ جارٍ الإرسال... (قد يستغرق لحظات)",
    },
    "msg_limit": {
        "en": "🚫 You've reached your 24-hour download limit ({n}); try again later.",
        "ru": "🚫 Достигнут суточный лимит загрузок ({n}); попробуй позже.",
        "ar": "🚫 وصلت إلى حد التحميل اليومي ({n})؛ حاول لاحقاً.",
    },
    "load_text": {
        "en": "⏳ Fetching from the server {anim}", "ru": "⏳ Получаю с сервера {anim}", "ar": "⏳ جارٍ الجلب من الخادم {anim}",
    },
    "choice_hint": {
        "en": "👇 Choose the quality or format you want",
        "ru": "👇 Выбери нужное качество или формат",
        "ar": "👇 اختر الجودة أو الصيغة المطلوبة",
    },
    "choice_hint_sub": {
        "en": "👇 Choose the language you want",
        "ru": "👇 Выбери нужный язык",
        "ar": "👇 اختر اللغة المطلوبة",
    },
    "bi_add_text": {
        "en": "➕ Add the bot to a group", "ru": "➕ Добавить бота в группу", "ar": "➕ أضف البوت إلى مجموعة",
    },
    "bi_help_text": {"en": "📖 Help", "ru": "📖 Справка", "ar": "📖 المساعدة"},
    "adult_btn_text": {"en": "🔞 18+ downloads", "ru": "🔞 Загрузки 18+", "ar": "🔞 تحميلات +18"},
    "adult_load_text": {"en": "🔞 Fetching the video from the site {anim}", "ru": "🔞 Получаю видео с сайта {anim}",
                        "ar": "🔞 جارٍ جلب الفيديو من الموقع {anim}"},
    "adult_welcome": {
        "en": "🔞 <b>18+ downloads</b>\n\nSend a video link from one of the sites below and I'll download it directly.\n\n"
              "🌐 <b>Supported sites:</b>\n{sites}\n\n⚠️ For adults (18+) only.",
        "ru": "🔞 <b>Загрузки 18+</b>\n\nОтправь ссылку на видео с одного из сайтов ниже, и я скачаю его напрямую.\n\n"
              "🌐 <b>Поддерживаемые сайты:</b>\n{sites}\n\n⚠️ Только для лиц старше 18 лет.",
        "ar": "🔞 <b>تحميلات +18</b>\n\nأرسل رابط فيديو من أحد المواقع أدناه وسأحمّله مباشرة.\n\n"
              "🌐 <b>المواقع المدعومة:</b>\n{sites}\n\n⚠️ للبالغين فقط (+18).",
    },
    "adult_q_hint": {
        "en": "🎬 <b>Choose the video quality</b>\n👇 Higher quality means a bigger file",
        "ru": "🎬 <b>Выберите качество видео</b>\n👇 Чем выше качество, тем больше файл",
        "ar": "🎬 <b>اختر جودة الفيديو</b>\n👇 كلما زادت الجودة زاد الحجم",
    },
    "adult_age_text": {
        "en": "🔞 <b>Are you 18 years old or older?</b>\nAre you sure you want this content downloaded?",
        "ru": "🔞 <b>Вам исполнилось 18 лет?</b>\nВы уверены, что хотите скачать этот контент?",
        "ar": "🔞 <b>هل عمرك 18 سنة أو أكثر؟</b>\nهل أنت متأكد أنك تريد تحميل هذا المحتوى؟",
    },
    "adult_help_btn_text": {"en": "📖 18+ download guide", "ru": "📖 Помощь по загрузкам 18+", "ar": "📖 دليل تحميل +18"},
    "adult_help_text": {
        "en": ("🔞 <b>18+ download guide</b>\n\n1️⃣ Send the video link from one of the sites below.\n"
               "2️⃣ Confirm your age (you must be 18 or older).\n"
               "3️⃣ Pick the quality you want (the size is shown next to each button).\n"
               "4️⃣ The video is sent to you as a playable mp4.\n\n🌐 <b>Supported sites:</b>\n<blockquote expandable>{sites}</blockquote>\n\n⚠️ For adults (18+) only."),
        "ru": ("🔞 <b>Помощь по загрузкам 18+</b>\n\n1️⃣ Отправьте ссылку на видео с одного из сайтов ниже.\n"
               "2️⃣ Подтвердите возраст (вам должно быть 18 или больше).\n"
               "3️⃣ Выберите качество (рядом с кнопкой указан размер).\n"
               "4️⃣ Видео придёт в виде воспроизводимого mp4.\n\n🌐 <b>Поддерживаемые сайты:</b>\n<blockquote expandable>{sites}</blockquote>\n\n⚠️ Только для взрослых (18+)."),
        "ar": ("🔞 <b>دليل تحميل +18</b>\n\n1️⃣ أرسل رابط الفيديو من أحد المواقع أدناه.\n"
               "2️⃣ أكّد عمرك (يجب أن يكون 18 سنة أو أكثر).\n"
               "3️⃣ اختر الجودة المطلوبة (الحجم مكتوب بجانب كل زر).\n"
               "4️⃣ يصلك الفيديو بصيغة mp4 قابلة للتشغيل.\n\n🌐 <b>المواقع المدعومة:</b>\n<blockquote expandable>{sites}</blockquote>\n\n⚠️ للبالغين (+18) فقط."),
    },
    "adult_help_age_text": {
        "en": "🔞 <b>This section is only for people over 18.</b>\nAre you 18 or older, and do you want to see the download guide?",
        "ru": "🔞 <b>Этот раздел только для лиц старше 18 лет.</b>\nВам есть 18, и вы хотите посмотреть справку по загрузке?",
        "ar": "🔞 <b>هذا القسم لمن هم فوق 18 عاماً فقط.</b>\nهل عمرك 18 سنة أو أكثر وتريد عرض دليل التحميل؟",
    },
    "adult_enter_age_text": {
        "en": "🔞 <b>The 18+ section is only for people over 18.</b>\nAre you 18 or older?",
        "ru": "🔞 <b>Раздел 18+ только для лиц старше 18 лет.</b>\nВам есть 18 или больше?",
        "ar": "🔞 <b>قسم +18 لمن هم فوق 18 عاماً فقط.</b>\nهل عمرك 18 سنة أو أكثر؟",
    },
    "adult_yes_text": {"en": "✅ Yes, I'm 18+", "ru": "✅ Да, мне есть 18", "ar": "✅ نعم، عمري 18+"},
    "adult_no_text": {"en": "❌ No", "ru": "❌ Нет", "ar": "❌ لا"},
    "adult_off_text": {"en": "🚫 This section is currently disabled.", "ru": "🚫 Этот раздел сейчас отключён.",
                       "ar": "🚫 هذا القسم معطّل حالياً."},
    "msg_timeout": {
        "en": "⌛️ The source server took too long to answer for this link, so I couldn't download it.\nTry again in a few minutes.",
        "ru": "⌛️ Исходный сервер слишком долго отвечал по этой ссылке, скачать не удалось.\nПопробуй снова через несколько минут.",
        "ar": "⌛️ تأخر الخادم المصدر كثيراً في الرد على هذا الرابط فلم أستطع تحميله.\nحاول مرة أخرى بعد دقائق.",
    },
    "msg_slow": {
        "en": "⏳ This link is heavy (e.g. a YouTube video); I'm still working, please be patient... {anim}",
        "ru": "⏳ Эта ссылка тяжёлая (например, видео YouTube); я всё ещё работаю, наберись терпения... {anim}",
        "ar": "⏳ هذا الرابط ثقيل (مثل فيديو يوتيوب)؛ ما زلت أعمل، يرجى الصبر... {anim}",
    },
    "msg_fallback": {
        "en": "🔁 The main source didn't work; trying another way... {anim}",
        "ru": "🔁 Основной источник не сработал; пробую другим способом... {anim}",
        "ar": "🔁 لم ينجح المصدر الرئيسي؛ أجرّب طريقة أخرى... {anim}",
    },
    "direct_load_text": {
        "en": "⏳ Downloading directly {anim}", "ru": "⏳ Скачиваю напрямую {anim}", "ar": "⏳ جارٍ التحميل المباشر {anim}",
    },
    "msg_unsupported": {
        "en": "❌ This type of link isn't supported (e.g. a home page or profile).\nSend the link of the post or video itself.",
        "ru": "❌ Этот тип ссылок не поддерживается (например, главная страница или профиль).\nОтправь ссылку на сам пост или видео.",
        "ar": "❌ هذا النوع من الروابط غير مدعوم (مثل الصفحة الرئيسية أو الملف الشخصي).\nأرسل رابط المنشور أو الفيديو نفسه.",
    },
    "msg_login": {
        "en": "🔐 This content can't be downloaded right now (the site blocked the server).\nTry again later.",
        "ru": "🔐 Сейчас этот контент скачать нельзя (сайт заблокировал сервер).\nПопробуй позже.",
        "ar": "🔐 لا يمكن تحميل هذا المحتوى الآن (حظر الموقع الخادم).\nحاول لاحقاً.",
    },
    "msg_private": {
        "en": "🔒 This content is private or members-only and can't be downloaded.",
        "ru": "🔒 Этот контент приватный или только для участников, скачать нельзя.",
        "ar": "🔒 هذا المحتوى خاص أو للأعضاء فقط ولا يمكن تحميله.",
    },
    "msg_unavailable": {
        "en": "🚫 This video/post is no longer available (removed, made private, or blocked in the server's country).",
        "ru": "🚫 Это видео/пост больше недоступен (удалён, закрыт или заблокирован в стране сервера).",
        "ar": "🚫 هذا الفيديو/المنشور لم يعد متاحاً (حُذف أو أصبح خاصاً أو محظور في بلد الخادم).",
    },
    "msg_upcoming": {
        "en": "⏳ This live stream/premiere hasn't started yet; send the link again once it starts.",
        "ru": "⏳ Эта трансляция/премьера ещё не началась; отправь ссылку снова, когда она начнётся.",
        "ar": "⏳ هذا البث/العرض الأول لم يبدأ بعد؛ أرسل الرابط مرة أخرى بعد أن يبدأ.",
    },
    "msg_flood": {
        "en": "⏳ Telegram temporarily limited the bot's sending speed (it's busy).\nSend this link again in a minute or two.",
        "ru": "⏳ Telegram временно ограничил скорость отправки бота (нагрузка).\nОтправь эту ссылку снова через минуту-две.",
        "ar": "⏳ قيّد تيليجرام سرعة إرسال البوت مؤقتاً (ضغط عالٍ).\nأرسل هذا الرابط مرة أخرى بعد دقيقة أو دقيقتين.",
    },
    "msg_sp_progress": {
        "en": "🎵 <b>{i}/{n}</b>\n{title}\n{anim}", "ru": "🎵 <b>{i}/{n}</b>\n{title}\n{anim}", "ar": "🎵 <b>{i}/{n}</b>\n{title}\n{anim}",
    },
    "msg_sp_done": {
        "en": "✅ {ok} of {n} tracks sent.", "ru": "✅ Отправлено треков: {ok} из {n}.", "ar": "✅ تم إرسال {ok} من {n} مقطع.",
    },
    "sp_cancel_text": {"en": "⛔️ Cancel", "ru": "⛔️ Отмена", "ar": "⛔️ إلغاء"},
    "adult_pv_text": {"en": "🔒 This section is only available in the bot's private chat.",
                      "ru": "🔒 Этот раздел доступен только в личном чате с ботом.",
                      "ar": "🔒 هذا القسم متاح فقط في الدردشة الخاصة مع البوت."},
}

# متن‌های ثابت داخل کد (قابل ویرایش از پنل نیستن)
UI = {
    "ping": {"fa": "🏓 آنلاینم!", "en": "🏓 I'm online!", "ru": "🏓 Я онлайн!", "ar": "🏓 أنا متصل!"},
    "grp_on": {"fa": "🟢 دانلودر تو این گروه فعال شد.", "en": "🟢 The downloader is now enabled in this group.",
               "ru": "🟢 Загрузчик включён в этой группе.", "ar": "🟢 تم تفعيل المحمّل في هذه المجموعة."},
    "grp_off": {"fa": "🔴 دانلودر تو این گروه غیرفعال شد.", "en": "🔴 The downloader is now disabled in this group.",
                "ru": "🔴 Загрузчик отключён в этой группе.", "ar": "🔴 تم تعطيل المحمّل في هذه المجموعة."},
    "join_btn": {"fa": "✅ عضو شدم", "en": "✅ I've joined", "ru": "✅ Я подписался", "ar": "✅ لقد اشتركت"},
    "join_not": {"fa": "❌ هنوز تو همه‌ی کانال‌ها عضو نشدی!", "en": "❌ You haven't joined all the channels yet!",
                 "ru": "❌ Ты ещё не подписался на все каналы!", "ar": "❌ لم تشترك في كل القنوات بعد!"},
    "join_ok_alert": {"fa": "✅ تایید شد!", "en": "✅ Verified!", "ru": "✅ Подтверждено!", "ar": "✅ تم التحقق!"},
    "join_ok_msg": {"fa": "✅ عضویتت تایید شد؛ دوباره لینکتو بفرست.", "en": "✅ Membership verified; send your link again.",
                    "ru": "✅ Подписка подтверждена; отправь ссылку снова.", "ar": "✅ تم التحقق من اشتراكك؛ أرسل رابطك مرة أخرى."},
    "busy": {"fa": "⏳ در حال دریافت...", "en": "⏳ Fetching...", "ru": "⏳ Загрузка...", "ar": "⏳ جارٍ التحميل..."},
    "direct_q_hint": {"fa": "🎬 <b>کیفیت دلخواه رو انتخاب کن</b>\n👇 هر چی بالاتر باشه حجمش بیشتره",
                      "en": "🎬 <b>Choose the quality</b>\n👇 Higher quality = bigger file",
                      "ru": "🎬 <b>Выберите качество</b>\n👇 Чем выше качество, тем больше файл",
                      "ar": "🎬 <b>اختر الجودة</b>\n👇 كلما زادت الجودة زاد الحجم"},
    "direct_q_audio": {"fa": "🎵 فقط صدا (MP3)", "en": "🎵 Audio only (MP3)", "ru": "🎵 Только аудио (MP3)", "ar": "🎵 صوت فقط (MP3)"},
    "adult_yes": {"fa": "✅ بله، ۱۸ سال دارم", "en": "✅ Yes, I'm 18+", "ru": "✅ Да, мне есть 18", "ar": "✅ نعم، عمري 18+"},
    "adult_no": {"fa": "❌ نه", "en": "❌ No", "ru": "❌ Нет", "ar": "❌ لا"},
    "adult_denied": {"fa": "❌ این بخش برای زیر ۱۸ سال نیست.", "en": "❌ This section isn't for under-18s.",
                     "ru": "❌ Этот раздел не для лиц младше 18.", "ar": "❌ هذا القسم ليس لمن هم دون 18."},
    "adult_ok_msg": {"fa": "✅ تأیید شد.", "en": "✅ Confirmed.", "ru": "✅ Подтверждено.", "ar": "✅ تم التأكيد."},
    "lang_btn": {"fa": "🌐 زبان", "en": "🌐 Language", "ru": "🌐 Язык", "ar": "🌐 اللغة"},
    "lang_saved": {"fa": "✅ زبان تنظیم شد.", "en": "✅ Language set.", "ru": "✅ Язык установлен.", "ar": "✅ تم تعيين اللغة."},
    "lang_admin_only": {"fa": "⛔️ فقط ادمین‌های گروه می‌تونن زبان رو عوض کنن.",
                        "en": "⛔️ Only group admins can change the language.",
                        "ru": "⛔️ Только администраторы группы могут менять язык.",
                        "ar": "⛔️ فقط مشرفو المجموعة يمكنهم تغيير اللغة."},
}

for _k, _d in UI.items():  # متن‌های ریز هم مثل بقیه از پنل (برای هر زبان جدا) قابل ویرایشن
    if _k in TRANSLATABLE:
        DEFAULTS.setdefault(_k, _d["fa"])
        STR.setdefault(_k, {}).update({_l: _v for _l, _v in _d.items() if _l != "fa"})

# ---- 🎵 آهنگ‌یاب (music.py): متن‌ها برای هر زبان جدا از پنل قابل ویرایشن ----
MUSIC_STR = {
    "music_search_text": {"en": "🔍 <b>Searching</b> {anim}", "ru": "🔍 <b>Ищу</b> {anim}", "ar": "🔍 <b>جارٍ البحث</b> {anim}"},
    "music_recog_text": {"en": "🎧 <b>Recognizing the song</b> {anim}", "ru": "🎧 <b>Распознаю песню</b> {anim}",
                         "ar": "🎧 <b>جارٍ التعرف على الأغنية</b> {anim}"},
    "music_dl_text": {"en": "⏳ <b>Downloading the song</b> {anim}", "ru": "⏳ <b>Скачиваю песню</b> {anim}",
                      "ar": "⏳ <b>جارٍ تحميل الأغنية</b> {anim}"},
    "music_list_text": {"en": "🎵 <b>Results for:</b> {q}\n👇 Tap a song to download it",
                        "ru": "🎵 <b>Результаты по запросу:</b> {q}\n👇 Нажмите на песню, чтобы скачать",
                        "ar": "🎵 <b>نتائج البحث عن:</b> {q}\n👇 اضغط على الأغنية لتحميلها"},
    "music_found_text": {"en": "✅ <b>Song recognized</b>\n🎵 {title}\n👤 {artist}\n\n👇 Pick one below to download",
                         "ru": "✅ <b>Песня распознана</b>\n🎵 {title}\n👤 {artist}\n\n👇 Выберите вариант ниже для загрузки",
                         "ar": "✅ <b>تم التعرف على الأغنية</b>\n🎵 {title}\n👤 {artist}\n\n👇 اختر واحدة من القائمة لتحميلها"},
    "music_found_nolist": {"en": "✅ <b>Song recognized</b>\n🎵 {title}\n👤 {artist}\n\n😕 But I couldn't find a downloadable version.",
                           "ru": "✅ <b>Песня распознана</b>\n🎵 {title}\n👤 {artist}\n\n😕 Но скачиваемую версию найти не удалось.",
                           "ar": "✅ <b>تم التعرف على الأغنية</b>\n🎵 {title}\n👤 {artist}\n\n😕 لكنني لم أجد نسخة قابلة للتحميل."},
    "music_notfound_text": {"en": "😕 <b>Song not found.</b>\nThe music may be too quiet or the song unknown.",
                            "ru": "😕 <b>Песня не найдена.</b>\nВозможно, музыка слишком тихая или песня неизвестна.",
                            "ar": "😕 <b>لم يتم العثور على الأغنية.</b>\nربما الموسيقى منخفضة أو الأغنية غير معروفة."},
    "music_noquery_text": {"en": "🎵 Write the song name after the command.\nExample: <code>/search gole khashkhash</code>\n\n"
                                 "Or reply to a <b>link / video / voice / song</b> with <code>/search</code> and I'll find the song.",
                           "ru": "🎵 Напишите название песни после команды.\nПример: <code>/search gole khashkhash</code>\n\n"
                                 "Или ответьте на <b>ссылку / видео / голосовое / песню</b> командой <code>/search</code> — я найду песню.",
                           "ar": "🎵 اكتب اسم الأغنية بعد الأمر.\nمثال: <code>/search gole khashkhash</code>\n\n"
                                 "أو ردّ على <b>رابط / فيديو / رسالة صوتية / أغنية</b> بالأمر <code>/search</code> لأجدها."},
    "music_nores_text": {"en": "😕 I found nothing for “{q}”.", "ru": "😕 По запросу «{q}» ничего не найдено.",
                         "ar": "😕 لم أجد شيئًا عن «{q}»."},
    "music_fail_text": {"en": "❌ I couldn't download “{title}”; try another one.",
                        "ru": "❌ Не удалось скачать «{title}»; попробуйте другую.",
                        "ar": "❌ تعذّر تحميل «{title}»؛ جرّب أخرى."},
    "music_blocked_text": {"en": "🔐 This song can't be downloaded right now (the site blocked the server's request).\nTry again later or pick another song.",
                           "ru": "🔐 Эту песню сейчас не удаётся скачать (сайт заблокировал запрос сервера).\nПопробуйте позже или выберите другую.",
                           "ar": "🔐 لا يمكن تحميل هذه الأغنية الآن (الموقع حظر طلب الخادم).\nحاول لاحقًا أو اختر أغنية أخرى."},
    "music_unavail_text": {"en": "⚠️ Song recognition isn't available on this bot right now.",
                           "ru": "⚠️ Распознавание песен сейчас недоступно.", "ar": "⚠️ التعرف على الأغاني غير متاح حاليًا."},
    "music_noaudio_text": {"en": "🔇 I couldn't find any sound in this file/link.", "ru": "🔇 В этом файле/ссылке нет звука.",
                           "ar": "🔇 لم أجد أي صوت في هذا الملف/الرابط."},
    "music_toobig_text": {"en": "⚠️ The file is bigger than 20 MB, so Telegram doesn't let the bot read it.",
                          "ru": "⚠️ Файл больше 20 МБ, Telegram не даёт боту его прочитать.",
                          "ar": "⚠️ حجم الملف أكبر من 20 ميغابايت ولا يسمح تيليجرام للبوت بقراءته."},
    "music_more_btn": {"en": "➕ More", "ru": "➕ Ещё", "ar": "➕ المزيد"},
    "music_prev_btn": {"en": "⬅️ Back", "ru": "⬅️ Назад", "ar": "⬅️ السابق"},
    "music_audio_btn_text": {"en": "🎧 Get the video's audio", "ru": "🎧 Получить звук видео", "ar": "🎧 الحصول على صوت الفيديو"},
    "music_recog_btn_text": {"en": "🎵 Recognize music", "ru": "🎵 Распознать музыку", "ar": "🎵 التعرف على الموسيقى"},
    "music_dl_btn_text": {"en": "⬇️ Download", "ru": "⬇️ Скачать", "ar": "⬇️ تحميل"},
    "music_card_text": {"en": "<code>{title} — {artist}</code>", "ru": "<code>{title} — {artist}</code>", "ar": "<code>{title} — {artist}</code>"},
    "music_artist_btn": {"en": "🔍 Search by artist", "ru": "🔍 Поиск по исполнителю", "ar": "🔍 البحث حسب الفنان"},
    "music_wrong_btn": {"en": "❌ Wrong song ❌", "ru": "❌ Не та песня ❌", "ar": "❌ أغنية خاطئة ❌"},
    "music_lyrics_btn": {"en": "🔤 Lyrics", "ru": "🔤 Текст песни", "ar": "🔤 الكلمات"},
    "music_inline_hint": {"en": "🎵 Type a song name", "ru": "🎵 Введите название песни", "ar": "🎵 اكتب اسم الأغنية"},
    "music_inline_hint_desc": {"en": "e.g. gole khashkhash", "ru": "например: gole khashkhash", "ar": "مثلاً: gole khashkhash"},
}
TRANSLATABLE.update(MUSIC_STR)
for _k, _d in MUSIC_STR.items():
    STR.setdefault(_k, {}).update(_d)

# ---- 🎵 دکمه/متن «راهنمای دانلود موزیک» و ⚔️ دوئل (v22): همه برای هر زبان جدا قابل ویرایش از پنل ----
EXTRA_STR = {
    "bi_mhelp_text": {"en": "🎵 Music download guide", "ru": "🎵 Как скачать музыку", "ar": "🎵 دليل تحميل الموسيقى"},
    "music_guide_text": {
        "en": ("🎵 <b>Music download guide</b>\n\n🔎 <b>1) Search by song name</b>\n"
               "Write a song or artist name after the command {commands}, for example:\n<code>/search gole khashkhash</code>\n"
               "In the bot's private chat you don't need a command; just send the song name.\n"
               "A list of buttons appears; tap the song you want and I'll download and send it.\n\n"
               "🎧 <b>2) Recognize a song</b>\nSend a <b>link / video / voice message / audio file</b> (or reply to one and send {commands}) "
               "and I'll find the song and download it for you.\n\n"
               "⚡ <b>3) Inline mode</b>\nIn any chat type: <code>{botusername} song name</code>\n\n📡 <b>Sources:</b> {sources}"),
        "ru": ("🎵 <b>Как скачать музыку</b>\n\n🔎 <b>1) Поиск по названию</b>\n"
               "Напишите название песни или исполнителя после команды {commands}, например:\n<code>/search gole khashkhash</code>\n"
               "В личном чате с ботом команда не нужна — просто отправьте название песни.\n"
               "Появится список кнопок; нажмите на нужную песню, и я скачаю и отправлю её.\n\n"
               "🎧 <b>2) Распознавание песни</b>\nОтправьте <b>ссылку / видео / голосовое / аудиофайл</b> (или ответьте на него командой {commands}), "
               "и я найду песню и скачаю её.\n\n"
               "⚡ <b>3) Инлайн-режим</b>\nВ любом чате напишите: <code>{botusername} название песни</code>\n\n📡 <b>Источники:</b> {sources}"),
        "ar": ("🎵 <b>دليل تحميل الموسيقى</b>\n\n🔎 <b>١) البحث باسم الأغنية</b>\n"
               "اكتب اسم الأغنية أو الفنان بعد الأمر {commands}، مثلاً:\n<code>/search gole khashkhash</code>\n"
               "في الدردشة الخاصة مع البوت لا حاجة لأمر؛ فقط أرسل اسم الأغنية.\n"
               "ستظهر قائمة أزرار؛ اضغط على الأغنية التي تريدها وسأحمّلها وأرسلها لك.\n\n"
               "🎧 <b>٢) التعرف على الأغنية</b>\nأرسل <b>رابطًا / فيديو / رسالة صوتية / ملفًا صوتيًا</b> (أو ردّ عليه بالأمر {commands}) "
               "وسأجد الأغنية وأحمّلها لك.\n\n"
               "⚡ <b>٣) الوضع المضمّن</b>\nفي أي دردشة اكتب: <code>{botusername} اسم الأغنية</code>\n\n📡 <b>المصادر:</b> {sources}"),
    },
    # ---- دوئل: دکمه‌ها ----
    "duel_b_join": {"en": "✋ I'm in", "ru": "✋ Участвую", "ar": "✋ سأشارك"},
    "duel_b_go": {"en": "▶️ Start", "ru": "▶️ Старт", "ar": "▶️ ابدأ"},
    "duel_b_cancel": {"en": "❌ Cancel", "ru": "❌ Отмена", "ar": "❌ إلغاء"},
    "duel_b_accept": {"en": "✅ Accept", "ru": "✅ Принять", "ar": "✅ قبول"},
    "duel_b_decline": {"en": "❌ Decline", "ru": "❌ Отклонить", "ar": "❌ رفض"},
    # ---- دوئل: پیام‌ها ----
    "duel_lobby": {
        "en": ("⚔️ <b>{emoji} {game} duel</b>\n{creator} opened a duel! Tap ✋ to join.\n\n"
               "👥 <b>Players ({n}/{max}):</b>\n{players}\n\n⏳ At least 2 players are needed; it starts automatically in {secs} seconds."),
        "ru": ("⚔️ <b>Дуэль {emoji} {game}</b>\n{creator} открыл(а) дуэль! Нажмите ✋, чтобы участвовать.\n\n"
               "👥 <b>Игроки ({n}/{max}):</b>\n{players}\n\n⏳ Нужно минимум 2 игрока; дуэль начнётся автоматически через {secs} сек."),
        "ar": ("⚔️ <b>مبارزة {emoji} {game}</b>\nفتح {creator} مبارزة! اضغط ✋ للمشاركة.\n\n"
               "👥 <b>اللاعبون ({n}/{max}):</b>\n{players}\n\n⏳ يلزم لاعبان على الأقل؛ تبدأ تلقائيًا بعد {secs} ثانية."),
    },
    "duel_invite": {
        "en": "⚔️ <b>{emoji} {game} duel</b>\n{creator} challenged {target} to a duel!\n{target}, do you accept? ({secs} seconds to answer)",
        "ru": "⚔️ <b>Дуэль {emoji} {game}</b>\n{creator} вызвал(а) {target} на дуэль!\n{target}, вы принимаете вызов? ({secs} сек. на ответ)",
        "ar": "⚔️ <b>مبارزة {emoji} {game}</b>\nتحدّى {creator} {target} في مبارزة!\n{target}، هل تقبل؟ (لديك {secs} ثانية)",
    },
    "duel_started": {
        "en": "⚔️ <b>{emoji} {game} duel started!</b>\nThey throw in this order:\n{players}",
        "ru": "⚔️ <b>Дуэль {emoji} {game} началась!</b>\nБросают по очереди:\n{players}",
        "ar": "⚔️ <b>بدأت مبارزة {emoji} {game}!</b>\nيرمون بالترتيب:\n{players}",
    },
    "duel_retie": {
        "en": "{board}\n\n🤝 It's a tie! Only {players} throw again...",
        "ru": "{board}\n\n🤝 Ничья! Снова бросают только {players}...",
        "ar": "{board}\n\n🤝 تعادل! فقط {players} يرمون مرة أخرى...",
    },
    "duel_nowin": {
        "en": "{board}\n\n🤝 Still tied after {rounds} rounds; this duel has no winner!",
        "ru": "{board}\n\n🤝 Ничья после {rounds} раундов; в этой дуэли нет победителя!",
        "ar": "{board}\n\n🤝 تعادل بعد {rounds} جولات؛ لا فائز في هذه المبارزة!",
    },
    "duel_pv": {
        "en": "⚔️ Duels only work in groups; add me to a group and duel your friends 😉",
        "ru": "⚔️ Дуэли работают только в группах; добавьте меня в группу и устройте дуэль с друзьями 😉",
        "ar": "⚔️ المبارزة تعمل في المجموعات فقط؛ أضفني إلى مجموعة وتبارز مع أصدقائك 😉",
    },
    "duel_busy": {
        "en": "⏳ There are several open duels in this group; wait a bit until they finish.",
        "ru": "⏳ В этой группе уже несколько открытых дуэлей; подождите, пока они закончатся.",
        "ar": "⏳ توجد عدة مبارزات مفتوحة في هذه المجموعة؛ انتظر حتى تنتهي.",
    },
    "duel_expired": {"en": "⌛ The duel expired; nobody joined.", "ru": "⌛ Дуэль истекла; никто не присоединился.",
                     "ar": "⌛ انتهت مهلة المبارزة؛ لم يشارك أحد."},
    "duel_cancelled": {"en": "❌ The duel was cancelled.", "ru": "❌ Дуэль отменена.", "ar": "❌ تم إلغاء المبارزة."},
    "duel_declined": {"en": "❌ {user} declined the duel.", "ru": "❌ {user} отклонил(а) дуэль.", "ar": "❌ رفض {user} المبارزة."},
    "duel_crash": {"en": "⚠️ The duel hit an error; please try again.", "ru": "⚠️ В дуэли произошла ошибка; попробуйте ещё раз.",
                   "ar": "⚠️ حدث خطأ أثناء المبارزة؛ حاولوا مرة أخرى."},
    # ---- دوئل: پاپ‌آپ‌ها ----
    "duel_p_over": {"en": "⌛ This duel has ended or expired.", "ru": "⌛ Эта дуэль уже закончилась или истекла.",
                    "ar": "⌛ انتهت هذه المبارزة أو انتهت مهلتها."},
    "duel_p_nocancel": {"en": "⛔️ Only the duel's creator can cancel it.", "ru": "⛔️ Отменить дуэль может только её создатель.",
                        "ar": "⛔️ فقط منشئ المبارزة يمكنه إلغاؤها."},
    "duel_p_notyou": {"en": "⛔️ This challenge isn't for you.", "ru": "⛔️ Этот вызов не для вас.", "ar": "⛔️ هذا التحدي ليس لك."},
    "duel_p_in": {"en": "✅ You're already in the list!", "ru": "✅ Вы уже в списке!", "ar": "✅ أنت مسجّل بالفعل!"},
    "duel_p_full": {"en": "👥 It's full!", "ru": "👥 Мест нет!", "ar": "👥 اكتمل العدد!"},
    "duel_p_joined": {"en": "✋ You're in!", "ru": "✋ Вы в игре!", "ar": "✋ تم تسجيلك!"},
    "duel_p_nostart": {"en": "⛔️ Only the creator can start it.", "ru": "⛔️ Начать может только создатель.",
                       "ar": "⛔️ فقط المنشئ يمكنه البدء."},
    "duel_p_min2": {"en": "👥 At least 2 players are needed!", "ru": "👥 Нужно минимум 2 игрока!", "ar": "👥 يلزم لاعبان على الأقل!"},
}
TRANSLATABLE.update(EXTRA_STR)
for _k, _d in EXTRA_STR.items():
    STR.setdefault(_k, {}).update(_d)

DEFAULT_PICK_TEXT = (
    "🌐 <b>زبان خود را انتخاب کنید</b>\n"
    "<b>Choose your language</b>\n"
    "<b>Выберите язык</b>\n"
    "<b>اختر لغتك</b>"
)


def t(key: str, lang: str = "fa") -> str:
    """متن ثابت رابط؛ اگه اونر از پنل عوضش کرده باشه (برای همون زبان) همون، وگرنه پیش‌فرض داخل UI."""
    v = db.cache.get(key if (not lang or lang == "fa") else f"{key}@{lang}")
    if v:
        return v
    d = UI[key]
    return d.get(lang) or d["fa"]


async def active_langs() -> list:
    return [c for c in LANG_ORDER if await db.gb("lang_" + c)]


async def default_lang() -> str:
    act = await active_langs()
    d = await db.get("lang_default")
    if d in act:
        return d
    return act[0] if act else "fa"


async def resolve(code) -> str:
    """زبان معتبر: اگه خاموش شده یا ناشناسه، زبان پیش‌فرض. اگه انتخاب زبان خاموش باشه همه پیش‌فرض."""
    if not await db.gb("lang_on"):
        return await default_lang()
    if code in LANGS and await db.gb("lang_" + code):
        return code
    return await default_lang()


async def picker_enabled() -> bool:
    return await db.gb("lang_on") and len(await active_langs()) > 1


async def _row_lang(private: bool, id_: int) -> str:
    table = "users" if private else "chats"
    row = await db.one(f"SELECT lang FROM {table} WHERE id=?", id_)
    return (row[0] or "") if row else ""


async def has_lang(private: bool, id_: int) -> bool:
    code = await _row_lang(private, id_)
    return code in LANGS and await db.gb("lang_" + code)


async def ctx_lang(private: bool, chat_id: int, user_id: int = 0) -> str:
    """زبان این مکالمه: تو پیوی زبان کاربر، تو گروه زبان گروه."""
    code = await _row_lang(True, user_id or chat_id) if private else await _row_lang(False, chat_id)
    return await resolve(code)


async def set_lang(private: bool, id_: int, code: str):
    table = "users" if private else "chats"
    await db.x(f"UPDATE {table} SET lang=? WHERE id=?", code, id_)


async def tr(key: str, lang: str = "fa") -> str:
    """متن قابل‌ویرایش به زبان lang: ویرایش اونر > ترجمه‌ی آماده > متن فارسی."""
    if lang and lang != "fa":
        custom = db.cache.get(f"{key}@{lang}")
        if custom is not None:
            return custom
        built = STR.get(key, {}).get(lang)
        # اسم ربات: اگه اونر اسم فارسی‌ش رو عوض کرده، همون برند تو همه‌ی زبان‌ها میمونه
        if built is not None and not (key == "bot_name" and "bot_name" in db.cache):
            return built
    return await db.get(key)


def lkey(key: str, lang: str) -> str:
    return key if lang == "fa" else f"{key}@{lang}"
