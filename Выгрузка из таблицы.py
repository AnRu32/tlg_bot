import pandas as pd
import psycopg2
import requests
from dotenv import load_dotenv
import os
from datetime import datetime

print("🔐 Загружаем переменные окружения...")
load_dotenv()
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
TG_TOKEN = os.getenv("TG_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")

# 📁 Путь к файлу и листы
file_path = r"C:\Users\uaean\Downloads\Айдеко\DS_10.xlsx"
sheet_summary = "Саммари"
sheet_payments = "Платежи"

# 🔍 Ключевые фразы
target_phrases = [
    "Дата отчета",
    "Остатки ДС на дату отчета",
    "Поступление ДС от клиентов с начала месяца",
    "Проведенные платежи с начала месяца",
    "Баланс приходы/расходы",
    "Отгрузки тотал с начала месяца, рублей",
    "Рост 25/24"
]

print("📥 Загружаем лист 'Саммари' из Excel...")
df_summary = pd.read_excel(file_path, sheet_name=sheet_summary, header=None)

print("🔍 Ищем ключевые строки на листе 'Саммари'...")
results = []
for row_idx, row in df_summary.iterrows():
    for col_idx, cell in enumerate(row):
        if isinstance(cell, str):
            text = cell.strip()
            if text in target_phrases:
                if text == "Рост 25/24":
                    try:
                        value = df_summary.iloc[row_idx + 1, col_idx]
                    except IndexError:
                        value = None
                else:
                    value = row[col_idx + 1] if col_idx + 1 < len(row) else None
                results.append((text, value))

print("🧮 Формируем таблицу 'summary_df'...")
summary_df = pd.DataFrame(results, columns=["Показатель", "Значение"])

print("🎯 Форматируем числовые значения...")
def format_number(x):
    if isinstance(x, (int, float)):
        return f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return x

summary_df["Значение"] = summary_df["Значение"].apply(format_number)
# 📅 Преобразуем "Дата отчета" в формат DD.MM.YYYY
for idx, row in summary_df.iterrows():
    if row["Показатель"] == "Дата отчета":
        try:
            date_obj = pd.to_datetime(row["Значение"])
            formatted_date = date_obj.strftime("%d.%m.%Y")
            summary_df.at[idx, "Значение"] = formatted_date
        except Exception as e:
            print(f"⚠️ Не удалось преобразовать дату: {row['Значение']} → {e}")

# 📈 Преобразуем "Рост 25/24" в проценты (целые)
for idx, row in summary_df.iterrows():
    if row["Показатель"] == "Рост 25/24":
        try:
            value = float(str(row["Значение"]).replace(",", ".").replace(" ", ""))
            percent = int(round(value * 100))
            summary_df.at[idx, "Значение"] = f"{percent}%"
        except Exception as e:
            print(f"⚠️ Не удалось преобразовать 'Рост 25/24': {row['Значение']} → {e}")


print("📋 Выводим таблицу 'summary_df':")
print(summary_df)

print("🗃️ Подключаемся к PostgreSQL...")
conn = psycopg2.connect(
    host=DB_HOST,
    port=DB_PORT,
    dbname=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD
)
cur = conn.cursor()

print("📦 Загружаем данные в таблицу 'summary'...")
cur.execute("""
    CREATE TABLE IF NOT EXISTS summary (
        id SERIAL PRIMARY KEY,
        indicator TEXT,
        value TEXT
    )
""")
cur.execute("DELETE FROM summary")
for _, row in summary_df.iterrows():
    cur.execute(
        "INSERT INTO summary (indicator, value) VALUES (%s, %s)",
        (row["Показатель"], row["Значение"])
    )
conn.commit()

print("📥 Загружаем лист 'Платежи' из Excel...")
raw_df = pd.read_excel(file_path, sheet_name=sheet_payments)

# 📊 Оставляем только нужные столбцы по индексам
selected_columns = [0, 1, 2, 7, 8, 9, 10, 11, 12, 13]
payments_df = raw_df.iloc[:, selected_columns].copy()

print("🔧 Нормализуем названия столбцов...")
def normalize_column_name(name):
    return (
        str(name)
        .strip()
        .replace(" ", "_")
        .replace("(", "")
        .replace(")", "")
        .replace("-", "_")
        .replace("/", "_")
        .replace(".", "")
    )

payments_df.columns = [normalize_column_name(col) for col in payments_df.columns]

# 📅 Преобразуем колонку "Дата" в тип DATE
# 📅 Преобразуем колонку "Дата" в тип DATE с указанием формата
if "Дата" in payments_df.columns:
    payments_df["Дата"] = pd.to_datetime(
        payments_df["Дата"], format="%d.%m.%Y", errors="coerce"
    ).dt.date

payments_df["created_at"] = datetime.now()

