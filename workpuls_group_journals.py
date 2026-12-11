"""Publish only new entries to administrator-bound Telegram journals."""
import logging

from telegram.error import TelegramError

LOG = logging.getLogger(__name__)
LABELS = {"drivers": "🚐 Журнал водіїв", "shift": "📋 Журнал зміни"}


async def bind(update, context, *, allowed, read, write):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    if not allowed or not chat or chat.type not in ("group", "supergroup") or not user or not msg:
        return
    args = getattr(context, "args", [])
    if not args or args[0] not in LABELS or args[1:] not in ([], ["off"]):
        return await msg.reply_text("Команда: /bindjournal drivers або /bindjournal shift. Додайте off, щоб відключити журнал тут.")
    try:
        membership = await context.bot.get_chat_member(chat.id, user.id)
    except TelegramError:
        return await msg.reply_text("Не вдалося перевірити права в групі. Перевірте, чи бот має доступ.")
    if membership.status not in ("creator", "administrator"):
        return
    name = args[0]
    target = {"chat_id": chat.id}
    if getattr(msg, "is_topic_message", False) and msg.message_thread_id:
        target["message_thread_id"] = msg.message_thread_id
    destinations = read()
    if args[1:] == ["off"]:
        if destinations.get(name) != target:
            return await msg.reply_text("Цей журнал не підключений до цього чату або теми.")
        destinations.pop(name)
        write(destinations)
        return await msg.reply_text(f"{LABELS[name]} відключено.")
    if any(key != name and value == target for key, value in destinations.items()):
        return await msg.reply_text("Тут уже підключено інший журнал. Виберіть окрему групу або тему.")
    previous = destinations.get(name)
    if previous and previous != target:
        return await msg.reply_text("Журнал уже підключений деінде. Спочатку вимкніть його там командою з off.")
    await msg.reply_text(f"✅ {LABELS[name]}: нові записи надходитимуть сюди.")
    destinations[name] = target
    write(destinations)


async def publish(bot, destinations, name, body):
    target = destinations.get(name)
    if not isinstance(target, dict) or type(target.get("chat_id")) is not int or target["chat_id"] >= 0:
        return False
    args = {"chat_id": target["chat_id"], "text": body[:3800],
            "disable_notification": True, "disable_web_page_preview": True}
    thread = target.get("message_thread_id")
    if type(thread) is int and thread > 0:
        args["message_thread_id"] = thread
    try:
        await bot.send_message(**args)
    except TelegramError:
        LOG.warning("WorkPuls: delivery to the configured %s journal failed", name)
        return False
    return True


def trip_entry(item, clean):
    distance = item["end_km"] - item["start_km"]
    return (f"🚐 Рейс · {item['date']}\n"
            f"Водій: {item['driver']}\n"
            f"Авто: {clean(item['plate'])} · {clean(item['vehicle'])}\n"
            f"Маршрут: {item['route']}\n"
            f"Рейсів: {item['trip_count']} · {distance} км "
            f"({item['start_km']} → {item['end_km']})")


def dayoff_entry(item, dates, status):
    return (f"🗓 Відгул №{item['request_id'][:8]} · {status}\n"
            f"{item['name']} · {dates}")
