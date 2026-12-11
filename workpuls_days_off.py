"""Private Telegram time-off journal backed by WorkPuls's existing requests JSONL."""
import hashlib
import json
import logging
import re
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError

LOG = logging.getLogger(__name__)
WARSAW = ZoneInfo("Europe/Warsaw")
DATES = r"([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4})"
RANGE = re.compile(rf"^{DATES}(?:\s*[-–—]\s*{DATES})?$")
STATUS = {
    "pending": ("Очікує рішення", "Pending", "Pendiente"),
    "approved": ("Погоджено", "Approved", "Aprobada"),
    "denied": ("Відхилено", "Declined", "Rechazada"),
}
PAGE = 6


def parse_dates(value, today=None):
    match = RANGE.fullmatch(value.strip())
    if not match:
        raise ValueError("date format")
    def as_date(text):
        return datetime.strptime(text, "%d.%m.%Y").date() if "." in text else date.fromisoformat(text)
    start = as_date(match[1])
    end = as_date(match[2]) if match[2] else start
    if start < (today or datetime.now(WARSAW).date()) or end < start:
        raise ValueError("date order")
    return start.isoformat(), end.isoformat()


class Journal:
    def __init__(self, path, lock):
        self.path, self.lock = path, lock

    def _read(self):
        requests = {}
        try:
            with open(self.path, encoding="utf-8") as file:
                for index, line in enumerate(file):
                    try:
                        item = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") == "dayoff":
                        key = item.get("request_id")
                        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{20}", key):
                            key = hashlib.sha256(f"{index}:{line}".encode()).hexdigest()[:20]
                        requests[key] = dict(item, request_id=key, status="pending")
                    elif item.get("type") == "dayoff_decision":
                        key = item.get("request_id")
                        if not isinstance(key, str) or key not in requests:
                            continue
                        entry = requests[key]
                        if entry["status"] == "pending" and item.get("status") in ("approved", "denied"):
                            entry.update(status=item["status"], decided_at=item.get("created_at"),
                                         decided_by=item.get("decided_by"))
        except FileNotFoundError:
            pass
        return requests

    def _append(self, item):
        with open(self.path, "a+", encoding="utf-8") as file:
            # Leave any incomplete historical tail on its own line.
            file.seek(0, 2)
            if file.tell():
                with open(self.path, "rb") as raw:
                    raw.seek(-1, 2)
                    if raw.read(1) != b"\n":
                        file.write("\n")
            file.write(json.dumps(item, ensure_ascii=False) + "\n")

    def list(self, owner=None, pending_only=False):
        with self.lock:
            entries = self._read()
        return [r for r in reversed(list(entries.values()))
                if (owner is None or str(r.get("user_id")) == str(owner))
                and (not pending_only or r["status"] == "pending")]

    def submit(self, uid, name, start, end, lang):
        with self.lock:
            for item in self._read().values():
                if (str(item.get("user_id")) == str(uid)
                        and item.get("start") == start and item.get("end") == end
                        and item["status"] in ("pending", "approved")):
                    return item, False
            item = {"type": "dayoff", "request_id": uuid.uuid4().hex[:20],
                    "user_id": uid, "name": name, "start": start, "end": end,
                    "lang": lang, "created_at": datetime.now(WARSAW).isoformat(timespec="seconds")}
            self._append(item)
            return dict(item, status="pending"), True

    def decide(self, key, status, admin):
        if status not in ("approved", "denied"):
            raise ValueError("invalid status")
        with self.lock:
            item = self._read().get(key)
            if not item or item["status"] != "pending":
                return item, False
            stamp = datetime.now(WARSAW).isoformat(timespec="seconds")
            self._append({"type": "dayoff_decision", "request_id": key, "status": status,
                          "decided_by": admin, "created_at": stamp})
            return dict(item, status=status, decided_at=stamp, decided_by=admin), True


def tr(lang, uk, en, es):
    return {"uk": uk, "en": en, "es": es}.get(lang, uk)


def display_date(item):
    if item.get("start"):
        start, end = item["start"], item.get("end")
        return f"{start} → {end}" if end and end != start else start
    return " ".join(str(item.get("text") or "").split())[:220] or "—"


def group_date(item):
    # Old requests can contain free-form personal reasons; never share them to a group.
    return display_date(item) if item.get("start") else "Дата в старій заявці не структурована"


def employee_history(journal, uid, lang):
    entries = journal.list(owner=uid)[:10]
    heading = tr(lang, "Мої останні заявки", "My recent requests", "Mis últimas solicitudes")
    if not entries:
        return tr(lang, "У тебе ще немає заявок на вихідні.",
                  "You have no day-off requests yet.", "Aún no tienes solicitudes de días libres.")
    return heading + "\n\n" + "\n".join(
        f"{display_date(item)} · {tr(lang, *STATUS[item['status']])}" for item in entries)


