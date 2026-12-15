"""رجیستری مرکزی بازی‌های جدید (دوز، سنگ‌کاغذقیچی، حدس عدد، قرعه، کوییز، شطرنج، اونو، جدول برترین‌ها).

هر بازی یه «مشخصات» داره: عددها (nums)، متن‌ها (texts)، دکمه‌ها (btns = متن + رنگ)، فقط‌رنگ‌ها (cols)،
نمادها (syms) و کلیدهای روشن/خاموش (opts). از روی همین مشخصات خودکار ساخته میشه:
  • مقدار پیش‌فرض تو DEFAULTS دیتابیس،
  • ترجمه‌ی آماده (STR)، و ثبت تو TRANSLATABLE (تا هر زبان جدا قابل‌ویرایش باشه)،
  • فیلدهای پنل (mgpanel.py).
نام کلیدها:  mg_<بازی>_<نوع>_<نام>   نوع: n عدد | t متن | b متن دکمه | c رنگ | s نماد | o کلید روشن/خاموش
و  mg_<بازی>_on / _words / _label  برای روشن‌بودن، کلمه‌های شروع و نام نمایشی.
"""
from db import DEFAULTS, db
from i18n import STR, TRANSLATABLE, tr
from utils import fill

REG: dict = {}
ORDER = ["xo", "rps", "guess", "lot", "quiz", "chess", "uno", "top"]
NUMS: dict = {}  # (gid, name) -> (lo, hi)


def key(gid: str, kind: str, name: str) -> str:
    return f"mg_{gid}_{kind}_{name}"


def _game(gid, icon, fa, en, words):
    REG[gid] = dict(icon=icon, fa=fa, en=en, words=words, nums=[], texts=[], btns=[], cols=[], syms=[], opts=[])
    return REG[gid]


def num(g, name, default, lo, hi, label, prompt="", integer=True):
    g["nums"].append(dict(name=name, default=default, lo=lo, hi=hi, label=label, prompt=prompt, integer=integer))


def txt(g, name, fa, en, label, ph="", kind="html"):
    g["texts"].append(dict(name=name, fa=fa, en=en, label=label, ph=ph, kind=kind))


def btx(g, name, fa, en, color, label):
    g["btns"].append(dict(name=name, fa=fa, en=en, color=color, label=label))


def col(g, name, default, label):
    g["cols"].append(dict(name=name, default=default, label=label))


def sym(g, name, default, label, prompt=""):
    g["syms"].append(dict(name=name, default=default, label=label, prompt=prompt))


def opt(g, name, default, label):
    g["opts"].append(dict(name=name, default=default, label=label))


# ----------------------------------------------------------------------------------------------
# بخش مشترک بازی‌های دونفره (دوز / سنگ‌کاغذقیچی / شطرنج): دعوت، لابی و پاپ‌آپ‌ها
# ----------------------------------------------------------------------------------------------
def _inv(g, with_bot):
    num(g, "invite_secs", 60, 10, 600, "⏳ مهلت دعوت/لابی (ثانیه)", "چند ثانیه به حریف مهلت میدی قبول کنه یا بیاد.")
    ph = "<code>{creator}</code> <code>{target}</code> <code>{user}</code> <code>{secs}</code>"
    txt(g, "invite", "{icon} <b>{game}</b>\n{creator} ، {target} رو به بازی دعوت کرد!\n{target}، قبول می‌کنی؟ ({secs} ثانیه وقت داری)",
        "{icon} <b>{game}</b>\n{creator} challenged {target}!\n{target}, do you accept? ({secs}s to answer)", "⚔️ متن دعوت (ریپلای روی یه نفر)", ph)
    txt(g, "lobby", "{icon} <b>{game}</b>\n{creator} دنبال حریفه! هر کی می‌خواد باهاش بازی کنه دکمه‌ی پایین رو بزنه.\n⏳ {secs} ثانیه فرصت داری",
        "{icon} <b>{game}</b>\n{creator} is looking for an opponent! Tap the button below to play.\n⏳ {secs}s left", "👥 متن لابی (بدون ریپلای)", ph)
    txt(g, "expired", "⌛ دعوت بازی {game} منقضی شد؛ کسی نیومد.", "⌛ The {game} invitation expired.", "⌛ متن منقضی‌شدن", "")
    txt(g, "declined", "❌ {user} دعوت رو رد کرد.", "❌ {user} declined the invitation.", "❌ متن رد دعوت", ph)
    txt(g, "cancelled", "❌ بازی لغو شد.", "❌ The game was cancelled.", "❌ متن لغو", "")
    txt(g, "busy", "⏳ چند بازی باز تو این گروه هست؛ یکم صبر کن تموم شه.", "⏳ There are several open games here; wait a bit.", "⏳ متن «بازی باز زیاده»", "")
    txt(g, "gonly", "{icon} این بازی فقط تو گروه کار می‌کنه؛ منو تو یه گروه اضافه کن و با دوستات بازی کن 😉",
        "{icon} This game only works in groups; add me to a group and play with friends 😉", "💬 متن «فقط تو گروه»", "", "text")
    txt(g, "p_over", "⌛ این بازی تموم شده یا منقضی شده.", "⌛ This game is over or expired.", "پاپ‌آپ: بازی تموم شده", "", "text")
    txt(g, "p_notyou", "⛔️ این دعوت برای تو نیست.", "⛔️ This invitation isn't for you.", "پاپ‌آپ: دعوت برای تو نیست", "", "text")
    txt(g, "p_nocancel", "⛔️ فقط سازنده می‌تونه لغو کنه.", "⛔️ Only the creator can cancel.", "پاپ‌آپ: فقط سازنده لغو کنه", "", "text")
    txt(g, "p_self", "😅 با خودت که نمیشه بازی کرد!", "😅 You can't play against yourself!", "پاپ‌آپ: با خودت نمیشه", "", "text")
    btx(g, "accept", "✅ قبول", "✅ Accept", "green", "دکمه‌ی قبول")
    btx(g, "decline", "❌ رد", "❌ Decline", "red", "دکمه‌ی رد")
    btx(g, "join", "✋ می‌خوام بازی کنم", "✋ I'll play", "green", "دکمه‌ی پیوستن به لابی")
    btx(g, "cancel", "❌ لغو", "❌ Cancel", "red", "دکمه‌ی لغو")
    if with_bot:
        btx(g, "bot", "🤖 با ربات", "🤖 vs Bot", "blue", "دکمه‌ی بازی با ربات")
        opt(g, "bot_on", 1, "بازی با ربات")
        txt(g, "botname", "🤖 ربات", "🤖 Bot", "🤖 اسم ربات تو بازی", "", "text")


