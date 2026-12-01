import os
import requests
import asyncio
import json
import fitz
import hashlib
import shutil
from datetime import datetime, timedelta, time
from pathlib import Path
from dotenv import load_dotenv
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
import re

load_dotenv()
BOT_TOKEN = os.getenv('BOT_TOKEN')

DEVELOPER_NAME = "Дмитрий"
DEVELOPER_CONTACT = "@kto_to2738"

CITY = "Ханты-Мансийск"
LAT = 61.0
LON = 69.0

# Официальные нормативы актировок для Ханты-Мансийска
AKTIROVKA_RULES = {
    '1-4': [
        {'wind_max': 0, 'temp': -29},
        {'wind_max': 5, 'temp': -27},
        {'wind_max': 10, 'temp': -25},
        {'wind_max': 999, 'temp': -24},
    ],
    '1-8': [
        {'wind_max': 0, 'temp': -32},
        {'wind_max': 5, 'temp': -30},
        {'wind_max': 10, 'temp': -28},
        {'wind_max': 999, 'temp': -27},
    ],
    '1-11': [
        {'wind_max': 0, 'temp': -36},
        {'wind_max': 5, 'temp': -34},
        {'wind_max': 10, 'temp': -32},
        {'wind_max': 999, 'temp': -31},
    ]
}

# Файлы для данных
USERS_FILE = "bot_users.json"
USER_DATA_FILE = "user_classes.json"
USER_SETTINGS_FILE = "user_settings.json"
USER_FAVORITES_FILE = "user_favorites.json"
CACHE_DIR = "pdf_cache"
LAST_SCHEDULE_FILE = "last_schedule.json"  # хранит уже отправленные расписания на завтра
LAST_AKTIR_FORECAST_FILE = "last_aktir_forecast.json"  # дата последней вечерней рассылки прогноза актировки

# Константы для классов
FIRST_SHIFT_CLASSES = ['5', '9', '10', '11']
SECOND_SHIFT_CLASSES = ['6', '7', '8']
ELEMENTARY_CLASSES = ['1', '2', '3', '4']
LETTERS = ['А', 'Б', 'В', 'Г', 'Д', 'Е', 'Ж', 'З']

# Календарь праздников
HOLIDAYS = {
    '2025-09-01': 'День знаний 🎓',
    '2025-10-05': 'День учителя 👨‍🏫',
    '2025-11-04': 'День народного единства 🇷🇺',
    '2025-12-30': 'Зимние каникулы начинаются ⛄',
    '2026-01-01': 'Новый год 🎄',
    '2026-01-07': 'Рождество ✨',
    '2026-01-11': 'Зимние каникулы заканчиваются 📚',
    '2026-02-23': 'День защитника Отечества 💪',
    '2026-03-08': 'Международный женский день 🌷',
    '2026-03-23': 'Весенние каникулы начинаются 🌱',
    '2026-03-29': 'Весенние каникулы заканчиваются 📖',
    '2026-05-01': 'Праздник Весны и Труда 🌸',
    '2026-05-09': 'День Победы 🎖️',
    '2026-05-25': 'Последний звонок 🔔'
}

