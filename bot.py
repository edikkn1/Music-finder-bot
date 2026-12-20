import os
import json
import asyncio
import logging
import subprocess
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton
import yt_dlp
from shazamio import Shazam

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID", "").strip()

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()
shazam = Shazam()

USERS_FILE = "users.json"
SEARCH_CACHE = {}

def load_users():
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, "r") as f:
            return set(json.load(f))
    return set()

def save_user(user_id):
    users = load_users()
    if user_id not in users:
        users.add(user_id)
        with open(USERS_FILE, "w") as f:
            json.dump(list(users), f)

async def check_sub(user_id):
    if not CHANNEL_ID or user_id == ADMIN_ID:
        return True
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return True

def sub_keyboard():
    ch = CHANNEL_ID.replace("@", "")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Kanalga obuna bo‘lish", url=f"https://t.me/{ch}")],
        [InlineKeyboardButton(text="✅ Tekshirish", callback_data="check_sub")]
    ])

@dp.callback_query(F.data == "check_sub")
async def cb_check_sub(call: types.CallbackQuery):
    if await check_sub(call.from_user.id):
        await call.message.edit_text("✅ Obuna tasdiqlandi! Endi qo‘shiq nomini yozing yoki video/link yuboring.")
    else:
        await call.answer("❌ Hali kanalga obuna bo‘lmadingiz!", show_alert=True)

@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    save_user(message.from_user.id)
    if not await check_sub(message.from_user.id):
        await message.answer("👋 Botdan foydalanish uchun avval kanalimizga obuna bo‘ling:", reply_markup=sub_keyboard())
        return
    await message.answer(
        "🎵 **Music Finder Botga xush kelibsiz!**\n\n"
        "1️⃣ **Qo‘shiq nomi yoki xonanda ismini** yozing — ro‘yxat chiqarib beraman.\n"
        "2️⃣ **Instagram, TikTok, YouTube linki** yoki **video** tashlang — ichidagi musiqani topib MP3 qilib beraman.",
        parse_mode="Markdown"
    )

@dp.message(Command("admin"))
async def admin_cmd(message: types.Message):
    save_user(message.from_user.id)
    if message.from_user.id != ADMIN_ID:
        return
    users = load_users()
    await message.answer(
        f"👑 **Admin Panel**\n\n"
        f"👥 Jami foydalanuvchilar: **{len(users)} ta**\n\n"
        f"📢 Hammaga xabar yuborish:\n/send Xabar matni",
        parse_mode="Markdown"
    )

@dp.message(Command("send"))
async def broadcast_cmd(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    text = message.text.replace("/send", "", 1).strip()
    if not text:
        await message.answer("❗ Namuna: /send Hammaga salom!")
        return
    users = load_users()
    sent = 0
    wait = await message.answer(f"⏳ {len(users)} ta foydalanuvchiga yuborilmoqda...")
    for uid in users:
        try:
            await bot.send_message(uid, text)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await wait.edit_text(f"✅ Xabar **{sent}** ta foydalanuvchiga yuborildi!", parse_mode="Markdown")

def search_tracks(query):
    ydl_opts = {'quiet': True, 'extract_flat': True, 'noplaylist': True}
    results = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"scsearch8:{query}", download=False)
        for entry in info.get('entries', []):
            if entry and entry.get('url'):
                results.append({
                    'title': entry.get('title', 'Noma’lum qo‘shiq')[:45],
                    'url': entry.get('url'),
                    'duration': int(entry.get('duration') or 0)
                })
    return results

def download_by_url(url, file_tag):
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': f"track_{file_tag}.%(ext)s",
        'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}],
        'quiet': True
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])
    return os.path.exists(f"track_{file_tag}.mp3")

def download_mp3_smart(query, msg_id):
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': f"song_{msg_id}.%(ext)s",
        'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}],
        'quiet': True,
        'noplaylist': True,
        'ignoreerrors': True,
        'max_downloads': 1
    }
    for source in [f"scsearch5:{query}", f"ytsearch3:{query} audio"]:
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([source])
        except Exception:
            pass
        if os.path.exists(f"song_{msg_id}.mp3"):
            return True
    return False

async def process_audio(file_path, message: types.Message):
    status_msg = await message.answer("🔍 Musiqa qidirilmoqda...")
    wav_file = f"audio_{message.message_id}.wav"
    mp3_file = f"song_{message.message_id}.mp3"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", file_path, "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", wav_file],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
        )
        out = await shazam.recognize(wav_file)
        if not out.get("track"):
            await status_msg.edit_text("😔 Afsus, bu videodagi musiqani topa olmadim.")
            return

        title = out["track"]["title"]
        subtitle = out["track"]["subtitle"]
        query = f"{subtitle} - {title}"
        await status_msg.edit_text(f"🎵 Topildi: **{query}**\n⬇️ MP3 yuklanmoqda...", parse_mode="Markdown")

        ok = await asyncio.to_thread(download_mp3_smart, query, message.message_id)
        if ok and os.path.exists(mp3_file):
            await message.answer_audio(FSInputFile(mp3_file), title=title, performer=subtitle)
            await status_msg.delete()
        else:
            await status_msg.edit_text(f"🎵 Topildi: **{query}**\n😔 Ochiq MP3 faylini yuklab bo‘lmadi.", parse_mode="Markdown")
    except Exception as e:
        await status_msg.edit_text(f"❌ Xatolik: {str(e)[:100]}")
    finally:
        for f in (file_path, wav_file, mp3_file):
            if os.path.exists(f):
                os.remove(f)

