"""Read-only monthly reporting for the existing WorkPuls trip JSONL."""
from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
TRIP_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
CALLBACK_PATTERN = r"^wpjr:[0-9]{4}-(?:0[1-9]|1[0-2])$"
WARSAW = ZoneInfo("Europe/Warsaw")

LABELS = ("📊 Звіт за місяць", "📊 Monthly trip report", "📊 Informe mensual de viajes")
STRINGS = {
    "uk": {
        "menu": "📋 Журнал рейсів. Оберіть місяць. Для давнішого місяця: /driverreport РРРР-ММ",
        "usage": "Вкажіть місяць у форматі /driverreport РРРР-ММ, наприклад /driverreport 2026-11.",
        "denied": "Журнал рейсів доступний лише водіям та адміністраторам в особистому чаті.",
        "empty": "За {month} рейсів не знайдено.",
        "result": "📋 {month}: записів {records}, рейсів {runs}, кілометрів {km}.",
        "skipped": "\n⚠️ Записів, які не вдалося прочитати або перевірити: {count}. У підсумок їх не включено.",
        "error": "Не вдалося прочитати журнал рейсів. Спробуйте пізніше.",
        "details": "Журнал рейсів",
        "totals": "Підсумки за водіями й автомобілями",
    },
    "en": {
        "menu": "📋 Trip journal. Choose a month. For an older month: /driverreport YYYY-MM",
        "usage": "Use /driverreport YYYY-MM, for example /driverreport 2026-11.",
        "denied": "The trip journal is available to drivers and admins in private chats only.",
        "empty": "No trips found for {month}.",
        "result": "📋 {month}: {records} entries, {runs} runs, {km} km.",
        "skipped": "\n⚠️ {count} unreadable or invalid entries are excluded from totals.",
        "error": "Could not read the trip journal. Please try again later.",
        "details": "Trip journal",
        "totals": "Totals by driver and vehicle",
    },
    "es": {
        "menu": "📋 Registro de viajes. Elige un mes. Para uno anterior: /driverreport AAAA-MM",
        "usage": "Usa /driverreport AAAA-MM, por ejemplo /driverreport 2026-11.",
        "denied": "El registro solo está disponible para conductores y administradores en un chat privado.",
        "empty": "No se encontraron viajes para {month}.",
        "result": "📋 {month}: {records} registros, {runs} viajes, {km} km.",
        "skipped": "\n⚠️ Se excluyeron {count} registros ilegibles o no válidos.",
        "error": "No se pudo leer el registro. Inténtalo más tarde.",
        "details": "Registro de viajes",
        "totals": "Totales por conductor y vehículo",
    },
}


@dataclass(frozen=True)
class Trip:
    day: date
    uid: int
    driver: str
    vehicle: str
    plate: str
    route: str
    start: int
    end: int
    runs: int
    private: bool

    @property
    def km(self):
        return self.end - self.start

    @property
    def vehicle_key(self):
        # Use the registration plate when recorded; legacy data may contain only a model.
        return (("plate", "".join(self.plate.upper().split())) if self.plate
                else ("model", self.vehicle.casefold()), self.private)