print("📌 Итоговые столбцы:")
print(payments_df.columns.tolist())


print("🧱 Пересоздаём таблицу 'list_of_payments'...")

# Удаляем таблицу, если она уже существует
cur.execute("DROP TABLE IF EXISTS list_of_payments")

# Формируем SQL для создания новой таблицы
columns_sql = ", ".join([
    f'"{col}" DATE' if col == "Дата" else f'"{col}" TEXT'
    for col in payments_df.columns if col != "created_at"
])
columns_sql += ', created_at TIMESTAMP'

create_table_sql = f"""
CREATE TABLE list_of_payments (
    id SERIAL PRIMARY KEY,
    {columns_sql}
)
"""
print("📄 SQL для создания таблицы:")
print(create_table_sql)

# Создаём таблицу заново
cur.execute(create_table_sql)
conn.commit()

print("🔍 Получаем уже загруженные номера...")
номер_column = [col for col in payments_df.columns if "Номер" in col or "nomer" in col.lower()]
if not номер_column:
    raise ValueError("❌ Столбец 'Номер' не найден среди выбранных. Проверь структуру Excel.")
номер_col = номер_column[0]

cur.execute(f'SELECT "{номер_col}" FROM list_of_payments')
existing_numbers = set(row[0] for row in cur.fetchall())

print("📤 Вставляем новые строки...")
loaded_count = 0
skipped_count = 0

for _, row in payments_df.iterrows():
    номер = str(row.get(номер_col, "")).strip()
    if номер and номер not in existing_numbers:
        values = [str(row[col]) if pd.notna(row[col]) else None for col in payments_df.columns]
        placeholders = ", ".join(["%s"] * len(values))
        columns = ", ".join([f'"{col}"' for col in payments_df.columns])
        cur.execute(f"""
            INSERT INTO list_of_payments ({columns})
            VALUES ({placeholders})
        """, values)
        loaded_count += 1
    else:
        skipped_count += 1

conn.commit()
print(f"✅ Загружено: {loaded_count}, ⚠️ Пропущено (дубли): {skipped_count}")

def send_telegram_report(loaded, skipped):
    message = (
        f"📊 Загрузка платежей завершена\n"
        f"✅ Новых записей: {loaded}\n"
        f"⚠️ Пропущено (дубли): {skipped}\n"
        f"🕒 Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": TG_CHAT_ID, "text": message})

def broadcast_to_all_users(message: str):
    print("📡 Подключаемся к базе для рассылки...")
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD
        )
        cur = conn.cursor()
        cur.execute("SELECT chat_id FROM bot_users")
        chat_ids = [row[0] for row in cur.fetchall()]
        cur.close()
        conn.close()
    except Exception as e:
        print(f"❌ Ошибка подключения к базе: {e}")
        return

    print(f"📬 Отправляем сообщение {len(chat_ids)} пользователям...")
    success, failed = 0, 0
    for chat_id in chat_ids:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                data={"chat_id": chat_id, "text": message}
            )
            if response.status_code == 200:
                success += 1
            else:
                print(f"⚠️ Ошибка для chat_id {chat_id}: {response.text}")
                failed += 1
        except Exception as e:
            print(f"⚠️ Исключение для chat_id {chat_id}: {e}")
            failed += 1

    print(f"✅ Успешно: {success}, ❌ Ошибки: {failed}, 🕒 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")




send_telegram_report(loaded_count, skipped_count)

print("🏁 Загрузка завершена.")

# 🔐 Переменные окружения
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
TG_TOKEN = os.getenv("TELEGRAM_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")

# 🗃️ Подключение к базе
conn = psycopg2.connect(
    host=DB_HOST,
    port=DB_PORT,
    dbname=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD
)
cur = conn.cursor()

# 📥 Получаем все строки
cur.execute("SELECT indicator, value FROM summary ORDER BY id")
rows = cur.fetchall()
cur.close()
conn.close()

# 🧾 Формируем сообщение
lines = ["📊 Финансовый саммари:"]
for indicator, value in rows:
    lines.append(f"🔹 {indicator}: {value}")

message = "\n".join(lines)

# 📬 Отправляем сообщение всем пользователям из bot_users
conn = psycopg2.connect(
    host=DB_HOST,
    port=DB_PORT,
    dbname=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD
)
cur = conn.cursor()
cur.execute("SELECT chat_id FROM bot_users")
chat_ids = [row[0] for row in cur.fetchall()]
cur.close()
conn.close()

for chat_id in chat_ids:
    requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data={"chat_id": chat_id, "text": message}
    )

# broadcast_to_all_users("📊 Финансовый отчёт обновлён. Проверьте новые данные в боте.")
broadcast_to_all_users("📊 Финансовый отчёт обновлён.")