# === РАБОТА С ПОЛЬЗОВАТЕЛЯМИ ===
def load_users():
    try:
        with open(USERS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_users(users):
    with open(USERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

def add_user(user_id, username, first_name):
    users = load_users()
    if str(user_id) not in users:
        users[str(user_id)] = {
            'username': username,
            'first_name': first_name,
            'first_seen': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'last_seen': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        save_users(users)
        return True
    else:
        users[str(user_id)]['last_seen'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        save_users(users)
        return False

def load_user_classes():
    try:
        with open(USER_DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_user_classes(data):
    with open(USER_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# === НАСТРОЙКИ ПОЛЬЗОВАТЕЛЕЙ ===
def load_user_settings():
    try:
        with open(USER_SETTINGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_user_settings(data):
    with open(USER_SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_user_settings(user_id):
    settings = load_user_settings()
    user_id_str = str(user_id)
    
    if user_id_str not in settings:
        settings[user_id_str] = {
            'class': None,
            'shift': None,
            'format': 'png',
            'show_aktivirovka': True,
            'notifications': True,  # по умолчанию включены
            'first_setup': True
        }
        save_user_settings(settings)
        print(f"🔧 Созданы настройки для {user_id}")
    
    return settings[user_id_str]

def update_user_setting(user_id, key, value):
    settings = load_user_settings()
    user_id_str = str(user_id)
    
    if user_id_str not in settings:
        settings[user_id_str] = {}
    
    settings[user_id_str][key] = value
    save_user_settings(settings)
    print(f"⚙️ Обновлена настройка для {user_id}: {key} = {value}")

# === ИЗБРАННОЕ ===
def load_favorites():
    try:
        with open(USER_FAVORITES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_favorites(data):
    with open(USER_FAVORITES_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def get_user_favorites(user_id):
    favorites = load_favorites()
    user_id_str = str(user_id)
    
    if user_id_str not in favorites:
        favorites[user_id_str] = []
        save_favorites(favorites)
    
    return favorites[user_id_str]

def add_favorite(user_id, class_name):
    favorites = load_favorites()
    user_id_str = str(user_id)
    
    if user_id_str not in favorites:
        favorites[user_id_str] = []
    
    if class_name not in favorites[user_id_str]:
        favorites[user_id_str].append(class_name)
        save_favorites(favorites)
        return True
    return False

def remove_favorite(user_id, class_name):
    favorites = load_favorites()
    user_id_str = str(user_id)
    
    if user_id_str in favorites and class_name in favorites[user_id_str]:
        favorites[user_id_str].remove(class_name)
        save_favorites(favorites)
        return True
    return False

# === ХРАНЕНИЕ УЖЕ ОТПРАВЛЕННЫХ РАСПИСАНИЙ ===
def load_last_schedules():
    try:
        with open(LAST_SCHEDULE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_last_schedules(data):
    with open(LAST_SCHEDULE_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_last_aktir_forecast():
    try:
        with open(LAST_AKTIR_FORECAST_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_last_aktir_forecast(data):
    with open(LAST_AKTIR_FORECAST_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# === ОСТАЛЬНЫЕ ФУНКЦИИ ===
def check_holiday():
    today = datetime.now().strftime('%Y-%m-%d')
    return HOLIDAYS.get(today)

def get_class_shift(class_name):
    if not class_name:
        return None
    
    first_char = class_name[0]
    
    if first_char in ELEMENTARY_CLASSES:
        return "2" if first_char in ['2', '4'] else "1"
    elif first_char in FIRST_SHIFT_CLASSES:
        return "1"
    elif first_char in SECOND_SHIFT_CLASSES:
        return "2"
    else:
        return None

def get_grade_category(class_name):
    if not class_name:
        return '1-11'
    
    first_char = class_name[0]
    try:
        grade = int(first_char)
        if grade <= 4:
            return '1-4'
        elif grade <= 8:
            return '1-8'
        else:
            return '1-11'
    except:
        return '1-11'

async def check_aktivirovka(class_name):
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": LAT,
            "longitude": LON,
            "current": ["temperature_2m", "wind_speed_10m", "relative_humidity_2m", "weather_code"],
            "timezone": "Asia/Yekaterinburg"
        }
        
        response = requests.get(url, params=params, timeout=10)
        data = response.json()
        current = data['current']
        current_temp = current['temperature_2m']
        wind_speed = current['wind_speed_10m']
        humidity = current['relative_humidity_2m']
        
        if not class_name:
            return False, current_temp, None
        
        category = get_grade_category(class_name)
        rules = AKTIROVKA_RULES.get(category, AKTIROVKA_RULES['1-11'])
        
        temp_limit = None
        wind_category = ""
        for rule in rules:
            if wind_speed <= rule['wind_max']:
                temp_limit = rule['temp']
                if rule['wind_max'] == 0:
                    wind_category = "без ветра"
                elif rule['wind_max'] == 5:
                    wind_category = "ветер до 5 м/с"
                elif rule['wind_max'] == 10:
                    wind_category = "ветер 5-10 м/с"
                else:
                    wind_category = "ветер более 10 м/с"
                break
        
        is_cold = current_temp <= temp_limit
        weather_desc = get_weather_description(current.get('weather_code', 0))
        
        if is_cold:
            message = (
                f"❄️ **АКТИРОВКА!**\n\n"
                f"🏫 {category} классы\n"
                f"🌡 Температура: {current_temp}°C\n"
                f"💨 Ветер: {wind_speed} м/с ({wind_category})\n"
                f"📊 Норма: при {wind_category} — {temp_limit}°C\n"
                f"💧 Влажность: {humidity}%\n"
                f"☁️ {weather_desc}\n\n"
                f"Занятия отменяются! 🏠"
            )
        else:
            message = (
                f"🌡 **Нет актировки**\n\n"
                f"🏫 {category} классы\n"
                f"🌡 Температура: {current_temp}°C\n"
                f"💨 Ветер: {wind_speed} м/с ({wind_category})\n"
                f"📊 Норма: при {wind_category} — {temp_limit}°C\n"
                f"💧 Влажность: {humidity}%\n"
                f"☁️ {weather_desc}\n\n"
                f"Занятия проводятся в обычном режиме ✅"
            )
        
        return is_cold, current_temp, message
        
    except Exception as e:
        print(f"Ошибка проверки актировки: {e}")
        return False, None, "❌ Не удалось проверить актировку"

def get_weather_description(code):
    weather_codes = {
        0: "Ясно ☀️",
        1: "Преимущественно ясно 🌤",
        2: "Переменная облачность ⛅",
        3: "Пасмурно ☁️",
        45: "Туман 🌫",
        48: "Изморозь 🌫",
        51: "Легкая морось 🌧",
        61: "Небольшой дождь 🌦",
        71: "Легкий снег 🌨",
        95: "Гроза ⛈"
    }
    return weather_codes.get(code, "☁️")

async def get_tomorrow_hourly_forecast():
    """
    Получает почасовой прогноз на завтра.
    Возвращает dict с ключами 'times', 'temps', 'winds', 'codes' или None при ошибке.
    """
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": LAT,
            "longitude": LON,
            "hourly": ["temperature_2m", "wind_speed_10m", "weather_code"],
            "timezone": "Asia/Yekaterinburg",
            "forecast_days": 2
        }
        response = requests.get(url, params=params, timeout=15)
        data = response.json()
        hourly = data.get("hourly", {})
        
        times = hourly.get("time", [])
        temps = hourly.get("temperature_2m", [])
        winds = hourly.get("wind_speed_10m", [])
        codes = hourly.get("weather_code", [])
        
        if not times:
            return None
        
        return {
            "times": times,
            "temps": temps,
            "winds": winds,
            "codes": codes
        }
    except Exception as e:
        print(f"Ошибка получения почасового прогноза: {e}")
        return None

def extract_window_stats(hourly_data: dict, target_date: datetime, start_hour: int, end_hour: int):
    """
    Из почасового прогноза берёт данные в окне [start_hour, end_hour) на указанную дату.
    Возвращает (min_temp, max_wind, weather_code) или (None, None, None).
    """
    if not hourly_data:
        return None, None, None
    
    date_str = target_date.strftime("%Y-%m-%d")
    window_temps = []
    window_winds = []
    window_codes = []
    
    for i, t_str in enumerate(hourly_data["times"]):
        # формат: "2026-12-02T07:00"
        if not t_str.startswith(date_str):
            continue
        try:
            hour = int(t_str[11:13])
        except:
            continue
        if start_hour <= hour < end_hour:
            window_temps.append(hourly_data["temps"][i])
            window_winds.append(hourly_data["winds"][i])
            window_codes.append(hourly_data["codes"][i])
    
    if not window_temps:
        return None, None, None
    
    min_temp = min(window_temps)
    max_wind = max(window_winds)
    # берём код погоды в самый холодный час
    coldest_idx = window_temps.index(min_temp)
    weather_code = window_codes[coldest_idx]
    return min_temp, max_wind, weather_code

def get_aktivirovka_risk_for_window(min_temp: float, max_wind: float) -> dict:
    """
    Проверяет риск актировки по температуре и ветру для всех категорий.
    Возвращает {category: (is_risk, temp_limit, wind_category)}
    """
    result = {}
    for category, rules in AKTIROVKA_RULES.items():
        temp_limit = None
        wind_category = ""
        for rule in rules:
            if max_wind <= rule['wind_max']:
                temp_limit = rule['temp']
                if rule['wind_max'] == 0:
                    wind_category = "без ветра"
                elif rule['wind_max'] == 5:
                    wind_category = "ветер до 5 м/с"
                elif rule['wind_max'] == 10:
                    wind_category = "ветер 5-10 м/с"
                else:
                    wind_category = "ветер более 10 м/с"
                break
        is_risk = min_temp <= temp_limit if temp_limit is not None else False
        result[category] = (is_risk, temp_limit, wind_category)
    return result

def get_shift_for_class(class_name: str) -> str:
    """Возвращает '1' или '2' для класса."""
    if not class_name:
        return "1"
    first = class_name[0]
    if first in ELEMENTARY_CLASSES:
        return "2" if first in ['2', '4'] else "1"
    if first in FIRST_SHIFT_CLASSES:
        return "1"
    if first in SECOND_SHIFT_CLASSES:
        return "2"
    return "1"

async def send_evening_aktivirovka_forecast(context: ContextTypes.DEFAULT_TYPE):
    """
    Вечерняя рассылка погоды и прогноза актировки на завтра.
    Смотрит погоду:
      • 1 смена  — в окне 07:00–08:00
      • 2 смена  — в окне 11:00–14:00
    Отправляется каждый будний день в 19:30 (если включены уведомления).
    """
    print(f"🌤 [{datetime.now().strftime('%H:%M:%S')}] Прогноз погоды и актировки на завтра...")
    
    tomorrow = datetime.now() + timedelta(days=1)
    
    if tomorrow.weekday() >= 5:
        print("   Завтра выходной — рассылку пропускаем")
        return
    
    last_data = load_last_aktir_forecast()
    today_str = datetime.now().strftime('%Y-%m-%d')
    if last_data.get('date') == today_str:
        print("   Прогноз уже отправлялся сегодня")
        return
    
    hourly = await get_tomorrow_hourly_forecast()
    if not hourly:
        print("   Не удалось получить почасовой прогноз")
        return
    
    # Окна по сменам
    # 1 смена: 7–8 часов
    t1, w1, c1 = extract_window_stats(hourly, tomorrow, 7, 8)
    # 2 смена: 11–14 часов
    t2, w2, c2 = extract_window_stats(hourly, tomorrow, 11, 14)
    
    if t1 is None and t2 is None:
        print("   Нет данных по нужным часам")
        return
    
    risks1 = get_aktivirovka_risk_for_window(t1, w1) if t1 is not None else {}
    risks2 = get_aktivirovka_risk_for_window(t2, w2) if t2 is not None else {}
    
    # Общая погода на завтра (за весь день) — мин/макс температура
    day_temps = []
    day_codes = []
    date_str_tmr = tomorrow.strftime("%Y-%m-%d")
    for i, t_str in enumerate(hourly["times"]):
        if t_str.startswith(date_str_tmr):
            day_temps.append(hourly["temps"][i])
            day_codes.append(hourly["codes"][i])
    
    day_min = min(day_temps) if day_temps else None
    day_max = max(day_temps) if day_temps else None
    # код погоды в середине дня (около 12:00) или самый частый
    mid_code = day_codes[len(day_codes)//2] if day_codes else 0
    weather_desc = get_weather_description(mid_code)
    
    # Формируем сообщение: погода + актировка
    date_human = tomorrow.strftime("%d.%m")
    lines = [
        f"🌤 **Погода и актировка на завтра ({date_human})**\n",
        f"📍 {CITY}",
        f"🌡 За день: **{day_min}…{day_max}°C**" if day_min is not None else "",
        f"☁️ {weather_desc}",
        ""
    ]
    
    if t1 is not None:
        risk_cats1 = [cat for cat, (is_risk, _, _) in risks1.items() if is_risk]
        wind_cat1 = risks1.get('1-4', (False, None, ""))[2] or risks1.get('1-11', (False, None, ""))[2]
        weather1 = get_weather_description(c1) if c1 is not None else ""
        lines.append(f"🔵 **1 смена (07:00–08:00)**")
        lines.append(f"🌡 {t1}°C  ·  💨 {w1} м/с ({wind_cat1})")
        if weather1:
            lines.append(f"☁️ {weather1}")
        if risk_cats1:
            lines.append(f"⚠️ Возможна актировка для: **{', '.join(risk_cats1)}**")
        else:
            lines.append("✅ Актировки не ожидается")
        lines.append("")
    
    if t2 is not None:
        risk_cats2 = [cat for cat, (is_risk, _, _) in risks2.items() if is_risk]
        wind_cat2 = risks2.get('1-4', (False, None, ""))[2] or risks2.get('1-11', (False, None, ""))[2]
        weather2 = get_weather_description(c2) if c2 is not None else ""
        lines.append(f"🟠 **2 смена (11:00–14:00)**")
        lines.append(f"🌡 {t2}°C  ·  💨 {w2} м/с ({wind_cat2})")
        if weather2:
            lines.append(f"☁️ {weather2}")
        if risk_cats2:
            lines.append(f"⚠️ Возможна актировка для: **{', '.join(risk_cats2)}**")
        else:
            lines.append("✅ Актировки не ожидается")
        lines.append("")
    
    lines.append("Следите за официальными объявлениями школы!")
    base_message = "\n".join([l for l in lines if l is not None])
    
    # Рассылка всегда (погода + актировка), персонализируем по смене
    user_classes = load_user_classes()
    settings_all = load_user_settings()
    
    sent_count = 0
    for user_id_str, class_name in user_classes.items():
        if not class_name:
            continue
        
        user_settings = settings_all.get(user_id_str, {})
        if not user_settings.get('notifications', True):
            continue
        
        shift = get_shift_for_class(class_name)
        category = get_grade_category(class_name)
        
        if shift == "1" and t1 is not None:
            is_risk, limit, wcat = risks1.get(category, (False, None, ""))
            personal = (
                f"\n\n👤 Твой класс **{class_name}** (1 смена, {category})\n"
                + (f"⚠️ Риск актировки: да (порог {limit}°C)" if is_risk else "✅ Для тебя актировки не ожидается")
            )
        elif shift == "2" and t2 is not None:
            is_risk, limit, wcat = risks2.get(category, (False, None, ""))
            personal = (
                f"\n\n👤 Твой класс **{class_name}** (2 смена, {category})\n"
                + (f"⚠️ Риск актировки: да (порог {limit}°C)" if is_risk else "✅ Для тебя актировки не ожидается")
            )
        else:
            personal = ""
        
        try:
            await context.bot.send_message(
                chat_id=int(user_id_str),
                text=base_message + personal,
                parse_mode='Markdown'
            )
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            print(f"   ✗ Не удалось отправить {user_id_str}: {e}")
    
    print(f"   ✅ Прогноз погоды/актировки отправлен {sent_count} пользователям")
    save_last_aktir_forecast({
        'date': today_str,
        'shift1': {'temp': t1, 'wind': w1},
        'shift2': {'temp': t2, 'wind': w2},
        'day_min': day_min,
        'day_max': day_max,
        'sent': True
    })

# === КЭШИРОВАНИЕ PDF ===
def ensure_cache_dir():
    Path(CACHE_DIR).mkdir(exist_ok=True)

def get_cache_path(url: str) -> str:
    url_hash = hashlib.md5(url.encode()).hexdigest()
    return f"{CACHE_DIR}/{url_hash}.pdf"

def is_cache_valid(cache_path: str) -> bool:
    if not os.path.exists(cache_path):
        return False
    
    file_time = datetime.fromtimestamp(os.path.getmtime(cache_path))
    now = datetime.now()
    return (now - file_time).days < 3

def cleanup_cache(max_age_days: int = 7):
    ensure_cache_dir()
    now = datetime.now()
    
    deleted = 0
    for filename in os.listdir(CACHE_DIR):
        file_path = os.path.join(CACHE_DIR, filename)
        if os.path.isfile(file_path):
            file_time = datetime.fromtimestamp(os.path.getmtime(file_path))
            if (now - file_time).days > max_age_days:
                os.remove(file_path)
                deleted += 1
    
    if deleted > 0:
        print(f"🧹 Очищено {deleted} старых файлов кэша")

# === КЭШИРОВАНИЕ РАСПИСАНИЯ ЗВОНКОВ ===
BELLS_CACHE = {}
BELLS_CACHE_TIME = None

def get_bells_schedule():
    global BELLS_CACHE, BELLS_CACHE_TIME
    
    now = datetime.now()
    if BELLS_CACHE_TIME and (now - BELLS_CACHE_TIME).seconds < 3600:
        return BELLS_CACHE
    
    today = now
    weekday = today.weekday()
    
    if weekday == 5 or weekday == 6:
        text = "📅 Суббота (внеурочная деятельность):\n"
        times = ['08:00-08:35', '08:40-09:15', '09:20-09:55', '10:00-10:35',
                 '10:40-11:15', '11:20-11:55', '12:00-12:35', '12:40-13:15', '13:20-13:55']
        for i, time in enumerate(times):
            text += f"{i+1}. {time}\n"
    else:
        is_monday = (weekday == 0)
        shift1_times = [
            '08:00-08:40', '08:45-09:25', '09:40-10:20', '10:35-11:15',
            '11:25-12:05', '12:15-12:55', '13:00-13:40', '14:00-14:40'
        ]
        shift2_times = [
            '13:00-13:40', '14:00-14:40', '14:55-15:35', '15:50-16:30',
            '16:40-17:20', '17:30-18:10', '18:15-18:55'
        ]
        
        if is_monday:
            shift1_times = shift1_times[:7]
            shift2_times = shift2_times[:6]
        
        text = f"**{'ПОНЕДЕЛЬНИК' if is_monday else 'ВТОРНИК-ПЯТНИЦА'}**\n\n"
        text += "🔵 1 СМЕНА:\n"
        for i, time in enumerate(shift1_times):
            text += f"{i+1}. {time}\n"
        
        text += "\n🟠 2 СМЕНА:\n"
        for i, time in enumerate(shift2_times):
            text += f"{i+1}. {time}\n"
    
    BELLS_CACHE = text
    BELLS_CACHE_TIME = now
    return text

# === КЛАВИАТУРЫ ===
def get_main_keyboard(user_id=None):
    keyboard = [
        [KeyboardButton("🌤 Погода сейчас")],
        [KeyboardButton("🏫 Моя школа"), KeyboardButton("⭐ Избранное")],
        [KeyboardButton("❓ Помощь"), KeyboardButton("⚙️ Настройки")]
    ]
    
    if user_id:
        user_classes = load_user_classes()
        if str(user_id) in user_classes:
            class_name = user_classes[str(user_id)]
            keyboard.insert(0, [KeyboardButton(f"📚 Расписание ({class_name})")])
    
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_school_keyboard():
    keyboard = [
        [KeyboardButton("🔢 Выбрать класс"), KeyboardButton("📅 Расписание звонков")],
        [KeyboardButton("📅 На сегодня"), KeyboardButton("📅 На завтра")],
        [KeyboardButton("🏠 На главную")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_shift_keyboard():
    keyboard = [
        [KeyboardButton("🏫 Начальная школа (1-4)")],
        [KeyboardButton("1 смена (5, 9, 10, 11)")],
        [KeyboardButton("2 смена (6, 7, 8)")],
        [KeyboardButton("🏠 На главную")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_class_number_keyboard(shift):
    if shift == "🏫 Начальная школа (1-4)":
        numbers = ['1', '2', '3', '4']
    elif shift == "1 смена (5, 9, 10, 11)":
        numbers = ['5', '9', '10', '11']
    else:
        numbers = ['6', '7', '8']
    
    keyboard = []
    row = []
    for i, number in enumerate(numbers):
        row.append(KeyboardButton(f"{number}"))
        if (i + 1) % 4 == 0:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    
    keyboard.append([KeyboardButton("🏠 На главную")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_class_letter_keyboard(class_number):
    keyboard = []
    row = []
    for i, letter in enumerate(LETTERS):
        row.append(KeyboardButton(f"{class_number}{letter}"))
        if (i + 1) % 4 == 0:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    
    keyboard.append([KeyboardButton("🏠 На главную")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_format_keyboard():
    keyboard = [
        [KeyboardButton("📄 PDF"), KeyboardButton("🖼 PNG")],
        [KeyboardButton("🏠 На главную")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_settings_keyboard():
    keyboard = [
        [KeyboardButton("📚 Мой класс"), KeyboardButton("📦 Формат")],
        [KeyboardButton("🌨️ Актировка"), KeyboardButton("🔔 Уведомления")],
        [KeyboardButton("🏠 На главную")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_notifications_keyboard():
    keyboard = [
        [KeyboardButton("🔔 Включить"), KeyboardButton("🔕 Выключить")],
        [KeyboardButton("◀️ Назад")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_schedule_inline_keyboard(class_name, format_type):
    keyboard = []
    if format_type == "pdf":
        keyboard.append([InlineKeyboardButton("🖼 В PNG", callback_data=f"convert_{class_name}_png")])
    else:
        keyboard.append([InlineKeyboardButton("📄 В PDF", callback_data=f"convert_{class_name}_pdf")])
    keyboard.append([InlineKeyboardButton("📤 Отправить другу", callback_data=f"share_{class_name}")])
    return InlineKeyboardMarkup(keyboard)

def get_favorites_keyboard(user_id):
    favorites = get_user_favorites(user_id)
    keyboard = []
    
    for fav in favorites[:4]:
        keyboard.append([KeyboardButton(f"📚 {fav}")])
    
    keyboard.append([KeyboardButton("➕ Добавить класс"), KeyboardButton("🗑 Удалить класс")])
    keyboard.append([KeyboardButton("🏠 На главную")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

# === ОСНОВНЫЕ ФУНКЦИИ ===
async def check_url_exists(url: str, retry_count: int = 2) -> bool:
    for attempt in range(retry_count + 1):
        try:
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            response = requests.head(url, headers=headers, timeout=15, allow_redirects=True)
            if response.status_code == 200:
                return True
            print(f"Попытка {attempt + 1}: Статус {response.status_code}")
        except Exception as e:
            print(f"Попытка {attempt + 1}: Ошибка {e}")
        
        if attempt < retry_count:
            await asyncio.sleep(2)
    return False

async def find_latest_schedule(class_name: str, target_date: datetime = None) -> tuple:
    """Ищет расписание. target_date — дата, на которую нужно расписание."""
    if target_date is None:
        target_date = datetime.now()
    
    if not class_name:
        return None, None, None, None
        
    first_char = class_name[0]
    
    if first_char in ELEMENTARY_CLASSES:
        url = "https://school1-sozonov.gosuslugi.ru/netcat_files/136/2595/Raspisanie_NOO_2025_2026_.pdf"
        page_number = {'1': 0, '2': 1, '3': 2, '4': 3}.get(first_char, 0)
        shift_text = "1 смена" if first_char in ['1', '3'] else "2 смена"
        
        if await check_url_exists(url):
            return url, target_date.strftime('%d.%m'), f"годовое ({shift_text})", page_number
        return None, None, None, None
    
    shift = "1" if first_char in FIRST_SHIFT_CLASSES else "2"
    
    # Ищем расписание именно на target_date (и немного назад на случай задержки)
    for days_offset in range(0, 3):
        check_date = target_date - timedelta(days=days_offset)
        if check_date.weekday() >= 5:  # выходные пропускаем
            continue
        
        day = check_date.day
        
        possible_urls = [
            f"https://school1-sozonov.gosuslugi.ru/netcat_files/136/3084/{day}_{shift}.pdf",
            f"https://school1-sozonov.gosuslugi.ru/netcat_files/136/3084/{day:02d}_{shift}.pdf",
            f"https://school1-sozonov.gosuslugi.ru/netcat_files/136/3084/{day}.pdf",
        ]
        
        for url in possible_urls:
            if await check_url_exists(url):
                date_str = check_date.strftime('%d.%m')
                if days_offset == 0:
                    days_text = "на завтра" if target_date.date() > datetime.now().date() else "сегодня"
                elif days_offset == 1:
                    days_text = "вчера"
                else:
                    days_text = f"{days_offset} дня назад"
                return url, date_str, days_text, None
    
    return None, None, None, None

async def download_file_with_retry(url: str, max_retries: int = 3) -> bytes:
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=headers, timeout=90)
            if response.status_code == 200:
                return response.content
        except Exception as e:
            print(f"Попытка {attempt + 1}: Ошибка {e}")
        
        if attempt < max_retries - 1:
            await asyncio.sleep((attempt + 1) * 3)
    return None

async def convert_pdf_to_png(pdf_path: str, output_path: str, page_number: int = None):
    try:
        pdf_document = fitz.open(pdf_path)
        if page_number is not None and page_number < len(pdf_document):
            page = pdf_document[page_number]
        else:
            page = pdf_document[0]
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        pix.save(output_path)
        pdf_document.close()
        return True
    except Exception as e:
        print(f"Ошибка конвертации PDF в PNG: {e}")
        return False

async def download_and_send_file(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str, class_name: str, format_type: str = "png", custom_caption: str = None, page_number: int = None):
    wait_message = await update.message.reply_text("📥 Загружаю расписание... ⏳")
    
    pdf_path = f"temp_schedule_{class_name}.pdf"
    png_path = f"temp_schedule_{class_name}.png"
    
    try:
        ensure_cache_dir()
        cache_path = get_cache_path(url)
        
        if is_cache_valid(cache_path):
            shutil.copy2(cache_path, pdf_path)
            await wait_message.edit_text("📦 Нашёл в кэше! Отправляю...")
        else:
            await wait_message.edit_text("🔄 Скачиваю расписание...")
            file_content = await download_file_with_retry(url)
            
            if file_content:
                with open(cache_path, 'wb') as f:
                    f.write(file_content)
                shutil.copy2(cache_path, pdf_path)
                await wait_message.edit_text("✅ Готово!")
            else:
                await wait_message.edit_text("❌ Не удалось загрузить расписание\nСайт школы временно недоступен.\nПопробуй позже.")
                return
        
        caption = custom_caption or f"📚 {class_name}"
        reply_markup = get_schedule_inline_keyboard(class_name, format_type)
        
        if format_type == "pdf":
            with open(pdf_path, 'rb') as f:
                await update.message.reply_document(document=f, filename=f"расписание_{class_name}.pdf", caption=caption, reply_markup=reply_markup)
        else:
            if await convert_pdf_to_png(pdf_path, png_path, page_number):
                with open(png_path, 'rb') as f:
                    await update.message.reply_photo(photo=f, caption=caption, reply_markup=reply_markup)
            else:
                with open(pdf_path, 'rb') as f:
                    await update.message.reply_document(document=f, filename=f"расписание_{class_name}.pdf", caption=caption + "\n\n(Не удалось конвертировать в PNG)", reply_markup=reply_markup)
        
        await wait_message.delete()
    except Exception as e:
        print(f"Ошибка: {e}")
        await wait_message.edit_text(f"❌ Ошибка: {type(e).__name__}")
    finally:
        for path in [pdf_path, png_path]:
            if os.path.exists(path):
                os.remove(path)

# === АВТОМАТИЧЕСКАЯ РАССЫЛКА РАСПИСАНИЯ НА ЗАВТРА ===
async def check_and_send_tomorrow_schedules(context: ContextTypes.DEFAULT_TYPE):
    """
    Периодически проверяет, появилось ли расписание на завтра,
    и отправляет его пользователям, у которых включены уведомления.
    """
    print(f"🔍 [{datetime.now().strftime('%H:%M:%S')}] Проверка расписания на завтра...")
    
    tomorrow = datetime.now() + timedelta(days=1)
    
    # Выходные — не ищем
    if tomorrow.weekday() >= 5:
        print("   Завтра выходной — пропускаем")
        return
    
    user_classes = load_user_classes()
    settings_all = load_user_settings()
    last_sent = load_last_schedules()
    
    # Собираем уникальные классы, которые есть у пользователей
    classes_to_check = set(user_classes.values())
    
    for class_name in classes_to_check:
        if not class_name:
            continue
        
        # Ищем расписание именно на завтра
        url, date_str, days_text, page_number = await find_latest_schedule(class_name, target_date=tomorrow)
        
        if not url:
            continue
        
        # Ключ: класс + дата
        schedule_key = f"{class_name}_{date_str}"
        
        # Уже отправляли это расписание?
        if last_sent.get(schedule_key):
            continue
        
        print(f"   ✅ Найдено новое расписание: {class_name} на {date_str}")
        
        # Скачиваем один раз
        ensure_cache_dir()
        cache_path = get_cache_path(url)
        pdf_path = f"temp_auto_{class_name}.pdf"
        png_path = f"temp_auto_{class_name}.png"
        
        try:
            if not is_cache_valid(cache_path):
                file_content = await download_file_with_retry(url)
                if not file_content:
                    continue
                with open(cache_path, 'wb') as f:
                    f.write(file_content)
            
            shutil.copy2(cache_path, pdf_path)
            
            # Конвертируем в PNG (основной формат для рассылки)
            converted = await convert_pdf_to_png(pdf_path, png_path, page_number)
            
            caption = f"📅 **Новое расписание на завтра!**\n\n📚 {class_name}\n📆 {date_str}"
            
            # Рассылаем всем, у кого этот класс и включены уведомления
            for user_id_str, class_val in user_classes.items():
                if class_val != class_name:
                    continue
                
                user_settings = settings_all.get(user_id_str, {})
                if not user_settings.get('notifications', True):
                    continue
                
                try:
                    if converted and os.path.exists(png_path):
                        with open(png_path, 'rb') as f:
                            await context.bot.send_photo(
                                chat_id=int(user_id_str),
                                photo=f,
                                caption=caption
                            )
                    else:
                        with open(pdf_path, 'rb') as f:
                            await context.bot.send_document(
                                chat_id=int(user_id_str),
                                document=f,
                                filename=f"расписание_{class_name}_{date_str}.pdf",
                                caption=caption
                            )
                    print(f"      → Отправлено пользователю {user_id_str}")
                    await asyncio.sleep(0.05)  # небольшая пауза, чтобы не спамить API
                except Exception as e:
                    print(f"      ✗ Не удалось отправить {user_id_str}: {e}")
            
            # Помечаем как отправленное
            last_sent[schedule_key] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            save_last_schedules(last_sent)
            
        except Exception as e:
            print(f"   Ошибка при обработке {class_name}: {e}")
        finally:
            for path in [pdf_path, png_path]:
                if os.path.exists(path):
                    os.remove(path)

# === ОБРАБОТЧИКИ КОМАНД ===
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    username = user.username or "нет_username"
    first_name = user.first_name
    
    add_user(user_id, username, first_name)
    
    holiday = check_holiday()
    holiday_text = f"\n🎉 {holiday}" if holiday else ""
    
    welcome_text = (
        f"✨ Привет, {first_name}! ✨{holiday_text}\n\n"
        f"Я помогу с расписанием школы №1 г. Ханты-Мансийск\n\n"
        f"👇 Выбери действие:"
    )
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=get_main_keyboard(user_id)
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    help_text = (
        "❓ **Помощь**\n\n"
        "🌤 **Погода** — погода и актировка\n"
        "🏫 **Школа** — расписание и звонки\n"
        "⭐ **Избранное** — несколько классов\n"
        "⚙️ **Настройки** — формат, уведомления\n\n"
        "📅 **Команды:**\n"
        "/today — расписание на сегодня\n"
        "/tomorrow — расписание на завтра\n"
        "/holiday — ближайшие праздники\n\n"
        "❗️ Если заметили ошибку или у вас проблема — "
        f"обращайтесь к {DEVELOPER_CONTACT}"
    )
    await update.message.reply_text(help_text, reply_markup=get_main_keyboard(user_id))

async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_classes = load_user_classes()
    class_name = user_classes.get(str(user_id))
    if class_name:
        await show_schedule(update, context, class_name, target_date=datetime.now())
    else:
        await update.message.reply_text("Сначала выбери класс в настройках!", reply_markup=get_main_keyboard(user_id))

async def tomorrow_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_classes = load_user_classes()
    class_name = user_classes.get(str(user_id))
    if class_name:
        tomorrow = datetime.now() + timedelta(days=1)
        await show_schedule(update, context, class_name, target_date=tomorrow)
    else:
        await update.message.reply_text("Сначала выбери класс в настройках!", reply_markup=get_main_keyboard(user_id))

async def holiday_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now().strftime('%Y-%m-%d')
    upcoming = []
    for date, name in sorted(HOLIDAYS.items()):
        if date >= today:
            upcoming.append(f"📅 {date}: {name}")
            if len(upcoming) >= 5:
                break
    text = "🎉 **Ближайшие праздники:**\n\n" + "\n".join(upcoming) if upcoming else "Праздников пока нет"
    await update.message.reply_text(text)

async def about(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    about_text = (
        "ℹ️ **О боте**\n\n"
        "Версия: 13.2\n"
        "• ⭐ Избранное\n"
        "• 🌨️ Актировка по нормам ХМАО\n"
        "• 🔔 Автоматическая рассылка расписания на завтра\n"
        "• 🌤 Вечерний прогноз погоды и актировки на завтра\n"
        "• 📤 Кнопка «Отправить другу»\n\n"
        f"👨‍💻 {DEVELOPER_NAME} {DEVELOPER_CONTACT}"
    )
    await update.message.reply_text(about_text, reply_markup=get_main_keyboard(user_id))

async def favorites_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    favorites = get_user_favorites(user_id)
    if favorites:
        text = "⭐ **Твоё избранное:**\n\n" + "\n".join([f"• {fav}" for fav in favorites])
    else:
        text = "⭐ **Избранное пусто**\n\nДобавь классы, чтобы быстро смотреть расписание"
    await update.message.reply_text(text, reply_markup=get_favorites_keyboard(user_id))

async def settings_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    settings = get_user_settings(user_id)
    user_classes = load_user_classes()
    
    class_name = user_classes.get(str(user_id), "не выбран")
    format_text = "PDF" if settings.get('format') == 'pdf' else "PNG"
    notif_text = "✅ Вкл" if settings.get('notifications', True) else "❌ Выкл"
    aktivirovka_text = "✅ Вкл" if settings.get('show_aktivirovka', True) else "❌ Выкл"
    
    text = (
        "⚙️ **Настройки**\n\n"
        f"📚 Класс: {class_name}\n"
        f"📦 Формат: {format_text}\n"
        f"🌨️ Актировка: {aktivirovka_text}\n"
        f"🔔 Уведомления: {notif_text}"
    )
    await update.message.reply_text(text, reply_markup=get_settings_keyboard())

async def weather(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    wait_message = await update.message.reply_text("🌤 Запрашиваю погоду...")
    
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": LAT,
            "longitude": LON,
            "current": ["temperature_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m", "weather_code"],
            "timezone": "Asia/Yekaterinburg"
        }
        response = requests.get(url, params=params, timeout=15)
        data = response.json()
        current = data['current']
        weather_text = (
            f"📍 **{CITY}**\n\n"
            f"🌡 Температура: {current['temperature_2m']}°C\n"
            f"🤔 Ощущается: {current['apparent_temperature']}°C\n"
            f"💧 Влажность: {current['relative_humidity_2m']}%\n"
            f"🌬 Ветер: {current['wind_speed_10m']} м/с\n"
            f"☁️ {get_weather_description(current.get('weather_code', 0))}"
        )
    except Exception as e:
        weather_text = "❌ Ошибка погоды"
    await wait_message.delete()
    await update.message.reply_text(weather_text, reply_markup=get_main_keyboard(user_id))

async def school_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "🏫 **Школа №1**\n\nВыбери действие:"
    await update.message.reply_text(text, reply_markup=get_school_keyboard())

async def schedule_bells(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = get_bells_schedule()
    await update.message.reply_text(text)

async def show_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE, class_name: str, format_type: str = None, target_date: datetime = None):
    user_id = update.effective_user.id
    
    if format_type is None:
        settings = get_user_settings(user_id)
        format_type = settings.get('format', 'png')
    
    settings = get_user_settings(user_id)
    if settings.get('show_aktivirovka', True):
        is_cold, temp, message = await check_aktivirovka(class_name)
        if is_cold:
            await update.message.reply_text(message)
    
    url, date_str, days_text, page_number = await find_latest_schedule(class_name, target_date)
    
    if url:
        if days_text and "годовое" in days_text:
            caption = f"📚 {class_name}\n{date_str}"
        else:
            caption = f"📚 {class_name}\n{date_str} ({days_text})"
        await download_and_send_file(update, context, url, class_name, format_type, caption, page_number)
    else:
        await update.message.reply_text(
            f"❌ Нет расписания для {class_name}" + 
            (f" на {target_date.strftime('%d.%m')}" if target_date else ""),
            reply_markup=get_main_keyboard(user_id)
        )

# === ОБРАБОТЧИК ИНЛАЙН-КНОПОК ===
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    
    if data.startswith("convert_"):
        parts = data.split('_')
        class_name = parts[1]
        new_format = parts[2]
        await query.edit_message_caption(caption=f"🔄 Конвертирую в {new_format.upper()}...")
        url, date_str, days_text, page_number = await find_latest_schedule(class_name)
        if url:
            context.user_data['selected_class'] = class_name
            # Для callback нужно использовать query.message
            # Упростим: просто сообщим, что нужно запросить заново
            await query.message.reply_text(
                f"Запроси расписание ещё раз в формате {new_format.upper()}",
                reply_markup=get_main_keyboard(update.effective_user.id)
            )
            await query.message.delete()
    elif data.startswith("share_"):
        class_name = data.replace("share_", "")
        share_text = (
            f"📤 **Поделиться расписанием**\n\n"
            f"Отправь эту ссылку другу:\n"
            f"https://t.me/RaspisanieSozonovBot?start={class_name}\n\n"
            f"Или просто перешли это сообщение!"
        )
        await query.edit_message_caption(caption=share_text)

# === ОБРАБОТЧИК СООБЩЕНИЙ ===
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    
    print(f"📩 {text} от {user_id}")
    
    # Главное меню
    if text == "ℹ️ О боте":
        await about(update, context)
    elif text == "❓ Помощь":
        await help_command(update, context)
    elif text == "🌤 Погода сейчас":
        await weather(update, context)
    elif text == "🏫 Моя школа":
        await school_menu(update, context)
    elif text == "⭐ Избранное":
        await favorites_menu(update, context)
    elif text == "⚙️ Настройки":
        await settings_menu(update, context)
    elif text == "🏠 На главную":
        await start(update, context)
    
    # Школа
    elif text == "🔢 Выбрать класс":
        await select_shift(update, context)
    elif text == "📅 Расписание звонков":
        await schedule_bells(update, context)
    elif text == "📅 На сегодня":
        await today_command(update, context)
    elif text == "📅 На завтра":
        await tomorrow_command(update, context)
    
    # Избранное
    elif text == "➕ Добавить класс":
        await select_shift(update, context)
        context.user_data['add_to_favorites'] = True
    elif text == "🗑 Удалить класс":
        favorites = get_user_favorites(user_id)
        if favorites:
            fav_list = "\n".join([f"❌ {fav}" for fav in favorites])
            await update.message.reply_text(f"Выбери класс для удаления:\n{fav_list}")
        else:
            await update.message.reply_text("Избранное пусто")
    
    # Настройки
    elif text == "📚 Мой класс":
        await select_shift(update, context)
    elif text == "📦 Формат":
        settings = get_user_settings(user_id)
        current = "PDF" if settings.get('format') == 'pdf' else "PNG"
        await update.message.reply_text(
            f"Текущий формат: {current}\n\n📄 PDF - документ\n🖼 PNG - картинка",
            reply_markup=get_format_keyboard()
        )
    elif text == "🌨️ Актировка":
        settings = get_user_settings(user_id)
        new_value = not settings.get('show_aktivirovka', True)
        update_user_setting(user_id, 'show_aktivirovka', new_value)
        await update.message.reply_text(f"🌨️ Актировка {'включена' if new_value else 'выключена'}")
        await settings_menu(update, context)
    elif text == "🔔 Уведомления":
        await update.message.reply_text("Настройка уведомлений:", reply_markup=get_notifications_keyboard())
    
    # Уведомления
    elif text == "🔔 Включить":
        update_user_setting(user_id, 'notifications', True)
        await update.message.reply_text("✅ Уведомления включены! Я буду присылать расписание на завтра, как только оно появится.")
        await settings_menu(update, context)
    elif text == "🔕 Выключить":
        update_user_setting(user_id, 'notifications', False)
        await update.message.reply_text("❌ Уведомления выключены")
        await settings_menu(update, context)
    elif text == "◀️ Назад":
        await settings_menu(update, context)
    
    # Форматы
    elif text == "📄 PDF":
        update_user_setting(user_id, 'format', 'pdf')
        await update.message.reply_text("✅ Формат PDF")
        await settings_menu(update, context)
    elif text == "🖼 PNG":
        update_user_setting(user_id, 'format', 'png')
        await update.message.reply_text("✅ Формат PNG")
        await settings_menu(update, context)
    
    # Выбор смены
    elif text in ["🏫 Начальная школа (1-4)", "1 смена (5, 9, 10, 11)", "2 смена (6, 7, 8)"]:
        context.user_data['current_shift'] = text
        await select_class_number(update, context, text)
    
    # Выбор номера класса
    elif text in ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11']:
        context.user_data['current_number'] = text
        await select_class_letter(update, context, text)
    
    # Выбор буквы класса
    elif any(text.startswith(num) for num in ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11']) and len(text) > 1:
        if text[-1].isalpha() and text[-1].upper() in LETTERS:
            user_classes = load_user_classes()
            user_classes[str(user_id)] = text
            save_user_classes(user_classes)
            update_user_setting(user_id, 'class', text)
            update_user_setting(user_id, 'shift', get_class_shift(text))
            
            print(f"📚 Пользователь {user_id} выбрал класс: {text}")
            
            if context.user_data.get('add_to_favorites'):
                add_favorite(user_id, text)
                context.user_data['add_to_favorites'] = False
                await update.message.reply_text(f"⭐ {text} добавлен в избранное!")
                await favorites_menu(update, context)
            else:
                await select_format(update, context, text)
    
    # Кнопки избранного (расписание)
    elif text.startswith("📚 "):
        class_name = text.replace("📚 ", "")
        # Убираем возможный "(класс)" если это кнопка главного меню
        if " (" in class_name:
            class_name = class_name.split(" (")[0]
        await show_schedule(update, context, class_name)
    
    # Выбор формата после выбора класса
    elif text == "📄 PDF" and 'selected_class' in context.user_data:
        await show_schedule(update, context, context.user_data['selected_class'], "pdf")
    elif text == "🖼 PNG" and 'selected_class' in context.user_data:
        await show_schedule(update, context, context.user_data['selected_class'], "png")
    
    # Удаление из избранного
    elif text.startswith("❌ "):
        class_name = text.replace("❌ ", "")
        if remove_favorite(user_id, class_name):
            await update.message.reply_text(f"❌ {class_name} удалён")
        await favorites_menu(update, context)
    
    else:
        await update.message.reply_text("Используй кнопки 👇", reply_markup=get_main_keyboard(user_id))

async def select_shift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = "🔢 Выбери:"
    await update.message.reply_text(text, reply_markup=get_shift_keyboard())

async def select_class_number(update: Update, context: ContextTypes.DEFAULT_TYPE, shift: str):
    text = f"📝 Номер класса:"
    await update.message.reply_text(text, reply_markup=get_class_number_keyboard(shift))

async def select_class_letter(update: Update, context: ContextTypes.DEFAULT_TYPE, class_number: str):
    await update.message.reply_text(f"📝 Буква класса:", reply_markup=get_class_letter_keyboard(class_number))

async def select_format(update: Update, context: ContextTypes.DEFAULT_TYPE, class_name: str):
    context.user_data['selected_class'] = class_name
    await update.message.reply_text(f"📋 Формат для {class_name}:", reply_markup=get_format_keyboard())

async def post_init(application: Application):
    """Запускаем периодические задачи."""
    job_queue = application.job_queue
    if job_queue:
        # Проверка появления расписания на завтра (каждые 20 мин)
        job_queue.run_repeating(
            check_and_send_tomorrow_schedules,
            interval=20 * 60,
            first=10,
            name="tomorrow_schedule_checker"
        )
        print("⏰ Запущена периодическая проверка расписания на завтра (каждые 20 мин)")
        
        # Вечерний прогноз актировки — каждый день в 19:30 по местному времени (Екатеринбург = UTC+5)
        # time(19, 30) будет интерпретироваться в timezone бота; для простоты используем run_daily
        job_queue.run_daily(
            send_evening_aktivirovka_forecast,
            time=time(hour=19, minute=30),  # 19:30
            name="evening_aktivirovka_forecast"
        )
        print("🌨️ Запущена ежедневная рассылка прогноза актировки (19:30)")

def main():
    print("🚀 Запуск версии 13.2")
    print(f"👨‍💻 Разработчик: {DEVELOPER_NAME} {DEVELOPER_CONTACT}")
    print(f"📍 Город: {CITY}")
    print("🔔 Авторассылка расписания на завтра включена")
    print("🌤 Вечерний прогноз погоды и актировки включён (19:30)")
    
    cleanup_cache()
    
    application = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("today", today_command))
    application.add_handler(CommandHandler("tomorrow", tomorrow_command))
    application.add_handler(CommandHandler("holiday", holiday_command))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("✅ Бот готов!")
    print("📱 Нажми /start в Telegram")
    
    application.run_polling()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n👋 Бот остановлен")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