def _identity(value, *, positive=False):
    if type(value) is int:
        number = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value.strip()):
        number = int(value)
    else:
        raise ValueError("Invalid integer")
    if number < int(positive):
        raise ValueError("Invalid integer")
    return number


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _private_carrier(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        value = value.strip().casefold()
        if value in ("true", "1", "yes"):
            return True
        if value in ("false", "0", "no", ""):
            return False
    if value in (0, 1):
        return bool(value)
    raise ValueError("Invalid carrier")


def validate_month(value):
    if not isinstance(value, str) or not MONTH.fullmatch(value):
        raise ValueError("Invalid month")
    date.fromisoformat(value + "-01")
    return value


def upcoming_month_choices(today=None, count=6):
    today = today or datetime.now(WARSAW).date()
    month = today.replace(day=1)
    choices = []
    for _ in range(count):
        choices.append(month.isoformat()[:7])
        if month == date.min:
            break
        month = (month - timedelta(days=1)).replace(day=1)
    return choices


def read_month(path, month, *, allowed_uid=None, lock=None, clean_text=None, resolve_name=None):
    """Return exact-date rows plus skipped count; never expose other drivers' rows."""
    validate_month(month)
    trips, skipped = [], 0
    clean_text = clean_text or (lambda text: text)
    with lock if lock is not None else nullcontext():
        try:
            file = open(path, encoding="utf-8-sig", errors="surrogateescape")
        except FileNotFoundError:
            return trips, skipped
        with file:
            for line in file:
                if not line.strip():
                    continue
                try:
                    line.encode("utf-8", errors="strict")
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("Invalid row")
                    uid = _identity(row.get("user_id"), positive=True)
                except (ValueError, RecursionError):
                    if allowed_uid is None:
                        skipped += 1
                    continue
                if allowed_uid is not None and uid != allowed_uid:
                    continue
                raw_day = _text(row.get("date"))
                if not raw_day.startswith(month):
                    continue
                try:
                    if not TRIP_DAY.fullmatch(raw_day):
                        raise ValueError("Invalid date")
                    day = date.fromisoformat(raw_day)
                    start = _identity(row.get("start_km"))
                    end = _identity(row.get("end_km"))
                    runs = _identity(row.get("trip_count", 1), positive=True)
                    if end < start:
                        raise ValueError("Decreasing odometer")
                    trips.append(Trip(
                        day, uid, _text(row.get("driver")),
                        clean_text(_text(row.get("vehicle"))),
                        clean_text(_text(row.get("plate"))),
                        _text(row.get("route")), start, end, runs,
                        _private_carrier(row.get("private_carrier", False)),
                    ))
                except ValueError:
                    skipped += 1
    if resolve_name is not None:
        names = {uid: resolve_name(uid) for uid in {t.uid for t in trips}}
        trips = [replace(t, driver=names[t.uid]) if names[t.uid] else t for t in trips]
    trips.sort(key=lambda t: (t.day, t.uid, t.start, t.end))
    return trips, skipped


def _safe_cell(value):
    # Prevent spreadsheet clients from interpreting Telegram text as formulas.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _csv_file(name, header, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe_cell(cell) for cell in row])
    result = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    result.name = name
    return result


def detail_file(month, trips):
    return _csv_file(
        f"workpuls_drivers_{month}.csv",
        ("Date", "Telegram ID", "Driver", "Vehicle", "Plate", "Route",
         "Start km", "End km", "Distance km", "Runs", "Private carrier"),
        ((t.day.isoformat(), t.uid, t.driver, t.vehicle, t.plate, t.route,
          t.start, t.end, t.km, t.runs, t.private) for t in trips),
    )


def trip_total(trips):
    return len(trips), sum(t.runs for t in trips), sum(t.km for t in trips)


def _summary_rows(trips):
    drivers, vehicles, pairs = defaultdict(list), defaultdict(list), defaultdict(list)
    names, labels = {}, {}
    for trip in trips:
        drivers[trip.uid].append(trip)
        vehicles[trip.vehicle_key].append(trip)
        pairs[trip.uid, trip.vehicle_key].append(trip)
        if trip.driver or trip.uid not in names:
            names[trip.uid] = trip.driver
        plate, model, _ = labels.get(trip.vehicle_key, ("", "", trip.private))
        labels[trip.vehicle_key] = (trip.plate or plate, trip.vehicle or model, trip.private)
    rows = [("TOTAL", "", "", "", "", "", *trip_total(trips))]
    for uid in sorted(drivers, key=lambda uid: (names[uid].casefold(), uid)):
        rows.append(("DRIVER", uid, names[uid], "", "", "", *trip_total(drivers[uid])))
    for vehicle_key in sorted(vehicles):
        rows.append(("VEHICLE", "", "", *labels[vehicle_key], *trip_total(vehicles[vehicle_key])))
    for uid, vehicle_key in sorted(pairs):
        rows.append(("DRIVER + VEHICLE", uid, names[uid], *labels[vehicle_key],
                     *trip_total(pairs[uid, vehicle_key])))
    return rows


def summary_file(month, trips):
    return _csv_file(
        f"workpuls_drivers_summary_{month}.csv",
        ("Scope", "Telegram ID", "Driver", "Plate", "Vehicle", "Private carrier",
         "Entries", "Runs", "Distance km"), _summary_rows(trips),
    )


def workbook_file(month, trips, language="uk"):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    validate_month(month)
    labels = {
        "uk": (("Рейси", "Підсумки"), ("Дата виїзду", "Водій", "Маршрут", "Км", "Рейсів", "Авто", "Номер авто", "Одометр: старт", "Одометр: фініш", "Приватний перевізник"),
               ("Групування", "Водій", "Номер авто", "Авто", "Приватний перевізник", "Записів", "Рейсів", "Км"), ("Усього", "Водій", "Авто", "Водій + авто"), ("Так", "Ні")),
        "en": (("Trips", "Totals"), ("Trip date", "Driver", "Route", "Km", "Runs", "Vehicle", "Plate", "Start odometer", "End odometer", "Private carrier"),
               ("Scope", "Driver", "Plate", "Vehicle", "Private carrier", "Entries", "Runs", "Km"), ("Total", "Driver", "Vehicle", "Driver + vehicle"), ("Yes", "No")),
        "es": (("Viajes", "Totales"), ("Fecha del viaje", "Conductor", "Ruta", "Km", "Viajes", "Vehículo", "Matrícula", "Odómetro inicial", "Odómetro final", "Transporte privado"),
               ("Grupo", "Conductor", "Matrícula", "Vehículo", "Transporte privado", "Registros", "Viajes", "Km"), ("Total", "Conductor", "Vehículo", "Conductor + vehículo"), ("Sí", "No")),
    }
    tabs, detail_headers, totals_headers, scopes, answers = labels.get(language, labels["uk"])
    scope_labels = dict(zip(("TOTAL", "DRIVER", "VEHICLE", "DRIVER + VEHICLE"), scopes))
    book = Workbook()
    detail = book.active
    detail.title = tabs[0]
    totals = book.create_sheet(tabs[1])

    def row(sheet, values):
        sheet.append([ILLEGAL_CHARACTERS_RE.sub("", v)[:32767] if isinstance(v, str) else v for v in values])
        for cell, value in zip(sheet[sheet.max_row], values):
            if isinstance(value, str):
                cell.data_type = "s"  # All user-entered text is literal, never a formula.

    def finish(sheet, widths, freeze):
        sheet.freeze_panes = freeze
        sheet.auto_filter.ref = sheet.dimensions
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="24455D")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[1].height = 30

    row(detail, detail_headers)
    for t in trips:
        row(detail, (t.day, t.driver, t.route, t.km, t.runs, t.vehicle, t.plate, t.start, t.end,
                     answers[0 if t.private else 1]))
        detail.cell(detail.max_row, 1).number_format = "dd.mm.yyyy"
    finish(detail, (17, 23, 34, 9, 10, 22, 16, 17, 17, 22), "B2")

    row(totals, totals_headers)
    for scope, _, driver, plate, model, private, records, runs, km in _summary_rows(trips):
        row(totals, (scope_labels[scope], driver, plate, model,
                     answers[0 if private else 1] if isinstance(private, bool) else "",
                     records, runs, km))
    finish(totals, (23, 23, 16, 22, 22, 11, 10, 10), "A2")
    result = io.BytesIO()
    book.save(result)
    result.seek(0)
    result.name = f"workpuls_drivers_{month}.xlsx"
    return result


