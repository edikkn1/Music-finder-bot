import os
import asyncio
import logging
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

async def process_audio(file_path, message: types.Message):
    status_msg = await message.answer("🔍 Musiqa qidirilmoqda...")
    try:
        out = await shazam.recognize(file_path)
        if not out.get("track"):
            await status_msg.edit_text("😔 Afsus, bu videodagi musiqani topa olmadim.")
            return

        title = out["track"]["title"]
        subtitle = out["track"]["subtitle"]
        query = f"{subtitle} - {title}"
        await status_msg.edit_text(f"🎵 Topildi: **{query}**\n⬇️ MP3 yuklanmoqda...", parse_mode="Markdown")

        mp3_file = f"song_{message.message_id}.mp3"
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': f"song_{message.message_id}.%(ext)s",
            'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}],
            'quiet': True
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([f"ytsearch1:{query}"])

        await message.answer_audio(FSInputFile(mp3_file), title=title, performer=subtitle)
        await status_msg.delete()
        if os.path.exists(mp3_file):
            os.remove(mp3_file)
    except Exception:
        await status_msg.edit_text("❌ Xatolik yuz berdi. Boshqa video yoki link yuborib ko‘ring.")
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)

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
        'quiet': True
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        await wait_msg.delete()
        await process_audio(file_path, message)
    except Exception:
        await wait_msg.edit_text("❌ Linkdan videoni yuklab bo‘lmadi (profil yopiq bo‘lishi mumkin).")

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