def decision_row(item):
    key = item["request_id"]
    return [InlineKeyboardButton("✅ Погодити", callback_data=f"wpdo:approve:{key}"),
            InlineKeyboardButton("❌ Відхилити", callback_data=f"wpdo:deny:{key}")]


def _admin_name(item, resolve_name=None):
    verified = resolve_name(item.get("user_id")) if resolve_name else ""
    name = " ".join(str(verified or item.get("name") or "—").split())[:100]
    return (name, bool(verified))


def admin_page(journal, view="pending", page=0, *, resolve_name=None):
    items = journal.list(pending_only=(view == "pending"))
    page = min(max(page, 0), max(0, (len(items) - 1) // PAGE))
    controls = [[InlineKeyboardButton("Очікують", callback_data="wpdo:pending:0"),
                 InlineKeyboardButton("Усі заявки", callback_data="wpdo:all:0")]]
    title = "Заявки на вихідні · " + ("очікують рішення" if view == "pending" else "усі заявки")
    lines = [f"📋 {title} ({len(items)})"]
    for i, item in enumerate(items[page * PAGE:(page + 1) * PAGE], page * PAGE + 1):
        name, verified = _admin_name(item, resolve_name)
        name = name[:80] + (" (Telegram)" if resolve_name and not verified else "")
        lines.append(f"{i}. {name} · {display_date(item)} · {STATUS[item['status']][0]}")
        if item["status"] == "pending":
            controls.append([InlineKeyboardButton(f"№{i} · {name[:32]}",
                                                  callback_data=f"wpdo:show:{item['request_id']}")])
    if not items:
        lines.append("Записів немає.")
    nav = []
    if page:
        nav.append(InlineKeyboardButton("‹", callback_data=f"wpdo:{view}:{page-1}"))
    if (page + 1) * PAGE < len(items):
        nav.append(InlineKeyboardButton("›", callback_data=f"wpdo:{view}:{page+1}"))
    if nav:
        controls.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(controls)


def admin_detail(item, resolve_name=None):
    name, verified = _admin_name(item, resolve_name)
    if resolve_name and not verified:
        uid = item.get("user_id")
        name += " (Telegram, не прив’язано)"
        if type(uid) is int and uid > 0:
            name += f"\nTelegram ID: {uid}\nПрив’язка після перевірки: /linkemployee {uid} SAP"
    return (f"🗓 Заявка на вихідні\n{name}\n{display_date(item)}\n"
            f"Створено: {str(item.get('created_at') or '—')[:16]}\n"
            f"Статус: {STATUS[item['status']][0]}")


async def notify_admins(bot, admins, item, *, resolve_name=None):
    for uid in admins:
        try:
            await bot.send_message(uid, admin_detail(item, resolve_name),
                                   reply_markup=InlineKeyboardMarkup([decision_row(item)]))
        except TelegramError:
            LOG.warning("WorkPuls day-off admin notification failed")


async def admin_callback(update, context, *, journal, authorized, on_decision=None, resolve_name=None):
    query = update.callback_query
    if not query:
        return
    if not update.effective_chat or update.effective_chat.type != "private" or not authorized:
        return await query.answer("Доступ лише для адміністратора.", show_alert=True)
    data = (query.data or "").split(":")
    if len(data) != 3:
        return await query.answer()
    _, action, key = data
    if action in ("pending", "all") and re.fullmatch(r"[0-9]{1,6}", key):
        await query.answer()
        body, markup = admin_page(journal, action, int(key), resolve_name=resolve_name)
    elif action in ("show", "approve", "deny") and re.fullmatch(r"[a-f0-9]{20}", key):
        if action == "show":
            item = next((r for r in journal.list() if r["request_id"] == key), None)
        else:
            status = "approved" if action == "approve" else "denied"
            item, changed = journal.decide(key, status, update.effective_user.id)
            if item and not changed:
                return await query.answer("Заявку вже розглянуто.", show_alert=True)
        if not item:
            return await query.answer("Запис не знайдено.", show_alert=True)
        await query.answer()
        body = admin_detail(item, resolve_name)
        rows = [decision_row(item)] if item["status"] == "pending" else []
        rows.append([InlineKeyboardButton("‹ Журнал", callback_data="wpdo:pending:0")])
        markup = InlineKeyboardMarkup(rows)
        if action != "show":
            lang = item.get("lang", "uk")
            try:
                await context.bot.send_message(int(item["user_id"]),
                    f"🗓 {display_date(item)} · {tr(lang, *STATUS[item['status']])}")
            except (TelegramError, ValueError, TypeError, KeyError):
                LOG.warning("WorkPuls day-off decision notification failed")
                body += "\nНе вдалося повідомити працівника; рішення збережено."
            if on_decision is not None:
                await on_decision(item)
    else:
        return await query.answer()
    if query.message.text != body or query.message.reply_markup != markup:
        await query.edit_message_text(body, reply_markup=markup)
