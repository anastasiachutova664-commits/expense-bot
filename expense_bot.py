"""
Telegram-бот для учёта совместных трат.
Установка: pip3.11 install python-telegram-bot==20.7
Запуск: python3.11 expense_bot.py
"""

import os
import csv
import logging
from datetime import datetime, date, timedelta
from io import StringIO, BytesIO
from collections import defaultdict

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler,
    ContextTypes, CallbackQueryHandler
)

# ========== НАСТРОЙКИ ==========
BOT_TOKEN = "8050095980:AAHHsJ5qJx9PhrJPSYug99b8OtW-yU_737c"   # Получить у @BotFather
DATA_FILE = os.path.expanduser("~/expense-bot/expenses.csv")
USERS_FILE = os.path.expanduser("~/expense-bot/users.csv")
# ================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

FIELDNAMES = ["id", "date", "time", "user_id", "username", "amount", "category", "note"]

CATEGORIES = [
    "🍎 Еда",
    "📱 Подписки",
    "🚗 Транспорт",
    "🏠 Квартира",
    "👗 Одежда",
    "💊 Здоровье",
    "🏋️ Спорт",
    "🧠 Психолог",
    "🧴 Бытовая химия",
    "🛵 Доставка еды",
    "🍽️ Ресторан",
    "🪙 Мелочи",
    "💍 Свадьба",
    "🐱 Кот",
]


# ========== РАБОТА С ДАННЫМИ ==========