async def download_instagram_fallback(url, file_path):
    alt_url = url.replace("instagram.com", "kkinstagram.com")
    ydl_opts = {
        'format': 'best',
        'outtmpl': file_path,
        'quiet': True,
        'http_headers': {'User-Agent': 'TelegramBot (like TwitterBot)'}
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([alt_url])

@dp.message(F.video | F.audio | F.voice)
async def handle_media(message: types.Message):
    save_user(message.from_user.id)
    if not await check_sub(message.from_user.id):
        await message.answer("📢 Avval kanalimizga obuna bo‘ling:", reply_markup=sub_keyboard())
        return
    media = message.video or message.audio or message.voice
    file = await bot.get_file(media.file_id)
    file_path = f"temp_{message.message_id}.mp4"
    await bot.download_file(file.file_path, file_path)
    await process_audio(file_path, message)

@dp.message(F.text.contains("http"))
async def handle_link(message: types.Message):
    save_user(message.from_user.id)
    if not await check_sub(message.from_user.id):
        await message.answer("📢 Avval kanalimizga obuna bo‘ling:", reply_markup=sub_keyboard())
        return
    url = message.text.strip()
    wait_msg = await message.answer("⏳ Video yuklab olinmoqda...")
    file_path = f"link_{message.message_id}.mp4"
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': file_path,
        'quiet': True,
        'http_headers': {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)'}
    }
    try:
        if "instagram.com" in url:
            await download_instagram_fallback(url, file_path)
        else:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        await wait_msg.delete()
        await process_audio(file_path, message)
    except Exception:
        await wait_msg.edit_text("❌ Linkdan videoni yuklab bo‘lmadi. Videoni o‘zini fayl qilib tashlab ko‘ring!")

@dp.message(F.text)
async def handle_text_search(message: types.Message):
    save_user(message.from_user.id)
    if not await check_sub(message.from_user.id):
        await message.answer("📢 Avval kanalimizga obuna bo‘ling:", reply_markup=sub_keyboard())
        return
    query = message.text.strip()
    wait_msg = await message.answer(f"🔎 **{query}** qidirilmoqda...", parse_mode="Markdown")
    try:
        tracks = await asyncio.to_thread(search_tracks, query)
        if not tracks:
            await wait_msg.edit_text("😔 Hech narsa topilmadi. Boshqacha yozib ko‘ring.")
            return
        SEARCH_CACHE[message.from_user.id] = tracks
        text_lines = [f"🎧 **{query}** bo‘yicha natijalar:\n"]
        buttons = []
        row = []
        for idx, t in enumerate(tracks, 1):
            mins, secs = divmod(t['duration'], 60)
            dur = f"[{mins}:{secs:02d}]" if t['duration'] else ""
            text_lines.append(f"**{idx}.** {t['title']} {dur}")
            row.append(InlineKeyboardButton(text=str(idx), callback_data=f"dl_{idx-1}"))
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)

            kb = InlineKeyboardMarkup(inline_keyboard=buttons)
            await wait_msg.edit_text("\n".join(text_lines), reply_markup=kb, parse_mode="Markdown")
    except Exception:
        await wait_msg.edit_text("❌ Qidiruvda xatolik yuz berdi.")

@dp.callback_query(F.data.startswith("dl_"))
async def cb_download_track(call: types.CallbackQuery):
    idx = int(call.data.split("_")[1])
    tracks = SEARCH_CACHE.get(call.from_user.id)
    if not tracks or idx >= len(tracks):
        await call.answer("⏳ Eski qidiruv, nomini qayta yozing!", show_alert=True)
        return

    track = tracks[idx]
    await call.answer("⬇️ Yuklanmoqda...")
    status = await call.message.answer(f"⬇️ **{track['title']}** yuklanmoqda...", parse_mode="Markdown")
    file_tag = f"{call.message.message_id}_{idx}"
    mp3_file = f"track_{file_tag}.mp3"
    try:
        ok = await asyncio.to_thread(download_by_url, track['url'], file_tag)
        if ok and os.path.exists(mp3_file):
            await call.message.answer_audio(FSInputFile(mp3_file), title=track['title'])
            await status.delete()
        else:
            await status.edit_text("😔 Bu trek pullik (DRM himoyalangan), boshqa raqamni bosib ko‘ring!")
    except Exception:
        await status.edit_text("😔 Yuklab bo‘lmadi, boshqa raqamni tanlang.")
    finally:
        if os.path.exists(mp3_file):
            os.remove(mp3_file)

async def handle(request):
    return web.Response(text="Bot ishlamoqda!")

async def start_web():
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080)))
    await site.start()

async def main():
    await asyncio.gather(start_web(), dp.start_polling(bot))

if __name__ == "__main__":
    asyncio.run(main())