# ---------------------------------- ❌⭕ دوز ----------------------------------
_xo = _game("xo", "❌⭕", "دوز", "Tic-Tac-Toe", "دوز,xo,اکس او")
_inv(_xo, True)
num(_xo, "move_secs", 60, 10, 600, "⏱ مهلت هر حرکت (ثانیه)", "اگه نوبت کسی بیشتر از این طول بکشه می‌بازه.")
num(_xo, "bot_iq", 70, 0, 100, "🧠 هوش ربات (٪)", "درصد دفعاتی که ربات بهترین حرکت رو می‌زنه. ۱۰۰ = شکست‌ناپذیر، ۰ = کاملاً رندوم.")
opt(_xo, "random_first", 1, "شروع‌کننده‌ی رندوم")
btx(_xo, "empty", "▫️", "▫️", "none", "خانه‌ی خالی")
btx(_xo, "x", "❌", "❌", "blue", "خانه‌ی X")
btx(_xo, "o", "⭕", "⭕", "red", "خانه‌ی O")
col(_xo, "win", "green", "رنگ خانه‌های برنده")
btx(_xo, "resign", "🏳️ تسلیم", "🏳️ Resign", "red", "دکمه‌ی تسلیم")
_h = "{icon} <b>{game}</b>\n{xm} {x}  🆚  {om} {o}\n\n"
_hp = "<code>{xm}</code> <code>{om}</code> = نماد X و O | <code>{x}</code> <code>{o}</code> = بازیکن‌ها"
txt(_xo, "turn", _h + "👉 نوبت {turn}", _h + "👉 {turn}'s turn", "👉 متن نوبت", _hp + " <code>{turn}</code>")
txt(_xo, "win", _h + "🏆 {winner} برنده شد! 🎉", _h + "🏆 {winner} wins! 🎉", "🏆 متن برد", _hp + " <code>{winner}</code>")
txt(_xo, "draw", _h + "🤝 مساوی شد!", _h + "🤝 It's a draw!", "🤝 متن مساوی", _hp)
txt(_xo, "timeout", _h + "⌛ وقت {loser} تموم شد؛ {winner} برنده شد!", _h + "⌛ {loser} ran out of time; {winner} wins!", "⌛ متن تموم‌شدن وقت", _hp + " <code>{winner}</code> <code>{loser}</code>")
txt(_xo, "resigned", _h + "🏳️ {loser} تسلیم شد؛ {winner} برنده شد!", _h + "🏳️ {loser} resigned; {winner} wins!", "🏳️ متن تسلیم", _hp + " <code>{winner}</code> <code>{loser}</code>")
txt(_xo, "p_notturn", "⏳ نوبت تو نیست!", "⏳ It's not your turn!", "پاپ‌آپ: نوبت تو نیست", "", "text")
txt(_xo, "p_taken", "⛔️ این خونه پره!", "⛔️ That cell is taken!", "پاپ‌آپ: خونه پره", "", "text")
txt(_xo, "p_notplayer", "⛔️ تو تو این بازی نیستی.", "⛔️ You're not in this game.", "پاپ‌آپ: بازیکن نیستی", "", "text")

# ---------------------------------- ✊ سنگ‌کاغذقیچی ----------------------------------
_rps = _game("rps", "✊", "سنگ‌کاغذقیچی", "Rock Paper Scissors", "سنگ کاغذ قیچی,سنگ کاغذ قیچی بازی,rps")
_inv(_rps, True)
num(_rps, "target", 1, 1, 5, "🎯 تعداد برد لازم", "هر کی اول به این تعداد برد برسه برنده‌ست. ۱ = یک دور (پیش‌فرض)، ۲ = دو از سه، ...")
num(_rps, "pick_secs", 45, 10, 300, "⏱ مهلت انتخاب هر دور (ثانیه)", "کسی که انتخاب نکنه می‌بازه.")
btx(_rps, "rock", "🪨 سنگ", "🪨 Rock", "blue", "دکمه‌ی سنگ")
btx(_rps, "paper", "📄 کاغذ", "📄 Paper", "green", "دکمه‌ی کاغذ")
btx(_rps, "scissors", "✂️ قیچی", "✂️ Scissors", "red", "دکمه‌ی قیچی")
_rp = "<code>{a}</code> <code>{b}</code> = بازیکن‌ها | <code>{sa}</code> <code>{sb}</code> = امتیازها | <code>{target}</code> | <code>{last}</code> = نتیجه‌ی دور قبل"
_rh = "{icon} <b>{game}</b>\n{a}  🆚  {b}\n📊 امتیاز: <b>{sa}</b> - <b>{sb}</b>  (تا {target} برد)\n"
_rhe = "{icon} <b>{game}</b>\n{a}  🆚  {b}\n📊 Score: <b>{sa}</b> - <b>{sb}</b>  (first to {target})\n"
txt(_rps, "round", _rh + "{last}\n{a}: {sta}\n{b}: {stb}\n\n👇 مخفیانه انتخاب کن (فقط خودت می‌بینی)",
    _rhe + "{last}\n{a}: {sta}\n{b}: {stb}\n\n👇 Pick secretly (only you can see it)", "🎮 متن هر دور", _rp + " <code>{sta}</code> <code>{stb}</code>")
txt(_rps, "st_done", "✅ انتخاب کرد", "✅ picked", "✅ وضعیت «انتخاب کرد»", "", "text")
txt(_rps, "st_wait", "⏳ منتظره", "⏳ waiting", "⏳ وضعیت «منتظره»", "", "text")
txt(_rps, "r_win", "{pa} 🆚 {pb}\n👉 {winner} این دور رو برد!\n", "{pa} 🆚 {pb}\n👉 {winner} won this round!\n", "🏅 نتیجه‌ی دور (برد)", "<code>{pa}</code> <code>{pb}</code> = انتخاب‌ها | <code>{winner}</code>")
txt(_rps, "r_draw", "{pa} 🆚 {pb}\n🤝 مساوی! دوباره...\n", "{pa} 🆚 {pb}\n🤝 Draw! Again...\n", "🤝 نتیجه‌ی دور (مساوی)", "<code>{pa}</code> <code>{pb}</code>")
txt(_rps, "final", _rh + "{last}\n🏆 {winner} برنده شد! 🎉", _rhe + "{last}\n🏆 {winner} wins! 🎉", "🏆 متن پایان بازی", _rp + " <code>{winner}</code>")
txt(_rps, "timeout", _rh + "\n⌛ {loser} انتخاب نکرد؛ {winner} برنده شد!", _rhe + "\n⌛ {loser} didn't pick; {winner} wins!", "⌛ متن تموم‌شدن وقت", _rp + " <code>{winner}</code> <code>{loser}</code>")
txt(_rps, "idle", "⌛ هیچکس انتخاب نکرد؛ بازی لغو شد.", "⌛ Nobody picked; the game was cancelled.", "⌛ متن «هیچکس انتخاب نکرد»", "")
txt(_rps, "p_picked", "✅ انتخابت ثبت شد: {pick}", "✅ Your pick: {pick}", "پاپ‌آپ: انتخاب ثبت شد", "<code>{pick}</code>", "text")
txt(_rps, "p_again", "✅ قبلاً انتخاب کردی؛ صبر کن حریفت هم انتخاب کنه.", "✅ You already picked; wait for your opponent.", "پاپ‌آپ: قبلاً انتخاب کردی", "", "text")
txt(_rps, "p_notplayer", "⛔️ تو تو این بازی نیستی.", "⛔️ You're not in this game.", "پاپ‌آپ: بازیکن نیستی", "", "text")