def load_expenses():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_expense(entry: dict):
    exists = os.path.exists(DATA_FILE)
    with open(DATA_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if not exists:
            writer.writeheader()
        writer.writerow(entry)


def next_id():
    return len(load_expenses()) + 1


def get_username(update: Update) -> str:
    user = update.effective_user
    return user.username or user.first_name or str(user.id)


def save_user(user_id: int, username: str):
    users = load_users()
    ids = {u["user_id"] for u in users}
    if str(user_id) not in ids:
        exists = os.path.exists(USERS_FILE)
        with open(USERS_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["user_id", "username"])
            if not exists:
                writer.writeheader()
            writer.writerow({"user_id": user_id, "username": username})


def load_users():
    if not os.path.exists(USERS_FILE):
        return []
    with open(USERS_FILE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_weekly_report() -> str:
    expenses = load_expenses()
    today = date.today()
    week_end = today - timedelta(days=1)
    week_start = week_end - timedelta(days=6)

    week_expenses = [
        e for e in expenses
        if week_start.isoformat() <= e["date"] <= week_end.isoformat()
    ]

    if not week_expenses:
        return "📭 За прошедшую неделю трат не было."

    total = sum(float(e["amount"]) for e in week_expenses)
    by_cat = defaultdict(float)
    by_user = defaultdict(float)

    for e in week_expenses:
        by_cat[e["category"]] += float(e["amount"])
        by_user[e["username"]] += float(e["amount"])

    lines = [
        f"📊 *Отчёт за неделю*",
        f"_{week_start.strftime('%d.%m')} — {week_end.strftime('%d.%m.%Y')}_\n",
        f"💰 Итого: *{total:.2f} ₽*\n",
        "👤 *По людям:*"
    ]
    for user, amt in sorted(by_user.items(), key=lambda x: -x[1]):
        lines.append(f"  • {user}: {amt:.2f} ₽ ({amt/total*100:.0f}%)")

    lines.append("\n🏷 *По категориям:*")
    for cat, amt in sorted(by_cat.items(), key=lambda x: -x[1]):
        lines.append(f"  • {cat}: {amt:.2f} ₽")

    return "\n".join(lines)


# ========== ЕЖЕНЕДЕЛЬНЫЙ ОТЧЁТ ==========

async def send_weekly_report(context: ContextTypes.DEFAULT_TYPE):
    users = load_users()
    if not users:
        return
    text = build_weekly_report()
    for u in users:
        try:
            await context.bot.send_message(
                chat_id=int(u["user_id"]),
                text=text,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"Не удалось отправить отчёт: {e}")


# ========== КОМАНДЫ ==========

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user.id, get_username(update))
    text = (
        "👋 Привет! Я бот для учёта совместных трат.\n\n"
        "📌 *Как добавить трату:*\n"
        "`/add 1500` — введи сумму, потом выбери категорию\n\n"
        "📋 *Другие команды:*\n"
        "/list — последние 10 трат\n"
        "/stats — статистика за текущий месяц\n"
        "/week — отчёт за текущую неделю\n"
        "/export — выгрузить CSV\n"
        "/del <id> — удалить трату по номеру\n\n"
        "📅 Каждое воскресенье в 20:00 буду присылать недельный отчёт автоматически!"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    save_user(update.effective_user.id, get_username(update))
    args = context.args
    if not args:
        await update.message.reply_text(
            "❌ Укажи сумму.\nПример: `/add 500`", parse_mode="Markdown"
        )
        return

    try:
        amount = float(args[0].replace(",", "."))
    except ValueError:
        await update.message.reply_text("❌ Сумма должна быть числом. Пример: `/add 500`", parse_mode="Markdown")
        return

    note = " ".join(args[1:]) if len(args) > 1 else ""

    context.user_data["draft"] = {
        "amount": amount,
        "note": note,
        "user_id": update.effective_user.id,
        "username": get_username(update)
    }

    keyboard = [
        [InlineKeyboardButton(cat, callback_data=f"cat:{cat}")]
        for cat in CATEGORIES
    ]
    await update.message.reply_text(
        f"💸 Сумма: *{amount:.2f} ₽*\nЗаметка: _{note or '—'}_\n\nВыбери категорию:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )


async def category_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not query.data.startswith("cat:"):
        return

    category = query.data[4:]
    draft = context.user_data.get("draft")

    if not draft:
        await query.edit_message_text("❌ Что-то пошло не так. Попробуй снова.")
        return

    now = datetime.now()
    entry = {
        "id": next_id(),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "user_id": draft["user_id"],
        "username": draft["username"],
        "amount": draft["amount"],
        "category": category,
        "note": draft["note"]
    }
    save_expense(entry)
    context.user_data.pop("draft", None)

    await query.edit_message_text(
        f"✅ Записано!\n\n"
        f"#{entry['id']} | {entry['date']} {entry['time']}\n"
        f"👤 {entry['username']}\n"
        f"💰 {float(entry['amount']):.2f} ₽\n"
        f"🏷 {category}\n"
        f"📝 {entry['note'] or '—'}"
    )


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    expenses = load_expenses()
    if not expenses:
        await update.message.reply_text("📭 Трат пока нет.")
        return

    last = expenses[-10:][::-1]
    lines = ["📋 *Последние траты:*\n"]
    for e in last:
        lines.append(
            f"#{e['id']} | {e['date']} | {e['username']}\n"
            f"  💰 {float(e['amount']):.2f} ₽ | {e['category']}"
            + (f"\n  📝 {e['note']}" if e['note'] else "")
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    expenses = load_expenses()
    today = date.today()
    month_expenses = [
        e for e in expenses
        if e["date"].startswith(f"{today.year}-{today.month:02d}")
    ]

    if not month_expenses:
        await update.message.reply_text("📭 В этом месяце трат нет.")
        return

    total = sum(float(e["amount"]) for e in month_expenses)
    by_cat = defaultdict(float)
    by_user = defaultdict(float)

    for e in month_expenses:
        by_cat[e["category"]] += float(e["amount"])
        by_user[e["username"]] += float(e["amount"])

    lines = [f"📊 *Статистика за {today.strftime('%B %Y')}*\n"]
    lines.append(f"💰 Итого: *{total:.2f} ₽*\n")

    lines.append("👤 *По людям:*")
    for user, amt in sorted(by_user.items(), key=lambda x: -x[1]):
        lines.append(f"  • {user}: {amt:.2f} ₽ ({amt/total*100:.0f}%)")

    lines.append("\n🏷 *По категориям:*")
    for cat, amt in sorted(by_cat.items(), key=lambda x: -x[1]):
        lines.append(f"  • {cat}: {amt:.2f} ₽")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def week_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(build_weekly_report(), parse_mode="Markdown")


async def export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    expenses = load_expenses()
    if not expenses:
        await update.message.reply_text("📭 Нет данных для экспорта.")
        return

    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDNAMES)
    writer.writeheader()
    writer.writerows(expenses)

    bio = BytesIO(output.getvalue().encode("utf-8-sig"))
    bio.name = f"expenses_{date.today()}.csv"

    await update.message.reply_document(
        document=bio,
        filename=bio.name,
        caption=f"📥 Экспорт трат ({len(expenses)} записей)"
    )


async def delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Укажи ID: `/del 5`", parse_mode="Markdown")
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID должен быть числом.")
        return

    expenses = load_expenses()
    new_expenses = [e for e in expenses if int(e["id"]) != target_id]

    if len(new_expenses) == len(expenses):
        await update.message.reply_text(f"❌ Трата #{target_id} не найдена.")
        return

    with open(DATA_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(new_expenses)

    await update.message.reply_text(f"🗑 Трата #{target_id} удалена.")


def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("add", add))
    app.add_handler(CommandHandler("list", list_cmd))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("week", week_cmd))
    app.add_handler(CommandHandler("export", export))
    app.add_handler(CommandHandler("del", delete))
    app.add_handler(CallbackQueryHandler(category_callback))

    # Еженедельный отчёт каждое воскресенье в 20:00
    app.job_queue.run_daily(
        send_weekly_report,
        time=datetime.strptime("20:00", "%H:%M").time(),
        days=(6,),  # 6 = воскресенье
    )

    print("🤖 Бот запущен! Отчёт будет приходить каждое воскресенье в 20:00")
    app.run_polling()


if __name__ == "__main__":
    main()