async def send_trip_report(update, context, *, path, language, is_admin, is_driver,
                           action="command", lock=None, clean_text=None, resolve_name=None):
    """Expose the existing journal privately; check permissions again on callbacks."""
    strings = STRINGS.get(language, STRINGS["uk"])
    query = update.callback_query if action == "callback" else None
    private = bool(update.effective_chat and update.effective_chat.type == "private")
    user, message = update.effective_user, update.effective_message
    if not private or user is None or message is None or not (is_admin or is_driver):
        if query:
            return await query.answer(strings["denied"], show_alert=True)
        if private and message is not None:
            return await message.reply_text(strings["denied"])
        return

    if action == "menu":
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        months = upcoming_month_choices()
        keyboard = [
            [InlineKeyboardButton(m, callback_data=f"wpjr:{m}") for m in months[i:i + 2]]
            for i in range(0, len(months), 2)
        ]
        return await message.reply_text(strings["menu"], reply_markup=InlineKeyboardMarkup(keyboard))

    if query:
        await query.answer()
        candidate = str(query.data or "").removeprefix("wpjr:")
    else:
        args = getattr(context, "args", None) or []
        if len(args) > 1:
            return await message.reply_text(strings["usage"])
        candidate = args[0] if args else upcoming_month_choices(count=1)[0]
    try:
        month = validate_month(candidate)
    except ValueError:
        return await message.reply_text(strings["usage"])

    try:
        trips, skipped = read_month(path, month, allowed_uid=None if is_admin else user.id,
                                    lock=lock, clean_text=clean_text, resolve_name=resolve_name)
    except OSError:
        return await message.reply_text(strings["error"])
    records, runs, km = trip_total(trips)
    status = (strings["result"].format(month=month, records=records, runs=runs, km=km)
              if trips else strings["empty"].format(month=month))
    if skipped:
        status += strings["skipped"].format(count=skipped)
    await message.reply_text(status)
    if trips:
        report = workbook_file(month, trips, language)
        await message.reply_document(document=report, filename=report.name,
                                     caption=f"{strings['details']} · {month} (Excel)")