# ---------------------------------- 🔢 حدس عدد ----------------------------------
_gs = _game("guess", "🔢", "حدس عدد", "Number Guess", "حدس عدد,حدس بزن")
num(_gs, "max_def", 100, 10, 1000000, "🔝 بیشترین عدد (پیش‌فرض)", "عدد پنهان بین ۱ تا این عدده. کاربر هم می‌تونه بنویسه «حدس عدد ۵۰۰».")
num(_gs, "secs", 300, 30, 3600, "⏳ مدت بازی (ثانیه)", "بعد از این مدت بازی تموم میشه و عدد اعلام میشه.")
num(_gs, "cd", 1, 0, 30, "⏱ فاصله‌ی دو حدس هر نفر (ثانیه)", "برای جلوگیری از اسپم. ۰ = بدون محدودیت.")
num(_gs, "max_tries", 0, 0, 1000, "🎟 حداکثر حدس هر نفر", "۰ = نامحدود.")
btx(_gs, "stop", "🛑 پایان بازی", "🛑 End game", "red", "دکمه‌ی پایان بازی")
_gp = "<code>{lo}</code> <code>{hi}</code> = بازه‌ی فعلی | <code>{number}</code> = عدد پنهان | <code>{tries}</code> = تعداد حدس‌ها | <code>{secs}</code>"
txt(_gs, "start", "{icon} <b>{game}</b>\nیه عدد بین <b>{lo}</b> و <b>{hi}</b> انتخاب کردم! 🤫\nهرکی می‌خواد، عدد رو تو گروه بنویسه؛ من میگم «بالاتر» یا «پایین‌تر».\nاولین نفری که درست بزنه برنده‌ست!\n⏳ {secs} ثانیه وقت دارین",
    "{icon} <b>{game}</b>\nI picked a number between <b>{lo}</b> and <b>{hi}</b>! 🤫\nType a number in the chat; I'll say higher or lower.\nThe first to get it wins!\n⏳ {secs}s", "🚀 متن شروع", _gp)
txt(_gs, "higher", "⬆️ بالاتر! ({lo} تا {hi})", "⬆️ Higher! ({lo} to {hi})", "⬆️ متن «بالاتر»", _gp)
txt(_gs, "lower", "⬇️ پایین‌تر! ({lo} تا {hi})", "⬇️ Lower! ({lo} to {hi})", "⬇️ متن «پایین‌تر»", _gp)
txt(_gs, "win", "🎉 {winner} درست حدس زد! عدد <b>{number}</b> بود (بعد از {tries} حدس) 🏆",
    "🎉 {winner} got it! The number was <b>{number}</b> (after {tries} guesses) 🏆", "🏆 متن برنده", _gp + " <code>{winner}</code>")
txt(_gs, "timeout", "⌛ وقت تموم شد! عدد <b>{number}</b> بود.", "⌛ Time's up! The number was <b>{number}</b>.", "⌛ متن تموم‌شدن وقت", _gp)
txt(_gs, "stopped", "🛑 بازی تموم شد. عدد <b>{number}</b> بود.", "🛑 Game ended. The number was <b>{number}</b>.", "🛑 متن پایان دستی", _gp)
txt(_gs, "busy", "⏳ یه بازی حدس عدد همین الان تو این چت در جریانه.", "⏳ A guessing game is already running here.", "⏳ متن «بازی در جریانه»", "")
txt(_gs, "p_nostop", "⛔️ فقط سازنده یا ادمین می‌تونه بازی رو تموم کنه.", "⛔️ Only the creator or an admin can end the game.", "پاپ‌آپ: فقط سازنده", "", "text")
txt(_gs, "p_over", "⌛ این بازی تموم شده.", "⌛ This game is over.", "پاپ‌آپ: بازی تموم شده", "", "text")
txt(_gs, "no_tries", "😅 {user}، حدس‌هات تموم شد!", "😅 {user}, you're out of guesses!", "😅 متن «حدس‌ها تموم شد»", "<code>{user}</code>")

# ---------------------------------- 🎰 قرعه‌کشی ----------------------------------
_lt = _game("lot", "🎰", "قرعه‌کشی", "Lottery", "قرعه,قرعه کشی")
num(_lt, "max_winners", 10, 1, 50, "🏆 حداکثر برنده", "کاربر می‌تونه بنویسه «قرعه ۳» تا ۳ نفر انتخاب بشن.")
num(_lt, "frames", 4, 0, 10, "🎞 تعداد فریم انیمیشن", "۰ = بدون انیمیشن (مستقیم نتیجه).")
num(_lt, "delay", 0.8, 0.3, 3, "⏱ فاصله‌ی فریم‌ها (ثانیه)", "", False)
num(_lt, "cd", 10, 0, 3600, "⏱ فاصله‌ی دو قرعه تو هر گروه (ثانیه)")
num(_lt, "days", 0, 0, 365, "📆 فقط اعضای فعال N روز اخیر", "۰ = همه‌ی اعضای دیده‌شده. (ربات فقط کسانی رو می‌شناسه که بعد از اضافه‌شدنش پیام داده‌ان.)")
opt(_lt, "admin_only", 0, "فقط ادمین‌ها")
opt(_lt, "exclude_self", 0, "خودِ قرعه‌کش شرکت نکنه")
txt(_lt, "spin", "🎰 <b>قرعه‌کشی</b>{prize}\n\n🎲 {name} ...", "🎰 <b>Lottery</b>{prize}\n\n🎲 {name} ...", "🎞 متن انیمیشن", "<code>{name}</code> = اسم تصادفی | <code>{prize}</code>")
txt(_lt, "prize", "\n🎁 جایزه: <b>{prize}</b>", "\n🎁 Prize: <b>{prize}</b>", "🎁 قالب جایزه", "<code>{prize}</code> (کاربر می‌نویسه «قرعه ۲ سکه»)")
txt(_lt, "result", "🎉 <b>نتیجه‌ی قرعه‌کشی</b>{prize}\n\n{winners}", "🎉 <b>Lottery result</b>{prize}\n\n{winners}", "🏁 متن نتیجه", "<code>{winners}</code> = لیست برنده‌ها | <code>{prize}</code> | <code>{n}</code>")
txt(_lt, "row", "🏆 {mention}", "🏆 {mention}", "🏆 قالب هر برنده", "<code>{rank}</code> <code>{mention}</code> <code>{name}</code> <code>{username}</code>")
txt(_lt, "few", "\n\nℹ️ فقط {n} نفر پیدا شد.", "\n\nℹ️ Only {n} people could be found.", "ℹ️ متن «کمتر از درخواست»", "<code>{n}</code>")
txt(_lt, "empty", "😕 هنوز عضوی ندیدم که بشه قرعه انداخت؛ بذار اعضا تو گروه پیام بدن.", "😕 I haven't seen any members yet; let people chat first.", "😕 متن «عضوی نیست»", "")
txt(_lt, "gonly", "🎰 قرعه‌کشی فقط تو گروه کار می‌کنه.", "🎰 The lottery only works in groups.", "💬 متن «فقط تو گروه»", "", "text")
txt(_lt, "noadmin", "⛔️ فقط ادمین‌ها می‌تونن قرعه‌کشی کنن.", "⛔️ Only admins can run a lottery.", "⛔️ متن «فقط ادمین»", "", "text")

