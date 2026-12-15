# یک بار روی سیستم خودت اجرا کن: python gen_session.py
# شماره‌ی یه اکانت (ترجیحاً اکانت جدا برای ربات) رو میگیره و SESSION_STRING میده
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = int(input("API_ID: ").strip())
api_hash = input("API_HASH: ").strip()
with TelegramClient(StringSession(), api_id, api_hash) as c:
    print("\n===== SESSION_STRING =====\n")
    print(c.session.save())
    print("\n==========================")
