# -*- coding: utf-8 -*-
BOT_BUILD = "2026-12-11-workpuls-housing-menu-v35"
import os
import csv
import re
import zipfile
import tempfile
import shutil
import uuid
import threading
from datetime import datetime, timedelta
from io import StringIO
import io
from http.server import HTTPServer, BaseHTTPRequestHandler

import requests
import workpuls_days_off as days_off
import workpuls_driver_journal as driver_journal
import workpuls_group_journals as group_journals
import workpuls_identity as employee_identity
import workpuls_housing as housing
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, Document, InputFile, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardRemove, BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ==============================
# RENDER HEALTH PORT
# ==============================

class HealthHandler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

def run_http_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()

threading.Thread(target=run_http_server, daemon=True).start()

# VERSION: main_sap_v15_simple_hall_roster_avg_sort
# ==============================
# CONFIG
# ==============================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_USER_IDS = {int(x.strip()) for x in os.getenv("ADMIN_USER_IDS", "6130006353,7293288896").split(",") if x.strip().isdigit()}

OCR_SPACE_API_KEY = os.getenv("OCR_SPACE_API_KEY", "").strip()
CSV_URL = os.getenv(
    "CSV_URL",
    "https://docs.google.com/spreadsheets/d/1blFK5rFOZ2PzYAQldcQd8GkmgKmgqr1G5BkD40wtOMI/export?format=csv"
).strip()

# Persistent Render Disk.
# On Render set Disk Mount Path = /data.
# All bot databases and backups are stored here, so they survive deploy/restart.
DATA_DIR = os.getenv("DATA_DIR", "/data").strip()
os.makedirs(DATA_DIR, exist_ok=True)

EMPLOYEES_DB_PATH = os.getenv("EMPLOYEES_DB_PATH", os.path.join(DATA_DIR, "employees.csv")).strip()
OLD_LOCAL_DB_PATH = os.getenv("LOCAL_DB_PATH", os.path.join(DATA_DIR, "local_data.csv")).strip()

SHIFTS_DB_PATH = os.getenv("SHIFTS_DB_PATH", os.path.join(DATA_DIR, "shifts.csv")).strip()
PERF_DB_PATH = os.getenv("PERF_DB_PATH", os.path.join(DATA_DIR, "performance.csv")).strip()
SHIFT_SUMMARY_DB_PATH = os.getenv("SHIFT_SUMMARY_DB_PATH", os.path.join(DATA_DIR, "shift_summary.csv")).strip()
WEEKLY_SHIFT_DB_PATH = os.getenv("WEEKLY_SHIFT_DB_PATH", os.path.join(DATA_DIR, "weekly_shifts.csv")).strip()

BACKUP_CHAT_ID_RAW = os.getenv("BACKUP_CHAT_ID", "").strip()
BACKUP_CHAT_ID = int(BACKUP_CHAT_ID_RAW) if BACKUP_CHAT_ID_RAW else None

BACKUP_DIR = os.getenv("BACKUP_DIR", os.path.join(DATA_DIR, "backups")).strip()
os.makedirs(BACKUP_DIR, exist_ok=True)

WRITE_LOCK = threading.RLock()

_employee_cache = {"mtime": None, "rows": []}
_shift_cache = {"mtime": None, "rows": []}
_perf_cache = {"mtime": None, "rows": []}
_summary_cache = {"mtime": None, "rows": []}
_weekly_cache = {"mtime": None, "rows": []}

# ==============================
# FIXED SAP LIST
# ==============================

SEED_SAP_LIST = """
51010777 - BABAKHANOVA OLHA
51011125 - BEREZIUK ALINA
51011091 - FITENKO NASTASIIA
51010373 - FITENKO NATALIA
51010279 - HANCHARYK TATSIANA
51009485 - HAVRYLIUK YULIIA
51011117 - HLABUS SOFIIA
51011047 - HRYSHCHUK ARTEM
51010539 - HUNKA VLADYSLAV
51010062 - ISAKOVA VALENTYNA
51010970 - KOBETS KATERYNA
51010773 - KONONOVYCH SNIZHANA
51011078 - KONOPLITSKA SVITLANA
51011043 - KOROLENKO VALENTYN
51010667 - KUFLOVSKYI DEMIAN
51010744 - KUZ VALERII
51010372 - KUZMINA OLHA
51011054 - KUZOVKIN DMYTRO
51010775 - KYDUN SOFIIA
51010446 - LAKHTIUK OLEH
51009922 - LAPCHUK TETIANA
51011075 - LEBEDKO SERHII
51011118 - LENCHUK ANZHELA
51010825 - MARCHENKO OLEKSANDR
51010281 - MARUSHKO YARYNA
51009619 - MELNIKAU DZMITRY
51011028 - MISIUK MARIIA
51010828 - MOROZ VLADYSLAV
51010801 - MUKHOV DANYLO
51010937 - MUSHYNSKA TETIANA
51010972 - MUSIIENKO VALERIIA
51010936 - MUZYKA ILONA
51011127 - NIKOLAIEVA MARIIA
51010909 - NIKOLTSIV MYKHAILO
51010908 - NIKOLTSIV NADIIA
51010939 - OSTAPCHUK SVITLANA
51010881 - PETRIV DMYTRO
51011124 - PIDHURSKYI VITALII
51010826 - POLISHCHUK IVAN
51010447 - PRYIMACHUK ANHELINA
51010971 - RUDCHYK IRYNA
51010852 - SAFRONIUK NATALIIA
51011071 - SAMKOV OLEKSANDR
51009998 - SAMOLIUK YULIIA
51011126 - SAVYCH YEVHENIIA
51009288 - SHKURYNSKA NATALIIA
51011116 - SOLTYS SOLOMIIA
51010668 - SPALYLO MYKHAILO
51011120 - STOIANOVSKA YELYZAVETA
51011048 - TKACHENKO KIRA
51011074 - TOMASHEVYCH STANISLAV
51011107 - TRETIAKOV OLEKSANDR
51010002 - TROKHYMETS DMYTRO
51010827 - TYMOSHEVSKYI ANDRII
51010776 - ULOSHVAI ARTEM
51010540 - VOVK ANNA
51010853 - YAKYMCHUK STEPAN
51010774 - YURASHKEVYCH YURII
51010938 - YURKIV VIKTORIIA
51010541 - ZALEVSKYI NAZAR
""".strip()

# ==============================
# UI
# ==============================

BTN_EMPLOYEE_MENU = "\U0001f464 \u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a"
BTN_WORK_MENU = "\U0001f3ed \u041e\u0440\u0433\u0430\u043d\u0456\u0437\u0430\u0446\u0456\u044f \u0440\u043e\u0431\u043e\u0442\u0438"
BTN_BACKUP = "\U0001f4be Backup \u0431\u0430\u0437\u0438"
BTN_SEED_SAP = "\U0001f9ec Seed SAP"
BTN_RESTORE = "\u267b\ufe0f \u0412\u0456\u0434\u043d\u043e\u0432\u0438\u0442\u0438 \u0437 \u0444\u0430\u0439\u043b\u0443"
BTN_BACK = "\u2b05\ufe0f \u041d\u0430\u0437\u0430\u0434"
BTN_CANCEL = "\u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438"

MAIN_KB = ReplyKeyboardMarkup(
    [[BTN_EMPLOYEE_MENU, BTN_WORK_MENU], [BTN_BACKUP, BTN_SEED_SAP], [BTN_RESTORE]],
    resize_keyboard=True
)

BTN_STATS = "\U0001f4ca \u0421\u0442\u0430\u0442\u0438\u0441\u0442\u0438\u043a\u0430"
BTN_ALL = "\U0001f465 \u0412\u0441\u0456"
BTN_CARD = "\U0001f50e \u041a\u0430\u0440\u0442\u043a\u0430 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"
BTN_NO_SAP = "\u26a0\ufe0f \u0411\u0435\u0437 SAP"
BTN_WITH_LOCKER = "\U0001f5c4\ufe0f \u0417 \u0448\u0430\u0444\u043a\u043e\u044e"
BTN_NO_LOCKER = "\u26d4 \u0411\u0435\u0437 \u0448\u0430\u0444\u043a\u0438"
BTN_WITH_KNIFE = "\U0001f52a \u0417 \u043d\u043e\u0436\u0435\u043c"
BTN_NO_KNIFE = "\U0001f6ab \u0411\u0435\u0437 \u043d\u043e\u0436\u0430"
BTN_ADD = "\u2795 \u0414\u043e\u0434\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"
BTN_EDIT = "\u270f\ufe0f \u0420\u0435\u0434\u0430\u0433\u0443\u0432\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"
BTN_DELETE = "\U0001f5d1\ufe0f \u0412\u0438\u0434\u0430\u043b\u0438\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"
BTN_LOW_WEEK = "\U0001f4c9 \u041d\u0438\u0437\u044c\u043a\u0430 \u0432\u0438\u0434\u0430\u0439\u043d\u0456\u0441\u0442\u044c 7 \u0434\u043d\u0456\u0432"
BTN_INACTIVE_30 = "\U0001f552 \u041d\u0435\u0430\u043a\u0442\u0438\u0432\u043d\u0456 30+ \u0434\u043d\u0456\u0432"

EMPLOYEE_KB = ReplyKeyboardMarkup(
    [
        [BTN_STATS, BTN_ALL],
        [BTN_CARD, BTN_NO_SAP],
        [BTN_WITH_LOCKER, BTN_NO_LOCKER],
        [BTN_WITH_KNIFE, BTN_NO_KNIFE],
        [BTN_LOW_WEEK, BTN_INACTIVE_30],
        [BTN_ADD, BTN_EDIT],
        [BTN_DELETE],
        [BTN_BACK],
    ],
    resize_keyboard=True
)

BTN_SHIFT_CREATE = "\u2795 \u0421\u0442\u0432\u043e\u0440\u0438\u0442\u0438 \u0437\u043c\u0456\u043d\u0443"
BTN_SHIFT_SHOW = "\U0001f4cb \u041f\u043e\u043a\u0430\u0437\u0430\u0442\u0438 \u0437\u043c\u0456\u043d\u0443"
BTN_SPLIT_DAY_NIGHT = "\U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night"
BTN_SHIFT_ADD_LIST = "\u2795 \u0414\u043e\u0434\u0430\u0442\u0438 \u0441\u043f\u0438\u0441\u043e\u043a \u0443 \u0437\u043c\u0456\u043d\u0443"
BTN_SHIFT_WORKERS = "\U0001f477 \u0421\u043f\u0438\u0441\u043e\u043a \u0437\u043c\u0456\u043d\u0438"
BTN_DISTRIBUTE_WORKERS = "\U0001f9e9 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u043f\u043e \u0433\u0440\u0443\u043f\u0430\u0445"
BTN_GROUPS_OVERVIEW = "\U0001f4e6 \u0413\u0440\u0443\u043f\u0438 \u0437\u043c\u0456\u043d\u0438"
BTN_GROUP_ADD_WORKERS = "\U0001f465 \u0414\u043e\u0434\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0443 \u0433\u0440\u0443\u043f\u0443"
BTN_IMPORT_PERCENT = "\U0001f4e5 \u0406\u043c\u043f\u043e\u0440\u0442 % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e"
BTN_IMPORT_PHOTO = "\U0001f4f8 \u0424\u043e\u0442\u043e % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e"
BTN_CLEAR_PERCENT_DATE = "\U0001f9f9 \u041e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 % \u0437\u0430 \u0434\u0430\u0442\u0443"
BTN_CONFIRM_SAVE_IMPORT = "\u2705 \u0417\u0431\u0435\u0440\u0435\u0433\u0442\u0438 OCR"
BTN_CANCEL_IMPORT = "\u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438 OCR"
BTN_GROUP_SET_PERCENT = "\U0001f4c8 \u0412\u043d\u0435\u0441\u0442\u0438 % \u0433\u0440\u0443\u043f\u0438"
BTN_SORT_WORKERS = "\U0001f4cc \u0421\u043e\u0440\u0442\u0443\u0432\u0430\u043d\u043d\u044f \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432"
BTN_EXPORT_TXT = "\U0001f4dd \u0415\u043a\u0441\u043f\u043e\u0440\u0442 \u0437\u043c\u0456\u043d\u0438 TXT"
BTN_SHIFT_SUMMARY = "\U0001f4ca % \u043f\u043e \u0437\u043c\u0456\u043d\u0456"
BTN_SHIFT_BACKUP = "\U0001f4be Backup \u0437\u043c\u0456\u043d\u0438"
BTN_WEEKLY_SHIFTS = "\U0001f4c5 \u0421\u0442\u0430\u043b\u0456 \u0437\u043c\u0456\u043d\u0438"
BTN_AGENCY_DYNAMICS = "\U0001f4c8 \u0414\u0438\u043d\u0430\u043c\u0456\u043a\u0430 \u0432\u0438\u0434\u0430\u0439\u043d\u043e\u0441\u0442\u0456"

WORK_KB = ReplyKeyboardMarkup(
    [
        [BTN_SHIFT_CREATE, BTN_SHIFT_SHOW],
        [BTN_SHIFT_ADD_LIST, BTN_SHIFT_WORKERS],
        [BTN_IMPORT_PERCENT, BTN_IMPORT_PHOTO],
        [BTN_CLEAR_PERCENT_DATE],
        [BTN_SORT_WORKERS, BTN_AGENCY_DYNAMICS],
        [BTN_EXPORT_TXT, BTN_SHIFT_BACKUP],
        [BTN_BACK],
    ],
    resize_keyboard=True
)

# ==============================
# HELPERS
# ==============================

def normalize_text(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"\s+", " ", s)
    return s

def safe_lower(s: str) -> str:
    return normalize_text(s).lower()

def is_btn(text: str, keyword: str) -> bool:
    return safe_lower(text) == safe_lower(keyword) or safe_lower(keyword) in safe_lower(text)

def now_ts() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

def today_ddmmyyyy() -> str:
    return datetime.now().strftime("%d.%m.%Y")

def _file_mtime(path: str):
    try:
        return os.path.getmtime(path)
    except Exception:
        return None

def atomic_write_csv(path: str, fieldnames: list, rows: list):
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    os.replace(tmp_path, path)

def parse_ddmmyyyy(s: str):
    try:
        return datetime.strptime(normalize_text(s), "%d.%m.%Y")
    except Exception:
        return None

def parse_mmyyyy(s: str):
    try:
        return datetime.strptime("01." + normalize_text(s), "%d.%m.%Y")
    except Exception:
        return None

def month_key_from_date_str(date_str: str) -> str:
    dt = parse_ddmmyyyy(date_str)
    return dt.strftime("%m.%Y") if dt else ""

def extract_date_from_btn(text: str) -> str:
    t = normalize_text(text)
    if t == "-":
        return today_ddmmyyyy()
    return normalize_text(t.replace("\U0001f4c5", ""))

