"""Admin-verified mapping for display names only; never grants bot roles."""
import json
import re


def valid_id(value):
    return bool(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,15}", value))


def valid_sap(value):
    return bool(isinstance(value, str) and re.fullmatch(r"[0-9]{8,12}", value))


def read_links(path):
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(
        not valid_id(key) or not valid_sap(value) for key, value in data.items()
    ) or len(set(data.values())) != len(data):
        raise ValueError("Invalid employee link file")
    return data


def db_name(employee):
    return " ".join(str((employee or {}).get("surname") or "").split())[:100]


async def manage(update, context, *, is_admin, path, lock, write, lookup, unlink=False):
    chat, message = update.effective_chat, update.effective_message
    if not is_admin or not chat or chat.type != "private" or not message:
        return
    args = getattr(context, "args", []) or []
    if len(args) != (1 if unlink else 2) or not valid_id(args[0]) or (
        not unlink and not valid_sap(args[1])
    ):
        return await message.reply_text("Команда: " + (
            "/unlinkemployee TELEGRAM_ID" if unlink else "/linkemployee TELEGRAM_ID SAP"))
    uid = args[0]
    name = None if unlink else db_name(lookup(args[1]))
    if not unlink and not name:
        return await message.reply_text("Для цього SAP не знайдено однієї картки з ПІБ. Нічого не змінено.")
    try:
        with lock:
            links = read_links(path)
            if unlink:
                if uid in links:
                    del links[uid]
                    write(path, links)
                    reply = "Прив’язку видалено. Ролі й журнали не змінено."
                else:
                    reply = "Цей Telegram ID ще не прив’язаний."
            elif any(other != uid and value == args[1] for other, value in links.items()):
                reply = "Цей SAP уже прив’язано до іншого акаунта. Нічого не змінено."
            elif (previous := links.get(uid)) is not None and previous != args[1]:
                reply = "Цей Telegram ID уже прив’язано до іншого SAP. Нічого не змінено."
            else:
                if previous != args[1]:
                    links[uid] = args[1]
                    write(path, links)
                reply = f"✅ Прив’язано: {name}. Ролі не змінено."
    except (OSError, ValueError):
        reply = "Не вдалося прочитати або зберегти прив’язки. Перевірте налаштування сховища."
    return await message.reply_text(reply)
