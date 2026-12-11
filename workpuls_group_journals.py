"""Publish only new entries to administrator-bound Telegram journals."""
import logging
from datetime import date

from telegram.error import BadRequest, Forbidden, TelegramError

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


def _destination_args(destinations, name):
    target = destinations.get(name)
    if not isinstance(target, dict) or type(target.get("chat_id")) is not int or target["chat_id"] >= 0:
        return None
    args = {"chat_id": target["chat_id"], "disable_notification": True}
    thread = target.get("message_thread_id")
    if type(thread) is int and thread > 0:
        args["message_thread_id"] = thread
    return args


async def publish(bot, destinations, name, body):
    args = _destination_args(destinations, name)
    if args is None:
        return False
    try:
        await bot.send_message(**args, text=body[:3800], disable_web_page_preview=True)
    except TelegramError:
        LOG.warning("WorkPuls: delivery to the configured %s journal failed", name)
        return False
    return True


async def publish_trip(bot, destinations, item, clean):
    """Return photo, text, failed or uncertain; never send a photo to shift."""
    args = _destination_args(destinations, "drivers")
    if args is None:
        return "failed"
    caption = trip_entry(item, clean)
    photo = item.get("photo_file_id")
    if isinstance(photo, str) and photo.strip():
        try:
            await bot.send_photo(**args, photo=photo, caption=caption)
            return "photo"
        except (BadRequest, Forbidden):
            LOG.warning("WorkPuls: odometer photo rejected by the drivers journal")
        except TelegramError:
            LOG.warning("WorkPuls: odometer photo delivery could not be confirmed")
            return "uncertain"  # A timeout can be an accepted upload.
    posted = await publish(bot, destinations, "drivers", caption + "\n⚠️ Фото не прикріплено.")
    return "text" if posted else "failed"


def _short(value, size):
    value = " ".join(str(value).split())
    return value if len(value) <= size else value[:size - 1] + "…"


def trip_entry(item, clean):
    distance = item["end_km"] - item["start_km"]
    day = str(item["date"])
    try:
        day = date.fromisoformat(day).strftime("%d.%m.%Y")
    except ValueError:
        day = _short(day, 24)
    return (f"🚐 Рейс · {day}\n"
            f"Водій: {_short(item['driver'], 84)}\n"
            f"Авто: {_short(clean(item['plate']), 26)} · {_short(clean(item['vehicle']), 65)}\n"
            f"Одометр: {item['start_km']} → {item['end_km']} км\n"
            f"Пробіг: {distance} км · Рейсів: {item['trip_count']}\n"
            f"Маршрут: {_short(item['route'], 210)}")


def dayoff_entry(item, dates, status):
    return (f"🗓 Відгул №{item['request_id'][:8]} · {status}\n"
            f"{item['name']} · {dates}")