# ---------------------------------- 🧠 کوییز ----------------------------------
_qz = _game("quiz", "🧠", "کوییز", "Quiz", "کوییز,کویز,quiz")
num(_qz, "n", 5, 1, 20, "❓ تعداد سؤال هر کوییز", "کاربر می‌تونه بنویسه «کوییز ۱۰».")
num(_qz, "secs", 20, 5, 120, "⏱ زمان هر سؤال (ثانیه)")
num(_qz, "bonus", 1, 0, 5, "⚡ امتیاز اضافه‌ی اولین جواب درست", "۰ = خاموش.")
num(_qz, "pause", 3, 0, 30, "⏸ مکث بین سؤال‌ها (ثانیه)")
num(_qz, "cd", 20, 0, 3600, "⏱ فاصله‌ی دو کوییز تو هر چت (ثانیه)")
opt(_qz, "admin_only", 0, "فقط ادمین‌ها")
opt(_qz, "show_answer", 1, "اعلام جواب بعد از هر سؤال")
txt(_qz, "q_title", "{i}/{n} · {q}", "{i}/{n} · {q}", "📝 قالب عنوان سؤال (نظرسنجی)", "<code>{i}</code> <code>{n}</code> <code>{q}</code> (متن ساده؛ بدون فرمت)", "text")
txt(_qz, "start", "{icon} <b>{game}</b> شروع شد!\n{n} سؤال، هر کدوم {secs} ثانیه.\nبا نظرسنجی‌ها جواب بدین؛ هر جواب درست ۱ امتیاز، اولین نفر امتیاز اضافه هم می‌گیره ⚡",
    "{icon} <b>{game}</b> started!\n{n} questions, {secs}s each.\nAnswer with the polls; 1 point per correct answer, plus a bonus for the first one ⚡", "🚀 متن شروع", "<code>{n}</code> <code>{secs}</code> <code>{bonus}</code>")
txt(_qz, "answer", "✅ پاسخ درست: <b>{answer}</b>\n🥇 اولین نفر: {first}", "✅ Correct answer: <b>{answer}</b>\n🥇 First: {first}", "✅ متن جواب (کسی درست زد)", "<code>{answer}</code> <code>{first}</code>")
txt(_qz, "answer_none", "✅ پاسخ درست: <b>{answer}</b>\n😅 کسی درست جواب نداد", "✅ Correct answer: <b>{answer}</b>\n😅 Nobody got it", "😅 متن جواب (هیچکس درست نزد)", "<code>{answer}</code>")
txt(_qz, "board", "🏁 <b>پایان کوییز</b>\n\n{rows}\n\n🏆 برنده: {winner}", "🏁 <b>Quiz finished</b>\n\n{rows}\n\n🏆 Winner: {winner}", "🏁 متن جدول نهایی", "<code>{rows}</code> <code>{winner}</code>")
txt(_qz, "row", "{medal} {name} — <b>{pts}</b> امتیاز", "{medal} {name} — <b>{pts}</b> pts", "📋 قالب هر ردیف جدول", "<code>{medal}</code> <code>{name}</code> <code>{pts}</code> <code>{correct}</code>")
txt(_qz, "nowin", "کسی امتیازی نگرفت 😅", "Nobody scored 😅", "😅 متن «بدون برنده»", "")
txt(_qz, "empty", "😕 بانک سؤال خالیه؛ اونر باید از پنل سؤال اضافه کنه.", "😕 The question bank is empty; the owner must add questions in the panel.", "😕 متن «بانک خالیه»", "")
txt(_qz, "busy", "⏳ یه کوییز همین الان تو این چت در جریانه.", "⏳ A quiz is already running here.", "⏳ متن «کوییز در جریانه»", "")
txt(_qz, "noadmin", "⛔️ فقط ادمین‌ها می‌تونن کوییز شروع کنن.", "⛔️ Only admins can start a quiz.", "⛔️ متن «فقط ادمین»", "", "text")

# ---------------------------------- ♟ شطرنج ----------------------------------
_ch = _game("chess", "♟", "شطرنج", "Chess", "شطرنج,chess")
_inv(_ch, False)
num(_ch, "move_secs", 300, 30, 3600, "⏱ مهلت هر حرکت (ثانیه)", "اگه نوبت کسی بیشتر از این طول بکشه می‌بازه.")
opt(_ch, "flip", 1, "چرخش صفحه (نوبت‌دار پایین)")
sym(_ch, "pieces", "♙,♘,♗,♖,♕,♔,♟,♞,♝,♜,♛,♚", "♟ نماد مهره‌ها",
    "۱۲ نماد با کاما به ترتیب: پیاده، اسب، فیل، رخ، وزیر، شاه برای <b>سفید</b> و بعد همین ۶ تا برای <b>سیاه</b>.\nمثال پیش‌فرض: <code>♙,♘,♗,♖,♕,♔,♟,♞,♝,♜,♛,♚</code>")
