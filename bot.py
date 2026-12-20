import os
import asyncio
import logging
import subprocess
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import FSInputFile
import yt_dlp
from shazamio import Shazam

TOKEN = os.getenv("BOT_TOKEN")
logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher()
shazam = Shazam()

@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    await message.answer("Salom! Menga Instagram, TikTok, YouTube linkini yoki video tashlang — ichidagi musiqani topib beraman.")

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
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True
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
            await status_msg.edit_text(f"🎵 Topildi: **{query}**\n😔 Lekin bu qo‘shiqning ochiq MP3 faylini yuklab bo‘lmadi (mualliflik huquqi bilan himoyalangan).", parse_mode="Markdown")
    except Exception as e:
        logging.error(f"Audio xatosi: {e}")
        await status_msg.edit_text(f"❌ Xatolik yuz berdi: {str(e)[:100]}")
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
    media = message.video or message.audio or message.voice
    file = await bot.get_file(media.file_id)
    file_path = f"temp_{message.message_id}.mp4"
    await bot.download_file(file.file_path, file_path)
    await process_audio(file_path, message)

@dp.message(F.text.contains("http"))
async def handle_link(message: types.Message):
    url = message.text.strip()
    wait_msg = await message.answer("⏳ Video yuklab olinmoqda...")
    file_path = f"link_{message.message_id}.mp4"
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': file_path,
        'quiet': True,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
        }
    }
    try:
        if "instagram.com" in url:
            await download_instagram_fallback(url, file_path)
        else:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        await wait_msg.delete()
        await process_audio(file_path, message)
    except Exception as e:
        logging.error(f"Link xatosi: {e}")
        await wait_msg.edit_text("❌ Linkdan videoni yuklab bo‘lmadi. Videoni o‘zini fayl qilib tashlab ko‘ring!")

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
