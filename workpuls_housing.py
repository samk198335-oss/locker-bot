"""Staff housing categories and an admin-approved Excel report."""
import io
import json
import re
import secrets
import time
from collections import Counter

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError

CHOICES = {
    "s": "Sochaczew Hostel agency",
    "t": "Teresin Hostel agency",
    "o": "Своє житло",
}
UNSET = "Не вказано"
PENDING = "housing_report_pending"


class DestinationError(ValueError):
    pass


def _name(row):
    return " ".join(str(row.get("surname") or "").split())


def read(path):
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Invalid housing register")
    return data


def label(employee, entries):
    entry = entries.get(str(employee.get("sap") or ""))
    if not isinstance(entry, dict) or entry.get("name") != _name(employee).casefold():
        return UNSET
    code = entry.get("code")
    return CHOICES.get(code, UNSET) if isinstance(code, str) else UNSET


def set_choice(path, lock, write, employee, code):
    sap, name = str(employee.get("sap") or ""), _name(employee)
    if not re.fullmatch(r"[0-9]{8,12}", sap) or not name or code not in (*CHOICES, "x"):
        raise ValueError("Invalid housing entry")
    with lock:
        entries = read(path)
        if code == "x":
            entries.pop(sap, None)
        else:
            entries[sap] = {"name": name.casefold(), "code": code}
        write(path, entries)
    return CHOICES.get(code, UNSET)


def rows_for_report(employees, entries):
    rows = [(_name(row), label(row, entries)) for row in employees
            if _name(row) and str(row.get("status", "active")).strip().casefold() == "active"]
    rank = {name: i for i, name in enumerate((*CHOICES.values(), UNSET))}
    return sorted(rows, key=lambda row: (rank[row[1]], row[0].casefold()))


def workbook(rows, day):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font, PatternFill

    book = Workbook()
    detail = book.active
    detail.title = "Проживання"
    summary = book.create_sheet("Підсумки")
    detail.append(["Працівник", "Проживання"])
    for row in rows:
        detail.append([ILLEGAL_CHARACTERS_RE.sub("", v)[:512] for v in row])
        for cell in detail[detail.max_row]:
            cell.data_type = "s"
    detail.auto_filter.ref = detail.dimensions
    summary.append(["Проживання", "Працівників"])
    counts = Counter(row[1] for row in rows)
    for category in (*CHOICES.values(), UNSET):
        summary.append([category, counts[category]])
    summary.append(["Усього активних", len(rows)])
    summary.append(["Станом на", day])
    summary.cell(summary.max_row, 2).number_format = "dd.mm.yyyy"
    for sheet, widths in ((detail, (36, 29)), (summary, (29, 17))):
        sheet.freeze_panes = "A2"
        sheet.column_dimensions["A"].width, sheet.column_dimensions["B"].width = widths
        sheet.row_dimensions[1].height = 23
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="24455D")
    result = io.BytesIO()
    book.save(result)
    result.seek(0)
    result.name = f"workpuls_housing_{day.isoformat()}.xlsx"
    return result


async def _verify_destination(bot, destinations, actor):
    target = destinations.get("shift")
    if not isinstance(target, dict) or type(target.get("chat_id")) is not int or target["chat_id"] >= 0:
        raise DestinationError("Журнал зміни не прив’язаний.")
    chat_id = target["chat_id"]
    thread = target.get("message_thread_id")
    try:
        chat = await bot.get_chat(chat_id)
        member = await bot.get_chat_member(chat_id, actor)
    except TelegramError:
        raise DestinationError("Бот не зміг перевірити доступ до журналу зміни.") from None
    if (chat.type not in ("group", "supergroup") or getattr(chat, "username", None)
            or getattr(chat, "active_usernames", None)):
        raise DestinationError("Звіт можна надсилати лише в закриту групу журналу зміни.")
    if member.status not in ("administrator", "creator"):
        raise DestinationError("Звіт може надіслати лише адміністратор цієї групи.")
    options = {"chat_id": chat_id}
    if type(thread) is int and thread > 0:
        options["message_thread_id"] = thread
    return options, chat.title or "Журнал зміни"


async def report(update, context, *, admin, destinations, read_rows, report_day):
    chat, user, message, query = (update.effective_chat, update.effective_user,
                                  update.effective_message, update.callback_query)
    if not admin or not chat or chat.type != "private" or not user or not message:
        if query:
            await query.answer("Лише для адміністратора в особистому чаті.", show_alert=True)
        return
    if query:
        await query.answer()
        pending = context.user_data.pop(PENDING, None)
        if (not pending or pending["actor"] != user.id
                or pending["expires"] < time.monotonic() or query.data != pending["action"]):
            return await message.reply_text("Запит застарів. Введи /housingreport ще раз.")
    else:
        context.user_data.pop(PENDING, None)
    try:
        options, title = await _verify_destination(context.bot, destinations(), user.id)
        rows = read_rows()
    except DestinationError as exc:
        return await message.reply_text(str(exc))
    except (OSError, ValueError):
        return await message.reply_text("Не вдалося прочитати дані для звіту.")
    if not rows or all(category == UNSET for _, category in rows):
        return await message.reply_text("Спершу вкажи житло хоча б в одній активній картці.")
    if not query:
        action = "wphr:" + secrets.token_hex(8)
        context.user_data[PENDING] = {
            "actor": user.id, "options": options, "action": action,
            "expires": time.monotonic() + 300,
        }
        return await message.reply_text(
            f"Надіслати Excel у «{title}»? Активних: {len(rows)}, "
            f"житло не вказано: {sum(category == UNSET for _, category in rows)}. "
            "У файлі лише ПІБ і тип житла, без адрес та SAP.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Надіслати в журнал", callback_data=action)]]),
        )
    if pending["options"] != options:
        return await message.reply_text("Група або тема журналу змінилася. Введи /housingreport ще раз.")
    try:
        document = workbook(rows, report_day)
        await context.bot.send_document(**options, document=document, filename=document.name,
                                        caption=f"🏠 Проживання працівників · {report_day:%d.%m.%Y}",
                                        disable_notification=True)
    except (TelegramError, OSError, ValueError):
        return await message.reply_text("Не вдалося підтвердити надсилання. Перевір журнал перед повторною спробою.")
    return await message.reply_text(f"✅ Excel-звіт надіслано в «{title}».")