btx(_ch, "light", "⬜", "⬜", "none", "خانه‌ی روشن (خالی)")
btx(_ch, "dark", "⬛", "⬛", "none", "خانه‌ی تیره (خالی)")
col(_ch, "sel", "green", "رنگ مهره‌ی انتخاب‌شده")
col(_ch, "move", "blue", "رنگ مقصدهای مجاز")
col(_ch, "last", "none", "رنگ آخرین حرکت")
col(_ch, "check", "red", "رنگ شاهِ زیر کیش")
btx(_ch, "resign", "🏳️ تسلیم", "🏳️ Resign", "red", "دکمه‌ی تسلیم")
btx(_ch, "draw", "🤝 پیشنهاد مساوی", "🤝 Offer draw", "blue", "دکمه‌ی پیشنهاد مساوی")
btx(_ch, "draw_yes", "✅ قبول مساوی", "✅ Accept draw", "green", "دکمه‌ی قبول مساوی")
btx(_ch, "draw_no", "❌ رد", "❌ Decline", "red", "دکمه‌ی رد مساوی")
btx(_ch, "promo_cancel", "↩️ برگشت", "↩️ Back", "none", "دکمه‌ی برگشت (ارتقا)")
_cp = "<code>{white}</code> <code>{black}</code> = بازیکن‌ها | <code>{turn}</code> = نوبت‌دار"
_chh = "{icon} <b>{game}</b>\n⚪️ {white}  🆚  ⚫️ {black}\n\n"
txt(_ch, "turn", _chh + "👉 نوبت {turn}{check}{last}", _chh + "👉 {turn}'s turn{check}{last}", "👉 متن نوبت", _cp + " <code>{check}</code> <code>{last}</code>")
txt(_ch, "t_check", " — ⚠️ کیش!", " — ⚠️ Check!", "⚠️ عبارت «کیش»", "", "text")
txt(_ch, "t_last", "\n🕘 آخرین حرکت: <code>{move}</code>", "\n🕘 Last move: <code>{move}</code>", "🕘 عبارت آخرین حرکت", "<code>{move}</code>")
txt(_ch, "mate", _chh + "♚ کیش‌مات! {winner} برنده شد 🏆", _chh + "♚ Checkmate! {winner} wins 🏆", "♚ متن کیش‌مات", _cp + " <code>{winner}</code>")
txt(_ch, "stalemate", _chh + "🤝 پات! بازی مساوی شد.", _chh + "🤝 Stalemate! It's a draw.", "🤝 متن پات", _cp)
txt(_ch, "draw_agreed", _chh + "🤝 با توافق مساوی شد.", _chh + "🤝 Draw by agreement.", "🤝 متن مساوی با توافق", _cp)
txt(_ch, "draw_material", _chh + "🤝 مهره‌ی کافی برای مات نمونده؛ مساوی!", _chh + "🤝 Insufficient material; draw!", "🤝 متن مساوی (مهره‌ی ناکافی)", _cp)
txt(_ch, "draw_50", _chh + "🤝 قانون ۵۰ حرکت؛ مساوی!", _chh + "🤝 Fifty-move rule; draw!", "🤝 متن مساوی (۵۰ حرکت)", _cp)
txt(_ch, "draw_rep", _chh + "🤝 تکرار سه‌باره‌ی وضعیت؛ مساوی!", _chh + "🤝 Threefold repetition; draw!", "🤝 متن مساوی (تکرار)", _cp)
txt(_ch, "timeout", _chh + "⌛ وقت {loser} تموم شد؛ {winner} برنده شد!", _chh + "⌛ {loser} ran out of time; {winner} wins!", "⌛ متن تموم‌شدن وقت", _cp + " <code>{winner}</code> <code>{loser}</code>")
txt(_ch, "resigned", _chh + "🏳️ {loser} تسلیم شد؛ {winner} برنده شد!", _chh + "🏳️ {loser} resigned; {winner} wins!", "🏳️ متن تسلیم", _cp + " <code>{winner}</code> <code>{loser}</code>")
txt(_ch, "offer", _chh + "🤝 {user} پیشنهاد مساوی داد؛ {other}، قبول می‌کنی؟", _chh + "🤝 {user} offers a draw; {other}, do you accept?", "🤝 متن پیشنهاد مساوی", _cp + " <code>{user}</code> <code>{other}</code>")
txt(_ch, "promo", _chh + "👑 مهره‌ی ارتقا رو انتخاب کن:", _chh + "👑 Choose the promotion piece:", "👑 متن انتخاب ارتقا", _cp)
txt(_ch, "p_notturn", "⏳ نوبت تو نیست!", "⏳ It's not your turn!", "پاپ‌آپ: نوبت تو نیست", "", "text")
txt(_ch, "p_notplayer", "⛔️ تو تو این بازی نیستی.", "⛔️ You're not in this game.", "پاپ‌آپ: بازیکن نیستی", "", "text")
txt(_ch, "p_mine", "♟ یه مهره‌ی خودت (که بتونه حرکت کنه) رو انتخاب کن.", "♟ Pick one of your pieces that can move.", "پاپ‌آپ: مهره‌ی خودت", "", "text")
txt(_ch, "p_illegal", "⛔️ این حرکت مجاز نیست.", "⛔️ That move isn't legal.", "پاپ‌آپ: حرکت غیرمجاز", "", "text")
txt(_ch, "p_offer_self", "⏳ منتظر جواب حریفی...", "⏳ Waiting for your opponent...", "پاپ‌آپ: منتظر جواب", "", "text")
txt(_ch, "p_declined", "❌ حریف مساوی رو رد کرد.", "❌ Your draw offer was declined.", "پاپ‌آپ: رد مساوی", "", "text")