def date_kb(days_back: int = 14, days_forward: int = 7):
    today = datetime.now().date()
    dates = []
    for d in range(days_back, 0, -1):
        dates.append((today - timedelta(days=d)).strftime("%d.%m.%Y"))
    dates.append(today.strftime("%d.%m.%Y"))
    for d in range(1, days_forward + 1):
        dates.append((today + timedelta(days=d)).strftime("%d.%m.%Y"))

    rows, row = [], []
    for s in dates:
        row.append(KeyboardButton(f"\U0001f4c5 {s}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([KeyboardButton(BTN_CANCEL)])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def normalize_shift_type(text: str) -> str:
    t = safe_lower(text)
    if t in {"night", "\u043d\u0456\u0447", "\u043d\u0456\u0447\u043d\u0430"}:
        return "night"
    if t in {"day", "\u0434\u0435\u043d\u044c", "\u0434\u0435\u043d\u043d\u0430"}:
        return "day"
    return ""

def shift_type_label(st: str) -> str:
    return "\u043d\u0456\u0447\u043d\u0430" if safe_lower(st) == "night" else "\u0434\u0435\u043d\u043d\u0430"

def shift_type_kb():
    return ReplyKeyboardMarkup([[KeyboardButton("day"), KeyboardButton("night")], [KeyboardButton(BTN_CANCEL)]], resize_keyboard=True)

def hala_kb():
    return ReplyKeyboardMarkup(
        [[KeyboardButton("HALA 1"), KeyboardButton("HALA 2")],
         [KeyboardButton("HALA 3"), KeyboardButton("HALA 4")],
         [KeyboardButton(BTN_CANCEL)]],
        resize_keyboard=True
    )

def safe_float(s: str):
    try:
        return float(normalize_text(s).replace("%", "").replace(",", "."))
    except Exception:
        return None

def fmt_percent(p):
    val = safe_float(str(p))
    if val is None:
        return "-"
    return f"{val:.2f}".replace(".", ",")

async def send_long_text(update, text: str, reply_markup=None, chunk_size: int = 3800):
    """Send long Telegram text safely in several messages (Telegram limit is 4096 chars)."""
    text = str(text or "")
    if len(text) <= chunk_size:
        await update.message.reply_text(text, reply_markup=reply_markup)
        return

    lines = text.split("\n")
    chunks = []
    current = ""
    for line in lines:
        candidate = line if not current else current + "\n" + line
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        # Safety for a single exceptionally long line.
        while len(line) > chunk_size:
            chunks.append(line[:chunk_size])
            line = line[chunk_size:]
        current = line
    if current:
        chunks.append(current)

    for i, chunk in enumerate(chunks):
        await update.message.reply_text(
            chunk,
            reply_markup=reply_markup if i == len(chunks) - 1 else None
        )

def emoji_by_percent(p: float) -> str:
    # User rule: green only above 100%; 90\u2013100% inclusive is yellow; below 90% is red.
    if p > 100:
        return "\U0001f7e2"
    if p >= 90:
        return "\U0001f7e1"
    return "\U0001f534"

def locker_has_value(v: str) -> bool:
    """True only when a real locker number/name is stored."""
    v = normalize_text(v)
    if not v:
        return False
    return safe_lower(v) not in {
        "-", "\u2014", "\u2013", "0", "0.0", "\u043d\u0435\u043c\u0430", "\u043d\u0435\u043c\u0430\u0454", "\u043d\u0435\u0442", "\u043d\u0456",
        "no", "none", "null", "false", "brak", "n/a", "na"
    }

def knife_has(v: str) -> bool:
    return normalize_text(v) in {"1", "2", "yes", "\u0442\u0430\u043a", "\u0454"}

def parse_sap_name_line(line: str):
    line = normalize_text(line)
    if not line:
        return None
    m = re.match(r"^(\d{6,12})\s*[-\u2013\u2014]\s*(.+)$", line)
    if m:
        return m.group(1), normalize_text(m.group(2)).upper()
    m = re.match(r"^(.+?)\s+(\d{6,12})$", line)
    if m:
        return m.group(2), normalize_text(m.group(1)).upper()
    return None

def parse_sap_percent_line(line: str):
    line = normalize_text(line)
    if not line:
        return None
    m = re.match(r"^(\d{6,12})\s*[-\u2013\u2014\s]\s*([0-9]+(?:[,.][0-9]+)?)\s*%?$", line)
    if not m:
        return None
    return m.group(1), str(safe_float(m.group(2)))


def _normalize_ocr_text_for_numbers(text: str) -> str:
    """
    OCR often returns commas/dots/spaces inconsistently and may read columns separately.
    Keep useful numeric tokens while preserving order.
    """
    t = text or ""
    replacements = {
        "\uff05": "%", "\ufe6a": "%", "\uff0c": ",", "\uff0e": ".", "\u2013": "-", "\u2014": "-",
        "O": "0", "o": "0",
    }
    for a, b in replacements.items():
        t = t.replace(a, b)

    t = re.sub(r"(\d{2,3})\s*[,\.]\s*(\d{1,2})\s*%", r"\1,\2%", t)
    t = re.sub(r"(\d{2,3})\s*[,\.]\s*(\d{1,2})", r"\1,\2", t)
    return t

def _extract_numeric_tokens_with_positions(text: str) -> list:
    """
    Ordered OCR tokens:
    - SAP: 8-12 digit numbers
    - PERCENT: 2-3 digits + comma/dot + decimals
    Filters hours like 8,50 / 10,17 by accepting only 50..250.
    """
    t = _normalize_ocr_text_for_numbers(text)
    token_re = re.compile(
        r"(?P<sap>\b\d{8,12}\b)|(?P<pct>\b\d{2,3}[,.]\d{1,2}\s*%?)",
        flags=re.IGNORECASE
    )
    tokens = []
    for m in token_re.finditer(t):
        raw = normalize_text(m.group(0))
        if m.group("sap"):
            tokens.append({"type": "sap", "value": raw, "pos": m.start(), "raw": raw})
        elif m.group("pct"):
            val = safe_float(raw)
            if val is None:
                continue
            if 50 <= val <= 250:
                tokens.append({"type": "pct", "value": str(val), "pos": m.start(), "raw": raw})
    return tokens

def parse_sap_percent_from_text(text: str) -> list:
    """
    Strong parser for pasted text or OCR text.

    Supports:
    51009998 - 156,44
    51009998 156,44 10,17 1
    156,44% 51009998
    OCR columns where SAP and % are separated: finds nearest % before/after SAP.
    """
    results = []
    seen_sap = set()

    # 1) Clean line-by-line parsing.
    for raw in (text or "").splitlines():
        line = normalize_text(raw)
        if not line:
            continue

        direct = parse_sap_percent_line(line)
        if direct:
            sap, percent = direct
            if sap not in seen_sap:
                results.append({"sap": sap, "percent": percent, "raw": line})
                seen_sap.add(sap)
            continue

        # SAP before percent on same line.
        m = re.search(r"\b(\d{8,12})\b.{0,60}?(\d{2,3}[,.]\d{1,2})\s*%?", line)
        if m:
            sap = m.group(1)
            pct = str(safe_float(m.group(2)))
            val = safe_float(pct)
            if sap not in seen_sap and val is not None and 50 <= val <= 250:
                results.append({"sap": sap, "percent": pct, "raw": line})
                seen_sap.add(sap)
            continue

        # Percent before SAP on same line.
        m = re.search(r"(\d{2,3}[,.]\d{1,2})\s*%?.{0,60}?\b(\d{8,12})\b", line)
        if m:
            sap = m.group(2)
            pct = str(safe_float(m.group(1)))
            val = safe_float(pct)
            if sap not in seen_sap and val is not None and 50 <= val <= 250:
                results.append({"sap": sap, "percent": pct, "raw": line})
                seen_sap.add(sap)
            continue

    # 2) OCR fallback: token stream, pair SAP with nearest % before/after.
    tokens = _extract_numeric_tokens_with_positions(text)
    sap_tokens = [t for t in tokens if t["type"] == "sap"]
    pct_tokens = [t for t in tokens if t["type"] == "pct"]

    for sap_t in sap_tokens:
        sap = sap_t["value"]
        if sap in seen_sap:
            continue

        before = [p for p in pct_tokens if p["pos"] < sap_t["pos"]]
        after = [p for p in pct_tokens if p["pos"] > sap_t["pos"]]

        candidates = []
        if before:
            p_before = min(before, key=lambda x: sap_t["pos"] - x["pos"])
            candidates.append((sap_t["pos"] - p_before["pos"], p_before, "before"))
        if after:
            p_after = min(after, key=lambda x: x["pos"] - sap_t["pos"])
            candidates.append((p_after["pos"] - sap_t["pos"], p_after, "after"))

        if not candidates:
            continue

        candidates.sort(key=lambda x: x[0])
        pct = candidates[0][1]["value"]
        val = safe_float(pct)

        if val is not None and 50 <= val <= 250:
            results.append({
                "sap": sap,
                "percent": pct,
                "raw": f"near-token: {sap} -> {fmt_percent(pct)}%"
            })
            seen_sap.add(sap)

    return results

def import_percent_rows_by_date(date_str: str, parsed_rows: list) -> dict:
    """
    Date-based import: find SAP in day/night shifts for this date and write percent to correct shift.
    If SAP exists in both day and night, mark ambiguous and do not write.
    If SAP is not in any shift for this date, mark missing and do not write.
    """
    employees = read_employees(force=True)
    emp_by_sap, _ = build_employee_lookup(employees)

    shifts = read_shifts(force=True)
    shift_matches_by_sap = {}
    for s in shifts:
        if s["date"] != date_str or not s.get("sap"):
            continue
        shift_matches_by_sap.setdefault(s["sap"], []).append(s)

    old_perf = read_perf(force=True)
    to_write = []
    missing = []
    ambiguous = []
    unknown_sap = []
    imported = []

    for item in parsed_rows:
        sap = item["sap"]
        percent = item["percent"]
        emp = emp_by_sap.get(sap)
        matches = shift_matches_by_sap.get(sap, [])

        if not emp:
            unknown_sap.append(sap)
            continue

        # Deduplicate same shift_type if somehow duplicated in same date.
        unique = {}
        for m in matches:
            unique[(m["shift_type"], m["hala"], m["group"])] = m
        matches = list(unique.values())

        shift_types = sorted(set(m["shift_type"] for m in matches))
        if len(shift_types) == 0:
            missing.append(f"{sap} \u2014 {emp['surname']} \u2014 {fmt_percent(percent)}%")
            continue

        if len(shift_types) > 1:
            ambiguous.append(f"{sap} \u2014 {emp['surname']} \u2014 \u0454 day \u0456 night")
            continue

        m = matches[0]
        row = ensure_perf_columns({
            "date": date_str,
            "shift_type": m["shift_type"],
            "hala": m["hala"],
            "group": m["group"],
            "sap": sap,
            "surname": emp["surname"],
            "percent": percent,
        })
        to_write.append(row)
        imported.append(row)

    # Replace only rows for same date+shift+sap being imported.
    keys = {(r["date"], r["shift_type"], r["sap"]) for r in to_write}
    kept = [r for r in old_perf if (r["date"], r["shift_type"], r["sap"]) not in keys]
    if to_write:
        write_perf(kept + to_write)

    return {
        "imported": imported,
        "missing": missing,
        "ambiguous": ambiguous,
        "unknown_sap": unknown_sap,
        "parsed_count": len(parsed_rows),
        "written_count": len(to_write),
    }

def format_import_by_date_report(date_str: str, result: dict) -> str:
    imported = result["imported"]
    msg = [
        f"\u2705 \u0406\u043c\u043f\u043e\u0440\u0442 \u0437\u0430 \u0434\u0430\u0442\u0443 {date_str}",
        f"\u0420\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u043d\u043e \u0440\u044f\u0434\u043a\u0456\u0432: {result['parsed_count']}",
        f"\u0417\u0430\u043f\u0438\u0441\u0430\u043d\u043e: {result['written_count']}",
    ]

    if imported:
        msg.append("\n\U0001f4cc \u0417\u0430\u043f\u0438\u0441\u0430\u043d\u043e:")
        for r in imported[:30]:
            msg.append(f"{r['sap']} \u2014 {r['surname']} \u2014 {shift_type_label(r['shift_type'])} \u2014 {fmt_percent(r['percent'])}%")
        if len(imported) > 30:
            msg.append(f"... \u0449\u0435 {len(imported)-30}")

    if result["missing"]:
        msg.append("\n\u26a0\ufe0f SAP \u0454 \u0432 \u0431\u0430\u0437\u0456, \u0430\u043b\u0435 \u043d\u0435 \u0434\u043e\u0434\u0430\u043d\u0438\u0439 \u0443 day/night \u043d\u0430 \u0446\u044e \u0434\u0430\u0442\u0443:")
        msg.extend(result["missing"][:25])
        if len(result["missing"]) > 25:
            msg.append(f"... \u0449\u0435 {len(result['missing'])-25}")

    if result["ambiguous"]:
        msg.append("\n\u26a0\ufe0f SAP \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u0438\u0439 \u0456 \u0432 day, \u0456 \u0432 night \u2014 \u0442\u0440\u0435\u0431\u0430 \u0443\u0442\u043e\u0447\u043d\u0438\u0442\u0438 \u0432\u0440\u0443\u0447\u043d\u0443:")
        msg.extend(result["ambiguous"][:25])

    if result["unknown_sap"]:
        msg.append("\n\u274c SAP \u043d\u0435\u043c\u0430\u0454 \u0432 \u0431\u0430\u0437\u0456 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432:")
        msg.extend(result["unknown_sap"][:25])

    return "\n".join(msg)


def build_import_preview_by_date(date_str: str, parsed_rows: list) -> dict:
    """
    Build preview only. Does not write performance.csv.
    """
    employees = read_employees(force=True)
    emp_by_sap, _ = build_employee_lookup(employees)

    shifts = read_shifts(force=True)
    shift_matches_by_sap = {}
    for s in shifts:
        if s["date"] != date_str or not s.get("sap"):
            continue
        shift_matches_by_sap.setdefault(s["sap"], []).append(s)

    preview = []
    missing = []
    ambiguous = []
    unknown_sap = []

    for item in parsed_rows:
        sap = item["sap"]
        percent = item["percent"]
        emp = emp_by_sap.get(sap)
        matches = shift_matches_by_sap.get(sap, [])

        if not emp:
            unknown_sap.append(sap)
            continue

        unique = {}
        for m in matches:
            unique[(m["shift_type"], m["hala"], m["group"])] = m
        matches = list(unique.values())

        shift_types = sorted(set(m["shift_type"] for m in matches))
        if len(shift_types) == 0:
            missing.append(f"{sap} \u2014 {emp['surname']} \u2014 {fmt_percent(percent)}%")
            continue

        if len(shift_types) > 1:
            ambiguous.append(f"{sap} \u2014 {emp['surname']} \u2014 \u0454 day \u0456 night")
            continue

        m = matches[0]
        preview.append(ensure_perf_columns({
            "date": date_str,
            "shift_type": m["shift_type"],
            "hala": m["hala"],
            "group": m["group"],
            "sap": sap,
            "surname": emp["surname"],
            "percent": percent,
        }))

    return {
        "date": date_str,
        "parsed_count": len(parsed_rows),
        "preview": preview,
        "missing": missing,
        "ambiguous": ambiguous,
        "unknown_sap": unknown_sap,
    }

def format_import_preview_report(result: dict) -> str:
    preview = result["preview"]
    date_str = result["date"]

    msg = [
        f"\U0001f9ea \u041f\u043e\u043f\u0435\u0440\u0435\u0434\u043d\u0456\u0439 \u043f\u0435\u0440\u0435\u0433\u043b\u044f\u0434 OCR \u0437\u0430 {date_str}",
        f"\u0420\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u043d\u043e \u0440\u044f\u0434\u043a\u0456\u0432: {result['parsed_count']}",
        f"\u0413\u043e\u0442\u043e\u0432\u043e \u0434\u043e \u0437\u0430\u043f\u0438\u0441\u0443: {len(preview)}",
    ]

    if preview:
        msg.append("\\n\U0001f4cc \u0411\u0443\u0434\u0435 \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u043e:")
        for r in preview[:35]:
            msg.append(f"{r['sap']} \u2014 {r['surname']} \u2014 {shift_type_label(r['shift_type'])} \u2014 {fmt_percent(r['percent'])}%")
        if len(preview) > 35:
            msg.append(f"... \u0449\u0435 {len(preview)-35}")

    if result["missing"]:
        msg.append("\\n\u26a0\ufe0f SAP \u0454 \u0432 \u0431\u0430\u0437\u0456, \u0430\u043b\u0435 \u043d\u0435 \u0434\u043e\u0434\u0430\u043d\u0438\u0439 \u0443 day/night \u043d\u0430 \u0446\u044e \u0434\u0430\u0442\u0443:")
        msg.extend(result["missing"][:20])

    if result["ambiguous"]:
        msg.append("\\n\u26a0\ufe0f SAP \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u0438\u0439 \u0456 \u0432 day, \u0456 \u0432 night \u2014 \u043d\u0435 \u0431\u0443\u0434\u0435 \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u043e:")
        msg.extend(result["ambiguous"][:20])

    if result["unknown_sap"]:
        msg.append("\\n\u274c SAP \u043d\u0435\u043c\u0430\u0454 \u0432 \u0431\u0430\u0437\u0456:")
        msg.extend(result["unknown_sap"][:20])

    msg.append("\\n\u042f\u043a\u0449\u043e \u0432\u0441\u0435 \u043f\u0440\u0430\u0432\u0438\u043b\u044c\u043d\u043e \u2014 \u043d\u0430\u0442\u0438\u0441\u043d\u0438 \u2705 \u0417\u0431\u0435\u0440\u0435\u0433\u0442\u0438 OCR.")
    msg.append("\u042f\u043a\u0449\u043e \u0454 \u043f\u043e\u043c\u0438\u043b\u043a\u0438 \u2014 \u043d\u0430\u0442\u0438\u0441\u043d\u0438 \u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438 OCR.")

    return "\\n".join(msg)

def save_import_preview_rows(rows: list):
    old_perf = read_perf(force=True)
    keys = {(r["date"], r["shift_type"], r["sap"]) for r in rows}
    kept = [r for r in old_perf if (r["date"], r["shift_type"], r["sap"]) not in keys]
    write_perf(kept + [ensure_perf_columns(r) for r in rows])
    return len(rows)

def clear_percent_for_date(date_str: str) -> int:
    old = read_perf(force=True)
    kept = [r for r in old if r.get("date") != date_str]
    removed = len(old) - len(kept)
    write_perf(kept)
    return removed

def ocr_space_image_bytes(image_bytes: bytes, filename: str = "photo.jpg") -> str:
    if not OCR_SPACE_API_KEY:
        raise RuntimeError("OCR_SPACE_API_KEY is missing")

    resp = requests.post(
        "https://api.ocr.space/parse/image",
        files={"file": (filename, image_bytes)},
        data={
            "apikey": OCR_SPACE_API_KEY,
            "language": "eng",
            "isOverlayRequired": "false",
            "OCREngine": "2",
            "scale": "true",
            "detectOrientation": "true",
            "isTable": "true",
        },
        timeout=60,
    )
    data = resp.json()
    if data.get("IsErroredOnProcessing"):
        raise RuntimeError(str(data.get("ErrorMessage") or data.get("ErrorDetails") or "OCR error"))
    texts = []
    for pr in data.get("ParsedResults", []) or []:
        if pr.get("ParsedText"):
            texts.append(pr["ParsedText"])
    return "\n".join(texts).strip()

# ==============================
# CSV COLUMNS
# ==============================

EMPLOYEE_FIELDS = ["sap", "surname", "locker", "knife", "shoe_size", "shoe_type", "address", "status"]
SHIFT_FIELDS = ["date", "shift_type", "hala", "group", "sap", "surname"]
PERF_FIELDS = ["date", "shift_type", "hala", "group", "sap", "surname", "percent"]
SUMMARY_FIELDS = ["date", "shift_type", "total_percent", "agency_percent"]
WEEKLY_FIELDS = ["weekday", "sap", "surname", "default_shift"]

def ensure_employee_columns(r: dict) -> dict:
    sap = normalize_text(r.get("sap", "") or r.get("SAP", ""))
    return {
        "sap": sap,
        "surname": normalize_text(r.get("surname", "") or r.get("name", "")).upper(),
        "locker": normalize_text(r.get("locker", "")),
        "knife": normalize_text(r.get("knife", "")),
        "shoe_size": normalize_text(r.get("shoe_size", "")),
        "shoe_type": normalize_text(r.get("shoe_type", "")) or "unknown",
        "address": normalize_text(r.get("address", "") or r.get("Address", "")),
        "status": normalize_text(r.get("status", "")) or "active",
    }

def ensure_shift_columns(r: dict) -> dict:
    return {
        "date": normalize_text(r.get("date", "")),
        "shift_type": normalize_shift_type(r.get("shift_type", "")) or normalize_text(r.get("shift_type", "")),
        "hala": normalize_text(r.get("hala", "")),
        "group": normalize_text(r.get("group", "")),
        "sap": normalize_text(r.get("sap", "")),
        "surname": normalize_text(r.get("surname", "")).upper(),
    }

def ensure_perf_columns(r: dict) -> dict:
    return {
        "date": normalize_text(r.get("date", "")),
        "shift_type": normalize_shift_type(r.get("shift_type", "")) or normalize_text(r.get("shift_type", "")),
        "hala": normalize_text(r.get("hala", "")),
        "group": normalize_text(r.get("group", "")),
        "sap": normalize_text(r.get("sap", "")),
        "surname": normalize_text(r.get("surname", "")).upper(),
        "percent": normalize_text(r.get("percent", "")),
    }

def ensure_summary_columns(r: dict) -> dict:
    return {
        "date": normalize_text(r.get("date", "")),
        "shift_type": normalize_shift_type(r.get("shift_type", "")) or normalize_text(r.get("shift_type", "")),
        "total_percent": normalize_text(r.get("total_percent", "")),
        "agency_percent": normalize_text(r.get("agency_percent", "")),
    }


def ensure_weekly_columns(r: dict) -> dict:
    return {
        "weekday": normalize_text(r.get("weekday", "")),
        "sap": normalize_text(r.get("sap", "")),
        "surname": normalize_text(r.get("surname", "")).upper(),
        "default_shift": normalize_shift_type(r.get("default_shift", "")) or "none",
    }

# ==============================
# DB
# ==============================

def ensure_file(path, fields):
    if os.path.exists(path):
        return
    with WRITE_LOCK:
        if not os.path.exists(path):
            atomic_write_csv(path, fields, [])

def ensure_all_files():
    ensure_file(EMPLOYEES_DB_PATH, EMPLOYEE_FIELDS)
    ensure_file(SHIFTS_DB_PATH, SHIFT_FIELDS)
    ensure_file(PERF_DB_PATH, PERF_FIELDS)
    ensure_file(SHIFT_SUMMARY_DB_PATH, SUMMARY_FIELDS)
    ensure_file(WEEKLY_SHIFT_DB_PATH, WEEKLY_FIELDS)


def _csv_has_rows(path: str) -> bool:
    try:
        if not os.path.exists(path):
            return False
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            return any(True for _ in reader)
    except Exception:
        return False

def copy_legacy_root_files_to_data_if_needed():
    """
    One-time safety migration:
    if files existed before persistent disk in the app root, copy them to /data
    only when the /data version is missing or empty.
    """
    legacy_pairs = [
        ("employees.csv", EMPLOYEES_DB_PATH),
        ("local_data.csv", OLD_LOCAL_DB_PATH),
        ("shifts.csv", SHIFTS_DB_PATH),
        ("performance.csv", PERF_DB_PATH),
        ("shift_summary.csv", SHIFT_SUMMARY_DB_PATH),
        ("weekly_shifts.csv", WEEKLY_SHIFT_DB_PATH),
    ]

    for legacy_name, target_path in legacy_pairs:
        if os.path.abspath(legacy_name) == os.path.abspath(target_path):
            continue
        if not os.path.exists(legacy_name):
            continue
        if _csv_has_rows(target_path):
            continue
        try:
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with open(legacy_name, "rb") as src, open(target_path, "wb") as dst:
                dst.write(src.read())
            print(f"Copied legacy {legacy_name} -> {target_path}")
        except Exception as e:
            print(f"Legacy copy warning for {legacy_name}: {e}")

def read_csv_cached(path, fields, cache, normalizer, force=False):
    ensure_file(path, fields)
    mtime = _file_mtime(path)
    if not force and cache["mtime"] is not None and cache["mtime"] == mtime:
        return cache["rows"]
    rows = []
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(normalizer(r))
    cache["rows"] = rows
    cache["mtime"] = mtime
    return rows

def write_csv_db(path, fields, rows, cache, normalizer):
    with WRITE_LOCK:
        norm = [normalizer(r) for r in rows]
        atomic_write_csv(path, fields, norm)
        cache["rows"] = norm
        cache["mtime"] = _file_mtime(path)

def read_employees(force=False):
    return read_csv_cached(EMPLOYEES_DB_PATH, EMPLOYEE_FIELDS, _employee_cache, ensure_employee_columns, force)

def write_employees(rows):
    write_csv_db(EMPLOYEES_DB_PATH, EMPLOYEE_FIELDS, rows, _employee_cache, ensure_employee_columns)

def read_shifts(force=False):
    return read_csv_cached(SHIFTS_DB_PATH, SHIFT_FIELDS, _shift_cache, ensure_shift_columns, force)

def write_shifts(rows):
    write_csv_db(SHIFTS_DB_PATH, SHIFT_FIELDS, rows, _shift_cache, ensure_shift_columns)

def read_perf(force=False):
    return read_csv_cached(PERF_DB_PATH, PERF_FIELDS, _perf_cache, ensure_perf_columns, force)

def write_perf(rows):
    write_csv_db(PERF_DB_PATH, PERF_FIELDS, rows, _perf_cache, ensure_perf_columns)

def read_summary(force=False):
    return read_csv_cached(SHIFT_SUMMARY_DB_PATH, SUMMARY_FIELDS, _summary_cache, ensure_summary_columns, force)

def write_summary(rows):
    write_csv_db(SHIFT_SUMMARY_DB_PATH, SUMMARY_FIELDS, rows, _summary_cache, ensure_summary_columns)

def read_weekly(force=False):
    return read_csv_cached(WEEKLY_SHIFT_DB_PATH, WEEKLY_FIELDS, _weekly_cache, ensure_weekly_columns, force)

def write_weekly(rows):
    write_csv_db(WEEKLY_SHIFT_DB_PATH, WEEKLY_FIELDS, rows, _weekly_cache, ensure_weekly_columns)

def employee_by_sap(rows, sap: str):
    sap = normalize_text(sap)
    for r in rows:
        if r["sap"] == sap:
            return r
    return None

def find_employees(rows, q: str):
    q_raw = normalize_text(q)
    q = safe_lower(q_raw)
    if not q:
        return []
    # Exact SAP first
    exact_sap = [r for r in rows if r.get("sap") and r["sap"] == q_raw]
    if exact_sap:
        return exact_sap
    # Exact name next, important for workers without SAP
    exact_name = [r for r in rows if safe_lower(r.get("surname", "")) == q]
    if exact_name:
        return exact_name
    return [r for r in rows if q in safe_lower(r.get("sap", "")) or q in safe_lower(r.get("surname", ""))]


def parse_worker_line_to_employee(line: str, employees: list):
    """
    Accept SAP, SAP - NAME, or surname/name.
    Returns (employee_or_none, error_reason).
    """
    line = normalize_text(line)
    if not line:
        return None, "empty"

    emp_by_sap, emp_by_name = build_employee_lookup(employees)

    parsed = parse_sap_name_line(line)
    if parsed:
        sap = parsed[0]
        emp = emp_by_sap.get(sap)
        return (emp, None) if emp else (None, "not_found")

    if re.fullmatch(r"\d{6,12}", line):
        emp = emp_by_sap.get(line)
        return (emp, None) if emp else (None, "not_found")

    key = canonical_name_key(line.upper())
    emp = emp_by_name.get(key)
    if emp:
        return emp, None

    candidates = [e for e in employees if key and key in canonical_name_key(e.get("surname", ""))]
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        return None, "ambiguous"

    return None, "not_found"

def parse_number_selection(text: str, max_n: int) -> list:
    """
    Parse '1,2,5-9' into zero-based indexes.
    """
    t = normalize_text(text).replace(" ", "")
    if not t:
        return []

    selected = set()
    parts = re.split(r"[,;]+", t)

    for part in parts:
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            if not a.isdigit() or not b.isdigit():
                continue
            start, end = int(a), int(b)
            if start > end:
                start, end = end, start
            for n in range(start, end + 1):
                if 1 <= n <= max_n:
                    selected.add(n - 1)
        else:
            if part.isdigit():
                n = int(part)
                if 1 <= n <= max_n:
                    selected.add(n - 1)

    return sorted(selected)

def get_active_shift_or_none(context):
    return st(context).get("active_shift")

def shift_rows_for_active(active: dict, force=True):
    if not active:
        return []
    return [
        r for r in read_shifts(force)
        if r["date"] == active["date"] and safe_lower(r["shift_type"]) == safe_lower(active["shift_type"])
    ]

def format_shift_workers_numbered(active: dict) -> str:
    rows = shift_rows_for_active(active, force=True)
    if not rows:
        return "\u0423 \u0446\u0456\u0439 \u0437\u043c\u0456\u043d\u0456 \u0449\u0435 \u043d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432."

    rows = sorted(rows, key=lambda r: safe_lower(r.get("surname", "")))
    lines = [f"\U0001f477 \u0421\u043f\u0438\u0441\u043e\u043a \u0437\u043c\u0456\u043d\u0438 {active['date']} ({shift_type_label(active['shift_type'])})\n"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"{i}. {r['sap']} \u2014 {r['surname']}")
    return "\n".join(lines)


def sorted_active_employees_for_roster() -> list:
    rows = [e for e in read_employees(force=True) if e.get("sap") and e.get("surname") and safe_lower(e.get("status", "active")) == "active"]
    return sorted(rows, key=lambda e: safe_lower(e["surname"]))

def format_all_employees_numbered_for_roster(date_str: str) -> str:
    employees = sorted_active_employees_for_roster()
    if not employees:
        return "\u0423 \u0431\u0430\u0437\u0456 \u043d\u0435\u043c\u0430\u0454 \u0430\u043a\u0442\u0438\u0432\u043d\u0438\u0445 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0456\u0437 SAP."

    lines = [f"\U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night \u0437\u0430 {date_str}\n", "\u0412\u0438\u0431\u0438\u0440\u0430\u0439 \u043d\u043e\u043c\u0435\u0440\u0438 \u0437\u0456 \u0441\u043f\u0438\u0441\u043a\u0443:", ""]
    for i, e in enumerate(employees, start=1):
        lines.append(f"{i}. {e['sap']} \u2014 {e['surname']}")
    lines.append("\n\u0424\u043e\u0440\u043c\u0430\u0442: 1,2,5-9")
    return "\n".join(lines)

def set_shift_members_for_date(date_str: str, shift_type: str, selected_indexes: list) -> dict:
    """
    Creates/updates day/night shift membership from selected employee indexes.
    Employees are unique for the date: selected day workers are removed from night and vice versa.
    Existing HALA/group is preserved if the worker already existed in that exact shift.
    """
    employees = sorted_active_employees_for_roster()
    selected_saps = set()
    selected_map = {}

    for idx in selected_indexes:
        if 0 <= idx < len(employees):
            e = employees[idx]
            selected_saps.add(e["sap"])
            selected_map[e["sap"]] = e

    opposite = "night" if shift_type == "day" else "day"
    all_rows = read_shifts(force=True)

    # Preserve existing group info for selected workers already in this shift.
    existing_group = {}
    for r in all_rows:
        if r["date"] == date_str and r["shift_type"] == shift_type and r.get("sap") in selected_saps:
            existing_group[r["sap"]] = (r.get("hala", ""), r.get("group", ""))

    # Remove:
    # 1) all rows of this shift for the date \u2014 then recreate selected cleanly
    # 2) selected workers from the opposite shift \u2014 no double day/night assignment
    kept = []
    removed_from_same = 0
    removed_from_opposite = 0

    for r in all_rows:
        if r["date"] == date_str and r["shift_type"] == shift_type:
            removed_from_same += 1
            continue
        if r["date"] == date_str and r["shift_type"] == opposite and r.get("sap") in selected_saps:
            removed_from_opposite += 1
            continue
        kept.append(r)

    new_rows = []
    for sap in sorted(selected_saps, key=lambda s: safe_lower(selected_map[s]["surname"])):
        emp = selected_map[sap]
        hala, group = existing_group.get(sap, ("", ""))
        new_rows.append(ensure_shift_columns({
            "date": date_str,
            "shift_type": shift_type,
            "hala": hala,
            "group": group,
            "sap": sap,
            "surname": emp["surname"],
        }))

    write_shifts(kept + new_rows)
    return {
        "selected": len(new_rows),
        "removed_from_same": removed_from_same,
        "removed_from_opposite": removed_from_opposite,
    }

def count_shift_members(date_str: str, shift_type: str) -> int:
    return len([r for r in read_shifts(force=True) if r["date"] == date_str and r["shift_type"] == shift_type])

def format_groups_overview(active: dict) -> str:
    rows = shift_rows_for_active(active, force=True)
    if not rows:
        return "\u0423 \u0446\u0456\u0439 \u0437\u043c\u0456\u043d\u0456 \u0449\u0435 \u043d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432."

    groups = {}
    for r in rows:
        key = (r.get("hala", ""), r.get("group", ""))
        groups.setdefault(key, []).append(r)

    ordered_keys = sorted(groups.keys(), key=lambda k: (
        0 if not k[0] and not k[1] else 1,
        safe_lower(k[0]),
        safe_lower(k[1])
    ))

    out = [f"\U0001f4e6 \u0413\u0440\u0443\u043f\u0438 \u0437\u043c\u0456\u043d\u0438 {active['date']} ({shift_type_label(active['shift_type'])})"]
    total = 0
    for hala, group in ordered_keys:
        members = sorted(groups[(hala, group)], key=lambda r: safe_lower(r["surname"]))
        total += len(members)
        title = f"{hala}/{group}".strip("/") if hala or group else "\u2b1c \u0411\u0435\u0437 \u0433\u0440\u0443\u043f\u0438"
        out.append(f"\n{title} ({len(members)})")
        for r in members:
            out.append(f"\u2022 {r['sap']} \u2014 {r['surname']}")
    out.append(f"\n\u0412\u0441\u044c\u043e\u0433\u043e: {total}")
    return "\n".join(out)

def add_workers_to_shift_unassigned(active: dict, lines: list, employees: list, hala: str = "") -> dict:
    all_rows = read_shifts(force=True)
    existing_saps = {
        r["sap"] for r in all_rows
        if r["date"] == active["date"] and r["shift_type"] == active["shift_type"] and r.get("sap")
    }

    added = 0
    already = []
    missing = []
    ambiguous = []

    for line in lines:
        emp, err = parse_worker_line_to_employee(line, employees)
        if not emp:
            if err == "ambiguous":
                ambiguous.append(line)
            else:
                missing.append(line)
            continue

        sap = emp["sap"]
        if sap in existing_saps:
            already.append(f"{sap} \u2014 {emp['surname']}")
            continue

        all_rows.append(ensure_shift_columns({
            "date": active["date"],
            "shift_type": active["shift_type"],
            "hala": "",
            "group": "",
            "sap": sap,
            "surname": emp["surname"],
        }))
        existing_saps.add(sap)
        added += 1

    write_shifts(all_rows)
    return {"added": added, "already": already, "missing": missing, "ambiguous": ambiguous}

def move_selected_workers_to_group(active: dict, selected_indexes: list, hala: str, group: str) -> int:
    all_rows = read_shifts(force=True)

    shift_indexes = []
    for idx, r in enumerate(all_rows):
        if r["date"] == active["date"] and r["shift_type"] == active["shift_type"]:
            shift_indexes.append(idx)

    # Same sorting as display.
    display_rows = [(i, all_rows[i]) for i in shift_indexes]
    display_rows.sort(key=lambda pair: (
        0 if not pair[1].get("hala") and not pair[1].get("group") else 1,
        safe_lower(pair[1].get("hala", "")),
        safe_lower(pair[1].get("group", "")),
        safe_lower(pair[1].get("surname", "")),
    ))

    moved = 0
    for sel in selected_indexes:
        if sel < 0 or sel >= len(display_rows):
            continue
        original_idx = display_rows[sel][0]
        all_rows[original_idx]["hala"] = hala
        all_rows[original_idx]["group"] = group
        moved += 1

    write_shifts(all_rows)
    return moved

def upsert_employee(rows, emp):
    emp = ensure_employee_columns(emp)
    out = []
    found = False

    old_surname_key = canonical_name_key(emp.get("_old_surname", "") or emp.get("surname", ""))

    for r in rows:
        same_by_sap = bool(r.get("sap") and emp.get("sap") and r["sap"] == emp["sap"])
        same_no_sap_by_old_name = bool((not r.get("sap")) and old_surname_key and canonical_name_key(r.get("surname", "")) == old_surname_key)

        if same_by_sap or same_no_sap_by_old_name:
            merged = r.copy()
            for k, v in emp.items():
                if k.startswith("_"):
                    continue
                if v != "":
                    merged[k] = v
            out.append(ensure_employee_columns(merged))
            found = True
        else:
            out.append(r)

    if not found:
        clean = {k: v for k, v in emp.items() if not k.startswith("_")}
        out.append(ensure_employee_columns(clean))
    return out

# ==============================
# SEED / MIGRATION
# ==============================

def seed_sap_rows():
    rows = []
    for line in SEED_SAP_LIST.splitlines():
        parsed = parse_sap_name_line(line)
        if parsed:
            sap, name = parsed
            rows.append(ensure_employee_columns({"sap": sap, "surname": name}))
    return rows


def canonical_name_key(name: str) -> str:
    n = safe_lower(name)
    n = n.replace("kononovich sniezhana", "kononovych snizhana")
    n = n.replace("kononovych sniezhana", "kononovych snizhana")
    n = n.replace("honcharyk tatsiana", "hancharyk tatsiana")
    n = n.replace("yurashkevyvh yurii", "yurashkevych yurii")
    n = n.replace("tomashewych stanislav", "tomashevych stanislav")
    return n

def build_employee_lookup(rows=None):
    rows = rows or read_employees(force=True)
    by_sap = {}
    by_name = {}
    for e in rows:
        if e.get("sap"):
            by_sap[e["sap"]] = e
        if e.get("surname"):
            by_name[canonical_name_key(e["surname"])] = e
    return by_sap, by_name

def migrate_rows_surname_to_sap() -> tuple:
    """Fill missing SAP in old shifts/performance by matching surname to employees."""
    employees = read_employees(force=True)
    _, by_name = build_employee_lookup(employees)

    shifts = read_shifts(force=True)
    shift_changed = 0
    new_shifts = []
    for r in shifts:
        rr = ensure_shift_columns(r)
        if not rr["sap"] and rr["surname"]:
            emp = by_name.get(canonical_name_key(rr["surname"]))
            if emp and emp.get("sap"):
                rr["sap"] = emp["sap"]
                rr["surname"] = emp["surname"]
                shift_changed += 1
        new_shifts.append(rr)
    if shift_changed:
        write_shifts(new_shifts)

    perf = read_perf(force=True)
    perf_changed = 0
    new_perf = []
    for r in perf:
        rr = ensure_perf_columns(r)
        if not rr["sap"] and rr["surname"]:
            emp = by_name.get(canonical_name_key(rr["surname"]))
            if emp and emp.get("sap"):
                rr["sap"] = emp["sap"]
                rr["surname"] = emp["surname"]
                perf_changed += 1
        new_perf.append(rr)
    if perf_changed:
        write_perf(new_perf)

    return shift_changed, perf_changed

def format_no_sap(rows):
    items = [r["surname"] for r in rows if r.get("surname") and not r.get("sap")]
    items = sorted(items, key=safe_lower)
    return "\u26a0\ufe0f \u0411\u0435\u0437 SAP:\n\n" + ("\n".join(items) if items else "\u0423\u0441\u0456 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0438 \u043c\u0430\u044e\u0442\u044c SAP \u2705")

def merge_seed_sap():
    rows = read_employees(force=True)
    for emp in seed_sap_rows():
        rows = upsert_employee(rows, emp)
    write_employees(rows)
    return len(rows)

def migrate_old_local_if_needed():
    """Create/fill employees.csv from old local_data.csv if employees.csv is missing or empty."""
    employees_exists = os.path.exists(EMPLOYEES_DB_PATH)
    employees_empty = True
    if employees_exists:
        try:
            with open(EMPLOYEES_DB_PATH, "r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                employees_empty = not any(True for _ in reader)
        except Exception:
            employees_empty = True

    if employees_exists and not employees_empty:
        return

    if not os.path.exists(OLD_LOCAL_DB_PATH):
        ensure_file(EMPLOYEES_DB_PATH, EMPLOYEE_FIELDS)
        return

    old_rows = []
    with open(OLD_LOCAL_DB_PATH, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            old_rows.append(ensure_employee_columns({
                "surname": r.get("surname", ""),
                "locker": r.get("locker", ""),
                "knife": r.get("knife", ""),
                "address": r.get("Address", ""),
            }))

    seed = seed_sap_rows()
    by_name = {safe_lower(e["surname"]): e for e in seed}
    migrated = []

    for old in old_rows:
        s = safe_lower(old["surname"])
        if s in by_name:
            emp = by_name[s].copy()
            emp["locker"] = old["locker"]
            emp["knife"] = old["knife"]
            emp["address"] = old["address"]
            migrated.append(ensure_employee_columns(emp))
        else:
            migrated.append(ensure_employee_columns(old))

    # If old local_data.csv exists but has no usable rows, seed SAP names anyway.
    if not migrated:
        migrated = seed_sap_rows()

    write_employees(migrated)


def convert_local_data_to_employees_if_possible() -> int:
    """After ZIP restore, convert old local_data.csv to employees.csv and keep lockers/knives."""
    if not os.path.exists(OLD_LOCAL_DB_PATH):
        return 0

    old_rows = []
    with open(OLD_LOCAL_DB_PATH, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            name = normalize_text(r.get("surname", "")).upper()
            if not name:
                continue
            old_rows.append(ensure_employee_columns({
                "surname": name,
                "locker": r.get("locker", ""),
                "knife": r.get("knife", ""),
                "address": r.get("Address", ""),
            }))

    seed = seed_sap_rows()
    by_name = {safe_lower(e["surname"]): e for e in seed}
    converted = []

    for old in old_rows:
        emp = by_name.get(safe_lower(old["surname"]), {}).copy()
        if emp:
            emp["locker"] = old["locker"]
            emp["knife"] = old["knife"]
            emp["address"] = old["address"]
            converted.append(ensure_employee_columns(emp))
        else:
            converted.append(ensure_employee_columns(old))

    if not converted:
        return 0

    write_employees(converted)
    return len(converted)


def merge_local_data_into_employees_if_possible() -> dict:
    """
    Merge old local_data.csv into current employees.csv without losing SAP.
    This is needed when ZIP contains both new employees.csv and old local_data.csv,
    or when employees.csv was already created with only SAP+surname.
    """
    result = {"rows": 0, "locker": 0, "knife": 0, "matched": 0, "added_no_sap": 0}

    if not os.path.exists(OLD_LOCAL_DB_PATH):
        return result

    current = read_employees(force=True)
    seed = seed_sap_rows()

    by_name = {canonical_name_key(e["surname"]): e for e in current if e.get("surname")}
    seed_by_name = {canonical_name_key(e["surname"]): e for e in seed if e.get("surname")}

    old_rows = []
    with open(OLD_LOCAL_DB_PATH, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            name = normalize_text(r.get("surname", "")).upper()
            if not name:
                continue
            old_emp = ensure_employee_columns({
                "surname": name,
                "locker": r.get("locker", ""),
                "knife": r.get("knife", ""),
                "address": r.get("Address", ""),
            })
            old_rows.append(old_emp)

    for old in old_rows:
        key = canonical_name_key(old["surname"])
        target = by_name.get(key)

        if not target:
            # Try seed spelling, then add as no-SAP if unknown.
            seed_emp = seed_by_name.get(key)
            if seed_emp:
                target = seed_emp.copy()
                current.append(target)
                by_name[key] = target
            else:
                current.append(old)
                by_name[key] = old
                result["added_no_sap"] += 1
                continue

        if not target.get("sap"):
            seed_emp = seed_by_name.get(key)
            if seed_emp and seed_emp.get("sap"):
                target["sap"] = seed_emp["sap"]

        # Always restore locker/knife/address from old DB if present.
        target["locker"] = old.get("locker", "")
        target["knife"] = old.get("knife", "")
        if old.get("address"):
            target["address"] = old["address"]

        result["matched"] += 1
        if locker_has_value(target.get("locker", "")):
            result["locker"] += 1
        if knife_has(target.get("knife", "")):
            result["knife"] += 1

    # Deduplicate by SAP first, then name for no-SAP.
    dedup = {}
    for e in current:
        e = ensure_employee_columns(e)
        key = ("sap", e["sap"]) if e.get("sap") else ("name", canonical_name_key(e.get("surname", "")))
        if key in dedup:
            old = dedup[key]
            for field in EMPLOYEE_FIELDS:
                if e.get(field) and not old.get(field):
                    old[field] = e[field]
            # prefer restored locker/knife if present
            if e.get("locker"):
                old["locker"] = e["locker"]
            if e.get("knife"):
                old["knife"] = e["knife"]
        else:
            dedup[key] = e

    final_rows = list(dedup.values())
    write_employees(final_rows)
    result["rows"] = len(final_rows)
    return result

def fetch_google_csv_rows():
    resp = requests.get(CSV_URL, timeout=20)
    resp.encoding = "utf-8"
    reader = csv.DictReader(StringIO(resp.text))
    rows = []
    seed = {safe_lower(e["surname"]): e for e in seed_sap_rows()}
    for r in reader:
        name = normalize_text(r.get("surname", "")).upper()
        if not name:
            continue
        emp = seed.get(safe_lower(name), {}).copy()
        emp.update({
            "surname": name,
            "locker": normalize_text(r.get("locker", "")),
            "knife": normalize_text(r.get("knife", "")),
            "address": normalize_text(r.get("Address", "")),
        })
        rows.append(ensure_employee_columns(emp))
    return rows

# ==============================
# BACKUP
# ==============================

def make_backup_zip(reason: str) -> str:
    ensure_all_files()
    path = os.path.join(BACKUP_DIR, f"backup_{now_ts()}_{reason}_{uuid.uuid4().hex[:8]}.zip")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in [EMPLOYEES_DB_PATH, OLD_LOCAL_DB_PATH, SHIFTS_DB_PATH, PERF_DB_PATH, SHIFT_SUMMARY_DB_PATH, WEEKLY_SHIFT_DB_PATH]:
            if os.path.exists(p):
                z.write(p, arcname=os.path.basename(p))
    return path


def extract_named_file_from_zip(z: zipfile.ZipFile, target_basename: str, dest_dir: str) -> bool:
    """
    Extract a file by basename even if the ZIP stores it with a folder prefix.
    Writes it to dest_dir/target_basename.
    """
    for member in z.namelist():
        if os.path.basename(member) == target_basename:
            os.makedirs(dest_dir, exist_ok=True)
            with z.open(member) as src, open(os.path.join(dest_dir, target_basename), "wb") as dst:
                dst.write(src.read())
            return True
    return False

async def send_backup_to_chat(context, chat_id, file_path, caption):
    with open(file_path, "rb") as f:
        await context.bot.send_document(chat_id=chat_id, document=f, filename=os.path.basename(file_path), caption=caption)

async def backup_everywhere(context, trigger_chat_id: int, reason: str, caption_extra: str = ""):
    path = make_backup_zip(reason)
    caption = f"\U0001f4be Backup \u2022 {reason}\n{os.path.basename(path)}"
    if caption_extra:
        caption += f"\n{caption_extra}"
    if BACKUP_CHAT_ID:
        try:
            await send_backup_to_chat(context, BACKUP_CHAT_ID, path, caption)
        except Exception as e:
            await context.bot.send_message(chat_id=trigger_chat_id, text=f"\u26a0\ufe0f Backup \u0443 \u0433\u0440\u0443\u043f\u0443 \u043d\u0435 \u0432\u0456\u0434\u043f\u0440\u0430\u0432\u0438\u0432\u0441\u044f: {e}")
    return [path]

# ==============================
# FORMATTERS
# ==============================

def emp_display(e):
    return f"{e['sap'] if e['sap'] else '\u26a0\ufe0f NO SAP'} \u2014 {e['surname']}"

def shoe_display(e):
    st = safe_lower(e.get("shoe_type", "unknown"))
    label = "\u0441\u0432\u043e\u0454" if st == "own" else "\u0432\u0438\u0434\u0430\u043d\u043e \u0430\u0433\u0435\u043d\u0446\u0456\u0454\u044e" if st == "agency" else "\u043d\u0435 \u0432\u043a\u0430\u0437\u0430\u043d\u043e"
    size = e.get("shoe_size", "")
    if size and st != "unknown":
        return f"{size}, {label}"
    if size:
        return size
    return label

def _housing_label(emp):
    try:
        return housing.label(emp, housing.read(HOUSING_FILE))
    except (OSError, ValueError):
        return "Не вдалося прочитати"


def _housing_button(sap, page):
    return InlineKeyboardButton("🏠 Проживання", callback_data=f"emp:housing:{sap}:{page}")


def format_employee_card(emp, perf_rows, *, include_housing=False):
    """Current-month average, one latest entry per employee/date/shift."""
    today = datetime.now().date()
    sap = normalize_text(emp.get("sap", ""))
    unique = {}
    for r in perf_rows:
        if normalize_text(r.get("sap", "")) != sap:
            continue
        dt = parse_ddmmyyyy(r.get("date", ""))
        pct = safe_float(r.get("percent", ""))
        if dt is None or pct is None or dt.date() > today:
            continue
        shift = normalize_shift_type(r.get("shift_type", "")) or safe_lower(r.get("shift_type", ""))
        # Later imports replace earlier records for the same shift.
        unique[(dt.date(), shift)] = (pct, r)

    ordered = sorted(unique.items(), key=lambda item: item[0], reverse=True)
    last = ordered[0][1][1] if ordered else None
    month_values = [value[0] for (date, _), value in unique.items()
                    if date.year == today.year and date.month == today.month]
    avg = sum(month_values) / len(month_values) if month_values else None
    month_label = UA_MONTHS[today.month].lower()
    housing_line = f"🏠 Проживання: {_housing_label(emp)}\n" if include_housing else ""

    return (
        "\U0001f464 \u041a\u0430\u0440\u0442\u043a\u0430 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430\n\n"
        f"SAP: {emp['sap'] or '-'}\n"
        f"\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a: {emp['surname'] or '-'}\n"
        f"\u0428\u0430\u0444\u043a\u0430: {emp['locker'] or '-'}\n"
        f"\u041d\u0456\u0436: {'\u0454' if knife_has(emp['knife']) else '\u043d\u0435\u043c\u0430\u0454'}\n"
        f"\u0412\u0437\u0443\u0442\u0442\u044f: {shoe_display(emp)}\n"
        f"{housing_line}"
        f"\u0421\u0442\u0430\u0442\u0443\u0441: {emp['status'] or 'active'}\n\n"
        "\U0001f4ca \u041f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u0456\u0441\u0442\u044c:\n"
        f"\u041e\u0441\u0442\u0430\u043d\u043d\u044f: {(last['date'] + ' \u2014 ' + fmt_percent(last['percent']) + '%') if last else '-'}\n"
        f"\u0421\u0435\u0440\u0435\u0434\u043d\u044f \u0437\u0430 {month_label} {today.year}: {(fmt_percent(avg) + '%') if avg is not None else '-'}\n"
        f"\u0417\u043c\u0456\u043d \u0432\u0440\u0430\u0445\u043e\u0432\u0430\u043d\u043e: {len(month_values)}"
    )

def format_all(rows):
    items = sorted([emp_display(r) for r in rows if r["surname"]], key=safe_lower)
    return "\U0001f465 \u0412\u0441\u0456:\n\n" + ("\n".join(items) if items else "\u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445")

def format_with_locker(rows):
    items = [f"{emp_display(r)} \u2014 \u0448\u0430\u0444\u043a\u0430 {r['locker']}" for r in rows if r["surname"] and locker_has_value(r["locker"])]
    return "\U0001f5c4\ufe0f \u0417 \u0448\u0430\u0444\u043a\u043e\u044e:\n\n" + ("\n".join(sorted(items, key=safe_lower)) if items else "\u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445")

def format_no_locker(rows):
    items = [emp_display(r) for r in rows if r["surname"] and not locker_has_value(r["locker"])]
    return "\u26d4 \u0411\u0435\u0437 \u0448\u0430\u0444\u043a\u0438:\n\n" + ("\n".join(sorted(items, key=safe_lower)) if items else "\u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445")

def format_with_knife(rows):
    items = [emp_display(r) for r in rows if r["surname"] and knife_has(r["knife"])]
    return "\U0001f52a \u0417 \u043d\u043e\u0436\u0435\u043c:\n\n" + ("\n".join(sorted(items, key=safe_lower)) if items else "\u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445")

def format_no_knife(rows):
    items = [emp_display(r) for r in rows if r["surname"] and not knife_has(r["knife"])]
    return "\U0001f6ab \u0411\u0435\u0437 \u043d\u043e\u0436\u0430:\n\n" + ("\n".join(sorted(items, key=safe_lower)) if items else "\u041d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445")

def active_employee_rows(rows):
    return [r for r in rows if r.get("surname") and safe_lower(r.get("status", "active")) == "active"]


def format_stats(rows):
    only = active_employee_rows(rows)
    return (
        "\U0001f4ca \u0421\u0442\u0430\u0442\u0438\u0441\u0442\u0438\u043a\u0430:\n\n"
        f"\u0412\u0441\u044c\u043e\u0433\u043e: {len(only)}\n"
        f"\u0417 SAP: {len([r for r in only if r['sap']])}\n"
        f"\u0411\u0435\u0437 SAP: {len([r for r in only if not r['sap']])}\n"
        f"\U0001f5c4\ufe0f \u0417 \u0448\u0430\u0444\u043a\u043e\u044e: {len([r for r in only if locker_has_value(r['locker'])])}\n"
        f"\u26d4 \u0411\u0435\u0437 \u0448\u0430\u0444\u043a\u0438: {len([r for r in only if not locker_has_value(r['locker'])])}\n"
        f"\U0001f52a \u0417 \u043d\u043e\u0436\u0435\u043c: {len([r for r in only if knife_has(r['knife'])])}\n"
        f"\U0001f6ab \u0411\u0435\u0437 \u043d\u043e\u0436\u0430: {len([r for r in only if not knife_has(r['knife'])])}"
    )

def get_shift_summary(summary_rows, date_str, shift_type):
    for r in summary_rows:
        if r["date"] == date_str and safe_lower(r["shift_type"]) == safe_lower(shift_type):
            return r
    return None

def compute_shift_avg(perf_rows, date_str, st):
    vals = [safe_float(r["percent"]) for r in perf_rows if r["date"] == date_str and safe_lower(r["shift_type"]) == st and safe_float(r["percent"]) is not None]
    return sum(vals) / len(vals) if vals else None

def format_shift(date_str, st, shifts_rows, perf_rows, summary_rows):
    items = [r for r in shifts_rows if r["date"] == date_str and safe_lower(r["shift_type"]) == safe_lower(st)]
    header = f"{date_str} ({shift_type_label(st)} \u0437\u043c\u0456\u043d\u0430)\n"
    summ = get_shift_summary(summary_rows, date_str, st)
    if summ:
        header += f"\u0417\u0430\u0433\u0430\u043b\u044c\u043d\u0438\u0439 %: {summ['total_percent'] or '-'} | \u0410\u0433\u0435\u043d\u0446\u0456\u044f %: {summ['agency_percent'] or '-'}\n"
    avg = compute_shift_avg(perf_rows, date_str, st)
    if avg is not None:
        header += f"\u0421\u0435\u0440\u0435\u0434\u043d\u0456\u0439 % \u043f\u043e SAP: {fmt_percent(avg)}%\n"
    if not items:
        return header + "\u041d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0443 \u0437\u043c\u0456\u043d\u0456."

    perf_map = {r["sap"]: r["percent"] for r in perf_rows if r["date"] == date_str and safe_lower(r["shift_type"]) == safe_lower(st) and r.get("sap")}
    items = sorted(items, key=lambda r: safe_lower(r.get("surname", "")))
    lines = []
    for r in items:
        p = perf_map.get(r.get("sap", ""))
        tail = f" \u2014 {fmt_percent(p)}%" if p else ""
        lines.append(f"{r['sap']} \u2014 {r['surname']}{tail}")
    return (header + "\n" + "\n".join(lines)).strip()


def compute_worker_averages(perf_rows, month: str = ""):
    """Last imported entry per SAP/date/shift; no future records."""
    latest = {}
    today = datetime.now().date()
    for r in perf_rows:
        dt = parse_ddmmyyyy(r.get("date", ""))
        if dt is None or dt.date() > today:
            continue
        if month and dt.strftime("%m.%Y") != month:
            continue
        sap = normalize_text(r.get("sap", ""))
        pct = safe_float(r.get("percent", ""))
        if not sap or pct is None:
            continue
        shift = normalize_shift_type(r.get("shift_type", "")) or safe_lower(r.get("shift_type", ""))
        latest[(sap, dt.date(), shift)] = (pct, normalize_text(r.get("surname", "")).upper())
    grouped = {}
    for (sap, _, _), (pct, name) in latest.items():
        grouped.setdefault(sap, []).append((pct, name))
    return {sap: (sum(v for v, _ in vals) / len(vals), len(vals), next((n for _, n in reversed(vals) if n), "")) for sap, vals in grouped.items()}

def format_sorted_workers(perf_rows, month: str = ""):
    avgs = compute_worker_averages(perf_rows, month)
    if not avgs:
        suffix = f" \u0437\u0430 {month}" if month else ""
        return f"\u041d\u0435\u043c\u0430\u0454 \u0437\u0430\u043f\u0438\u0441\u0456\u0432 \u043f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u043e\u0441\u0442\u0456 \u0434\u043b\u044f \u0441\u043e\u0440\u0442\u0443\u0432\u0430\u043d\u043d\u044f{suffix}."
    rows = sorted(
        [(avg, cnt, sap, name) for sap, (avg, cnt, name) in avgs.items()],
        key=lambda x: (-x[0], -x[1], safe_lower(x[3]), x[2])
    )
    title = "\U0001f4cc \u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0438 \u0437\u0430 \u0441\u0435\u0440\u0435\u0434\u043d\u044c\u043e\u044e \u0432\u0438\u0434\u0430\u0439\u043d\u0456\u0441\u0442\u044e" + (f" \u2014 {month}" if month else "")
    legend = "\U0001f7e2 >100%   \U0001f7e1 90\u2013100%   \U0001f534 <90%"
    return title + "\n" + legend + "\n\n" + "\n".join(
        f"{i}. {emoji_by_percent(avg)} {sap} \u2014 {name} \u2014 {fmt_percent(avg)}% ({cnt} \u0437\u043c.)"
        for i, (avg, cnt, sap, name) in enumerate(rows, 1)
    )



def _perf_records_between(perf_rows, start_date, end_date, active_saps=None):
    out = []
    for r in perf_rows:
        dt = parse_ddmmyyyy(r.get("date", "")); p = safe_float(r.get("percent", "")); sap = normalize_text(r.get("sap", ""))
        if not dt or p is None or not sap: continue
        d = dt.date()
        if not (start_date <= d <= end_date): continue
        if active_saps is not None and sap not in active_saps: continue
        out.append((sap, r, p, d))
    return out


def format_low_productivity_week(employees, perf_rows, today=None, min_shifts=3, threshold=90.0):
    today = today or datetime.now().date(); cur_start = today - timedelta(days=6)
    prev_end = cur_start - timedelta(days=1); prev_start = prev_end - timedelta(days=6)
    active = {e.get("sap"): e for e in active_employee_rows(employees) if e.get("sap")}
    cur_map, prev_map = {}, {}
    for sap, r, p, d in _perf_records_between(perf_rows, cur_start, today, set(active)):
        cur_map.setdefault(sap, {})[(d, normalize_shift_type(r.get("shift_type", "")) or safe_lower(r.get("shift_type", "")))] = p
    for sap, r, p, d in _perf_records_between(perf_rows, prev_start, prev_end, set(active)):
        prev_map.setdefault(sap, {})[(d, normalize_shift_type(r.get("shift_type", "")) or safe_lower(r.get("shift_type", "")))] = p
    rows=[]
    for sap, recs in cur_map.items():
        vals=list(recs.values())
        if len(vals) < min_shifts: continue
        avg=sum(vals)/len(vals)
        if avg >= threshold: continue
        pv=list(prev_map.get(sap, {}).values()); prev_avg=(sum(pv)/len(pv)) if pv else None
        rows.append((avg,len(vals),sap,active[sap].get("surname",""),prev_avg))
    rows.sort(key=lambda x:(x[0],-x[1],safe_lower(x[3])))
    title=f"\U0001f4c9 \u041d\u0438\u0437\u044c\u043a\u0430 \u0432\u0438\u0434\u0430\u0439\u043d\u0456\u0441\u0442\u044c \u0437\u0430 7 \u0434\u043d\u0456\u0432 ({cur_start.strftime('%d.%m')}\u2013{today.strftime('%d.%m')})"
    if not rows: return title + f"\n\n\u2705 \u041d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0456\u0437 \u0441\u0435\u0440\u0435\u0434\u043d\u044c\u043e\u044e \u043d\u0438\u0436\u0447\u0435 {fmt_percent(threshold)}% \u043f\u0440\u0438 \u043c\u0456\u043d\u0456\u043c\u0443\u043c {min_shifts} \u0437\u043c\u0456\u043d\u0430\u0445."
    lines=[title,f"\u0423\u043c\u043e\u0432\u0430: \u0441\u0435\u0440\u0435\u0434\u043d\u044f <{fmt_percent(threshold)}%, \u043c\u0456\u043d\u0456\u043c\u0443\u043c {min_shifts} \u0437\u043c\u0456\u043d\u0438.",""]
    for i,(avg,cnt,sap,name,prev_avg) in enumerate(rows,1):
        if prev_avg is None: dyn="\u2014 \u043f\u043e\u043f\u0435\u0440\u0435\u0434\u043d\u0456\u0439 \u0442\u0438\u0436\u0434\u0435\u043d\u044c: \u043d\u0435\u043c\u0430\u0454 \u0434\u0430\u043d\u0438\u0445"
        else:
            diff=avg-prev_avg; arrow="\u2191" if diff>0.05 else "\u2193" if diff<-0.05 else "\u2192"; sign="+" if diff>0 else ""
            dyn=f"\u2014 {arrow} {sign}{fmt_percent(diff)} \u043f.\u043f. \u0434\u043e \u043f\u043e\u043f\u0435\u0440. \u0442\u0438\u0436\u043d\u044f"
        lines.append(f"{i}. \U0001f534 {sap} \u2014 {name} \u2014 {fmt_percent(avg)}% ({cnt} \u0437\u043c.) {dyn}")
    return "\n".join(lines)


def inactive_employee_candidates(employees, shifts, today=None, days=30):
    today=today or datetime.now().date(); cutoff=today-timedelta(days=days); current_month=(today.year,today.month)
    last_by_sap={}; current_month_saps=set()
    for r in shifts:
        sap=normalize_text(r.get("sap","")); dt=parse_ddmmyyyy(r.get("date",""))
        if not sap or not dt: continue
        d=dt.date()
        if (d.year,d.month)==current_month: current_month_saps.add(sap)
        if sap not in last_by_sap or d>last_by_sap[sap]: last_by_sap[sap]=d
    out=[]
    for e in active_employee_rows(employees):
        sap=normalize_text(e.get("sap","")); last=last_by_sap.get(sap)
        if not sap or sap in current_month_saps or last is None or last>cutoff: continue
        out.append({"employee":e,"last":last,"days":(today-last).days})
    out.sort(key=lambda x:(-x["days"],safe_lower(x["employee"].get("surname",""))))
    return out


def inactive_employee_keyboard(employees, shifts, today=None):
    rows = inactive_employee_candidates(employees, shifts, today=today, days=30)
    buttons = []
    for item in rows:
        e = item["employee"]
        key = normalize_text(e.get("sap", ""))
        if not key:
            continue
        short_name = normalize_text(e.get("surname", ""))[:18]
        buttons.append([
            InlineKeyboardButton(f"\U0001f4e6 {short_name}", callback_data=f"inactive:set:{key}"),
            InlineKeyboardButton("\U0001f5d1 \u0412\u0438\u0434\u0430\u043b\u0438\u0442\u0438", callback_data=f"inactive:delete:{key}"),
        ])
    if buttons:
        buttons.append([InlineKeyboardButton("\U0001f504 \u041e\u043d\u043e\u0432\u0438\u0442\u0438 \u0441\u043f\u0438\u0441\u043e\u043a", callback_data="inactive:refresh")])
    return InlineKeyboardMarkup(buttons) if buttons else None


def format_inactive_30(employees, shifts, today=None):
    rows = inactive_employee_candidates(employees, shifts, today=today, days=30)
    if not rows:
        return "\U0001f552 \u041d\u0435\u0430\u043a\u0442\u0438\u0432\u043d\u0456 30+ \u0434\u043d\u0456\u0432\n\n\u2705 \u041d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0431\u0435\u0437 \u0437\u043c\u0456\u043d 30+ \u0434\u043d\u0456\u0432."
    lines = [
        "\U0001f552 \u041d\u0435\u0430\u043a\u0442\u0438\u0432\u043d\u0456 30+ \u0434\u043d\u0456\u0432",
        "\u041d\u0435\u043c\u0430\u0454 \u0437\u043c\u0456\u043d\u0438 \u0432 \u043f\u043e\u0442\u043e\u0447\u043d\u043e\u043c\u0443 \u043c\u0456\u0441\u044f\u0446\u0456 + \u043e\u0441\u0442\u0430\u043d\u043d\u044f \u0437\u043c\u0456\u043d\u0430 30+ \u0434\u043d\u0456\u0432 \u0442\u043e\u043c\u0443.",
        "",
    ]
    for i, item in enumerate(rows, 1):
        e = item["employee"]
        lines.append(f"{i}. {e.get('sap','')} \u2014 {e.get('surname','')} \u2014 \u043e\u0441\u0442\u0430\u043d\u043d\u044f {item['last'].strftime('%d.%m.%Y')} ({item['days']} \u0434\u043d.)")
    lines += ["", "\U0001f4e6 = \u043f\u0435\u0440\u0435\u0432\u0435\u0441\u0442\u0438 \u0432 inactive   |   \U0001f5d1 = \u0432\u0438\u0434\u0430\u043b\u0438\u0442\u0438 \u0437 \u0431\u043e\u0442\u0443", "\u041f\u0456\u0441\u043b\u044f \u0434\u0456\u0457 \u0441\u043f\u0438\u0441\u043e\u043a \u043e\u043d\u043e\u0432\u0438\u0442\u044c\u0441\u044f \u0430\u0432\u0442\u043e\u043c\u0430\u0442\u0438\u0447\u043d\u043e \u2014 \u0432 \u043c\u0435\u043d\u044e \u0437\u0430\u0445\u043e\u0434\u0438\u0442\u0438 \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u043e \u043d\u0435 \u043f\u043e\u0442\u0440\u0456\u0431\u043d\u043e."]
    return "\n".join(lines)


def set_employee_inactive(employees, employee):
    target=normalize_text(employee.get("sap","")); out=[]; changed=False
    for e in employees:
        e2=dict(e)
        if target and normalize_text(e2.get("sap",""))==target: e2["status"]="inactive"; changed=True
        out.append(e2)
    return out,changed


UA_MONTHS={1:"\u0421\u0456\u0447\u0435\u043d\u044c",2:"\u041b\u044e\u0442\u0438\u0439",3:"\u0411\u0435\u0440\u0435\u0437\u0435\u043d\u044c",4:"\u041a\u0432\u0456\u0442\u0435\u043d\u044c",5:"\u0422\u0440\u0430\u0432\u0435\u043d\u044c",6:"\u0427\u0435\u0440\u0432\u0435\u043d\u044c",7:"\u041b\u0438\u043f\u0435\u043d\u044c",8:"\u0421\u0435\u0440\u043f\u0435\u043d\u044c",9:"\u0412\u0435\u0440\u0435\u0441\u0435\u043d\u044c",10:"\u0416\u043e\u0432\u0442\u0435\u043d\u044c",11:"\u041b\u0438\u0441\u0442\u043e\u043f\u0430\u0434",12:"\u0413\u0440\u0443\u0434\u0435\u043d\u044c"}

def _shift_back_months(d,n):
    y=d.year; m=d.month-n
    while m<=0: y-=1; m+=12
    return d.replace(year=y,month=m,day=1)


def compute_productivity_by_shift(perf_rows):
    """Automatic agency productivity from imported employee % values; no manual shift summary required."""
    buckets = {}
    for r in perf_rows:
        dt = parse_ddmmyyyy(r.get("date", ""))
        p = safe_float(r.get("percent", ""))
        st = normalize_shift_type(r.get("shift_type", "")) or safe_lower(r.get("shift_type", ""))
        sap = normalize_text(r.get("sap", ""))
        if not dt or p is None or not st or not sap:
            continue
        # one employee = one value inside a date/shift; latest duplicate wins
        buckets.setdefault((dt.date(), st), {})[sap] = p
    out = []
    for (d, st), by_sap in buckets.items():
        vals = list(by_sap.values())
        if vals:
            out.append({"date": d, "shift_type": st, "avg": sum(vals) / len(vals), "count": len(vals)})
    out.sort(key=lambda x: (x["date"], 0 if x["shift_type"] == "day" else 1, x["shift_type"]))
    return out


def compute_productivity_monthly(perf_rows):
    """Monthly value is the average of shift averages, so every completed shift has equal weight."""
    months = {}
    for row in compute_productivity_by_shift(perf_rows):
        d = row["date"]
        months.setdefault((d.year, d.month), []).append(row["avg"])
    return {k: {"avg": sum(v) / len(v), "shifts": len(v)} for k, v in months.items() if v}


def format_agency_dynamics(summary_rows, perf_rows, shifts_rows, today=None, completed_months=6):
    # summary_rows/shifts_rows kept in signature for compatibility; calculation is fully automatic from performance.csv
    today = today or datetime.now().date()
    shift_rows = compute_productivity_by_shift(perf_rows)
    months = compute_productivity_monthly(perf_rows)
    current = [r for r in shift_rows if r["date"].year == today.year and r["date"].month == today.month and r["date"] <= today]
    lines = [
        "\U0001f4c8 \u0414\u0438\u043d\u0430\u043c\u0456\u043a\u0430 \u0432\u0438\u0434\u0430\u0439\u043d\u043e\u0441\u0442\u0456",
        "\u0420\u0430\u0445\u0443\u0454\u0442\u044c\u0441\u044f \u0430\u0432\u0442\u043e\u043c\u0430\u0442\u0438\u0447\u043d\u043e \u0437 % \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432. \u00ab% \u043f\u043e \u0437\u043c\u0456\u043d\u0456\u00bb \u0437\u0430\u043f\u043e\u0432\u043d\u044e\u0432\u0430\u0442\u0438 \u043d\u0435 \u043f\u043e\u0442\u0440\u0456\u0431\u043d\u043e.",
        "",
        f"{UA_MONTHS[today.month]} {today.year} \u2014 \u043f\u043e \u043a\u043e\u0436\u043d\u0456\u0439 \u0437\u043c\u0456\u043d\u0456:",
    ]
    if current:
        for r in current:
            label = "\u0414\u0435\u043d\u044c" if r["shift_type"] == "day" else "\u041d\u0456\u0447" if r["shift_type"] == "night" else r["shift_type"]
            lines.append(f"{r['date'].strftime('%d.%m')} {label}: {fmt_percent(r['avg'])}% ({r['count']} \u043f\u0440\u0430\u0446.)")
        cur_avg = sum(r["avg"] for r in current) / len(current)
        lines += ["", f"\u0421\u0435\u0440\u0435\u0434\u043d\u044f \u0437\u0430 \u043f\u043e\u0442\u043e\u0447\u043d\u0438\u0439 \u043c\u0456\u0441\u044f\u0446\u044c: {fmt_percent(cur_avg)}% ({len(current)} \u0437\u043c.)"]
    else:
        cur_avg = None
        lines.append("\u0429\u0435 \u043d\u0435\u043c\u0430\u0454 \u0432\u043d\u0435\u0441\u0435\u043d\u0438\u0445 % \u0437\u0430 \u0437\u043c\u0456\u043d\u0438 \u0446\u044c\u043e\u0433\u043e \u043c\u0456\u0441\u044f\u0446\u044f.")

    previous = []
    for n in range(1, 18):
        d = _shift_back_months(today.replace(day=1), n)
        b = months.get((d.year, d.month))
        if b:
            previous.append((d, b))
        if len(previous) >= completed_months:
            break

    if previous:
        lines += ["", "\u041f\u043e\u043f\u0435\u0440\u0435\u0434\u043d\u0456 \u043c\u0456\u0441\u044f\u0446\u0456:"]
        for d, b in previous:
            lines.append(f"{UA_MONTHS[d.month]} {d.year}: {fmt_percent(b['avg'])}% ({b['shifts']} \u0437\u043c.)")
        if cur_avg is not None:
            d, b = previous[0]
            diff = cur_avg - b["avg"]
            arrow = "\u2191" if diff > 0.05 else "\u2193" if diff < -0.05 else "\u2192"
            sign = "+" if diff > 0 else ""
            lines += ["", f"\u041f\u043e\u0442\u043e\u0447\u043d\u0438\u0439 \u043c\u0456\u0441\u044f\u0446\u044c vs {UA_MONTHS[d.month]}: {arrow} {sign}{fmt_percent(diff)} \u043f.\u043f."]
        if len(previous) > 1:
            lines += ["", "\u0414\u0438\u043d\u0430\u043c\u0456\u043a\u0430 \u0437\u0430\u0432\u0435\u0440\u0448\u0435\u043d\u0438\u0445 \u043c\u0456\u0441\u044f\u0446\u0456\u0432:"]
            for i in range(len(previous) - 1):
                nd, nb = previous[i]
                od, ob = previous[i + 1]
                diff = nb["avg"] - ob["avg"]
                arrow = "\u2191" if diff > 0.05 else "\u2193" if diff < -0.05 else "\u2192"
                sign = "+" if diff > 0 else ""
                lines.append(f"{UA_MONTHS[nd.month]} vs {UA_MONTHS[od.month]}: {arrow} {sign}{fmt_percent(diff)} \u043f.\u043f.")
    return "\n".join(lines)


# ==============================
# INLINE EMPLOYEE LIST / CARD
# ==============================

EMP_PAGE_SIZE = 8

def employee_list_page(rows: list, page: int = 0):
    items = sorted([r for r in rows if r.get("surname")], key=lambda e: safe_lower(e.get("surname", "")))
    total_pages = max(1, (len(items) + EMP_PAGE_SIZE - 1) // EMP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * EMP_PAGE_SIZE
    end = min(start + EMP_PAGE_SIZE, len(items))

    lines = [f"\U0001f465 \u0412\u0441\u0456 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0438", f"\u0421\u0442\u043e\u0440\u0456\u043d\u043a\u0430 {page + 1}/{total_pages}", "", "\u041d\u0430\u0442\u0438\u0441\u043d\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430 \u2014 \u0432\u0456\u0434\u043a\u0440\u0438\u0454\u0442\u044c\u0441\u044f \u043a\u0430\u0440\u0442\u043a\u0430:", ""]
    for i in range(start, end):
        lines.append(f"{i + 1}. {emp_display(items[i])}")
    return "\n".join(lines), employee_list_keyboard(items, page)

def employee_list_keyboard(items: list, page: int = 0) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(items) + EMP_PAGE_SIZE - 1) // EMP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    rows = []
    start = page * EMP_PAGE_SIZE
    end = min(start + EMP_PAGE_SIZE, len(items))
    for i in range(start, end):
        e = items[i]
        key = e.get("sap") or ("name_" + canonical_name_key(e.get("surname", ""))[:32])
        rows.append([InlineKeyboardButton(f"\U0001f464 {e.get('surname','')[:28]}", callback_data=f"emp:card:{key}:{page}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("\u2b05\ufe0f \u041d\u0430\u0437\u0430\u0434", callback_data=f"emp:page:{page-1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("\u27a1\ufe0f \u0414\u0430\u043b\u0456", callback_data=f"emp:page:{page+1}"))
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(rows)

def employee_find_by_callback_key(key: str):
    rows = read_employees(force=True)
    if key.startswith("name_"):
        nk = key[5:]
        for e in rows:
            if canonical_name_key(e.get("surname", "")).startswith(nk):
                return e
        return None
    return employee_by_sap(rows, key)

async def employee_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""

    if action == "page":
        page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        text, kb = employee_list_page(active_employee_rows(read_employees(force=True)), page)
        await query.edit_message_text(text, reply_markup=kb)
        return

    if action in ("housing", "housing_set"):
        sap = parts[2] if len(parts) > 2 else ""
        page = parts[3] if len(parts) > 3 and parts[3].isdigit() else "0"
        emp = _employee_by_sap(sap) if employee_identity.valid_sap(sap) else None
        if not emp:
            return await query.edit_message_text("Не знайдено однієї картки з цим SAP.")
        note = ""
        if action == "housing_set":
            code = parts[4] if len(parts) == 5 else ""
            try:
                chosen = housing.set_choice(HOUSING_FILE, WRITE_LOCK, _write_json, emp, code)
            except (OSError, ValueError):
                return await query.message.reply_text("Не вдалося змінити житло. Дані не підтверджено.")
            note = f"✅ Збережено: {chosen}\n"
        buttons = [[InlineKeyboardButton(value, callback_data=f"emp:housing_set:{sap}:{page}:{key}")]
                   for key, value in housing.CHOICES.items()]
        buttons.extend([
            [InlineKeyboardButton("Не вказано", callback_data=f"emp:housing_set:{sap}:{page}:x")],
            [InlineKeyboardButton("⬅️ До картки", callback_data=f"emp:card:{sap}:{page}")],
        ])
        body = f"{note}🏠 Проживання · {emp['surname']}\nЗараз: {_housing_label(emp)}"
        if query.message.text != body or query.message.reply_markup != InlineKeyboardMarkup(buttons):
            await query.edit_message_text(body, reply_markup=InlineKeyboardMarkup(buttons))
        return

    if action == "role":
        sap = parts[2] if len(parts) > 2 else ""
        page = parts[3] if len(parts) > 3 else "0"
        if len(parts) < 5 or parts[4] not in ("0", "1"):
            await query.edit_message_text("\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0430 \u043a\u043e\u043c\u0430\u043d\u0434\u0430 \u0437\u043c\u0456\u043d\u0438 \u0440\u043e\u043b\u0456.")
            return
        enabled = parts[4] == "1"
        emp = _employee_by_sap(sap) if sap.isdigit() else None
        if not emp:
            await query.edit_message_text("\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430 \u0437 \u0446\u0438\u043c SAP \u043d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e.")
            return
        _set_driver_sap(sap, enabled)
        status = "\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a + \u0432\u043e\u0434\u0456\u0439" if enabled else "\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a"
        buttons = [
            [InlineKeyboardButton(
                "\U0001f690 \u0417\u043d\u044f\u0442\u0438 \u0440\u043e\u043b\u044c \u0432\u043e\u0434\u0456\u044f" if enabled else "\U0001f690 \u041f\u0440\u0438\u0437\u043d\u0430\u0447\u0438\u0442\u0438 \u0432\u043e\u0434\u0456\u0454\u043c",
                callback_data=f"emp:role:{sap}:{page}:{0 if enabled else 1}")],
            [_housing_button(sap, page)],
            [InlineKeyboardButton("\u2b05\ufe0f \u0414\u043e \u0441\u043f\u0438\u0441\u043a\u0443", callback_data=f"emp:page:{page}")],
        ]
        await query.edit_message_text(
            format_employee_card(emp, read_perf(force=True), include_housing=True) + f"\n\n\U0001f690 \u0420\u043e\u043b\u044c: {status}",
            reply_markup=InlineKeyboardMarkup(buttons))
        return

    if action == "card":
        key = parts[2] if len(parts) > 2 else ""
        page = parts[3] if len(parts) > 3 else "0"
        emp = employee_find_by_callback_key(key)
        if not emp:
            await query.edit_message_text("\u274c \u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430 \u043d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e. \u041e\u043d\u043e\u0432\u0438 \u0441\u043f\u0438\u0441\u043e\u043a \U0001f465 \u0412\u0441\u0456.")
            return
        sap = str(emp.get("sap") or "")
        buttons = []
        if sap.isdigit():
            driver = sap in _driver_saps()
            buttons.append([InlineKeyboardButton(
                "\U0001f690 \u0417\u043d\u044f\u0442\u0438 \u0440\u043e\u043b\u044c \u0432\u043e\u0434\u0456\u044f" if driver else "\U0001f690 \u041f\u0440\u0438\u0437\u043d\u0430\u0447\u0438\u0442\u0438 \u0432\u043e\u0434\u0456\u0454\u043c",
                callback_data=f"emp:role:{sap}:{page}:{0 if driver else 1}")])
        if employee_identity.valid_sap(sap):
            buttons.append([_housing_button(sap, page)])
        buttons.append([InlineKeyboardButton("\u2b05\ufe0f \u0414\u043e \u0441\u043f\u0438\u0441\u043a\u0443", callback_data=f"emp:page:{page}")])
        kb = InlineKeyboardMarkup(buttons)
        status = "\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a + \u0432\u043e\u0434\u0456\u0439" if sap in _driver_saps() else "\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a"
        await query.edit_message_text(
            format_employee_card(emp, read_perf(force=True), include_housing=True) + f"\n\n\U0001f690 \u0420\u043e\u043b\u044c: {status}",
            reply_markup=kb)
        return

async def inactive_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    sap = parts[2] if len(parts) > 2 else ""

    employees = read_employees(force=True)
    shifts = read_shifts(force=True)

    if action == "refresh":
        kb = inactive_employee_keyboard(employees, shifts)
        await query.edit_message_text(format_inactive_30(employees, shifts), reply_markup=kb)
        return

    emp = employee_by_sap(employees, sap)
    if not emp:
        kb = inactive_employee_keyboard(employees, shifts)
        await query.edit_message_text("\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430 \u0432\u0436\u0435 \u043d\u0435\u043c\u0430\u0454 \u0432 \u0430\u043a\u0442\u0438\u0432\u043d\u043e\u043c\u0443 \u0441\u043f\u0438\u0441\u043a\u0443.\n\n" + format_inactive_30(employees, shifts), reply_markup=kb)
        return

    if action == "set":
        employees, changed = set_employee_inactive(employees, emp)
        if changed:
            write_employees(employees)
            await backup_everywhere(context, update.effective_chat.id, "archive_inactive_employee", emp_display(emp))
        note = f"\U0001f4e6 \u041f\u0435\u0440\u0435\u043d\u0435\u0441\u0435\u043d\u043e \u0432 inactive: {emp_display(emp)}"
    elif action == "delete":
        employees = [e for e in employees if normalize_text(e.get("sap", "")) != normalize_text(sap)]
        write_employees(employees)
        await backup_everywhere(context, update.effective_chat.id, "delete_inactive_employee", emp_display(emp))
        note = f"\U0001f5d1 \u0412\u0438\u0434\u0430\u043b\u0435\u043d\u043e \u0437 \u0431\u043e\u0442\u0443: {emp_display(emp)}"
    else:
        return

    shifts = read_shifts(force=True)
    kb = inactive_employee_keyboard(employees, shifts)
    await query.edit_message_text(note + "\n\n" + format_inactive_30(employees, shifts), reply_markup=kb)


# ==============================
# WEEKLY DEFAULT DAY/NIGHT
# ==============================

WEEKLY_PAGE_SIZE = 8
WEEKDAY_LABELS = ["\u041f\u043d", "\u0412\u0442", "\u0421\u0440", "\u0427\u0442", "\u041f\u0442", "\u0421\u0431", "\u041d\u0434"]

def weekday_from_date(date_str: str) -> str:
    dt = parse_ddmmyyyy(date_str)
    return str(dt.weekday()) if dt else ""

def weekly_session(context):
    ud = st(context)
    ud.setdefault("weekly_picker", {})
    return ud["weekly_picker"]

def init_weekly_picker(context, weekday: str):
    employees = sorted_active_employees_for_roster()
    existing = {(r.get("weekday"), r.get("sap")): r.get("default_shift", "none") for r in read_weekly(force=True)}
    wp = {
        "weekday": weekday,
        "page": 0,
        "items": [
            {"sap": e["sap"], "surname": e["surname"], "status": existing.get((weekday, e["sap"]), "none")}
            for e in employees
        ],
    }
    st(context)["weekly_picker"] = wp
    return wp

def weekly_counts(wp: dict):
    day = len([x for x in wp.get("items", []) if x.get("status") == "day"])
    night = len([x for x in wp.get("items", []) if x.get("status") == "night"])
    none = len([x for x in wp.get("items", []) if x.get("status") == "none"])
    return day, night, none

def weekly_page_text(wp: dict) -> str:
    items = wp.get("items", [])
    page = int(wp.get("page", 0))
    total_pages = max(1, (len(items) + WEEKLY_PAGE_SIZE - 1) // WEEKLY_PAGE_SIZE)
    day, night, none = weekly_counts(wp)
    weekday = wp.get("weekday", "0")
    label = WEEKDAY_LABELS[int(weekday)] if weekday.isdigit() and 0 <= int(weekday) <= 6 else weekday
    lines = [
        f"\U0001f4c5 \u0421\u0442\u0430\u043b\u0456 \u0437\u043c\u0456\u043d\u0438 \u043d\u0430 {label}",
        f"\u0421\u0442\u043e\u0440\u0456\u043d\u043a\u0430 {page + 1}/{total_pages}",
        f"\u2600\ufe0f Day: {day} | \U0001f319 Night: {night} | \u2b1c \u041d\u0435 \u0437\u0430\u0434\u0430\u043d\u043e: {none}",
        "",
        "\u041d\u0430\u0442\u0438\u0441\u043a\u0430\u0439 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430: \u2b1c \u2192 \u2600\ufe0f \u2192 \U0001f319 \u2192 \u2b1c",
        "\u0426\u0435 \u0448\u0430\u0431\u043b\u043e\u043d \u0442\u0438\u0436\u043d\u044f. \u041d\u0430 \u043a\u043e\u043d\u043a\u0440\u0435\u0442\u043d\u0443 \u0434\u0430\u0442\u0443 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430 \u043c\u043e\u0436\u043d\u0430 \u043f\u0435\u0440\u0435\u043a\u0438\u043d\u0443\u0442\u0438 \u0447\u0435\u0440\u0435\u0437 \U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night.",
        "",
    ]
    start = page * WEEKLY_PAGE_SIZE
    end = min(start + WEEKLY_PAGE_SIZE, len(items))
    for i in range(start, end):
        item = items[i]
        lines.append(f"{i + 1}. {roster_status_symbol(item['status'])} {item['sap']} \u2014 {item['surname']}")
    return "\n".join(lines)

def weekly_keyboard(wp: dict) -> InlineKeyboardMarkup:
    items = wp.get("items", [])
    page = int(wp.get("page", 0))
    total_pages = max(1, (len(items) + WEEKLY_PAGE_SIZE - 1) // WEEKLY_PAGE_SIZE)
    rows = []
    start = page * WEEKLY_PAGE_SIZE
    end = min(start + WEEKLY_PAGE_SIZE, len(items))
    for i in range(start, end):
        item = items[i]
        rows.append([InlineKeyboardButton(f"{roster_status_symbol(item['status'])} {i+1}. {item['surname'][:22]}", callback_data=f"weekly:toggle:{i}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("\u2b05\ufe0f \u041d\u0430\u0437\u0430\u0434", callback_data="weekly:page:prev"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("\u27a1\ufe0f \u0414\u0430\u043b\u0456", callback_data="weekly:page:next"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("\u2705 \u0417\u0431\u0435\u0440\u0435\u0433\u0442\u0438", callback_data="weekly:save"), InlineKeyboardButton("\u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438", callback_data="weekly:cancel")])
    return InlineKeyboardMarkup(rows)

def apply_weekly_picker(wp: dict) -> dict:
    weekday = wp.get("weekday", "")
    old = [r for r in read_weekly(force=True) if r.get("weekday") != weekday]
    new = []
    for item in wp.get("items", []):
        if item.get("status") in {"day", "night"}:
            new.append(ensure_weekly_columns({
                "weekday": weekday,
                "sap": item["sap"],
                "surname": item["surname"],
                "default_shift": item["status"],
            }))
    write_weekly(old + new)
    day, night, none = weekly_counts(wp)
    return {"day": day, "night": night, "none": none}

def create_shift_from_weekly(date_str: str, shift_type: str) -> dict:
    weekday = weekday_from_date(date_str)
    if weekday == "":
        return {"added": 0, "already": 0}
    employees = {e["sap"]: e for e in read_employees(force=True) if e.get("sap")}
    weekly = [r for r in read_weekly(force=True) if r.get("weekday") == weekday and r.get("default_shift") == shift_type]
    rows = read_shifts(force=True)
    existing = {r.get("sap") for r in rows if r.get("date") == date_str and r.get("shift_type") == shift_type and r.get("sap")}
    opposite = "night" if shift_type == "day" else "day"
    weekly_saps = {r.get("sap") for r in weekly if r.get("sap")}

    # If worker is in opposite shift this exact date, do not duplicate. Manual date assignment wins.
    opposite_saps = {r.get("sap") for r in rows if r.get("date") == date_str and r.get("shift_type") == opposite and r.get("sap")}
    added = 0
    already = 0
    for r in weekly:
        sap = r.get("sap")
        emp = employees.get(sap)
        if not sap or not emp or sap in opposite_saps:
            continue
        if sap in existing:
            already += 1
            continue
        rows.append(ensure_shift_columns({
            "date": date_str,
            "shift_type": shift_type,
            "hala": "",
            "group": "",
            "sap": sap,
            "surname": emp["surname"],
        }))
        existing.add(sap)
        added += 1
    if added:
        write_shifts(rows)
    return {"added": added, "already": already}

async def weekly_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    ud = st(context)
    wp = ud.get("weekly_picker") or {}
    if not wp:
        await query.edit_message_text("\u0421\u0435\u0441\u0456\u044f \u0441\u0442\u0430\u043b\u0438\u0445 \u0437\u043c\u0456\u043d \u0437\u0430\u0441\u0442\u0430\u0440\u0456\u043b\u0430. \u041d\u0430\u0442\u0438\u0441\u043d\u0438 \U0001f4c5 \u0421\u0442\u0430\u043b\u0456 \u0437\u043c\u0456\u043d\u0438 \u0449\u0435 \u0440\u0430\u0437.")
        return
    data = query.data or ""
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    if action == "toggle":
        idx = int(parts[2])
        items = wp.get("items", [])
        if 0 <= idx < len(items):
            cur = items[idx].get("status", "none")
            items[idx]["status"] = "day" if cur == "none" else "night" if cur == "day" else "none"
        await query.edit_message_text(weekly_page_text(wp), reply_markup=weekly_keyboard(wp))
        return
    if action == "page":
        page_action = parts[2] if len(parts) > 2 else ""
        page = int(wp.get("page", 0))
        total_pages = max(1, (len(wp.get("items", [])) + WEEKLY_PAGE_SIZE - 1) // WEEKLY_PAGE_SIZE)
        if page_action == "next": wp["page"] = min(total_pages - 1, page + 1)
        if page_action == "prev": wp["page"] = max(0, page - 1)
        await query.edit_message_text(weekly_page_text(wp), reply_markup=weekly_keyboard(wp))
        return
    if action == "cancel":
        ud.pop("weekly_picker", None)
        await query.edit_message_text("\u274c \u0421\u0442\u0430\u043b\u0456 \u0437\u043c\u0456\u043d\u0438 \u0441\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e. \u041d\u0456\u0447\u043e\u0433\u043e \u043d\u0435 \u0437\u043c\u0456\u043d\u0435\u043d\u043e.")
        return
    if action == "save":
        await backup_everywhere(context, update.effective_chat.id, "pre_weekly_save")
        result = apply_weekly_picker(wp)
        await backup_everywhere(context, update.effective_chat.id, "after_weekly_save")
        ud.pop("weekly_picker", None)
        await query.edit_message_text(f"\u2705 \u0421\u0442\u0430\u043b\u0456 \u0437\u043c\u0456\u043d\u0438 \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e\n\u2600\ufe0f Day: {result['day']}\n\U0001f319 Night: {result['night']}")
        return

# ==============================
# INLINE DAY/NIGHT PICKER
# ==============================

ROSTER_PAGE_SIZE = 8

def roster_session(context):
    ud = st(context)
    ud.setdefault("roster_picker", {})
    return ud["roster_picker"]

def roster_status_symbol(status: str) -> str:
    if status == "day":
        return "\u2600\ufe0f"
    if status == "night":
        return "\U0001f319"
    return "\u2b1c"

def init_roster_picker(context, date_str: str):
    employees = sorted_active_employees_for_roster()
    rp = {
        "date": date_str,
        "page": 0,
        "items": [
            {
                "sap": e["sap"],
                "surname": e["surname"],
                "status": "none",
            }
            for e in employees
        ],
    }

    # Preload existing assignments for this date.
    shifts = read_shifts(force=True)
    by_sap = {}
    for r in shifts:
        if r["date"] == date_str and r.get("sap") and r["shift_type"] in {"day", "night"}:
            by_sap[r["sap"]] = r["shift_type"]

    for item in rp["items"]:
        if item["sap"] in by_sap:
            item["status"] = by_sap[item["sap"]]

    st(context)["roster_picker"] = rp
    return rp

def roster_counts(rp: dict):
    day = len([x for x in rp.get("items", []) if x.get("status") == "day"])
    night = len([x for x in rp.get("items", []) if x.get("status") == "night"])
    none = len([x for x in rp.get("items", []) if x.get("status") == "none"])
    return day, night, none

def roster_page_text(rp: dict) -> str:
    date = rp.get("date", "")
    items = rp.get("items", [])
    page = int(rp.get("page", 0))
    total_pages = max(1, (len(items) + ROSTER_PAGE_SIZE - 1) // ROSTER_PAGE_SIZE)
    day, night, none = roster_counts(rp)

    lines = [
        f"\U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night \u0437\u0430 {date}",
        f"\u0421\u0442\u043e\u0440\u0456\u043d\u043a\u0430 {page + 1}/{total_pages}",
        f"\u2600\ufe0f Day: {day} | \U0001f319 Night: {night} | \u2b1c \u041d\u0435 \u0432\u0438\u0431\u0440\u0430\u043d\u043e: {none}",
        "",
        "\u041d\u0430\u0442\u0438\u0441\u043a\u0430\u0439 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430, \u0449\u043e\u0431 \u043f\u0435\u0440\u0435\u043c\u0438\u043a\u0430\u0442\u0438:",
        "\u2b1c \u2192 \u2600\ufe0f \u2192 \U0001f319 \u2192 \u2b1c",
        "",
    ]

    start_i = page * ROSTER_PAGE_SIZE
    end_i = min(start_i + ROSTER_PAGE_SIZE, len(items))
    for i in range(start_i, end_i):
        item = items[i]
        lines.append(f"{i + 1}. {roster_status_symbol(item['status'])} {item['sap']} \u2014 {item['surname']}")

    return "\n".join(lines)

def roster_keyboard(rp: dict) -> InlineKeyboardMarkup:
    items = rp.get("items", [])
    page = int(rp.get("page", 0))
    total_pages = max(1, (len(items) + ROSTER_PAGE_SIZE - 1) // ROSTER_PAGE_SIZE)

    rows = []
    start_i = page * ROSTER_PAGE_SIZE
    end_i = min(start_i + ROSTER_PAGE_SIZE, len(items))

    for i in range(start_i, end_i):
        item = items[i]
        label = f"{roster_status_symbol(item['status'])} {i + 1}. {item['surname'][:22]}"
        rows.append([InlineKeyboardButton(label, callback_data=f"roster:toggle:{i}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("\u2b05\ufe0f \u041d\u0430\u0437\u0430\u0434", callback_data="roster:page:prev"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("\u27a1\ufe0f \u0414\u0430\u043b\u0456", callback_data="roster:page:next"))
    if nav:
        rows.append(nav)

    rows.append([
        InlineKeyboardButton("\u2705 \u0417\u0431\u0435\u0440\u0435\u0433\u0442\u0438", callback_data="roster:save"),
        InlineKeyboardButton("\u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438", callback_data="roster:cancel"),
    ])

    return InlineKeyboardMarkup(rows)

def apply_roster_picker_to_shifts(rp: dict) -> dict:
    date = rp.get("date", "")
    items = rp.get("items", [])

    day_saps = {x["sap"] for x in items if x.get("status") == "day"}
    night_saps = {x["sap"] for x in items if x.get("status") == "night"}
    selected_saps = day_saps | night_saps

    employees = {e["sap"]: e for e in read_employees(force=True) if e.get("sap")}
    old_rows = read_shifts(force=True)

    # Preserve existing HALA/group for same date+shift+sap.
    old_group = {}
    for r in old_rows:
        if r["date"] == date and r["shift_type"] in {"day", "night"} and r.get("sap"):
            old_group[(r["shift_type"], r["sap"])] = (r.get("hala", ""), r.get("group", ""))

    # Remove all day/night rows for this date. Then recreate from picker.
    kept = [
        r for r in old_rows
        if not (r["date"] == date and r["shift_type"] in {"day", "night"})
    ]

    new_rows = []
    for shift_type, saps in [("day", day_saps), ("night", night_saps)]:
        for sap in sorted(saps, key=lambda s: safe_lower(employees.get(s, {}).get("surname", ""))):
            emp = employees.get(sap)
            if not emp:
                continue
            hala, group = old_group.get((shift_type, sap), ("", ""))
            new_rows.append(ensure_shift_columns({
                "date": date,
                "shift_type": shift_type,
                "hala": hala,
                "group": group,
                "sap": sap,
                "surname": emp["surname"],
            }))

    write_shifts(kept + new_rows)
    return {"day": len(day_saps), "night": len(night_saps), "total": len(selected_saps)}

async def send_roster_picker(update: Update, context: ContextTypes.DEFAULT_TYPE, date_str: str):
    rp = init_roster_picker(context, date_str)
    await update.message.reply_text(
        roster_page_text(rp),
        reply_markup=roster_keyboard(rp)
    )

async def roster_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data or ""
    ud = st(context)
    rp = ud.get("roster_picker") or {}

    if not rp:
        await query.edit_message_text("\u0421\u0435\u0441\u0456\u044f \u0440\u043e\u0437\u043f\u043e\u0434\u0456\u043b\u0443 \u0437\u0430\u0441\u0442\u0430\u0440\u0456\u043b\u0430. \u041f\u043e\u0447\u043d\u0438 \u0449\u0435 \u0440\u0430\u0437: \U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night.")
        return

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""

    if action == "toggle":
        try:
            idx = int(parts[2])
        except Exception:
            return
        items = rp.get("items", [])
        if 0 <= idx < len(items):
            cur = items[idx].get("status", "none")
            items[idx]["status"] = "day" if cur == "none" else "night" if cur == "day" else "none"

        await query.edit_message_text(
            roster_page_text(rp),
            reply_markup=roster_keyboard(rp)
        )
        return

    if action == "page":
        page_action = parts[2] if len(parts) > 2 else ""
        page = int(rp.get("page", 0))
        total_pages = max(1, (len(rp.get("items", [])) + ROSTER_PAGE_SIZE - 1) // ROSTER_PAGE_SIZE)
        if page_action == "next":
            rp["page"] = min(total_pages - 1, page + 1)
        elif page_action == "prev":
            rp["page"] = max(0, page - 1)

        await query.edit_message_text(
            roster_page_text(rp),
            reply_markup=roster_keyboard(rp)
        )
        return

    if action == "cancel":
        ud.pop("roster_picker", None)
        await query.edit_message_text("\u274c \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night \u0441\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e. \u041d\u0456\u0447\u043e\u0433\u043e \u043d\u0435 \u0437\u043c\u0456\u043d\u0435\u043d\u043e.")
        return

    if action == "save":
        date = rp.get("date", "")
        chat_id = update.effective_chat.id
        await backup_everywhere(context, chat_id, "pre_inline_roster_save", date)
        result = apply_roster_picker_to_shifts(rp)
        await backup_everywhere(context, chat_id, "after_inline_roster_save", f"{date}: day {result['day']} night {result['night']}")

        ud["active_shift"] = {"date": date, "shift_type": "day"}
        ud.pop("roster_picker", None)

        await query.edit_message_text(
            f"\u2705 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e \u0437\u0430 {date}\n"
            f"\u2600\ufe0f Day: {result['day']}\n"
            f"\U0001f319 Night: {result['night']}\n\n"
            "\u0410\u043a\u0442\u0438\u0432\u043d\u0430 \u0437\u043c\u0456\u043d\u0430: day. \u0414\u0430\u043b\u0456 \u043c\u043e\u0436\u0435\u0448 \u043d\u0430\u0442\u0438\u0441\u043d\u0443\u0442\u0438 \U0001f9e9 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u043f\u043e \u0433\u0440\u0443\u043f\u0430\u0445."
        )
        return



# ==============================
# INLINE WORKPLACE / GROUP PICKER
# ==============================

WORKPLACE_PAGE_SIZE = 8

DEFAULT_WORKPLACES = [
    ("HALA 1", "G1"), ("HALA 1", "G2"), ("HALA 1", "G3"),
    ("HALA 2", "G1"), ("HALA 2", "G2"), ("HALA 2", "G3"),
    ("HALA 3", "G1"), ("HALA 3", "G2"), ("HALA 3", "G3"),
    ("HALA 4", "G1"), ("HALA 4", "G2"), ("HALA 4", "G3"),
]

def init_workplace_picker(context, active: dict):
    rows = shift_rows_for_active(active, force=True)
    rows = sorted(rows, key=lambda r: safe_lower(r.get("surname", "")))
    wp = {
        "date": active["date"],
        "shift_type": active["shift_type"],
        "page": 0,
        "items": [
            {
                "sap": r["sap"],
                "surname": r["surname"],
                "hala": r.get("hala", ""),
                "group": r.get("group", ""),
            }
            for r in rows
        ],
        "selected_idx": None,
    }
    st(context)["workplace_picker"] = wp
    return wp

def workplace_label(item: dict) -> str:
    if item.get("hala") or item.get("group"):
        return f"{item.get('hala','')}/{item.get('group','')}".strip("/")
    return "\u2b1c \u0431\u0435\u0437 \u0433\u0440\u0443\u043f\u0438"

def workplace_counts(wp: dict):
    grouped = len([x for x in wp.get("items", []) if x.get("hala") or x.get("group")])
    total = len(wp.get("items", []))
    return grouped, total - grouped, total

def workplace_page_text(wp: dict) -> str:
    items = wp.get("items", [])
    page = int(wp.get("page", 0))
    total_pages = max(1, (len(items) + WORKPLACE_PAGE_SIZE - 1) // WORKPLACE_PAGE_SIZE)
    grouped, no_group, total = workplace_counts(wp)

    lines = [
        f"\U0001f9e9 \u0420\u043e\u0431\u043e\u0447\u0456 \u043c\u0456\u0441\u0446\u044f {wp.get('date')} ({shift_type_label(wp.get('shift_type'))})",
        f"\u0421\u0442\u043e\u0440\u0456\u043d\u043a\u0430 {page + 1}/{total_pages}",
        f"\U0001f465 \u0412\u0441\u044c\u043e\u0433\u043e: {total} | \u2705 \u0412 \u0433\u0440\u0443\u043f\u0430\u0445: {grouped} | \u2b1c \u0411\u0435\u0437 \u0433\u0440\u0443\u043f\u0438: {no_group}",
        "",
        "\u041d\u0430\u0442\u0438\u0441\u043d\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430, \u043f\u043e\u0442\u0456\u043c \u043e\u0431\u0435\u0440\u0438 HALA/G:",
        "",
    ]

    start_i = page * WORKPLACE_PAGE_SIZE
    end_i = min(start_i + WORKPLACE_PAGE_SIZE, len(items))
    for i in range(start_i, end_i):
        item = items[i]
        lines.append(f"{i + 1}. {item['sap']} \u2014 {item['surname']} \u2014 {workplace_label(item)}")

    return "\n".join(lines)

def workplace_keyboard(wp: dict) -> InlineKeyboardMarkup:
    items = wp.get("items", [])
    page = int(wp.get("page", 0))
    total_pages = max(1, (len(items) + WORKPLACE_PAGE_SIZE - 1) // WORKPLACE_PAGE_SIZE)

    rows = []
    start_i = page * WORKPLACE_PAGE_SIZE
    end_i = min(start_i + WORKPLACE_PAGE_SIZE, len(items))

    for i in range(start_i, end_i):
        item = items[i]
        grp = workplace_label(item)
        label = f"{i + 1}. {item['surname'][:18]} \u2014 {grp}"
        rows.append([InlineKeyboardButton(label, callback_data=f"wp:choose:{i}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("\u2b05\ufe0f \u041d\u0430\u0437\u0430\u0434", callback_data="wp:page:prev"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("\u27a1\ufe0f \u0414\u0430\u043b\u0456", callback_data="wp:page:next"))
    if nav:
        rows.append(nav)

    rows.append([
        InlineKeyboardButton("\U0001f4e6 \u041e\u0433\u043b\u044f\u0434 \u0433\u0440\u0443\u043f", callback_data="wp:overview"),
        InlineKeyboardButton("\u2705 \u0413\u043e\u0442\u043e\u0432\u043e", callback_data="wp:done"),
    ])

    return InlineKeyboardMarkup(rows)

def workplace_select_text(wp: dict, idx: int) -> str:
    item = wp["items"][idx]
    return (
        f"\U0001f464 {item['sap']} \u2014 {item['surname']}\n"
        f"\u041f\u043e\u0442\u043e\u0447\u043d\u0435 \u043c\u0456\u0441\u0446\u0435: {workplace_label(item)}\n\n"
        "\u041a\u0443\u0434\u0438 \u0432\u0456\u0434\u043f\u0440\u0430\u0432\u0438\u0442\u0438?"
    )

def workplace_select_keyboard(idx: int) -> InlineKeyboardMarkup:
    rows = []
    for hala_num in range(1, 5):
        row = []
        for group_num in range(1, 4):
            row.append(InlineKeyboardButton(
                f"H{hala_num}/G{group_num}",
                callback_data=f"wp:set:{idx}:HALA {hala_num}:G{group_num}"
            ))
        rows.append(row)

    rows.append([
        InlineKeyboardButton("\u2b1c \u0411\u0435\u0437 \u0433\u0440\u0443\u043f\u0438", callback_data=f"wp:set:{idx}::"),
        InlineKeyboardButton("\u2b05\ufe0f \u0414\u043e \u0441\u043f\u0438\u0441\u043a\u0443", callback_data="wp:back:list"),
    ])
    return InlineKeyboardMarkup(rows)

def apply_workplace_to_shift(wp: dict, idx: int, hala: str, group: str):
    if idx < 0 or idx >= len(wp.get("items", [])):
        return False

    item = wp["items"][idx]
    item["hala"] = hala
    item["group"] = group

    all_rows = read_shifts(force=True)
    changed = False

    for r in all_rows:
        if (
            r["date"] == wp["date"]
            and r["shift_type"] == wp["shift_type"]
            and r.get("sap") == item["sap"]
        ):
            r["hala"] = hala
            r["group"] = group
            r["surname"] = item["surname"]
            changed = True

    if changed:
        write_shifts(all_rows)
    return changed

async def send_workplace_picker(update: Update, context: ContextTypes.DEFAULT_TYPE, active: dict):
    wp = init_workplace_picker(context, active)
    if not wp.get("items"):
        await update.message.reply_text("\u0423 \u0446\u0456\u0439 \u0437\u043c\u0456\u043d\u0456 \u0449\u0435 \u043d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432.")
        return
    await update.message.reply_text(workplace_page_text(wp), reply_markup=workplace_keyboard(wp))

async def workplace_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    ud = st(context)
    wp = ud.get("workplace_picker") or {}
    if not wp:
        await query.edit_message_text("\u0421\u0435\u0441\u0456\u044f \u0440\u043e\u0431\u043e\u0447\u0438\u0445 \u043c\u0456\u0441\u0446\u044c \u0437\u0430\u0441\u0442\u0430\u0440\u0456\u043b\u0430. \u041d\u0430\u0442\u0438\u0441\u043d\u0438 \U0001f9e9 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u043f\u043e \u0433\u0440\u0443\u043f\u0430\u0445 \u0449\u0435 \u0440\u0430\u0437.")
        return

    data = query.data or ""
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""

    if action == "choose":
        idx = int(parts[2])
        wp["selected_idx"] = idx
        await query.edit_message_text(
            workplace_select_text(wp, idx),
            reply_markup=workplace_select_keyboard(idx)
        )
        return

    if action == "set":
        idx = int(parts[2])
        hala = parts[3] if len(parts) > 3 else ""
        group = parts[4] if len(parts) > 4 else ""

        apply_workplace_to_shift(wp, idx, hala, group)

        await query.edit_message_text(
            workplace_page_text(wp),
            reply_markup=workplace_keyboard(wp)
        )
        return

    if action == "back":
        await query.edit_message_text(
            workplace_page_text(wp),
            reply_markup=workplace_keyboard(wp)
        )
        return

    if action == "page":
        page_action = parts[2] if len(parts) > 2 else ""
        page = int(wp.get("page", 0))
        total_pages = max(1, (len(wp.get("items", [])) + WORKPLACE_PAGE_SIZE - 1) // WORKPLACE_PAGE_SIZE)
        if page_action == "next":
            wp["page"] = min(total_pages - 1, page + 1)
        elif page_action == "prev":
            wp["page"] = max(0, page - 1)

        await query.edit_message_text(
            workplace_page_text(wp),
            reply_markup=workplace_keyboard(wp)
        )
        return

    if action == "overview":
        active = {"date": wp["date"], "shift_type": wp["shift_type"]}
        await query.edit_message_text(
            format_groups_overview(active),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("\u2b05\ufe0f \u0414\u043e \u0441\u043f\u0438\u0441\u043a\u0443", callback_data="wp:back:list")]])
        )
        return

    if action == "done":
        active = {"date": wp["date"], "shift_type": wp["shift_type"]}
        ud.pop("workplace_picker", None)
        await query.edit_message_text(
            "\u2705 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u043f\u043e \u0440\u043e\u0431\u043e\u0447\u0438\u0445 \u043c\u0456\u0441\u0446\u044f\u0445 \u0437\u0430\u0432\u0435\u0440\u0448\u0435\u043d\u043e.\n\n" + format_groups_overview(active)
        )
        return


# ==============================
# STATE PER USER
# ==============================

def st(context):
    ud = context.user_data
    ud.setdefault("mode", None)
    ud.setdefault("tmp", {})
    ud.setdefault("menu", "main")
    ud.setdefault("active_shift", None)
    return ud

def reset_state(context):
    ud = st(context)
    ud["mode"] = None
    ud["tmp"] = {}

def set_menu(context, menu):
    st(context)["menu"] = menu

def is_cancel(text):
    return safe_lower(text) in {safe_lower(BTN_CANCEL), "cancel", "\u0441\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438"}

async def show_main_menu(update, context, text="\u041e\u0431\u0435\u0440\u0438 \u0434\u0456\u044e \U0001f447"):
    await update.message.reply_text(text, reply_markup=_admin_main_kb(context, update))

async def show_employee_menu(update, context, text="\u041c\u0435\u043d\u044e: \u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a \U0001f447"):
    await update.message.reply_text(text, reply_markup=EMPLOYEE_KB)

async def show_work_menu(update, context, text="\u041c\u0435\u043d\u044e: \u041e\u0440\u0433\u0430\u043d\u0456\u0437\u0430\u0446\u0456\u044f \u0440\u043e\u0431\u043e\u0442\u0438 \U0001f447"):
    await update.message.reply_text(text, reply_markup=WORK_KB)

def weekly_weekday_kb():
    return ReplyKeyboardMarkup([["\U0001f4c5 \u041f\u043d", "\U0001f4c5 \u0412\u0442", "\U0001f4c5 \u0421\u0440"], ["\U0001f4c5 \u0427\u0442", "\U0001f4c5 \u041f\u0442", "\U0001f4c5 \u0421\u0431"], ["\U0001f4c5 \u041d\u0434"], [BTN_CANCEL]], resize_keyboard=True)

# ==============================
# COMMANDS
# ==============================

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    reset_state(context)
    set_menu(context, "main")
    await show_main_menu(update, context, "\u0413\u043e\u0442\u043e\u0432\u043e \u2705")

async def cmd_chatid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"chat_id = {update.effective_chat.id}")


async def cmd_paths(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "\U0001f4c1 \u041f\u043e\u0442\u043e\u0447\u043d\u0456 \u0448\u043b\u044f\u0445\u0438 \u0431\u0430\u0437\u0438:\n\n"
        f"DATA_DIR: {DATA_DIR}\n"
        f"employees: {EMPLOYEES_DB_PATH}\n"
        f"local_data: {OLD_LOCAL_DB_PATH}\n"
        f"shifts: {SHIFTS_DB_PATH}\n"
        f"performance: {PERF_DB_PATH}\n"
        f"summary: {SHIFT_SUMMARY_DB_PATH}\n"
        f"backups: {BACKUP_DIR}"
    )
    await update.message.reply_text(msg)

async def cmd_ocrtest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sample = " ".join(context.args) if context.args else ""
    if not sample:
        await update.message.reply_text(
            "\u0412\u0441\u0442\u0430\u0432 \u043f\u0456\u0441\u043b\u044f \u043a\u043e\u043c\u0430\u043d\u0434\u0438 \u0442\u0435\u043a\u0441\u0442 \u0434\u043b\u044f \u0442\u0435\u0441\u0442\u0443. \u041d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434:\n"
            "/ocrtest 156,44% 51009998 135,68% 51010667"
        )
        return
    parsed = parse_sap_percent_from_text(sample)
    if not parsed:
        await update.message.reply_text("\u041d\u0456\u0447\u043e\u0433\u043e \u043d\u0435 \u0440\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u043d\u043e.")
        return
    lines = [f"{x['sap']} - {fmt_percent(x['percent'])}%" for x in parsed]
    await update.message.reply_text("\u0420\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u043d\u043e:\n" + "\n".join(lines[:50]))


# ==============================
# EMPLOYEE FLOW
# ==============================

async def employee_flow(update, context, text):
    ud = st(context)
    rows = read_employees()

    if ud["mode"] == "add_wait_sap":
        if not re.fullmatch(r"\d{6,12}", text):
            await update.message.reply_text("SAP \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 \u0442\u0456\u043b\u044c\u043a\u0438 \u0446\u0438\u0444\u0440\u0438, \u043d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434 51011071.")
            return
        if employee_by_sap(rows, text):
            await update.message.reply_text("\u274c \u0422\u0430\u043a\u0438\u0439 SAP \u0432\u0436\u0435 \u0454 \u0432 \u0431\u0430\u0437\u0456.")
            return
        ud["tmp"]["sap"] = text
        ud["mode"] = "add_wait_surname"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0435 \u0442\u0430 \u0456\u043c'\u044f:")
        return

    if ud["mode"] == "add_wait_surname":
        ud["tmp"]["surname"] = text.upper()
        ud["mode"] = "add_wait_locker"
        await update.message.reply_text("\u0428\u0430\u0444\u043a\u0430 \u0430\u0431\u043e '-' \u044f\u043a\u0449\u043e \u043d\u0435\u043c\u0430\u0454:")
        return

    if ud["mode"] == "add_wait_locker":
        ud["tmp"]["locker"] = "" if text == "-" else text
        ud["mode"] = "add_wait_knife"
        await update.message.reply_text("\u041d\u0456\u0436: 1/2 = \u0454, 0 = \u043d\u0435\u043c\u0430\u0454", reply_markup=ReplyKeyboardMarkup([["1", "2", "0"], [BTN_CANCEL]], resize_keyboard=True))
        return

    if ud["mode"] == "add_wait_knife":
        if text not in {"0", "1", "2"}:
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 1, 2 \u0430\u0431\u043e 0.")
            return
        ud["tmp"]["knife"] = text
        ud["mode"] = "add_wait_shoe_size"
        await update.message.reply_text("\u0420\u043e\u0437\u043c\u0456\u0440 \u0432\u0437\u0443\u0442\u0442\u044f \u0430\u0431\u043e '-' \u044f\u043a\u0449\u043e \u043d\u0435 \u0432\u043a\u0430\u0437\u0430\u043d\u043e:")
        return

    if ud["mode"] == "add_wait_shoe_size":
        ud["tmp"]["shoe_size"] = "" if text == "-" else text
        ud["mode"] = "add_wait_shoe_type"
        await update.message.reply_text("\u0412\u0437\u0443\u0442\u0442\u044f: own = \u0441\u0432\u043e\u0454, agency = \u0432\u0438\u0434\u0430\u043d\u043e \u0430\u0433\u0435\u043d\u0446\u0456\u0454\u044e, unknown = \u043d\u0435 \u0432\u043a\u0430\u0437\u0430\u043d\u043e",
                                        reply_markup=ReplyKeyboardMarkup([["own", "agency", "unknown"], [BTN_CANCEL]], resize_keyboard=True))
        return

    if ud["mode"] == "add_wait_shoe_type":
        if safe_lower(text) not in {"own", "agency", "unknown"}:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 own / agency / unknown.")
            return
        ud["tmp"]["shoe_type"] = safe_lower(text)
        new_emp = ensure_employee_columns(ud["tmp"])
        write_employees(upsert_employee(rows, new_emp))
        await backup_everywhere(context, update.effective_chat.id, "add_employee", emp_display(new_emp))
        reset_state(context)
        await show_employee_menu(update, context, f"\u2705 \u0414\u043e\u0434\u0430\u043d\u043e:\n{emp_display(new_emp)}")
        return

    if ud["mode"] == "card_wait_query":
        matches = find_employees(rows, text)
        if not matches:
            reset_state(context)
            await show_employee_menu(update, context, "\u274c \u041d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e.")
            return
        if len(matches) > 1:
            await update.message.reply_text("\u0417\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430. \u0412\u0432\u0435\u0434\u0438 \u0442\u043e\u0447\u043d\u0456\u0448\u0435 \u0430\u0431\u043e SAP:\n\n" + "\n".join(emp_display(x) for x in matches[:20]))
            return
        reset_state(context)
        await update.message.reply_text(format_employee_card(matches[0], read_perf(force=True)), reply_markup=EMPLOYEE_KB)
        return

    if ud["mode"] == "edit_wait_query":
        matches = find_employees(rows, text)
        if not matches:
            reset_state(context)
            await show_employee_menu(update, context, "\u274c \u041d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e.")
            return
        if len(matches) > 1:
            await update.message.reply_text("\u0417\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430. \u0412\u0432\u0435\u0434\u0438 \u0442\u043e\u0447\u043d\u0456\u0448\u0435 \u0430\u0431\u043e SAP:\n\n" + "\n".join(emp_display(x) for x in matches[:20]))
            return
        emp = matches[0]
        ud["tmp"]["old_sap"] = emp.get("sap", "")
        ud["tmp"]["old_surname"] = emp.get("surname", "")
        ud["tmp"]["sap"] = emp.get("sap", "")
        ud["mode"] = "edit_wait_sap"
        await update.message.reply_text("\u041d\u043e\u0432\u0438\u0439 SAP \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d / \u044f\u043a\u0449\u043e \u043d\u0435\u043c\u0430\u0454 SAP \u2014 \u0432\u0432\u0435\u0434\u0438 \u043d\u043e\u043c\u0435\u0440:")
        return

    if ud["mode"] == "edit_wait_sap":
        if text != "-":
            if not re.fullmatch(r"\d{6,12}", text):
                await update.message.reply_text("SAP \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 \u0442\u0456\u043b\u044c\u043a\u0438 \u0446\u0438\u0444\u0440\u0438, \u043d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434 51011071.")
                return
            # prevent duplicate SAP on another worker
            for e in rows:
                if e.get("sap") == text and canonical_name_key(e.get("surname","")) != canonical_name_key(ud["tmp"].get("old_surname","")):
                    await update.message.reply_text("\u274c \u0422\u0430\u043a\u0438\u0439 SAP \u0432\u0436\u0435 \u0454 \u0432 \u0456\u043d\u0448\u043e\u0433\u043e \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430.")
                    return
            ud["tmp"]["sap"] = text
        ud["mode"] = "edit_wait_surname"
        await update.message.reply_text("\u041d\u043e\u0432\u0435 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0435 \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d:")
        return

    if ud["mode"] == "edit_wait_surname":
        ud["tmp"]["surname"] = ud["tmp"].get("old_surname", "") if text == "-" else text.upper()
        ud["mode"] = "edit_wait_locker"
        await update.message.reply_text("\u041d\u043e\u0432\u0430 \u0448\u0430\u0444\u043a\u0430 \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d:")
        return

    if ud["mode"] == "edit_wait_locker":
        ud["tmp"]["locker"] = "" if text == "-" else text
        ud["tmp"]["locker_keep"] = text == "-"
        ud["mode"] = "edit_wait_knife"
        await update.message.reply_text("\u041d\u0456\u0436: 1/2/0 \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d", reply_markup=ReplyKeyboardMarkup([["1", "2", "0", "-"], [BTN_CANCEL]], resize_keyboard=True))
        return

    if ud["mode"] == "edit_wait_knife":
        if text not in {"0", "1", "2", "-"}:
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 1, 2, 0 \u0430\u0431\u043e '-'.")
            return
        ud["tmp"]["knife"] = "" if text == "-" else text
        ud["mode"] = "edit_wait_shoe_size"
        await update.message.reply_text("\u0420\u043e\u0437\u043c\u0456\u0440 \u0432\u0437\u0443\u0442\u0442\u044f \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d:")
        return

    if ud["mode"] == "edit_wait_shoe_size":
        ud["tmp"]["shoe_size"] = "" if text == "-" else text
        ud["mode"] = "edit_wait_shoe_type"
        await update.message.reply_text("\u0412\u0437\u0443\u0442\u0442\u044f: own / agency / unknown \u0430\u0431\u043e '-' \u0431\u0435\u0437 \u0437\u043c\u0456\u043d",
                                        reply_markup=ReplyKeyboardMarkup([["own", "agency", "unknown", "-"], [BTN_CANCEL]], resize_keyboard=True))
        return

    if ud["mode"] == "edit_wait_shoe_type":
        if safe_lower(text) not in {"own", "agency", "unknown", "-"}:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 own / agency / unknown \u0430\u0431\u043e '-'.")
            return
        emp = {"sap": ud["tmp"].get("sap", ""), "_old_surname": ud["tmp"].get("old_surname", "")}
        for k in ["surname", "knife", "shoe_size"]:
            if ud["tmp"].get(k):
                emp[k] = ud["tmp"][k]
        if not ud["tmp"].get("locker_keep") and "locker" in ud["tmp"]:
            emp["locker"] = ud["tmp"]["locker"]
        if text != "-":
            emp["shoe_type"] = safe_lower(text)

        rows2 = upsert_employee(rows, emp)
        write_employees(rows2)

        shift_m, perf_m = migrate_rows_surname_to_sap()

        await backup_everywhere(context, update.effective_chat.id, "edit_employee", f"SAP {emp.get('sap','')}")
        reset_state(context)
        await show_employee_menu(update, context, f"\u2705 \u0417\u043c\u0456\u043d\u0438 \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e.\n\u041e\u043d\u043e\u0432\u043b\u0435\u043d\u043e \u0441\u0442\u0430\u0440\u0456 \u0437\u0430\u043f\u0438\u0441\u0438: \u0437\u043c\u0456\u043d\u0438 {shift_m}, \u043f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u0456\u0441\u0442\u044c {perf_m}")
        return

    if ud["mode"] == "inactive_archive_wait_query":
        candidates = inactive_employee_candidates(rows, read_shifts(force=True))
        if not candidates:
            reset_state(context); await show_employee_menu(update, context, "\u2705 \u0421\u043f\u0438\u0441\u043e\u043a \u043d\u0435\u0430\u043a\u0442\u0438\u0432\u043d\u0438\u0445 \u0443\u0436\u0435 \u043f\u043e\u0440\u043e\u0436\u043d\u0456\u0439."); return
        chosen=None; raw=normalize_text(text)
        if raw.isdigit() and 1 <= int(raw) <= len(candidates): chosen=candidates[int(raw)-1]["employee"]
        else:
            q=safe_lower(raw); matches=[]
            for item in candidates:
                e=item["employee"]
                if raw==normalize_text(e.get("sap","")) or (q and q in safe_lower(e.get("surname",""))): matches.append(e)
            if len(matches)==1: chosen=matches[0]
            elif len(matches)>1: await update.message.reply_text("\u0417\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430. \u0412\u0432\u0435\u0434\u0438 \u043d\u043e\u043c\u0435\u0440 \u0437\u0456 \u0441\u043f\u0438\u0441\u043a\u0443 \u0430\u0431\u043e \u0442\u043e\u0447\u043d\u0438\u0439 SAP."); return
        if not chosen: await update.message.reply_text("\u041d\u0435 \u0437\u043d\u0430\u0439\u0448\u043e\u0432 \u0443 \u0441\u043f\u0438\u0441\u043a\u0443 \u043d\u0435\u0430\u043a\u0442\u0438\u0432\u043d\u0438\u0445. \u0412\u0432\u0435\u0434\u0438 \u043d\u043e\u043c\u0435\u0440, SAP \u0430\u0431\u043e \u0442\u043e\u0447\u043d\u0456\u0448\u0435 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0435."); return
        new_rows,changed=set_employee_inactive(rows,chosen)
        if changed:
            write_employees(new_rows); await backup_everywhere(context, update.effective_chat.id, "archive_inactive_employee", emp_display(chosen))
        reset_state(context); await show_employee_menu(update, context, f"\U0001f4e6 \u041f\u0435\u0440\u0435\u043d\u0435\u0441\u0435\u043d\u043e \u0432 inactive:\n{emp_display(chosen)}\n\n\u0406\u0441\u0442\u043e\u0440\u0456\u044f \u0437\u043c\u0456\u043d \u0456 % \u043d\u0435 \u0432\u0438\u0434\u0430\u043b\u0435\u043d\u0430."); return

    if ud["mode"] == "delete_wait_query":
        matches = find_employees(rows, text)
        if not matches:
            reset_state(context)
            await show_employee_menu(update, context, "\u274c \u041d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e.")
            return
        if len(matches) > 1:
            await update.message.reply_text("\u0417\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430. \u0412\u0432\u0435\u0434\u0438 \u0442\u043e\u0447\u043d\u0456\u0448\u0435 \u0430\u0431\u043e SAP:\n\n" + "\n".join(emp_display(x) for x in matches[:20]))
            return
        deleted = matches[0]
        if deleted.get("sap"):
            write_employees([r for r in rows if r.get("sap") != deleted["sap"]])
        else:
            write_employees([r for r in rows if canonical_name_key(r.get("surname","")) != canonical_name_key(deleted.get("surname",""))])
        await backup_everywhere(context, update.effective_chat.id, "delete_employee", emp_display(deleted))
        reset_state(context)
        await show_employee_menu(update, context, f"\U0001f5d1\ufe0f \u0412\u0438\u0434\u0430\u043b\u0435\u043d\u043e:\n{emp_display(deleted)}")
        return

# ==============================
# WORK FLOW
# ==============================

async def work_flow(update, context, text):
    ud = st(context)
    employees = read_employees()
    shifts = read_shifts()
    perf = read_perf()

    if ud["mode"] == "work_create_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "work_create_type"
        await update.message.reply_text("\u0422\u0438\u043f \u0437\u043c\u0456\u043d\u0438:", reply_markup=shift_type_kb())
        return

    if ud["mode"] == "work_create_type":
        typ = normalize_shift_type(text)
        if not typ:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 day \u0430\u0431\u043e night.", reply_markup=shift_type_kb())
            return
        date = ud["tmp"]["date"]
        ud["active_shift"] = {"date": date, "shift_type": typ}
        reset_state(context)
        msg = f"\u2705 \u0410\u043a\u0442\u0438\u0432\u043d\u0430 \u0437\u043c\u0456\u043d\u0430: {date} ({shift_type_label(typ)})"
        msg += "\n\n\u0422\u0435\u043f\u0435\u0440 \u043d\u0430\u0442\u0438\u0441\u043d\u0438 \u2795 \u0414\u043e\u0434\u0430\u0442\u0438 \u0441\u043f\u0438\u0441\u043e\u043a \u0443 \u0437\u043c\u0456\u043d\u0443 \u0442\u0430 \u0432\u0441\u0442\u0430\u0432 \u0443\u0441\u0456\u0445 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0446\u0456\u0454\u0457 \u0437\u043c\u0456\u043d\u0438 \u043e\u0434\u043d\u0438\u043c \u0441\u043f\u0438\u0441\u043a\u043e\u043c."
        await show_work_menu(update, context, msg)
        return

    if ud["mode"] == "work_show_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "work_show_type"
        await update.message.reply_text("\u0422\u0438\u043f \u0437\u043c\u0456\u043d\u0438:", reply_markup=shift_type_kb())
        return

    if ud["mode"] == "work_show_type":
        typ = normalize_shift_type(text)
        if not typ:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 day \u0430\u0431\u043e night.")
            return
        date = ud["tmp"]["date"]
        ud["active_shift"] = {"date": date, "shift_type": typ}
        reset_state(context)
        await update.message.reply_text(format_shift(date, typ, read_shifts(True), read_perf(True), read_summary(True)), reply_markup=WORK_KB)
        return

    if ud["mode"] == "split_wait_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return

        reset_state(context)
        await send_roster_picker(update, context, date)
        return

    if ud["mode"] == "split_wait_day_numbers":
        date = ud["tmp"].get("date")
        employees = sorted_active_employees_for_roster()
        selected = parse_number_selection(text, len(employees))
        if not selected:
            await update.message.reply_text("\u041d\u0435 \u0431\u0430\u0447\u0443 \u043d\u043e\u043c\u0435\u0440\u0456\u0432. \u041f\u0440\u0438\u043a\u043b\u0430\u0434: 1,2,5-9")
            return

        ud["tmp"]["day_indexes"] = selected
        ud["mode"] = "split_wait_night_numbers"

        await update.message.reply_text(
            format_all_employees_numbered_for_roster(date)
            + f"\n\n\u2705 Day \u0432\u0438\u0431\u0440\u0430\u043d\u043e: {len(selected)}"
            + "\n\u0422\u0435\u043f\u0435\u0440 \u0432\u0432\u0435\u0434\u0438 \u043d\u043e\u043c\u0435\u0440\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0434\u043b\u044f \u041d\u0406\u0427\u041d\u041e\u0407 \u0437\u043c\u0456\u043d\u0438 night:"
            + "\n\u042f\u043a\u0449\u043e \u043d\u0456\u0447\u043d\u043e\u0457 \u043d\u0435\u043c\u0430\u0454 \u2014 \u0432\u0432\u0435\u0434\u0438 0.",
            reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
        )
        return

    if ud["mode"] == "split_wait_night_numbers":
        date = ud["tmp"].get("date")
        employees = sorted_active_employees_for_roster()

        if normalize_text(text) in {"0", "-", "\u043d\u0435\u043c\u0430", "\u043d\u0435\u043c\u0430\u0454"}:
            night_selected = []
        else:
            night_selected = parse_number_selection(text, len(employees))
            if not night_selected:
                await update.message.reply_text("\u041d\u0435 \u0431\u0430\u0447\u0443 \u043d\u043e\u043c\u0435\u0440\u0456\u0432. \u041f\u0440\u0438\u043a\u043b\u0430\u0434: 1,2,5-9 \u0430\u0431\u043e 0 \u044f\u043a\u0449\u043e \u043d\u0456\u0447\u043d\u043e\u0457 \u043d\u0435\u043c\u0430\u0454.")
                return

        day_selected = ud["tmp"].get("day_indexes", [])

        # Remove duplicates from night if someone was selected for day.
        day_set = set(day_selected)
        night_selected_clean = [i for i in night_selected if i not in day_set]
        duplicates = len(night_selected) - len(night_selected_clean)

        await backup_everywhere(context, update.effective_chat.id, "pre_split_day_night", f"{date}")

        day_result = set_shift_members_for_date(date, "day", day_selected)
        night_result = set_shift_members_for_date(date, "night", night_selected_clean)

        await backup_everywhere(context, update.effective_chat.id, "after_split_day_night", f"{date}: day {day_result['selected']} night {night_result['selected']}")

        ud["active_shift"] = {"date": date, "shift_type": "day"}
        reset_state(context)

        msg = (
            f"\u2705 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night \u0441\u0442\u0432\u043e\u0440\u0435\u043d\u043e \u0437\u0430 {date}\n\n"
            f"\u0414\u0435\u043d\u043d\u0430 \u0437\u043c\u0456\u043d\u0430: {day_result['selected']}\n"
            f"\u041d\u0456\u0447\u043d\u0430 \u0437\u043c\u0456\u043d\u0430: {night_result['selected']}\n"
        )
        if duplicates:
            msg += f"\n\u26a0\ufe0f {duplicates} \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u0431\u0443\u043b\u0438 \u0432\u0438\u0431\u0440\u0430\u043d\u0456 \u0456 \u0432 day, \u0456 \u0432 night \u2014 \u0437\u0430\u043b\u0438\u0448\u0438\u0432 \u0443 day."

        msg += "\n\n\u0410\u043a\u0442\u0438\u0432\u043d\u0430 \u0437\u043c\u0456\u043d\u0430 \u0437\u0430\u0440\u0430\u0437: day.\n\u0414\u0430\u043b\u0456 \u043c\u043e\u0436\u0435\u0448 \u043d\u0430\u0442\u0438\u0441\u043d\u0443\u0442\u0438 \U0001f9e9 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b \u043f\u043e \u0433\u0440\u0443\u043f\u0430\u0445."
        await show_work_menu(update, context, msg)
        return

    if ud["mode"] == "weekly_wait_weekday":
        weekday_text = safe_lower(text.replace("\U0001f4c5", ""))
        mapping = {
            "\u043f\u043d": "0", "\u043f\u043e\u043d\u0435\u0434\u0456\u043b\u043e\u043a": "0", "monday": "0", "0": "0",
            "\u0432\u0442": "1", "\u0432\u0456\u0432\u0442\u043e\u0440\u043e\u043a": "1", "tuesday": "1", "1": "1",
            "\u0441\u0440": "2", "\u0441\u0435\u0440\u0435\u0434\u0430": "2", "wednesday": "2", "2": "2",
            "\u0447\u0442": "3", "\u0447\u0435\u0442\u0432\u0435\u0440": "3", "thursday": "3", "3": "3",
            "\u043f\u0442": "4", "\u043f\u02bc\u044f\u0442\u043d\u0438\u0446\u044f": "4", "\u043f\u044f\u0442\u043d\u0438\u0446\u044f": "4", "friday": "4", "4": "4",
            "\u0441\u0431": "5", "\u0441\u0443\u0431\u043e\u0442\u0430": "5", "saturday": "5", "5": "5",
            "\u043d\u0434": "6", "\u043d\u0435\u0434\u0456\u043b\u044f": "6", "sunday": "6", "6": "6",
        }
        weekday = mapping.get(weekday_text)
        if weekday is None:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0435\u043d\u044c \u0442\u0438\u0436\u043d\u044f \u043a\u043d\u043e\u043f\u043a\u043e\u044e.", reply_markup=weekly_weekday_kb())
            return
        reset_state(context)
        wp = init_weekly_picker(context, weekday)
        await update.message.reply_text(weekly_page_text(wp), reply_markup=weekly_keyboard(wp))
        return

    if ud["mode"] == "shift_add_list_wait_text":
        active = ud.get("active_shift")
        if not active:
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443.")
            return

        lines = [normalize_text(x) for x in (update.message.text or "").splitlines() if normalize_text(x)]
        if not lines:
            await update.message.reply_text("\u0412\u0441\u0442\u0430\u0432 \u0441\u043f\u0438\u0441\u043e\u043a \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432, \u043a\u043e\u0436\u0435\u043d \u0437 \u043d\u043e\u0432\u043e\u0433\u043e \u0440\u044f\u0434\u043a\u0430.")
            return

        result = add_workers_to_shift_unassigned(active, lines, employees, "")
        await backup_everywhere(context, update.effective_chat.id, "shift_add_list", f"{active['date']} {active['shift_type']} +{result['added']}")
        reset_state(context)

        msg = f"\u2705 \u0414\u043e\u0434\u0430\u043d\u043e \u0443 {shift_type_label(active['shift_type'])} \u0437\u043c\u0456\u043d\u0443: {result['added']}"
        if result["already"]:
            msg += f"\n\n\u2139\ufe0f \u0412\u0436\u0435 \u0431\u0443\u043b\u0438 \u0443 \u0437\u043c\u0456\u043d\u0456: {len(result['already'])}"
        if result["missing"]:
            msg += "\n\n\u26a0\ufe0f \u041d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e:\n" + "\n".join(result["missing"][:25])
        if result["ambiguous"]:
            msg += "\n\n\u26a0\ufe0f \u0417\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430 \u0432\u0430\u0440\u0456\u0430\u043d\u0442\u0456\u0432, \u0443\u0442\u043e\u0447\u043d\u0438 SAP:\n" + "\n".join(result["ambiguous"][:15])

        msg += "\n\n\u0421\u043f\u0438\u0441\u043e\u043a \u0437\u043c\u0456\u043d\u0438 \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e. \u0414\u043b\u044f \u0434\u0440\u0443\u0433\u043e\u0457 \u0437\u043c\u0456\u043d\u0438 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 Day \u0430\u0431\u043e Night \u0456 \u0434\u043e\u0434\u0430\u0439 \u0457\u0457 \u0441\u043f\u0438\u0441\u043e\u043a."
        await show_work_menu(update, context, msg)
        return

    if ud["mode"] == "dispatch_wait_group":
        active = ud.get("active_shift")
        if not active:
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443.")
            return

        group_text = normalize_text(text).upper()
        if not group_text:
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u0433\u0440\u0443\u043f\u0443, \u043d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434 HALA 2/G1 \u0430\u0431\u043e G1.")
            return

        hala = ""
        group = group_text

        m = re.match(r"^(HALA\s*[1-4])\s*/\s*(.+)$", group_text)
        if m:
            hala = normalize_text(m.group(1)).replace("HALA", "HALA ")
            hala = re.sub(r"\s+", " ", hala)
            group = normalize_text(m.group(2)).upper()
        elif group_text in {"HALA 1", "HALA 2", "HALA 3", "HALA 4"}:
            hala = group_text
            group = "G1"

        ud["tmp"]["dispatch_hala"] = hala
        ud["tmp"]["dispatch_group"] = group
        ud["mode"] = "dispatch_wait_numbers"

        await update.message.reply_text(
            format_shift_workers_numbered(active)
            + "\n\n\u0412\u0432\u0435\u0434\u0438 \u043d\u043e\u043c\u0435\u0440\u0438 \u0434\u043b\u044f \u0433\u0440\u0443\u043f\u0438 "
            + f"{(hala + '/' if hala else '')}{group}\n"
            + "\u041f\u0440\u0438\u043a\u043b\u0430\u0434: 1,2,5-9",
            reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
        )
        return

    if ud["mode"] == "dispatch_wait_numbers":
        active = ud.get("active_shift")
        if not active:
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443.")
            return

        rows = shift_rows_for_active(active, force=True)
        if not rows:
            reset_state(context)
            await show_work_menu(update, context, "\u0423 \u0437\u043c\u0456\u043d\u0456 \u043d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432.")
            return

        selected = parse_number_selection(text, len(rows))
        if not selected:
            await update.message.reply_text("\u041d\u0435 \u0431\u0430\u0447\u0443 \u043d\u043e\u043c\u0435\u0440\u0456\u0432. \u041f\u0440\u0438\u043a\u043b\u0430\u0434: 1,2,5-9")
            return

        hala = ud["tmp"].get("dispatch_hala", "")
        group = ud["tmp"].get("dispatch_group", "")
        moved = move_selected_workers_to_group(active, selected, hala, group)

        await backup_everywhere(context, update.effective_chat.id, "dispatch_group", f"{active['date']} {active['shift_type']} {hala}/{group} moved {moved}")
        reset_state(context)

        await show_work_menu(
            update,
            context,
            f"\u2705 \u041f\u0435\u0440\u0435\u043d\u0435\u0441\u0435\u043d\u043e \u0432 {(hala + '/' if hala else '')}{group}: {moved}\n\n"
            + format_groups_overview(active)
        )
        return

    if ud["mode"] == "work_add_hala":
        hala = normalize_text(text)
        if hala not in {"HALA 1", "HALA 2", "HALA 3", "HALA 4"}:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 HALA 1\u20134.", reply_markup=hala_kb())
            return
        ud["tmp"]["hala"] = hala
        ud["mode"] = "work_add_group"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u0433\u0440\u0443\u043f\u0443/\u0440\u043e\u0431\u043e\u0447\u0435 \u043c\u0456\u0441\u0446\u0435, \u043d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434 G1 \u0430\u0431\u043e LINIA 2:", reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True))
        return

    if ud["mode"] == "work_add_group":
        ud["tmp"]["group"] = text
        ud["mode"] = "work_add_list"
        await update.message.reply_text("\u0412\u0441\u0442\u0430\u0432 \u0441\u043f\u0438\u0441\u043e\u043a SAP \u0430\u0431\u043e SAP - PRIZVYSHCHE IMIA, \u043a\u043e\u0436\u0435\u043d \u0437 \u043d\u043e\u0432\u043e\u0433\u043e \u0440\u044f\u0434\u043a\u0430:")
        return

    if ud["mode"] == "work_add_list":
        active = ud.get("active_shift")
        if not active:
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443.")
            return
        emp_by_sap, emp_by_name = build_employee_lookup(employees)
        lines = [normalize_text(x) for x in (update.message.text or "").splitlines() if normalize_text(x)]
        added, moved, missing, ambiguous = 0, 0, [], []
        rows = read_shifts(True)

        for line in lines:
            parsed = parse_sap_name_line(line)

            emp = None
            if parsed:
                sap = parsed[0]
                emp = emp_by_sap.get(sap)
            elif re.fullmatch(r"\d{6,12}", line):
                sap = line
                emp = emp_by_sap.get(sap)
            else:
                # allow pure surname/name input
                key = canonical_name_key(line.upper())
                emp = emp_by_name.get(key)
                if not emp:
                    # partial search fallback
                    candidates = [e for e in employees if key in canonical_name_key(e.get("surname", ""))]
                    if len(candidates) == 1:
                        emp = candidates[0]
                    elif len(candidates) > 1:
                        ambiguous.append(line + " \u2192 " + ", ".join(emp_display(c) for c in candidates[:5]))
                        continue

            if not emp or not emp.get("sap"):
                missing.append(line)
                continue

            sap = emp["sap"]

            # If this worker already exists in this shift in another group, move them to the new group.
            found_same_shift = False
            for r in rows:
                if r["date"] == active["date"] and r["shift_type"] == active["shift_type"] and r["sap"] == sap:
                    found_same_shift = True
                    if r["hala"] != ud["tmp"]["hala"] or r["group"] != ud["tmp"]["group"]:
                        r["hala"] = ud["tmp"]["hala"]
                        r["group"] = ud["tmp"]["group"]
                        r["surname"] = emp["surname"]
                        moved += 1

            if found_same_shift:
                continue

            rows.append(ensure_shift_columns({
                "date": active["date"],
                "shift_type": active["shift_type"],
                "hala": ud["tmp"]["hala"],
                "group": ud["tmp"]["group"],
                "sap": sap,
                "surname": emp["surname"],
            }))
            added += 1

        write_shifts(rows)
        await backup_everywhere(context, update.effective_chat.id, "shift_add_workers", f"+{added}, moved {moved}")
        reset_state(context)

        msg = f"\u2705 \u0414\u043e\u0434\u0430\u043d\u043e: {added}"
        if moved:
            msg += f"\n\U0001f501 \u041f\u0435\u0440\u0435\u043d\u0435\u0441\u0435\u043d\u043e \u0432 \u0446\u044e \u0433\u0440\u0443\u043f\u0443: {moved}"
        if missing:
            msg += "\n\n\u26a0\ufe0f \u041d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432:\n" + "\n".join(missing[:30])
        if ambiguous:
            msg += "\n\n\u26a0\ufe0f \u0423\u0442\u043e\u0447\u043d\u0438, \u0431\u043e \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e \u043a\u0456\u043b\u044c\u043a\u0430:\n" + "\n".join(ambiguous[:10])
        await show_work_menu(update, context, msg)
        return

    if ud["mode"] == "import_by_date_wait_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "import_by_date_wait_text"
        await update.message.reply_text(
            "\u0412\u0441\u0442\u0430\u0432 \u0441\u043f\u0438\u0441\u043e\u043a SAP - % \u0434\u043b\u044f \u0446\u0456\u0454\u0457 \u0434\u0430\u0442\u0438.\n"
            "\u0411\u043e\u0442 \u0441\u0430\u043c \u0437\u043d\u0430\u0439\u0434\u0435 SAP \u0443 day/night \u043d\u0430 \u0446\u044e \u0434\u0430\u0442\u0443 \u0456 \u0437\u0430\u043f\u0438\u0448\u0435 \u0443 \u043f\u0440\u0430\u0432\u0438\u043b\u044c\u043d\u0443 \u0437\u043c\u0456\u043d\u0443.\n\n"
            "\u041f\u0440\u0438\u043a\u043b\u0430\u0434:\n51009998 - 156,44\n51010002 - 156,44",
            reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
        )
        return

    if ud["mode"] == "import_by_date_wait_text":
        date = ud["tmp"]["date"]
        parsed = parse_sap_percent_from_text(update.message.text or "")
        if not parsed:
            await update.message.reply_text("\u041d\u0435 \u0437\u043d\u0430\u0439\u0448\u043e\u0432 SAP \u0456 %. \u041f\u0440\u0438\u043a\u043b\u0430\u0434: 51009998 - 156,44")
            return
        result = import_percent_rows_by_date(date, parsed)
        if result["written_count"]:
            await backup_everywhere(context, update.effective_chat.id, "import_percent_by_date", f"{date}: {result['written_count']}")
        reset_state(context)
        await show_work_menu(update, context, format_import_by_date_report(date, result))
        return

    if ud["mode"] == "import_photo_wait_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "import_photo_wait_photo"
        await update.message.reply_text(
            "\u041d\u0430\u0434\u0456\u0448\u043b\u0438 \u0444\u043e\u0442\u043e \u0437\u0432\u0456\u0442\u0443 \u0437 SAP \u0456 %.\n"
            "\u0411\u043e\u0442 \u0441\u0430\u043c \u0440\u043e\u0437\u043d\u0435\u0441\u0435 % \u043c\u0456\u0436 \u0414\u0435\u043d\u043d\u043e\u044e \u0456 \u041d\u0456\u0447\u043d\u043e\u044e \u0437\u043c\u0456\u043d\u0430\u043c\u0438 \u0437\u0430 \u0441\u043f\u0438\u0441\u043a\u0430\u043c\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u043d\u0430 \u0446\u044e \u0434\u0430\u0442\u0443.",
            reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
        )
        return

    if ud["mode"] == "import_percent_wait_text":
        active = ud.get("active_shift")
        if not active:
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443.")
            return
        emp_by_sap = {e["sap"]: e for e in employees if e["sap"]}
        shift_rows = [r for r in read_shifts(True) if r["date"] == active["date"] and r["shift_type"] == active["shift_type"]]
        group_by_sap = {r["sap"]: (r["hala"], r["group"]) for r in shift_rows}
        parsed, bad, missing = [], [], []
        for line in (update.message.text or "").splitlines():
            p = parse_sap_percent_line(line)
            if not p:
                if normalize_text(line):
                    bad.append(line)
                continue
            sap, percent = p
            emp = emp_by_sap.get(sap)
            if not emp:
                missing.append(sap)
                continue
            hala, group = group_by_sap.get(sap, ("", ""))
            parsed.append({"date": active["date"], "shift_type": active["shift_type"], "hala": hala, "group": group, "sap": sap, "surname": emp["surname"], "percent": percent})

        if not parsed:
            await update.message.reply_text("\u041d\u0435 \u0437\u043d\u0430\u0439\u0448\u043e\u0432 \u0440\u044f\u0434\u043a\u0456\u0432 \u0444\u043e\u0440\u043c\u0430\u0442\u0443: 51009998 - 156,44")
            return

        # replace existing same shift + SAP
        old = read_perf(True)
        sap_set = {r["sap"] for r in parsed}
        kept = [r for r in old if not (r["date"] == active["date"] and r["shift_type"] == active["shift_type"] and r["sap"] in sap_set)]
        write_perf(kept + [ensure_perf_columns(r) for r in parsed])
        await backup_everywhere(context, update.effective_chat.id, "import_percent", f"{active['date']} {active['shift_type']} \u0437\u0430\u043f\u0438\u0441\u0456\u0432 {len(parsed)}")
        reset_state(context)

        preview = "\n".join(f"{r['sap']} \u2014 {r['surname']} \u2014 {fmt_percent(r['percent'])}%" for r in parsed[:25])
        msg = f"\u2705 \u0406\u043c\u043f\u043e\u0440\u0442\u043e\u0432\u0430\u043d\u043e %: {len(parsed)}\n\n{preview}"
        if len(parsed) > 25:
            msg += f"\n... \u0449\u0435 {len(parsed)-25}"
        if missing:
            msg += "\n\n\u26a0\ufe0f SAP \u043d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e:\n" + "\n".join(missing[:20])
        if bad:
            msg += "\n\n\u26a0\ufe0f \u041d\u0435 \u0440\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u043d\u043e \u0440\u044f\u0434\u043a\u0438:\n" + "\n".join(bad[:10])
        await show_work_menu(update, context, msg)
        return

    if ud["mode"] == "work_set_group_hala":
        hala = normalize_text(text)
        if hala not in {"HALA 1", "HALA 2", "HALA 3", "HALA 4"}:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 HALA 1\u20134.", reply_markup=hala_kb())
            return
        ud["tmp"]["hala"] = hala
        ud["mode"] = "work_set_group_name"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u0433\u0440\u0443\u043f\u0443/\u0440\u043e\u0431\u043e\u0447\u0435 \u043c\u0456\u0441\u0446\u0435:")
        return

    if ud["mode"] == "work_set_group_name":
        ud["tmp"]["group"] = text
        ud["mode"] = "work_set_group_percent"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 % \u0434\u043b\u044f \u0432\u0441\u0456\u0454\u0457 \u0433\u0440\u0443\u043f\u0438:")
        return

    if ud["mode"] == "work_set_group_percent":
        p = safe_float(text)
        if p is None:
            await update.message.reply_text("\u041d\u0435 \u0441\u0445\u043e\u0436\u0435 \u043d\u0430 \u0447\u0438\u0441\u043b\u043e.")
            return
        active = ud.get("active_shift")
        rows_shift = [r for r in read_shifts(True) if r["date"] == active["date"] and r["shift_type"] == active["shift_type"] and r["hala"] == ud["tmp"]["hala"] and r["group"] == ud["tmp"]["group"]]
        old = read_perf(True)
        sap_set = {r["sap"] for r in rows_shift}
        kept = [r for r in old if not (r["date"] == active["date"] and r["shift_type"] == active["shift_type"] and r["sap"] in sap_set)]
        new = [{"date": active["date"], "shift_type": active["shift_type"], "hala": r["hala"], "group": r["group"], "sap": r["sap"], "surname": r["surname"], "percent": str(p)} for r in rows_shift]
        write_perf(kept + new)
        await backup_everywhere(context, update.effective_chat.id, "group_percent", f"{ud['tmp']['hala']}/{ud['tmp']['group']}={p}")
        reset_state(context)
        await show_work_menu(update, context, f"\u2705 \u0417\u0430\u043f\u0438\u0441\u0430\u043d\u043e {fmt_percent(p)}% \u0434\u043b\u044f {len(new)} \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432.")
        return

    if ud["mode"] == "ocr_preview_wait_confirm":
        if is_btn(text, BTN_CONFIRM_SAVE_IMPORT) or safe_lower(text) in {"\u0442\u0430\u043a", "yes", "save"}:
            pending = ud.get("pending_ocr_import") or {}
            rows_to_save = pending.get("preview") or []
            date = pending.get("date", "")
            if not rows_to_save:
                reset_state(context)
                ud.pop("pending_ocr_import", None)
                await show_work_menu(update, context, "\u274c \u041d\u0435\u043c\u0430\u0454 \u0440\u044f\u0434\u043a\u0456\u0432 \u0434\u043b\u044f \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043d\u044f.")
                return
            await backup_everywhere(context, update.effective_chat.id, "pre_ocr_save", f"{date}: before save")
            count = save_import_preview_rows(rows_to_save)
            await backup_everywhere(context, update.effective_chat.id, "after_ocr_save", f"{date}: saved {count}")
            reset_state(context)
            ud.pop("pending_ocr_import", None)
            await show_work_menu(update, context, f"\u2705 OCR \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e. \u0417\u0430\u043f\u0438\u0441\u0430\u043d\u043e: {count}")
            return

        if is_btn(text, BTN_CANCEL_IMPORT) or safe_lower(text) in {"\u043d\u0456", "no", "cancel"}:
            reset_state(context)
            ud.pop("pending_ocr_import", None)
            await show_work_menu(update, context, "\u274c OCR-\u0456\u043c\u043f\u043e\u0440\u0442 \u0441\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e. \u041d\u0456\u0447\u043e\u0433\u043e \u043d\u0435 \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u043e.")
            return

        await update.message.reply_text("\u041d\u0430\u0442\u0438\u0441\u043d\u0438 \u2705 \u0417\u0431\u0435\u0440\u0435\u0433\u0442\u0438 OCR \u0430\u0431\u043e \u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438 OCR.")
        return

    if ud["mode"] == "clear_percent_wait_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "clear_percent_confirm"
        kb = ReplyKeyboardMarkup([["\u0422\u0410\u041a, \u043e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 %"], [BTN_CANCEL]], resize_keyboard=True)
        await update.message.reply_text(
            f"\u26a0\ufe0f \u041e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 \u0412\u0421\u042e \u043f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u0456\u0441\u0442\u044c \u0437\u0430 {date} \u0434\u043b\u044f day \u0456 night?\\n"
            "\u0421\u043f\u0438\u0441\u043a\u0438 \u0414\u0435\u043d\u043d\u043e\u0457/\u041d\u0456\u0447\u043d\u043e\u0457 \u0437\u043c\u0456\u043d\u0438 \u0437\u0430\u043b\u0438\u0448\u0430\u0442\u044c\u0441\u044f, \u0432\u0438\u0434\u0430\u043b\u044f\u0442\u044c\u0441\u044f \u0442\u0456\u043b\u044c\u043a\u0438 %.",
            reply_markup=kb
        )
        return

    if ud["mode"] == "clear_percent_confirm":
        if safe_lower(text) != safe_lower("\u0422\u0410\u041a, \u043e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 %"):
            reset_state(context)
            await show_work_menu(update, context, "\u0421\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e \u2705")
            return
        date = ud["tmp"].get("date")
        await backup_everywhere(context, update.effective_chat.id, "pre_clear_percent", f"{date}")
        removed = clear_percent_for_date(date)
        await backup_everywhere(context, update.effective_chat.id, "after_clear_percent", f"{date}: removed {removed}")
        reset_state(context)
        await show_work_menu(update, context, f"\U0001f9f9 \u041e\u0447\u0438\u0449\u0435\u043d\u043e % \u0437\u0430 {date}. \u0412\u0438\u0434\u0430\u043b\u0435\u043d\u043e \u0437\u0430\u043f\u0438\u0441\u0456\u0432: {removed}")
        return

    if ud["mode"] == "work_sort_month":
        if text == "-":
            month = datetime.now().strftime("%m.%Y")
        else:
            dt = parse_mmyyyy(text)
            if not dt:
                await update.message.reply_text("\u0424\u043e\u0440\u043c\u0430\u0442 MM.YYYY \u0430\u0431\u043e '-'.")
                return
            month = dt.strftime("%m.%Y")
        reset_state(context)
        await send_long_text(update, format_sorted_workers(read_perf(True), month), reply_markup=WORK_KB)
        return

    if ud["mode"] == "work_export_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "work_export_type"
        await update.message.reply_text("\u0422\u0438\u043f \u0437\u043c\u0456\u043d\u0438:", reply_markup=shift_type_kb())
        return

    if ud["mode"] == "work_export_type":
        typ = normalize_shift_type(text)
        if not typ:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 day \u0430\u0431\u043e night.")
            return
        date = ud["tmp"]["date"]
        content = format_shift(date, typ, read_shifts(True), read_perf(True), read_summary(True))
        filename = f"shift_{date.replace('.','-')}_{typ}.txt"
        path = os.path.join(BACKUP_DIR, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content + "\n")
        reset_state(context)
        await context.bot.send_document(update.effective_chat.id, document=InputFile(path, filename=filename), caption="\U0001f4dd \u0415\u043a\u0441\u043f\u043e\u0440\u0442 \u0437\u043c\u0456\u043d\u0438")
        await show_work_menu(update, context, "\u0413\u043e\u0442\u043e\u0432\u043e \u2705")
        return

    if ud["mode"] == "summary_date":
        date = extract_date_from_btn(text)
        if not parse_ddmmyyyy(date):
            await update.message.reply_text("\u0414\u0430\u0442\u0430 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 DD.MM.YYYY.", reply_markup=date_kb())
            return
        ud["tmp"]["date"] = date
        ud["mode"] = "summary_type"
        await update.message.reply_text("\u0422\u0438\u043f \u0437\u043c\u0456\u043d\u0438:", reply_markup=shift_type_kb())
        return

    if ud["mode"] == "summary_type":
        typ = normalize_shift_type(text)
        if not typ:
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 day \u0430\u0431\u043e night.")
            return
        ud["tmp"]["shift_type"] = typ
        ud["mode"] = "summary_total"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u0437\u0430\u0433\u0430\u043b\u044c\u043d\u0438\u0439 %:")
        return

    if ud["mode"] == "summary_total":
        p = safe_float(text)
        if p is None:
            await update.message.reply_text("\u041d\u0435 \u0441\u0445\u043e\u0436\u0435 \u043d\u0430 \u0447\u0438\u0441\u043b\u043e.")
            return
        ud["tmp"]["total_percent"] = str(p)
        ud["mode"] = "summary_agency"
        await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 \u0430\u0433\u0435\u043d\u0446\u0456\u0439\u043d\u0438\u0439 %:")
        return

    if ud["mode"] == "summary_agency":
        p = safe_float(text)
        if p is None:
            await update.message.reply_text("\u041d\u0435 \u0441\u0445\u043e\u0436\u0435 \u043d\u0430 \u0447\u0438\u0441\u043b\u043e.")
            return
        rows = read_summary(True)
        date, typ = ud["tmp"]["date"], ud["tmp"]["shift_type"]
        rows = [r for r in rows if not (r["date"] == date and r["shift_type"] == typ)]
        rows.append(ensure_summary_columns({"date": date, "shift_type": typ, "total_percent": ud["tmp"]["total_percent"], "agency_percent": str(p)}))
        write_summary(rows)
        await backup_everywhere(context, update.effective_chat.id, "summary", f"{date} {typ}")
        reset_state(context)
        await show_work_menu(update, context, "\u2705 % \u043f\u043e \u0437\u043c\u0456\u043d\u0456 \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e.")
        return

# ==============================
# TEXT HANDLER
# ==============================

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = normalize_text(update.message.text)
    ud = st(context)

    if ud["mode"] and is_cancel(text):
        reset_state(context)
        if ud["menu"] == "employee":
            await show_employee_menu(update, context, "\u0421\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e \u2705")
        elif ud["menu"] == "work":
            await show_work_menu(update, context, "\u0421\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e \u2705")
        else:
            await show_main_menu(update, context, "\u0421\u043a\u0430\u0441\u043e\u0432\u0430\u043d\u043e \u2705")
        return

    if ud["mode"] == "restore_wait_file":
        await update.message.reply_text("\u041d\u0430\u0434\u0456\u0448\u043b\u0438 CSV \u0430\u0431\u043e ZIP \u0444\u0430\u0439\u043b\u043e\u043c-\u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u043e\u043c.")
        return

    if ud["mode"]:
        if ud["menu"] == "employee":
            await employee_flow(update, context, text)
            return
        if ud["menu"] == "work":
            await work_flow(update, context, text)
            return

    # main
    if is_btn(text, BTN_EMPLOYEE_MENU):
        set_menu(context, "employee")
        reset_state(context)
        await show_employee_menu(update, context, "\u041c\u0435\u043d\u044e: \u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a \u2705")
        return

    if is_btn(text, BTN_WORK_MENU):
        set_menu(context, "work")
        reset_state(context)
        await show_work_menu(update, context, "\u041c\u0435\u043d\u044e: \u041e\u0440\u0433\u0430\u043d\u0456\u0437\u0430\u0446\u0456\u044f \u0440\u043e\u0431\u043e\u0442\u0438 \u2705")
        return

    if is_btn(text, "Backup"):
        paths = await backup_everywhere(context, update.effective_chat.id, "manual")
        await update.message.reply_text("\U0001f4be Backup \u0437\u0440\u043e\u0431\u043b\u0435\u043d\u043e:\n" + "\n".join(os.path.basename(p) for p in paths), reply_markup=_admin_main_kb(context, update))
        return

    if is_btn(text, "Seed SAP"):
        await backup_everywhere(context, update.effective_chat.id, "pre_seed_sap")
        count = merge_seed_sap()
        await backup_everywhere(context, update.effective_chat.id, "after_seed_sap")
        await show_main_menu(update, context, f"\U0001f9ec Seed SAP \u0437\u0430\u0432\u0435\u0440\u0448\u0435\u043d\u043e \u2705\n\u0417\u0430\u043f\u0438\u0441\u0456\u0432 \u0443 \u0431\u0430\u0437\u0456: {count}")
        return

    if is_btn(text, "\u0412\u0456\u0434\u043d\u043e\u0432\u0438\u0442\u0438"):
        ud["mode"] = "restore_wait_file"
        ud["tmp"] = {}
        set_menu(context, "main")
        await update.message.reply_text("\u041d\u0430\u0434\u0456\u0448\u043b\u0438 ZIP backup \u0430\u0431\u043e employees.csv \u0444\u0430\u0439\u043b\u043e\u043c.")
        return

    # employee menu
    if ud["menu"] == "employee":
        rows = read_employees()
        active_rows = active_employee_rows(rows)
        if is_btn(text, "\u0421\u0442\u0430\u0442\u0438\u0441\u0442\u0438\u043a\u0430"):
            await update.message.reply_text(format_stats(rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, "\u0412\u0441\u0456"):
            msg, kb = employee_list_page(active_rows, 0)
            await update.message.reply_text(msg, reply_markup=kb); return
        if is_btn(text, "\u041a\u0430\u0440\u0442\u043a\u0430"):
            ud["mode"] = "card_wait_query"; ud["tmp"] = {}
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 SAP \u0430\u0431\u043e \u0447\u0430\u0441\u0442\u0438\u043d\u0443 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0430:", reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)); return
        if is_btn(text, "\u0411\u0435\u0437 SAP"):
            await update.message.reply_text(format_no_sap(active_rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, "\u0417 \u0448\u0430\u0444\u043a\u043e\u044e"):
            await send_long_text(update, format_with_locker(active_rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, "\u0411\u0435\u0437 \u0448\u0430\u0444\u043a\u0438"):
            await send_long_text(update, format_no_locker(active_rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, "\u0417 \u043d\u043e\u0436\u0435\u043c"):
            await send_long_text(update, format_with_knife(active_rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, "\u0411\u0435\u0437 \u043d\u043e\u0436\u0430"):
            await send_long_text(update, format_no_knife(active_rows), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, BTN_LOW_WEEK):
            await send_long_text(update, format_low_productivity_week(rows, read_perf(force=True)), reply_markup=EMPLOYEE_KB); return
        if is_btn(text, BTN_INACTIVE_30):
            shifts_now = read_shifts(force=True)
            candidates = inactive_employee_candidates(rows, shifts_now)
            if candidates:
                await update.message.reply_text(format_inactive_30(rows, shifts_now), reply_markup=inactive_employee_keyboard(rows, shifts_now))
            else:
                await update.message.reply_text(format_inactive_30(rows, shifts_now), reply_markup=EMPLOYEE_KB)
            return
        if is_btn(text, "\u0414\u043e\u0434\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"):
            ud["mode"] = "add_wait_sap"; ud["tmp"] = {}
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 SAP:", reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)); return
        if is_btn(text, "\u0420\u0435\u0434\u0430\u0433\u0443\u0432\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"):
            ud["mode"] = "edit_wait_query"; ud["tmp"] = {}
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 SAP \u0430\u0431\u043e \u0447\u0430\u0441\u0442\u0438\u043d\u0443 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0430:", reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)); return
        if is_btn(text, "\u0412\u0438\u0434\u0430\u043b\u0438\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430"):
            ud["mode"] = "delete_wait_query"; ud["tmp"] = {}
            await update.message.reply_text("\u0412\u0432\u0435\u0434\u0438 SAP \u0430\u0431\u043e \u0447\u0430\u0441\u0442\u0438\u043d\u0443 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0430:", reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)); return
        if is_btn(text, BTN_BACK):
            set_menu(context, "main"); reset_state(context)
            await show_main_menu(update, context, "\u041d\u0430\u0437\u0430\u0434 \u2705"); return
        await show_employee_menu(update, context); return

    # work menu
    if ud["menu"] == "work":
        if is_btn(text, "\u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night"):
            ud["mode"] = "split_wait_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443 \u0434\u043b\u044f \u0440\u043e\u0437\u043f\u043e\u0434\u0456\u043b\u0443 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 \u043d\u0430 day/night:", reply_markup=date_kb()); return

        if is_btn(text, "\u0421\u0442\u0432\u043e\u0440\u0438\u0442\u0438 \u0437\u043c\u0456\u043d\u0443"):
            ud["mode"] = "work_create_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443:", reply_markup=date_kb()); return
        if is_btn(text, "\u041f\u043e\u043a\u0430\u0437\u0430\u0442\u0438 \u0437\u043c\u0456\u043d\u0443"):
            ud["mode"] = "work_show_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443:", reply_markup=date_kb()); return
        if is_btn(text, "\u0414\u043e\u0434\u0430\u0442\u0438 \u0441\u043f\u0438\u0441\u043e\u043a"):
            if not ud.get("active_shift"):
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            ud["mode"] = "shift_add_list_wait_text"; ud["tmp"] = {}
            active = ud["active_shift"]
            await update.message.reply_text(
                f"\u0412\u0441\u0442\u0430\u0432 \u0443\u0441\u0456\u0445 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432 {shift_type_label(active['shift_type'])} \u0437\u043c\u0456\u043d\u0438 \u0437\u0430 {active['date']}, \u043a\u043e\u0436\u0435\u043d \u0437 \u043d\u043e\u0432\u043e\u0433\u043e \u0440\u044f\u0434\u043a\u0430.\n"
                "\u041c\u043e\u0436\u043d\u0430 SAP, SAP - \u0456\u043c\u02bc\u044f \u0430\u0431\u043e \u0442\u0456\u043b\u044c\u043a\u0438 \u043f\u0440\u0456\u0437\u0432\u0438\u0449\u0435.",
                reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
            ); return

        if is_btn(text, "\u0421\u043f\u0438\u0441\u043e\u043a \u0437\u043c\u0456\u043d\u0438"):
            active = ud.get("active_shift")
            if not active:
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            await update.message.reply_text(format_shift_workers_numbered(active), reply_markup=WORK_KB); return

        if is_btn(text, "\u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b"):
            active = ud.get("active_shift")
            if not active:
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            if not shift_rows_for_active(active, force=True):
                await show_work_menu(update, context, "\u0423 \u0437\u043c\u0456\u043d\u0456 \u043d\u0435\u043c\u0430\u0454 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432. \u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0437\u0440\u043e\u0431\u0438 \U0001f5d3 \u0420\u043e\u0437\u043f\u043e\u0434\u0456\u043b day/night \u0430\u0431\u043e \u0434\u043e\u0434\u0430\u0439 \u0441\u043f\u0438\u0441\u043e\u043a \u0443 \u0437\u043c\u0456\u043d\u0443."); return
            reset_state(context)
            await send_workplace_picker(update, context, active); return

        if is_btn(text, "\u0413\u0440\u0443\u043f\u0438 \u0437\u043c\u0456\u043d\u0438"):
            active = ud.get("active_shift")
            if not active:
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            await update.message.reply_text(format_groups_overview(active), reply_markup=WORK_KB); return

        if is_btn(text, "\u0414\u043e\u0434\u0430\u0442\u0438 \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432"):
            if not ud.get("active_shift"):
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            ud["mode"] = "work_add_hala"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0437\u0430\u043b:", reply_markup=hala_kb()); return
        if is_btn(text, "\u0406\u043c\u043f\u043e\u0440\u0442 %"):
            ud["mode"] = "import_by_date_wait_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443 \u0434\u043b\u044f \u0456\u043c\u043f\u043e\u0440\u0442\u0443 %:", reply_markup=date_kb()); return

        if is_btn(text, "\u0424\u043e\u0442\u043e %"):
            ud["mode"] = "import_photo_wait_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443 \u0434\u043b\u044f \u0444\u043e\u0442\u043e-\u0456\u043c\u043f\u043e\u0440\u0442\u0443 %:", reply_markup=date_kb()); return
        if is_btn(text, "\u0412\u043d\u0435\u0441\u0442\u0438 %"):
            if not ud.get("active_shift"):
                await show_work_menu(update, context, "\u0421\u043f\u043e\u0447\u0430\u0442\u043a\u0443 \u0441\u0442\u0432\u043e\u0440\u0438/\u043e\u0431\u0435\u0440\u0438 \u0437\u043c\u0456\u043d\u0443."); return
            ud["mode"] = "work_set_group_hala"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0437\u0430\u043b:", reply_markup=hala_kb()); return
        if is_btn(text, "\u041e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 %"):
            ud["mode"] = "clear_percent_wait_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443, \u0437\u0430 \u044f\u043a\u0443 \u043e\u0447\u0438\u0441\u0442\u0438\u0442\u0438 \u0442\u0456\u043b\u044c\u043a\u0438 %:", reply_markup=date_kb()); return

        if is_btn(text, "% \u043f\u043e \u0437\u043c\u0456\u043d\u0456"):
            ud["mode"] = "summary_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443:", reply_markup=date_kb()); return
        if is_btn(text, "\u0421\u043e\u0440\u0442\u0443\u0432\u0430\u043d\u043d\u044f"):
            ud["mode"] = "work_sort_month"; ud["tmp"] = {}
            await update.message.reply_text(
                "\u0412\u0432\u0435\u0434\u0438 \u043c\u0456\u0441\u044f\u0446\u044c MM.YYYY \u0430\u0431\u043e '-' \u0434\u043b\u044f \u043f\u043e\u0442\u043e\u0447\u043d\u043e\u0433\u043e:",
                reply_markup=ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)
            ); return
        if is_btn(text, BTN_AGENCY_DYNAMICS):
            await send_long_text(update, format_agency_dynamics(read_summary(True), read_perf(True), read_shifts(True)), reply_markup=WORK_KB); return
        if is_btn(text, "\u0415\u043a\u0441\u043f\u043e\u0440\u0442"):
            ud["mode"] = "work_export_date"; ud["tmp"] = {}
            await update.message.reply_text("\u041e\u0431\u0435\u0440\u0438 \u0434\u0430\u0442\u0443:", reply_markup=date_kb()); return
        if is_btn(text, "Backup \u0437\u043c\u0456\u043d\u0438"):
            paths = await backup_everywhere(context, update.effective_chat.id, "manual_shift")
            await update.message.reply_text("\U0001f4be Backup \u0437\u0440\u043e\u0431\u043b\u0435\u043d\u043e:\n" + "\n".join(os.path.basename(p) for p in paths), reply_markup=WORK_KB); return
        if is_btn(text, BTN_BACK):
            set_menu(context, "main"); reset_state(context)
            await show_main_menu(update, context, "\u041d\u0430\u0437\u0430\u0434 \u2705"); return
        await show_work_menu(update, context); return

    await show_main_menu(update, context)

# ==============================
# DOCUMENT RESTORE
# ==============================

async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ud = st(context)
    if ud["mode"] != "restore_wait_file":
        await update.message.reply_text("\u0424\u0430\u0439\u043b \u043e\u0442\u0440\u0438\u043c\u0430\u0432, \u0430\u043b\u0435 \u0437\u0430\u0440\u0430\u0437 \u043d\u0435 \u0440\u0435\u0436\u0438\u043c \u0432\u0456\u0434\u043d\u043e\u0432\u043b\u0435\u043d\u043d\u044f. \u041d\u0430\u0442\u0438\u0441\u043d\u0438 \u267b\ufe0f \u0412\u0456\u0434\u043d\u043e\u0432\u0438\u0442\u0438 \u0437 \u0444\u0430\u0439\u043b\u0443.")
        return

    doc: Document = update.message.document
    fname = doc.file_name or ""
    low = fname.lower()
    if not (low.endswith(".csv") or low.endswith(".zip")):
        await update.message.reply_text("\u041f\u043e\u0442\u0440\u0456\u0431\u0435\u043d CSV \u0430\u0431\u043e ZIP.")
        return

    await backup_everywhere(context, update.effective_chat.id, "pre_restore")
    file = await doc.get_file()
    content = await file.download_as_bytearray()

    if low.endswith(".zip"):
        try:
            # Validate the complete archive before touching the live database.
            wanted_paths = [EMPLOYEES_DB_PATH, OLD_LOCAL_DB_PATH, SHIFTS_DB_PATH,
                            PERF_DB_PATH, SHIFT_SUMMARY_DB_PATH, WEEKLY_SHIFT_DB_PATH]
            with zipfile.ZipFile(io.BytesIO(bytes(content))) as z:
                if z.testzip() is not None:
                    raise ValueError("ZIP \u043f\u043e\u0448\u043a\u043e\u0434\u0436\u0435\u043d\u043e: \u043f\u043e\u043c\u0438\u043b\u043a\u0430 CRC.")
                entries = {}
                for member in z.infolist():
                    basename = os.path.basename(member.filename)
                    if basename in [os.path.basename(p) for p in wanted_paths]:
                        if basename in entries:
                            raise ValueError(f"\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0438\u0439 \u0430\u0431\u043e \u0437\u0430\u0432\u0435\u043b\u0438\u043a\u0438\u0439 \u0444\u0430\u0439\u043b ZIP: {basename}")
                        if member.file_size > 30 * 1024 * 1024:
                            raise ValueError(f"\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0438\u0439 \u0430\u0431\u043e \u0437\u0430\u0432\u0435\u043b\u0438\u043a\u0438\u0439 \u0444\u0430\u0439\u043b ZIP: {basename}")
                        entries[basename] = z.read(member)
                if not entries:
                    raise ValueError("ZIP \u043d\u0435 \u043c\u0456\u0441\u0442\u0438\u0442\u044c \u043f\u043e\u0442\u0440\u0456\u0431\u043d\u0438\u0445 CSV-\u0444\u0430\u0439\u043b\u0456\u0432.")
                for name, raw in entries.items():
                    if not raw.strip():
                        raise ValueError(f"\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0438\u0439 CSV \u0443 ZIP: {name}")
                    decoded = raw.decode("utf-8-sig")
                    reader = csv.DictReader(StringIO(decoded))
                    if not reader.fieldnames or not any(x.strip() for x in reader.fieldnames):
                        raise ValueError(f"\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0438\u0439 CSV \u0443 ZIP: {name}")
                    if any(None in row for row in reader):
                        raise ValueError(f"\u041d\u0435\u043a\u043e\u0440\u0435\u043a\u0442\u043d\u0438\u0439 CSV \u0443 ZIP: {name}")

                # Restore is all-or-nothing for the original CSV files.
                with WRITE_LOCK:
                    original = {p: (open(p, "rb").read() if os.path.exists(p) else None)
                                for p in wanted_paths}
                    try:
                        for path in wanted_paths:
                            raw = entries.get(os.path.basename(path))
                            if raw is None:
                                continue
                            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".restore_")
                            try:
                                with os.fdopen(fd, "wb") as f:
                                    f.write(raw)
                                    f.flush()
                                    os.fsync(f.fileno())
                                os.replace(tmp, path)
                            finally:
                                if os.path.exists(tmp):
                                    os.unlink(tmp)
                        restored = list(entries)
                        converted_count = 0
                        merge_info = None
                        # Never overwrite a restored employees.csv with stale local_data.csv.
                        if os.path.basename(EMPLOYEES_DB_PATH) not in entries and os.path.basename(OLD_LOCAL_DB_PATH) in entries:
                            converted_count = convert_local_data_to_employees_if_possible()
                        _employee_cache["mtime"] = _shift_cache["mtime"] = _perf_cache["mtime"] = _summary_cache["mtime"] = _weekly_cache["mtime"] = None
                    except Exception:
                        for path, raw in original.items():
                            if raw is None:
                                if os.path.exists(path):
                                    os.unlink(path)
                            else:
                                with open(path, "wb") as f:
                                    f.write(raw)
                        _employee_cache["mtime"] = _shift_cache["mtime"] = _perf_cache["mtime"] = _summary_cache["mtime"] = _weekly_cache["mtime"] = None
                        raise

            reset_state(context); set_menu(context, "main")
            msg = "\u267b\ufe0f \u0412\u0456\u0434\u043d\u043e\u0432\u043b\u0435\u043d\u043e \u0437 ZIP \u2705\n" + ", ".join(restored)
            shift_m, perf_m = migrate_rows_surname_to_sap()
            if converted_count:
                msg += f"\n\U0001f464 employees.csv \u0441\u0442\u0432\u043e\u0440\u0435\u043d\u043e/\u043e\u043d\u043e\u0432\u043b\u0435\u043d\u043e: {converted_count}"
            if merge_info:
                msg += f"\n\U0001f501 local_data.csv \u043f\u0456\u0434\u0442\u044f\u0433\u043d\u0443\u0442\u043e: {merge_info['matched']} \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432"
                msg += f"\n\U0001f5c4\ufe0f \u0428\u0430\u0444\u043a\u0438: {merge_info['locker']} | \U0001f52a \u041d\u043e\u0436\u0456: {merge_info['knife']}"
            if shift_m or perf_m:
                msg += f"\n\U0001f517 SAP \u043f\u0456\u0434\u0442\u044f\u0433\u043d\u0443\u0442\u043e: \u0437\u043c\u0456\u043d\u0438 {shift_m}, \u043f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u0456\u0441\u0442\u044c {perf_m}"
            if os.path.basename(OLD_LOCAL_DB_PATH) not in restored:
                msg += "\n\u26a0\ufe0f \u0423 \u0446\u044c\u043e\u043c\u0443 ZIP \u043d\u0435\u043c\u0430\u0454 local_data.csv \u2014 \u0448\u0430\u0444\u043a\u0438/\u043d\u043e\u0436\u0456 \u0437 \u043d\u044c\u043e\u0433\u043e \u0432\u0456\u0434\u043d\u043e\u0432\u0438\u0442\u0438 \u043d\u0435\u043c\u043e\u0436\u043b\u0438\u0432\u043e."
            await show_main_menu(update, context, msg)
        except Exception as e:
            await update.message.reply_text(f"\u274c \u041f\u043e\u043c\u0438\u043b\u043a\u0430 ZIP: {e}")
        return

    text = content.decode("utf-8", errors="replace")
    reader = csv.DictReader(StringIO(text))
    raw_rows = list(reader)
    seed = {safe_lower(e["surname"]): e for e in seed_sap_rows()}
    rows = []
    for r in raw_rows:
        emp = ensure_employee_columns(r)
        if not emp["sap"] and safe_lower(emp["surname"]) in seed:
            base = seed[safe_lower(emp["surname"])].copy()
            base.update({
                "locker": emp["locker"],
                "knife": emp["knife"],
                "shoe_size": emp["shoe_size"],
                "shoe_type": emp["shoe_type"],
                "address": emp["address"],
                "status": emp["status"],
            })
            emp = ensure_employee_columns(base)
        rows.append(emp)
    rows = [r for r in rows if r["surname"] or r["sap"]]
    if not rows:
        await update.message.reply_text("\u274c CSV \u043d\u0435 \u043c\u0456\u0441\u0442\u0438\u0442\u044c \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432. \u0411\u0430\u0437\u0430 \u043d\u0435 \u0437\u043c\u0456\u043d\u0435\u043d\u0430.")
        return
    write_employees(rows)
    await backup_everywhere(context, update.effective_chat.id, "after_restore", f"\u041f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0456\u0432: {len(rows)}")
    reset_state(context); set_menu(context, "main")
    await show_main_menu(update, context, f"\u267b\ufe0f employees.csv \u0432\u0456\u0434\u043d\u043e\u0432\u043b\u0435\u043d\u043e \u2705\n\u0417\u0430\u043f\u0438\u0441\u0456\u0432: {len(rows)}")

# ==============================
# PHOTO PLACEHOLDER
# ==============================

async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ud = st(context)
    if ud.get("mode") != "import_photo_wait_photo":
        await update.message.reply_text(
            "\U0001f4f8 \u0424\u043e\u0442\u043e \u043e\u0442\u0440\u0438\u043c\u0430\u0432, \u0430\u043b\u0435 \u0437\u0430\u0440\u0430\u0437 \u043d\u0435 \u0440\u0435\u0436\u0438\u043c \u0444\u043e\u0442\u043e-\u0456\u043c\u043f\u043e\u0440\u0442\u0443.\n"
            "\u041d\u0430\u0442\u0438\u0441\u043d\u0438: \U0001f3ed \u041e\u0440\u0433\u0430\u043d\u0456\u0437\u0430\u0446\u0456\u044f \u0440\u043e\u0431\u043e\u0442\u0438 \u2192 \U0001f4f8 \u0424\u043e\u0442\u043e % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e"
        )
        return

    date = ud["tmp"].get("date")
    if not date:
        reset_state(context)
        await show_work_menu(update, context, "\u274c \u0414\u0430\u0442\u0430 \u043d\u0435 \u0432\u0438\u0431\u0440\u0430\u043d\u0430. \u041f\u043e\u0447\u043d\u0438 \u0444\u043e\u0442\u043e-\u0456\u043c\u043f\u043e\u0440\u0442 \u0449\u0435 \u0440\u0430\u0437.")
        return

    if not OCR_SPACE_API_KEY:
        await update.message.reply_text(
            "\u26a0\ufe0f \u0424\u043e\u0442\u043e-\u0456\u043c\u043f\u043e\u0440\u0442 \u043f\u043e\u0442\u0440\u0435\u0431\u0443\u0454 OCR_SPACE_API_KEY \u0443 Render Environment.\n\n"
            "\u041f\u043e\u043a\u0438 \u0437\u0440\u043e\u0431\u0438 \u0442\u0430\u043a: \u0432\u0456\u0434\u043a\u0440\u0438\u0439 \u0444\u043e\u0442\u043e \u2192 \u0441\u043a\u043e\u043f\u0456\u044e\u0439/\u043d\u0430\u0431\u0435\u0440\u0438 \u0440\u044f\u0434\u043a\u0438 SAP - % \u0456 \u0432\u0438\u043a\u043e\u0440\u0438\u0441\u0442\u0430\u0439 \U0001f4e5 \u0406\u043c\u043f\u043e\u0440\u0442 % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e.\n"
            "\u041f\u0440\u0438\u043a\u043b\u0430\u0434:\n51009998 - 156,44"
        )
        return

    try:
        await update.message.reply_text("\U0001f4f8 \u0424\u043e\u0442\u043e \u043e\u0442\u0440\u0438\u043c\u0430\u0432. \u0420\u043e\u0437\u043f\u0456\u0437\u043d\u0430\u044e OCR...")
        photo = update.message.photo[-1]
        tg_file = await photo.get_file()
        content = await tg_file.download_as_bytearray()
        ocr_text = ocr_space_image_bytes(bytes(content), "telegram_photo.jpg")
        parsed = parse_sap_percent_from_text(ocr_text)

        if not parsed:
            preview = (ocr_text or "").strip()
            if len(preview) > 700:
                preview = preview[:700] + "\n..."
            await update.message.reply_text(
                "\u274c OCR \u043d\u0435 \u0437\u043d\u0430\u0439\u0448\u043e\u0432 SAP \u0456 %.\n\n"
                "\u0424\u0440\u0430\u0433\u043c\u0435\u043d\u0442 OCR-\u0442\u0435\u043a\u0441\u0442\u0443:\n"
                f"{preview or '(\u043f\u043e\u0440\u043e\u0436\u043d\u044c\u043e)'}\n\n"
                "\u0421\u043f\u0440\u043e\u0431\u0443\u0439 \u0449\u0435 \u0440\u0430\u0437 \u0430\u0431\u043e \u0432\u0441\u0442\u0430\u0432 \u0442\u0435\u043a\u0441\u0442\u043e\u043c \u0447\u0435\u0440\u0435\u0437 \U0001f4e5 \u0406\u043c\u043f\u043e\u0440\u0442 % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e."
            )
            return

        preview_result = build_import_preview_by_date(date, parsed)

        ud["pending_ocr_import"] = preview_result
        ud["mode"] = "ocr_preview_wait_confirm"
        ud["menu"] = "work"

        kb = ReplyKeyboardMarkup(
            [[BTN_CONFIRM_SAVE_IMPORT, BTN_CANCEL_IMPORT], [BTN_BACK]],
            resize_keyboard=True
        )
        await update.message.reply_text(format_import_preview_report(preview_result), reply_markup=kb)

    except Exception as e:
        await update.message.reply_text(f"\u274c \u041f\u043e\u043c\u0438\u043b\u043a\u0430 OCR: {e}\n\n\u041c\u043e\u0436\u0435\u0448 \u0432\u0441\u0442\u0430\u0432\u0438\u0442\u0438 \u0446\u0456 \u0434\u0430\u043d\u0456 \u0442\u0435\u043a\u0441\u0442\u043e\u043c \u0447\u0435\u0440\u0435\u0437 \U0001f4e5 \u0406\u043c\u043f\u043e\u0440\u0442 % \u0437\u0430 \u0434\u0430\u0442\u043e\u044e.")

# ==============================
# WORKPULS ROLE MENUS / REQUESTS / DRIVER LOG \u2014 v17
# ==============================
import json
from telegram import InlineKeyboardMarkup, InlineKeyboardButton

ROLE_FILE = os.path.join(DATA_DIR, "workpuls_drivers.json")
SAP_ROLE_FILE = os.path.join(DATA_DIR, "workpuls_driver_sap_roles.json")
REQUESTS_FILE = os.path.join(DATA_DIR, "workpuls_requests.jsonl")
HOUSING_FILE = os.path.join(DATA_DIR, "workpuls_housing.json")
EMPLOYEE_LINKS_FILE = os.path.join(DATA_DIR, "workpuls_employee_links.json")
JOURNAL_DESTINATIONS_FILE = os.path.join(DATA_DIR, "workpuls_journal_destinations.json")
DAYOFF_JOURNAL = days_off.Journal(REQUESTS_FILE, WRITE_LOCK)
TRIPS_FILE = os.path.join(DATA_DIR, "workpuls_trips.jsonl")
VEHICLES_FILE = os.path.join(DATA_DIR, "workpuls_vehicles.json")
LANG_FILE = os.path.join(DATA_DIR, "workpuls_languages.json")
GROUP_ENTRY_FILE = os.path.join(DATA_DIR, "workpuls_group_entry.json")
GROUP_CLEANUP_FILE = os.path.join(DATA_DIR, "workpuls_group_cleanup.json")

def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError, TypeError): return default

def _write_json(path, data):
    with WRITE_LOCK:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)

def _driver_ids():
    return {int(x) for x in _read_json(ROLE_FILE, []) if str(x).isdigit()}

def _save_driver_ids(ids): _write_json(ROLE_FILE, sorted(ids))

def _append_jsonl(path, data):
    with WRITE_LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")

def is_admin(update):
    return bool(update.effective_user and update.effective_user.id in ADMIN_USER_IDS)

def _driver_saps():
    return set(str(x) for x in _read_json(SAP_ROLE_FILE, []) if str(x).isdigit())

def _set_driver_sap(sap, enabled):
    roles = _driver_saps()
    if enabled: roles.add(str(sap))
    else: roles.discard(str(sap))
    _write_json(SAP_ROLE_FILE, sorted(roles))

def is_driver(update, context=None):
    # Preserve the existing Telegram-ID access path; add SAP-based roles.
    if update.effective_user and update.effective_user.id in _driver_ids():
        return True
    if context is None: return False
    sap = str(context.user_data.get("wp_sap") or "")
    return bool(sap and sap in _driver_saps() and _employee_by_sap(sap))

def _lang(context, update=None):
    if update and update.effective_user:
        return _read_json(LANG_FILE, {}).get(str(update.effective_user.id), "uk")
    return context.user_data.get("wp_lang", "uk")

def _tr(context, uk, en, es=None, update=None):
    language = _lang(context, update)
    return {"uk":uk, "en":en, "es":es or en}.get(language, uk)

LABELS = {
 "card": ("\U0001f464 \u041c\u043e\u044f \u043a\u0430\u0440\u0442\u043a\u0430", "\U0001f464 My card", "\U0001f464 Mi ficha"),
 "performance": ("\U0001f4ca \u041f\u0440\u043e\u0434\u0443\u043a\u0442\u0438\u0432\u043d\u0456\u0441\u0442\u044c", "\U0001f4ca Performance", "\U0001f4ca Productividad"),
 "schedule": ("\U0001f4c5 \u041c\u0456\u0439 \u0433\u0440\u0430\u0444\u0456\u043a", "\U0001f4c5 My schedule", "\U0001f4c5 Mi horario"),
 "complaint": ("\U0001f4e8 \u0421\u043a\u0430\u0440\u0433\u0430", "\U0001f4e8 Complaint", "\U0001f4e8 Queja"),
 "suggestion": ("\U0001f4a1 \u041f\u0440\u043e\u043f\u043e\u0437\u0438\u0446\u0456\u044f", "\U0001f4a1 Suggestion", "\U0001f4a1 Sugerencia"),
 "dayoff": ("\U0001f5d3 \u0417\u0430\u043f\u0438\u0442 \u0432\u0438\u0445\u0456\u0434\u043d\u043e\u0433\u043e", "\U0001f5d3 Day off request", "\U0001f5d3 Solicitar d\u00eda libre"),
 "driverreport": driver_journal.LABELS,
 "shift_note": ("📝 Примітка до зміни", "📝 Shift note", "📝 Nota del turno"),
 "dayoff_history": ("📋 Мої заявки", "📋 My requests", "📋 Mis solicitudes"),
 "housing_report": ("🏠 Звіт про проживання", "🏠 Housing report", "🏠 Informe de alojamiento"),
 "dayoff_admin": ("📋 Журнал вихідних", "📋 Day-off journal", "📋 Registro de días libres"),
 "language": ("\U0001f310 \u041c\u043e\u0432\u0430 / Language / Idioma",)*3,
 "driver": ("\U0001f697 \u0412\u043e\u0434\u0456\u0439", "\U0001f697 Driver", "\U0001f697 Conductor"),
 "trip": ("\u2795 \u0417\u0430\u043f\u0438\u0441\u0430\u0442\u0438 \u043f\u043e\u0457\u0437\u0434\u043a\u0443", "\u2795 Record trip", "\u2795 Registrar viaje"),
 "trips": ("\U0001f4cb \u041c\u043e\u0457 \u043f\u043e\u0457\u0437\u0434\u043a\u0438", "\U0001f4cb My trips", "\U0001f4cb Mis viajes"),
 "vehicle": ("\U0001f699 \u0410\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u0456", "\U0001f699 Vehicles", '\U0001f699 Veh\xedculos'),
 "employee": ("\U0001f464 \u041c\u0435\u043d\u044e \u043f\u0440\u0430\u0446\u0456\u0432\u043d\u0438\u043a\u0430", "\U0001f464 Employee menu", "\U0001f464 Men\u00fa empleado"),
 "admin": ("\U0001f6e0 \u0410\u0434\u043c\u0456\u043d-\u043c\u0435\u043d\u044e",)*3,
 "cancel": ("\u274c \u0421\u043a\u0430\u0441\u0443\u0432\u0430\u0442\u0438", "\u274c Cancel", "\u274c Cancelar"),
}
BTN_MY_CARD=LABELS["card"][0]
BTN_COMPLAINT=LABELS["complaint"][0]
BTN_SUGGESTION=LABELS["suggestion"][0]
BTN_DAYOFF=LABELS["dayoff"][0]
BTN_LANGUAGE=LABELS["language"][0]
BTN_DRIVER=LABELS["driver"][0]
BTN_TRIP=LABELS["trip"][0]
BTN_MY_TRIPS=LABELS["trips"][0]
BTN_EMP_MENU=LABELS["employee"][0]
BTN_ADMIN_MENU=LABELS["admin"][0]
BTN_CANCEL_WP=LABELS["cancel"][0]

def _label(key, context, update):
    return LABELS[key][{"uk":0,"en":1,"es":2}.get(_lang(context, update),0)]

def _action(text):
    for key, values in LABELS.items():
        if text in values: return key
    return None

def _admin_main_kb(context, update):
    return ReplyKeyboardMarkup(
        list(MAIN_KB.keyboard) + [
            [_label("driver", context, update), _label("dayoff_admin", context, update)],
            [_label("housing_report", context, update)],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def _employee_kb(context, driver=False, admin=False, update=None):
    def l(k): return _label(k,context,update)
    rows=[[l("card"),l("performance")],[l("dayoff"), l("dayoff_history")],
          [l("shift_note")], [l("complaint"),l("suggestion")]]
    if driver: rows.append([l("driver")])
    if admin: rows.append([l("admin"), l("dayoff_admin")])
    rows.append([l("language")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)

def _driver_kb(context, update=None):
    def l(k): return _label(k,context,update)
    return ReplyKeyboardMarkup([[l("trip"),l("trips")],[l("driverreport")],[l("vehicle")],[l("employee")],[l("language")]],resize_keyboard=True)

def _vehicles():
    return _read_json(VEHICLES_FILE, {})

def _save_vehicle(user_id, plate, model, private=False):
    vehicles = _vehicles()
    key = str(user_id)
    existing = vehicles.get(key, [])
    existing = [v for v in existing if v.get("plate", "").casefold() != plate.casefold()]
    existing.append({"plate": plate, "model": model, "private": private})
    vehicles[key] = existing
    _write_json(VEHICLES_FILE, vehicles)

def _t(context, update, uk, en, es):
    return _tr(context, uk, en, es, update)

def _vehicle_display_text(value):
    """Repair legacy double-encoded names for display, without rewriting saved data."""
    if not isinstance(value, str):
        return str(value)
    result = value
    for _ in range(2):
        if not any(marker in result for marker in ("\u00d0", "\u00d1", "\u00c3", "\u00c2", "\u00e2")):
            break
        try:
            try:
                candidate = result.encode("cp1252").decode("utf-8")
            except UnicodeError:
                candidate = result.encode("latin-1").decode("utf-8")
        except (UnicodeError, ValueError):
            break
        if candidate == result:
            break
        result = candidate
    return result

def _vehicle_choices(context, update):
    vs = _vehicles().get(str(update.effective_user.id), [])
    choices = [f"{_vehicle_display_text(v['plate'])} | {_vehicle_display_text(v['model'])}" for v in vs]
    return ReplyKeyboardMarkup([[c] for c in choices] + [['\u2795 NEW / \u041d\u041e\u0412\u0415 / NUEVO'], [_label("cancel", context, update)]], resize_keyboard=True)

def _journal_destinations():
    return _read_json(JOURNAL_DESTINATIONS_FILE, {})


async def cmd_bindjournal(update, context):
    return await group_journals.bind(
        update, context, allowed=is_admin(update), read=_journal_destinations,
        write=lambda data: _write_json(JOURNAL_DESTINATIONS_FILE, data))


async def _publish_journal(context, journal, body):
    return await group_journals.publish(context.bot, _journal_destinations(), journal, body)


async def driver_photo(update, context):
    if update.effective_chat.type != "private" or not (is_driver(update, context) or is_admin(update)):
        return
    if context.user_data.get("wp_mode") != "trip_photo":
        return await guarded_admin(on_photo, update, context) if is_admin(update) else None
    item = context.user_data.get("wp_trip", {})
    if not item.get("end_km") and item.get("end_km") != 0:
        return await update.effective_message.reply_text('Missing odometer / \u041d\u0435\u043c\u0430\u0454 \u043f\u0440\u043e\u0431\u0456\u0433\u0443 / Falta kilometraje')
    if not all(k in item for k in ("date", "vehicle", "plate", "route", "trip_count", "start_km", "end_km")):
        context.user_data.pop("wp_mode", None)
        context.user_data.pop("wp_trip", None)
        return await update.effective_message.reply_text('\u0417\u0430\u043f\u0438\u0441 \u043d\u0435\u043f\u043e\u0432\u043d\u0438\u0439. \u041f\u043e\u0447\u043d\u0456\u0442\u044c \u043f\u043e\u0457\u0437\u0434\u043a\u0443 \u0437\u0430\u043d\u043e\u0432\u043e / Incomplete trip / Viaje incompleto.', reply_markup=_driver_kb(context, update))
    item.update(photo_file_id=update.effective_message.photo[-1].file_id,
                user_id=update.effective_user.id, driver=_journal_name(update.effective_user.id, update.effective_user.full_name),
                created_at=datetime.now().isoformat(timespec="seconds"))
    _append_jsonl(TRIPS_FILE, item)
    delivery = await group_journals.publish_trip(
        context.bot, _journal_destinations(), item, _vehicle_display_text)
    if delivery == "text":
        await update.effective_message.reply_text(_t(context, update,
            "Рейс опубліковано в групі водіїв без фото. Фото збережено в боті.",
            "Trip posted to the drivers' group without the photo. The photo is saved in the bot.",
            "El viaje se publicó en el grupo de conductores sin la foto. La foto está guardada en el bot."))
    elif delivery == "uncertain":
        await update.effective_message.reply_text(_t(context, update,
            "Рейс і фото збережено. Не вдалося підтвердити, чи запис з’явився в групі водіїв.",
            "Trip and photo saved. Posting to the drivers' group could not be confirmed.",
            "El viaje y la foto se guardaron. No se pudo confirmar la publicación en el grupo."))
    elif delivery == "failed":
        await update.effective_message.reply_text(_t(context, update,
            "Рейс збережено, але в групу водіїв його не опубліковано.",
            "Trip saved, but not posted to the driver group.",
            "Viaje guardado, pero no publicado en el grupo de conductores."))
    context.user_data.pop("wp_trip", None)
    context.user_data.pop("wp_mode", None)
    await update.effective_message.reply_text(_t(context,update,'\u2705 \u0417\u0430\u043f\u0438\u0441 \u0456 \u0444\u043e\u0442\u043e \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e.','\u2705 Entry and photo saved.','\u2705 Registro y foto guardados.'), reply_markup=_driver_kb(context,update))

async def _employee_home(update, context):
    context.user_data.pop("wp_mode",None)
    context.user_data.pop("wp_trip",None)
    await update.effective_message.reply_text(
        _tr(context,"\U0001f464 \u041e\u0441\u043e\u0431\u0438\u0441\u0442\u0435 \u043c\u0435\u043d\u044e WorkPuls","\U0001f464 WorkPuls personal menu","\U0001f464 Men\u00fa personal WorkPuls",update),
        reply_markup=_employee_kb(context,is_driver(update, context),is_admin(update),update))

async def _group_entry(update, context):
    """Keep one editable entry message per group; never publish private menus."""
    me = await context.bot.get_me()
    url = f"https://t.me/{me.username}?start=workpuls"
    chat_id = update.effective_chat.id
    registry = _read_json(GROUP_ENTRY_FILE, {})
    body = ("WorkPuls\n"
            "\U0001f1fa\U0001f1e6 \u0412\u0456\u0434\u043a\u0440\u0438\u0442\u0438 \u043e\u0441\u043e\u0431\u0438\u0441\u0442\u0438\u0439 \u043a\u0430\u0431\u0456\u043d\u0435\u0442\n"
            "\U0001f1ec\U0001f1e7 Open your personal account\n"
            "\U0001f1ea\U0001f1f8 Abrir su cuenta personal")
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("\u0412\u0456\u0434\u043a\u0440\u0438\u0442\u0438 WorkPuls", url=url)
    ]])
    async def pin_entry(message_id):
        try:
            await context.bot.pin_chat_message(chat_id=chat_id, message_id=message_id, disable_notification=True)
        except Exception as exc:
            print(f"Group entry pin failed (check bot Pin Messages permission): {exc}", flush=True)
    previous = registry.get(str(chat_id))
    if previous:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id, message_id=int(previous),
                text=body, reply_markup=markup
            )
            await pin_entry(int(previous))
            return
        except Exception as exc:
            if "not modified" in str(exc).lower():
                await pin_entry(int(previous))
                return
            print(f"Group entry edit failed: {exc}", flush=True)
    sent = await context.bot.send_message(chat_id=chat_id, text=body, reply_markup=markup)
    registry[str(chat_id)] = sent.message_id
    _write_json(GROUP_ENTRY_FILE, registry)
    await pin_entry(sent.message_id)

async def _clear_group_keyboard_once(update, context):
    """Telegram reply keyboards need an explicit removal message in the group."""
    chat_id = update.effective_chat.id
    cleaned = _read_json(GROUP_CLEANUP_FILE, {})
    if cleaned.get(str(chat_id)):
        return
    await context.bot.send_message(
        chat_id=chat_id,
        text="WorkPuls: \u0441\u0442\u0430\u0440\u0435 \u043c\u0435\u043d\u044e \u043f\u0440\u0438\u0431\u0440\u0430\u043d\u043e / Old menu cleared / Men\u00fa anterior eliminado.",
        reply_markup=ReplyKeyboardRemove()
    )
    cleaned[str(chat_id)] = True
    _write_json(GROUP_CLEANUP_FILE, cleaned)

async def _delete_group_command(update, context):
    try:
        await update.effective_message.delete()
    except Exception as exc:
        print(f"Group command delete failed: {exc}", flush=True)

async def _group_command(update, context):
    await _delete_group_command(update, context)
    if is_admin(update):
        await _clear_group_keyboard_once(update, context)
        await _group_entry(update, context)

async def cmd_group_open(update, context):
    if update.effective_chat.type != "private":
        return await _group_command(update, context)
    return await safe_start(update, context)

async def _language_prompt(update, context):
    await update.effective_message.reply_text(
        "\U0001f310 \u041e\u0431\u0435\u0440\u0456\u0442\u044c \u043c\u043e\u0432\u0443 / Choose your language / Elija su idioma:",
        reply_markup=ReplyKeyboardMarkup(
            [["\U0001f1fa\U0001f1e6 \u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430", "\U0001f1ec\U0001f1e7 English", "\U0001f1ea\U0001f1f8 Espa\u00f1ol"]],
            resize_keyboard=True
        )
    )

async def _private_home(update, context):
    if is_admin(update):
        context.user_data.pop("wp_mode", None)
        context.user_data.pop("wp_trip", None)
        reset_state(context)
        set_menu(context, "main")
        await update.effective_message.reply_text(
            _tr(context, "\U0001f6e0 \u0410\u0434\u043c\u0456\u043d\u0456\u0441\u0442\u0440\u0430\u0442\u0438\u0432\u043d\u0435 \u043c\u0435\u043d\u044e WorkPuls. /employee \u2014 \u043e\u0441\u043e\u0431\u0438\u0441\u0442\u0435 \u043c\u0435\u043d\u044e.",
                "\U0001f6e0 WorkPuls admin menu. /employee \u2014 personal menu.",
                "\U0001f6e0 Men\u00fa de administraci\u00f3n WorkPuls. /employee \u2014 men\u00fa personal.",
                update),
            reply_markup=_admin_main_kb(context, update)
        )
    else:
        await _employee_home(update, context)

async def safe_start(update, context):
    if update.effective_chat.type != "private":
        return await _group_command(update, context)
    if str(update.effective_user.id) not in _read_json(LANG_FILE, {}):
        return await _language_prompt(update, context)
    return await _private_home(update, context)

async def cmd_language(update, context):
    if update.effective_chat.type == "private":
        await _language_prompt(update, context)

async def cmd_employee(update,context):
    if update.effective_chat.type=="private": await _employee_home(update,context)

async def cmd_driver_admin(update,context):
    if update.effective_chat.type!="private" or not is_admin(update): return
    args=context.args
    if len(args)!=2 or args[0] not in ("add","remove") or not args[1].isdigit():
        await update.message.reply_text("\u0412\u0438\u043a\u043e\u0440\u0438\u0441\u0442\u0430\u043d\u043d\u044f: /driver add TELEGRAM_ID \u0430\u0431\u043e /driver remove TELEGRAM_ID")
        return
    uid=int(args[1])
    if uid in ADMIN_USER_IDS:
        await update.message.reply_text("\u0410\u0434\u043c\u0456\u043d\u0456\u0441\u0442\u0440\u0430\u0442\u043e\u0440 \u0443\u0436\u0435 \u043c\u0430\u0454 \u0434\u043e\u0441\u0442\u0443\u043f \u0434\u043e \u0444\u0443\u043d\u043a\u0446\u0456\u0439 \u0432\u043e\u0434\u0456\u044f.")
        return
    ids=_driver_ids()
    if args[0]=="add": ids.add(uid)
    else: ids.discard(uid)
    _save_driver_ids(ids)
    await update.message.reply_text(f"\u0412\u043e\u0434\u0456\u0439 {uid}: {'\u0434\u043e\u0434\u0430\u043d\u043e' if args[0]=='add' else '\u0432\u0438\u0434\u0430\u043b\u0435\u043d\u043e'}.")

async def _trip_report(update, context, action):
    return await driver_journal.send_trip_report(
        update, context, path=TRIPS_FILE, language=_lang(context, update),
        is_admin=is_admin(update), is_driver=is_driver(update, context),
        action=action, lock=WRITE_LOCK, clean_text=_vehicle_display_text,
        resolve_name=_verified_employee_name)


async def cmd_driverreport(update, context):
    return await _trip_report(update, context, "command")


async def trip_report_callback(update, context):
    return await _trip_report(update, context, "callback")


async def cmd_version(update,context):
    if update.effective_chat.type=="private":
        await update.effective_message.reply_text(f"WorkPuls build: {BOT_BUILD}\nRole: {'admin' if is_admin(update) else 'driver' if is_driver(update, context) else 'employee'}")

async def cmd_resetkeyboard(update,context):
    if update.effective_chat.type!="private": return
    await update.effective_message.reply_text("\u0421\u0442\u0430\u0440\u0443 \u043a\u043b\u0430\u0432\u0456\u0430\u0442\u0443\u0440\u0443 \u043f\u0440\u0438\u0431\u0440\u0430\u043d\u043e.",reply_markup=ReplyKeyboardRemove())
    await safe_start(update,context)

async def cmd_myid(update,context):
    if update.effective_chat.type=="private":
        await update.message.reply_text(f"Telegram ID: {update.effective_user.id}")

def _employee_by_sap(sap):
    matches=[e for e in read_employees() if normalize_text(e.get("sap",""))==sap]
    return matches[0] if len(matches)==1 else None

def _verified_employee_name(uid):
    try:
        # Never use the SAP that a user entered to view a personal card.
        sap = employee_identity.read_links(EMPLOYEE_LINKS_FILE).get(str(uid))
        return employee_identity.db_name(_employee_by_sap(sap)) if sap else ""
    except (OSError, ValueError):
        return ""


def _journal_name(uid, fallback):
    return _verified_employee_name(uid) or " ".join(str(fallback or "—").split())[:100]


def _dayoff_for_group(item):
    verified = _verified_employee_name(item.get("user_id"))
    fallback = " ".join(str(item.get("name") or "—").split())[:100]
    return dict(item, name=verified or f"{fallback} (Telegram, не прив’язано)")


async def cmd_linkemployee(update, context):
    return await employee_identity.manage(
        update, context, is_admin=is_admin(update), path=EMPLOYEE_LINKS_FILE,
        lock=WRITE_LOCK, write=_write_json, lookup=_employee_by_sap)


async def cmd_unlinkemployee(update, context):
    return await employee_identity.manage(
        update, context, is_admin=is_admin(update), path=EMPLOYEE_LINKS_FILE,
        lock=WRITE_LOCK, write=_write_json, lookup=_employee_by_sap, unlink=True)


def _personal_sap(context): return context.user_data.get("wp_sap")

async def cmd_housing_report(update, context):
    return await housing.report(
        update, context, admin=is_admin(update), destinations=_journal_destinations,
        read_rows=lambda: housing.rows_for_report(read_employees(), housing.read(HOUSING_FILE)),
        report_day=datetime.now(days_off.WARSAW).date())


async def cmd_dayoff_journal(update, context):
    if not update.effective_chat or update.effective_chat.type != "private" or not is_admin(update):
        return
    context.user_data.pop("wp_mode", None)
    body, markup = days_off.admin_page(DAYOFF_JOURNAL, resolve_name=_verified_employee_name)
    await update.effective_message.reply_text(body, reply_markup=markup)


async def dayoff_journal_callback(update, context):
    async def publish_decision(item):
        await _publish_journal(context, "shift", group_journals.dayoff_entry(
            _dayoff_for_group(item), days_off.group_date(item), days_off.STATUS[item["status"]][0]))

    await days_off.admin_callback(update, context, journal=DAYOFF_JOURNAL,
                                  authorized=is_admin(update), on_decision=publish_decision,
                                  resolve_name=_verified_employee_name)


async def employee_private_access(update,context):
    message=update.effective_message
    text=(message.text or "").strip()
    ud=context.user_data
    mode=ud.get("wp_mode")
    action=_action(text)
    if action=="cancel" or text=="/cancel": return await _employee_home(update,context)
    if action=="language":
        return await _language_prompt(update, context)
    langs={"\U0001f1fa\U0001f1e6 \u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430":"uk","\U0001f1ec\U0001f1e7 English":"en","\U0001f1ea\U0001f1f8 Espa\u00f1ol":"es"}
    if text in langs:
        language=langs[text]
        all_langs=_read_json(LANG_FILE,{})
        all_langs[str(update.effective_user.id)]=language
        _write_json(LANG_FILE,all_langs)
        ud["wp_lang"]=language
        return await _private_home(update,context)
    if action=="employee": return await _employee_home(update,context)
    if action=="admin" and is_admin(update):
        return await _private_home(update, context)
    if action=="driverreport":
        return await _trip_report(update, context, "menu")
    if action=="housing_report":
        return await cmd_housing_report(update, context)
    if action=="dayoff_admin":
        return await cmd_dayoff_journal(update, context)
    if action=="dayoff_history":
        ud.pop("wp_mode", None)
        return await message.reply_text(days_off.employee_history(
            DAYOFF_JOURNAL, update.effective_user.id, _lang(context, update)))
    if action=="shift_note":
        ud["wp_mode"]="shift_note"
        return await message.reply_text(_t(context, update,
            "Напиши коротку примітку. Бот опублікує її з твоїм іменем у журналі зміни. Не додавай медичні дані, документи чи контакти.",
            "Write a short note. The bot will post it with your name in the shift journal. Do not include health, ID or contact details.",
            "Escribe una nota breve. El bot publicará la nota con tu nombre en el registro del turno. No incluyas datos médicos, documentos ni contactos."),
            reply_markup=ReplyKeyboardMarkup([[_label("cancel",context,update)]], resize_keyboard=True))
    if action=="dayoff":
        ud["wp_mode"]="dayoff_dates"
        return await message.reply_text(_t(context, update,
            "Введи дату або діапазон: 20.12.2026 або 20.12.2026 — 22.12.2026. У журналі зміни будуть твоє ім’я і дати, без причин.",
            "Enter one date or a range: 2026-12-20 or 2026-12-20 — 2026-12-22.",
            "Introduce una fecha o un intervalo: 2026-12-20 o 2026-12-20 — 2026-12-22."),
            reply_markup=ReplyKeyboardMarkup([[_label("cancel",context,update)]], resize_keyboard=True))
    if action=="driver" and (is_driver(update, context) or is_admin(update)):
        ud.pop("wp_mode",None)
        await message.reply_text("\U0001f697 \u041c\u0435\u043d\u044e \u0432\u043e\u0434\u0456\u044f",reply_markup=_driver_kb(context,update))
        return
    if action=="vehicle" and (is_driver(update, context) or is_admin(update)):
        ud["wp_mode"]="vehicle_model"
        await message.reply_text(_t(context,update,'\u0412\u0432\u0435\u0434\u0456\u0442\u044c \u043c\u0430\u0440\u043a\u0443 \u0442\u0430 \u043c\u043e\u0434\u0435\u043b\u044c \u0430\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044f (\u043d\u0430\u043f\u0440\u0438\u043a\u043b\u0430\u0434 Toyota Bus):',"Enter vehicle make and model:",'Introduzca marca y modelo del veh\xedculo:'))
        return
    if action=="trips" and (is_driver(update, context) or is_admin(update)):
        try:
            with open(TRIPS_FILE,encoding="utf-8") as f:
                trips=[x for line in f if line.strip() for x in [json.loads(line)] if x.get("user_id")==update.effective_user.id]
        except FileNotFoundError: trips=[]
        except (ValueError,TypeError):
            await message.reply_text("\u041f\u043e\u043c\u0438\u043b\u043a\u0430 \u0447\u0438\u0442\u0430\u043d\u043d\u044f \u0436\u0443\u0440\u043d\u0430\u043b\u0443 \u043f\u043e\u0457\u0437\u0434\u043e\u043a.")
            return
        if not trips: await message.reply_text("\u0417\u0430\u043f\u0438\u0441\u0456\u0432 \u043f\u043e\u043a\u0438 \u043d\u0435\u043c\u0430\u0454. / No trips yet. / No hay viajes.")
        else:
            lines=[f"{t.get('date','')} | {t.get('plate',t.get('vehicle',''))} | {t.get('route','')} | {t.get('trip_count',1)} runs | {t.get('start_km',0)}â{t.get('end_km',0)} km" for t in trips[-15:]]
            await message.reply_text("\U0001f4cb \u041e\u0441\u0442\u0430\u043d\u043d\u0456 \u043f\u043e\u0457\u0437\u0434\u043a\u0438:\n"+"\n".join(lines))
        return
    if action=="trip" and (is_driver(update, context) or is_admin(update)):
        ud["wp_mode"]="trip_date";ud["wp_trip"]={}
        await message.reply_text("\u0414\u0430\u0442\u0430 \u043f\u043e\u0457\u0437\u0434\u043a\u0438 (\u0420\u0420\u0420\u0420-\u041c\u041c-\u0414\u0414):",reply_markup=ReplyKeyboardMarkup([[_label("cancel",context,update)]],resize_keyboard=True))
        return
    request_types={"complaint":("\u041d\u0430\u043f\u0438\u0448\u0456\u0442\u044c \u0441\u043a\u0430\u0440\u0433\u0443:","Write your complaint:","Escriba su queja:"),
                   "suggestion":("\u041d\u0430\u043f\u0438\u0448\u0456\u0442\u044c \u043f\u0440\u043e\u043f\u043e\u0437\u0438\u0446\u0456\u044e:","Write your suggestion:","Escriba su sugerencia:")}
    if action in request_types:
        ud["wp_mode"]="request_"+action
        await message.reply_text(_tr(context,*request_types[action],update=update),reply_markup=ReplyKeyboardMarkup([[_label("cancel",context,update)]],resize_keyboard=True))
        return
    if action=="schedule":
        return await _employee_home(update,context)
    if action in ("card","performance"):
        sap=_personal_sap(context)
        if not sap:
            ud["wp_mode"]="sap_"+action
            await message.reply_text(_tr(context,"\u0412\u0432\u0435\u0434\u0456\u0442\u044c \u0441\u0432\u0456\u0439 SAP-\u043d\u043e\u043c\u0435\u0440:","Enter your SAP number:","Introduzca su n\u00famero SAP:",update),reply_markup=ReplyKeyboardMarkup([[_label("cancel",context,update)]],resize_keyboard=True))
            return
        return await _show_personal(update,context,action,sap)
    if mode and mode.startswith("sap_"):
        if not text.isascii() or not text.isdigit() or not 8<=len(text)<=12:
            await message.reply_text("SAP: 8\u201312 \u0446\u0438\u0444\u0440 / digits / d\u00edgitos.")
            return
        if not _employee_by_sap(text):
            await message.reply_text("SAP \u043d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e. / SAP not found. / SAP no encontrado.")
            return
        ud["wp_sap"]=text
        action=mode[4:]
        ud.pop("wp_mode",None)
        return await _show_personal(update,context,action,text)
    if mode=="shift_note":
        if not text or len(text) > 500:
            return await message.reply_text(_t(context, update, "До 500 символів.", "Up to 500 characters.", "Hasta 500 caracteres."))
        employee = update.effective_user
        item = {"type": "shift_note", "created_at": datetime.now(days_off.WARSAW).isoformat(timespec="seconds"),
                "user_id": employee.id, "name": _journal_name(employee.id, employee.full_name), "text": text}
        _append_jsonl(REQUESTS_FILE, item)
        await _employee_home(update, context)
        posted = await _publish_journal(context, "shift", f"📝 Примітка до зміни · {_dayoff_for_group(item)['name']}\n{text}")
        return await message.reply_text(_t(context, update,
            "✅ Примітку опубліковано." if posted else "Примітку збережено, але в журнал зміни не опубліковано.",
            "✅ Note posted." if posted else "Note saved, but not posted to the shift journal.",
            "✅ Nota publicada." if posted else "Nota guardada, pero no publicada en el registro del turno."))
    if mode=="dayoff_dates":
        try:
            start, end = days_off.parse_dates(text)
        except ValueError:
            return await message.reply_text(_t(context, update,
                "Вкажи сьогоднішню або майбутню дату у форматі ДД.ММ.РРРР або РРРР-ММ-ДД. Для діапазону друга дата має бути не раніше першої.",
                "Use today or a future date as YYYY-MM-DD. For a range, the end cannot be before the start.",
                "Usa la fecha de hoy o una futura en formato AAAA-MM-DD. La fecha final no puede ser anterior a la inicial."))
        employee = update.effective_user
        item, created = DAYOFF_JOURNAL.submit(employee.id, _journal_name(employee.id, employee.full_name), start, end, _lang(context, update))
        await _employee_home(update, context)
        if created:
            await days_off.notify_admins(context.bot, ADMIN_USER_IDS, item, resolve_name=_verified_employee_name)
            await _publish_journal(context, "shift", group_journals.dayoff_entry(
                _dayoff_for_group(item), days_off.display_date(item), days_off.STATUS["pending"][0]))
        return await message.reply_text(_t(context, update,
            "✅ Заявку збережено. Рішення з’явиться в «Мої заявки».",
            "✅ Request saved. See My requests for the decision.",
            "✅ Solicitud guardada. Consulta la decisión en Mis solicitudes.") if created else _t(context, update,
            "На ці дати вже є заявка. Перевір «Мої заявки».",
            "There is already a request for these dates. Check My requests.",
            "Ya hay una solicitud para estas fechas. Consulta Mis solicitudes."))
    if mode and mode.startswith("request_"):
        if not text: return
        item={"created_at":datetime.now().isoformat(timespec="seconds"),"user_id":update.effective_user.id,"name":_journal_name(update.effective_user.id, update.effective_user.full_name),"type":mode[8:],"text":text}
        _append_jsonl(REQUESTS_FILE,item)
        delivered=0
        for admin_id in ADMIN_USER_IDS:
            try:
                await context.bot.send_message(admin_id,f"\U0001f4e9 WorkPuls: {item['type']}\n\u0412\u0456\u0434: {item['name']} (ID {item['user_id']})\n{text}")
                delivered+=1
            except Exception as exc: print(f"Admin notification failed {admin_id}: {exc}",flush=True)
        await _employee_home(update,context)
        await message.reply_text(f"\u2705 \u0417\u0432\u0435\u0440\u043d\u0435\u043d\u043d\u044f \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e. \u041f\u043e\u0432\u0456\u0434\u043e\u043c\u043b\u0435\u043d\u043e \u0430\u0434\u043c\u0456\u043d\u0456\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0456\u0432: {delivered}/{len(ADMIN_USER_IDS)}")
        return
    if mode=="vehicle_model" and (is_driver(update, context) or is_admin(update)):
        if not text or len(text)>100: return await message.reply_text('Invalid model / \u041d\u0435\u0432\u0456\u0440\u043d\u0430 \u043c\u043e\u0434\u0435\u043b\u044c')
        ud["wp_vehicle_model"]=text; ud["wp_mode"]="vehicle_plate"
        return await message.reply_text(_t(context,update,'\u0412\u0432\u0435\u0434\u0456\u0442\u044c \u0440\u0435\u0454\u0441\u0442\u0440\u0430\u0446\u0456\u0439\u043d\u0438\u0439 \u043d\u043e\u043c\u0435\u0440 \u0430\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044f:',"Enter registration plate:",'Introduzca matr\xedcula:'))
    if mode=="vehicle_plate" and (is_driver(update, context) or is_admin(update)):
        if not 2<=len(text)<=20: return await message.reply_text('Invalid plate / \u041d\u0435\u0432\u0456\u0440\u043d\u0438\u0439 \u043d\u043e\u043c\u0435\u0440')
        ud["wp_vehicle_plate"]=text.upper(); ud["wp_mode"]="vehicle_private"
        return await message.reply_text(_t(context,update,'\u0426\u0435 \u043f\u0440\u0438\u0432\u0430\u0442\u043d\u0438\u0439 \u043f\u0435\u0440\u0435\u0432\u0456\u0437\u043d\u0438\u043a? \u041d\u0430\u043f\u0438\u0448\u0456\u0442\u044c \u0442\u0430\u043a \u0430\u0431\u043e \u043d\u0456.',"Private carrier? Type yes or no.",'\xbfTransportista privado? Escriba s\xed o no.'))
    if mode=="vehicle_private" and (is_driver(update, context) or is_admin(update)):
        yes={'\u0442\u0430\u043a',"yes","si",'s\xed',"y"}; no={'\u043d\u0456',"no","n"}
        if text.casefold() not in yes|no: return await message.reply_text('\u0442\u0430\u043a/\u043d\u0456 \xb7 yes/no \xb7 s\xed/no')
        _save_vehicle(update.effective_user.id,ud.pop("wp_vehicle_plate"),ud.pop("wp_vehicle_model"),text.casefold() in yes)
        pending_trip = isinstance(ud.get("wp_trip"), dict) and bool(ud.get("wp_trip"))
        ud["wp_mode"] = "trip_vehicle" if pending_trip else None
        if not pending_trip: ud.pop("wp_mode", None)
        return await message.reply_text(_t(context,update,'\u2705 \u0410\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044c \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e. \u041e\u0431\u0435\u0440\u0456\u0442\u044c \u0439\u043e\u0433\u043e \u0434\u043b\u044f \u043f\u043e\u0457\u0437\u0434\u043a\u0438.' if pending_trip else '\u2705 \u0410\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044c \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043e.','\u2705 Vehicle saved. Select it for the trip.' if pending_trip else '\u2705 Vehicle saved.','\u2705 Veh\xedculo guardado. Selecci\xf3nelo para el viaje.' if pending_trip else '\u2705 Veh\xedculo guardado.'),reply_markup=_vehicle_choices(context,update) if pending_trip else _driver_kb(context,update))
    if mode=="trip_vehicle" and (is_driver(update, context) or is_admin(update)):
        choices=_vehicles().get(str(update.effective_user.id),[])
        if text=='\u2795 NEW / \u041d\u041e\u0412\u0415 / NUEVO':
            ud["wp_mode"]="vehicle_model"
            return await message.reply_text(_t(context,update,'\u0412\u0432\u0435\u0434\u0456\u0442\u044c \u043c\u0430\u0440\u043a\u0443 \u0442\u0430 \u043c\u043e\u0434\u0435\u043b\u044c. \u041f\u0456\u0441\u043b\u044f \u0437\u0431\u0435\u0440\u0435\u0436\u0435\u043d\u043d\u044f \u043f\u043e\u0432\u0442\u043e\u0440\u043d\u043e \u043d\u0430\u0442\u0438\u0441\u043d\u0456\u0442\u044c \xab\u0417\u0430\u043f\u0438\u0441\u0430\u0442\u0438 \u043f\u043e\u0457\u0437\u0434\u043a\u0443\xbb.',"Enter make and model; then restart Record trip.",'Introduzca marca y modelo; despu\xe9s reinicie Registrar viaje.'))
        match=next((v for v in choices if text==f"{_vehicle_display_text(v['plate'])} | {_vehicle_display_text(v['model'])}"),None)
        if not match:
            return await message.reply_text(_t(context,update,'\u0412\u0438\u0431\u0435\u0440\u0456\u0442\u044c \u0430\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044c \u0437\u0456 \u0441\u043f\u0438\u0441\u043a\u0443 \u0430\u0431\u043e \u0434\u043e\u0434\u0430\u0439\u0442\u0435 \u043d\u043e\u0432\u0438\u0439.',"Choose a saved vehicle or add one.",'Elija un veh\xedculo guardado o a\xf1ada uno.'),reply_markup=_vehicle_choices(context,update))
        ud["wp_trip"].update(vehicle=match["model"],plate=match["plate"],private_carrier=match.get("private",False))
        ud["wp_mode"]="trip_route"
        return await message.reply_text(_t(context,update,'\u041c\u0430\u0440\u0448\u0440\u0443\u0442 (\u0437\u0432\u0456\u0434\u043a\u0438 \u2192 \u043a\u0443\u0434\u0438):','Route (from \u2192 to):','Ruta (desde \u2192 hasta):'))
    if mode=="trip_count" and (is_driver(update, context) or is_admin(update)):
        try:
            count=int(text)
            if not 1<=count<=100: raise ValueError()
        except ValueError:
            return await message.reply_text('1\u2013100')
        ud["wp_trip"]["trip_count"]=count
        ud["wp_mode"]="trip_start"
        return await message.reply_text(_t(context,update,'\u041f\u043e\u043a\u0430\u0437\u043d\u0438\u043a \u043e\u0434\u043e\u043c\u0435\u0442\u0440\u0430 \u043d\u0430 \u043f\u043e\u0447\u0430\u0442\u043a\u0443 (\u043a\u043c):',"Starting odometer (km):",'Od\xf3metro inicial (km):'))
    if mode=="trip_date" and (is_driver(update, context) or is_admin(update)):
        try:
            if datetime.strptime(text,"%Y-%m-%d").strftime("%Y-%m-%d")!=text: raise ValueError()
        except ValueError:
            return await message.reply_text("YYYY-MM-DD")
        ud["wp_trip"]["date"]=text;ud["wp_mode"]="trip_vehicle"
        return await message.reply_text(_t(context,update,'\u041e\u0431\u0435\u0440\u0456\u0442\u044c \u0430\u0432\u0442\u043e\u043c\u043e\u0431\u0456\u043b\u044c:',"Choose vehicle:",'Elija veh\xedculo:'),reply_markup=_vehicle_choices(context,update))
    if mode=="trip_route" and (is_driver(update, context) or is_admin(update)):
        if not text or len(text)>250: return await message.reply_text('Invalid route / \u041d\u0435\u0432\u0456\u0440\u043d\u0438\u0439 \u043c\u0430\u0440\u0448\u0440\u0443\u0442')
        ud["wp_trip"]["route"]=text;ud["wp_mode"]="trip_count"
        return await message.reply_text(_t(context,update,'\u0421\u043a\u0456\u043b\u044c\u043a\u0438 \u0445\u043e\u0434\u043e\u043a \u0432\u0438\u043a\u043e\u043d\u0430\u043d\u043e (\u0447\u0438\u0441\u043b\u043e)?',"How many runs (number)?",'\xbfCu\xe1ntos viajes (n\xfamero)?'))
    if mode=="trip_start" and (is_driver(update, context) or is_admin(update)):
        try:
            km=int(text)
            if km<0: raise ValueError()
        except ValueError: return await message.reply_text('Invalid odometer / \u041d\u0435\u0432\u0456\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0431\u0456\u0433')
        ud["wp_trip"]["start_km"]=km;ud["wp_mode"]="trip_end"
        return await message.reply_text(_t(context,update,'\u041f\u043e\u043a\u0430\u0437\u043d\u0438\u043a \u043e\u0434\u043e\u043c\u0435\u0442\u0440\u0430 \u043d\u0430\u043f\u0440\u0438\u043a\u0456\u043d\u0446\u0456 (\u043a\u043c):',"Ending odometer (km):",'Od\xf3metro final (km):'))
    if mode=="trip_end" and (is_driver(update, context) or is_admin(update)):
        try:
            end=int(text);start=ud["wp_trip"]["start_km"]
            if end<start or end<0: raise ValueError()
        except (ValueError,KeyError,TypeError):
            await message.reply_text("\u041a\u0456\u043d\u0446\u0435\u0432\u0438\u0439 \u043f\u0440\u043e\u0431\u0456\u0433 \u043c\u0430\u0454 \u0431\u0443\u0442\u0438 \u043d\u0435 \u043c\u0435\u043d\u0448\u0438\u043c \u0437\u0430 \u043f\u043e\u0447\u0430\u0442\u043a\u043e\u0432\u0438\u0439.")
            return
        ud["wp_trip"]["end_km"]=end
        ud["wp_mode"]="trip_photo"
        await message.reply_text(_t(context, update,
            "Надішліть фото одометра без сторонніх документів чи людей. Фото з рейсом буде опубліковане в журналі водіїв, якщо його підключено.",
            "Send a photo of the odometer only. The photo and trip will appear in the drivers' journal if it is connected.",
            "Envía una foto solo del odómetro. La foto y el viaje se publicarán en el registro de conductores si está conectado."))
        return
    await _employee_home(update,context)

async def _show_personal(update,context,action,sap):
    emp=_employee_by_sap(sap)
    if not emp:
        context.user_data.pop("wp_sap",None)
        await update.effective_message.reply_text("SAP \u043d\u0435 \u0437\u043d\u0430\u0439\u0434\u0435\u043d\u043e. \u0412\u0456\u0434\u043a\u0440\u0438\u0439\u0442\u0435 \u043c\u0435\u043d\u044e \u0456 \u0432\u0432\u0435\u0434\u0456\u0442\u044c \u043d\u043e\u043c\u0435\u0440 \u0437\u043d\u043e\u0432\u0443.")
        return
    if action not in ("card", "performance"): return
    try:
        # Viewing another SAP via the legacy menu does not expose housing.
        own_card = employee_identity.read_links(EMPLOYEE_LINKS_FILE).get(str(update.effective_user.id)) == sap
    except (OSError, ValueError):
        own_card = False
    body = format_employee_card(emp, read_perf(), include_housing=own_card)
    await update.effective_message.reply_text(body,reply_markup=_employee_kb(context,is_driver(update, context),is_admin(update),update))

async def guarded_admin(handler,update,context):
    if not is_admin(update) or update.effective_chat.type!="private":
        if update.effective_chat.type=="private" and update.effective_message:
            await update.effective_message.reply_text("\u26d4 \u0414\u043e\u0441\u0442\u0443\u043f \u043b\u0438\u0448\u0435 \u0434\u043b\u044f \u0430\u0434\u043c\u0456\u043d\u0456\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u0430.")
        elif update.callback_query: await update.callback_query.answer("\u0414\u043e\u0441\u0442\u0443\u043f \u0437\u0430\u0431\u043e\u0440\u043e\u043d\u0435\u043d\u043e",show_alert=True)
        return
    return await handler(update,context)

async def safe_text(update,context):
    if update.effective_chat.type!="private": return
    text=(update.effective_message.text or "").strip()
    ud=context.user_data
    if is_admin(update) and text in (BTN_EMPLOYEE_MENU, BTN_WORK_MENU, BTN_BACK):
        ud.pop("wp_mode", None)
        ud.pop("wp_trip", None)
        reset_state(context)
        if text == BTN_EMPLOYEE_MENU:
            set_menu(context, "employee")
            return await show_employee_menu(update, context)
        if text == BTN_WORK_MENU:
            set_menu(context, "work")
            return await show_work_menu(update, context)
        return await _private_home(update, context)
    if ud.get("wp_mode") or _action(text) or text in ("\U0001f1fa\U0001f1e6 \u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430","\U0001f1ec\U0001f1e7 English","\U0001f1ea\U0001f1f8 Espa\u00f1ol"):
        return await employee_private_access(update,context)
    if is_admin(update): return await on_text(update,context)
    return await employee_private_access(update,context)

# ==============================
# MAIN
# ==============================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    copy_legacy_root_files_to_data_if_needed()
    migrate_old_local_if_needed()
    ensure_all_files()
    try:
        migrate_rows_surname_to_sap()
    except Exception as e:
        print(f"Migration warning: {e}")

    print(f"WORKPULS STARTUP: build={BOT_BUILD}, source={__file__}, admins={len(ADMIN_USER_IDS)}", flush=True)
    async def _post_init(application):
        # Telegram command suggestions: none in groups; only private commands.
        try:
            await application.bot.set_my_commands([], scope=BotCommandScopeAllGroupChats())
            await application.bot.set_my_commands([
                BotCommand("start", "Open WorkPuls"),
                BotCommand("version", "Bot version"),
                BotCommand("employee", "Personal menu"),
                BotCommand("language", "Choose language"),
            ], scope=BotCommandScopeAllPrivateChats())
        except Exception as exc:
            print(f"Command menu setup failed: {exc}", flush=True)

    app = ApplicationBuilder().token(BOT_TOKEN).post_init(_post_init).build()
    app.add_handler(CommandHandler("start", safe_start))
    app.add_handler(CommandHandler("open", cmd_group_open))
    app.add_handler(CommandHandler("employee", cmd_employee))
    app.add_handler(CommandHandler("language", cmd_language))
    app.add_handler(CommandHandler("menu", safe_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler("linkemployee", cmd_linkemployee))
    app.add_handler(CommandHandler("unlinkemployee", cmd_unlinkemployee))
    app.add_handler(CommandHandler("version", cmd_version))
    app.add_handler(CommandHandler("resetkeyboard", cmd_resetkeyboard))
    app.add_handler(CommandHandler("driver", cmd_driver_admin))
    app.add_handler(CommandHandler("driverreport", cmd_driverreport))
    app.add_handler(CommandHandler("dayoffjournal", cmd_dayoff_journal))
    app.add_handler(CommandHandler("housingreport", cmd_housing_report))
    app.add_handler(CallbackQueryHandler(cmd_housing_report, pattern=r"^wphr:[a-f0-9]{16}$"))
    app.add_handler(CommandHandler("bindjournal", cmd_bindjournal))
    app.add_handler(CallbackQueryHandler(trip_report_callback, pattern=driver_journal.CALLBACK_PATTERN))
    app.add_handler(CallbackQueryHandler(dayoff_journal_callback, pattern=r"^wpdo:"))
    app.add_handler(CommandHandler("chatid", lambda u, c: guarded_admin(cmd_chatid, u, c)))
    app.add_handler(CommandHandler("paths", lambda u, c: guarded_admin(cmd_paths, u, c)))
    app.add_handler(CommandHandler("ocrtest", lambda u, c: guarded_admin(cmd_ocrtest, u, c)))
    app.add_handler(CallbackQueryHandler(lambda u, c: guarded_admin(employee_callback, u, c), pattern=r"^emp:"))
    app.add_handler(CallbackQueryHandler(lambda u, c: guarded_admin(inactive_callback, u, c), pattern=r"^inactive:"))
    app.add_handler(CallbackQueryHandler(lambda u, c: guarded_admin(weekly_callback, u, c), pattern=r"^weekly:"))
    app.add_handler(CallbackQueryHandler(lambda u, c: guarded_admin(roster_callback, u, c), pattern=r"^roster:"))
    app.add_handler(CallbackQueryHandler(lambda u, c: guarded_admin(workplace_callback, u, c), pattern=r"^wp:"))
    app.add_handler(MessageHandler(filters.Document.ALL, lambda u, c: guarded_admin(on_document, u, c)))
    app.add_handler(MessageHandler(filters.PHOTO, driver_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, safe_text))
    app.run_polling(close_loop=False, drop_pending_updates=True)

if __name__ == "__main__":
    main()
