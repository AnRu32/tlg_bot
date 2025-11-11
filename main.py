import os
import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application, ApplicationBuilder,
    CommandHandler, MessageHandler,
    ContextTypes, filters
)
from telegram import ReplyKeyboardRemove
import psycopg2
import requests
from datetime import datetime




load_dotenv()

app = FastAPI()

# Telegram bot setup
bot_app: Application = ApplicationBuilder().token(os.getenv("TELEGRAM_TOKEN")).build()

# DB connection
def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("PGHOST"),
        port=os.getenv("PGPORT"),
        database=os.getenv("PGDATABASE"),
        user=os.getenv("PGUSER"),
        password=os.getenv("PGPASSWORD"),
        sslmode="require"
    )


def save_user(update: Update):
    chat = update.effective_chat
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO bot_users (chat_id, username, first_name, last_seen)
        VALUES (%s, %s, %s, NOW())
        ON CONFLICT (chat_id) DO UPDATE SET last_seen = NOW()
    """, (chat.id, chat.username, chat.first_name))
    conn.commit()
    conn.close()


# /start handler with menu
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update)  # 👈 логируем пользователя
    await update.message.reply_text("⏳ Обновление меню...", reply_markup=ReplyKeyboardRemove())
    # keyboard = [["📄 Платежи"]]
    keyboard = [
        # ["/payments", "📄 Платежи"],
        ["📄 Платежи"],
        ["📊 Бюджетный процесс"],
        ["🛑 Отписаться"]

    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    await update.message.reply_text("Выберите действие:", reply_markup=reply_markup)


async def payments_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update)
    try:
        # 🔹 Первое подключение — для получения даты
        conn1 = get_db_connection()
        cursor1 = conn1.cursor()

        cursor1.execute("""
            SELECT MAX("Дата") FROM list_of_payments
            WHERE "Тип" LIKE '%Расход%'
        """)
        last_date_row = cursor1.fetchone()

        if not last_date_row or not last_date_row[0]:
            await update.message.reply_text("Нет данных о расходах.")
            cursor1.close()
            conn1.close()
            return

        report_date_raw = last_date_row[0]
        report_date = report_date_raw.strftime("%d.%m.%Y")

        cursor1.close()
        conn1.close()

        # 🔹 Второе подключение — для получения платежей
        conn2 = get_db_connection()
        cursor2 = conn2.cursor()

        cursor2.execute("""
            SELECT "Статья", SUM("Сумма"::numeric) AS total_amount
            FROM list_of_payments
            WHERE "Тип" LIKE '%Расход%'
              AND "Дата" = (
                SELECT MAX("Дата") FROM list_of_payments
                WHERE "Тип" LIKE '%Расход%'
              )
            GROUP BY "Статья"
            HAVING SUM("Сумма"::numeric) <> 0
            ORDER BY total_amount DESC;
        """)

        rows = cursor2.fetchall()
        cursor2.close()
        conn2.close()

        if not rows:
            await update.message.reply_text(f"Нет расходов за {report_date}.")
            return

        # 🔹 Формируем сообщение
        # message = f"💳 Последние платежи за {report_date}:\n"
        message = f"💳 Платежи за {report_date}:\n"
        total_sum = 0
        for r in rows:
            category = r[0] or "Без категории"
            amount = float(r[1]) if r[1] is not None else 0
            total_sum += amount
            message += f"🔹 {category} {amount:,.2f}\n"

        message += f"\n📊 Итого: {total_sum:,.2f}"
        await update.message.reply_text(message)

    except Exception as e:
        await update.message.reply_text(f"🚨 Ошибка: {e}")


async def budget_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update)
    try:
        categories = [
            'Агентское вознаграждение',
            'Аренда и содержание офиса',
            'Бэк-офис',
            'Выплата заработной платы',
            'Ивент маркетинг',
            'Инструменты',
            'Инструменты для разработки',
            'Информационно-консультационные услуги',
            'Командировочные расходы',
            'Командообразующие мероприятия',
            'Комиссии банка',
            'Комплектующие',
            'Корпоративные расходы',
            'Лицензирование',
            'Маркетинговые услуги',
            'Мат помощь',
            'Материально-техническое обеспечение',
            'Непроизводственные услуги',
            'Обучение',
            'Онлайн реклама',
            'Перечисление налогов и взносов',
            'Перечисления по исполнительным листам',
            'Полиграфия',
            'Поступление оплаты от клиента',
            'Представительские расходы',
            'Расходы на обеспечение закупок',
            'Расходы на оргтехнику',
            'Расходы на подбор персонала',
            'Расходы на сувенирную продукцию.',
            'Расходы на улучшение условий труда',
            'Расходы на участие в закупках',
            'Сервер',
            'Сервисы',
            'Транспортные расходы',
            'Услуги по разработке',
            'Услуги связи',
            'Хозяйственные расходы'
        ]

        conn = get_db_connection()
        cursor = conn.cursor()

        query = """
            SELECT "Бюджетный_процесс_Расход_со_счета", SUM("Сумма"::numeric) AS total_amount
            FROM list_of_payments
            WHERE "Бюджетный_процесс_Расход_со_счета" IS NOT NULL
              AND "Статья" = ANY(%s)
            GROUP BY "Бюджетный_процесс_Расход_со_счета"
            HAVING SUM("Сумма"::numeric) <> 0
            ORDER BY "Бюджетный_процесс_Расход_со_счета" ASC;
        """

        cursor.execute(query, (categories,))
        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        if not rows:
            await update.message.reply_text("Нет данных по бюджетному процессу.")
            return

        message = "📊 Сводка по бюджетному процессу:\n"
        total_sum = 0
        for category_group, amount in rows:
            amount = float(amount)
            total_sum += amount
            message += f"🔹 {category_group}: {amount:,.2f}\n"

        message += f"\n💰 Общая сумма: {total_sum:,.2f}"
        await update.message.reply_text(message)

    except Exception as e:
        await update.message.reply_text(f"🚨 Ошибка при получении данных: {e}")



async def stop_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM bot_users WHERE chat_id = %s", (chat_id,))
        conn.commit()
        cursor.close()
        conn.close()

        keyboard = [["/start"]]
        reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

        await update.message.reply_text(
            "❌ Вы успешно отписались от бота. Если передумаете — нажмите /start.",
            reply_markup=reply_markup
        )
    except Exception as e:
        await update.message.reply_text(f"⚠️ Ошибка при отписке: {e}")


# FastAPI startup
@app.on_event("startup")
async def startup_event():
    await bot_app.initialize()

# Telegram webhook endpoint
@app.post("/webhook")
async def telegram_webhook(req: Request):
    data = await req.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)
    return {"ok": True}

# Health check for Render
@app.get("/")
def root():
    return {"status": "ok"}

# Endpoint для проверки последнего пользователя
@app.get("/last-user")
def get_last_user():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT chat_id, username, first_name, last_seen
            FROM bot_users
            ORDER BY last_seen DESC
            LIMIT 1
        """)
        row = cur.fetchone()
        conn.close()

        if row:
            return {
                "chat_id": row[0],
                "username": row[1],
                "first_name": row[2],
                "last_seen": row[3].strftime("%Y-%m-%d %H:%M:%S")
            }
        else:
            return {"message": "Нет данных о пользователях."}
    except Exception as e:
        return {"error": str(e)}

# Register handlers
bot_app.add_handler(CommandHandler("start", start_handler))
# bot_app.add_handler(CommandHandler("payments", payments_handler))
bot_app.add_handler(MessageHandler(filters.TEXT & filters.Regex("^📄 Платежи$"), payments_handler))
bot_app.add_handler(CommandHandler("stop", stop_handler))
bot_app.add_handler(MessageHandler(filters.TEXT & filters.Regex("^🛑 Отписаться$"), stop_handler))
bot_app.add_handler(MessageHandler(filters.TEXT & filters.Regex("^📊 Бюджетный процесс$"), budget_handler))