# ---------------------------------- 🃏 اونو ----------------------------------
_un = _game("uno", "🃏", "اونو", "UNO", "اونو,uno")
num(_un, "join_secs", 60, 10, 600, "⏳ مهلت پیوستن (ثانیه)", "بعد از این مدت با ≥۲ نفر خودکار شروع میشه.")
num(_un, "max_players", 6, 2, 10, "👥 حداکثر بازیکن")
num(_un, "start_cards", 7, 3, 10, "🎴 تعداد کارت اول هر نفر")
num(_un, "turn_secs", 60, 15, 600, "⏱ مهلت هر نوبت (ثانیه)", "اگه کسی دیر کنه خودکار یه کارت می‌کشه و نوبت رد میشه؛ دو بار پشت‌سرهم دیر کنه از بازی حذف میشه.")
sym(_un, "colors", "🔴,🟡,🟢,🔵", "🎨 نماد رنگ‌ها", "۴ نماد با کاما به ترتیب: قرمز، زرد، سبز، آبی.\nمثال: <code>🔴,🟡,🟢,🔵</code>")
sym(_un, "symbols", "🚫,🔄,+2,🌈,+4", "🔣 نماد کارت‌های ویژه", "۵ نماد با کاما به ترتیب: رد (Skip)، برگشت (Reverse)، ۲ کارت (Draw Two)، جوکر (Wild)، جوکر +۴.\nمثال: <code>🚫,🔄,+2,🌈,+4</code>")
col(_un, "r", "red", "رنگ دکمه‌ی کارت قرمز")
col(_un, "y", "none", "رنگ دکمه‌ی کارت زرد")
col(_un, "g", "green", "رنگ دکمه‌ی کارت سبز")
col(_un, "b", "blue", "رنگ دکمه‌ی کارت آبی")
col(_un, "w", "none", "رنگ دکمه‌ی کارت جوکر")
btx(_un, "join", "✋ شرکت می‌کنم", "✋ I'm in", "green", "دکمه‌ی شرکت")
btx(_un, "go", "▶️ شروع", "▶️ Start", "blue", "دکمه‌ی شروع")
btx(_un, "cancel", "❌ لغو", "❌ Cancel", "red", "دکمه‌ی لغو")
btx(_un, "hand", "🃏 دست من", "🃏 My hand", "blue", "دکمه‌ی دست من (زیر پیام گروه)")
btx(_un, "draw", "📥 کارت بکش", "📥 Draw a card", "blue", "دکمه‌ی کشیدن کارت")
btx(_un, "pass", "⏭ رد کن", "⏭ Pass", "none", "دکمه‌ی رد کردن نوبت")
btx(_un, "stop", "🛑 پایان بازی", "🛑 End game", "red", "دکمه‌ی پایان بازی (سازنده/ادمین)")
_up = "<code>{top}</code> = کارت روی میز | <code>{color}</code> = رنگ فعلی | <code>{players}</code> | <code>{turn}</code> = نوبت‌دار | <code>{last}</code> = آخرین اتفاق"
txt(_un, "lobby", "{icon} <b>{game}</b>\n{creator} یه بازی اونو باز کرد! هر کی می‌خواد، دکمه‌ی شرکت رو بزنه.\n\n👥 <b>بازیکن‌ها ({n}/{max}):</b>\n{players}\n\n⏳ حداقل ۲ نفر لازمه؛ {secs} ثانیه‌ی دیگه خودکار شروع میشه.\nℹ️ کارت‌های هر نفر تو <b>پیوی ربات</b> میاد؛ اگه ربات رو استارت نکردی بعد از زدن دکمه راهنمایی میشی.",
    "{icon} <b>{game}</b>\n{creator} opened a UNO game! Tap join to play.\n\n👥 <b>Players ({n}/{max}):</b>\n{players}\n\n⏳ At least 2 players needed; starts automatically in {secs}s.\nℹ️ Your cards arrive in the bot's <b>private chat</b>; if you haven't started the bot you'll be guided after tapping join.",
    "👥 متن لابی", "<code>{creator}</code> <code>{players}</code> <code>{n}</code> <code>{max}</code> <code>{secs}</code>")
txt(_un, "board", "{icon} <b>{game}</b>\n\n🃏 کارت روی میز: <b>{top}</b>\n🎨 رنگ فعلی: {color}\n\n👥 {players}\n\n{last}\n⏳ نوبت: {turn}",
    "{icon} <b>{game}</b>\n\n🃏 Top card: <b>{top}</b>\n🎨 Current color: {color}\n\n👥 {players}\n\n{last}\n⏳ Turn: {turn}", "🎴 متن صفحه‌ی بازی (گروه)", _up)
txt(_un, "player_row", "{mark} {name} — {cards} کارت", "{mark} {name} — {cards} cards", "👤 قالب هر بازیکن", "<code>{mark}</code> (▶️ نوبت‌دار) <code>{name}</code> <code>{cards}</code>")
txt(_un, "win", "{icon} <b>{game}</b>\n\n🏆 {winner} برنده‌ی اونو شد! 🎉", "{icon} <b>{game}</b>\n\n🏆 {winner} wins UNO! 🎉", "🏆 متن برنده", "<code>{winner}</code>")
txt(_un, "ended", "🛑 بازی اونو تموم شد.", "🛑 The UNO game ended.", "🛑 متن پایان دستی", "")
txt(_un, "lonely", "{icon} <b>{game}</b>\n\n🏆 {winner} آخرین بازیکن موند و برنده شد!", "{icon} <b>{game}</b>\n\n🏆 {winner} is the last player standing and wins!", "🏆 متن «آخرین بازیکن»", "<code>{winner}</code>")
txt(_un, "expired", "⌛ بازی اونو لغو شد؛ بازیکن کافی نبود.", "⌛ The UNO game was cancelled: not enough players.", "⌛ متن لغو (کم‌بازیکن)", "")
txt(_un, "cancelled", "❌ بازی اونو لغو شد.", "❌ The UNO game was cancelled.", "❌ متن لغو", "")
txt(_un, "busy", "⏳ یه بازی اونو همین الان تو این گروه هست.", "⏳ A UNO game is already open in this group.", "⏳ متن «بازی باز هست»", "")
txt(_un, "gonly", "🃏 اونو فقط تو گروه کار می‌کنه؛ منو تو یه گروه اضافه کن 😉", "🃏 UNO only works in groups; add me to a group 😉", "💬 متن «فقط تو گروه»", "", "text")
txt(_un, "ev_start", "🎬 بازی شروع شد!", "🎬 The game started!", "🎬 رویداد: شروع", "")
txt(_un, "ev_play", "🃏 {user} کارت {card} انداخت.", "🃏 {user} played {card}.", "🃏 رویداد: کارت انداخت", "<code>{user}</code> <code>{card}</code>")
txt(_un, "ev_draw", "📥 {user} یه کارت کشید.", "📥 {user} drew a card.", "📥 رویداد: کارت کشید", "<code>{user}</code>")
txt(_un, "ev_pass", "⏭ {user} نوبتش رو رد کرد.", "⏭ {user} passed.", "⏭ رویداد: رد کرد", "<code>{user}</code>")
txt(_un, "ev_skip", "🚫 نوبت {user} رد شد!", "🚫 {user} was skipped!", "🚫 رویداد: رد شدن نوبت", "<code>{user}</code>")
txt(_un, "ev_rev", "🔄 جهت بازی برعکس شد!", "🔄 Direction reversed!", "🔄 رویداد: برعکس شدن", "")
txt(_un, "ev_draw_n", "➕ {user} {n} کارت گرفت و نوبتش رد شد!", "➕ {user} drew {n} cards and was skipped!", "➕ رویداد: گرفتن چند کارت", "<code>{user}</code> <code>{n}</code>")
txt(_un, "ev_color", "🎨 رنگ شد {color}", "🎨 Color changed to {color}", "🎨 رویداد: عوض شدن رنگ", "<code>{color}</code>")
txt(_un, "ev_uno", "🔊 <b>اونو!</b> {user} فقط یه کارت داره!", "🔊 <b>UNO!</b> {user} has one card left!", "🔊 رویداد: اونو", "<code>{user}</code>")
txt(_un, "ev_timeout", "⌛ {user} دیر کرد؛ یه کارت گرفت.", "⌛ {user} was too slow and drew a card.", "⌛ رویداد: دیر کرد", "<code>{user}</code>")
txt(_un, "ev_kick", "🚪 {user} دو بار دیر کرد و از بازی حذف شد.", "🚪 {user} timed out twice and was removed.", "🚪 رویداد: حذف", "<code>{user}</code>")
txt(_un, "pv_hand", "{icon} <b>{game}</b>\n🃏 روی میز: <b>{top}</b> | رنگ: {color}\n🎴 {n} کارت داری\n\n{state}",
    "{icon} <b>{game}</b>\n🃏 Top card: <b>{top}</b> | Color: {color}\n🎴 You have {n} cards\n\n{state}", "🎴 متن دست (پیوی)", "<code>{top}</code> <code>{color}</code> <code>{n}</code> <code>{state}</code>")
