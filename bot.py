
import os
import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ.get("BOT_TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Fahim HTML to APK Bot!\n\n"
        "Send your HTML project as a ZIP file.\n"
        "I will help you convert it into an Android APK."
    )

async def receive_zip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    document = update.message.document

    if not document.file_name.lower().endswith(".zip"):
        await update.message.reply_text(
            "Please send a ZIP file."
        )
        return

    await update.message.reply_text(
        "ZIP received successfully!\n"
        "APK build system is being configured."
    )

def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(filters.Document.ALL, receive_zip)
    )

    app.run_polling()

if __name__ == "__main__":
    main()