txt(_un, "st_turn", "👉 نوبت توئه!", "👉 It's your turn!", "👉 وضعیت: نوبت توئه", "")
txt(_un, "st_wait", "⏳ نوبت {turn}", "⏳ {turn}'s turn", "⏳ وضعیت: منتظر", "<code>{turn}</code>")
txt(_un, "st_drawn", "👉 کارتی که کشیدی رو می‌تونی بندازی یا نوبتت رو رد کنی.", "👉 You may play the card you drew, or pass.", "👉 وضعیت: بعد از کشیدن", "")
txt(_un, "st_color", "🎨 یه رنگ انتخاب کن:", "🎨 Choose a color:", "🎨 وضعیت: انتخاب رنگ", "")
txt(_un, "st_over", "🏁 بازی تموم شد.", "🏁 The game is over.", "🏁 وضعیت: بازی تموم شد", "")
txt(_un, "pv_joined", "✅ به بازی اونو پیوستی! برگرد به گروه 😉", "✅ You joined the UNO game! Head back to the group 😉", "✅ متن پیوی: پیوستی", "")
txt(_un, "pv_over", "⌛ این بازی دیگه باز نیست.", "⌛ That game isn't open anymore.", "⌛ متن پیوی: بازی بسته‌ست", "")
txt(_un, "p_start_pm", "📩 اول ربات رو تو پیوی استارت کن (صفحه‌ای که باز میشه) و بعد برگرد و دوباره دکمه رو بزن.", "📩 First start the bot in private (the page that opens), then come back and tap again.", "پاپ‌آپ: اول استارت کن", "", "text")
txt(_un, "p_in", "✅ تو تو لیستی!", "✅ You're already in!", "پاپ‌آپ: تو لیستی", "", "text")
txt(_un, "p_full", "👥 ظرفیت پره!", "👥 It's full!", "پاپ‌آپ: ظرفیت پره", "", "text")
txt(_un, "p_joined", "✋ ثبت شدی! دستت تو پیوی میاد.", "✋ You're in! Your hand arrives in private.", "پاپ‌آپ: ثبت شدی", "", "text")
txt(_un, "p_nocancel", "⛔️ فقط سازنده می‌تونه این کار رو بکنه.", "⛔️ Only the creator can do that.", "پاپ‌آپ: فقط سازنده", "", "text")
txt(_un, "p_min2", "👥 حداقل ۲ نفر لازمه!", "👥 At least 2 players are needed!", "پاپ‌آپ: حداقل ۲ نفر", "", "text")
txt(_un, "p_over", "⌛ این بازی تموم شده یا منقضی شده.", "⌛ This game is over or expired.", "پاپ‌آپ: بازی تموم شده", "", "text")
txt(_un, "p_notplayer", "⛔️ تو تو این بازی نیستی.", "⛔️ You're not in this game.", "پاپ‌آپ: بازیکن نیستی", "", "text")
txt(_un, "p_notturn", "⏳ نوبت تو نیست!", "⏳ It's not your turn!", "پاپ‌آپ: نوبت تو نیست", "", "text")
txt(_un, "p_cant", "⛔️ این کارت الان قابل بازی نیست.", "⛔️ You can't play that card now.", "پاپ‌آپ: کارت قابل بازی نیست", "", "text")
txt(_un, "p_hand_sent", "📩 دستت تو پیوی ربات فرستاده شد.", "📩 Your hand was sent in private.", "پاپ‌آپ: دست فرستاده شد", "", "text")

# ---------------------------------- 🏆 جدول برترین‌ها ----------------------------------
_tp = _game("top", "🏆", "جدول برترین‌ها", "Leaderboard", "جدول,جدول برترین ها,top")
num(_tp, "n", 10, 3, 30, "🔢 تعداد نفرات جدول")
num(_tp, "min_games", 1, 1, 1000, "🎮 حداقل بازی برای حضور تو جدول")
opt(_tp, "count_bot", 0, "حساب‌کردن بازی با ربات (دوز/سنگ‌کاغذقیچی)")
sym(_tp, "medals", "🥇,🥈,🥉", "🏅 مدال‌های ۳ نفر اول", "۳ نماد با کاما. بقیه با شماره نمایش داده میشن.\nمثال: <code>🥇,🥈,🥉</code>")
sym(_tp, "cmds", "top,leaderboard", "⌨️ دستورهای جدول", "اسم دستورها (بدون /) با کاما. مثال: <code>top,leaderboard</code>")
btx(_tp, "p_day", "📅 امروز", "📅 Today", "blue", "دکمه‌ی «امروز»")
btx(_tp, "p_week", "🗓 هفته", "🗓 Week", "blue", "دکمه‌ی «هفته»")
btx(_tp, "p_all", "♾ همیشه", "♾ All time", "blue", "دکمه‌ی «همیشه»")
btx(_tp, "filter", "🎮 {game}", "🎮 {game}", "green", "دکمه‌ی فیلتر بازی")
col(_tp, "sel", "green", "رنگ بازه‌ی انتخاب‌شده")
_tpp = "<code>{group}</code> <code>{period}</code> <code>{game}</code>"
txt(_tp, "title", "🏆 <b>جدول برترین‌های {group}</b>\n📅 {period} | 🎮 {game}\n", "🏆 <b>{group} leaderboard</b>\n📅 {period} | 🎮 {game}\n", "🏆 متن بالای جدول", _tpp)
txt(_tp, "row", "{medal} {name} — <b>{wins}</b> برد از {games} بازی ({rate}٪)", "{medal} {name} — <b>{wins}</b> wins of {games} games ({rate}%)", "📋 قالب هر ردیف",
    "<code>{medal}</code> <code>{name}</code> <code>{username}</code> <code>{mention}</code> <code>{wins}</code> <code>{games}</code> <code>{rate}</code>")
txt(_tp, "footer", "", "", "📝 متن پایین جدول (اختیاری)", _tpp, "html")
txt(_tp, "empty", "😕 هنوز بازی‌ای ثبت نشده؛ یه «تاس» یا «دوز» شروع کنین!", "😕 No games recorded yet; start a dice or tic-tac-toe game!", "😕 متن «جدول خالیه»", "")
txt(_tp, "per_day", "۲۴ ساعت اخیر", "last 24 hours", "📅 نام بازه: امروز", "", "text")
txt(_tp, "per_week", "۷ روز اخیر", "last 7 days", "🗓 نام بازه: هفته", "", "text")
txt(_tp, "per_all", "همیشه", "all time", "♾ نام بازه: همیشه", "", "text")
txt(_tp, "f_all", "همه‌ی بازی‌ها", "all games", "🎮 نام فیلتر: همه", "", "text")
txt(_tp, "f_solo", "تک‌نفره (ایموجی)", "solo (emoji)", "🎲 نام فیلتر: تک‌نفره", "", "text")
txt(_tp, "f_duel", "دوئل‌ها", "duels", "⚔️ نام فیلتر: دوئل", "", "text")
txt(_tp, "pv_title", "📊 <b>آمار تو</b>\n", "📊 <b>Your stats</b>\n", "📊 متن بالای آمار پیوی", "")
txt(_tp, "pv_row", "{game}: <b>{wins}</b> برد از {games} بازی", "{game}: <b>{wins}</b> wins of {games} games", "📋 قالب ردیف آمار پیوی", "<code>{game}</code> <code>{wins}</code> <code>{games}</code>")
txt(_tp, "pv_empty", "😕 هنوز بازی‌ای ازت ثبت نشده.", "😕 No games recorded for you yet.", "😕 متن «آماری نیست»", "")

# فیلترهای جدول (به ترتیب چرخش دکمه‌ی فیلتر): all | solo | duel | هر بازی‌ی ثبت‌شده
TOP_FILTERS = ["all", "solo", "duel", "xo", "rps", "guess", "quiz", "chess", "uno"]


# ----------------------------------------------------------------------------------------------
# ثبت پیش‌فرض‌ها (DEFAULTS / ترجمه‌ها / TRANSLATABLE)
# ----------------------------------------------------------------------------------------------
def _register():
    DEFAULTS.setdefault("notify_games", "1")  # گزارش شروع هر بازی/دوئل برای اونرها
    for gid, g in REG.items():
        DEFAULTS.setdefault(f"mg_{gid}_on", "1")
        DEFAULTS.setdefault(f"mg_{gid}_words", g["words"])
        DEFAULTS.setdefault(f"mg_{gid}_label", "")
        for n in g["nums"]:
            NUMS[(gid, n["name"])] = (n["lo"], n["hi"])
            DEFAULTS.setdefault(key(gid, "n", n["name"]), str(n["default"]))
        for o in g["opts"]:
            DEFAULTS.setdefault(key(gid, "o", o["name"]), str(o["default"]))
        for s in g["syms"]:
            DEFAULTS.setdefault(key(gid, "s", s["name"]), s["default"])
        for c in g["cols"]:
            DEFAULTS.setdefault(key(gid, "c", c["name"]), c["default"])
        for b in g["btns"]:
            k = key(gid, "b", b["name"])
            DEFAULTS.setdefault(k, b["fa"])
            DEFAULTS.setdefault(key(gid, "c", b["name"]), b["color"])
            TRANSLATABLE.add(k)
            STR.setdefault(k, {}).update({"en": b["en"], "ru": b["en"], "ar": b["en"]})  # ru/ar: پیش‌فرض انگلیسی؛ از پنل قابل‌ویرایش
        for t in g["texts"]:
            k = key(gid, "t", t["name"])
            DEFAULTS.setdefault(k, t["fa"])
            TRANSLATABLE.add(k)
            STR.setdefault(k, {}).update({"en": t["en"], "ru": t["en"], "ar": t["en"]})


_register()


# ----------------------------------------------------------------------------------------------
# دسترسی در زمان اجرا
# ----------------------------------------------------------------------------------------------
async def on(gid: str) -> bool:
    return await db.gb(f"mg_{gid}_on")


async def N(gid: str, name: str) -> float:
    lo, hi = NUMS[(gid, name)]
    return await db.gf(key(gid, "n", name), lo, hi)


async def NI(gid: str, name: str) -> int:
    return int(await N(gid, name))


async def O(gid: str, name: str) -> bool:
    return await db.gb(key(gid, "o", name))


async def S(gid: str, name: str) -> str:
    return (await db.get(key(gid, "s", name))) or ""


async def C(gid: str, name: str):
    """رنگ دکمه/خانه (blue|green|red|none) → برای btn(color=...)."""
    v = await db.get(key(gid, "c", name))
    return v if v in ("blue", "green", "red") else None


async def label(gid: str, lang: str = "fa") -> str:
    custom = (db.cache.get(f"mg_{gid}_label") or "").strip()
    if custom:
        return custom
    g = REG[gid]
    return g["fa"] if lang == "fa" else g["en"]


async def T(gid: str, name: str, lang: str = "fa", /, **kw) -> str:
    """متن قابل‌ویرایش با جایگذاری {کلید}ها؛ {icon} و {game} همیشه هست."""
    tpl = await tr(key(gid, "t", name), lang)
    extra = {"{icon}": REG[gid]["icon"], "{game}": await label(gid, lang)}
    extra.update({"{" + k + "}": v for k, v in kw.items()})
    return fill(tpl, extra=extra)


async def B(gid: str, name: str, lang: str = "fa", /, **kw):
    """(متن دکمه، رنگ)."""
    text = await tr(key(gid, "b", name), lang)
    if kw:
        text = fill(text, extra={"{" + k + "}": v for k, v in kw.items()})
    return text, await C(gid, name)


def words_of(raw: str) -> list:
    from utils import norm_text
    out = []
    for w in (raw or "").replace("،", ",").replace("\n", ",").split(","):
        w = norm_text(w)
        if w and w not in out:
            out.append(w)
    return out
