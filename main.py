import asyncio
import logging
import os
import uuid
import json
import html
import ast
import re
import time
import aiohttp
import io
import zipfile
import random
import socks
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, Message
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from aiogram import BaseMiddleware
from telethon import TelegramClient, functions
from telethon.errors import UserAlreadyParticipantError, UserPrivacyRestrictedError, PeerFloodError, ChatAdminRequiredError, UserAdminInvalidError
from telethon.tl.functions.contacts import SearchRequest
from telethon.tl.functions.messages import ImportChatInviteRequest, AddChatUserRequest
from telethon.tl.functions.contacts import AddContactRequest
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.types import Channel, ChannelForbidden, InputChannel, InputPeerUser
from sqlalchemy import create_engine, Column, Integer, String, Float, BigInteger, ForeignKey, DateTime, Boolean, LargeBinary, text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, sessionmaker, relationship
from sqlalchemy.pool import NullPool

# Базовая директория проекта для стабильных относительных путей.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUTO_REPLY_LOG_PATH = os.path.join(BASE_DIR, "auto_reply.log")

# Настройка логгера автоответов
auto_reply_logger = logging.getLogger("auto_reply")
auto_reply_logger.setLevel(logging.INFO)
if not any(isinstance(h, logging.FileHandler) and getattr(h, 'baseFilename', None) == AUTO_REPLY_LOG_PATH for h in auto_reply_logger.handlers):
    handler = logging.FileHandler(AUTO_REPLY_LOG_PATH, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    auto_reply_logger.addHandler(handler)

# --- [ КОНФИГУРАЦИЯ ] ---
# Токен и данные базы данных (Supabase/PostgreSQL)
API_TOKEN = os.getenv('API_TOKEN', '8692635132:AAHipGb0HU_W7Fa8HZcdaej2XeAKBn22HRs')
DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql://postgres.qiflyipmapysprtfpjym:doktus-5Saqby-misqoc@aws-0-eu-west-1.pooler.supabase.com:6543/postgres?sslmode=require')
API_ID = int(os.getenv('API_ID', '35898098'))
API_HASH = os.getenv('API_HASH', '248c49fed5bf5019665d53d6d395a5f8')
ADMIN_ID = int(os.getenv('ADMIN_ID', '6687363410'))
SUPPORT_LINK = os.getenv('SUPPORT_LINK', 'https://t.me/Onyxowneroff')
CRYPTO_BOT_TOKEN = os.getenv('CRYPTO_BOT_TOKEN', '570375:AAVRba5z9SgakceLBqwB0iHFRzOill9aJCI')
CAMPAIGN_BANNER_URL = os.getenv('CAMPAIGN_BANNER_URL', 'banner1.png')
PROFILE_BANNER_URL = os.getenv('PROFILE_BANNER_URL', 'banner2.png')
ACCOUNTS_BANNER_URL = os.getenv('ACCOUNTS_BANNER_URL', '')

# Инициализация бота и диспетчера
bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- [ МАГАЗИН ПРОДУКТОВ ] ---

@dp.message(Command("shop"))
async def cmd_shop(m: types.Message):
    lang = get_user_lang(m.from_user.id) if 'get_user_lang' in globals() else 'ru'
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    products = db.query(Product).filter(Product.available == True).all()
    if not user:
        db.close()
        return await m.answer("❌ Сначала используйте /start")
    text = {
        "ru": "<b>🛒 Магазин товаров</b>",
        "uk": "<b>🛒 Магазин товарів</b>",
        "en": "<b>🛒 Shop</b>"
    }[lang] + "\n\n"
    kb = InlineKeyboardBuilder()
    for prod in products:
        try:
            data = json.loads(prod.data or "{}")
            if not isinstance(data, dict):
                data = {}
        except json.JSONDecodeError:
            data = {}
        desc_key = f"desc_{lang}"
        desc = prod.description or data.get(desc_key, data.get("desc_ru", ""))
        if prod.product_type == "account" and not desc:
            desc = {
                "ru": "Дані акаунта доступні після покупки.",
                "uk": "Дані акаунта доступні після покупки.",
                "en": "Account details are available after purchase."
            }[lang]
        btn_text = {
            "ru": f"Купить {prod.name} за {prod.price} USD",
            "uk": f"Купити {prod.name} за {prod.price} USD",
            "en": f"Buy {prod.name} for {prod.price} USD"
        }[lang]
        kb.row(types.InlineKeyboardButton(text=btn_text, callback_data=f"shop_buy_{prod.id}"))
        text += f"<b>ID:</b> {prod.id} | <b>Цена:</b> {prod.price} USD\n<code>{prod.name}</code> — {desc}\n"
    db.close()
    # Add history button
    kb.row(types.InlineKeyboardButton(text={"ru": "📜 История покупок", "uk": "📜 Історія покупок", "en": "📜 Purchase History"}[lang], callback_data="shop_history"))
    if not products:
        text += {"ru": "Товары отсутствуют.", "uk": "Товари відсутні.", "en": "No products available."}[lang]
    await m.answer(text, parse_mode="HTML", reply_markup=kb.as_markup())

# Покупка аккаунта по кнопке
@dp.callback_query(F.data.regexp(r"^shop_buy_\d+$"))
async def shop_buy_callback(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id) if 'get_user_lang' in globals() else 'ru'
    prod_id = int(c.data.split("shop_buy_", 1)[1])
    db = SessionLocal()
    prod = db.query(Product).filter(Product.id == prod_id, Product.available == True).first()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not prod:
        db.close()
        return await c.answer({"ru": "❌ Товар не найден.", "uk": "❌ Товар не знайдено.", "en": "❌ Product not found."}[lang], show_alert=True)
    if not user:
        db.close()
        return await c.answer({"ru": "❌ Сначала /start", "uk": "❌ Спочатку /start", "en": "❌ Use /start first"}[lang], show_alert=True)
    if user.balance < prod.price:
        db.close()
        return await c.answer({"ru": f"❌ Недостаточно средств. Пополните баланс через /pay\nТребуется: {prod.price} USD", "uk": f"❌ Недостатньо коштів. Поповніть баланс через /pay\nПотрібно: {prod.price} USD", "en": f"❌ Not enough funds. Top up via /pay\nRequired: {prod.price} USD"}[lang], show_alert=True)
    user.balance -= prod.price
    prod.available = False  # Mark as sold
    # Record the purchase
    purchase = Purchase(user_id=user.user_id, product_id=prod.id, price=prod.price)
    db.add(purchase)
    db.commit()

    details = format_product_description(prod, lang)
    account_data = format_product_data(prod) if prod.product_type == "account" else ""
    product_name = prod.name
    db.close()

    message_text = {"ru": "✅ Товар куплен!", "uk": "✅ Товар куплено!", "en": "✅ Product purchased!"}[lang] + f"\n<code>{html.escape(product_name)}</code>"
    if details:
        message_text += f"\n{html.escape(details)}"
    if account_data:
        account_title = {"ru": "\n\n🔐 Данные акаунта:", "uk": "\n\n🔐 Дані акаунта:", "en": "\n\n🔐 Account details:"}[lang]
        message_text += account_title + f"\n<code>{html.escape(account_data)}</code>"

    await c.message.answer(message_text, parse_mode="HTML")
    await c.answer({"ru": "✅ Готово!", "uk": "✅ Готово!", "en": "✅ Done!"}[lang], show_alert=True)

@dp.callback_query(F.data == "shop_history")
async def shop_history_callback(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id) if 'get_user_lang' in globals() else 'ru'
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        return await c.answer({"ru": "❌ Сначала /start", "uk": "❌ Спочатку /start", "en": "❌ Use /start first"}[lang], show_alert=True)
    purchases = db.query(Purchase, Product).join(Product, Purchase.product_id == Product.id).filter(Purchase.user_id == user.user_id).order_by(Purchase.purchase_date.desc()).all()
    # Get all details before closing session
    purchase_details = []
    for p, prod in purchases:
        details = format_product_details(prod, lang) or (prod.description or "")
        purchase_details.append((p, prod, details))
    db.close()
    
    if not purchases:
        text = {"ru": "📜 История покупок пуста.", "uk": "📜 Історія покупок порожня.", "en": "📜 Purchase history is empty."}[lang]
    else:
        text = {"ru": "<b>📜 История покупок</b>", "uk": "<b>📜 Історія покупок</b>", "en": "<b>📜 Purchase History</b>"}[lang] + "\n\n"
        for p, prod, details in purchase_details:
            text += f"🛒 <code>{html.escape(prod.name)}</code> | 💰 {p.price} USD | 📅 {p.purchase_date.strftime('%Y-%m-%d %H:%M')}\n"
            if details:
                text += f"{html.escape(details)}\n"
            text += "\n"

    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text={"ru": "◀️ Назад в магазин", "uk": "◀️ Назад до магазину", "en": "◀️ Back to shop"}[lang], callback_data="shop_back"))
    await c.message.edit_text(text, parse_mode="HTML", reply_markup=kb.as_markup())
    await c.answer()

@dp.callback_query(F.data == "shop_back")
async def shop_back_callback(c: types.CallbackQuery):
    await c.answer()
    await cmd_shop(c.message)

@dp.message(lambda m: ui_match("shop", m.text))
async def shop_text_button(m: types.Message):
    return await cmd_shop(m)

# Тариф рассылки: сколько сообщений можно отправить за 1 USD
# 1 USD = 200 сообщений (0.005 USD за сообщение)
MESSAGES_PER_USD = 200
MIN_TOPUP_USD = 1.0
DEFAULT_CAMPAIGN_INTERVAL_SEC = 5
PARSER_COST_USD = 0.20
SEARCH_CHANNELS_COST_USD = 0.20
INVITE_COST_PER_USER_USD = 0.01

SUBSCRIPTION_DURATION_DAYS = 30
TRIAL_DURATION_DAYS = 1

SUBSCRIPTION_PLANS = {
    "start": {
        "label": {"ru": "Start (месяц)", "uk": "Start (місяць)", "en": "Start (month)"},
        "price": 39.0,
        "duration_days": 30,
        "accounts_limit": 15,
        "parser_limit": 50,
        "inviter_limit": 100,
        "features": {
            "ru": [
                "До 15 аккаунтов",
                "Парсер: 50 вызовов/мес",
                "Инвайтер: 100 вызовов/мес",
                "Безлимит каналов и групп",
                "Парсинг аудитории, каналов, чатов",
                "Нейрокомментинг",
                "Масслайкинг",
                "Рассылка"
            ],
            "uk": [
                "До 15 акаунтів",
                "Парсер: 50 викликів/міс",
                "Інвайтер: 100 викликів/міс",
                "Безліміт каналів і груп",
                "Парсинг аудиторії, каналів, чатів",
                "Нейрокоментинг",
                "Маслайкінг",
                "Розсилка"
            ],
            "en": [
                "Up to 15 accounts",
                "Parser: 50 calls/month",
                "Inviter: 100 calls/month",
                "Unlimited channels and groups",
                "Audience, channels, chat parsing",
                "Neuro-commenting",
                "Mass liking",
                "Mailing"
            ]
        }
    },
    "trial": {
        "label": {"ru": "Пробный период", "uk": "Пробний період", "en": "Trial period"},
        "price": 0.0,
        "duration_days": TRIAL_DURATION_DAYS,
        "accounts_limit": 15,
        "parser_limit": 50,
        "inviter_limit": 100,
        "features": {
            "ru": [
                "До 15 аккаунтов",
                "Парсер: 50 вызовов/мес",
                "Инвайтер: 100 вызовов/мес",
                "Безлимит каналов и групп",
                "Парсинг аудитории, каналов, чатов",
                "Нейрокомментинг",
                "Масслайкинг",
                "Рассылка"
            ],
            "uk": [
                "До 15 акаунтів",
                "Парсер: 50 викликів/міс",
                "Інвайтер: 100 викликів/міс",
                "Безліміт каналів і груп",
                "Парсинг аудиторії, каналів, чатів",
                "Нейрокоментинг",
                "Маслайкінг",
                "Розсилка"
            ],
            "en": [
                "Up to 15 accounts",
                "Parser: 50 calls/month",
                "Inviter: 100 calls/month",
                "Unlimited channels and groups",
                "Audience, channels, chat parsing",
                "Neuro-commenting",
                "Mass liking",
                "Mailing"
            ]
        }
    },
    "start_year": {
        "label": {"ru": "Start (год)", "uk": "Start (рік)", "en": "Start (year)"},
        "price": 39.0 * 12,
        "duration_days": 365,
        "accounts_limit": 15,
        "parser_limit": 50,
        "inviter_limit": 100,
        "features": {
            "ru": [
                "До 15 аккаунтов",
                "Парсер: 50 вызовов/мес",
                "Инвайтер: 100 вызовов/мес",
                "Безлимит каналов и групп",
                "Парсинг аудитории, каналов, чатов",
                "Нейрокомментинг",
                "Масслайкинг",
                "Рассылка"
            ],
            "uk": [
                "До 15 акаунтів",
                "Парсер: 50 викликів/міс",
                "Інвайтер: 100 викликів/міс",
                "Безліміт каналів і груп",
                "Парсинг аудиторії, каналів, чатів",
                "Нейрокоментинг",
                "Маслайкінг",
                "Розсилка"
            ],
            "en": [
                "Up to 15 accounts",
                "Parser: 50 calls/month",
                "Inviter: 100 calls/month",
                "Unlimited channels and groups",
                "Audience, channels, chat parsing",
                "Neuro-commenting",
                "Mass liking",
                "Mailing"
            ]
        }
    },
    "pro": {
        "label": {"ru": "Pro (месяц)", "uk": "Pro (місяць)", "en": "Pro (month)"},
        "price": 69.0,
        "duration_days": 30,
        "accounts_limit": 60,
        "parser_limit": 200,
        "inviter_limit": 500,
        "features": {
            "ru": [
                "До 60 аккаунтов",
                "Парсер: 200 вызовов/мес",
                "Инвайтер: 500 вызовов/мес",
                "Безлимит каналов и групп",
                "Всё из Start",
                "Отметки в сторис",
                "Рассылка и Автоответ"
            ],
            "uk": [
                "До 60 акаунтів",
                "Парсер: 200 викликів/міс",
                "Інвайтер: 500 викликів/міс",
                "Безліміт каналів і груп",
                "Все з Start",
                "Позначки в сторіс",
                "Розсилка і Автовідповідь"
            ],
            "en": [
                "Up to 60 accounts",
                "Parser: 200 calls/month",
                "Inviter: 500 calls/month",
                "Unlimited channels and groups",
                "Everything from Start",
                "Story marks",
                "Mailing and Auto-reply"
            ]
        }
    },
    "pro_year": {
        "label": {"ru": "Pro (год)", "uk": "Pro (рік)", "en": "Pro (year)"},
        "price": 69.0 * 12,
        "duration_days": 365,
        "accounts_limit": 60,
        "parser_limit": 200,
        "inviter_limit": 500,
        "features": {
            "ru": [
                "До 60 аккаунтов",
                "Парсер: 200 вызовов/мес",
                "Инвайтер: 500 вызовов/мес",
                "Безлимит каналов и групп",
                "Всё из Start",
                "Отметки в сторис",
                "Рассылка и Автоответ"
            ],
            "uk": [
                "До 60 акаунтів",
                "Парсер: 200 викликів/міс",
                "Інвайтер: 500 викликів/міс",
                "Безліміт каналів і груп",
                "Все з Start",
                "Позначки в сторіс",
                "Розсилка і Автовідповідь"
            ],
            "en": [
                "Up to 60 accounts",
                "Parser: 200 calls/month",
                "Inviter: 500 calls/month",
                "Unlimited channels and groups",
                "Everything from Start",
                "Story marks",
                "Mailing and Auto-reply"
            ]
        }
    },
    "vip": {
        "label": {"ru": "VIP (месяц)", "uk": "VIP (місяць)", "en": "VIP (month)"},
        "price": 129.0,
        "duration_days": 30,
        "accounts_limit": 400,
        "parser_limit": 1000,
        "inviter_limit": 2000,
        "features": {
            "ru": [
                "До 400 аккаунтов",
                "Парсер: 1000 вызовов/мес",
                "Инвайтер: 2000 вызовов/мес",
                "Безлимит каналов и групп",
                "Всё из Pro",
                "Индивидуальная поддержка",
                "Помощь в старте",
                "Модуль Клиент в Телеграм"
            ],
            "uk": [
                "До 400 акаунтів",
                "Парсер: 1000 викликів/міс",
                "Інвайтер: 2000 викликів/міс",
                "Безліміт каналів і груп",
                "Все з Pro",
                "Індивідуальна підтримка",
                "Допомога у старті",
                "Модуль Клієнт у Telegram"
            ],
            "en": [
                "Up to 400 accounts",
                "Parser: 1000 calls/month",
                "Inviter: 2000 calls/month",
                "Unlimited channels and groups",
                "Everything from Pro",
                "Personal support",
                "Startup help",
                "Telegram client module"
            ]
        }
    },
    "vip_year": {
        "label": {"ru": "VIP (год)", "uk": "VIP (рік)", "en": "VIP (year)"},
        "price": 129.0 * 12,
        "duration_days": 365,
        "accounts_limit": 400,
        "parser_limit": 1000,
        "inviter_limit": 2000,
        "features": {
            "ru": [
                "До 400 аккаунтов",
                "Парсер: 1000 вызовов/мес",
                "Инвайтер: 2000 вызовов/мес",
                "Безлимит каналов и групп",
                "Всё из Pro",
                "Индивидуальная поддержка",
                "Помощь в старте",
                "Модуль Клиент в Телеграм"
            ],
            "uk": [
                "До 400 акаунтів",
                "Парсер: 1000 викликів/міс",
                "Інвайтер: 2000 викликів/міс",
                "Безліміт каналів і груп",
                "Все з Pro",
                "Індивідуальна підтримка",
                "Допомога у старті",
                "Модуль Клієнт у Telegram"
            ],
            "en": [
                "Up to 400 accounts",
                "Parser: 1000 calls/month",
                "Inviter: 2000 calls/month",
                "Unlimited channels and groups",
                "Everything from Pro",
                "Personal support",
                "Startup help",
                "Telegram client module"
            ]
        }
    }
}

# --- [ Тестовые сценарии подписок ] ---
#
# Рекомендуемые проверки для каждого тарифа:
# 1. Активировать подписку Start / Pro / VIP и убедиться, что:
#    - plan_key соответствует выбранному тарифу
#    - лимиты accounts_limit / parser_limit / inviter_limit берутся из SUBSCRIPTION_PLANS
#    - добавление аккаунта ограничено в соответствии с accounts_limit
#    - парсер запускается при условии активной подписки и учитывает parser_limit
#    - инвайтер запускается при условии активной подписки и учитывает inviter_limit
# 2. Активировать Trial без активной подписки:
#    - подписка должна открыть plan_key = "trial"
#    - trial_used должен стать True
#    - парсер и инвайтер работают с лимитами Start
# 3. Попытаться активировать Trial при активной подписке:
#    - должно быть запрещено
# 4. Попытаться активировать Auto reply на Start / Trial:
#    - доступ должен быть запрещён
# 5. При покупке подписки:
#    - баланс списывается корректно
#    - подписка активируется на срок в plan["duration_days"]
#
# Можно дополнительно проверять UI:
#    - в карточках тарифов видно все ключевые лимиты
#    - перед запуском инструмента выводится текущий тариф

# --- [ СТРУКТУРА БАЗЫ ДАННЫХ ] ---
class Base(DeclarativeBase): 
    pass

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, unique=True)
    username = Column(String)
    successful_spams = Column(Integer, default=0)
    subscription_until = Column(DateTime)
    subscription_plan = Column(String, nullable=True, default=None)
    trial_used = Column(Boolean, default=False)
    is_banned = Column(Boolean, default=False)
    balance = Column(Float, default=0.0)  # USD баланс
    language = Column(String, default="ru")
    referral_code = Column(String, unique=True)  # уникальная реф. ссылка
    referred_by = Column(BigInteger)  # кто приригглил этого пользователя
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    channels_bio = Column(String)  # собственные каналы для профиля
    parser_calls_month = Column(Integer, default=0)  # вызовы парсера в месяц
    inviter_calls_month = Column(Integer, default=0)  # виклики інвайтера за місяць
    usage_reset_date = Column(DateTime, default=datetime.now)  # дата сброса счетчиков

    accounts = relationship("Account", back_populates="owner")
    partner = relationship("Partner", back_populates="users")


class Account(Base):
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True)
    phone = Column(String)
    session_file = Column(String)
    session_data = Column(LargeBinary)
    approved = Column(Boolean, default=True)
    auto_reply_enabled = Column(Boolean, default=False)
    auto_reply_text = Column(String)
    proxy = Column(String, nullable=True)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))
    owner = relationship("User", back_populates="accounts")

class Log(Base):
    __tablename__ = "logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger)
    action = Column(String)
    timestamp = Column(DateTime, default=datetime.now)

class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.user_id"))
    amount = Column(Float)  # USD
    messages_count = Column(Integer)
    subscription_plan = Column(String, nullable=True)
    status = Column(String, default="pending")  # pending, confirmed, failed
    tx_hash = Column(String)  # для крипто
    timestamp = Column(DateTime, default=datetime.now)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)

class Referral(Base):
    __tablename__ = "referrals"
    id = Column(Integer, primary_key=True)
    referrer_id = Column(BigInteger, nullable=True)
    referee_id = Column(BigInteger, nullable=False)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=True)
    commission_earned = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.now)

class Partner(Base):
    __tablename__ = "partners"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    channel = Column(String, nullable=True)
    profile = Column(String, nullable=True)
    partner_code = Column(String, unique=True, nullable=False)
    commission_percent = Column(Float, default=10.0)
    clicks = Column(Integer, default=0)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)

    users = relationship("User", back_populates="partner")
    clicks_log = relationship("PartnerClick", back_populates="partner", cascade="all, delete-orphan")
    sales = relationship("PartnerSale", back_populates="partner", cascade="all, delete-orphan")

class PartnerClick(Base):
    __tablename__ = "partner_clicks"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id", ondelete="CASCADE"))
    user_id = Column(BigInteger, nullable=True)
    timestamp = Column(DateTime, default=datetime.now)

    partner = relationship("Partner", back_populates="clicks_log")

class PartnerSale(Base):
    __tablename__ = "partner_sales"
    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey("partners.id", ondelete="CASCADE"))
    user_id = Column(BigInteger, nullable=False)
    plan_key = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    commission = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.now)

    partner = relationship("Partner", back_populates="sales")

class Campaign(Base):
    __tablename__ = "campaigns"
    id = Column(Integer, primary_key=True)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))
    name = Column(String)
    text = Column(String)
    chats = Column(String)  # JSON список
    photo = Column(String)  # file_id или URL
    spam_type = Column(String, default="simple")
    interval_sec = Column(Integer, default=DEFAULT_CAMPAIGN_INTERVAL_SEC)
    successful_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    spent_usd = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    last_run_at = Column(DateTime)
    total_runs = Column(Integer, default=0)
    avg_success_rate = Column(Float, default=0.0)
    parse_mode = Column(String, default="HTML")  # HTML, Markdown, None
    campaign_logs = relationship("CampaignLog", back_populates="campaign", cascade="all, delete-orphan", passive_deletes=True)

class CampaignLog(Base):
    __tablename__ = "campaign_logs"
    id = Column(Integer, primary_key=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id", ondelete="CASCADE"))
    account_id = Column(Integer, ForeignKey("accounts.id"))
    action = Column(String)  # start, stop, send_success, send_error, etc.
    details = Column(String)  # JSON details
    timestamp = Column(DateTime, default=datetime.now)
    campaign = relationship("Campaign", back_populates="campaign_logs")

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    name = Column(String)
    description = Column(String)
    price = Column(Float)
    product_type = Column(String, default="account")  # account, other
    data = Column(String)  # JSON for details like phone, etc.
    available = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)

class Purchase(Base):
    __tablename__ = "purchases"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.user_id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    purchase_date = Column(DateTime, default=datetime.now)
    price = Column(Float)  # price at time of purchase

class Proxy(Base):
    __tablename__ = "proxies"
    id = Column(Integer, primary_key=True)
    ip = Column(String, unique=True, nullable=False)
    port = Column(Integer, nullable=False)
    username = Column(String, nullable=True)
    password = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    last_checked = Column(DateTime, default=None)
    is_working = Column(Boolean, default=False)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))
    owner = relationship("User", back_populates="proxies")

User.proxies = relationship("Proxy", back_populates="owner", lazy="selectin")

class ParsedUser(Base):
    __tablename__ = "parsed_users"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, unique=True)
    username = Column(String)
    first_name = Column(String)
    last_name = Column(String)
    status = Column(String, default="ready")  # ready, privacy_error, invited, etc.
    parsed_at = Column(DateTime, default=datetime.now)
    invited_at = Column(DateTime)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))  # who parsed this user

class FoundChannel(Base):
    __tablename__ = "found_channels"
    id = Column(Integer, primary_key=True)
    channel_id = Column(BigInteger, unique=True)
    username = Column(String)
    title = Column(String)
    description = Column(String)
    subscribers = Column(Integer)
    query = Column(String)  # search query used
    found_at = Column(DateTime, default=datetime.now)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))  # who found this channel

class CommentSpam(Base):
    __tablename__ = "comment_spams"
    id = Column(Integer, primary_key=True)
    channel_id = Column(BigInteger, ForeignKey("found_channels.channel_id"))
    text = Column(String)  # comment text or prompt
    interval_sec = Column(Integer, default=3600)
    last_commented_post_id = Column(BigInteger)  # to avoid duplicate comments
    last_run_at = Column(DateTime)
    active = Column(Boolean, default=True)
    owner_id = Column(BigInteger, ForeignKey("users.user_id"))
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)

class AutoReplyHistory(Base):
    __tablename__ = "auto_reply_history"
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    user_id = Column(BigInteger, nullable=False)
    message_id = Column(BigInteger, nullable=False, default=0)
    replied_at = Column(DateTime, default=datetime.now)
    __table_args__ = (UniqueConstraint("account_id", "user_id", "message_id", name="uq_auto_reply_account_user_message"),)

class Promotion(Base):
    __tablename__ = "promotions"
    id = Column(Integer, primary_key=True)
    plan_key = Column(String, nullable=False)  # e.g., 'start', 'pro', etc.
    discounted_price = Column(Float, nullable=False)  # new price with discount
    discount_percent = Column(Float, nullable=True)  # optional discount percentage
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    expires_at = Column(DateTime, nullable=True)  # optional expiration

class PromoCode(Base):
    __tablename__ = "promo_codes"
    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, nullable=False)
    discount_percent = Column(Float, nullable=False)  # e.g., 25.0 for 25%
    discount_fixed = Column(Float, default=0.0)  # fixed discount in USD
    usage_limit = Column(Integer, nullable=True)  # max uses, None for unlimited
    used_count = Column(Integer, default=0)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    expires_at = Column(DateTime, nullable=True)
    created_by = Column(BigInteger, nullable=True)  # admin who created it

if DATABASE_URL.lower().startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
else:
    engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

# ✅ КРИПТО БОТ ФУНКЦИИ
async def create_crypto_invoice(user_id: int, amount_usd: float, message_count: int, description: str | None = None, extra_payload: dict | None = None) -> dict:
    """
    Создает инвойс в Crypto Bot API
    Возвращает: {'success': bool, 'invoice_url': str, 'invoice_id': str}
    """
    try:
        async with aiohttp.ClientSession() as session:
            url = "https://pay.crypt.bot/api/createInvoice"
            headers = {"Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN}
            payload_data = {"user_id": user_id, "messages": message_count}
            if extra_payload:
                payload_data.update(extra_payload)
            invoice_description = description or f"Покупка {message_count} сообщений для рассылки"
            payload = {
                "amount": str(amount_usd),
                "asset": "USDT",  # USDT - стейблкоин в Крипто Боте
                "description": invoice_description,
                "payload": json.dumps(payload_data, ensure_ascii=False),
                "currency_code": "USD"
            }
            
            async with session.post(url, json=payload, headers=headers) as resp:
                data = await resp.json()
                
                if data.get("ok"):
                    invoice = data.get("result", {})
                    return {
                        "success": True,
                        "invoice_url": invoice.get("pay_url"),
                        "invoice_id": invoice.get("invoice_id")
                    }
                else:
                    logging.error(f"Ошибка Crypto Bot: {data.get('error', {}).get('name')}")
                    return {"success": False, "error": data.get("error", {}).get("name")}
    except Exception as e:
        logging.error(f"Ошибка создания инвойса: {e}")
        return {"success": False, "error": str(e)}

async def get_invoice_status(invoice_id: str) -> dict:
    """Проверяет статус платежа"""
    try:
        async with aiohttp.ClientSession() as session:
            url = "https://pay.crypt.bot/api/getInvoices"
            headers = {"Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN}
            # API ожидает строку со списком id; приводим к числу/строке безопасно.
            normalized_id = str(invoice_id).strip()
            params = {"invoice_ids": normalized_id}
            
            async with session.get(url, params=params, headers=headers) as resp:
                data = await resp.json()
                if data.get("ok"):
                    result = data.get("result", {})
                    invoices = result.get("items", result if isinstance(result, list) else [])
                    if not isinstance(invoices, list):
                        return None
                    # Ищем точное совпадение по id, если API вернул несколько записей.
                    for inv in invoices:
                        if str(inv.get("invoice_id")) == normalized_id:
                            return inv
                    return invoices[0] if invoices else None
                logging.error(f"[PAY] getInvoices error: {data}")
    except Exception as e:
        logging.error(f"Ошибка проверки платежа: {e}")
    return None


def init_db():
    Base.metadata.create_all(engine)
    # Проверка и добавление недостающих колонок (миграция)
    with engine.begin() as conn:
        def ensure_column(table: str, column: str, dtype: str):
            try:
                exists = conn.execute(text(f"""
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = :table
                      AND column_name = :column
                    LIMIT 1
                """), {"table": table, "column": column}).fetchone()
                if exists:
                    logging.info(f"Column {column} already exists in {table}")
                    return
                logging.info(f"Adding column {column} to {table} with type {dtype}")
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {dtype}"))
                logging.info(f"Successfully added column {column} to {table}")
            except Exception as e:
                logging.warning(f"DB migration failed adding {column} to {table}: {e}")

        user_cols = [
            ("successful_spams", "INTEGER DEFAULT 0"), 
            ("is_banned", "BOOLEAN DEFAULT FALSE"),
            ("subscription_until", "TIMESTAMP"),
            ("subscription_plan", "VARCHAR"),
            ("trial_used", "BOOLEAN DEFAULT FALSE"),
            ("created_at", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"),
            ("bonus_balance", "DOUBLE PRECISION DEFAULT 0"),
            ("language", "VARCHAR DEFAULT 'ru'"),
            ("referral_code", "VARCHAR"),
            ("referred_by", "BIGINT"),
            ("partner_id", "INTEGER"),
            ("channels_bio", "TEXT"),
            ("parser_calls_month", "INTEGER DEFAULT 0"),
            ("inviter_calls_month", "INTEGER DEFAULT 0"),
            ("usage_reset_date", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        ]
        account_cols = [
            ("approved", "BOOLEAN DEFAULT FALSE"),
            ("session_data", "BYTEA"),
            ("auto_reply_enabled", "BOOLEAN DEFAULT FALSE"),
            ("auto_reply_text", "TEXT"),
            ("proxy", "TEXT")
        ]
        payment_cols = [
            ("subscription_plan", "VARCHAR"),
            ("partner_id", "INTEGER")
        ]
        campaign_cols = [
            ("spent_usd", "DOUBLE PRECISION DEFAULT 0"),
            ("spam_type", "VARCHAR DEFAULT 'simple'"),
            ("interval_sec", "INTEGER DEFAULT 5")
        ]
        comment_spam_cols = [
            ("interval_sec", "INTEGER DEFAULT 3600"),
            ("last_run_at", "TIMESTAMP"),
            ("account_id", "INTEGER")
        ]
        for col, dtype in user_cols:
            ensure_column("users", col, dtype)
        for col, dtype in account_cols:
            ensure_column("accounts", col, dtype)
        for col, dtype in payment_cols:
            ensure_column("payments", col, dtype)
        for col, dtype in comment_spam_cols:
            ensure_column("comment_spams", col, dtype)
        for col, dtype in campaign_cols:
            ensure_column("campaigns", col, dtype)

        # Дополнительная страховка: добавляем колонки явно, если ALTER TABLE сработал некорректно.
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS channels_bio TEXT"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_until TIMESTAMP"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_plan VARCHAR"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS trial_used BOOLEAN DEFAULT FALSE"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS bonus_balance DOUBLE PRECISION DEFAULT 0"))
            conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS subscription_plan VARCHAR"))
            conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS partner_id INTEGER"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS partner_id INTEGER"))
            conn.execute(text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS approved BOOLEAN DEFAULT FALSE"))
            conn.execute(text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS session_data BYTEA"))
            conn.execute(text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS auto_reply_enabled BOOLEAN DEFAULT FALSE"))
            conn.execute(text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS auto_reply_text TEXT"))
            conn.execute(text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS proxy TEXT"))
            conn.execute(text("ALTER TABLE comment_spams ADD COLUMN IF NOT EXISTS interval_sec INTEGER DEFAULT 3600"))
            conn.execute(text("ALTER TABLE comment_spams ADD COLUMN IF NOT EXISTS last_run_at TIMESTAMP"))
            conn.execute(text("ALTER TABLE comment_spams ADD COLUMN IF NOT EXISTS account_id INTEGER"))
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS spent_usd DOUBLE PRECISION DEFAULT 0"))
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS spam_type VARCHAR DEFAULT 'simple'"))
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS interval_sec INTEGER DEFAULT 5"))
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS parse_mode VARCHAR(50) DEFAULT 'HTML'"))
        except Exception as e:
            logging.warning(f"DB migration fallback failed: {e}")

        # Надежная проверка для прод-баз, где ALTER мог не сработать.
        try:
            has_spent = conn.execute(text("""
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'campaigns'
                  AND column_name = 'spent_usd'
                LIMIT 1
            """)).fetchone()
            if not has_spent:
                conn.execute(text("ALTER TABLE campaigns ADD COLUMN spent_usd DOUBLE PRECISION DEFAULT 0"))
        except Exception as e:
            logging.warning(f"DB migration fallback for campaigns.spent_usd failed: {e}")
        # Доп. гарантия: users.bonus_balance должен существовать.
        try:
            has_bonus = conn.execute(text("""
                SELECT 1
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'users'
                  AND column_name = 'bonus_balance'
                LIMIT 1
            """)).fetchone()
            if not has_bonus:
                conn.execute(text("ALTER TABLE users ADD COLUMN bonus_balance DOUBLE PRECISION DEFAULT 0"))
                conn.commit()
        except:
            pass
        
        # Добавление индексов для ускорения запросов
        indexes = [
            ("idx_parsed_users_owner_id", "parsed_users", "owner_id"),
            ("idx_parsed_users_status", "parsed_users", "status"),
            ("idx_found_channels_owner_id", "found_channels", "owner_id"),
            ("idx_accounts_owner_id", "accounts", "owner_id"),
            ("idx_campaigns_owner_id", "campaigns", "owner_id"),
            ("idx_payments_user_id", "payments", "user_id"),
            ("idx_purchases_user_id", "purchases", "user_id"),
        ]
        for idx_name, table, column in indexes:
            try:
                exists = conn.execute(text(f"""
                    SELECT 1
                    FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND tablename = :table
                      AND indexname = :idx_name
                    LIMIT 1
                """), {"table": table, "idx_name": idx_name}).fetchone()
                if not exists:
                    with conn.begin():
                        conn.execute(text(f"CREATE INDEX {idx_name} ON {table} ({column})"))
            except Exception:
                pass

        # Ensure auto-reply history can store one row per message
        try:
            ensure_column("auto_reply_history", "message_id", "BIGINT DEFAULT 0")
            conn.execute(text("ALTER TABLE auto_reply_history DROP CONSTRAINT IF EXISTS uq_auto_reply_account_user;"))
            conn.execute(text("ALTER TABLE auto_reply_history ADD CONSTRAINT uq_auto_reply_account_user_message UNIQUE (account_id, user_id, message_id);"))
            conn.commit()
        except Exception:
            pass

        # Старые аккаунты без явной модерации считаем подключенными.
        try:
            conn.execute(text("UPDATE accounts SET approved = TRUE WHERE approved = FALSE"))
            conn.commit()
        except:
            pass

init_db()

def ensure_campaigns_spent_column():
    """Создает campaigns.spent_usd, если колонка отсутствует."""
    with engine.connect() as conn:
        has_spent = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'campaigns'
              AND column_name = 'spent_usd'
            LIMIT 1
        """)).fetchone()
        if not has_spent:
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN spent_usd DOUBLE PRECISION DEFAULT 0"))
            conn.commit()

def ensure_campaigns_new_columns():
    """Добавляет новые колонки в campaigns, если отсутствуют."""
    with engine.connect() as conn:
        # Check and add last_run_at
        has_last_run = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'campaigns'
              AND column_name = 'last_run_at'
            LIMIT 1
        """)).fetchone()
        if not has_last_run:
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN last_run_at TIMESTAMP"))
            conn.commit()

        # Check and add total_runs
        has_total_runs = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'campaigns'
              AND column_name = 'total_runs'
            LIMIT 1
        """)).fetchone()
        if not has_total_runs:
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN total_runs INTEGER DEFAULT 0"))
            conn.commit()

        # Check and add avg_success_rate
        has_avg_rate = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'campaigns'
              AND column_name = 'avg_success_rate'
            LIMIT 1
        """)).fetchone()
        if not has_avg_rate:
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN avg_success_rate DOUBLE PRECISION"))
            conn.commit()

        # Check and add parse_mode
        has_parse_mode = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'campaigns'
              AND column_name = 'parse_mode'
            LIMIT 1
        """)).fetchone()
        if not has_parse_mode:
            conn.execute(text("ALTER TABLE campaigns ADD COLUMN parse_mode VARCHAR(50) DEFAULT 'HTML'"))
            conn.commit()

def ensure_campaign_logs_table():
    """Создает таблицу campaign_logs, если отсутствует."""
    with engine.connect() as conn:
        has_table = conn.execute(text("""
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = 'campaign_logs'
            LIMIT 1
        """)).fetchone()
        if not has_table:
            conn.execute(text("""
                CREATE TABLE campaign_logs (
                    id SERIAL PRIMARY KEY,
                    campaign_id INTEGER REFERENCES campaigns(id) ON DELETE CASCADE,
                    account_id INTEGER REFERENCES accounts(id),
                    action VARCHAR(255),
                    details TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.commit()
        else:
            # Ensure campaign_id foreign key has ON DELETE CASCADE for existing schema
            conn.execute(text("""
                ALTER TABLE campaign_logs
                DROP CONSTRAINT IF EXISTS campaign_logs_campaign_id_fkey;
            """))
            conn.execute(text("""
                ALTER TABLE campaign_logs
                ADD CONSTRAINT campaign_logs_campaign_id_fkey
                FOREIGN KEY (campaign_id)
                REFERENCES campaigns(id)
                ON DELETE CASCADE;
            """))
            conn.commit()

def ensure_users_bonus_balance_column():
    """Создает users.bonus_balance, если колонка отсутствует."""
    with engine.connect() as conn:
        has_bonus = conn.execute(text("""
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'users'
              AND column_name = 'bonus_balance'
            LIMIT 1
        """)).fetchone()
        if not has_bonus:
            conn.execute(text("ALTER TABLE users ADD COLUMN bonus_balance DOUBLE PRECISION DEFAULT 0"))
            conn.commit()

ensure_campaigns_spent_column()
ensure_campaigns_new_columns()
ensure_campaign_logs_table()
ensure_users_bonus_balance_column()

def ensure_promotions_table():
    """Создает таблицу promotions, если отсутствует."""
    with engine.connect() as conn:
        has_table = conn.execute(text("""
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = 'promotions'
            LIMIT 1
        """)).fetchone()
        if not has_table:
            conn.execute(text("""
                CREATE TABLE promotions (
                    id SERIAL PRIMARY KEY,
                    plan_key VARCHAR(255) NOT NULL,
                    discounted_price DOUBLE PRECISION NOT NULL,
                    discount_percent DOUBLE PRECISION,
                    active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP
                )
            """))
            conn.commit()

def ensure_promo_codes_table():
    """Создает таблицу promo_codes, если отсутствует."""
    with engine.connect() as conn:
        has_table = conn.execute(text("""
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = 'promo_codes'
            LIMIT 1
        """)).fetchone()
        if not has_table:
            conn.execute(text("""
                CREATE TABLE promo_codes (
                    id SERIAL PRIMARY KEY,
                    code VARCHAR(255) UNIQUE NOT NULL,
                    discount_percent DOUBLE PRECISION NOT NULL,
                    discount_fixed DOUBLE PRECISION DEFAULT 0,
                    usage_limit INTEGER,
                    used_count INTEGER DEFAULT 0,
                    active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP,
                    created_by BIGINT
                )
            """))
            conn.commit()

ensure_promotions_table()
ensure_promo_codes_table()

UI_TEXTS = {
    "ru": {
        "new_campaign": "📧 Новая рассылка",
        "my_campaigns": "📁 Мои кампании",
        "profile": "👤 Профиль",
        "subscription": "🗓️ Подписка",
        "top_up": "💰 Пополнить баланс",
        "free_trial": "🎁 Пробный период",
        "my_accounts": "📂 Мои аккаунты",
        "help": "ℹ️ Помощь",
        "support": "💬 Поддержка",
        "tools": "🔧 Инструменты",
        "back_main": "◀️ Главное меню",
        "shop": "🛒 Магазин",
        "language": "🌐 Язык",
        "cancel": "❌ Отменить",
        "choose_lang": "🌐 Выберите язык / Choose language / Оберіть мову",
        "parser": "🔍 Парсер",
        "inviter": "➕ Инвайтер",
        "search_channels": "🔎 Поиск каналов",
        "neuro_comment": "🧠 Нейрокоммент",
        "auto_reply": "🤖 Автоответ",
        "proxy_check": "🧪 Проверка прокси",
        "my_proxies": "🧳 Мои прокси",
        "add_proxy": "➕ Добавить прокси",
        "upload_session": "📤 Загрузить сессию",
        "forward_message": "📨 Переслать сообщение",
    },
    "uk": {
        "new_campaign": "📧 Нова розсилка",
        "my_campaigns": "📁 Мої кампанії",
        "profile": "👤 Профіль",
        "subscription": "🗓️ Підписка",
        "top_up": "💰 Поповнити баланс",
        "free_trial": "🎁 Пробний період",
        "my_accounts": "📂 Мої акаунти",
        "help": "ℹ️ Допомога",
        "support": "💬 Підтримка",
        "tools": "🔧 Інструменти",
        "back_main": "◀️ Головне меню",
        "shop": "🛒 Магазин",
        "language": "🌐 Мова",
        "cancel": "❌ Скасувати",
        "my_proxies": "🧳 Мої проксі",
        "add_proxy": "➕ Додати проксі",
        "choose_lang": "🌐 Оберіть мову / Choose language / Выберите язык",
        "parser": "🔍 Парсер",
        "inviter": "➕ Інвайтер",
        "search_channels": "🔎 Пошук каналів",
        "neuro_comment": "🧠 Нейрокомент",
        "auto_reply": "🤖 Автовідповідь",
        "proxy_check": "🧪 Перевірка проксі",
        "upload_session": "📤 Завантажити сесію",
        "forward_message": "📨 Переслати повідомлення",
    },
    "en": {
        "new_campaign": "📧 New campaign",
        "my_campaigns": "📁 My campaigns",
        "profile": "👤 Profile",
        "subscription": "🗓️ Subscription",
        "top_up": "💰 Top up balance",
        "free_trial": "🎁 Free trial",
        "my_accounts": "📂 My accounts",
        "help": "ℹ️ Help",
        "support": "💬 Support",
        "tools": "🔧 Tools",
        "back_main": "◀️ Main menu",
        "shop": "🛒 Shop",
        "language": "🌐 Language",
        "cancel": "❌ Cancel",
        "choose_lang": "🌐 Choose language / Выберите язык / Оберіть мову",
        "parser": "🔍 Parser",
        "inviter": "➕ Inviter",
        "search_channels": "🔎 Search channels",
        "neuro_comment": "🧠 Neurocomment",
        "auto_reply": "🤖 Auto reply",
        "proxy_check": "🧪 Proxy check",
        "my_proxies": "🧳 My proxies",
        "add_proxy": "➕ Add proxy",
        "upload_session": "📤 Upload session",
        "forward_message": "📨 Forward message",
    },
}

def get_user_lang(user_id: int) -> str:
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == user_id).first()
    db.close()
    if not u or not u.language:
        return "ru"
    return u.language if u.language in ("ru", "uk", "en") else "ru"

def ui_label(lang: str, key: str) -> str:
    return UI_TEXTS.get(lang, UI_TEXTS["ru"]).get(key, UI_TEXTS["ru"].get(key, key))

def ui_match(key: str, text_value: str | None) -> bool:
    text_value = (text_value or "").strip()
    return any(text_value == v.get(key, "") for v in UI_TEXTS.values())


def is_subscription_active(user) -> bool:
    if not user or not hasattr(user, 'subscription_until') or not user.subscription_until:
        return False
    try:
        return user.subscription_until > datetime.now()
    except TypeError:
        try:
            return user.subscription_until > datetime.now(tz=user.subscription_until.tzinfo)
        except Exception:
            return False


def user_can_use_trial(user) -> bool:
    if not user:
        return False
    if hasattr(user, 'trial_used') and user.trial_used:
        return False
    return not is_subscription_active(user)


def get_user_plan(user) -> str:
    if not is_subscription_active(user):
        return "none"
    if hasattr(user, 'subscription_plan') and user.subscription_plan:
        return (user.subscription_plan or "none").lower()
    return "none"


def get_plan_label(plan_key: str, lang: str) -> str:
    plan = get_plan_details(plan_key)
    if plan:
        return plan["label"].get(lang, plan["label"].get("ru", plan_key))
    return ("Нет подписки" if lang == "ru" else ("Немає підписки" if lang == "uk" else "No subscription"))


def get_plan_details(plan_key: str) -> dict | None:
    return SUBSCRIPTION_PLANS.get(plan_key.lower())


def get_effective_plan_price(plan_key: str) -> float:
    """Get the effective price for a plan, considering active promotions."""
    plan = get_plan_details(plan_key)
    if not plan:
        return 0.0
    
    db = SessionLocal()
    try:
        promo = db.query(Promotion).filter(
            Promotion.plan_key == plan_key,
            Promotion.active == True,
            (Promotion.expires_at.is_(None) | (Promotion.expires_at > datetime.now()))
        ).first()
        if promo:
            return promo.discounted_price
        return plan['price']
    finally:
        db.close()


def apply_promo_code_discount(price: float, promo_code: str) -> tuple[float, str]:
    """Apply promo code discount to price. Returns (new_price, discount_description)."""
    if not promo_code:
        return price, ""
    
    db = SessionLocal()
    try:
        pc = db.query(PromoCode).filter(
            PromoCode.code == promo_code.upper(),
            PromoCode.active == True,
            (PromoCode.expires_at.is_(None) | (PromoCode.expires_at > datetime.now())),
            (PromoCode.usage_limit.is_(None) | (PromoCode.used_count < PromoCode.usage_limit))
        ).first()
        if not pc:
            return price, "Промокод не найден или истек"
        
        if pc.discount_percent > 0:
            discount = price * (pc.discount_percent / 100)
            new_price = max(0, price - discount)
            desc = f"Скидка {pc.discount_percent}% (${discount:.2f})"
        else:
            new_price = max(0, price - pc.discount_fixed)
            desc = f"Скидка ${pc.discount_fixed}"
        
        # Increment usage count
        pc.used_count += 1
        db.commit()
        
        return new_price, desc
    finally:
        db.close()


def get_user_subscription_limit(user) -> int:
    plan = get_user_plan(user)
    details = get_plan_details(plan)
    return int(details.get("accounts_limit", 0)) if details else 0

def get_user_parser_limit(user) -> int:
    plan = get_user_plan(user)
    details = get_plan_details(plan)
    return int(details.get("parser_limit", 0)) if details else 0

def get_user_inviter_limit(user) -> int:
    plan = get_user_plan(user)
    details = get_plan_details(plan)
    return int(details.get("inviter_limit", 0)) if details else 0


def format_subscription_status(user, lang: str) -> str:
    now = datetime.now()
    if not user or not hasattr(user, 'subscription_until') or not user.subscription_until:
        return ("Нет активной подписки" if lang == "ru" else ("Немає активної підписки" if lang == "uk" else "No active subscription"))
    expires = user.subscription_until
    if expires <= now:
        return ("Подписка истекла" if lang == "ru" else ("Підписка закінчилась" if lang == "uk" else "Subscription expired"))
    days = (expires - now).days
    if days == 0:
        return ("Подписка истекает сегодня" if lang == "ru" else ("Підписка закінчується сьогодні" if lang == "uk" else "Subscription expires today"))
    if days == 1:
        return ("Подписка истекает завтра" if lang == "ru" else ("Підписка закінчується завтра" if lang == "uk" else "Subscription expires tomorrow"))
    return (f"Активна до {expires.strftime('%Y-%m-%d')}" if lang == "ru" else (f"Активна до {expires.strftime('%Y-%m-%d')}" if lang == "uk" else f"Active until {expires.strftime('%Y-%m-%d')}"))


def reset_usage_if_needed(user):
    """Сбрасывает счетчики использования, если прошел месяц."""
    if not user or not hasattr(user, 'usage_reset_date'):
        return
    now = datetime.now()
    reset_date = user.usage_reset_date or now
    if (now - reset_date).days >= 30:
        user.parser_calls_month = 0
        user.inviter_calls_month = 0
        user.usage_reset_date = now


def activate_subscription(user, plan_key: str) -> None:
    plan_key = (plan_key or "none").lower()
    plan = get_plan_details(plan_key)
    if not plan:
        return
    now = datetime.now()
    duration_days = plan.get("duration_days", SUBSCRIPTION_DURATION_DAYS)
    user.subscription_until = now + timedelta(days=duration_days)
    if hasattr(user, 'subscription_plan'):
        user.subscription_plan = plan_key


def record_partner_sale(db, user, plan_key: str, amount: float) -> None:
    if not user or not getattr(user, 'partner_id', None):
        return
    partner = db.query(Partner).filter(Partner.id == user.partner_id).first()
    if not partner:
        return
    commission = amount * (partner.commission_percent or 0.0) / 100.0
    sale = PartnerSale(
        partner_id=partner.id,
        user_id=user.user_id,
        plan_key=plan_key,
        amount=amount,
        commission=commission
    )
    db.add(sale)


def activate_trial(user) -> None:
    if not user:
        return
    if hasattr(user, 'trial_used') and user.trial_used:
        return
    if is_subscription_active(user):
        return
    now = datetime.now()
    if hasattr(user, 'subscription_plan'):
        user.subscription_plan = "trial"
    if hasattr(user, 'subscription_until'):
        user.subscription_until = now + timedelta(hours=24)
    if hasattr(user, 'trial_used'):
        user.trial_used = True


def format_subscription_plan_card(plan_key: str, lang: str) -> str:
    plan = get_plan_details(plan_key)
    if not plan:
        return ""
    duration = plan.get("duration_days", SUBSCRIPTION_DURATION_DAYS)
    period_icon = "📅" if duration <= 30 else "📆"
    accounts_limit = plan.get("accounts_limit")
    parser_limit = plan.get("parser_limit")
    inviter_limit = plan.get("inviter_limit")
    effective_price = get_effective_plan_price(plan_key)
    base_price = plan['price']
    if effective_price < base_price:
        promo_price_text = f"{effective_price:.2f} USD (было {base_price:.2f} USD)"
        promo_note = True
    else:
        promo_price_text = f"{base_price:.2f} USD"
        promo_note = False
    lines = [
        f"💎 <b>{plan['label'][lang]}</b>",
        f"💵 {promo_price_text} | {period_icon} {duration} дней" if lang == "ru" else (f"💵 {promo_price_text} | {period_icon} {duration} днів" if lang == "uk" else f"💵 {promo_price_text} | {period_icon} {duration} days"),
    ]
    if promo_note:
        lines.append(
            "🎁 <b>Акционная цена!</b>" if lang == "ru" else (
            "🎁 <b>Акційна ціна!</b>" if lang == "uk" else
            "🎁 <b>Promotional price!</b>")
        )
    if accounts_limit is not None:
        lines.append(
            f"👥 {accounts_limit} аккаунтов" if lang == "ru" else (f"👥 {accounts_limit} акаунтів" if lang == "uk" else f"👥 Up to {accounts_limit} accounts")
        )
    if parser_limit is not None:
        lines.append(
            f"🔍 Парсер: {parser_limit} вызовов/мес" if lang == "ru" else (f"🔍 Парсер: {parser_limit} викликів/міс" if lang == "uk" else f"🔍 Parser: {parser_limit} calls/month")
        )
    if inviter_limit is not None:
        lines.append(
            f"➕ Инвайтер: {inviter_limit} вызовов/мес" if lang == "ru" else (f"➕ Інвайтер: {inviter_limit} викликів/міс" if lang == "uk" else f"➕ Inviter: {inviter_limit} calls/month")
        )
    lines.append("")
    emojis = {
        "accounts": "👥",
        "parser": "🔍",
        "inviter": "➕",
        "channels": "📢",
        "audiences": "👫",
        "neo": "🧠",
        "likes": "❤️",
        "mailing": "📧",
        "marks": "🏷️",
        "support": "🎯",
        "help": "🚀",
        "client": "💻"
    }
    feature_emojis = {
        "ru": {
            "До 15": "👥",
            "До 60": "👥",
            "До 400": "👥",
            "Парсер:": "🔍",
            "Инвайтер:": "➕",
            "Безлимит": "📢",
            "Парсинг": "📊",
            "Нейро": "🧠",
            "Маслайк": "❤️",
            "Рассылка": "📧",
            "Отметки": "🏷️",
            "Поддержка": "🎯",
            "Помощь": "🚀",
            "Модуль": "💻"
        },
        "uk": {
            "До 15": "👥",
            "До 60": "👥",
            "До 400": "👥",
            "Парсер:": "🔍",
            "Інвайтер:": "➕",
            "Безліміт": "📢",
            "Парсинг": "📊",
            "Нейро": "🧠",
            "Маслайкінг": "❤️",
            "Розсилка": "📧",
            "Позначки": "🏷️",
            "Підтримка": "🎯",
            "Допомога": "🚀",
            "Модуль": "💻"
        },
        "en": {
            "Up to 15": "👥",
            "Up to 60": "👥",
            "Up to 400": "👥",
            "Parser:": "🔍",
            "Inviter:": "➕",
            "Unlimited": "📢",
            "Audience": "📊",
            "Neuro": "🧠",
            "Mass": "❤️",
            "Mailing": "📧",
            "Story": "🏷️",
            "Support": "🎯",
            "Help": "🚀",
            "Module": "💻"
        }
    }
    for feature in plan.get('features', {}).get(lang, []):
        emoji = "✨"
        feature_map = feature_emojis.get(lang, {})
        for key, em in feature_map.items():
            if key.lower() in feature.lower():
                emoji = em
                break
        lines.append(f"{emoji} {feature}")
    return "\n".join(lines)


def get_user_plan_summary(user, lang: str) -> str:
    plan_key = get_user_plan(user)
    plan_label = get_plan_label(plan_key, lang)
    status = format_subscription_status(user, lang)
    if lang == "ru":
        return f"📌 <b>Ваш текущий тариф:</b> {plan_label}\n🕒 {status}"
    if lang == "uk":
        return f"📌 <b>Ваш тариф:</b> {plan_label}\n🕒 {status}"
    return f"📌 <b>Your current plan:</b> {plan_label}\n🕒 {status}"


def get_subscription_menu_text(lang: str, user) -> str:
    header = ("Выберите тариф подписки" if lang == "ru" else ("Виберіть тариф підписки" if lang == "uk" else "Choose a subscription plan"))
    status = format_subscription_status(user, lang)
    trial_note = ""
    if user_can_use_trial(user):
        trial_note = (
            "🎁 Пробный период — 24 часа. Активируйте его внизу меню подписки." if lang == "ru" else
            ("🎁 Пробний період — 24 години. Активуйте його внизу меню підписки." if lang == "uk" else "🎁 Trial period — 24 hours. Activate it at the bottom of the subscription menu.")
        )
    return format_panel(
        "Subscription plans" if lang == "en" else ("Плани підписки" if lang == "uk" else "Планы подписки"),
        [header, f"{status}", trial_note, ""]
    )


def get_subscription_menu_kb(lang: str, user) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    plans = ["start", "pro", "vip"]
    for plan_key in plans:
        for period in ["month", "year"]:
            full_key = plan_key if period == "month" else f"{plan_key}_year"
            plan = get_plan_details(full_key)
            if not plan:
                continue
            effective_price = get_effective_plan_price(full_key)
            plan_label = plan['label'][lang]
            price_text = f"${effective_price:.2f}"
            if effective_price < plan['price']:
                price_text += f" (было ${plan['price']:.2f})"
            kb.row(types.InlineKeyboardButton(text=f"{plan_label} — {price_text}", callback_data=f"show_plan_{full_key}"))
    if user_can_use_trial(user):
        trial_button = (
            "🎁 Пробный период — 24 часа" if lang == "ru" else
            ("🎁 Пробний період — 24 години" if lang == "uk" else "🎁 Trial period — 24 hours")
        )
        kb.row(types.InlineKeyboardButton(text=trial_button, callback_data="buy_trial"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню" if lang == "ru" else ("🏠 Головне меню" if lang == "uk" else "🏠 Main Menu"), callback_data="main_menu_inline"))
    return kb.as_markup()


async def check_plan_limit(user_id: int, lang: str = "ru") -> tuple[bool, str]:
    """Проверяет, есть ли активная подписка. Возвращает (has_subscription, error_message)"""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    db.close()
    if not is_subscription_active(user):
        msg = ("Для использования этой функции требуется активная подписка." if lang == "ru" else 
               ("Для цієї функції потрібна активна підписка." if lang == "uk" else "Active subscription required for this feature."))
        return False, msg
    return True, ""


def plan_supports_feature(plan_key: str, feature: str) -> bool:
    plan_key = (plan_key or "none").lower()
    if feature == "auto_reply":
        return plan_key in ("pro", "pro_year", "vip", "vip_year")
    if feature in ("parser", "inviter", "search_channels", "neuro_comment", "mailing"):
        return plan_key in ("start", "start_year", "trial", "pro", "pro_year", "vip", "vip_year")
    return False


def get_plan_feature_error(feature: str, lang: str) -> str:
    if feature == "auto_reply":
        return (
            "Для доступа к автоответам требуется подписка Pro или VIP." if lang == "ru" else
            ("Для доступу до автовідповідей потрібна підписка Pro або VIP." if lang == "uk" else
             "Auto reply requires a Pro or VIP subscription." )
        )
    if feature == "inviter":
        return (
            "Для доступа к инвайтеру требуется подписка с этой функцией." if lang == "ru" else
            ("Для доступу до інвайтера потрібна підписка з цією функцією." if lang == "uk" else
             "Inviter access requires a subscription plan that includes it." )
        )
    return (
        "Для использования этой функции требуется активная подписка." if lang == "ru" else
        ("Для використання цієї функції потрібна активна підписка." if lang == "uk" else
         "This feature requires an active subscription." )
    )


async def check_plan_access(user_id: int, lang: str = "ru", required_feature: str | None = None) -> tuple[bool, str]:
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    db.close()
    if not is_subscription_active(user):
        msg = ("Для использования этой функции требуется активная подписка." if lang == "ru" else 
               ("Для цієї функції потрібна активна підписка." if lang == "uk" else "Active subscription required for this feature."))
        return False, msg
    if required_feature and not plan_supports_feature(get_user_plan(user), required_feature):
        return False, get_plan_feature_error(required_feature, lang)
    return True, ""


def get_subscription_required_message(lang: str) -> str:
    return (
        "❌ У вас нет активной подписки. Откройте раздел подписки." if lang == "ru" else
        ("❌ У вас немає активної підписки. Відкрийте розділ підписки." if lang == "uk" else
         "❌ You have no active subscription. Open the subscription section." )
    )


async def send_subscription_expired_reminder(user_id: int):
    """Отправить напоминание за день до истечения подписки"""
    try:
        db = SessionLocal()
        user = db.query(User).filter(User.user_id == user_id).first()
        if not user or not user.subscription_until:
            db.close()
            return
        now = datetime.now()
        expires = user.subscription_until
        days_left = (expires - now).days
        if days_left == 1:
            lang = user.language or "ru"
            plan = get_plan_details(user.subscription_plan or "none")
            text = (f"🚨 <b>Подписка истекает завтра!</b>\n\nВаш тариф <b>{plan['label'][lang] if plan else 'Unknown'}</b> закончится {expires.strftime('%Y-%m-%d %H:%M')}.\n\nОткройте раздел Подписка, чтобы продлить." if lang == "ru" else
                    (f"🚨 <b>Підписка закінчується завтра!</b>\n\nВаш тариф <b>{plan['label'][lang] if plan else 'Unknown'}</b> закінчиться {expires.strftime('%Y-%m-%d %H:%M')}.\n\nВідкрийте розділ Підписка, щоб продовжити." if lang == "uk" else
                    f"🚨 <b>Subscription expires tomorrow!</b>\n\nYour {plan['label'][lang] if plan else 'plan'} expires {expires.strftime('%Y-%m-%d %H:%M')}.\n\nOpen Subscription section to renew."))
            try:
                await bot.send_message(user_id, text, parse_mode="HTML")
            except:
                pass
        db.close()
    except Exception as e:
        logging.warning(f"Error sending subscription reminder: {e}")


async def subscription_expiry_reminder_loop():
    """Фоновая задача: проверять каждый час, нужны ли напоминания"""
    while True:
        try:
            await asyncio.sleep(3600)  # Проверяем каждый час
            db = SessionLocal()
            users = db.query(User).filter(User.subscription_until.isnot(None)).all()
            db.close()
            for user in users:
                await send_subscription_expired_reminder(user.user_id)
        except Exception as e:
            logging.error(f"Error in subscription reminder loop: {e}")
            await asyncio.sleep(300)  # Спим 5 минут при ошибке



def allowed_unsubscribed_message(text: str | None) -> bool:
    text = (text or "").strip()
    allowed = {
        "/start", "/help", "/pay", "/subscription", "/profile",
    }
    if text.lower() in allowed:
        return True
    if (
        ui_match("subscription", text)
        or ui_match("profile", text)
        or ui_match("help", text)
        or ui_match("support", text)
        or ui_match("cancel", text)
        or ui_match("language", text)
        or ui_match("shop", text)
        or ui_match("top_up", text)
        or ui_match("tools", text)
        or ui_match("new_campaign", text)
        or ui_match("my_campaigns", text)
        or ui_match("my_accounts", text)
        or ui_match("parser", text)
        or ui_match("inviter", text)
        or ui_match("search_channels", text)
        or ui_match("neuro_comment", text)
        or ui_match("auto_reply", text)
        or ui_match("my_proxies", text)
        or ui_match("back_main", text)
        or text.lower() in ("назад", "back")
        or text in ("🏠 Главное меню", "🏠 Головне меню", "🏠 Main Menu")
    ):
        return True
    return False


def allowed_unsubscribed_callback(data: str | None) -> bool:
    if not data:
        return False
    allowed_callbacks = {
        "check_subscribe",
        "subscription_menu",
        "buy_trial",
        "profile_topup_balance",
        "pay_custom_amount",
        "close",
        "buy_plan_start",
        "buy_plan_pro",
        "buy_plan_vip",
        "subscription_back",
        "add_account_from_accounts",
        "upload_session_from_accounts",
    }
    if data in allowed_callbacks:
        return True

    if data.endswith("_back"):
        return True

    allowed_prefixes = (
        "pay_method_",
        "check_payment_",
        "show_plan_",
        "confirm_buy_",
        "parser_",
        "inviter_",
        "new_campaign",
        "my_campaigns",
        "my_accounts",
        "add_account_",
        "upload_session_",
        "finish_upload_session",
        "show_proxies",
        "search_channels",
        "neuro_",
        "auto_reply_",
        "subscription_back",
        "main_menu_",
        "back_",
        "parser_back",
        "inviter_back",
        "neuro_back",
        "auto_reply_back",
        "copy_ref",
        "account_menu_",
        "logs_acc_",
        "auto_reply_acc_",
        "proxy_acc_",
        "del_",
        "help_",
        "set_lang_",
    )
    return any(data.startswith(prefix) for prefix in allowed_prefixes)


async def check_subscription(user_id: int) -> bool:
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    db.close()
    return is_subscription_active(user)


class SubscriptionMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user_id = event.from_user.id if hasattr(event, 'from_user') else None
        if user_id == ADMIN_ID:
            return await handler(event, data)

        if isinstance(event, types.Message):
            state_obj = data.get("state") if isinstance(data, dict) else None
            if state_obj is not None:
                try:
                    current_state = await state_obj.get_state()
                except Exception:
                    current_state = None
                if current_state and (current_state.endswith("pay_amount") or current_state.endswith("buy_promo_code")):
                    return await handler(event, data)

            if allowed_unsubscribed_message(event.text):
                return await handler(event, data)
        elif isinstance(event, types.CallbackQuery):
            if allowed_unsubscribed_callback(event.data):
                return await handler(event, data)

        if user_id and await check_subscription(user_id):
            return await handler(event, data)

        kb = InlineKeyboardBuilder()
        kb.row(
            types.InlineKeyboardButton(text="🔗 Перейти к подписке", callback_data="subscription_menu")
        )
        kb.row(
            types.InlineKeyboardButton(text="🔁 Проверить подписку", callback_data="check_subscribe")
        )

        if isinstance(event, types.Message):
            await event.answer(
                "❗ Для использования функций требуется активная подписка. Откройте раздел подписки и выберите тариф.",
                reply_markup=kb.as_markup()
            )
        elif isinstance(event, types.CallbackQuery):
            await event.answer("❗ Для использования функций требуется активная подписка.", show_alert=True)
        return


def _parse_product_data(prod):
    raw = prod.data or ""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    try:
        data = ast.literal_eval(raw)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"raw_data": raw}


def safe_parse_json_payload(raw: str | None) -> dict:
    if not raw:
        return {}
    raw_str = raw.strip()
    if not raw_str:
        return {}
    try:
        data = json.loads(raw_str)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    try:
        data = ast.literal_eval(raw_str)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def format_product_description(prod, lang: str) -> str:
    data = _parse_product_data(prod)
    desc = prod.description or data.get(f"desc_{lang}", data.get("desc_ru", ""))
    return desc or ""


def format_product_details(prod, lang: str) -> str:
    data = _parse_product_data(prod)
    desc = format_product_description(prod, lang)
    lines = []
    if desc:
        lines.append(desc)
    for key, value in data.items():
        if key.startswith("desc_"):
            continue
        if value is None or str(value).strip() == "":
            continue
        pretty_key = key.replace("_", " ").capitalize()
        lines.append(f"{pretty_key}: {value}")
    return "\n".join(lines).strip()


def format_product_data(prod) -> str:
    data = _parse_product_data(prod)
    lines = []
    for key, value in data.items():
        if key.startswith("desc_"):
            continue
        if value is None or str(value).strip() == "":
            continue
        pretty_key = key.replace("_", " ").capitalize()
        lines.append(f"{pretty_key}: {value}")
    return "\n".join(lines).strip()


def user_balance(u) -> float:
    """Безопасно вернуть баланс пользователя как float, даже если в БД NULL."""
    try:
        return float(u.balance) if (u is not None and u.balance is not None) else 0.0
    except Exception:
        return 0.0


def charge_balance(user_id: int, amount: float) -> bool:
    """Списывает указанную сумму с баланса пользователя, если достаточно средств."""
    if amount <= 0:
        return True
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user or user.balance is None or user.balance < amount:
        db.close()
        return False
    user.balance -= amount
    db.commit()
    db.close()
    return True


def has_active_subscription(user_id: int) -> bool:
    """Проверяет, есть ли у пользователя активная подписка."""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    db.close()
    return is_subscription_active(user)


def refund_balance(user_id: int, amount: float):
    """Возвращает сумму на баланс пользователя."""
    if amount <= 0:
        return
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return
    user.balance = float(user.balance or 0.0) + amount
    db.commit()
    db.close()

# --- [ МАШИНА СОСТОЯНИЙ (FSM) ] ---
class UserStates(StatesGroup):
    add_phone = State()
    add_code = State()
    add_password = State()
    spam_text = State()
    spam_chats = State()
    spam_photo = State()
    spam_type = State()
    spam_interval = State()
    neuro_comment_prompt = State()
    neuro_comment_chats = State()
    neuro_comment_account = State()
    neuro_comment_frequency = State()
    neuro_comment_edit_prompt = State()
    auto_reply_text = State()
    save_campaign_name = State()
    # save_campaign_format = State()  # удален: автоматический выбор формата
    pay_amount = State()
    pay_method = State()
    forward_message = State()
    edit_campaign_text = State()
    edit_campaign_chats = State()
    add_campaign_chats = State()
    admin_add_product_name = State()
    admin_add_product_desc = State()
    admin_add_product_price = State()
    admin_add_product_data = State()
    add_proxy = State()
    admin_edit_product_select = State()
    admin_edit_product_field = State()
    admin_edit_product_value = State()
    admin_delete_product_select = State()
    # Parser states (new)
    parser_menu = State()
    parser_search_type = State()  # word или link
    parser_source = State()
    parser_search_query = State()
    parser_filter_activity = State()
    parser_filter_messages = State()
    parser_filter_avatar = State()
    parser_filter_bots = State()
    parser_filter_deleted = State()
    parser_filter_premium = State()
    parser_export_format = State()
    parser_running = State()
    # Inviter states (new)
    inviter_menu = State()
    inviter_upload_list = State()
    inviter_target_chat = State()
    inviter_account_select = State()
    inviter_settings_pause = State()
    inviter_proxy = State()
    inviter_running = State()
    select_all_proxies = State()
    # Old parser states (keep for compatibility)
    parser_chat_link = State()
    parser_count = State()
    inviter_targets = State()
    inviter_channel_link = State()
    inviter_count = State()
    search_query = State()
    search_type = State()
    search_min_subs = State()
    search_max_subs = State()
    search_limit = State()
    comment_spam_channel = State()
    comment_spam_text = State()
    add_proxy = State()
    upload_session = State()

class CampaignStates(StatesGroup):
    CHOOSING_ACCOUNT = State()

class AdminStates(StatesGroup):
    search_id = State()
    broadcast_msg = State()
    topup_user_id = State()
    topup_amount = State()
    proxy_check = State()
    set_balance_user_id = State()
    set_balance_amount = State()
    manage_sub_user_id = State()
    promo_price = State()
    promo_code_name = State()
    promo_code_type = State()
    promo_code_value = State()
    buy_promo_code = State()
    partner_name = State()
    partner_channel = State()
    partner_profile = State()
    partner_edit_value = State()

# --- [ КЛАВИАТУРЫ ] ---

def get_parser_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню парсера"""
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🔤 Поиск по словам", callback_data="parser_search_words"))
    kb.row(types.InlineKeyboardButton(text="🔗 Поиск по ссылкам", callback_data="parser_search_links"))
    kb.row(types.InlineKeyboardButton(text="👥 Парсер людей", callback_data="parser_parse_members"))
    kb.row(types.InlineKeyboardButton(text="➕ Добавить найденные", callback_data="parser_add_found"))
    kb.row(types.InlineKeyboardButton(text="⚙️ Автодобавление", callback_data="parser_auto_add"))
    kb.row(types.InlineKeyboardButton(text="⚙️ Настройки", callback_data="parser_settings"))
    kb.row(types.InlineKeyboardButton(text="🚫 Черный список", callback_data="parser_blacklist"))
    kb.row(types.InlineKeyboardButton(text="📥 Скачать результаты", callback_data="parser_download"))
    return kb.as_markup()

def get_parser_filter_kb() -> InlineKeyboardMarkup:
    """Меню фильтров парсера"""
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🟢 Активность", callback_data="filter_activity"))
    kb.row(types.InlineKeyboardButton(text="💬 Мин. сообщений", callback_data="filter_messages"))
    kb.row(types.InlineKeyboardButton(text="🖼️ Аватар", callback_data="filter_avatar"))
    kb.row(types.InlineKeyboardButton(text="🤖 Боты", callback_data="filter_bots"))
    kb.row(types.InlineKeyboardButton(text="🗑️ Удаленные", callback_data="filter_deleted"))
    kb.row(types.InlineKeyboardButton(text="⭐ Premium", callback_data="filter_premium"))
    kb.row(types.InlineKeyboardButton(text="📊 Формат", callback_data="filter_format"))
    kb.row(types.InlineKeyboardButton(text="🔙 Назад", callback_data="parser_back"))
    return kb.as_markup()

def get_inviter_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню инвайтера"""
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="📥 Загрузить список", callback_data="inviter_upload"))
    kb.row(types.InlineKeyboardButton(text="🎯 Целевой чат", callback_data="inviter_target"))
    kb.row(types.InlineKeyboardButton(text="👤 Аккаунты", callback_data="inviter_accounts"))
    kb.row(types.InlineKeyboardButton(text="🧳 Прокси", callback_data="inviter_proxy"))
    kb.row(types.InlineKeyboardButton(text="⚙️ Настройки", callback_data="inviter_settings"))
    kb.row(types.InlineKeyboardButton(text="▶️ Запуск", callback_data="inviter_start_btn"))
    kb.row(types.InlineKeyboardButton(text="⏹️ Стоп", callback_data="inviter_stop_btn"))
    return kb.as_markup()

def get_user_kb(lang: str = "ru"):
    kb = ReplyKeyboardBuilder()
    buttons = [
        ui_label(lang, "profile"),
        ui_label(lang, "subscription"),
        ui_label(lang, "tools"),
        ui_label(lang, "help"),
        ui_label(lang, "top_up"),
        ui_label(lang, "shop"),
        ui_label(lang, "support"),
        ui_label(lang, "language"),
    ]
    for btn in buttons:
        kb.add(types.KeyboardButton(text=btn))
    kb.adjust(2, 2, 3)
    return kb.as_markup(resize_keyboard=True)


def get_tools_menu_kb(lang: str = "ru"):
    kb = ReplyKeyboardBuilder()
    buttons = [
        ui_label(lang, "new_campaign"),
        ui_label(lang, "my_campaigns"),
        ui_label(lang, "my_accounts"),
        ui_label(lang, "parser"),
        ui_label(lang, "inviter"),
        ui_label(lang, "search_channels"),
        ui_label(lang, "neuro_comment"),
        ui_label(lang, "auto_reply"),
        ui_label(lang, "forward_message"),
        ui_label(lang, "my_proxies"),
        ui_label(lang, "back_main"),
    ]
    for btn in buttons:
        kb.add(types.KeyboardButton(text=btn))
    kb.adjust(3, 2, 2, 2, 1)
    return kb.as_markup(resize_keyboard=True)

def get_admin_kb():
    kb = ReplyKeyboardBuilder()
    kb.row(types.KeyboardButton(text="📊 Статистика"), types.KeyboardButton(text="📜 Логи"))
    kb.row(types.KeyboardButton(text="🔍 Поиск профиля"), types.KeyboardButton(text="📢 Рассылка по боту"))
    kb.row(types.KeyboardButton(text="👥 Список юзеров"), types.KeyboardButton(text="🤝 Партнёры"))
    kb.row(types.KeyboardButton(text="🗓️ Управление подписками"), types.KeyboardButton(text="💳 Пополнить пользователю"))
    kb.row(types.KeyboardButton(text="🛒 Управление магазином"), types.KeyboardButton(text="🎁 Управление акциями"))
    kb.row(types.KeyboardButton(text=" Управление промокодами"))
    kb.row(types.KeyboardButton(text="🧪 Проверка прокси"))
    return kb.as_markup(resize_keyboard=True)

def get_cancel_kb(lang: str = "ru"):
    kb = ReplyKeyboardBuilder()
    kb.row(types.KeyboardButton(text=ui_label(lang, "cancel")))
    return kb.as_markup(resize_keyboard=True)

@dp.message(lambda m: ui_match("tools", m.text))
async def tools_menu(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    await m.answer(
        "🔧 <b>ИНСТРУМЕНТЫ</b>\n\nВыберите нужную функцию:" if lang == "ru" else ("🔧 <b>TOOLS</b>\n\nChoose the function:" if lang == "en" else "🔧 <b>ІНСТРУМЕНТИ</b>\n\nОберіть потрібну функцію:"),
        reply_markup=get_tools_menu_kb(lang),
        parse_mode="HTML"
    )

@dp.message(lambda m: ui_match("back_main", m.text))
async def back_to_main_menu(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    await state.clear()
    await m.answer(
        "🏠 <b>Главное меню</b>" if lang == "ru" else ("🏠 <b>Main menu</b>" if lang == "en" else "🏠 <b>Головне меню</b>"),
        reply_markup=get_user_kb(lang),
        parse_mode="HTML"
    )

def get_invite_stop_kb():
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="❌ Остановить инвайт", callback_data="invite_stop"))
    return kb.as_markup()

def get_admin_menu_kb():
    kb = ReplyKeyboardBuilder()
    kb.row(types.KeyboardButton(text="🏠 Главное меню"))
    return kb.as_markup(resize_keyboard=True)

# Глобальные переменные
spam_tasks = {} # Хранение активных asyncio задач рассылки
active_clients = {} # Временное хранение Telethon клиентов при авторизацией
pending_campaign_drafts = {}  # Черновики кампаний до сохранения/запуска
background_jobs = {}  # Временные фоновые задачи для парсера/инвайтера/поиска
spam_runtime_stats = {}  # Статистика активной рассылки по пользователю

async def check_subscription(user_id: int) -> bool:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.user_id == user_id).first()
    except Exception as e:
        logging.warning(f"Failed to query user {user_id}: {e}")
        user = None
    db.close()
    return is_subscription_active(user)

class SubscriptionMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user_id = event.from_user.id if hasattr(event, 'from_user') else None
        if user_id == ADMIN_ID:
            return await handler(event, data)

        if isinstance(event, types.Message):
            state_obj = data.get("state") if isinstance(data, dict) else None
            if state_obj is not None:
                try:
                    current_state = await state_obj.get_state()
                except Exception:
                    current_state = None
                if current_state and (current_state.endswith("pay_amount") or current_state.endswith("buy_promo_code")):
                    return await handler(event, data)

            if allowed_unsubscribed_message(event.text):
                return await handler(event, data)
        elif isinstance(event, types.CallbackQuery):
            if allowed_unsubscribed_callback(event.data):
                return await handler(event, data)

        if user_id and await check_subscription(user_id):
            return await handler(event, data)

        lang = get_user_lang(user_id or 0)
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        kb.row(types.InlineKeyboardButton(text="🔁 Проверить подписку" if lang == "ru" else ("🔁 Перевірити підписку" if lang == "uk" else "🔁 Check subscription"), callback_data="check_subscribe"))

        if isinstance(event, types.Message):
            await event.answer(
                "❗ Для использования функций требуется активная подписка. Откройте раздел подписки и выберите тариф.",
                reply_markup=kb.as_markup()
            )
        elif isinstance(event, types.CallbackQuery):
            await event.answer("❗ Для использования функций требуется активная подписка.", show_alert=True)
        return

# Настройка middleware
dp.message.middleware(SubscriptionMiddleware())
dp.callback_query.middleware(SubscriptionMiddleware())

# Фоновые задачи парсера / инвайтера / поиска

def get_active_job(user_id: int, job_type: str):
    return background_jobs.get(user_id, {}).get(job_type)


def set_active_job(user_id: int, job_type: str, task):
    if user_id not in background_jobs:
        background_jobs[user_id] = {}
    background_jobs[user_id][job_type] = task


def clear_active_job(user_id: int, job_type: str):
    if user_id not in background_jobs:
        return
    background_jobs[user_id].pop(job_type, None)
    if not background_jobs[user_id]:
        background_jobs.pop(user_id, None)


def resolve_session_path(raw_path: str) -> str:
    """Приводит путь сессии к абсолютному виду."""
    p = (raw_path or "").strip()
    if not p:
        return ""
    if os.path.isabs(p):
        return p
    return os.path.normpath(os.path.join(BASE_DIR, p))


def ensure_account_session_file(account):
    """Восстанавливает отсутствующий локальный сессионный файл из сохраненного blob в БД."""
    if not account or not account.session_file:
        return ""
    session_path = resolve_session_path(account.session_file)
    if os.path.exists(session_path):
        return session_path
    if not account.session_data:
        return session_path
    session_dir = os.path.dirname(session_path)
    if session_dir and not os.path.exists(session_dir):
        os.makedirs(session_dir, exist_ok=True)
    try:
        with open(session_path, "wb") as f:
            f.write(account.session_data)
        logging.info(f"Restored missing session file for account {account.phone} to {session_path}")
        return session_path
    except Exception as e:
        logging.error(f"Failed to restore session file for account {account.phone}: {e}")
        return session_path

def extract_invite_hash(chat_link: str) -> str | None:
    if not chat_link:
        return None
    cleaned = chat_link.strip()
    cleaned = re.sub(r"^(https?://)?(www\.)?(t\.me|telegram\.me)/", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.rstrip("/")
    if cleaned.lower().startswith("joinchat/"):
        cleaned = cleaned.split("/", 1)[1]
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    if re.match(r"^[A-Za-z0-9_-]+$", cleaned):
        return cleaned
    return None

async def resolve_chat_entity(client: TelegramClient, chat_link: str):
    """Возвращает entity чата, включая invite links (joinchat/+hash)."""
    if not chat_link:
        raise ValueError("Empty chat link")

    cleaned_link = chat_link.strip()
    cleaned_link = re.sub(r"^(https?://)?(www\.)?(t\.me|telegram\.me)/", "", cleaned_link, flags=re.IGNORECASE)
    cleaned_link = cleaned_link.rstrip("/")
    invite_hash = extract_invite_hash(chat_link)
    is_invite_link = bool(re.search(r"(joinchat|\+)", chat_link, flags=re.IGNORECASE))

    if invite_hash and is_invite_link:
        try:
            updates = await client(ImportChatInviteRequest(invite_hash))
            if hasattr(updates, 'chats') and updates.chats:
                return updates.chats[0]
        except Exception:
            pass
    try:
        return await client.get_entity(cleaned_link)
    except Exception as e:
        if invite_hash and is_invite_link:
            try:
                updates = await client(ImportChatInviteRequest(invite_hash))
                if hasattr(updates, 'chats') and updates.chats:
                    return updates.chats[0]
            except Exception:
                pass
        raise e

async def resolve_target_entity(client: TelegramClient, target: str):
    """Разрешает цель из username/id или id:access_hash для инвайта."""
    if not target:
        raise ValueError("Empty target")
    target = target.strip()
    if ":" in target:
        user_id_str, access_hash_str = target.split(":", 1)
        if user_id_str.isdigit() and access_hash_str.isdigit():
            return InputPeerUser(int(user_id_str), int(access_hash_str))
    if target.startswith("@"):
        try:
            return await client.get_input_entity(target)
        except Exception:
            return await client.get_entity(target)
    if target.isdigit():
        try:
            return await client.get_input_entity(int(target))
        except Exception:
            return await client.get_entity(int(target))
    if re.fullmatch(r"\w[\w\d_]{4,31}", target):
        username = f"@{target}"
        try:
            return await client.get_input_entity(username)
        except Exception:
            return await client.get_entity(username)
    return await client.get_input_entity(target)

async def add_target_to_contacts(client: TelegramClient, target_entity, target_text: str) -> bool:
    """Добавляет пользователя в контакты, если возможно."""
    try:
        contact_entity = target_entity
        if not isinstance(target_entity, InputPeerUser):
            try:
                contact_entity = await client.get_input_entity(target_text)
            except Exception:
                contact_entity = target_entity

        first_name = None
        last_name = ""
        if hasattr(target_entity, 'first_name') and target_entity.first_name:
            first_name = target_entity.first_name
        if hasattr(target_entity, 'last_name') and target_entity.last_name:
            last_name = target_entity.last_name
        if not first_name:
            if isinstance(target_text, str) and target_text.startswith("@"):
                first_name = target_text[1:]
            else:
                first_name = str(target_text) or "Без имени"

        await client(AddContactRequest(
            id=contact_entity,
            first_name=first_name,
            last_name=last_name,
            phone="",
            add_phone_privacy_exception=False,
        ))
        logging.info(f"Add contact succeeded for {target_text}")
        return True
    except Exception as e:
        logging.warning(f"Add contact failed for {target_text}: {e}")
        return False

def is_supported_media_source(value: str) -> bool:
    """Telethon принимает локальный путь, URL или bytes-like источник."""
    src = (value or "").strip()
    if not src:
        return False
    if src.startswith(("http://", "https://")):
        return True
    return os.path.exists(src)

async def download_bot_photo_to_local(file_id: str, user_id: int) -> str | None:
    """Скачивает фото из Bot API в локальный файл для отправки через Telethon."""
    try:
        tg_file = await bot.get_file(file_id)
        if not tg_file or not tg_file.file_path:
            return None

        media_dir = os.path.join(BASE_DIR, "media")
        if not os.path.exists(media_dir):
            os.makedirs(media_dir)

        ext = os.path.splitext(tg_file.file_path)[1] or ".jpg"
        local_path = os.path.join(media_dir, f"{user_id}_{int(datetime.now().timestamp())}{ext}")
        file_url = f"https://api.telegram.org/file/bot{API_TOKEN}/{tg_file.file_path}"

        async with aiohttp.ClientSession() as session:
            async with session.get(file_url, timeout=30) as resp:
                if resp.status != 200:
                    return None
                content = await resp.read()
        with open(local_path, "wb") as f:
            f.write(content)
        return local_path
    except Exception as e:
        logging.warning(f"[SPAM] Не удалось скачать фото {file_id}: {e}")
        return None

async def send_campaign_activity_card(m: types.Message, text: str, reply_markup=None):
    """Отправляет карточку активности рассылки с баннером."""
    await send_banner_card(m, CAMPAIGN_BANNER_URL, text, reply_markup=reply_markup)

def resolve_banner_source(source: str):
    """Преобразует источник баннера в URL/file_id или локальный FSInputFile."""
    src = (source or "").strip()
    if not src:
        return None

    # URL и file_id оставляем как есть.
    if src.startswith(("http://", "https://")):
        return src

    # Пробуем найти локальный файл по нескольким путям.
    candidates = [src, os.path.join(".", src), os.path.join("..", src)]
    for path in candidates:
        norm_path = os.path.normpath(path)
        if os.path.exists(norm_path):
            return FSInputFile(norm_path)

    # Если путь не найден, отправим как есть (возможно, это file_id).
    return src

async def send_banner_card(m: types.Message, banner_url: str, text: str, reply_markup=None):
    """Универсальная отправка карточки: баннер + подпись (или текстовый fallback)."""
    banner_source = resolve_banner_source(banner_url)
    if banner_source:
        try:
            await m.answer_photo(banner_source, caption=text, reply_markup=reply_markup, parse_mode="HTML")
            return
        except Exception as e:
            logging.warning(f"Не удалось отправить баннер карточки: {e}")
    await m.answer(text, reply_markup=reply_markup, parse_mode="HTML")

async def safe_edit_callback_message(c: CallbackQuery, text: str, reply_markup=None, parse_mode: str = "HTML"):
    """Пробуем отредактировать сообщение, иначе отправляем новый текст как fallback."""
    if c.message:
        try:
            await c.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return True
        except Exception as e:
            logging.warning(f"safe_edit_callback_message failed: {e}")
    try:
        await c.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return False
    except Exception as e:
        logging.error(f"safe_edit_callback_message fallback answer failed: {e}")
        return False

def format_panel(title: str, body_lines: list[str], footer: str | None = None) -> str:
    """Единый шаблон UI-сообщений в боте."""
    text = [f"✨ <b>{title}</b>", "━━━━━━━━━━━━━━━━━━━━"]
    text.extend(body_lines)
    if footer:
        text.extend(["━━━━━━━━━━━━━━━━━━━━", footer])
    return "\n".join(text)

def parse_campaign_chats(raw) -> list[str]:
    """Список чатов из JSON-строки в БД (или устаревший формат)."""
    if not raw:
        return []
    raw_str = str(raw).strip()
    if not raw_str:
        return []
    try:
        data = json.loads(raw_str)
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception:
        pass
    try:
        data = ast.literal_eval(raw_str)
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()]
    except Exception:
        pass

    # Фоллбек для строкового списка через новые строки, запятые или точки с запятой.
    items = re.split(r"[\n,;]+", raw_str)
    return [item.strip() for item in items if item.strip()]

def normalize_chat_lines(lines: list[str]) -> list[str]:
    """Нормализация списка чатов: trim + дедупликация с сохранением порядка."""
    out = []
    seen = set()
    for raw in lines:
        chat = (raw or "").strip()
        if not chat:
            continue
        if chat in seen:
            continue
        seen.add(chat)
        out.append(chat)
    return out


def parse_parser_file_targets(lines: list[str]) -> list[str]:
    """Извлекает из TXT-файла парсера уникальные id или @username для инвайта."""
    targets = []
    seen = set()
    for raw in lines:
        if not raw:
            continue
        line = raw.strip()
        if not line:
            continue
        # Форматы: "12345678 | @username | Name", "@username", "12345678"
        parts = [p.strip() for p in re.split(r"[|,;]+", line) if p.strip()]
        user_id = None
        username = None
        access_hash = None
        for part in parts:
            if part.startswith("@") and re.fullmatch(r"@\w[\w\d_]{4,31}", part):
                username = part
                continue
            if part.isdigit():
                if not user_id:
                    user_id = part
                else:
                    access_hash = part
                continue
            if re.fullmatch(r"\w[\w\d_]{4,31}", part):
                if not user_id and not username:
                    username = f"@{part}"
                    continue
            match = re.search(r"@\w[\w\d_]{4,31}", part)
            if match:
                username = match.group(0)
                continue
            match = re.search(r"\b(\d{5,20})\b", part)
            if match:
                if not user_id:
                    user_id = match.group(1)
                elif not access_hash:
                    access_hash = match.group(1)
                continue
        target = None
        if user_id and access_hash:
            target = f"{user_id}:{access_hash}"
        elif username:
            target = username
        elif user_id:
            target = user_id
        if not target:
            continue
        if target in seen:
            continue
        seen.add(target)
        targets.append(target)
    return targets

async def read_uploaded_chat_list(doc: types.Document) -> list[str]:
    """
    Читает чаты из загруженного пользователем файла:
    - .txt/.csv (строка = чат)
    - .zip (ищем внутри .txt/.csv)
    """
    tg_file = await bot.get_file(doc.file_id)
    if not tg_file or not tg_file.file_path:
        return []

    file_url = f"https://api.telegram.org/file/bot{API_TOKEN}/{tg_file.file_path}"
    async with aiohttp.ClientSession() as session:
        async with session.get(file_url, timeout=30) as resp:
            if resp.status != 200:
                return []
            content = await resp.read()

    filename = (doc.file_name or "").lower()
    lines: list[str] = []

    if filename.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                for member in zf.namelist():
                    lower = member.lower()
                    if lower.endswith(".txt") or lower.endswith(".csv"):
                        data = zf.read(member).decode("utf-8", errors="ignore")
                        lines.extend(data.splitlines())
        except Exception:
            return []
    else:
        try:
            data = content.decode("utf-8", errors="ignore")
            lines = data.splitlines()
        except Exception:
            return []

    return normalize_chat_lines(lines)

def add_log(uid, action):
    db = SessionLocal()
    db.add(Log(user_id=uid, action=action))
    db.commit()
    db.close()

def add_campaign_log(campaign_id, account_id, action, details=None):
    db = SessionLocal()
    try:
        log = CampaignLog(campaign_id=campaign_id, account_id=account_id, action=action, details=json.dumps(details or {}, ensure_ascii=False))
        db.add(log)
        db.commit()
    except Exception as e:
        logging.error(f"Failed to add campaign log: {e}")
    finally:
        db.close()

def update_campaign_stats(campaign_id, success=True, spent=0.0):
    db = SessionLocal()
    try:
        campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
        if campaign:
            if success:
                campaign.successful_count += 1
            else:
                campaign.failed_count += 1
            campaign.spent_usd += spent
            campaign.total_runs += 1
            total = campaign.successful_count + campaign.failed_count
            if total > 0:
                campaign.avg_success_rate = (campaign.successful_count / total) * 100
            campaign.last_run_at = datetime.now()
            db.commit()
    except Exception as e:
        logging.error(f"Failed to update campaign stats: {e}")
    finally:
        db.close()

# --- [ ПАРСЕР И ИНВАЙТЕР ] ---

async def parse_chat(user_id: int, chat_link: str, chat_id: int = None, limit: int = 0) -> tuple:
    """Парсит участников из чата-донора, фильтрует, сохраняет в БД и создаёт TXT отчёт."""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return ("❌ Пользователь не найден.", None)

    accounts = db.query(Account).filter(Account.owner_id == user_id, Account.approved == True).all()
    if not accounts:
        db.close()
        return ("❌ У вас нет подключенных аккаунтов.", None)

    account = accounts[0]  # Используем первый аккаунт
    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        db.close()
        return ("❌ Файл сессии не найден.", None)

    client = TelegramClient(session_path, API_ID, API_HASH)
    try:
        await client.start()
        # Получить entity чата
        try:
            chat_entity = await resolve_chat_entity(client, chat_link)
        except Exception as e:
            db.close()
            return (f"❌ Не удалось получить чат: {str(e)}", None)

        # Получить участников
        participants = await client.get_participants(chat_entity)
        filtered_users = []
        one_month_ago = datetime.now() - timedelta(days=30)
        checked_count = 0
        skipped_bots = 0
        skipped_inactive = 0

        for i, p in enumerate(participants):
            checked_count += 1
            if p.bot:
                skipped_bots += 1
                continue
            if hasattr(p.status, 'date') and p.status.date < one_month_ago:
                skipped_inactive += 1
                continue
            filtered_users.append(p)
            if chat_id and (checked_count) % 50 == 0:
                await bot.send_message(chat_id, f"🔍 Проверено {checked_count} участников, найдено {len(filtered_users)} активных.")
            if limit > 0 and len(filtered_users) >= limit:
                break

        # Сохранить в БД
        saved_count = 0
        duplicates_count = 0
        parsed_lines = []
        for p in filtered_users:
            existing = db.query(ParsedUser).filter(ParsedUser.user_id == p.id).first()
            if not existing:
                parsed_user = ParsedUser(
                    user_id=p.id,
                    username=p.username,
                    first_name=p.first_name,
                    last_name=p.last_name,
                    status='ready',
                    owner_id=user_id
                )
                db.add(parsed_user)
                saved_count += 1
            else:
                duplicates_count += 1
            username = f"@{p.username}" if p.username else "[без ника]"
            full_name = " ".join(filter(None, [p.first_name or "", p.last_name or ""])) or "[без имени]"
            access_hash = getattr(p, 'access_hash', None)
            if access_hash:
                parsed_lines.append(f"{p.id} | {username} | {full_name} | {access_hash}")
            else:
                parsed_lines.append(f"{p.id} | {username} | {full_name}")

        db.commit()
        # Инкремент счетчика парсера
        user.parser_calls_month = (user.parser_calls_month or 0) + 1
        db.commit()
        db.close()

        if not os.path.exists(os.path.join(BASE_DIR, 'media')):
            os.makedirs(os.path.join(BASE_DIR, 'media'), exist_ok=True)

        timestamp = int(datetime.now().timestamp())
        txt_file = os.path.join(BASE_DIR, 'media', f"parsed_users_{user_id}_{timestamp}.txt")
        with open(txt_file, 'w', encoding='utf-8') as f:
            f.write(f"Парсер участников\n")
            f.write(f"Чат: {chat_link}\n")
            f.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Запрошено: {limit if limit > 0 else 'все'}\n")
            f.write(f"Проверено участников: {checked_count}\n")
            f.write(f"Пропущено ботов: {skipped_bots}\n")
            f.write(f"Пропущено неактивных: {skipped_inactive}\n")
            f.write(f"Всего активных после фильтра: {len(filtered_users)}\n")
            f.write(f"Новых сохранено: {saved_count}\n")
            f.write(f"Уже было: {duplicates_count}\n")
            f.write("\n")
            for line in parsed_lines:
                f.write(f"{line}\n")

        return (f"✅ Спарсено {len(filtered_users)} участников, сохранено {saved_count} новых, уже было {duplicates_count}. Проверено {checked_count}, ботов пропущено {skipped_bots}, неактивных пропущено {skipped_inactive}.", txt_file)

    except Exception as e:
        db.close()
        return (f"❌ Ошибка парсинга: {str(e)}", None)
    finally:
        await client.disconnect()

async def invite_users(user_id: int, count: int, channel_link: str, parsed_targets=None, chat_id: int = None, account_id: int = None, proxy: str = None) -> tuple:
    """Приглашает пользователей и создает TXT отчет."""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return ("❌ Пользователь не найден.", None)

    accounts = db.query(Account).filter(Account.owner_id == user_id, Account.approved == True).all()
    if not accounts:
        db.close()
        return ("❌ У вас нет подключенных аккаунтов.", None)

    if account_id:
        account = next((a for a in accounts if a.id == account_id), None)
        if not account:
            db.close()
            return ("❌ Выбранный аккаунт не найден.", None)
    else:
        account = accounts[0]
    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        db.close()
        return ("❌ Файл сессии не найден.", None)
    if not parsed_targets:
        db.close()
        return ("❌ Нет целей для инвайта. Загрузите список пользователей перед запуском.", None)

    proxy_config = parse_proxy_string(proxy) if proxy else None
    telethon_proxy = create_telethon_proxy(proxy_config) if proxy_config else None
    client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
    try:
        await client.start()
        try:
            channel_entity = await resolve_chat_entity(client, channel_link)
        except Exception as e:
            db.close()
            return (f"❌ Не удалось получить канал: {str(e)}", None)

        targets_to_process = parsed_targets[:count] if count and count > 0 else parsed_targets
        invited_count = 0
        failed_count = 0
        privacy_error_count = 0
        contacts_added_count = 0
        contacts_failed_count = 0
        account_index = 0
        results_log = []
        progress_chat_id = chat_id
        contacts_to_invite = []

        async def invite_target_to_chat(entity, target_user, target_text):
            entity_type = type(entity).__name__
            target_id = getattr(entity, 'id', None)
            logging.info(f"Invite request: entity={entity_type}({target_id}) target={target_text}")
            try:
                is_channel_like = isinstance(entity, ChannelForbidden) or getattr(entity, 'broadcast', False) or getattr(entity, 'megagroup', False)
                if is_channel_like:
                    invite_entity = None
                    if isinstance(entity, InputChannel):
                        invite_entity = entity
                    else:
                        try:
                            invite_entity = await client.get_input_entity(entity)
                        except Exception as conv_exc:
                            logging.warning(f"Failed to convert chat entity to input entity: {conv_exc}")
                            if hasattr(entity, 'id') and hasattr(entity, 'access_hash'):
                                invite_entity = InputChannel(entity.id, entity.access_hash)
                    if invite_entity is None:
                        raise ValueError(f"Cannot convert entity {entity_type}({target_id}) to InputChannel")
                    await client(functions.channels.InviteToChannelRequest(invite_entity, [target_user]))
                else:
                    target_chat_id = entity.id if hasattr(entity, 'id') else entity
                    await client(AddChatUserRequest(target_chat_id, target_user, 0))
            except (ChatAdminRequiredError, UserAdminInvalidError) as e:
                logging.error(f"Invite failed for {target_text}: admin permission required in {entity_type}({target_id}) - {e}")
                raise
            except Exception as e:
                logging.error(f"Invite failed for {target_text} in {entity_type}({target_id}): {e}")
                raise

        if progress_chat_id:
            await bot.send_message(progress_chat_id, f"🚀 Запуск инвайта: найдено {len(targets_to_process)} целей. Сначала добавляю контакты, потом приглашу в канал...")

        # Этап 1: добавление целей в контакты
        for i, pu in enumerate(targets_to_process):
            try:
                if isinstance(pu, str):
                    target_text = pu
                    target_user = await resolve_target_entity(client, pu)
                else:
                    username = pu.get("username") if isinstance(pu, dict) else getattr(pu, 'username', None)
                    user_id_value = pu.get("user_id") if isinstance(pu, dict) else getattr(pu, 'user_id', None)
                    if username:
                        target_text = f"@{username}" if not username.startswith("@") else username
                    else:
                        target_text = str(user_id_value)
                    target_user = await resolve_target_entity(client, target_text)
                if not target_user:
                    raise ValueError(f"Не удалось резолвить цель: {target_text}")

                contact_added = await add_target_to_contacts(client, target_user, target_text)
                if contact_added:
                    contacts_added_count += 1
                    contacts_to_invite.append((target_user, target_text, pu))
                    results_log.append(f"📇 {target_text} - контакт добавлен")
                else:
                    contacts_failed_count += 1
                    results_log.append(f"⚠️ {target_text} - не удалось добавить в контакты")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                contacts_failed_count += 1
                logging.error(f"Contact add error for {target_text if 'target_text' in locals() else pu}: {e}")
                results_log.append(f"❌ {target_text if 'target_text' in locals() else pu} - ошибка добавления контакта: {str(e)[:80]}")

            if progress_chat_id and (i + 1) % 30 == 0:
                await bot.send_message(progress_chat_id, f"📇 Контактов обработано {i+1}/{len(targets_to_process)}, добавлено {contacts_added_count}, ошибки {contacts_failed_count}.")
            await asyncio.sleep(random.randint(2, 5))

        if not contacts_to_invite:
            db.commit()
            db.close()
            await client.disconnect()
            return ("❌ Не удалось ни одного контакта добавить. Проверьте список целей.", None)

        if progress_chat_id:
            await bot.send_message(progress_chat_id, f"✅ Добавлено в контакты {contacts_added_count}. Начинаю приглашения в канал...")

        # Этап 2: приглашение контактов в канал/группу
        for i, (target_user, target_text, pu) in enumerate(contacts_to_invite):
            try:
                await invite_target_to_chat(channel_entity, target_user, target_text)
                if not isinstance(pu, str):
                    with SessionLocal() as db_update:
                        db_user = db_update.query(ParsedUser).get(pu.get("id"))
                        if db_user:
                            db_user.status = 'invited'
                            db_user.invited_at = datetime.now()
                            db_update.commit()
                invited_count += 1
                results_log.append(f"✅ {target_text} - успешно приглашен")
            except UserAlreadyParticipantError:
                if not isinstance(pu, str):
                    with SessionLocal() as db_update:
                        db_user = db_update.query(ParsedUser).get(pu.get("id"))
                        if db_user:
                            db_user.status = 'invited'
                            db_user.invited_at = datetime.now()
                            db_update.commit()
                results_log.append(f"ℹ️ {target_text} - уже участник")
            except UserPrivacyRestrictedError:
                if not isinstance(pu, str):
                    with SessionLocal() as db_update:
                        db_user = db_update.query(ParsedUser).get(pu.get("id"))
                        if db_user:
                            db_user.status = 'privacy_error'
                            db_user.invited_at = datetime.now()
                            db_update.commit()
                privacy_error_count += 1
                results_log.append(f"🔒 {target_text} - приватность запрещает инвайт")
            except PeerFloodError:
                failed_count += 1
                results_log.append(f"⏸ {target_text} - лимит аккаунта")
                account_index += 1
                if account_index < len(accounts):
                    account = accounts[account_index]
                    session_path = ensure_account_session_file(account)
                    await client.disconnect()
                    client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
                    await client.start()
                else:
                    await asyncio.sleep(3600)
                    account_index = 0
            except Exception as e:
                failed_count += 1
                logging.error(f"Invite error for {target_text}: {e}")
                results_log.append(f"❌ {target_text} - ошибка: {str(e)[:80]}")

            if progress_chat_id and (i + 1) % 10 == 0:
                await bot.send_message(progress_chat_id, f"➕ В группу добавлено {invited_count}/{len(contacts_to_invite)}, приватность {privacy_error_count}, ошибки {failed_count}.")
            await asyncio.sleep(random.randint(10, 30))

        # Создать TXT файл с результатами
        media_dir = os.path.join(BASE_DIR, "media")
        if not os.path.exists(media_dir):
            os.makedirs(media_dir)
        
        txt_file = os.path.join(media_dir, f"invite_results_{user_id}_{int(datetime.now().timestamp())}.txt")
        with open(txt_file, 'w', encoding='utf-8') as f:
            f.write(f"Отчет по инвайту\n")
            f.write(f"Канал: {channel_link}\n")
            f.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            f.write(f"Статистика:\n")
            f.write(f"Всего обработано: {len(targets_to_process)}\n")
            f.write(f"Успешно: {invited_count}\n")
            f.write(f"Приватность: {privacy_error_count}\n")
            f.write(f"Ошибок/лимитов: {failed_count}\n")
            f.write(f"Всего целей: {count}\n")
            f.write(f"Всего аккаунтов: {len(accounts)}\n\n")
            f.write("="*80 + "\n\n")
            f.write("Детальный результат:\n\n")
            for log in results_log:
                f.write(log + "\n")
        
        # Инкремент счетчика инвайтера
        user.inviter_calls_month = (user.inviter_calls_month or 0) + 1
        db.commit()
        db.close()
        return (f"✅ Приглашено {invited_count}/{len(parsed_targets)} пользователей.", txt_file)

    except asyncio.CancelledError:
        db.close()
        raise
    except Exception as e:
        db.close()
        return (f"❌ Ошибка инвайта: {str(e)}", None)
    finally:
        await client.disconnect()

# --- [ ПОИСК КАНАЛОВ И СПАМ В КОММЕНТАРИИ ] ---

def normalize_search_chat(chat, target_type: str, min_subs: int, max_subs: int) -> bool:
    """Фильтрует чат из поиска по типу и диапазону подписчиков."""
    if target_type == 'channels' and not getattr(chat, 'broadcast', False):
        return False
    if target_type == 'groups' and not getattr(chat, 'megagroup', False):
        return False
    if target_type not in ('all', 'channels', 'groups'):
        return False

    subs = getattr(chat, 'participants_count', 0) or 0
    if min_subs and subs < min_subs:
        return False
    if max_subs and max_subs > 0 and subs > max_subs:
        return False
    return True

async def search_channels(user_id: int, query: str, target_type: str = 'all', min_subs: int = 0, max_subs: int = 0, limit: int = 50, chat_id: int = None) -> tuple:
    """Ищет каналы по ключевым словам, сохраняет в базу и создает TXT файл с результатами."""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return ("❌ Пользователь не найден.", None)

    accounts = db.query(Account).filter(Account.owner_id == user_id, Account.approved == True).all()
    if not accounts:
        db.close()
        return ("❌ У вас нет подключенных аккаунтов.", None)

    account = accounts[0]
    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        db.close()
        return ("❌ Файл сессии не найден.", None)

    telethon_proxy = None
    if account.proxy:
        proxy_conf = parse_proxy_string(account.proxy)
        telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
        if account.proxy and not telethon_proxy:
            db.close()
            return ("❌ Неверный прокси для выбранного аккаунта.", None)

    client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
    try:
        await client.start()
        search_limit = min(max(limit * 2, 50), 100)
        result = await client(SearchRequest(q=query, limit=search_limit))
        all_chats = [chat for chat in result.chats if getattr(chat, 'username', None) or getattr(chat, 'megagroup', False) or getattr(chat, 'broadcast', False)]
        filtered_chats = []
        for i, chat in enumerate(all_chats):
            if normalize_search_chat(chat, target_type, min_subs, max_subs):
                filtered_chats.append(chat)
            if (i + 1) % 10 == 0:
                await bot.send_message(chat_id, f"🔍 Найдено {len(filtered_chats)} подходящих каналов/групп из {i+1} проверенных...")
        channels = filtered_chats[:limit]
        saved_count = 0
        for channel in channels:
            existing = db.query(FoundChannel).filter(FoundChannel.channel_id == channel.id).first()
            if not existing:
                found_channel = FoundChannel(
                    channel_id=channel.id,
                    username=getattr(channel, 'username', None),
                    title=getattr(channel, 'title', None),
                    description=getattr(channel, 'about', ''),
                    subscribers=getattr(channel, 'participants_count', 0),
                    query=query,
                    owner_id=user_id
                )
                db.add(found_channel)
                saved_count += 1

        db.commit()
        
        # Создать TXT файл с результатами
        media_dir = os.path.join(BASE_DIR, "media")
        if not os.path.exists(media_dir):
            os.makedirs(media_dir)
        
        txt_file = os.path.join(media_dir, f"search_channels_{user_id}_{int(datetime.now().timestamp())}.txt")
        with open(txt_file, 'w', encoding='utf-8') as f:
            f.write(f"Поиск каналов по запросу: {query}\n")
            f.write(f"Тип: {target_type}\n")
            f.write(f"Подписчиков: от {min_subs} до {max_subs if max_subs else '∞'}\n")
            f.write(f"Ограничение результатов: {limit}\n")
            f.write(f"Дата: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Всего найдено: {len(channels)}\n\n")
            f.write("="*80 + "\n\n")
            for i, channel in enumerate(channels, 1):
                title = getattr(channel, 'title', 'N/A')
                username = getattr(channel, 'username', None)
                desc = getattr(channel, 'about', '')
                subs = getattr(channel, 'participants_count', 0)
                f.write(f"{i}. {title}\n")
                if username:
                    f.write(f"   Username: @{username}\n")
                    f.write(f"   Link: https://t.me/{username}\n")
                if subs:
                    f.write(f"   Подписчиков: {subs}\n")
                if desc:
                    f.write(f"   Описание: {desc}\n")
                f.write("\n")
        
        db.close()
        channel_count = len([c for c in channels if getattr(c, 'broadcast', False)])
        group_count = len([c for c in channels if getattr(c, 'megagroup', False) and not getattr(c, 'broadcast', False)])
        total_subs = sum(getattr(c, 'participants_count', 0) or 0 for c in channels)
        return (f"✅ Найдено {len(channels)} каналов/групп (каналов: {channel_count}, групп: {group_count}), общие подписчики: {total_subs}. Сохранено {saved_count} новых.", txt_file)

    except Exception as e:
        db.close()
        return (f"❌ Ошибка поиска: {str(e)}", None)
    finally:
        await client.disconnect()

async def setup_comment_spam(user_id: int, channel_id: int, text: str) -> str:
    """Настраивает спам в комментарии для канала."""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return "❌ Пользователь не найден."

    channel = db.query(FoundChannel).filter(FoundChannel.channel_id == channel_id).first()
    if not channel:
        db.close()
        return "❌ Канал не найден в ваших найденных каналах."

    existing = db.query(CommentSpam).filter(CommentSpam.channel_id == channel_id, CommentSpam.owner_id == user_id).first()
    if existing:
        existing.text = text
        existing.active = True
    else:
        comment_spam = CommentSpam(
            channel_id=channel_id,
            text=text,
            active=True,
            owner_id=user_id
        )
        db.add(comment_spam)

    db.commit()
    db.close()
    return "✅ Спам в комментарии настроен."

async def is_channel_owned_by_account(client: TelegramClient, channel_entity) -> bool:
    try:
        if getattr(channel_entity, 'creator', False):
            return True
        if getattr(channel_entity, 'admin_rights', None):
            return True
        full = await client(functions.channels.GetFullChannelRequest(channel=channel_entity))
        full_chat = getattr(full, 'full_chat', None)
        if full_chat and getattr(full_chat, 'creator', False):
            return True
    except Exception:
        pass
    return False

async def ensure_db_channel(db, entity, user_id: int, query: str = "neurocomment") -> FoundChannel:
    existing = db.query(FoundChannel).filter(FoundChannel.channel_id == entity.id).first()
    if existing:
        return existing
    found_channel = FoundChannel(
        channel_id=entity.id,
        username=getattr(entity, 'username', None),
        title=getattr(entity, 'title', None),
        description=getattr(entity, 'about', ''),
        subscribers=getattr(entity, 'participants_count', 0),
        query=query,
        owner_id=user_id
    )
    db.add(found_channel)
    db.commit()
    return found_channel

async def update_user_channels_bio(user_id: int, channel_mentions: list[str]) -> None:
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return
    existing = [x.strip() for x in (user.channels_bio or "").split(",") if x.strip()]
    for item in channel_mentions:
        if item not in existing:
            existing.append(item)
    user.channels_bio = ", ".join(existing)
    db.commit()
    db.close()

async def setup_neuro_comment(user_id: int, channels: list[str], prompt: str, interval_sec: int, account_id: int) -> str:
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        db.close()
        return "❌ Пользователь не найден."

    account = db.query(Account).filter(Account.id == account_id, Account.owner_id == user_id, Account.approved == True).first()
    if not account:
        db.close()
        return "❌ Акаунт не знайдено або не затверджено."

    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        db.close()
        return "❌ Файл сессії не знайдено."

    telethon_proxy = None
    if account.proxy:
        proxy_conf = parse_proxy_string(account.proxy)
        telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
        if account.proxy and not telethon_proxy:
            db.close()
            return "❌ Неправильний проксі для обраного акаунта."

    client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
    created = 0
    updated = 0
    added_bio = []
    try:
        await client.start()
        for target in channels:
            try:
                entity = await resolve_chat_entity(client, target)
            except Exception:
                continue
            if not entity:
                continue
            found_channel = await ensure_db_channel(db, entity, user_id)
            comment_spam = db.query(CommentSpam).filter(
                CommentSpam.channel_id == found_channel.channel_id,
                CommentSpam.owner_id == user_id,
                CommentSpam.account_id == account.id
            ).first()
            if not comment_spam:
                comment_spam = CommentSpam(
                    channel_id=found_channel.channel_id,
                    text=prompt,
                    interval_sec=interval_sec,
                    last_commented_post_id=None,
                    last_run_at=None,
                    active=True,
                    owner_id=user_id,
                    account_id=account.id
                )
                db.add(comment_spam)
                created += 1
            else:
                comment_spam.text = prompt
                comment_spam.interval_sec = interval_sec
                comment_spam.active = True
                updated += 1
            db.commit()

            if await is_channel_owned_by_account(client, entity):
                username = getattr(entity, 'username', None)
                if username:
                    mention = f"@{username}"
                    added_bio.append(mention)
        if added_bio:
            await update_user_channels_bio(user_id, added_bio)
    except Exception as e:
        logging.error(f"Failed setup neuro comment: {e}")
        return f"❌ Ошибка настройки нейрокомментинга: {str(e)}"
    finally:
        await client.disconnect()
        db.close()

    summary = []
    if created:
        summary.append(f"создано {created}")
    if updated:
        summary.append(f"обновлено {updated}")
    if not summary:
        summary.append("ничего не добавлено")
    return f"✅ Нейрокомментинг настроен: {', '.join(summary)}."

async def comment_on_new_posts():
    """Периодическая задача для комментирования новых постов в настроенных каналах."""
    while True:
        db = SessionLocal()
        comment_spams = db.query(CommentSpam).filter(CommentSpam.active == True).all()
        for cs in comment_spams:
            if cs.interval_sec and cs.last_run_at:
                if datetime.now() - cs.last_run_at < timedelta(seconds=cs.interval_sec):
                    continue
            user = db.query(User).filter(User.user_id == cs.owner_id).first()
            if not user:
                continue
            account = None
            if cs.account_id:
                account = db.query(Account).filter(Account.id == cs.account_id, Account.owner_id == cs.owner_id, Account.approved == True).first()
            if not account:
                account = db.query(Account).filter(Account.owner_id == cs.owner_id, Account.approved == True).first()
            if not account:
                continue
            session_path = ensure_account_session_file(account)
            if not os.path.exists(session_path):
                continue
            telethon_proxy = None
            if account.proxy:
                proxy_conf = parse_proxy_string(account.proxy)
                telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
                if account.proxy and not telethon_proxy:
                    logging.warning(f"[NEURO] Invalid proxy for account {account.id}: {account.proxy}")
                    continue

            client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
            try:
                await client.start()
                entity = None
                try:
                    entity = await client.get_entity(cs.channel_id)
                except Exception:
                    try:
                        entity = await resolve_chat_entity(client, str(cs.channel_id))
                    except Exception:
                        entity = None
                if not entity or (not getattr(entity, 'broadcast', False) and not getattr(entity, 'megagroup', False)):
                    continue

                messages = await client.get_messages(entity, limit=20)
                if not messages:
                    cs.last_run_at = datetime.now()
                    db.commit()
                    continue

                messages = [m for m in messages if getattr(m, 'id', None) is not None and not getattr(m, 'service', False) and getattr(m, 'message', None)]
                if not messages:
                    cs.last_run_at = datetime.now()
                    db.commit()
                    continue

                messages.sort(key=lambda m: m.id)
                if cs.last_commented_post_id is None:
                    cs.last_commented_post_id = messages[-1].id
                    cs.last_run_at = datetime.now()
                    db.commit()
                    continue

                new_messages = [m for m in messages if m.id > (cs.last_commented_post_id or 0)]
                if not new_messages:
                    cs.last_run_at = datetime.now()
                    db.commit()
                    continue

                for msg in new_messages:
                    if not getattr(msg, 'message', None) or getattr(msg, 'service', False):
                        continue
                    try:
                        await client.send_message(entity, cs.text, reply_to=msg.id)
                        cs.last_commented_post_id = msg.id
                        cs.last_run_at = datetime.now()
                        db.commit()
                        await asyncio.sleep(random.randint(10, 30))
                    except Exception as e:
                        logging.error(f"Comment spam send error for channel {cs.channel_id}, post {msg.id}: {e}")

            except Exception as e:
                logging.error(f"Comment spam error for channel {cs.channel_id}: {e}")
            finally:
                await client.disconnect()

        db.close()
        await asyncio.sleep(30)

async def run_auto_reply_loop():
    logging.info("Auto-reply loop started")
    auto_reply_logger.info("Auto-reply loop started")
    while True:
        db = SessionLocal()
        accounts = db.query(Account).filter(Account.auto_reply_enabled == True, Account.auto_reply_text != None).all()
        for acc in accounts:
            if not acc.auto_reply_text:
                continue
            session_path = ensure_account_session_file(acc)
            if not os.path.exists(session_path):
                logging.warning(f"Auto-reply skipped for account {acc.id}: session file missing")
                auto_reply_logger.warning(f"Auto-reply skipped for account {acc.id}: session file missing")
                continue
            telethon_proxy = None
            if acc.proxy:
                proxy_conf = parse_proxy_string(acc.proxy)
                telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
                if acc.proxy and not telethon_proxy:
                    logging.warning(f"Auto-reply skipped for account {acc.id}: invalid proxy {acc.proxy}")
                    auto_reply_logger.warning(f"Auto-reply skipped for account {acc.id}: invalid proxy {acc.proxy}")
                    continue

            client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
            sent_count = 0
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    logging.warning(f"Auto-reply skipped for account {acc.id}: unauthorized session")
                    auto_reply_logger.warning(f"Auto-reply skipped for account {acc.id}: unauthorized session")
                    await client.disconnect()
                    continue

                dialogs = await client.get_dialogs(limit=500)
                for dialog in dialogs:
                    entity = getattr(dialog, 'entity', None)
                    if not entity:
                        continue
                    if getattr(entity, 'bot', False):
                        continue
                    if not getattr(dialog, 'is_user', False):
                        continue

                    user_id = getattr(entity, 'id', None)
                    if not user_id:
                        continue
                    unread_count = getattr(dialog, 'unread_count', 0) or 0
                    if unread_count <= 0:
                        continue

                    messages = await client.get_messages(entity, limit=50)
                    if not messages:
                        continue

                    for msg in reversed(messages):
                        if getattr(msg, 'out', False):
                            continue
                        msg_id = getattr(msg, 'id', 0)
                        if not msg_id:
                            continue
                        existing_history = db.query(AutoReplyHistory).filter(
                            AutoReplyHistory.account_id == acc.id,
                            AutoReplyHistory.user_id == user_id,
                            AutoReplyHistory.message_id == msg_id
                        ).first()
                        if existing_history:
                            continue
                        try:
                            await client.send_message(entity, acc.auto_reply_text)
                            try:
                                await client.send_read_acknowledge(entity)
                            except Exception:
                                pass
                            history = AutoReplyHistory(
                                account_id=acc.id,
                                user_id=user_id,
                                message_id=msg_id,
                                replied_at=datetime.now()
                            )
                            db.add(history)
                            db.commit()
                            sent_count += 1
                            auto_reply_logger.info(f"account={acc.id} user={user_id} message={msg_id} replied")
                        except Exception as e:
                            logging.error(f"Auto-reply send error for account {acc.id}, user {user_id}, message={msg_id}: {e}")
                            auto_reply_logger.error(f"Send error account={acc.id} user={user_id} message={msg_id} error={e}")
                            try:
                                db.rollback()
                            except Exception:
                                pass

                if sent_count > 0:
                    auto_reply_logger.info(f"account={acc.id} auto-replies sent={sent_count}")
            except Exception as e:
                logging.error(f"Auto-reply error for account {acc.id}: {e}")
                auto_reply_logger.error(f"Auto-reply error for account {acc.id}: {e}")
            finally:
                try:
                    await client.disconnect()
                except Exception:
                    pass
        db.close()
        await asyncio.sleep(5)

@dp.message(lambda m: ui_match("cancel", m.text))
async def cancel_action(m: types.Message, state: FSMContext):
    await state.clear()
    if m.from_user.id in active_clients:
        await active_clients[m.from_user.id].disconnect()
        del active_clients[m.from_user.id]
        
    reply_kb = get_admin_kb() if m.from_user.id == ADMIN_ID else get_user_kb(get_user_lang(m.from_user.id))
    await m.answer("🛑 <b>Отменено. Вы вернулись в главное меню.</b>", reply_markup=reply_kb, parse_mode="HTML")

@dp.message(F.text == "🏠 Главное меню")
async def admin_main_menu(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    current_state = await state.get_state()
    if current_state is not None:
        await state.clear()
    await m.answer("🏠 <b>Вы в главном меню.</b>", reply_markup=get_admin_kb(), parse_mode="HTML")

@dp.message(F.text == "🛒 Управление магазином")
async def admin_shop_menu(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_product"))
    kb.row(types.InlineKeyboardButton(text="📋 Список товаров", callback_data="admin_list_products"))
    kb.row(types.InlineKeyboardButton(text="✏️ Редактировать товар", callback_data="admin_edit_product"))
    kb.row(types.InlineKeyboardButton(text="🗑️ Удалить товар", callback_data="admin_delete_product"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await m.answer("🛒 <b>Управление магазином</b>\n\nВыберите действие:", reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.message(F.text == "🤝 Партнёры")
async def admin_partners_menu(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    await m.answer(
        "🤝 <b>Партнёрская программа</b>\n\nСоздавайте партнёров, отслеживайте переходы и продажи по реферальным ссылкам.",
        reply_markup=get_admin_partners_kb(),
        parse_mode="HTML"
    )

def get_admin_partners_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="➕ Добавить партнёра", callback_data="admin_partner_create"))
    kb.row(types.InlineKeyboardButton(text="📋 Список партнёров", callback_data="admin_partner_list"))
    kb.row(types.InlineKeyboardButton(text="📈 Статистика партнёров", callback_data="admin_partner_list"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    return kb.as_markup()

def get_partner_view_kb(partner_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"admin_partner_action_edit_{partner_id}"))
    kb.row(types.InlineKeyboardButton(text="🗑️ Удалить", callback_data=f"admin_partner_action_delete_{partner_id}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_partner_list"))
    return kb.as_markup()

async def get_partner_stats_text(partner: Partner, db, bot) -> str:
    clicks = db.query(PartnerClick).filter(PartnerClick.partner_id == partner.id).count()
    referred_users = db.query(User).filter(User.partner_id == partner.id).count()
    total_sales = db.query(PartnerSale).filter(PartnerSale.partner_id == partner.id).count()
    total_revenue = db.query(PartnerSale).filter(PartnerSale.partner_id == partner.id).with_entities(func.coalesce(func.sum(PartnerSale.amount), 0.0)).scalar() or 0.0
    total_commission = db.query(PartnerSale).filter(PartnerSale.partner_id == partner.id).with_entities(func.coalesce(func.sum(PartnerSale.commission), 0.0)).scalar() or 0.0
    recent_sales = db.query(PartnerSale).filter(PartnerSale.partner_id == partner.id).order_by(PartnerSale.created_at.desc()).limit(5).all()
    bot_username = (await bot.get_me()).username or "bot"
    partner_link = f"https://t.me/{bot_username}?start=par_{partner.partner_code}"
    text = (
        f"🤝 <b>{partner.name}</b>\n"
        f"Канал: {partner.channel or '—'}\n"
        f"Профиль: {partner.profile or '—'}\n"
        f"Код партнёра: <code>par_{partner.partner_code}</code>\n"
        f"Ссылка: <code>{partner_link}</code>\n"
        f"Статус: {'Активен' if partner.active else 'Отключен'}\n\n"
        f"📌 <b>Статистика</b>\n"
        f"Переходов: {clicks}\n"
        f"Регистраций: {referred_users}\n"
        f"Продаж: {total_sales}\n"
        f"Общая выручка: ${total_revenue:.2f}\n"
        f"Комиссия партнёра: ${total_commission:.2f}\n"
        f"Комиссия: {partner.commission_percent:.0f}%\n"
    )
    if recent_sales:
        text += "\n<b>Последние покупки:</b>\n"
        for sale in recent_sales:
            text += f"• {sale.user_id} — {sale.plan_key} — ${sale.amount:.2f} — {sale.created_at.strftime('%Y-%m-%d')}\n"
    return text

@dp.callback_query(F.data == "admin_partner_create")
async def admin_partner_create_start(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    await c.message.edit_text("📝 Введите имя партнёра:", parse_mode="HTML")
    await state.set_state(AdminStates.partner_name)

@dp.message(AdminStates.partner_name)
async def admin_partner_name(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await state.update_data(partner_name=m.text.strip())
    await m.answer("🔗 Введите канал партнёра или ссылку:", parse_mode="HTML")
    await state.set_state(AdminStates.partner_channel)

@dp.message(AdminStates.partner_channel)
async def admin_partner_channel(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await state.update_data(partner_channel=m.text.strip())
    await m.answer("📄 Введите профиль или описание партнёра:", parse_mode="HTML")
    await state.set_state(AdminStates.partner_profile)

@dp.message(AdminStates.partner_profile)
async def admin_partner_profile(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    name = data.get("partner_name", "Без имени")
    channel = data.get("partner_channel", "")
    profile = m.text.strip()
    partner_code = None
    db = SessionLocal()
    for _ in range(5):
        candidate = str(uuid.uuid4())[:8]
        existing = db.query(Partner).filter(Partner.partner_code == candidate).first()
        if not existing:
            partner_code = candidate
            break
    if not partner_code:
        db.close()
        await m.answer("❌ Не удалось создать код партнёра. Попробуйте ещё раз.", parse_mode="HTML")
        await state.clear()
        return
    partner = Partner(
        name=name,
        channel=channel,
        profile=profile,
        partner_code=partner_code,
        commission_percent=10.0,
        clicks=0,
        active=True
    )
    db.add(partner)
    db.commit()
    db.refresh(partner)
    db.close()

    await m.answer(
        f"✅ Партнёр создан!\n\nИмя: <b>{name}</b>\nКанал: {channel}\nПрофиль: {profile}\n\nРефссылка: <code>/start par_{partner_code}</code>",
        parse_mode="HTML"
    )
    await state.clear()

@dp.callback_query(F.data == "admin_partner_list")
async def admin_partner_list(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    partners = db.query(Partner).order_by(Partner.created_at.desc()).all()
    if not partners:
        db.close()
        return await c.message.edit_text("📋 Партнёров пока нет.", reply_markup=get_admin_partners_kb(), parse_mode="HTML")
    kb = InlineKeyboardBuilder()
    for partner in partners:
        kb.row(types.InlineKeyboardButton(text=f"{partner.name} ({partner.partner_code})", callback_data=f"admin_partner_action_view_{partner.id}"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text(
        "📋 <b>Список партнёров</b>\nВыберите партнёра для просмотра, редактирования или удаления.",
        reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    db.close()

@dp.callback_query(F.data.startswith("admin_partner_action_"))
async def admin_partner_action(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    parts = c.data.split("_")
    if len(parts) < 5:
        return
    action = parts[3]
    partner_id = int(parts[4])
    db = SessionLocal()
    partner = db.query(Partner).filter(Partner.id == partner_id).first()
    if not partner:
        db.close()
        return await c.answer("❌ Партнёр не найден.", show_alert=True)

    if action == "view":
        await c.message.edit_text(get_partner_stats_text(partner, db, c.bot), reply_markup=get_partner_view_kb(partner.id), parse_mode="HTML")
    elif action == "edit":
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text="✏️ Название", callback_data=f"admin_partner_edit_field_{partner.id}_name"))
        kb.row(types.InlineKeyboardButton(text="✏️ Канал", callback_data=f"admin_partner_edit_field_{partner.id}_channel"))
        kb.row(types.InlineKeyboardButton(text="✏️ Профиль", callback_data=f"admin_partner_edit_field_{partner.id}_profile"))
        kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"admin_partner_action_view_{partner.id}"))
        await c.message.edit_text("Выберите поле для редактирования:", reply_markup=kb.as_markup(), parse_mode="HTML")
    elif action == "delete":
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text="🗑️ Удалить партнёра", callback_data=f"admin_partner_delete_confirm_{partner.id}"))
        kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"admin_partner_action_view_{partner.id}"))
        await c.message.edit_text(f"❗ Вы уверены, что хотите удалить партнёра <b>{partner.name}</b>?", reply_markup=kb.as_markup(), parse_mode="HTML")
    db.close()

@dp.callback_query(F.data.startswith("admin_partner_delete_confirm_"))
async def admin_partner_delete_confirm(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    partner_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    partner = db.query(Partner).filter(Partner.id == partner_id).first()
    if not partner:
        db.close()
        return await c.answer("❌ Партнёр не найден.", show_alert=True)
    db.delete(partner)
    db.commit()
    db.close()
    await c.message.edit_text("✅ Партнёр удалён.", reply_markup=get_admin_partners_kb(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("admin_partner_edit_field_"))
async def admin_partner_edit_field(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    parts = c.data.split("_")
    if len(parts) < 6:
        return
    partner_id = int(parts[4])
    field = parts[5]
    await state.update_data(partner_edit_id=partner_id, partner_edit_field=field)
    await c.message.edit_text(f"Введите новое значение для поля <b>{field}</b>:", parse_mode="HTML")
    await state.set_state(AdminStates.partner_edit_value)

@dp.message(AdminStates.partner_edit_value)
async def admin_partner_edit_value(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    partner_id = data.get("partner_edit_id")
    field = data.get("partner_edit_field")
    if not partner_id or not field:
        await m.answer("❌ Ошибка состояния. Повторите.", parse_mode="HTML")
        await state.clear()
        return
    db = SessionLocal()
    partner = db.query(Partner).filter(Partner.id == partner_id).first()
    if not partner:
        db.close()
        await m.answer("❌ Партнёр не найден.", parse_mode="HTML")
        await state.clear()
        return
    value = m.text.strip()
    if field == "name":
        partner.name = value
    elif field == "channel":
        partner.channel = value
    elif field == "profile":
        partner.profile = value
    else:
        db.close()
        await m.answer("❌ Неизвестное поле.", parse_mode="HTML")
        await state.clear()
        return
    db.commit()
    db.close()
    await m.answer("✅ Данные партнёра обновлены.", reply_markup=get_admin_partners_kb(), parse_mode="HTML")
    await state.clear()

@dp.callback_query(F.data == "admin_back_main")
async def admin_back_main(c: types.CallbackQuery):
    await c.message.edit_text("🏠 <b>Вы в главном меню.</b>", reply_markup=get_admin_kb(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_add_product")
async def admin_add_product_start(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    await c.message.edit_text("📝 Введите название товара:", parse_mode="HTML")
    await state.set_state(UserStates.admin_add_product_name)

@dp.message(UserStates.admin_add_product_name)
async def admin_add_product_name(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await state.update_data(product_name=m.text)
    await m.answer("📝 Введите описание товара:", parse_mode="HTML")
    await state.set_state(UserStates.admin_add_product_desc)

@dp.message(UserStates.admin_add_product_desc)
async def admin_add_product_desc(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await state.update_data(product_desc=m.text)
    await m.answer("💵 Введите цену товара (USD):", parse_mode="HTML")
    await state.set_state(UserStates.admin_add_product_price)

@dp.message(UserStates.admin_add_product_price)
async def admin_add_product_price(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        price = float(m.text)
    except ValueError:
        return await m.answer("❌ Введите число.", parse_mode="HTML")
    await state.update_data(product_price=price)
    await m.answer("📋 Введите дополнительные данные (JSON, например {\"phone\": \"+123\", \"desc_ru\": \"...\"}):", parse_mode="HTML")
    await state.set_state(UserStates.admin_add_product_data)

@dp.message(UserStates.admin_add_product_data)
async def admin_add_product_data(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    db = SessionLocal()
    product = Product(
        name=data["product_name"],
        description=data["product_desc"],
        price=data["product_price"],
        data=m.text,
        product_type="account"
    )
    db.add(product)
    db.commit()
    db.close()
    await state.clear()
    await m.answer("✅ Товар добавлен!", reply_markup=get_admin_kb(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_list_products")
async def admin_list_products(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    products = db.query(Product).all()
    db.close()
    text = "📋 <b>Список товаров:</b>\n\n"
    for prod in products:
        status = "✅ Доступен" if prod.available else "❌ Продан"
        text += f"ID: {prod.id} | {prod.name} | {prod.price} USD | {status}\n"
    if not products:
        text += "Товары отсутствуют."
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_edit_product")
async def admin_edit_product_start(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    products = db.query(Product).all()
    db.close()
    kb = InlineKeyboardBuilder()
    for prod in products:
        kb.row(types.InlineKeyboardButton(text=f"{prod.id}: {prod.name}", callback_data=f"admin_edit_prod_{prod.id}"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text("✏️ Выберите товар для редактирования:", reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(UserStates.admin_edit_product_select)

@dp.callback_query(UserStates.admin_edit_product_select, F.data.startswith("admin_edit_prod_"))
async def admin_edit_product_select(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    prod_id = int(c.data.split("_")[3])
    await state.update_data(edit_prod_id=prod_id)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="Название", callback_data="edit_field_name"))
    kb.row(types.InlineKeyboardButton(text="Описание", callback_data="edit_field_desc"))
    kb.row(types.InlineKeyboardButton(text="Цена", callback_data="edit_field_price"))
    kb.row(types.InlineKeyboardButton(text="Данные", callback_data="edit_field_data"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text("✏️ Выберите поле для редактирования:", reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(UserStates.admin_edit_product_field)

@dp.callback_query(UserStates.admin_edit_product_field, F.data.startswith("edit_field_"))
async def admin_edit_product_field(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    field = c.data.split("_")[2]
    await state.update_data(edit_field=field)
    await c.message.edit_text(f"✏️ Введите новое значение для {field}:", parse_mode="HTML")
    await state.set_state(UserStates.admin_edit_product_value)

@dp.message(UserStates.admin_edit_product_value)
async def admin_edit_product_value(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    prod_id = data["edit_prod_id"]
    field = data["edit_field"]
    value = m.text
    db = SessionLocal()
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if prod:
        if field == "price":
            try:
                value = float(value)
            except:
                db.close()
                return await m.answer("❌ Цена должна быть числом.", parse_mode="HTML")
        setattr(prod, field if field != "desc" else "description", value)
        db.commit()
    db.close()
    await state.clear()
    await m.answer("✅ Товар обновлен!", reply_markup=get_admin_kb(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_delete_product")
async def admin_delete_product_start(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    products = db.query(Product).all()
    db.close()
    kb = InlineKeyboardBuilder()
    for prod in products:
        kb.row(types.InlineKeyboardButton(text=f"{prod.id}: {prod.name}", callback_data=f"admin_del_prod_{prod.id}"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text("🗑️ Выберите товар для удаления:", reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(UserStates.admin_delete_product_select)

@dp.callback_query(UserStates.admin_delete_product_select, F.data.startswith("admin_del_prod_"))
async def admin_delete_product_confirm(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    prod_id = int(c.data.split("_")[3])
    db = SessionLocal()
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if prod:
        db.delete(prod)
        db.commit()
    db.close()
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="admin_back_main"))
    await c.message.edit_text("✅ Товар удален!", reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.message(Command("start"))
async def cmd_start(m: types.Message, state: FSMContext):
    await state.clear()

    # --- Проверка подписки на канал ---
    REQUIRED_CHANNEL = "@OnyxSender"
    try:
        member = await m.bot.get_chat_member(REQUIRED_CHANNEL, m.from_user.id)
        if member.status not in ("member", "administrator", "creator"):
            raise Exception("Not subscribed")
    except Exception:
        kb = InlineKeyboardBuilder()
        kb.row(
            types.InlineKeyboardButton(text="🔗 Перейти к каналу", url="https://t.me/OnyxSender"),
            types.InlineKeyboardButton(text="🔄 Проверить подписку", callback_data="check_subscribe")
        )
        await m.answer(
            "❗ Для использования бота требуется подписка на канал @OnyxSender.\n\n1. Подпишитесь на канал.\n2. Нажмите 'Проверить подписку'.",
            reply_markup=kb.as_markup()
        )
        return

    # ...existing code...

    # 🔗 ОБРАБОТКА РЕФЕРАЛЬНОЙ ССЫЛКИ
    referred_by = None
    partner_referral_id = None
    if m.text and m.text.startswith("/start "):
        ref_code = m.text.split("/start ", 1)[1].strip()
        if ref_code.startswith("ref_"):
            ref_code = ref_code[4:]
            db_temp = SessionLocal()
            referrer = db_temp.query(User).filter(User.referral_code == ref_code).first()
            if referrer:
                referred_by = referrer.user_id
            db_temp.close()
        elif ref_code.startswith("par_"):
            partner_code = ref_code[4:]
            db_temp = SessionLocal()
            partner = db_temp.query(Partner).filter(Partner.partner_code == partner_code, Partner.active == True).first()
            if partner:
                partner_referral_id = partner.id
                partner.clicks = (partner.clicks or 0) + 1
                db_temp.add(PartnerClick(partner_id=partner.id, user_id=m.from_user.id))
                db_temp.commit()
            db_temp.close()

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    if not user:
        import uuid
        user = User(
            user_id=m.from_user.id,
            username=m.from_user.username,
            referral_code=str(uuid.uuid4())[:8],
            balance=0.0,
            referred_by=referred_by,
            partner_id=partner_referral_id,
            language="ru"
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        # Логируем реферала если есть
        if referred_by:
            referral = Referral(referrer_id=referred_by, referee_id=user.user_id)
            db.add(referral)
            db.commit()
            logging.info(f"[REF] Новый реферал: {user.user_id} приглашен {referred_by}")
        if partner_referral_id:
            referral = Referral(partner_id=partner_referral_id, referee_id=user.user_id)
            db.add(referral)
            db.commit()
            logging.info(f"[REF] Новый партнёрский реферал: {user.user_id} приглашен партнёром {partner_referral_id}")

    if user:
        user.username = m.from_user.username
        if partner_referral_id and not user.partner_id:
            user.partner_id = partner_referral_id
        db.commit()

    if user.is_banned:
        db.close()
        return await m.answer("⛔ Ваш доступ заблокирован. Обратитесь к администратору.", parse_mode="HTML")

    add_log(m.from_user.id, "Вход в систему (start)")

    db.close()

    if m.from_user.id == ADMIN_ID:
        await m.answer(
            "⚡ <b>ONYX SENDER | CONTROL PANEL</b>\n"
            "Система опознала владельца. Все функции разблокированы.",
            reply_markup=get_admin_kb(), parse_mode="HTML"
        )
    else:
        if not user.language:
            kb = InlineKeyboardBuilder()
            kb.row(
                types.InlineKeyboardButton(text="🇺🇦 Українська", callback_data="set_lang_uk"),
                types.InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang_en"),
                types.InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang_ru"),
            )
            await m.answer(UI_TEXTS["ru"]["choose_lang"], reply_markup=kb.as_markup())
            return
        lang = user.language if user.language in ("ru", "uk", "en") else "ru"
        welcome = format_panel(
            "Welcome to Onyx Sender" if lang == "en" else ("Ласкаво просимо до Onyx Sender" if lang == "uk" else "Добро пожаловать в Onyx Sender"),
            [
                "Launch Telegram campaigns and track activity in real time." if lang == "en" else ("Запускайте розсилки по чатах Telegram і відстежуйте активність у реальному часі." if lang == "uk" else "Запускайте рассылки по чатам Telegram и отслеживайте активность в реальном времени."),
                "",
                "🔹 <b>Campaign builder and saved campaigns</b>" if lang == "en" else ("🔹 <b>Конструктор розсилок і збережені кампанії</b>" if lang == "uk" else "🔹 <b>Новая рассылка и кампании</b>"),
                "🔹 <b>Manage connected accounts</b>" if lang == "en" else ("🔹 <b>Керування підключеними акаунтами</b>" if lang == "uk" else "🔹 <b>Управление подключенными аккаунтами</b>"),
                "🔹 <b>Profile, balance and referral link</b>" if lang == "en" else ("🔹 <b>Профіль, баланс і реферальне посилання</b>" if lang == "uk" else "🔹 <b>Профиль, баланс и реферальная ссылка</b>"),
            ],
            "📌 <i>Start from \"My accounts\" and add your first account.</i>" if lang == "en" else ("📌 <i>Почніть з розділу \"Мої акаунти\" та додайте перший акаунт.</i>" if lang == "uk" else "📌 <i>Начните с раздела \"Мои аккаунты\" и добавьте первый аккаунт.</i>")
        )
        await m.answer(welcome, reply_markup=get_user_kb(lang), parse_mode="HTML")
    db.close()

@dp.callback_query(F.data.startswith("set_lang_"))
async def set_language_callback(c: types.CallbackQuery):
    lang = c.data.split("_")[-1]
    if lang not in ("ru", "uk", "en"):
        return await c.answer("Invalid language", show_alert=True)
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == c.from_user.id).first()
    if u:
        u.language = lang
        db.commit()
    db.close()
    await c.answer("✅")
    await c.message.answer("Language saved." if lang == "en" else ("Мову збережено." if lang == "uk" else "Язык сохранен."), reply_markup=get_user_kb(lang))

@dp.callback_query(F.data == "check_subscribe")
async def check_subscribe_callback(c: types.CallbackQuery):
    REQUIRED_CHANNEL = "@OnyxSender"
    try:
        member = await c.bot.get_chat_member(REQUIRED_CHANNEL, c.from_user.id)
        if member.status in ("member", "administrator", "creator"):
            db = SessionLocal()
            user = db.query(User).filter(User.user_id == c.from_user.id).first()
            if not user:
                import uuid
                user = User(
                    user_id=c.from_user.id,
                    username=c.from_user.username,
                    referral_code=str(uuid.uuid4())[:8],
                    balance=0.0,
                    language="ru"
                )
                db.add(user)
                db.commit()
                db.refresh(user)
            if user:
                user.username = c.from_user.username
                db.commit()
            if user.is_banned:
                db.close()
                return await c.answer("⛔ Ваш доступ заблокирован.", show_alert=True)
            lang = user.language if user.language in ("ru", "uk", "en") else "ru"
            welcome = format_panel(
                "Welcome to Onyx Sender" if lang == "en" else ("Ласкаво просимо до Onyx Sender" if lang == "uk" else "Добро пожаловать в Onyx Sender"),
                [
                    "Launch Telegram campaigns and track activity in real time." if lang == "en" else ("Запускайте розсилки по чатах Telegram і відстежуйте активність у реальному часі." if lang == "uk" else "Запускавайте рассылки по чатам Telegram и отслеживайте активность в реальном времени."),
                    "",
                    "🔹 <b>Campaign builder and saved campaigns</b>" if lang == "en" else ("🔹 <b>Конструктор розсилок і збережені кампанії</b>" if lang == "uk" else "🔹 <b>Новая рассылка и кампании</b>"),
                    "🔹 <b>Manage connected accounts</b>" if lang == "en" else ("🔹 <b>Керування підключеними акаунтами</b>" if lang == "uk" else "🔹 <b>Управление подключенными аккаунтами</b>"),
                    "🔹 <b>Profile, balance and referral link</b>" if lang == "en" else ("🔹 <b>Профіль, баланс і реферальне посилання</b>" if lang == "uk" else "🔹 <b>Профиль, баланс и реферальная ссылка</b>"),
                ],
                "📌 <i>Start from \"My accounts\" and add your first account.</i>" if lang == "en" else ("📌 <i>Почніть з розділу \"Мої акаунти\" та додайте перший акаунт.</i>" if lang == "uk" else "📌 <i>Начните с раздела \"Мои аккаунты\" и добавьте первый аккаунт.</i>")
            )
            await c.message.answer(welcome, reply_markup=get_user_kb(lang), parse_mode="HTML")
            db.close()
            await c.answer("✅ Подписка на канал подтверждена! Добро пожаловать." if lang == "ru" else ("✅ Підписка на канал підтверджена! Ласкаво просимо." if lang == "uk" else "✅ Channel subscription confirmed! Welcome."), show_alert=True)
            return
    except Exception:
        pass
    lang = get_user_lang(c.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🔗 Перейти к каналу", url="https://t.me/OnyxSender"))
    kb.row(types.InlineKeyboardButton(text="🔄 Проверить подписку", callback_data="check_subscribe"))
    await c.answer("❗ Для использования бота требуется подписка на канал @OnyxSender.", show_alert=True)
    await c.message.answer(
        "❗ Для использования бота требуется подписка на канал @OnyxSender.\n\n1. Подпишитесь на канал.\n2. Нажмите 'Проверить подписку'.",
        reply_markup=kb.as_markup()
    )

@dp.callback_query(F.data == "subscription_menu")
async def subscription_menu_callback(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        return await c.answer("Пользователь не найден.", show_alert=True)
    lang = get_user_lang(c.from_user.id)
    text = get_subscription_menu_text(lang, user)
    kb = get_subscription_menu_kb(lang, user)
    await c.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    db.close()

@dp.callback_query(F.data == "subscription_back")
async def subscription_back_callback(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    db.close()
    await c.message.edit_text(
        "🌟 <b>Главное меню</b>" if lang == "ru" else ("🌟 <b>Головне меню</b>" if lang == "uk" else "🌟 <b>Main Menu</b>"),
        reply_markup=get_user_kb(lang),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "main_menu_inline")
async def main_menu_inline_callback(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    lang = get_user_lang(c.from_user.id)
    await c.message.edit_text(
        "🌟 <b>Главное меню</b>" if lang == "ru" else ("🌟 <b>Головне меню</b>" if lang == "uk" else "🌟 <b>Main Menu</b>"),
        reply_markup=get_user_kb(lang),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("show_plan_"))
async def show_subscription_plan_callback(c: types.CallbackQuery):
    plan_key = c.data.split("_", 2)[2]
    lang = get_user_lang(c.from_user.id)
    plan = get_plan_details(plan_key)
    if not plan:
        return await c.answer("❌ Unknown plan." if lang == "en" else ("❌ Невідомий тариф." if lang == "uk" else "❌ Неизвестный тариф."), show_alert=True)
    await c.answer()
    text = format_subscription_plan_card(plan_key, lang)
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    db.close()
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="💳 Купить за баланс" if lang == "ru" else ("💳 Купити за баланс" if lang == "uk" else "💳 Buy with balance"), callback_data=f"buy_plan_{plan_key}"))
    kb.row(types.InlineKeyboardButton(text="⬅️ Назад" if lang == "ru" else ("⬅️ Назад" if lang == "uk" else "⬅️ Back"), callback_data="back_to_plans"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")


@dp.callback_query(F.data == "back_to_plans")
async def back_to_plans_callback(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    db.close()
    if not user:
        return await c.answer("❌ User not found." if lang == "en" else ("❌ Користувача не знайдено." if lang == "uk" else "❌ Пользователь не найден."), show_alert=True)
    await c.message.edit_text(get_subscription_menu_text(lang, user), reply_markup=get_subscription_menu_kb(lang, user), parse_mode="HTML")


@dp.callback_query(F.data.startswith("buy_plan_"))
async def buy_subscription_plan_callback(c: types.CallbackQuery, state: FSMContext):
    plan_key = c.data.split("_", 2)[2]
    lang = get_user_lang(c.from_user.id)
    plan = get_plan_details(plan_key)
    if not plan:
        return await c.answer("❌ Unknown plan." if lang == "en" else ("❌ Невідомий тариф." if lang == "uk" else "❌ Неизвестный тариф."), show_alert=True)
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        return await c.answer("❌ User not found." if lang == "en" else ("❌ Користувача не знайдено." if lang == "uk" else "❌ Пользователь не найден."), show_alert=True)
    
    effective_price = get_effective_plan_price(plan_key)
    current_balance = user_balance(user)
    if current_balance < effective_price:
        db.close()
        return await c.answer(f"❌ Insufficient balance. Need ${effective_price:.2f}, have ${current_balance:.2f}." if lang == "en" else (f"❌ Недостатньо коштів. Потрібно ${effective_price:.2f}, є ${current_balance:.2f}." if lang == "uk" else f"❌ Недостаточно средств. Нужно ${effective_price:.2f}, есть ${current_balance:.2f}."), show_alert=True)
    
    # Check if promo code should be applied
    promo_text = "🎫 <b>ПРОМОКОД (ОПЦИОНАЛЬНО)</b>\n\n" if lang == "ru" else ("🎫 <b>ПРОМОКОД (ОПЦІОНАЛЬНО)</b>\n\n" if lang == "uk" else "🎫 <b>PROMO CODE (OPTIONAL)</b>\n\n")
    promo_text += "Введите промокод для дополнительной скидки или нажмите 'Пропустить':" if lang == "ru" else ("Введіть промокод для додаткової знижки або натисніть 'Пропустити':" if lang == "uk" else "Enter promo code for additional discount or press 'Skip':")
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="⏭️ Пропустить" if lang == "ru" else ("⏭️ Пропустити" if lang == "uk" else "⏭️ Skip"), callback_data=f"confirm_buy_{plan_key}_no_promo"))
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена" if lang == "ru" else ("◀️ Скасувати" if lang == "uk" else "◀️ Cancel"), callback_data="subscription_back"))
    
    await state.update_data(buy_plan=plan_key, effective_price=effective_price)
    await c.message.edit_text(promo_text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.buy_promo_code)
    db.close()
    await c.answer()

@dp.callback_query(F.data == "buy_trial")
async def buy_trial_callback(c: types.CallbackQuery):
    await c.answer()
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        return await c.answer("Пользователь не найден.", show_alert=True)
    lang = get_user_lang(c.from_user.id)
    if is_subscription_active(user):
        db.close()
        return await c.answer("❌ Subscription already active." if lang == "en" else ("❌ Підписка вже активна." if lang == "uk" else "❌ Подписка уже активна."), show_alert=True)
    if hasattr(user, 'trial_used') and user.trial_used:
        db.close()
        return await c.answer("❌ Trial already used." if lang == "en" else ("❌ Пробний період вже використаний." if lang == "uk" else "❌ Пробный период уже использован."), show_alert=True)
    activate_trial(user)
    db.commit()
    db.close()
    success_text = (
        "✅ Пробный период активирован на 24 часа!\n\nВы можете пользоваться всеми функциями с тарифом Trial." if lang == "ru" else
        ("✅ Пробний період активовано на 24 години!\n\nВи можете користуватися всіма функціями з тарифом Trial." if lang == "uk" else "✅ Trial period activated for 24 hours!\n\nYou can use all features under the Trial plan.")
    )
    await c.message.answer(success_text, parse_mode="HTML")
    await c.message.edit_text(get_subscription_menu_text(lang, user), reply_markup=get_subscription_menu_kb(lang, user), parse_mode="HTML")

@dp.message(AdminStates.buy_promo_code)
async def buy_promo_code_handler(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    plan_key = data['buy_plan']
    effective_price = data['effective_price']
    promo_code = m.text.strip().upper()
    
    final_price, discount_desc = apply_promo_code_discount(effective_price, promo_code)
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    if not user:
        db.close()
        await state.clear()
        return
    
    current_balance = user_balance(user)
    if current_balance < final_price:
        db.close()
        await m.answer(f"❌ Недостаточно средств после применения скидки. Нужно ${final_price:.2f}, есть ${current_balance:.2f}." if lang == "ru" else (f"❌ Недостатньо коштів після застосування знижки. Потрібно ${final_price:.2f}, є ${current_balance:.2f}." if lang == "uk" else f"❌ Insufficient funds after discount. Need ${final_price:.2f}, have ${current_balance:.2f}."))
        await state.clear()
        return
    
    # Deduct balance and activate subscription
    user.balance = current_balance - final_price
    activate_subscription(user, plan_key)
    record_partner_sale(db, user, plan_key, final_price)
    db.commit()
    db.close()
    
    duration = get_plan_details(plan_key).get("duration_days", SUBSCRIPTION_DURATION_DAYS)
    accounts_limit = get_plan_details(plan_key).get("accounts_limit")
    parser_limit = get_plan_details(plan_key).get("parser_limit")
    inviter_limit = get_plan_details(plan_key).get("inviter_limit")
    
    success_msg = ("🎉 <b>Подписка успешно активирована!</b>\n\n"
                   f"📦 Тариф: {get_plan_details(plan_key)['label']['ru']}\n"
                   f"💵 Сумма: ${final_price:.2f}\n"
                   f"📅 Период: {duration} дней\n"
                   f"👥 Аккаунтов: {accounts_limit}\n"
                   f"🔍 Парсер: {parser_limit} вызовов/мес\n"
                   f"➕ Инвайтер: {inviter_limit} вызовов/мес\n\n"
                   "✨ Спасибо за покупку! Наслаждайтесь премиум функциями.") if lang == "ru" else (
        ("🎉 <b>Підписку успішно активовано!</b>\n\n"
         f"📦 Тариф: {get_plan_details(plan_key)['label']['uk']}\n"
         f"💵 Сума: ${final_price:.2f}\n"
         f"📅 Період: {duration} днів\n"
         f"👥 Аккаунтів: {accounts_limit}\n"
         f"🔍 Парсер: {parser_limit} викликів/міс\n"
         f"➕ Інвайтер: {inviter_limit} викликів/міс\n\n"
         "✨ Дякуємо за покупку! Насолоджуйтеся преміум функціями.") if lang == "uk" else (
        "🎉 <b>Subscription successfully activated!</b>\n\n"
        f"📦 Plan: {get_plan_details(plan_key)['label']['en']}\n"
        f"💵 Amount: ${final_price:.2f}\n"
        f"📅 Period: {duration} days\n"
        f"👥 Accounts: {accounts_limit}\n"
        f"🔍 Parser: {parser_limit} calls/month\n"
        f"➕ Inviter: {inviter_limit} calls/month\n\n"
        "✨ Thank you for your purchase! Enjoy premium features."
    ))
    
    if discount_desc:
        success_msg += f"\n🎫 Применена скидка: {discount_desc}"
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="👈 Назад" if lang == "ru" else ("👈 Назад" if lang == "uk" else "👈 Back"), callback_data="subscription_back"))
    await m.answer(success_msg, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.clear()

@dp.callback_query(F.data.startswith("confirm_buy_"))
async def confirm_buy_callback(c: types.CallbackQuery, state: FSMContext):
    parts = c.data.split("_", 3)
    plan_key = parts[2]
    has_promo = parts[3] == "no_promo"
    
    lang = get_user_lang(c.from_user.id)
    data = await state.get_data()
    effective_price = data['effective_price']
    
    final_price = effective_price
    discount_desc = ""
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        await state.clear()
        return
    
    current_balance = user_balance(user)
    if current_balance < final_price:
        db.close()
        return await c.answer(f"❌ Insufficient balance. Need ${final_price:.2f}, have ${current_balance:.2f}." if lang == "en" else (f"❌ Недостатньо коштів. Потрібно ${final_price:.2f}, є ${current_balance:.2f}." if lang == "uk" else f"❌ Недостаточно средств. Нужно ${final_price:.2f}, есть ${current_balance:.2f}."), show_alert=True)
    
    # Deduct balance and activate subscription
    user.balance = current_balance - final_price
    activate_subscription(user, plan_key)
    record_partner_sale(db, user, plan_key, final_price)
    db.commit()
    db.close()
    
    duration = get_plan_details(plan_key).get("duration_days", SUBSCRIPTION_DURATION_DAYS)
    accounts_limit = get_plan_details(plan_key).get("accounts_limit")
    parser_limit = get_plan_details(plan_key).get("parser_limit")
    inviter_limit = get_plan_details(plan_key).get("inviter_limit")
    
    success_msg = ("🎉 <b>Подписка успешно активирована!</b>\n\n"
                   f"📦 Тариф: {get_plan_details(plan_key)['label']['ru']}\n"
                   f"💵 Сумма: ${final_price:.2f}\n"
                   f"📅 Период: {duration} дней\n"
                   f"👥 Аккаунтов: {accounts_limit}\n"
                   f"🔍 Парсер: {parser_limit} вызовов/мес\n"
                   f"➕ Инвайтер: {inviter_limit} вызовов/мес\n\n"
                   "✨ Спасибо за покупку! Наслаждайтесь премиум функциями.") if lang == "ru" else (
        ("🎉 <b>Підписку успішно активовано!</b>\n\n"
         f"📦 Тариф: {get_plan_details(plan_key)['label']['uk']}\n"
         f"💵 Сума: ${final_price:.2f}\n"
         f"📅 Період: {duration} днів\n"
         f"👥 Аккаунтів: {accounts_limit}\n"
         f"🔍 Парсер: {parser_limit} викликів/міс\n"
         f"➕ Інвайтер: {inviter_limit} викликів/міс\n\n"
         "✨ Дякуємо за покупку! Насолоджуйтеся преміум функціями.") if lang == "uk" else (
        "🎉 <b>Subscription successfully activated!</b>\n\n"
        f"📦 Plan: {get_plan_details(plan_key)['label']['en']}\n"
        f"💵 Amount: ${final_price:.2f}\n"
        f"📅 Period: {duration} days\n"
        f"👥 Accounts: {accounts_limit}\n"
        f"🔍 Parser: {parser_limit} calls/month\n"
        f"➕ Inviter: {inviter_limit} calls/month\n\n"
        "✨ Thank you for your purchase! Enjoy premium features."
    ))
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="👈 Назад" if lang == "ru" else ("👈 Назад" if lang == "uk" else "👈 Back"), callback_data="subscription_back"))
    await c.message.edit_text(success_msg, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.clear()
    await c.answer()

@dp.message(lambda m: ui_match("subscription", m.text))
async def open_subscription_menu(m: types.Message, state: FSMContext):
    await state.clear()
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    lang = get_user_lang(m.from_user.id)
    if not user:
        db.close()
        return await m.answer("❌ User not found. Tap /start." if lang == "en" else ("❌ Користувача не знайдено. Натисніть /start." if lang == "uk" else "❌ Пользователь не найден. Нажмите /start для регистрации."))
    text = get_subscription_menu_text(lang, user)
    kb = get_subscription_menu_kb(lang, user)
    await m.answer(text, reply_markup=kb, parse_mode="HTML")
    db.close()

@dp.message(lambda m: ui_match("top_up", m.text))
async def open_top_up_menu(m: types.Message):
    await cmd_pay(m)

@dp.message(lambda m: ui_match("language", m.text))
async def open_language_selector(m: types.Message):
    kb = InlineKeyboardBuilder()
    kb.row(
        types.InlineKeyboardButton(text="🇺🇦 Українська", callback_data="set_lang_uk"),
        types.InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang_en"),
        types.InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang_ru"),
    )
    lang = get_user_lang(m.from_user.id)
    await m.answer(
        UI_TEXTS[lang]["choose_lang"],
        reply_markup=kb.as_markup()
    )

# --- [ ЛОГИКА ПОЛЬЗОВАТЕЛЯ ] ---

@dp.message(Command("start_campaign"))
async def start_campaign_handler(message: types.Message, state: FSMContext):
    db = SessionLocal()
    accounts = db.query(Account).filter(Account.owner_id == message.from_user.id).all()
    db.close()

    if not accounts:
        await message.answer("У вас нет доступных аккаунтов для рассылки.")
        return

    kb = InlineKeyboardBuilder()
    for account in accounts:
        # account.name может не существовать, используем phone или id
        acc_name = getattr(account, "name", None) or getattr(account, "phone", None) or f"ID {account.id}"
        kb.row(InlineKeyboardButton(text=acc_name, callback_data=f"choose_account_{account.id}"))

    await message.answer("Выберите аккаунт для рассылки:", reply_markup=kb.as_markup())
    await state.set_state(CampaignStates.CHOOSING_ACCOUNT)

@dp.callback_query(F.data.regexp(r"^choose_account_\d+$"))
async def choose_account_handler(callback: CallbackQuery, state: FSMContext):
    account_id = int(callback.data.split("_")[2])
    await state.update_data(account_id=account_id)

    await callback.message.edit_text("Аккаунт выбран. Теперь вы можете запустить рассылку.")
    # Здесь можно добавить переход к следующему шагу или запуск рассылки

# ...existing code...

@dp.message(Command("launch_campaign"))
async def launch_campaign_handler(message: types.Message, state: FSMContext):
    data = await state.get_data()
    account_id = data.get("account_id")

    if not account_id:
        await message.answer("Сначала выберите аккаунт для рассылки.")
        return

    db = SessionLocal()
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        db.close()
        await message.answer("Выбранный аккаунт не найден.")
        return

    # Пример логики запуска рассылки
    campaign = db.query(Campaign).filter(Campaign.owner_id == message.from_user.id).first()
    if not campaign:
        db.close()
        await message.answer("Кампания не найдена.")
        return

    # Логика рассылки (заглушка)
    await message.answer(f"Запуск рассылки для кампании '{campaign.name}' с аккаунта '{account.phone}'.")

    # Логирование
    log = CampaignLog(campaign_id=campaign.id, account_id=account.id, action="start", details=json.dumps({"status": "started"}))
    db.add(log)
    db.commit()
    db.close()

    await state.clear()

@dp.message(Command("pay"))
async def cmd_pay(m: types.Message, user_id: int | None = None):
    """Запрашивает пользовательскую сумму пополнения"""
    uid = user_id if user_id is not None else m.from_user.id
    lang = get_user_lang(uid)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("💎 Pay with CryptoBot" if lang == "en" else ("💎 Оплатить через CryptoBot" if lang == "uk" else "💎 Оплатить через CryptoBot")), callback_data="pay_method_crypto"))
    kb.row(types.InlineKeyboardButton(text=("🇷🇺 RU card" if lang == "en" else ("🇷🇺 RU карта" if lang == "uk" else "🇷🇺 RU карта")), callback_data="pay_method_card_ru"))
    kb.row(types.InlineKeyboardButton(text=("🇺🇦 UA card" if lang == "en" else ("🇺🇦 UA карта" if lang == "uk" else "🇺🇦 UA карта")), callback_data="pay_method_card_ua"))
    kb.row(types.InlineKeyboardButton(text=("❌ Close" if lang == "en" else ("❌ Закрити" if lang == "uk" else "❌ Закрыть")), callback_data="close"))
    
    await m.answer(
        format_panel(
            "Balance top-up" if lang == "en" else ("Поповнення балансу" if lang == "uk" else "Пополнение баланса"),
            [
                "Choose a payment method." if lang == "en" else ("Оберіть спосіб оплати." if lang == "uk" else "Выберите способ оплаты.")
            ],
            "Select CryptoBot or card payment." if lang == "en" else ("Оберіть CryptoBot або оплату карткою." if lang == "uk" else "Выберите CryptoBot или оплату картой.")
        ),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "pay_custom_amount")
async def pay_custom_amount_prompt(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    await c.message.answer(
        format_panel(
            "Enter top-up amount" if lang == "en" else ("Введіть суму поповнення" if lang == "uk" else "Введите сумму пополнения"),
            [
                "Enter amount in USD." if lang == "en" else ("Вкажіть суму в USD." if lang == "uk" else "Укажите сумму в USD."),
                "Example: <code>10</code> or <code>10.5</code>" if lang == "en" else ("Приклад: <code>10</code> або <code>10.5</code>" if lang == "uk" else "Пример: <code>10</code> или <code>10.5</code>")
            ]
        ),
        reply_markup=get_cancel_kb(get_user_lang(c.from_user.id)),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.pay_amount)

@dp.callback_query(F.data == "pay_method_crypto")
async def pay_method_crypto(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    await c.message.answer(
        format_panel(
            "Enter top-up amount" if lang == "en" else ("Введіть суму поповнення" if lang == "uk" else "Введите сумму пополнения"),
            [
                "Enter amount in USD." if lang == "en" else ("Вкажіть суму в USD." if lang == "uk" else "Укажите сумму в USD."),
                "Example: <code>10</code> or <code>10.5</code>" if lang == "en" else ("Приклад: <code>10</code> або <code>10.5</code>" if lang == "uk" else "Пример: <code>10</code> или <code>10.5</code>")
            ]
        ),
        reply_markup=get_cancel_kb(get_user_lang(c.from_user.id)),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.pay_amount)

@dp.callback_query(F.data == "pay_method_card_ru")
async def pay_method_card_ru(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    support_text = SUPPORT_LINK or "https://t.me/Onyxowneroff"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("Contact manager" if lang == "en" else ("Звязатися з менеджером" if lang == "uk" else "Связаться с менеджером")), url=support_text))
    kb.row(types.InlineKeyboardButton(text=("❌ Close" if lang == "en" else ("❌ Закрити" if lang == "uk" else "❌ Закрыть")), callback_data="close"))
    await c.message.answer(
        format_panel(
            "RU card payment" if lang == "en" else ("Оплата RU картою" if lang == "uk" else "Оплата RU картой"),
            [
                "RU card payment is processed by manager only." if lang == "en" else ("Оплата RU картою здійснюється тільки через менеджера." if lang == "uk" else "Оплата RU картой осуществляется только через менеджера."),
                "Write to the admin to get the payment details:" if lang == "en" else ("Напишіть адміну, щоб отримати реквізити для оплати:" if lang == "uk" else "Напишите админу, чтобы получить реквизиты для оплаты:"),
                support_text
            ],
            "Contact the manager to receive RU card details." if lang == "en" else ("Зв'яжіться з менеджером, щоб отримати реквізити RU карти." if lang == "uk" else "Свяжитесь с менеджером, чтобы получить реквизиты RU карты.")
        ),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "pay_method_card_ua")
async def pay_method_card_ua(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    support_text = SUPPORT_LINK or "https://t.me/Onyxowneroff"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("Contact manager" if lang == "en" else ("Звязатися з менеджером" if lang == "uk" else "Связаться с менеджером")), url=support_text))
    kb.row(types.InlineKeyboardButton(text=("❌ Close" if lang == "en" else ("❌ Закрити" if lang == "uk" else "❌ Закрыть")), callback_data="close"))
    await c.message.answer(
        format_panel(
            "UA card payment" if lang == "en" else ("Оплата UA картою" if lang == "uk" else "Оплата UA картой"),
            [
                "UA card payment is processed by manager only." if lang == "en" else ("Оплата UA картою здійснюється тільки через менеджера." if lang == "uk" else "Оплата UA картой осуществляется только через менеджера."),
                "Write to the admin to get the payment details:" if lang == "en" else ("Напишіть адміну, щоб отримати реквізити для оплати:" if lang == "uk" else "Напишите админу, чтобы получить реквизиты для оплаты:"),
                support_text
            ],
            "Contact the manager to receive UA card details." if lang == "en" else ("Зв'яжіться з менеджером, щоб отримати реквізити UA карти." if lang == "uk" else "Свяжитесь с менеджером, чтобы получить реквизиты UA карты.")
        ),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.message(UserStates.pay_amount)
async def process_payment_amount(m: types.Message, state: FSMContext):
    """Создает инвойс на сумму, введенную пользователем"""
    lang = get_user_lang(m.from_user.id)
    try:
        amount_text = (m.text or "").replace(",", ".").strip()
        amount_usd = float(amount_text)
        if amount_usd < MIN_TOPUP_USD:
            return await m.answer(
                (f"❌ Minimum top-up amount: <b>{MIN_TOPUP_USD:.2f} USD</b>\nEnter amount again:"
                 if lang == "en" else
                 (f"❌ Мінімальна сума поповнення: <b>{MIN_TOPUP_USD:.2f} USD</b>\nВведіть суму ще раз:"
                  if lang == "uk" else
                  f"❌ Минимальная сумма пополнения: <b>{MIN_TOPUP_USD:.2f} USD</b>\nВведите сумму еще раз:")),
                parse_mode="HTML"
            )

        messages = int(amount_usd * MESSAGES_PER_USD)
        
        # Создаем инвойс в Крипто Боте
        invoice = await create_crypto_invoice(m.from_user.id, amount_usd, messages)
        
        if invoice["success"]:
            # Сохраняем платеж в БД со статусом "pending"
            db = SessionLocal()
            payment = Payment(
                user_id=m.from_user.id,
                amount=amount_usd,
                messages_count=messages,
                status="pending",
                tx_hash=invoice["invoice_id"]
            )
            db.add(payment)
            db.commit()
            db.close()

            add_log(m.from_user.id, f"Создан платеж: ${amount_usd:.2f}, {messages} сообщений, invoice={invoice['invoice_id']}")
            logging.info(f"[PAY] Создан инвойс user={m.from_user.id} amount=${amount_usd:.2f} messages={messages} id={invoice['invoice_id']}")
            
            kb = InlineKeyboardBuilder()
            kb.row(types.InlineKeyboardButton(text="💳 Оплатить", url=invoice["invoice_url"]))
            kb.row(types.InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"check_payment_{invoice['invoice_id']}"))
            kb.row(types.InlineKeyboardButton(text="❌ Отмена", callback_data="close"))
            
            await m.answer(
                format_panel(
                    "Payment link" if lang == "en" else ("Посилання для оплати" if lang == "uk" else "Ссылка для оплаты"),
                    [
                        f"💵 Сумма: <b>${amount_usd:.2f}</b>",
                        "",
                        "🔗 Tap the button below to pay in CryptoBot (USDT)." if lang == "en" else ("🔗 Натисніть кнопку нижче для оплати в CryptoBot (USDT)." if lang == "uk" else "🔗 Нажмите кнопку ниже для оплаты в CryptoBot (USDT)."),
                    ],
                    "⏰ After transfer, tap 'I paid'." if lang == "en" else ("⏰ Після переказу натисніть «Я оплатив»." if lang == "uk" else "⏰ После перевода нажмите «Я оплатил».")
                ),
                reply_markup=kb.as_markup(),
                parse_mode="HTML"
            )
            await state.clear()
        else:
            await m.answer(f"❌ {('Error' if lang == 'en' else ('Помилка' if lang == 'uk' else 'Ошибка'))}: {html.escape(str(invoice.get('error', 'Unknown error' if lang == 'en' else ('Невідома помилка' if lang == 'uk' else 'Неизвестная ошибка'))))}", parse_mode="HTML")
    except Exception as e:
        await m.answer("❌ Invalid amount. Enter a number, e.g. 10 or 10.5" if lang == "en" else ("❌ Некоректна сума. Введіть число, наприклад: 10 або 10.5" if lang == "uk" else "❌ Некорректная сумма. Введите число, например: 10 или 10.5"), parse_mode="HTML")
        logging.warning(f"[PAY] Ошибка ввода суммы user={m.from_user.id}: {e}")

@dp.callback_query(F.data.startswith("check_payment_"))
async def check_payment_status(c: types.CallbackQuery):
    """Проверка статуса платежа"""
    lang = get_user_lang(c.from_user.id)
    try:
        invoice_id = c.data.split("_", 2)[2]
        invoice = await get_invoice_status(invoice_id)
        
        if not invoice:
            await c.answer("❌ Invoice not found" if lang == "en" else ("❌ Інвойс не знайдено" if lang == "uk" else "❌ Инвойс не найден"), show_alert=True)
            return
        
        status = invoice.get("status")
        
        if status == "paid":
            # Обновляем баланс или активируем подписку
            db = SessionLocal()
            user = db.query(User).filter(User.user_id == c.from_user.id).first()
            payment = db.query(Payment).filter(Payment.tx_hash == invoice_id).first()
            
            if user and payment:
                if payment.subscription_plan:
                    activate_subscription(user, payment.subscription_plan)
                    record_partner_sale(db, user, payment.subscription_plan, payment.amount)
                    payment.status = "confirmed"
                    db.commit()
                    add_log(c.from_user.id, f"Подписка активирована: {payment.subscription_plan}, invoice={invoice_id}")
                    await c.answer("✅ Subscription activated!" if lang == "en" else ("✅ Підписка активована!" if lang == "uk" else "✅ Подписка активирована!"), show_alert=True)
                    await c.message.edit_text(
                        (
                            f"✅ <b>SUBSCRIPTION ACTIVE!</b>\n\n"
                            f"💎 Plan: <b>{get_plan_details(payment.subscription_plan)['label'][lang]}</b>\n"
                            f"⏳ {format_subscription_status(user, lang)}"
                        ) if lang == "en" else (
                            f"✅ <b>ПІДПИСКА АКТИВОВАНА!</b>\n\n"
                            f"💎 Тариф: <b>{get_plan_details(payment.subscription_plan)['label'][lang]}</b>\n"
                            f"⏳ {format_subscription_status(user, lang)}"
                        ) if lang == "uk" else (
                            f"✅ <b>ПОДПИСКА АКТИВИРОВАНА!</b>\n\n"
                            f"💎 Тариф: <b>{get_plan_details(payment.subscription_plan)['label'][lang]}</b>\n"
                            f"⏳ {format_subscription_status(user, lang)}"
                        ),
                        parse_mode="HTML"
                    )
                else:
                    user.balance = user_balance(user) + payment.amount
                    payment.status = "confirmed"
                    
                    # Зачисляем 10% комиссию рефереру
                    if user.referred_by:
                        referrer = db.query(User).filter(User.user_id == user.referred_by).first()
                        if referrer:
                            commission = payment.amount * 0.10  # 10% в USD
                            referrer.balance = user_balance(referrer) + commission
                            
                            # Обновляем запись в таблице Referral
                            referral = db.query(Referral).filter(
                                (Referral.referrer_id == user.referred_by) &
                                (Referral.referee_id == c.from_user.id)
                            ).first()
                            if referral:
                                referral.commission_earned += commission
                            
                            logging.info(f"[REF] Зачисляем комиссию ${commission:.2f} рефереру {user.referred_by} за платеж {c.from_user.id}")
                    db.commit()
                    add_log(c.from_user.id, f"Платеж подтвержден: +${payment.amount:.2f}, invoice={invoice_id}")
                    await c.answer("✅ Thanks! Balance updated." if lang == "en" else ("✅ Дякуємо! Баланс поповнено." if lang == "uk" else "✅ Спасибо! Баланс пополнен!"), show_alert=True)
                    bal_after = user_balance(user)
                    await c.message.edit_text(
                    (
                        f"✅ <b>PAYMENT SUCCESSFUL!</b>\n\n"
                        f"💵 Added: <b>${payment.amount:.2f}</b>\n"
                        f"💰 Your balance: <b>${bal_after:.2f}</b>\n"
                        f"{'💸 Referrer got 10% commission' if user.referred_by else ''}\n\n"
                        f"You can run campaigns now!"
                    ) if lang == "en" else (
                        f"✅ <b>ПЛАТІЖ УСПІШНИЙ!</b>\n\n"
                        f"💵 Додано: <b>${payment.amount:.2f}</b>\n"
                        f"💰 Ваш баланс: <b>${bal_after:.2f}</b>\n"
                        f"{'💸 Рефереру нараховано 10% комісії' if user.referred_by else ''}\n\n"
                        f"Тепер ви можете запускати розсилки!"
                    ) if lang == "uk" else (
                        f"✅ <b>ПЛАТЕЖ УСПЕШНО ПРОИЗВЕДЕН!</b>\n\n"
                        f"💵 Добавлено: <b>${payment.amount:.2f}</b>\n"
                        f"💰 Ваш баланс: <b>${bal_after:.2f}</b>\n"
                        f"{'💸 Рефереру зачислена 10% комиссия' if user.referred_by else ''}\n\n"
                        f"Теперь вы можете отправлять рассылки!"
                    ),
                    parse_mode="HTML"
                )
            db.close()
        else:
            await c.answer(
                (f"⏳ Payment status: {status}\nPlease wait..." if lang == "en" else
                 (f"⏳ Статус платежу: {status}\nБудь ласка, зачекайте..." if lang == "uk" else
                  f"⏳ Статус платежа: {status}\nПожалуйста, подождите...")),
                show_alert=True
            )
    except Exception as e:
        await c.answer(
            (f"❌ Check error: {str(e)}" if lang == "en" else
             (f"❌ Помилка перевірки: {str(e)}" if lang == "uk" else
              f"❌ Ошибка проверки: {str(e)}")),
            show_alert=True
        )

@dp.callback_query(F.data == "close")
async def close_button(c: types.CallbackQuery):
    """Закрыть сообщение"""
    try:
        await c.message.delete()
    except:
        await c.answer("✅ Закрыто", show_alert=False)

@dp.message(lambda m: ui_match("profile", m.text))
async def view_profile(m: types.Message):
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == m.from_user.id).first()
    lang = get_user_lang(m.from_user.id)
    if not u:
        db.close()
        return await m.answer("❌ User not found. Tap /start." if lang == "en" else ("❌ Користувача не знайдено. Натисніть /start." if lang == "uk" else "❌ Пользователь не найден. Нажмите /start для регистрации."))

    accounts_count = db.query(Account).filter(Account.owner_id == m.from_user.id).count()
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{u.referral_code}"

    balance = u.balance if u.balance is not None else 0.0
    plan_key = get_user_plan(u)
    plan_label = get_plan_label(plan_key, lang)
    plan_status = format_subscription_status(u, lang)
    profile_text = format_panel(
        "Profile" if lang == "en" else ("Профіль" if lang == "uk" else "Профиль"),
        [
            f"🆔 <b>ID:</b> <code>{u.user_id}</code>",
            f"👤 <b>{'Username' if lang == 'en' else ('Нік' if lang == 'uk' else 'Ник')}:</b> @{u.username or '—'}",
            f"📱 <b>{'Connected accounts' if lang == 'en' else ('Підключено акаунтів' if lang == 'uk' else 'Аккаунтов подключено')}:</b> {accounts_count}",
            f"💰 <b>{'Current balance' if lang == 'en' else ('Поточний баланс' if lang == 'uk' else 'Текущий баланс')}:</b> ${balance:.2f}",
            f"📦 <b>{'Plan' if lang == 'en' else ('Тариф' if lang == 'uk' else 'Тариф')}:</b> {plan_label}",
            f"⏳ <b>{'Subscription' if lang == 'en' else ('Підписка' if lang == 'uk' else 'Подписка')}:</b> {plan_status}",
        ]
    )
    if user_can_use_trial(u):
        trial_available_line = (
            "🎁 Trial available: 24 hours" if lang == "en" else ("🎁 Пробний період доступний: 24 години" if lang == "uk" else "🎁 Пробный период доступен: 24 часа")
        )
        profile_text += "\n" + trial_available_line
    profile_text += "\n" + (
        f"🔗 <b>{'Your referral link' if lang == 'en' else ('Ваше реферальне посилання' if lang == 'uk' else 'Ваша реферальная ссылка')}:</b>\n<code>{ref_link}</code>"
    )
    if u.channels_bio:
        bio_channels = [x.strip() for x in (u.channels_bio or "").split(",") if x.strip()]
        if bio_channels:
            profile_text += "\n" + "\n".join([f"📣 <b>{'Channels' if lang == 'en' else ('Канали' if lang == 'uk' else 'Каналы')}:</b>", ", ".join(bio_channels)])

    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("💰 Top up balance" if lang == "en" else ("💰 Поповнити баланс" if lang == "uk" else "💰 Пополнить баланс")), callback_data="profile_topup_balance"))
    kb.row(types.InlineKeyboardButton(text=("👨‍💼 Contact manager" if lang == "en" else ("👨‍💼 Зв'язатися з менеджером" if lang == "uk" else "👨‍💼 Связаться с менеджером")), url=SUPPORT_LINK))
    await send_banner_card(m, PROFILE_BANNER_URL, profile_text, reply_markup=kb.as_markup())
    db.close()

@dp.callback_query(F.data == "profile_topup_balance")
async def profile_topup_balance(c: types.CallbackQuery):
    await c.answer()
    await cmd_pay(c.message, user_id=c.from_user.id)

@dp.callback_query(F.data == "profile_activate_trial")
async def profile_activate_trial(c: types.CallbackQuery):
    await c.answer()
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    if not user:
        db.close()
        return await c.answer("Пользователь не найден.", show_alert=True)
    lang = get_user_lang(c.from_user.id)
    if not user_can_use_trial(user):
        db.close()
        return await c.answer("❌ Trial period unavailable." if lang == "en" else ("❌ Пробний період недоступний." if lang == "uk" else "❌ Пробный период недоступен."), show_alert=True)
    activate_trial(user)
    db.commit()
    db.close()
    success_text = (
        "✅ Пробный период активирован на 24 часа!\n\nТеперь вы можете пользоваться всеми функциями с тарифом Trial." if lang == "ru" else
        ("✅ Пробний період активовано на 24 години!\n\nТепер ви можете користуватися всіма функціями з тарифом Trial." if lang == "uk" else "✅ Trial period activated for 24 hours!\n\nNow you can use all features under the Trial plan.")
    )
    await c.message.answer(success_text, parse_mode="HTML")
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except:
        pass
    await view_profile(c.message)

@dp.message(lambda m: ui_match("my_accounts", m.text))
async def my_accs(m: types.Message, state: FSMContext):
    await state.clear()
    lang = get_user_lang(m.from_user.id)
    db = SessionLocal()
    accs = db.query(Account).filter(Account.owner_id == m.from_user.id).all()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    db.close()
    
    if not accs:
        plan_key = get_user_plan(user)
        plan_label = get_plan_label(plan_key, lang)
        plan_status = format_subscription_status(user, lang)
        limit = get_user_subscription_limit(user)
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=("➕ Add account" if lang == "en" else ("➕ Додати акаунт" if lang == "uk" else "➕ Добавить аккаунт")), callback_data="add_account_from_accounts"))
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "upload_session"), callback_data="upload_session_from_accounts"))
        empty_text = format_panel(
            "My accounts" if lang == "en" else ("Мої акаунти" if lang == "uk" else "Мои аккаунты"),
            [
                "📭 No connected accounts yet." if lang == "en" else ("📭 Поки що немає підключених акаунтів." if lang == "uk" else "📭 Подключенных аккаунтов пока нет."),
                f"{( 'Plan' if lang == 'en' else ( 'Тариф' if lang == 'uk' else 'План'))}: <b>{plan_label}</b>",
                f"{( 'Status' if lang == 'en' else ( 'Статус' if lang == 'uk' else 'Статус'))}: <b>{plan_status}</b>",
                f"{( 'Limit' if lang == 'en' else ( 'Ліміт' if lang == 'uk' else 'Лимит'))}: <b>{limit}</b> {( 'accounts' if lang == 'en' else ( 'акаунтів' if lang == 'uk' else 'аккаунтов'))}"
            ]
        )
        return await send_banner_card(m, ACCOUNTS_BANNER_URL, empty_text, reply_markup=kb.as_markup())
    
    top_kb = InlineKeyboardBuilder()
    top_kb.row(types.InlineKeyboardButton(text=("➕ Add account" if lang == "en" else ("➕ Додати акаунт" if lang == "uk" else "➕ Добавить аккаунт")), callback_data="add_account_from_accounts"))
    top_kb.row(types.InlineKeyboardButton(text=ui_label(lang, "upload_session"), callback_data="upload_session_from_accounts"))
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    plan_key = get_user_plan(user)
    plan_label = get_plan_label(plan_key, lang)
    account_limit = get_user_subscription_limit(user)
    header_text = format_panel(
        "My accounts" if lang == "en" else ("Мої акаунти" if lang == "uk" else "Мои аккаунты"),
        [
            "📱 <b>Connected sessions:</b>" if lang == "en" else ("📱 <b>Підключені сесії:</b>" if lang == "uk" else "📱 <b>Подключенные сессии:</b>"),
            f"{'Total accounts' if lang == 'en' else ('Всього акаунтів' if lang == 'uk' else 'Всего аккаунтов')}: <b>{len(accs)}</b>",
            f"{'Plan' if lang == 'en' else ('Тариф' if lang == 'uk' else 'План')}: <b>{plan_label}</b>",
            f"{'Limit' if lang == 'en' else ('Ліміт' if lang == 'uk' else 'Лимит')}: <b>{account_limit}</b> {'accounts' if lang == 'en' else ('акаунтів' if lang == 'uk' else 'аккаунтов')}"
        ],
        "Select an account to manage it." if lang == "en" else ("Оберіть акаунт, щоб керувати ним." if lang == "uk" else "Выберите аккаунт, чтобы управлять им.")
    )
    await send_banner_card(m, ACCOUNTS_BANNER_URL, header_text, reply_markup=top_kb.as_markup())

    list_text = []
    accounts_kb = InlineKeyboardBuilder()
    for a in accs:
        status = ("✅ Connected" if lang == "en" else ("✅ Підключено" if lang == "uk" else "✅ Подключен")) if a.approved else ("⏳ Pending approval" if lang == "en" else ("⏳ Очікує схвалення" if lang == "uk" else "⏳ Ожидает одобрения"))
        phone_label = a.phone or f"ID {a.id}"
        proxy_label = f"<code>{a.proxy}</code>" if a.proxy else ("No proxy" if lang == "en" else ("Проксі не встановлено" if lang == "uk" else "Прокси не установлено"))
        list_text.append(f"• <b>{html.escape(phone_label)}</b> — {status}\n  🧳 {html.escape(proxy_label)}")
        accounts_kb.row(types.InlineKeyboardButton(text=f"{phone_label} — {status}", callback_data=f"account_menu_{a.id}"))

    await m.answer(
        ("👥 Your connected accounts:" if lang == "en" else ("👥 Ваші підключені акаунти:" if lang == "uk" else "👥 Ваши подключенные аккаунты:")) + "\n\n" + "\n\n".join(list_text),
        reply_markup=accounts_kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "add_account_from_accounts")
async def add_account_from_accounts(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await add_acc_start(c.message, state, user_id=c.from_user.id)

@dp.callback_query(F.data == "upload_session_from_accounts")
async def upload_session_from_accounts(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(UserStates.upload_session)
    lang = get_user_lang(c.from_user.id)
    await c.message.answer(
        "Отправьте .session файл. Если у вас есть .json файл с данными аккаунта, отправьте его после .session файла." if lang == "en" else ("Надішліть .session файл. Якщо у вас є .json файл з даними акаунта, надішліть його після .session файлу." if lang == "uk" else "Отправьте .session файл. Если у вас есть .json файл с данными аккаунта, отправьте его после .session файла."),
        reply_markup=get_cancel_kb(lang)
    )

@dp.callback_query(F.data.regexp(r"^account_menu_\d+$"))
async def account_menu(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    acc_id = int(c.data.split("_", 2)[-1])
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id, Account.owner_id == c.from_user.id).first()
    db.close()
    if not acc:
        return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)

    status = ("✅ Connected" if lang == "en" else ("✅ Підключено" if lang == "uk" else "✅ Подключен")) if acc.approved else ("⏳ Pending approval" if lang == "en" else ("⏳ Очікує схвалення" if lang == "uk" else "⏳ Ожидает одобрения"))
    proxy_label = f"<code>{acc.proxy}</code>" if acc.proxy else ("No proxy" if lang == "en" else ("Проксі не встановлено" if lang == "uk" else "Прокси не установлено"))
    account_name = acc.phone or f"ID {acc.id}"
    text = (
        f"📱 <b>{html.escape(account_name)}</b>\n"
        f"{status}\n"
        f"🧳 {proxy_label}\n"
        f"\n{'Select one of the actions below:' if lang == 'en' else ('Оберіть одну з дій нижче:' if lang == 'uk' else 'Выберите одно из действий ниже:')}"
    )
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("📜 Logs" if lang == "en" else ("📜 Логи" if lang == "uk" else "📜 Логи")), callback_data=f"logs_acc_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("🤖 Auto-reply" if lang == "en" else ("🤖 Автовідповідь" if lang == "uk" else "🤖 Автоответ")), callback_data=f"auto_reply_acc_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("🧳 Set proxy" if lang == "en" else ("🧳 Встановити проксі" if lang == "uk" else "🧳 Установить прокси")), callback_data=f"proxy_acc_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("🗑 Delete" if lang == "en" else ("🗑 Видалити" if lang == "uk" else "🗑 Удалить")), callback_data=f"del_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="my_accounts_back"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "my_accounts_back")
async def my_accounts_back(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await my_accs(c.message, state)

@dp.callback_query(F.data.regexp(r"^del_\d+$"))
async def delete_account(c: types.CallbackQuery):
    acc_id_str = c.data.split("_")[1]
    if not acc_id_str.isdigit():
        return await c.answer("❌ Некорректный ID аккаунта", show_alert=True)
    acc_id = int(acc_id_str)
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id).first()
    if acc:
        if os.path.exists(acc.session_file):
            try: os.remove(acc.session_file)
            except: pass
        db.delete(acc)
        db.commit()
        await c.answer("✅ Сессия удалена")
        await c.message.delete()
    db.close()

@dp.message(lambda m: ui_match("my_proxies", m.text))
async def my_proxies(m: types.Message, state: FSMContext):
    await state.clear()
    lang = get_user_lang(m.from_user.id)
    db = SessionLocal()
    proxies = db.query(Proxy).filter(Proxy.owner_id == m.from_user.id).all()
    db.close()

    if not proxies:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "add_proxy"), callback_data="add_proxy"))
        empty_text = format_panel(
            ui_label(lang, "my_proxies"),
            [
                "📭 No saved proxies yet." if lang == "en" else ("📭 Поки що немає збережених проксі." if lang == "uk" else "📭 Пока нет сохраненных прокси."),
                "Add a proxy to start using it in campaigns." if lang == "en" else ("Додайте проксі, щоб використовувати їх у кампаніях." if lang == "uk" else "Добавьте прокси, чтобы использовать их в кампаниях.")
            ]
        )
        return await send_banner_card(m, ACCOUNTS_BANNER_URL, empty_text, reply_markup=kb.as_markup())

    text = ("🧳 <b>Saved proxies:</b>\n\n" if lang == "en" else ("🧳 <b>Збережені проксі:</b>\n\n" if lang == "uk" else "🧳 <b>Сохраненные прокси:</b>\n\n"))
    for proxy in proxies:
        status = ("✅ Working" if proxy.is_working else "❌ Not working") if lang == "en" else (("✅ Працює" if proxy.is_working else "❌ Не працює") if lang == "uk" else ("✅ Работает" if proxy.is_working else "❌ Не работает"))
        last_checked = proxy.last_checked.strftime("%d.%m.%Y %H:%M") if proxy.last_checked else "—"
        text += f"• <code>{proxy.ip}:{proxy.port}</code> — {status} — {last_checked}\n"

    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=ui_label(lang, "add_proxy"), callback_data="add_proxy"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="close"))
    await send_banner_card(m, ACCOUNTS_BANNER_URL, text, reply_markup=kb.as_markup())

@dp.callback_query(F.data == "show_proxies")
async def show_proxies_callback(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await my_proxies(c.message, state)

@dp.callback_query(F.data == "add_proxy")
async def add_proxy_start(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(UserStates.add_proxy)
    await state.update_data(proxy_account_id=None)
    lang = get_user_lang(c.from_user.id)
    await c.message.answer(
        "Введите прокси в формате ip:port, user:pass@ip:port или ip:port:user:pass." if lang == "en" else ("Введіть проксі у форматі ip:port, user:pass@ip:port або ip:port:user:pass." if lang == "uk" else "Введите прокси в формате ip:port, user:pass@ip:port или ip:port:user:pass."),
        reply_markup=get_cancel_kb(lang)
    )

@dp.callback_query(F.data.regexp(r"^proxy_acc_\d+$"))
async def set_account_proxy(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    account_id_str = c.data.split("_")[2]
    if not account_id_str.isdigit():
        return await c.answer("❌ Некорректный ID аккаунта", show_alert=True)
    account_id = int(account_id_str)
    db = SessionLocal()
    account = db.query(Account).filter(Account.id == account_id, Account.owner_id == c.from_user.id).first()
    db.close()
    if not account:
        return await c.answer("❌ Аккаунт не найден", show_alert=True)
    await state.set_state(UserStates.add_proxy)
    await state.update_data(proxy_account_id=account_id)
    lang = get_user_lang(c.from_user.id)
    await c.message.answer(
        "Введите прокси для аккаунта в формате ip:port, user:pass@ip:port или ip:port:user:pass." if lang == "en" else ("Введіть проксі для акаунта у форматі ip:port, user:pass@ip:port або ip:port:user:pass." if lang == "uk" else "Введите прокси для аккаунта в формате ip:port, user:pass@ip:port или ip:port:user:pass."),
        reply_markup=get_cancel_kb(lang)
    )

@dp.message(UserStates.add_proxy)
async def process_add_proxy(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    raw_proxy = m.text.strip()
    proxy_config = parse_proxy_string(raw_proxy)
    if not proxy_config:
        return await m.answer(
            "❌ Неверный формат прокси. Попробуйте еще раз." if lang == "en" else ("❌ Невірний формат проксі. Спробуйте ще раз." if lang == "uk" else "❌ Неверный формат прокси. Попробуйте еще раз."),
            reply_markup=get_cancel_kb(lang)
        )

    progress_msg = await m.answer(
        "🔄 <b>Проверка прокси...</b>" if lang == "en" else ("🔄 <b>Перевіряю проксі...</b>" if lang == "uk" else "🔄 <b>Проверяю прокси...</b>"),
        parse_mode="HTML"
    )
    
    result = await check_proxy_detailed(proxy_config)
    if not result["valid"]:
        await progress_msg.delete()
        return await m.answer(
            "❌ Прокси не прошел проверку. Проверьте данные и попробуйте снова." if lang == "en" else ("❌ Проксі не пройшов перевірку. Перевірте дані і спробуйте ще раз." if lang == "uk" else "❌ Прокси не прошел проверку. Проверьте данные и попробуйте снова."),
            reply_markup=get_cancel_kb(lang)
        )

    db = SessionLocal()
    data = await state.get_data()
    account_id = data.get("proxy_account_id")
    
    country = result.get("country", "N/A")
    city = result.get("city", "N/A")
    response_time = result.get("response_time", 0)
    
    if account_id:
        account = db.query(Account).filter(Account.id == account_id, Account.owner_id == m.from_user.id).first()
        if account:
            account.proxy = raw_proxy
            db.commit()
            db.close()
            await state.clear()
            success_msg = (
                f"✅ <b>Прокси сохранен для аккаунта</b>\n\n"
                f"🌍 <b>Геолокация:</b> {country}, {city}\n"
                f"⚡ <b>Время отклика:</b> {response_time:.2f}ms"
            ) if lang != "en" else (
                f"✅ <b>Proxy saved for account</b>\n\n"
                f"🌍 <b>Location:</b> {country}, {city}\n"
                f"⚡ <b>Response time:</b> {response_time:.2f}ms"
            ) if lang != "uk" else (
                f"✅ <b>Проксі збережено для акаунта</b>\n\n"
                f"🌍 <b>Геолокація:</b> {country}, {city}\n"
                f"⚡ <b>Час відповіді:</b> {response_time:.2f}ms"
            )
            try:
                await progress_msg.delete()
            except Exception:
                pass
            return await m.answer(success_msg, reply_markup=get_user_kb(lang), parse_mode="HTML")
        db.close()
        await state.clear()
        try:
            await progress_msg.delete()
        except Exception:
            pass
        return await m.answer("❌ Аккаунт не найден.", reply_markup=get_user_kb(lang))

    proxy = db.query(Proxy).filter(Proxy.owner_id == m.from_user.id, Proxy.ip == proxy_config["ip"], Proxy.port == proxy_config["port"]).first()
    if not proxy:
        proxy = Proxy(
            owner_id=m.from_user.id,
            ip=proxy_config["ip"],
            port=proxy_config["port"],
            username=proxy_config.get("username"),
            password=proxy_config.get("password"),
            is_working=True,
            last_checked=datetime.utcnow()
        )
        db.add(proxy)
    else:
        proxy.username = proxy_config.get("username")
        proxy.password = proxy_config.get("password")
        proxy.is_working = True
        proxy.last_checked = datetime.utcnow()
    db.commit()
    db.close()
    await state.clear()
    
    success_msg = (
        f"✅ <b>Прокси сохранен</b>\n\n"
        f"🌍 <b>Геолокация:</b> {country}, {city}\n"
        f"⚡ <b>Время отклика:</b> {response_time:.2f}ms"
    ) if lang != "en" else (
        f"✅ <b>Proxy saved</b>\n\n"
        f"🌍 <b>Location:</b> {country}, {city}\n"
        f"⚡ <b>Response time:</b> {response_time:.2f}ms"
    ) if lang != "uk" else (
        f"✅ <b>Проксі збережено</b>\n\n"
        f"🌍 <b>Геолокація:</b> {country}, {city}\n"
        f"⚡ <b>Час відповіді:</b> {response_time:.2f}ms"
    )
    
    try:
        await progress_msg.delete()
    except Exception:
        pass
    await m.answer(success_msg, reply_markup=get_user_kb(lang), parse_mode="HTML")

@dp.message(UserStates.upload_session, F.document)
async def process_upload_session(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    document = m.document
    
    if not document.file_name.endswith('.session'):
        return await m.answer(
            "❌ Отправьте файл с расширением .session" if lang == "en" else ("❌ Надішліть файл з розширенням .session" if lang == "uk" else "❌ Отправьте файл с расширением .session"),
            reply_markup=get_cancel_kb(lang)
        )
    
    # Скачиваем файл
    file_path = f"sessions/{m.from_user.id}_{document.file_name}"
    os.makedirs("sessions", exist_ok=True)
    
    try:
        await bot.download(document, destination=file_path)
    except Exception as e:
        logging.error(f"Failed to download session file: {e}")
        return await m.answer(
            "❌ Ошибка загрузки файла" if lang == "en" else ("❌ Помилка завантаження файлу" if lang == "uk" else "❌ Ошибка загрузки файла"),
            reply_markup=get_cancel_kb(lang)
        )
    
    # Сохраняем в state для дальнейшей обработки
    await state.update_data(session_file=file_path, session_name=document.file_name)
    
    await m.answer(
        "✅ Файл сессии загружен. Теперь отправьте .json файл с данными аккаунта (если есть), или нажмите 'Готово' для сохранения без данных." if lang == "en" else ("✅ Файл сесії завантажено. Тепер надішліть .json файл з даними акаунта (якщо є), або натисніть 'Готово' для збереження без даних." if lang == "uk" else "✅ Файл сессии загружен. Теперь отправьте .json файл с данными аккаунта (если есть), или нажмите 'Готово' для сохранения без данных."),
        reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
    )

@dp.callback_query(F.data == "finish_upload_session")
async def finish_upload_session(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    data = await state.get_data()
    
    session_file = data.get("session_file")
    session_name = data.get("session_name")
    json_data = data.get("json_data")
    
    if not session_file:
        return await c.message.answer(
            "❌ Файл сессии не найден" if lang == "en" else ("❌ Файл сесії не знайдено" if lang == "uk" else "❌ Файл сессии не найден"),
            reply_markup=get_user_kb(lang)
        )
    
    # Парсим данные из json, если есть
    phone = None
    if json_data:
        account_info = safe_parse_json_payload(json_data)
        if isinstance(account_info, dict):
            phone = account_info.get("phone")
        else:
            await c.message.answer(
                "❗ Не удалось распознать JSON-файл. Сохраняю аккаунт без данных из JSON." if lang == "en" else ("❗ Не вдалося розпізнати JSON-файл. Зберігаю акаунт без даних з JSON." if lang == "uk" else "❗ Не удалось распознать JSON-файл. Сохраняю аккаунт без данных из JSON."),
                reply_markup=get_user_kb(lang)
            )
    
    if not phone:
        # Пытаемся извлечь phone из имени файла
        import re
        match = re.search(r'(\+?\d+)', session_name)
        if match:
            phone = match.group(1)
    
    if not phone:
        phone = "unknown"
    
    # Сохраняем в БД
    db = SessionLocal()
    try:
        # Читаем содержимое файла
        with open(session_file, 'rb') as f:
            session_data = f.read()
        
        account = Account(
            phone=phone,
            session_file=session_file,
            session_data=session_data,
            approved=True,
            owner_id=c.from_user.id
        )
        db.add(account)
        db.commit()
        
        await c.message.answer(
            f"✅ Аккаунт загружен: {phone}" if lang == "en" else (f"✅ Акаунт завантажено: {phone}" if lang == "uk" else f"✅ Аккаунт загружен: {phone}"),
            reply_markup=get_user_kb(lang)
        )
    except Exception as e:
        logging.error(f"Failed to save account: {e}")
        await c.message.answer(
            "❌ Ошибка сохранения аккаунта" if lang == "en" else ("❌ Помилка збереження акаунта" if lang == "uk" else "❌ Ошибка сохранения аккаунта"),
            reply_markup=get_user_kb(lang)
        )
    finally:
        db.close()
        await state.clear()

@dp.message(UserStates.upload_session, F.document)
async def process_upload_session_json(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    document = m.document
    data = await state.get_data()

    if not data.get("session_file"):
        return await m.answer(
            "❌ Сначала отправьте .session файл" if lang == "en" else ("❌ Спочатку надішліть .session файл" if lang == "uk" else "❌ Сначала отправьте .session файл"),
            reply_markup=get_cancel_kb(lang)
        )

    if not document.file_name.endswith('.json'):
        return await m.answer(
            "❌ Отправьте файл с расширением .json" if lang == "en" else ("❌ Надішліть файл з розширенням .json" if lang == "uk" else "❌ Отправьте файл с расширением .json"),
            reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
        )
    
    # Скачиваем json файл
    try:
        file_info = await bot.get_file(document.file_id)
        json_content = await bot.download_file(file_info.file_path)
        json_data = json_content.decode('utf-8', errors='ignore')
        
        # Сохраняем в state
        await state.update_data(json_data=json_data)
        
        await m.answer(
            "✅ JSON файл загружен. Теперь нажмите 'Готово' для сохранения аккаунта." if lang == "en" else ("✅ JSON файл завантажено. Тепер натисніть 'Готово' для збереження акаунта." if lang == "uk" else "✅ JSON файл загружен. Теперь нажмите 'Готово' для сохранения аккаунта."),
            reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
        )
    except Exception as e:
        logging.error(f"Failed to download JSON file: {e}")
        await m.answer(
            "❌ Ошибка загрузки JSON файла" if lang == "en" else ("❌ Помилка завантаження JSON файлу" if lang == "uk" else "❌ Ошибка загрузки JSON файла"),
            reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
        )

@dp.message(UserStates.upload_session, F.text)
async def process_upload_session_text(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    if m.text.lower() in ["готово", "done", "готово"]:
        await finish_upload_session_via_text(m, state)
    else:
        await m.answer(
            "Отправьте .json файл или нажмите 'Готово'" if lang == "en" else ("Надішліть .json файл або натисніть 'Готово'" if lang == "uk" else "Отправьте .json файл или нажмите 'Готово'"),
            reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
        )

async def finish_upload_session_via_text(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    
    session_file = data.get("session_file")
    session_name = data.get("session_name")
    json_data = data.get("json_data")
    
    if not session_file:
        return await m.answer(
            "❌ Файл сессии не найден" if lang == "en" else ("❌ Файл сесії не знайдено" if lang == "uk" else "❌ Файл сессии не найден"),
            reply_markup=get_user_kb(lang)
        )
    
    # Парсим данные из json, если есть
    phone = None
    if json_data:
        account_info = safe_parse_json_payload(json_data)
        if isinstance(account_info, dict):
            phone = account_info.get("phone")
        else:
            await m.answer(
                "❗ Не удалось распознать JSON-файл. Сохраняю аккаунт без данных из JSON." if lang == "en" else ("❗ Не вдалося розпізнати JSON-файл. Зберігаю акаунт без даних з JSON." if lang == "uk" else "❗ Не удалось распознать JSON-файл. Сохраняю аккаунт без данных из JSON."),
                reply_markup=InlineKeyboardBuilder().row(types.InlineKeyboardButton(text=("Готово" if lang == "en" else ("Готово" if lang == "uk" else "Готово")), callback_data="finish_upload_session")).as_markup()
            )
    
    if not phone:
        # Пытаемся извлечь phone из имени файла
        import re
        match = re.search(r'(\+?\d+)', session_name)
        if match:
            phone = match.group(1)
    
    if not phone:
        phone = "unknown"
    
    # Сохраняем в БД
    db = SessionLocal()
    try:
        # Читаем содержимое файла
        with open(session_file, 'rb') as f:
            session_data = f.read()
        
        account = Account(
            phone=phone,
            session_file=session_file,
            session_data=session_data,
            approved=True,
            owner_id=m.from_user.id
        )
        db.add(account)
        db.commit()
        
        await m.answer(
            f"✅ Аккаунт загружен: {phone}" if lang == "en" else (f"✅ Акаунт завантажено: {phone}" if lang == "uk" else f"✅ Аккаунт загружен: {phone}"),
            reply_markup=get_user_kb(lang)
        )
    except Exception as e:
        logging.error(f"Failed to save account: {e}")
        await m.answer(
            "❌ Ошибка сохранения аккаунта" if lang == "en" else ("❌ Помилка збереження акаунта" if lang == "uk" else "❌ Ошибка сохранения аккаунта"),
            reply_markup=get_user_kb(lang)
        )
    finally:
        db.close()
        await state.clear()

@dp.callback_query(F.data.startswith("logs_acc_"))
async def logs_account(c: types.CallbackQuery):
    """Показать логи аккаунта"""
    lang = get_user_lang(c.from_user.id)
    account_id_str = c.data.split("_")[2]
    if not account_id_str.isdigit():
        return await c.answer("❌ Некорректный ID аккаунта", show_alert=True)
    account_id = int(account_id_str)
    
    db = SessionLocal()
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account or account.owner_id != c.from_user.id:
        db.close()
        return await c.answer("❌ Аккаунт не найден", show_alert=True)
    
    logs = db.query(CampaignLog).filter(CampaignLog.account_id == account_id).order_by(CampaignLog.timestamp.desc()).limit(20).all()
    db.close()
    
    text = f"📜 <b>ЛОГИ АККАУНТА: {account.phone}</b>\n\n"
    if not logs:
        text += "📭 Логов пока нет."
    else:
        for log in logs:
            time_str = log.timestamp.strftime("%d.%m %H:%M")
            action_text = {
                "start": "🚀 Запуск",
                "stop": "🛑 Остановка", 
                "send_success": "✅ Отправка успешна",
                "send_error": "❌ Ошибка отправки",
                "account_switch": "🔄 Смена аккаунта"
            }.get(log.action, log.action)
            details = ""
            if log.details:
                try:
                    details_data = json.loads(log.details)
                    if isinstance(details_data, dict):
                        if "chat" in details_data:
                            details = f" в {details_data['chat']}"
                        elif "error" in details_data:
                            details = f": {details_data['error'][:50]}"
                except:
                    pass
            text += f"{time_str} {action_text}{details}\n"
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="back_accounts"))
    
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_accounts")
async def back_accounts(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    await my_accs(c.message)

@dp.message(F.text == "➕ Добавить аккаунт")
async def add_acc_start(m: types.Message, state: FSMContext, user_id: int | None = None):
    uid = user_id if user_id is not None else m.from_user.id
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == uid).first()
    current_accounts = db.query(Account).filter(Account.owner_id == uid).count() if u else 0
    db.close()
    if u and u.is_banned:
        return await m.answer("⛔ Ваш доступ заблокирован. Обратитесь к администратору.", parse_mode="HTML")

    # Проверка лимита аккаунтов по плану
    plan = get_user_plan(u)
    plan_label = get_plan_label(plan, get_user_lang(uid))
    limit = get_user_subscription_limit(u)
    lang = get_user_lang(uid)
    if not has_active_subscription(uid):
        if lang == "ru":
            msg = (
                f"❌ Для добавления аккаунта нужна активная подписка.\n\nВаш план: {plan_label}\nЛимит: {limit} аккаунтов\nТекущих: {current_accounts}\n\nАктивируйте пробный период или выберите тариф."
            )
        elif lang == "uk":
            msg = (
                f"❌ Для додавання акаунту потрібна активна підписка.\n\nВаш план: {plan_label}\nЛіміт: {limit} акаунтів\nПоточних: {current_accounts}\n\nАктивуйте trial або оберіть тариф."
            )
        else:
            msg = (
                f"❌ Active subscription is required to add an account.\n\nYour plan: {plan_label}\nLimit: {limit} accounts\nCurrent: {current_accounts}\n\nActivate trial or choose a plan."
            )
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=("🗓️ Подписки" if lang == "ru" else ("🗓️ Підписки" if lang == "uk" else "🗓️ Subscriptions")), callback_data="subscription_menu"))
        kb.row(types.InlineKeyboardButton(text=("◀️ Главное меню" if lang == "ru" else ("◀️ Головне меню" if lang == "uk" else "◀️ Main menu")), callback_data="main_menu_inline"))
        await m.answer(msg, reply_markup=kb.as_markup(), parse_mode="HTML")
        return
    if current_accounts >= limit:
        msg = ("❌ <b>Лимит аккаунтов достигнут</b>\n\nВаш план: {plan_label}\nЛимит: {limit} аккаунтов\nТекущих: {current_accounts}\n\nОбновите подписку для большего лимита." if lang == "ru" else
               ("❌ <b>Account limit reached</b>\n\nYour plan: {plan_label}\nLimit: {limit} accounts\nCurrent: {current_accounts}\n\nUpgrade subscription for higher limit." if lang == "en" else
                "❌ <b>Ліміт акаунтів досягнуто</b>\n\nВаш план: {plan_label}\nЛіміт: {limit} акаунтів\nПоточних: {current_accounts}\n\nОновіть підписку для більшого ліміту."))
        msg = msg.format(plan_label=plan_label, limit=limit, current_accounts=current_accounts)
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=("🗓️ Подписки" if lang == "ru" else ("🗓️ Підписки" if lang == "uk" else "🗓️ Subscriptions")), callback_data="subscription_menu"))
        await m.answer(msg, reply_markup=kb.as_markup(), parse_mode="HTML")
        return

    await m.answer(
        "📞 <b>ПРИВЯЗКА АККАУНТА</b>\n\n"
        "Введите номер телефона.\n"
        "Пример: <code>+380631234567</code>", 
        reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)), parse_mode="HTML"
    )
    await state.set_state(UserStates.add_phone)

@dp.message(UserStates.add_phone)
async def process_phone(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    # Remove spaces and dashes, but keep only digits and + sign
    phone = m.text.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    
    # Ensure phone starts with + and has 10-15 digits (international standard)
    if not phone.startswith("+"):
        phone = "+" + phone
    
    # Validate phone number format: should be +XXXXXXXXXXXX (at least 10 digits)
    phone_digits = ''.join(c for c in phone if c.isdigit())
    if len(phone_digits) < 10 or len(phone_digits) > 15:
        error_msg = {
            "ru": "❌ <b>Ошибка:</b> Введите корректный номер телефона (например, +380123456789)",
            "uk": "❌ <b>Помилка:</b> Введіть коректний номер телефону (наприклад, +380123456789)",
            "en": "❌ <b>Error:</b> Please enter a valid phone number (e.g., +380123456789)"
        }[lang]
        return await m.answer(error_msg, reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
    
    sessions_dir = os.path.join(BASE_DIR, "sessions")
    if not os.path.exists(sessions_dir):
        os.makedirs(sessions_dir)

    path = os.path.join(sessions_dir, f"{m.from_user.id}_{phone.strip('+')}.session")
    client = TelegramClient(path, API_ID, API_HASH)
    await client.connect()
    
    try:
        sent = await client.send_code_request(phone)
        active_clients[m.from_user.id] = client
        await state.update_data(phone=phone, hash=sent.phone_code_hash, path=path)
        await m.answer(
            "📩 <b>Enter code from Telegram:</b>" if lang == "en" else ("📩 <b>Введіть код з Telegram:</b>" if lang == "uk" else "📩 <b>Введите код из Telegram:</b>"),
            parse_mode="HTML"
        )
        await state.set_state(UserStates.add_code)
    except Exception as e:
        await m.answer(f"❌ <b>Ошибка:</b> {html.escape(str(e))}", reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
        await client.disconnect()
        await state.clear()

@dp.message(UserStates.add_code)
async def process_code(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    client = active_clients.get(m.from_user.id)
    if not client:
        return await m.answer("❌ Session error. Start again." if lang == "en" else ("❌ Помилка сесії. Почніть заново." if lang == "uk" else "❌ Ошибка сессии. Начните заново."), reply_markup=get_user_kb(get_user_lang(m.from_user.id)))

    try:
        await client.sign_in(data['phone'], m.text.strip(), phone_code_hash=data['hash'])
        session_bytes = None
        try:
            with open(data['path'], 'rb') as f:
                session_bytes = f.read()
        except Exception as e:
            logging.error(f"Failed to read session file for account add: {e}")

        db = SessionLocal()
        account = Account(
            phone=data['phone'],
            session_file=data['path'],
            session_data=session_bytes,
            owner_id=m.from_user.id,
            approved=True
        )
        db.add(account)
        db.commit()
        db.refresh(account)
        db.close()
        
        await m.answer("✅ <b>ACCOUNT CONNECTED!</b>" if lang == "en" else ("✅ <b>АКАУНТ УСПІШНО ДОДАНО!</b>" if lang == "uk" else "✅ <b>АККАУНТ УСПЕШНО ДОБАВЛЕН!</b>"), reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
        await client.disconnect()
        if m.from_user.id in active_clients: del active_clients[m.from_user.id]
        await state.clear()

        # Личные данные аккаунта не пересылаем в админ-чат.
    except Exception as e:
        if "Two-step" in str(e) or "password" in str(e).lower():
            await m.answer(
                "🔐 <b>2FA ENABLED</b>\n\nEnter your account password:" if lang == "en" else ("🔐 <b>2FA УВІМКНЕНО</b>\n\nВведіть пароль від акаунта:" if lang == "uk" else "🔐 <b>2FA АКТИВИРОВАНА</b>\n\nВведите пароль от вашего аккаунта:"),
                reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)),
                parse_mode="HTML"
            )
            await state.update_data(code=m.text.strip())
            await state.set_state(UserStates.add_password)
        else:
            await m.answer(f"❌ <b>Ошибка:</b> {html.escape(str(e))}", reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
            await client.disconnect()
            if m.from_user.id in active_clients: del active_clients[m.from_user.id]
            await state.clear()

@dp.message(UserStates.add_password)
async def process_password(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    client = active_clients.get(m.from_user.id)
    if not client:
        return await m.answer("❌ Session error. Start again." if lang == "en" else ("❌ Помилка сесії. Почніть заново." if lang == "uk" else "❌ Ошибка сессии. Начните заново."), reply_markup=get_user_kb(get_user_lang(m.from_user.id)))

    try:
        await client.sign_in(password=m.text.strip())
        session_bytes = None
        try:
            with open(data['path'], 'rb') as f:
                session_bytes = f.read()
        except Exception as e:
            logging.error(f"Failed to read session file for account add: {e}")

        db = SessionLocal()
        account = Account(
            phone=data['phone'],
            session_file=data['path'],
            session_data=session_bytes,
            owner_id=m.from_user.id,
            approved=True
        )
        db.add(account)
        db.commit()
        db.refresh(account)
        db.close()
        
        await m.answer("✅ <b>ACCOUNT CONNECTED!</b>" if lang == "en" else ("✅ <b>АКАУНТ УСПІШНО ДОДАНО!</b>" if lang == "uk" else "✅ <b>АККАУНТ УСПЕШНО ДОБАВЛЕН!</b>"), reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
        await client.disconnect()
        if m.from_user.id in active_clients: del active_clients[m.from_user.id]
        await state.clear()

        # Личные данные аккаунта не пересылаем в админ-чат.
    except Exception as e:
        await m.answer(f"❌ <b>Ошибка пароля:</b> {html.escape(str(e))}", reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
        await client.disconnect()
        if m.from_user.id in active_clients: del active_clients[m.from_user.id]
        await state.clear()

@dp.message(F.text == "📊 Мои задачи")
async def view_tasks(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    if m.from_user.id in spam_tasks and not spam_tasks[m.from_user.id].done():
        await m.answer(
            ("📈 <b>TASK STATUS:</b>\n━━━━━━━━━━━━━━━━━━━━\n🟡 State: <b>In progress</b>\n⚙️ Bot is running in background.\n━━━━━━━━━━━━━━━━━━━━"
             if lang == "en" else
             ("📈 <b>СТАТУС ЗАВДАННЯ:</b>\n━━━━━━━━━━━━━━━━━━━━\n🟡 Стан: <b>В процесі</b>\n⚙️ Бот працює у фоновому режимі.\n━━━━━━━━━━━━━━━━━━━━"
              if lang == "uk" else
              "📈 <b>СТАТУС ЗАДАЧИ:</b>\n━━━━━━━━━━━━━━━━━━━━\n🟡 Состояние: <b>В процессе</b>\n⚙️ Бот работает в фоновом режиме.\n━━━━━━━━━━━━━━━━━━━━")),
            reply_markup=ReplyKeyboardBuilder().row(types.KeyboardButton(text=("🛑 Stop campaign" if lang == "en" else ("🛑 Зупинити розсилку" if lang == "uk" else "🛑 Остановить рассылку")))).as_markup(resize_keyboard=True),
            parse_mode="HTML"
        )
    else:
        if m.from_user.id in spam_tasks: 
            del spam_tasks[m.from_user.id]
        await m.answer(
            ("📭 <b>You have no active tasks.</b>\n\nTap \"📧 New campaign\" to create one or \"📁 My campaigns\" for saved."
             if lang == "en" else
             ("📭 <b>У вас немає активних задач.</b>\n\nНатисніть \"📧 Нова розсилка\" щоб створити нову або \"📁 Мої кампанії\" для збережених."
              if lang == "uk" else
              "📭 <b>У вас нет активных задач.</b>\n\n📧 Нажмите \"📧 Новая рассылка\" чтобы создать новую или \"📁 Мои кампании\" для сохраненных.")),
            parse_mode="HTML"
        )

@dp.message(lambda m: ui_match("my_campaigns", m.text))
async def my_campaigns(m: types.Message):
    """Показать список сохраненных кампаний"""
    lang = get_user_lang(m.from_user.id)
    db = SessionLocal()
    try:
        campaigns = db.query(Campaign).filter(Campaign.owner_id == m.from_user.id).all()
    except Exception as e:
        # Прод-совместимость: если ещё нет новых колонок, создаем и повторяем запрос.
        if ("last_run_at" in str(e).lower() or "total_runs" in str(e).lower() or 
            "avg_success_rate" in str(e).lower() or "parse_mode" in str(e).lower()) and "does not exist" in str(e).lower():
            db.close()
            ensure_campaigns_new_columns()
            db = SessionLocal()
            campaigns = db.query(Campaign).filter(Campaign.owner_id == m.from_user.id).all()
        elif "spent_usd" in str(e).lower() and "does not exist" in str(e).lower():
            db.close()
            ensure_campaigns_spent_column()
            db = SessionLocal()
            campaigns = db.query(Campaign).filter(Campaign.owner_id == m.from_user.id).all()
        else:
            db.close()
            logging.exception(f"[CAMPAIGN] Query failed for user={m.from_user.id}")
            raise
    finally:
        db.close()
    
    if not campaigns:
        logging.info(f"[CAMPAIGN] No saved campaigns found for user={m.from_user.id}")

    proxies = db.query(Proxy).filter(Proxy.owner_id == m.from_user.id).all()
    total_proxies = len(proxies)
    is_active = m.from_user.id in spam_tasks and not spam_tasks[m.from_user.id].done()
    total_clicks = sum(c.clicks for c in campaigns)
    total_sent = sum(c.successful_count for c in campaigns)
    runtime = spam_runtime_stats.get(m.from_user.id, {})
    last_wave_spent = float(runtime.get("last_wave_spent", 0.0))
    session_spent = float(runtime.get("session_spent", 0.0))

    activity_text = format_panel(
        "Current session activity" if lang == "en" else ("Поточна активність сесії" if lang == "uk" else "Текущая активность сессии"),
        [
            f"📡 {'Status' if lang == 'en' else ('Статус' if lang == 'uk' else 'Статус')}: <b>{('Active' if is_active else 'Not active') if lang == 'en' else (('Активна' if is_active else 'Не активна') if lang == 'uk' else ('Активна' if is_active else 'Не активна'))}</b>",
            f"✅ {('Successful sends' if lang == 'en' else ('Успішних відправок' if lang == 'uk' else 'Успешных отправок'))}: <b>{total_sent}</b>",
            f"👆 {('Link clicks' if lang == 'en' else ('Кліки по посиланню' if lang == 'uk' else 'Клики по ссылке'))}: <b>{total_clicks}</b>",
            f"🧳 {('Proxies' if lang == 'en' else ('Проксі' if lang == 'uk' else 'Прокси'))}: <b>{total_proxies}</b>",
        ]
    )

    activity_kb = InlineKeyboardBuilder()
    if is_active:
        activity_kb.row(types.InlineKeyboardButton(text=("🛑 Stop campaign" if lang == "en" else ("🛑 Зупинити розсилку" if lang == "uk" else "🛑 Остановить рассылку")), callback_data="stop_spam_from_campaigns"))
    else:
        activity_kb.row(types.InlineKeyboardButton(text=("🚀 Start all campaigns" if lang == "en" else ("🚀 Запустити всі розсилки" if lang == "uk" else "🚀 Запустить все рассылки")), callback_data="start_all_campaigns"))
    activity_kb.row(types.InlineKeyboardButton(text=ui_label(lang, "my_proxies"), callback_data="show_proxies"))

    await send_campaign_activity_card(m, activity_text, reply_markup=activity_kb.as_markup())

    if not campaigns:
        await m.answer(
            ("📭 You have no saved campaigns.\n\n📧 Create a new campaign and choose \"Save as campaign\"."
             if lang == "en" else
             ("📭 У вас немає збережених кампаній.\n\n📧 Створіть нову кампанію та оберіть «Зберегти як кампанію»."
              if lang == "uk" else
              "📭 У вас нет сохраненных кампаний.\n\n📧 Создайте новую кампанию через \"📧 Новая рассылка\" и выберите опцию \"💾 Сохранить как кампанию\".")),
            reply_markup=get_user_kb(lang),
            parse_mode="HTML"
        )
        return
    
    text = ("📁 <b>YOUR CAMPAIGNS:</b>\n\n" if lang == "en" else ("📁 <b>ВАШІ КАМПАНІЇ:</b>\n\n" if lang == "uk" else "📁 <b>ВАШ КАМПАНИИ:</b>\n\n"))
    kb = InlineKeyboardBuilder()
    
    for campaign in campaigns:
        created = campaign.created_at.strftime("%d.%m.%Y %H:%M") if campaign.created_at else "—"
        last_run = campaign.last_run_at.strftime("%d.%m.%Y %H:%M") if campaign.last_run_at else "—"
        success_rate = f"{campaign.avg_success_rate:.1f}%" if campaign.avg_success_rate else "—"
        text += (
            f"• {campaign.name}\n"
            f"  ├─ {('Created' if lang == 'en' else ('Створено' if lang == 'uk' else 'Создано'))}: {created}\n"
            f"  ├─ {('Last run' if lang == 'en' else ('Останній запуск' if lang == 'uk' else 'Последний запуск'))}: {last_run}\n"
            f"  ├─ {('Total runs' if lang == 'en' else ('Всього запусків' if lang == 'uk' else 'Всего запусков'))}: {campaign.total_runs}\n"
            f"  ├─ {('Success rate' if lang == 'en' else ('Відсоток успіху' if lang == 'uk' else 'Процент успеха'))}: {success_rate}\n"
            f"  ├─ {('Sent' if lang == 'en' else ('Надіслано' if lang == 'uk' else 'Отправлено'))}: {campaign.successful_count}/{campaign.successful_count + campaign.failed_count}\n"
            f"  ├─ {('Clicks' if lang == 'en' else ('Кліки' if lang == 'uk' else 'Клики'))}: {campaign.clicks}\n"
        )
        kb.row(types.InlineKeyboardButton(text=f"⚙️ {campaign.name}", callback_data=f"cam_{campaign.id}"))
    
    kb.row(types.InlineKeyboardButton(text=("➕ Create new" if lang == "en" else ("➕ Створити нову" if lang == "uk" else "➕ Создать новую")), callback_data="new_campaign"))
    
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "stop_spam_from_campaigns")
async def stop_spam_from_campaigns(c: types.CallbackQuery):
    task = spam_tasks.get(c.from_user.id)
    if task and not task.done():
        task.cancel()
        del spam_tasks[c.from_user.id]
        spam_runtime_stats.pop(c.from_user.id, None)
        await c.answer("🛑 Рассылка остановлена", show_alert=True)
    else:
        await c.answer("❌ Рассылка не действует", show_alert=True)

@dp.callback_query(F.data == "start_all_campaigns")
async def start_all_campaigns(c: types.CallbackQuery):
    """Запустить все кампании"""
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    campaigns = db.query(Campaign).filter(Campaign.owner_id == c.from_user.id).all()
    db.close()
    
    if not campaigns:
        return await c.answer("❌ Нет сохраненных кампаний", show_alert=True)
    
    # Пока запускаем первую кампанию (расширение для запуска всех в будущем)
    first_campaign = campaigns[0]
    await c.answer(f"🚀 Запуск первой кампании: {first_campaign.name}", show_alert=True)
    # Создаем искусственный callback для запуска
    fake_c = types.CallbackQuery(
        id=c.id,
        from_user=c.from_user,
        message=c.message,
        data=f"run_cam_{first_campaign.id}",
        chat_instance=c.chat_instance,
        inline_message_id=c.inline_message_id
    )
    await run_campaign_handler(fake_c)

@dp.callback_query(F.data.startswith("cam_"))
async def campaign_menu(c: types.CallbackQuery):
    """Меню управления кампанией"""
    campaign_id_str = c.data.split("_")[1]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Некорректный ID кампании", show_alert=True)
    campaign_id = int(campaign_id_str)
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    db.close()
    
    if not campaign or campaign.owner_id != c.from_user.id:
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🚀 Запустить", callback_data=f"run_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="➕ Добавить чаты", callback_data=f"addch_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="📊 Статистика", callback_data=f"stat_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="📜 Логи кампании", callback_data=f"logs_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="🛑 Остановить рассылку", callback_data="stop_spam_from_campaigns"))
    kb.row(types.InlineKeyboardButton(text="🗑️ Удалить", callback_data=f"del_cam_{campaign_id}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="back_campaigns"))
    
    # Determine display text
    if campaign.spam_type == "forward":
        try:
            forward_data = json.loads(campaign.text or "{}")
            display_text = f"📨 Forwarded message ({forward_data.get('text', '')[:50]}...)" if forward_data.get('text') else "📨 Forwarded message"
        except:
            display_text = "📨 Forwarded message"
    else:
        display_text = (campaign.text or '—')[:80]
    
    await c.message.edit_text(
        f"⚙️ <b>УПРАВЛЕНИЕ КАМПАНИЕЙ</b>\n\n"
        f"📌 Имя: <b>{campaign.name}</b>\n"
        f"📝 Текст: <code>{display_text}</code>\n"
        f"📧 Чатов: <b>{len(parse_campaign_chats(campaign.chats))}</b>\n"
        f"✅ Отправлено: <b>{campaign.successful_count}</b>\n"
        f"❌ Ошибка: <b>{campaign.failed_count}</b>\n"
        f"👆 Клики: <b>{campaign.clicks}</b>\n"
        f"",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.regexp(r"^run_cam_\d+$"))
async def run_campaign_handler(c: types.CallbackQuery):
    campaign_id_str = c.data.split("_")[2]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Некорректный ID кампании", show_alert=True)
    campaign_id = int(campaign_id_str)
    uid = c.from_user.id
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    accounts = db.query(Account).filter(Account.owner_id == uid).all()
    db.close()

    if not campaign or campaign.owner_id != uid:
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    if not user or user.is_banned:
        return await c.answer("⛔ Доступ ограничен", show_alert=True)

    chats = parse_campaign_chats(campaign.chats)
    if not chats:
        return await c.answer("❌ Нет чатов. Сначала отредактируйте кампанию.", show_alert=True)
    if not (campaign.text or "").strip():
        return await c.answer("❌ Пустой текст. Отредактируйте кампанию.", show_alert=True)
    if not accounts:
        return await c.answer("❌ Нет аккаунтов. Добавьте в «Мои аккаунты».", show_alert=True)

    available_accounts = []
    for a in accounts:
        session_path = ensure_account_session_file(a)
        if os.path.exists(session_path):
            available_accounts.append(a)
    if not available_accounts:
        return await c.answer("❌ Нет доступных сессий аккаунтов. Переавторизуйтесь.", show_alert=True)

    if not has_active_subscription(uid):
        return await c.answer(get_subscription_required_message(get_user_lang(uid)), show_alert=True)

    total_sends = len(chats)
    if uid in spam_tasks and not spam_tasks[uid].done():
        return await c.answer("Уже идёт рассылка. Остановите её сначала.", show_alert=True)

    if len(available_accounts) > 1:
        lang = get_user_lang(uid)
        text = (
            "Выберите аккаунт для запуска кампании:" if lang == "ru" else
            ("Оберіть акаунт для запуску кампанії:" if lang == "uk" else "Choose account for campaign launch:")
        )
        kb = InlineKeyboardBuilder()
        for a in available_accounts:
            proxy_flag = " 🧳" if a.proxy else ""
            kb.row(types.InlineKeyboardButton(
                text=f"📲 {a.phone}{proxy_flag}",
                callback_data=f"run_cam_one_{campaign_id}_{a.id}"
            ))
        kb.row(types.InlineKeyboardButton(
            text=("🔁 Все аккаунты" if lang == "ru" else ("🔁 Всі акаунти" if lang == "uk" else "🔁 All accounts")),
            callback_data=f"run_cam_all_{campaign_id}"
        ))
        kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"cam_{campaign_id}"))
        await c.answer()
        await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
        return

    acc = available_accounts[0]
    session_path = ensure_account_session_file(acc)
    if not os.path.exists(session_path):
        return await c.answer("❌ Сессия не найдена. Переавторизуйтесь.", show_alert=True)
    await c.answer("✅ Запускаю…", show_alert=False)
    spam_tasks[uid] = asyncio.create_task(
        run_spam_logic(
            uid,
            session_path,
            chats,
            campaign.text,
            campaign.interval_sec,
            photo=campaign.photo,
            campaign_id=campaign_id,
            spam_type=campaign.spam_type,
            account_id=acc.id,
            account_phone=acc.phone,
            account_proxy=acc.proxy,
            parse_mode=campaign.parse_mode,
        )
    )
    add_log(uid, f"Запуск кампании id={campaign_id}")

@dp.callback_query(F.data.regexp(r"^run_cam_one_\d+_\d+$"))
async def run_campaign_one_account(c: types.CallbackQuery):
    parts = c.data.split("_")
    if len(parts) != 5 or not parts[3].isdigit() or not parts[4].isdigit():
        return await c.answer("❌ Некорректные данные запуска", show_alert=True)
    campaign_id = int(parts[3])
    acc_id = int(parts[4])
    uid = c.from_user.id

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    account = db.query(Account).filter(Account.id == acc_id, Account.owner_id == uid).first()
    proxies = db.query(Proxy).filter(Proxy.owner_id == uid).all()
    db.close()

    if not campaign or campaign.owner_id != uid:
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    if not account:
        return await c.answer("❌ Аккаунт не найден", show_alert=True)
    if not user or user.is_banned:
        return await c.answer("⛔ Доступ ограничен", show_alert=True)

    chats = parse_campaign_chats(campaign.chats)
    if not chats:
        return await c.answer("❌ Нет чатов. Сначала отредактируйте кампанию.", show_alert=True)
    if not (campaign.text or "").strip():
        return await c.answer("❌ Пустой текст. Отредактируйте кампанию.", show_alert=True)

    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        return await c.answer("❌ Сессия не найдена. Переавторизуйтесь.", show_alert=True)

    if not account.proxy and proxies:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text="🚫 Запустить без прокси", callback_data=f"run_cam_one_direct_{campaign_id}_{acc_id}"))
        for proxy in proxies:
            kb.row(types.InlineKeyboardButton(
                text=f"🧳 {proxy.ip}:{proxy.port}",
                callback_data=f"run_cam_one_proxy_{campaign_id}_{acc_id}_{proxy.id}"
            ))
        kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"cam_{campaign_id}"))
        await c.answer()
        return await c.message.edit_text(
            "У этого аккаунта нет привязанного прокси. Выберите сохранённый прокси или запустите без него.",
            reply_markup=kb.as_markup(),
            parse_mode="HTML"
        )

    if not has_active_subscription(uid):
        return await c.answer(get_subscription_required_message(get_user_lang(uid)), show_alert=True)

    total_sends = len(chats)
    if uid in spam_tasks and not spam_tasks[uid].done():
        return await c.answer("Уже идёт рассылка. Остановите её сначала.", show_alert=True)

    await start_campaign_run(
        c,
        session_path,
        campaign,
        account,
        account.proxy
    )

@dp.callback_query(F.data.regexp(r"^run_cam_one_direct_\d+_\d+$"))
async def run_campaign_one_direct(c: types.CallbackQuery):
    parts = c.data.split("_")
    if len(parts) != 5 or not parts[3].isdigit() or not parts[4].isdigit():
        return await c.answer("❌ Некорректные данные запуска", show_alert=True)
    campaign_id = int(parts[3])
    acc_id = int(parts[4])
    uid = c.from_user.id

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    account = db.query(Account).filter(Account.id == acc_id, Account.owner_id == uid).first()
    db.close()

    if not campaign or campaign.owner_id != uid or not account:
        return await c.answer("❌ Данные неверны", show_alert=True)

    chats = parse_campaign_chats(campaign.chats)
    if not chats or not (campaign.text or "").strip():
        return await c.answer("❌ Невозможно запустить кампанию", show_alert=True)

    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        return await c.answer("❌ Сессия не найдена. Переавторизуйтесь.", show_alert=True)

    await start_campaign_run(c, session_path, campaign, account, None)

@dp.callback_query(F.data.regexp(r"^run_cam_one_proxy_\d+_\d+_\d+$"))
async def run_campaign_one_with_saved_proxy(c: types.CallbackQuery):
    parts = c.data.split("_")
    if len(parts) != 6 or not parts[3].isdigit() or not parts[4].isdigit() or not parts[5].isdigit():
        return await c.answer("❌ Некорректные данные запуска", show_alert=True)
    campaign_id = int(parts[3])
    acc_id = int(parts[4])
    proxy_id = int(parts[5])
    uid = c.from_user.id

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    account = db.query(Account).filter(Account.id == acc_id, Account.owner_id == uid).first()
    proxy = db.query(Proxy).filter(Proxy.id == proxy_id, Proxy.owner_id == uid).first()
    db.close()

    if not campaign or campaign.owner_id != uid or not account or not proxy:
        return await c.answer("❌ Данные неверны", show_alert=True)

    chats = parse_campaign_chats(campaign.chats)
    if not chats or not (campaign.text or "").strip():
        return await c.answer("❌ Невозможно запустить кампанию", show_alert=True)

    session_path = ensure_account_session_file(account)
    if not os.path.exists(session_path):
        return await c.answer("❌ Сессия не найдена. Переавторизуйтесь.", show_alert=True)

    proxy_string = format_proxy_string(proxy)
    await start_campaign_run(c, session_path, campaign, account, proxy_string)

async def start_campaign_run(c: types.CallbackQuery, session_path: str, campaign: Campaign, account: Account, account_proxy: str | None):
    uid = c.from_user.id
    if uid in spam_tasks and not spam_tasks[uid].done():
        return await c.answer("Уже идёт рассылка. Остановите её сначала.", show_alert=True)

    chats = parse_campaign_chats(campaign.chats)
    if not chats or not (campaign.text or "").strip():
        return await c.answer("❌ Невозможно запустить кампанию", show_alert=True)

    total_sends = len(chats)

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    db.close()

    if not user or user.is_banned:
        return await c.answer("⛔ Доступ ограничен", show_alert=True)
    if not has_active_subscription(uid):
        return await c.answer(get_subscription_required_message(get_user_lang(uid)), show_alert=True)

    await c.answer("✅ Запускаю…", show_alert=False)
    spam_tasks[uid] = asyncio.create_task(
        run_spam_logic(
            uid,
            session_path,
            chats,
            campaign.text,
            campaign.interval_sec,
            photo=campaign.photo,
            campaign_id=campaign.id,
            spam_type=campaign.spam_type,
            account_id=account.id,
            account_phone=account.phone,
            account_proxy=account_proxy,
            parse_mode=campaign.parse_mode,
        )
    )
    add_log(uid, f"Запуск кампании id={campaign.id} через аккаунт {account.phone}")

@dp.callback_query(F.data.regexp(r"^run_cam_all_\d+$"))
async def run_campaign_all_accounts(c: types.CallbackQuery, state: FSMContext):
    campaign_id_str = c.data.split("_")[3]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Некорректный ID кампании", show_alert=True)
    campaign_id = int(campaign_id_str)
    uid = c.from_user.id

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    accounts = db.query(Account).filter(Account.owner_id == uid).all()
    db.close()

    if not campaign or campaign.owner_id != uid:
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    if not accounts:
        return await c.answer("❌ Нет аккаунтов. Добавьте в «Мои аккаунты».", show_alert=True)
    if not user or user.is_banned:
        return await c.answer("⛔ Доступ ограничен", show_alert=True)

    available_accounts = []
    for a in accounts:
        session_path = ensure_account_session_file(a)
        if os.path.exists(session_path):
            available_accounts.append(a)
    if not available_accounts:
        return await c.answer("❌ Нет доступных сессий аккаунтов. Переавторизуйтесь.", show_alert=True)

    db = SessionLocal()
    proxies = db.query(Proxy).filter(Proxy.owner_id == uid).all()
    db.close()
    missing_accounts = [a for a in available_accounts if not a.proxy]

    chats = parse_campaign_chats(campaign.chats)
    if not chats:
        return await c.answer("❌ Нет чатов. Сначала отредактируйте кампанию.", show_alert=True)
    if not (campaign.text or "").strip():
        return await c.answer("❌ Пустой текст. Отредактируйте кампанию.", show_alert=True)

    if not has_active_subscription(uid):
        return await c.answer(get_subscription_required_message(get_user_lang(uid)), show_alert=True)

    total_sends = len(chats) * len(available_accounts)
    if uid in spam_tasks and not spam_tasks[uid].done():
        return await c.answer("Уже идёт рассылка. Остановите её сначала.", show_alert=True)

    if missing_accounts and proxies:
        await state.set_state(UserStates.select_all_proxies)
        await state.update_data({
            "campaign_id": campaign_id,
            "available_account_ids": [a.id for a in available_accounts],
            "missing_account_ids": [a.id for a in missing_accounts],
            "selected_proxies": {},
            "chats": chats,
            "text": campaign.text,
            "delay": campaign.interval_sec,
            "photo": campaign.photo,
            "spam_type": campaign.spam_type,
            "parse_mode": campaign.parse_mode,
        })
        await ask_proxy_for_missing_account(c, campaign_id, missing_accounts[0], proxies)
        return

    await c.answer("✅ Запускаю через все аккаунты…", show_alert=False)
    spam_tasks[uid] = asyncio.create_task(
        run_spam_logic_all_accounts(
            uid,
            available_accounts,
            chats,
            campaign.text,
            campaign.interval_sec,
            photo=campaign.photo,
            campaign_id=campaign_id,
            spam_type=campaign.spam_type,
            parse_mode=campaign.parse_mode,
        )
    )
    add_log(uid, f"Запуск кампании id={campaign_id} через все аккаунты")

async def ask_proxy_for_missing_account(c: types.CallbackQuery, campaign_id: int, account: Account, proxies: list[Proxy]):
    lang = get_user_lang(c.from_user.id)
    header = (
        "У этого аккаунта нет привязанного прокси. Выберите прокси для запуска:" if lang == "ru" else
        ("У цього акаунта немає прив'язаного проксі. Виберіть проксі для запуску:" if lang == "uk" else "This account has no linked proxy. Choose a proxy for launch:"))
    text = f"<b>{header}</b>\n\n📲 <code>{account.phone}</code>"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("🚫 Запустить без прокси" if lang == "ru" else ("🚫 Запустити без проксі" if lang == "uk" else "🚫 Run without proxy")), callback_data=f"run_all_proxy_choice_{campaign_id}_{account.id}_0"))
    for proxy in proxies:
        kb.row(types.InlineKeyboardButton(text=f"🧳 {proxy.ip}:{proxy.port}", callback_data=f"run_all_proxy_choice_{campaign_id}_{account.id}_{proxy.id}"))
    kb.row(types.InlineKeyboardButton(text=("❌ Отмена" if lang == "ru" else ("❌ Скасувати" if lang == "uk" else "❌ Cancel")), callback_data="close"))
    await c.answer()
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.regexp(r"^run_all_proxy_choice_\d+_\d+_\d+$"))
async def run_all_proxy_choice(c: types.CallbackQuery, state: FSMContext):
    parts = c.data.split("_")
    if len(parts) != 6 or not parts[3].isdigit() or not parts[4].isdigit() or not parts[5].isdigit():
        return await c.answer("❌ Некорректные данные", show_alert=True)

    campaign_id = int(parts[3])
    account_id = int(parts[4])
    proxy_id = int(parts[5])
    data = await state.get_data()
    if data.get("campaign_id") != campaign_id or state.state != UserStates.select_all_proxies:
        await state.clear()
        return await c.answer("❌ Сессия выбора прокси устарела", show_alert=True)

    selected_proxies = data.get("selected_proxies", {}) or {}
    if proxy_id == 0:
        selected_proxies[str(account_id)] = None
    else:
        db = SessionLocal()
        proxy = db.query(Proxy).filter(Proxy.id == proxy_id, Proxy.owner_id == c.from_user.id).first()
        db.close()
        if not proxy:
            return await c.answer("❌ Прокси не найден", show_alert=True)
        selected_proxies[str(account_id)] = format_proxy_string(proxy)

    await state.update_data(selected_proxies=selected_proxies)
    missing_ids = data.get("missing_account_ids", [])
    next_index = missing_ids.index(account_id) + 1 if account_id in missing_ids else len(missing_ids)

    if next_index < len(missing_ids):
        next_account_id = missing_ids[next_index]
        db = SessionLocal()
        next_account = db.query(Account).filter(Account.id == next_account_id, Account.owner_id == c.from_user.id).first()
        proxies = db.query(Proxy).filter(Proxy.owner_id == c.from_user.id).all()
        db.close()
        if not next_account:
            await state.clear()
            return await c.answer("❌ Аккаунт не найден", show_alert=True)
        await ask_proxy_for_missing_account(c, campaign_id, next_account, proxies)
        return

    # Все прописи выбраны, запускаем рассылку
    available_ids = data.get("available_account_ids", [])
    db = SessionLocal()
    accounts = db.query(Account).filter(Account.id.in_(available_ids), Account.owner_id == c.from_user.id).all()
    chats = data.get("chats", [])
    text = data.get("text", "")
    delay = data.get("delay", 0)
    photo = data.get("photo")
    spam_type = data.get("spam_type", "simple")
    parse_mode = data.get("parse_mode")
    db.close()
    await state.clear()

    await c.answer("✅ Запускаю через все аккаунты…", show_alert=False)
    spam_tasks[c.from_user.id] = asyncio.create_task(
        run_spam_logic_all_accounts(
            c.from_user.id,
            accounts,
            chats,
            text,
            delay,
            photo=photo,
            campaign_id=campaign_id,
            spam_type=spam_type,
            parse_mode=parse_mode,
            account_proxies=selected_proxies,
        )
    )
    add_log(c.from_user.id, f"Запуск кампании id={campaign_id} через все аккаунты с выбором прокси")

@dp.callback_query(F.data.startswith("addch_cam_"))
async def add_chats_to_campaign_start(c: types.CallbackQuery, state: FSMContext):
    campaign_id_str = c.data.split("_")[2]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Некорректный ID кампании", show_alert=True)
    campaign_id = int(campaign_id_str)
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    db.close()
    if not campaign or campaign.owner_id != c.from_user.id:
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    await state.update_data(add_campaign_id=campaign_id)
    await state.set_state(UserStates.add_campaign_chats)
    await c.answer()
    await c.message.answer(
        "➕ <b>Добавление чатов в кампанию</b>\n\n"
        "Отправьте:\n"
        "• список текстом (каждый чат с новой строки),\n"
        "• или файл <code>.txt/.csv</code>,\n"
        "• или <code>.zip</code> с такими файлами.\n\n"
        "Новые чаты добавятся без остановки активной кампании.",
        reply_markup=get_cancel_kb(get_user_lang(c.from_user.id)),
        parse_mode="HTML"
    )

@dp.message(UserStates.add_campaign_chats, F.content_type == "text")
async def add_chats_to_campaign_text(m: types.Message, state: FSMContext):
    chats = normalize_chat_lines((m.text or "").splitlines())
    if not chats:
        return await m.answer("❌ Не найдено чатов в сообщении.", parse_mode="HTML")
    await apply_campaign_chat_append(m, state, chats)

@dp.message(UserStates.add_campaign_chats, F.content_type == "document")
async def add_chats_to_campaign_file(m: types.Message, state: FSMContext):
    doc = m.document
    if not doc:
        return await m.answer("❌ Файл не получен.", parse_mode="HTML")
    name = (doc.file_name or "").lower()
    if not (name.endswith(".txt") or name.endswith(".csv") or name.endswith(".zip")):
        return await m.answer("❌ Поддерживаются только .txt/.csv/.zip", parse_mode="HTML")
    chats = await read_uploaded_chat_list(doc)
    if not chats:
        return await m.answer("❌ Не удалось прочитать чаты из файла.", parse_mode="HTML")
    await apply_campaign_chat_append(m, state, chats)

async def apply_campaign_chat_append(m: types.Message, state: FSMContext, new_chats: list[str]):
    data = await state.get_data()
    campaign_id = data.get("add_campaign_id")
    if not campaign_id:
        await state.clear()
        return await m.answer("❌ Сессия обновления кампании истекла.", reply_markup=get_user_kb(get_user_lang(m.from_user.id)))

    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign or campaign.owner_id != m.from_user.id:
        db.close()
        await state.clear()
        return await m.answer("❌ Кампания не найдена.", reply_markup=get_user_kb(get_user_lang(m.from_user.id)))

    old_chats = parse_campaign_chats(campaign.chats)
    merged = normalize_chat_lines(old_chats + new_chats)
    added_count = max(0, len(merged) - len(old_chats))
    campaign.chats = json.dumps(merged, ensure_ascii=False)
    db.commit()
    db.close()

    runtime = spam_runtime_stats.get(m.from_user.id)
    live_applied = False
    if runtime and runtime.get("active_campaign_id") == campaign_id:
        live_ref = runtime.get("active_chats_ref")
        if isinstance(live_ref, list):
            live_ref[:] = merged
            live_applied = True

    await m.answer(
        f"✅ Добавлено чатов: <b>{added_count}</b>\n"
        f"📦 Итого в кампании: <b>{len(merged)}</b>\n"
        f"{'🔄 <b>Активная рассылка обновлена: новые чаты применены в реальном времени.</b>' if live_applied else 'ℹ️ Изменения применятся при следующем запуске кампании.'}",
        reply_markup=get_user_kb(get_user_lang(m.from_user.id)),
        parse_mode="HTML"
    )
    await state.clear()

@dp.callback_query(F.data.startswith("edit_cam_"))
async def edit_campaign_start(c: types.CallbackQuery, state: FSMContext):
    lang = get_user_lang(c.from_user.id)
    campaign_id = int(c.data.split("_")[2])
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    db.close()
    if not campaign or campaign.owner_id != c.from_user.id:
        return await c.answer("❌ Campaign not found" if lang == "en" else ("❌ Кампанію не знайдено" if lang == "uk" else "❌ Кампания не найдена"), show_alert=True)
    await c.answer()
    await state.update_data(edit_campaign_id=campaign_id)
    await state.set_state(UserStates.edit_campaign_text)
    await c.message.answer(
        "✏️ <b>Edit campaign</b>\n\nEnter new campaign text:" if lang == "en" else ("✏️ <b>Редагування кампанії</b>\n\nВведіть новий текст розсилки:" if lang == "uk" else "✏️ <b>Редактирование кампании</b>\n\nВведите новый текст рассылки:"),
        reply_markup=get_cancel_kb(get_user_lang(c.from_user.id)),
        parse_mode="HTML"
    )

@dp.message(UserStates.edit_campaign_text)
async def edit_campaign_text_get(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    await state.update_data(edit_new_text=m.text)
    await m.answer("🔗 Enter chat list (one per line):" if lang == "en" else ("🔗 Введіть список чатів (кожен з нового рядка):" if lang == "uk" else "🔗 Введите список чатов (каждый с новой строки):"), parse_mode="HTML")
    await state.set_state(UserStates.edit_campaign_chats)

@dp.message(UserStates.edit_campaign_chats)
async def edit_campaign_chats_save(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    cid = data.get("edit_campaign_id")
    txt = data.get("edit_new_text")
    if not cid or txt is None:
        await state.clear()
        return await m.answer("❌ Session expired." if lang == "en" else ("❌ Сесію скинуто." if lang == "uk" else "❌ Сессия сброшена."), reply_markup=get_user_kb(get_user_lang(m.from_user.id)))
    lines = [x.strip() for x in m.text.splitlines() if x.strip()]
    if not lines:
        return await m.answer("❌ At least one chat is required." if lang == "en" else ("❌ Потрібен хоча б один чат." if lang == "uk" else "❌ Нужен хотя бы один чат."), parse_mode="HTML")
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == cid).first()
    if not campaign or campaign.owner_id != m.from_user.id:
        db.close()
        await state.clear()
        return await m.answer("❌ Campaign not found." if lang == "en" else ("❌ Кампанію не знайдено." if lang == "uk" else "❌ Кампания не найдена."), reply_markup=get_user_kb(get_user_lang(m.from_user.id)))
    campaign.text = txt
    campaign.chats = json.dumps(lines, ensure_ascii=False)
    db.commit()
    db.close()
    await m.answer("✅ Campaign updated." if lang == "en" else ("✅ Кампанію оновлено." if lang == "uk" else "✅ Кампания обновлена."), reply_markup=get_user_kb(get_user_lang(m.from_user.id)))
    await state.clear()

@dp.callback_query(F.data.startswith("stat_cam_"))
async def stat_campaign(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id)
    campaign_id = int(c.data.split("_")[2])
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    db.close()
    if not campaign or campaign.owner_id != c.from_user.id:
        return await c.answer("❌ Access denied" if lang == "en" else ("❌ Немає доступу" if lang == "uk" else "❌ Нет доступа"), show_alert=True)
    n_chats = len(parse_campaign_chats(campaign.chats))
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data=f"cam_{campaign_id}"))
    await c.answer()
    await c.message.edit_text(
        format_panel(
            (f"Statistics: {campaign.name}" if lang == "en" else (f"Статистика: {campaign.name}" if lang == "uk" else f"Статистика: {campaign.name}")),
            [
                f"📧 {('Chats in list' if lang == 'en' else ('Чатів у списку' if lang == 'uk' else 'Чатов в списке'))}: <b>{n_chats}</b>",
                f"✅ {('Sent' if lang == 'en' else ('Надіслано' if lang == 'uk' else 'Отправлено'))}: <b>{campaign.successful_count}</b>",
                f"❌ {('Failed' if lang == 'en' else ('Помилки' if lang == 'uk' else 'Ошибка'))}: <b>{campaign.failed_count}</b>",
                f"👆 {('Clicks' if lang == 'en' else ('Кліки' if lang == 'uk' else 'Клики'))}: <b>{campaign.clicks}</b>",
                # campaign cost is covered by subscription, so per-campaign spend is not shown
            ]
        ),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("logs_cam_"))
async def logs_campaign(c: types.CallbackQuery):
    """Показать логи кампании"""
    lang = get_user_lang(c.from_user.id)
    campaign_id_str = c.data.split("_")[2]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Некорректный ID кампании", show_alert=True)
    campaign_id = int(campaign_id_str)
    
    db = SessionLocal()
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign or campaign.owner_id != c.from_user.id:
        db.close()
        return await c.answer("❌ Кампания не найдена", show_alert=True)
    
    logs = db.query(CampaignLog).filter(CampaignLog.campaign_id == campaign_id).order_by(CampaignLog.timestamp.desc()).limit(20).all()
    db.close()
    
    text = f"📜 <b>ЛОГИ КАМПАНИИ: {campaign.name}</b>\n\n"
    if not logs:
        text += "📭 Логов пока нет."
    else:
        for log in logs:
            time_str = log.timestamp.strftime("%d.%m %H:%M")
            action_text = {
                "start": "🚀 Запуск",
                "stop": "🛑 Остановка", 
                "send_success": "✅ Отправка успешна",
                "send_error": "❌ Ошибка отправки",
                "account_switch": "🔄 Смена аккаунта"
            }.get(log.action, log.action)
            details = ""
            if log.details:
                try:
                    details_data = json.loads(log.details)
                    if isinstance(details_data, dict):
                        parts = []
                        if "chat" in details_data:
                            parts.append(f"в {details_data['chat']}")
                        if details_data.get("chat_id"):
                            parts.append(f"id={details_data['chat_id']}")
                        if details_data.get("account_phone"):
                            parts.append(f"номер={details_data['account_phone']}")
                        if details_data.get("spam_type"):
                            parts.append(f"тип={details_data['spam_type']}")
                        if details_data.get("error"):
                            parts.append(details_data["error"][:80])
                        if parts:
                            details = ": " + ", ".join(parts)
                except:
                    pass
            text += f"{time_str} {action_text}{details}\n"
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"cam_{campaign_id}"))
    
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "new_campaign")
async def new_campaign_cb(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id)
    has_sub, err_msg = await check_plan_limit(c.from_user.id, lang)
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        await c.message.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
        await c.answer()
        return
    await c.answer()
    await c.message.answer(
        (
            "➕ <b>New campaign</b>\n\nTap \"New campaign\" in menu and choose \"Save as campaign\" at the end."
            if lang == "en" else
            ("➕ <b>Нова кампанія</b>\n\nНатисніть «Нова розсилка» в меню нижче та в кінці оберіть «Зберегти як кампанію»."
             if lang == "uk" else
             "➕ <b>Новая кампания</b>\n\nНажмите «Новая рассылка» в меню ниже и в конце выберите «Сохранить как кампанию».")
        ),
        reply_markup=get_user_kb(get_user_lang(c.from_user.id)),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("del_cam_"))
async def delete_campaign(c: types.CallbackQuery):
    """Удалить кампанию"""
    lang = get_user_lang(c.from_user.id)
    campaign_id_str = c.data.split("_")[2]
    if not campaign_id_str.isdigit():
        return await c.answer("❌ Invalid campaign ID" if lang == "en" else ("❌ Некоректний ID кампанії" if lang == "uk" else "❌ Некорректный ID кампании"), show_alert=True)
    campaign_id = int(campaign_id_str)
    db = SessionLocal()
    camp = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not camp or camp.owner_id != c.from_user.id:
        db.close()
        return await c.answer("❌ Access denied" if lang == "en" else ("❌ Немає доступу" if lang == "uk" else "❌ Нет доступа"), show_alert=True)
    db.query(CampaignLog).filter(CampaignLog.campaign_id == campaign_id).delete()
    db.query(Campaign).filter(Campaign.id == campaign_id).delete()
    db.commit()
    db.close()

    await c.answer("✅ Campaign deleted" if lang == "en" else ("✅ Кампанію видалено" if lang == "uk" else "✅ Кампания удалена"), show_alert=True)

    db = SessionLocal()
    campaigns = db.query(Campaign).filter(Campaign.owner_id == c.from_user.id).all()
    db.close()
    kb = InlineKeyboardBuilder()
    lang = get_user_lang(c.from_user.id)
    if not campaigns:
        text = "📭 You have no saved campaigns." if lang == "en" else ("📭 У вас немає збережених кампаній." if lang == "uk" else "📭 У вас нет сохраненных кампаний.")
        kb.row(types.InlineKeyboardButton(text=("➕ Create new" if lang == "en" else ("➕ Створити нову" if lang == "uk" else "➕ Создать новую")), callback_data="new_campaign"))
    else:
        text = "📁 <b>YOUR CAMPAIGNS:</b>\n\n" if lang == "en" else ("📁 <b>ВАШІ КАМПАНІЇ:</b>\n\n" if lang == "uk" else "📁 <b>ВАШ КАМПАНИИ:</b>\n\n")
        for camp in campaigns[:10]:
            text += f"• {camp.name}\n"
        for camp in campaigns[:10]:
            kb.row(types.InlineKeyboardButton(text=f"⚙️ {camp.name[:20]}", callback_data=f"cam_{camp.id}"))
        kb.row(types.InlineKeyboardButton(text=("➕ Create new" if lang == "en" else ("➕ Створити нову" if lang == "uk" else "➕ Создать новую")), callback_data="new_campaign"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "back_campaigns")
async def back_campaigns(callback: types.CallbackQuery):
    """Вернуться к списку кампаний"""
    db = SessionLocal()
    campaigns = db.query(Campaign).filter(Campaign.owner_id == callback.from_user.id).all()
    db.close()

    kb = InlineKeyboardBuilder()
    lang = get_user_lang(callback.from_user.id)
    if not campaigns:
        text = "📭 You have no saved campaigns." if lang == "en" else ("📭 У вас немає збережених кампаній." if lang == "uk" else "📭 У вас нет сохраненных кампаний.")
        kb.row(types.InlineKeyboardButton(text=("➕ Create new" if lang == "en" else ("➕ Створити нову" if lang == "uk" else "➕ Создать новую")), callback_data="new_campaign"))
    else:
        text = "📁 <b>YOUR CAMPAIGNS:</b>\n\n" if lang == "en" else ("📁 <b>ВАШІ КАМПАНІЇ:</b>\n\n" if lang == "uk" else "📁 <b>ВАШ КАМПАНИИ:</b>\n\n")
        for camp in campaigns[:10]:
            text += f"• {camp.name}\n"
        for camp in campaigns[:10]:
            kb.row(types.InlineKeyboardButton(text=f"⚙️ {camp.name[:20]}", callback_data=f"cam_{camp.id}"))
        kb.row(types.InlineKeyboardButton(text=("➕ Create new" if lang == "en" else ("➕ Створити нову" if lang == "uk" else "➕ Создать новую")), callback_data="new_campaign"))

    await callback.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.message(lambda m: ui_match("new_campaign", m.text) or (m.text or "").strip() in ("📧 Новая рассылка", "Новая рассылка"))
async def spam_start_cmd(m: types.Message, state: FSMContext):
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == m.from_user.id).first()
    lang = get_user_lang(m.from_user.id)
    if not u:
        db.close()
        return await m.answer("❌ <b>Error:</b> User not found." if lang == "en" else ("❌ <b>Помилка:</b> Користувача не знайдено." if lang == "uk" else "❌ <b>Ошибка:</b> Пользователь не найден."), parse_mode="HTML")

    if u.is_banned:
        db.close()
        return await m.answer("⛔ Access blocked. Contact admin." if lang == "en" else ("⛔ Ваш доступ заблоковано. Зверніться до адміністратора." if lang == "uk" else "⛔ Ваш доступ заблокирован. Обратитесь к администратору."), parse_mode="HTML")

    approved_acc = db.query(Account).filter(Account.owner_id == m.from_user.id).first()
    if not approved_acc:
        db.close()
        return await m.answer(
            ("❌ <b>NO ACCOUNTS</b>\n\n➕ Add an account first in \"My accounts\"."
             if lang == "en" else
             ("❌ <b>НЕМАЄ АКАУНТІВ</b>\n\n➕ Спочатку додайте акаунт у розділі «Мої акаунти»."
              if lang == "uk" else
              "❌ <b>НЕТ АККАУНТОВ</b>\n\n➕ Сначала добавьте аккаунт в разделе \"➕ Добавить аккаунт\".")),
            parse_mode="HTML"
        )
    
    db.close()
    await m.answer(
        ("📝 <b>Enter message text:</b>\n\nWrite your text as you want it to appear in the send. Use paragraphs, line breaks and formatting like *bold*, __bold__ or <b>bold</b>." if lang == "en" else ("📝 <b>Введіть текст повідомлення:</b>\n\nНапишіть текст так, як він має виглядати у розсилці. Використовуйте абзаци, перенос рядка та форматування: *жирний*, __жирний__ або <b>жирний</b>." if lang == "uk" else "📝 <b>Введите текст сообщения:</b>\n\nНапишите текст так, как он должен выглядеть в рассылке. Используйте абзацы, перенос строки и форматирование: *жирный*, __жирный__ или <b>жирный</b>.")),
        reply_markup=get_cancel_kb(lang), parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_text)

@dp.message(lambda m: ui_match("forward_message", m.text))
async def forward_message_cmd(m: types.Message, state: FSMContext):
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == m.from_user.id).first()
    lang = get_user_lang(m.from_user.id)
    if not u:
        db.close()
        return await m.answer("❌ <b>Error:</b> User not found." if lang == "en" else ("❌ <b>Помилка:</b> Користувача не знайдено." if lang == "uk" else "❌ <b>Ошибка:</b> Пользователь не найден."), parse_mode="HTML")

    if u.is_banned:
        db.close()
        return await m.answer("⛔ Access blocked. Contact admin." if lang == "en" else ("⛔ Ваш доступ заблоковано. Зверніться до адміністратора." if lang == "uk" else "⛔ Ваш доступ заблокирован. Обратитесь к администратору."), parse_mode="HTML")

    approved_acc = db.query(Account).filter(Account.owner_id == m.from_user.id).first()
    if not approved_acc:
        db.close()
        return await m.answer(
            ("❌ <b>NO ACCOUNTS</b>\n\n➕ Add an account first in \"My accounts\"."
             if lang == "en" else
             ("❌ <b>НЕМАЄ АКАУНТІВ</b>\n\n➕ Спочатку додайте акаунт у розділі «Мої акаунти»."
              if lang == "uk" else
              "❌ <b>НЕТ АККАУНТОВ</b>\n\n➕ Сначала добавьте аккаунт в разделе \"➕ Добавить аккаунт\".")),
            parse_mode="HTML"
        )
    
    db.close()
    await m.answer(
        ("📨 <b>Forward a message:</b>\n\nForward any message here to create a campaign with it." if lang == "en" else ("📨 <b>Перешліть повідомлення:</b>\n\nПерешліть будь-яке повідомлення сюди, щоб створити кампанію з ним." if lang == "uk" else "📨 <b>Перешлите сообщение:</b>\n\nПерешлите любое сообщение сюда, чтобы создать кампанию с ним.")),
        reply_markup=get_cancel_kb(lang), parse_mode="HTML"
    )
    await state.set_state(UserStates.forward_message)

@dp.message(UserStates.forward_message)
async def forward_message_receive(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    source_chat_id = None
    source_message_id = None
    source_chat = None
    source_chat_type = None

    if getattr(m, 'forward_from_message_id', None):
        source_message_id = m.forward_from_message_id

    if getattr(m, 'forward_from_chat', None):
        source_chat = m.forward_from_chat
    elif getattr(m, 'forward_from', None):
        source_chat = m.forward_from
    elif getattr(m, 'forward_sender_name', None):
        source_chat = m.forward_sender_name

    if source_chat is not None:
        source_chat_type = getattr(source_chat, 'type', None)
        if source_chat_type:
            source_chat_type = str(source_chat_type)
        if hasattr(source_chat, 'id') and source_chat.id is not None:
            source_chat_id = source_chat.id
        elif hasattr(source_chat, 'username') and source_chat.username:
            source_chat_id = source_chat.username
        else:
            source_chat_id = str(source_chat)

    if not source_chat_id or not source_message_id:
        return await m.answer(
            ("❌ Please forward a message." if lang == "en" else ("❌ Перешліть повідомлення." if lang == "uk" else "❌ Перешлите сообщение.")),
            parse_mode="HTML"
        )

    # Create campaign with forwarded message
    db = SessionLocal()
    u = db.query(User).filter(User.user_id == m.from_user.id).first()
    if not u:
        db.close()
        return

    # Generate campaign name
    campaign_name = f"Forwarded_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    
    # Save the forwarded message data
    forward_data = {
        "source_chat_id": source_chat_id,
        "source_message_id": source_message_id,
        "source_chat_type": source_chat_type,
        "forward_origin": m.forward_origin.to_dict() if hasattr(m, 'forward_origin') and hasattr(m.forward_origin, 'to_dict') else str(getattr(m, 'forward_origin', '')),
        "text": m.text or m.caption or "",
        "entities": [e.to_dict() for e in (m.entities or [])] if m.entities else [],
        "caption_entities": [e.to_dict() for e in (m.caption_entities or [])] if m.caption_entities else [],
    }
    
    # Check if there's media
    media_type = None
    media_file_id = None
    if m.photo:
        media_type = "photo"
        media_file_id = m.photo[-1].file_id
    elif m.video:
        media_type = "video"
        media_file_id = m.video.file_id
    elif m.document:
        media_type = "document"
        media_file_id = m.document.file_id
    elif m.audio:
        media_type = "audio"
        media_file_id = m.audio.file_id
    elif m.voice:
        media_type = "voice"
        media_file_id = m.voice.file_id
    elif m.animation:
        media_type = "animation"
        media_file_id = m.animation.file_id
    elif m.sticker:
        media_type = "sticker"
        media_file_id = m.sticker.file_id

    if media_type:
        forward_data["media_type"] = media_type
        forward_data["media_file_id"] = media_file_id

    # Create campaign
    campaign = Campaign(
        owner_id=u.user_id,
        name=campaign_name,
        text=json.dumps(forward_data, ensure_ascii=False),
        chats="[]",  # Empty chats list initially
        spam_type="forward",
        interval_sec=DEFAULT_CAMPAIGN_INTERVAL_SEC
    )
    db.add(campaign)
    db.commit()
    db.close()

    await state.clear()
    await m.answer(
        (f"✅ <b>Campaign created!</b>\n\n📧 Name: {campaign_name}\n\nNow you can add chats and start the campaign from \"My campaigns\"." if lang == "en" else (f"✅ <b>Кампанія створена!</b>\n\n📧 Назва: {campaign_name}\n\nТепер ви можете додати чати та запустити кампанію з «Мої кампанії»." if lang == "uk" else f"✅ <b>Кампания создана!</b>\n\n📧 Название: {campaign_name}\n\nТеперь вы можете добавить чаты и запустить кампанию из \"Мои кампании\".")),
        reply_markup=get_tools_menu_kb(lang), parse_mode="HTML"
    )

@dp.message(UserStates.spam_text)
async def spam_text_receive(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    text = (m.text or "").strip()
    if not text:
        return await m.answer(
            ("❌ Please enter the message text." if lang == "en" else ("❌ Введіть текст повідомлення." if lang == "uk" else "❌ Введите текст сообщения.")),
            parse_mode="HTML"
        )

    await state.update_data(txt=text)
    await m.answer(
        ("📥 <b>Теперь отправьте список чатов:</b>\nОдин чат/канал на строку, или отправьте файл .txt/.csv." if lang == "en" else ("📥 <b>Тепер надішліть список чатів:</b>\nОдин чат/канал на рядок, або надішліть файл .txt/.csv." if lang == "uk" else "📥 <b>Теперь отправьте список чатов:</b>\nОдин чат/канал на строку, или отправьте файл .txt/.csv.")),
        reply_markup=get_cancel_kb(lang),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_chats)

def get_neuro_comment_menu_kb(lang: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("➕ New setup" if lang == "en" else ("➕ Нова настройка" if lang == "uk" else "➕ Новая настройка")), callback_data="neuro_new"))
    kb.row(types.InlineKeyboardButton(text=("⚙️ My settings" if lang == "en" else ("⚙️ Мої налаштування" if lang == "uk" else "⚙️ Мои настройки")), callback_data="neuro_my_settings"))
    kb.row(types.InlineKeyboardButton(text=("🧹 Disable all" if lang == "en" else ("🧹 Вимкнути всі" if lang == "uk" else "🧹 Отключить всё")), callback_data="neuro_disable_all"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="neuro_back"))
    return kb.as_markup()

@dp.message(lambda m: ui_match("neuro_comment", m.text))
async def neuro_comment_start(m: types.Message, state: FSMContext):
    await state.clear()
    lang = get_user_lang(m.from_user.id)
    has_sub, err_msg = await check_plan_access(m.from_user.id, lang, "neuro_comment")
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        return await m.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    plan_summary = get_user_plan_summary(user, lang)
    approved_acc = db.query(Account).filter(Account.owner_id == m.from_user.id).first()
    db.close()
    if not approved_acc:
        return await m.answer(
            ("❌ <b>NO ACCOUNTS</b>\n\n➕ Add an account first in \"My accounts\"." if lang == "en" else ("❌ <b>НЕМАЄ АКАУНТІВ</b>\n\n➕ Спочатку додайте акаунт у розділі «Мої акаунти»." if lang == "uk" else "❌ <b>НЕТ АККАУНТОВ</b>\n\n➕ Сначала добавьте аккаунт в разделе \"➕ Добавить аккаунт\".")),
            reply_markup=get_user_kb(lang),
            parse_mode="HTML"
        )

    await m.answer(
        f"{plan_summary}\n\n" +
        ("🧠 <b>Neuro-commenting menu</b>\n\nChoose an action:" if lang == "en" else ("🧠 <b>Меню нейрокоментингу</b>\n\nОберіть дію:" if lang == "uk" else "🧠 <b>Меню нейрокомментинга</b>\n\nВыберите действие:")),
        reply_markup=get_neuro_comment_menu_kb(lang),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "neuro_new")
async def neuro_comment_new(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    text = (
        "🧠 <b>Enter your neuro-comment prompt:</b>\n\nWrite the prompt or text that will be used for comments." if lang == "en" else
        ("🧠 <b>Введіть промт для нейрокоментаря:</b>\n\nНапишіть промт або текст, який буде використовуватися для коментарів." if lang == "uk" else "🧠 <b>Введите промт для нейрокомментария:</b>\n\nНапишите промт или текст, который будет использоваться для комментариев."))
    try:
        await c.message.edit_text(text, reply_markup=get_cancel_kb(lang), parse_mode="HTML")
    except Exception:
        await c.message.answer(text, reply_markup=get_cancel_kb(lang), parse_mode="HTML")
    await state.set_state(UserStates.neuro_comment_prompt)

@dp.callback_query(lambda c: c.data == "neuro_my_settings")
async def neuro_comment_my_settings(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    settings = db.query(CommentSpam).filter(CommentSpam.owner_id == c.from_user.id).all()
    if not settings:
        db.close()
        await c.message.edit_text(
            ("📭 You have no neuro-comment settings yet. Create a new one." if lang == "en" else ("📭 У вас ще немає налаштувань нейрокоментарів. Створіть нову." if lang == "uk" else "📭 У вас ещё нет настроек нейрокомментариев. Создайте новую.")),
            reply_markup=get_neuro_comment_menu_kb(lang),
            parse_mode="HTML"
        )
        return

    text = ("📄 <b>Your neuro-comment settings:</b>" if lang == "en" else ("📄 <b>Ваші налаштування нейрокоментарів:</b>" if lang == "uk" else "📄 <b>Ваши настройки нейрокомментариев:</b>")) + "\n\n"
    kb = InlineKeyboardBuilder()
    for setting in settings:
        channel = db.query(FoundChannel).filter(FoundChannel.channel_id == setting.channel_id).first()
        if channel:
            channel_name = channel.title or getattr(channel, 'username', None) or str(setting.channel_id)
        else:
            channel_name = str(setting.channel_id)
        account_name = None
        if setting.account_id:
            account = db.query(Account).filter(Account.id == setting.account_id).first()
            if account:
                account_name = getattr(account, 'phone', None) or f"ID {account.id}"
        status = ("✅ Active" if lang == "en" else ("✅ Активно" if lang == "uk" else "✅ Активно")) if setting.active else ("⏸️ Disabled" if lang == "en" else ("⏸️ Вимкнено" if lang == "uk" else "⏸️ Отключено"))
        account_label = f" ({html.escape(account_name)})" if account_name else ""
        text += f"• <b>{html.escape(channel_name)}</b> — {status}{account_label}\n"
        kb.row(types.InlineKeyboardButton(text=f"{channel_name}", callback_data=f"neuro_setting_{setting.id}"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="neuro_back"))
    db.close()
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(lambda c: c.data == "neuro_disable_all")
async def neuro_comment_disable_all(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    db.query(CommentSpam).filter(CommentSpam.owner_id == c.from_user.id).update({CommentSpam.active: False})
    db.commit()
    db.close()
    await c.message.edit_text(
        ("🧹 All neuro-comment settings are disabled." if lang == "en" else ("🧹 Всі налаштування нейрокоментарів вимкнено." if lang == "uk" else "🧹 Все настройки нейрокомментариев отключены.")),
        reply_markup=get_neuro_comment_menu_kb(lang),
        parse_mode="HTML"
    )

@dp.callback_query(lambda c: c.data == "neuro_back")
async def neuro_comment_back(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    lang = get_user_lang(c.from_user.id)
    await c.message.edit_text(
        ("🧠 <b>Neuro-commenting menu</b>\n\nChoose an action:" if lang == "en" else ("🧠 <b>Меню нейрокоментингу</b>\n\nОберіть дію:" if lang == "uk" else "🧠 <b>Меню нейрокомментинга</b>\n\nВыберите действие:")),
        reply_markup=get_neuro_comment_menu_kb(lang),
        parse_mode="HTML"
    )

@dp.message(lambda m: ui_match("auto_reply", m.text))
async def auto_reply_start(m: types.Message, state: FSMContext):
    await state.clear()
    lang = get_user_lang(m.from_user.id)
    has_sub, err_msg = await check_plan_access(m.from_user.id, lang, "auto_reply")
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        return await m.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    plan_summary = get_user_plan_summary(user, lang)
    accounts = db.query(Account).filter(Account.owner_id == m.from_user.id).all()
    db.close()
    if not accounts:
        return await m.answer(
            ("❌ No connected accounts found. Add an account first." if lang == "en" else ("❌ Не знайдено підключених акаунтів. Спочатку додайте акаунт." if lang == "uk" else "❌ Подключенных аккаунтов не найдено. Сначала добавьте аккаунт.")),
            reply_markup=get_user_kb(lang),
            parse_mode="HTML"
        )
    text = (
        "🤖 <b>Auto-reply manager</b>\n\nSelect account to configure:" if lang == "en" else
        ("🤖 <b>Менеджер автовідповідей</b>\n\nОберіть акаунт для налаштування:" if lang == "uk" else "🤖 <b>Менеджер автоответов</b>\n\nВыберите аккаунт для настройки:" )
    )
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        acc_name = getattr(acc, "phone", None) or f"ID {acc.id}"
        status = ("✅ On" if lang == "en" else ("✅ Ввімкнено" if lang == "uk" else "✅ Вкл")) if acc.auto_reply_enabled else ("⏸️ Off" if lang == "en" else ("⏸️ Вимкнено" if lang == "uk" else "⏸️ Викл"))
        kb.row(types.InlineKeyboardButton(text=f"{acc_name} {status}", callback_data=f"auto_reply_acc_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("🔁 Toggle all" if lang == "en" else ("🔁 Увімкнути/Вимкнути" if lang == "uk" else "🔁 Включить/Отключить")), callback_data="auto_reply_toggle_all"))
    kb.row(types.InlineKeyboardButton(text=("📜 History" if lang == "en" else ("📜 Історія" if lang == "uk" else "📜 История")), callback_data="auto_reply_history_all"))
    await m.answer(f"{plan_summary}\n\n{text}", reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(lambda c: c.data and c.data.startswith("auto_reply_acc_"))
async def auto_reply_account_settings(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    acc_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id, Account.owner_id == c.from_user.id).first()
    db.close()
    if not acc:
        return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)
    acc_name = getattr(acc, "phone", None) or f"ID {acc.id}"
    status = ("✅ Enabled" if acc.auto_reply_enabled else "⏸️ Disabled") if lang == "en" else (("✅ Увімкнено" if acc.auto_reply_enabled else "⏸️ Вимкнено") if lang == "uk" else (("✅ Включено" if acc.auto_reply_enabled else "⏸️ Отключено")))
    reply_text = html.escape(acc.auto_reply_text) if acc.auto_reply_text else ("<i>No response text set.</i>" if lang == "en" else ("<i>Поки немає тексту відповіді.</i>" if lang == "uk" else "<i>Текста ответа пока нет.</i>"))
    kb = InlineKeyboardBuilder()
    if acc.auto_reply_enabled:
        kb.row(types.InlineKeyboardButton(text=("⏸️ Disable" if lang == "en" else ("⏸️ Вимкнути" if lang == "uk" else "⏸️ Отключить")), callback_data=f"auto_reply_toggle_{acc.id}"))
    else:
        kb.row(types.InlineKeyboardButton(text=("▶️ Enable" if lang == "en" else ("▶️ Увімкнути" if lang == "uk" else "▶️ Включить")), callback_data=f"auto_reply_toggle_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("📜 View history" if lang == "en" else ("📜 Історія" if lang == "uk" else "📜 История")), callback_data=f"auto_reply_history_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("✏️ Edit reply text" if lang == "en" else ("✏️ Змінити текст" if lang == "uk" else "✏️ Изменить текст")), callback_data=f"auto_reply_edit_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="auto_reply_back"))
    await safe_edit_callback_message(
        c,
        f"🤖 <b>Auto-reply for {html.escape(acc_name)}</b>\n\n"
        f"<b>Status:</b> {status}\n\n"
        f"<b>Response text:</b>\n{reply_text}",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(lambda c: c.data and c.data.startswith("auto_reply_toggle_"))
async def auto_reply_toggle(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    acc_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id, Account.owner_id == c.from_user.id).first()
    if not acc:
        db.close()
        return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)
    if not acc.auto_reply_enabled and not (acc.auto_reply_text and acc.auto_reply_text.strip()):
        db.close()
        await c.answer(("❌ Set reply text first." if lang == "en" else ("❌ Спочатку введіть текст відповіді." if lang == "uk" else "❌ Сначала введите текст ответа.")), show_alert=True)
        return await auto_reply_account_settings(c)
    acc.auto_reply_enabled = not acc.auto_reply_enabled
    db.commit()
    db.close()
    await c.answer(("✅ Updated." if lang == "en" else ("✅ Оновлено." if lang == "uk" else "✅ Обновлено.")), show_alert=True)
    await auto_reply_account_settings(c)

@dp.callback_query(lambda c: c.data and c.data.startswith("auto_reply_edit_"))
async def auto_reply_edit(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    acc_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id, Account.owner_id == c.from_user.id).first()
    db.close()
    if not acc:
        return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)
    await state.update_data(auto_reply_edit_acc_id=acc_id)
    await safe_edit_callback_message(
        c,
        ("✏️ Enter the reply text for this account. The bot will send it to incoming private messages." if lang == "en" else ("✏️ Введіть текст відповіді для цього акаунту. Бот буде надсилати його вхідним ЛС." if lang == "uk" else "✏️ Введите текст ответа для этого аккаунта. Бот будет отправлять его во входящие ЛС.")),
        reply_markup=get_cancel_kb(lang),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.auto_reply_text)

@dp.message(UserStates.auto_reply_text)
async def auto_reply_text_receive(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    acc_id = data.get("auto_reply_edit_acc_id")
    if not acc_id:
        await state.clear()
        return await m.answer(("❌ Session expired, please try again." if lang == "en" else ("❌ Сесія закінчилася, спробуйте ще раз." if lang == "uk" else "❌ Сессия истекла, попробуйте снова.")), parse_mode="HTML")
    db = SessionLocal()
    acc = db.query(Account).filter(Account.id == acc_id, Account.owner_id == m.from_user.id).first()
    if not acc:
        db.close()
        await state.clear()
        return await m.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), parse_mode="HTML")
    acc.auto_reply_text = m.text.strip()
    db.commit()
    db.close()
    await state.clear()
    await m.answer(("✅ Reply text saved." if lang == "en" else ("✅ Текст відповіді збережено." if lang == "uk" else "✅ Текст ответа сохранён.")), reply_markup=get_user_kb(lang), parse_mode="HTML")

@dp.callback_query(F.data == "auto_reply_back")
async def auto_reply_back(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.clear()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    accounts = db.query(Account).filter(Account.owner_id == c.from_user.id).all()
    plan_summary = get_user_plan_summary(user, lang) if user else ""
    db.close()
    if not accounts:
        return await c.message.edit_text(
            ("❌ No connected accounts found. Add an account first." if lang == "en" else ("❌ Не знайдено підключених акаунтів. Спочатку додайте акаунт." if lang == "uk" else "❌ Подключенных аккаунтов не найдено. Сначала добавьте аккаунт.")),
            reply_markup=get_user_kb(lang),
            parse_mode="HTML"
        )

    text = (
        "🤖 <b>Auto-reply manager</b>\n\nSelect account to configure:" if lang == "en" else
        ("🤖 <b>Менеджер автовідповідей</b>\n\nОберіть акаунт для налаштування:" if lang == "uk" else "🤖 <b>Менеджер автоответов</b>\n\nВыберите аккаунт для настройки:" )
    )
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        acc_name = getattr(acc, "phone", None) or f"ID {acc.id}"
        status = ("✅ On" if lang == "en" else ("✅ Ввімкнено" if lang == "uk" else "✅ Вкл")) if acc.auto_reply_enabled else ("⏸️ Off" if lang == "en" else ("⏸️ Вимкнено" if lang == "uk" else "⏸️ Викл"))
        kb.row(types.InlineKeyboardButton(text=f"{acc_name} {status}", callback_data=f"auto_reply_acc_{acc.id}"))
    kb.row(types.InlineKeyboardButton(text=("🔁 Toggle all" if lang == "en" else ("🔁 Увімкнути/Вимкнути" if lang == "uk" else "🔁 Включить/Отключить")), callback_data="auto_reply_toggle_all"))
    kb.row(types.InlineKeyboardButton(text=("📜 History" if lang == "en" else ("📜 Історія" if lang == "uk" else "📜 История")), callback_data="auto_reply_history_all"))
    await c.message.edit_text(f"{plan_summary}\n\n{text}", reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(lambda c: c.data == "auto_reply_toggle_all")
async def auto_reply_toggle_all(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    accounts = db.query(Account).filter(Account.owner_id == c.from_user.id).all()
    if not accounts:
        db.close()
        return await c.answer(("❌ No accounts found." if lang == "en" else ("❌ Акаунти не знайдені." if lang == "uk" else "❌ Аккаунты не найдены.")), show_alert=True)
    enable_all = any(not acc.auto_reply_enabled for acc in accounts)
    changed = 0
    skipped = 0
    for acc in accounts:
        if enable_all:
            if acc.auto_reply_text and acc.auto_reply_text.strip():
                if not acc.auto_reply_enabled:
                    acc.auto_reply_enabled = True
                    changed += 1
            else:
                skipped += 1
        else:
            if acc.auto_reply_enabled:
                acc.auto_reply_enabled = False
                changed += 1
    db.commit()
    db.close()
    if enable_all:
        msg = ("✅ Auto-reply enabled for all accounts." if lang == "en" else ("✅ Автовідповідь увімкнена для всіх акаунтів." if lang == "uk" else "✅ Автоответ включен для всех аккаунтов."))
        if skipped:
            msg += ("\n⚠️ Some accounts were skipped because reply text is missing." if lang == "en" else ("\n⚠️ Деякі акаунти пропущено через відсутність тексту відповіді." if lang == "uk" else "\n⚠️ Некоторые аккаунты пропущены из-за отсутствия текста ответа."))
    else:
        msg = ("✅ Auto-reply disabled for all accounts." if lang == "en" else ("✅ Автовідповідь вимкнена для всіх акаунтів." if lang == "uk" else "✅ Автоответ отключен для всех аккаунтов."))
    await c.message.edit_text(msg, parse_mode="HTML")

@dp.callback_query(lambda c: c.data and c.data.startswith("auto_reply_history"))
async def auto_reply_history(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    db = SessionLocal()
    history_items = []
    if c.data == "auto_reply_history_all":
        history_items = db.query(AutoReplyHistory).join(Account, AutoReplyHistory.account_id == Account.id).filter(Account.owner_id == c.from_user.id).order_by(AutoReplyHistory.replied_at.desc()).limit(20).all()
    else:
        account_id = int(c.data.split("auto_reply_history_", 1)[1])
        account = db.query(Account).filter(Account.id == account_id, Account.owner_id == c.from_user.id).first()
        if not account:
            db.close()
            return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)
        history_items = db.query(AutoReplyHistory).filter(AutoReplyHistory.account_id == account_id).order_by(AutoReplyHistory.replied_at.desc()).limit(20).all()
    if not history_items:
        db.close()
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="auto_reply_back"))
        await c.message.edit_text(("📭 No auto-reply history yet." if lang == "en" else ("📭 Історія авто відповідів ще порожня." if lang == "uk" else "📭 История автоответов пока пуста.")), reply_markup=kb.as_markup(), parse_mode="HTML")
        return
    lines = []
    for item in history_items:
        account = db.query(Account).filter(Account.id == item.account_id).first()
        acc_name = getattr(account, 'phone', None) or f"ID {item.account_id}" if account else f"ID {item.account_id}"
        ts = item.replied_at.strftime('%Y-%m-%d %H:%M:%S') if item.replied_at else "-"
        lines.append(f"<b>{html.escape(acc_name)}</b>: {html.escape(str(item.user_id))} — {html.escape(ts)}")
    db.close()
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="auto_reply_back"))
    await c.message.edit_text(("📜 <b>Auto-reply history:</b>\n" if lang == "en" else ("📜 <b>Історія авто відповідів:</b>\n" if lang == "uk" else "📜 <b>История автоответов:</b>\n")) + "\n".join(lines), reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(lambda c: c.data.startswith("neuro_account_"))
async def neuro_comment_select_account(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    account_id = int(c.data.split("_", 2)[-1])
    db = SessionLocal()
    account = db.query(Account).filter(Account.id == account_id, Account.owner_id == c.from_user.id, Account.approved == True).first()
    db.close()
    if not account:
        return await c.answer(("❌ Account not found." if lang == "en" else ("❌ Акаунт не знайдено." if lang == "uk" else "❌ Аккаунт не найден.")), show_alert=True)
    await state.update_data(neuro_account_id=account_id)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="1 час", callback_data="neuro_interval_3600"))
    kb.row(types.InlineKeyboardButton(text="3 часа", callback_data="neuro_interval_10800"))
    kb.row(types.InlineKeyboardButton(text="6 часов", callback_data="neuro_interval_21600"))
    kb.row(types.InlineKeyboardButton(text="12 часов", callback_data="neuro_interval_43200"))
    kb.row(types.InlineKeyboardButton(text="24 часа", callback_data="neuro_interval_86400"))
    await c.message.edit_text(
        ("⏱ <b>Select comment frequency:</b>" if lang == "en" else ("⏱ <b>Виберіть частоту коментарів:</b>" if lang == "uk" else "⏱ <b>Выберите частоту комментариев:</b>")),
        reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await state.set_state(UserStates.neuro_comment_frequency)

@dp.callback_query(F.data.regexp(r"^neuro_setting_\d+$"))
async def neuro_comment_setting_details(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    setting_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    setting = db.query(CommentSpam).filter(CommentSpam.id == setting_id, CommentSpam.owner_id == c.from_user.id).first()
    if not setting:
        db.close()
        return await c.answer(("❌ Setting not found." if lang == "en" else ("❌ Налаштування не знайдено." if lang == "uk" else "❌ Настройка не найдена.")), show_alert=True)
    channel = db.query(FoundChannel).filter(FoundChannel.channel_id == setting.channel_id).first()
    if channel:
        channel_name = channel.title or getattr(channel, 'username', None) or str(setting.channel_id)
    else:
        channel_name = str(setting.channel_id)
    account_name = None
    if setting.account_id:
        account = db.query(Account).filter(Account.id == setting.account_id).first()
        if account:
            account_name = getattr(account, 'phone', None) or f"ID {account.id}"
    status = ("✅ Active" if lang == "en" else ("✅ Активно" if lang == "uk" else "✅ Активно")) if setting.active else ("⏸️ Disabled" if lang == "en" else ("⏸️ Вимкнено" if lang == "uk" else "⏸️ Отключено"))
    account_line = f"\n<b>{'Account:' if lang == 'en' else ('Акаунт:' if lang == 'uk' else 'Аккаунт:')}</b> {html.escape(account_name)}" if account_name else ""
    text = (
        f"<b>{html.escape(channel_name)}</b>\n"
        f"{status}{account_line}\n\n"
        f"<b>{'Prompt:' if lang == 'en' else ('Промт:' if lang == 'uk' else 'Промт:')}</b>\n{html.escape(setting.text or '')}"
    )
    kb = InlineKeyboardBuilder()
    if lang == "en":
        toggle_text = "⏸️ Disable" if setting.active else "▶️ Enable"
    elif lang == "uk":
        toggle_text = "⏸️ Вимкнути" if setting.active else "▶️ Увімкнути"
    else:
        toggle_text = "⏸️ Отключить" if setting.active else "▶️ Включить"
    kb.row(types.InlineKeyboardButton(text=toggle_text, callback_data=f"neuro_toggle_{setting.id}"))
    kb.row(types.InlineKeyboardButton(text=("✏️ Edit prompt" if lang == "en" else ("✏️ Змінити промт" if lang == "uk" else "✏️ Изменить промт")), callback_data=f"neuro_edit_prompt_{setting.id}"))
    kb.row(types.InlineKeyboardButton(text=("🗑️ Delete" if lang == "en" else ("🗑️ Видалити" if lang == "uk" else "🗑️ Удалить")), callback_data=f"neuro_delete_{setting.id}"))
    kb.row(types.InlineKeyboardButton(text=("◀️ Back" if lang == "en" else ("◀️ Назад" if lang == "uk" else "◀️ Назад")), callback_data="neuro_my_settings"))
    db.close()
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.regexp(r"^neuro_toggle_\d+$"))
async def neuro_comment_toggle(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    setting_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    setting = db.query(CommentSpam).filter(CommentSpam.id == setting_id, CommentSpam.owner_id == c.from_user.id).first()
    if not setting:
        db.close()
        return await c.answer(("❌ Setting not found." if lang == "en" else ("❌ Налаштування не знайдено." if lang == "uk" else "❌ Настройка не найдена.")), show_alert=True)
    setting.active = not setting.active
    db.commit()
    db.close()
    await c.answer(("✅ Updated." if lang == "en" else ("✅ Оновлено." if lang == "uk" else "✅ Обновлено.")), show_alert=True)
    await neuro_comment_setting_details(c)

@dp.callback_query(F.data.regexp(r"^neuro_delete_\d+$"))
async def neuro_comment_delete(c: types.CallbackQuery):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    setting_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    setting = db.query(CommentSpam).filter(CommentSpam.id == setting_id, CommentSpam.owner_id == c.from_user.id).first()
    if not setting:
        db.close()
        return await c.answer(("❌ Setting not found." if lang == "en" else ("❌ Налаштування не знайдено." if lang == "uk" else "❌ Настройка не найдена.")), show_alert=True)
    db.delete(setting)
    db.commit()
    db.close()
    await c.message.edit_text(
        ("🗑️ Setting deleted." if lang == "en" else ("🗑️ Налаштування видалено." if lang == "uk" else "🗑️ Настройка удалена.")),
        reply_markup=get_neuro_comment_menu_kb(lang),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.regexp(r"^neuro_edit_prompt_\d+$"))
async def neuro_comment_edit_prompt(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    lang = get_user_lang(c.from_user.id)
    setting_id = int(c.data.split("_")[-1])
    db = SessionLocal()
    setting = db.query(CommentSpam).filter(CommentSpam.id == setting_id, CommentSpam.owner_id == c.from_user.id).first()
    db.close()
    if not setting:
        return await c.answer(("❌ Setting not found." if lang == "en" else ("❌ Налаштування не знайдено." if lang == "uk" else "❌ Настройка не найдена.")), show_alert=True)
    await state.update_data(neuro_edit_setting_id=setting_id)
    await c.message.edit_text(
        ("✏️ Enter the new prompt for this neuro-comment." if lang == "en" else ("✏️ Введіть новий промт для цього нейрокоментаря." if lang == "uk" else "✏️ Введите новый промт для этого нейрокомментария.")),
        reply_markup=get_cancel_kb(lang),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.neuro_comment_edit_prompt)

@dp.message(UserStates.neuro_comment_edit_prompt)
async def neuro_comment_edit_prompt_receive(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    data = await state.get_data()
    setting_id = data.get("neuro_edit_setting_id")
    if not setting_id:
        await state.clear()
        return await m.answer(("❌ Session expired, please try again." if lang == "en" else ("❌ Сесія закінчилася, спробуйте ще раз." if lang == "uk" else "❌ Сессия истекла, попробуйте снова.")), parse_mode="HTML")
    db = SessionLocal()
    setting = db.query(CommentSpam).filter(CommentSpam.id == setting_id, CommentSpam.owner_id == m.from_user.id).first()
    if not setting:
        db.close()
        await state.clear()
        return await m.answer(("❌ Setting not found." if lang == "en" else ("❌ Налаштування не знайдено." if lang == "uk" else "❌ Настройка не найдена.")), parse_mode="HTML")
    setting.text = m.text
    db.commit()
    db.close()
    await state.clear()
    await m.answer(("✅ Prompt updated successfully." if lang == "en" else ("✅ Промт успішно оновлено." if lang == "uk" else "✅ Промт успешно обновлен.")), reply_markup=get_neuro_comment_menu_kb(lang), parse_mode="HTML")

@dp.message(UserStates.neuro_comment_prompt)
async def neuro_comment_prompt_get(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    await state.update_data(neuro_prompt=m.text)
    await m.answer(
        ("🔗 <b>Add channel list:</b>\n\n1) Paste text (one channel per line),\nor\n2) Send file <code>.txt</code>/<code>.csv</code>." if lang == "en" else ("🔗 <b>Додайте список каналів:</b>\n\n1) Вставте текстом (кожен канал з нового рядка),\nабо\n2) Надішліть файл <code>.txt</code>/<code>.csv</code>." if lang == "uk" else "🔗 <b>Добавьте список каналов:</b>\n\n1) Вставьте текстом (каждый канал с новой строки),\nили\n2) Отправьте файл <code>.txt</code>/<code>.csv</code>.")),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.neuro_comment_chats)

@dp.message(UserStates.neuro_comment_chats, F.content_type == "text")
async def neuro_comment_chats_get(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    chats = normalize_chat_lines((m.text or "").splitlines())
    if not chats:
        return await m.answer("❌ <b>Enter at least one channel</b>" if lang == "en" else ("❌ <b>Введіть хоча б один канал</b>" if lang == "uk" else "❌ <b>Введите хотя бы один канал</b>"), parse_mode="HTML")
    db = SessionLocal()
    accounts = db.query(Account).filter(Account.owner_id == m.from_user.id, Account.approved == True).all()
    db.close()
    if not accounts:
        return await m.answer(
            ("❌ No approved accounts found. Add an account first." if lang == "en" else ("❌ Не знайдено затверджених акаунтів. Додайте акаунт спочатку." if lang == "uk" else "❌ Не найдено одобренных аккаунтов. Добавьте аккаунт сначала.")),
            parse_mode="HTML"
        )
    await state.update_data(neuro_chats=chats)
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        acc_name = getattr(acc, "phone", None) or f"ID {acc.id}"
        kb.row(types.InlineKeyboardButton(text=acc_name, callback_data=f"neuro_account_{acc.id}"))
    await m.answer(
        ("👤 <b>Select account for neuro-commenting:</b>" if lang == "en" else ("👤 <b>Оберіть акаунт для нейрокоментування:</b>" if lang == "uk" else "👤 <b>Выберите аккаунт для нейрокомментинга:</b>")),
        reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await state.set_state(UserStates.neuro_comment_account)

@dp.message(UserStates.neuro_comment_chats, F.content_type == "document")
async def neuro_comment_chats_get_document(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    doc = m.document
    if not doc:
        return await m.answer("❌ File not received. Try again." if lang == "en" else ("❌ Файл не отримано. Спробуйте ще раз." if lang == "uk" else "❌ Файл не получен. Попробуйте снова."), parse_mode="HTML")
    name = (doc.file_name or "").lower()
    if not (name.endswith(".txt") or name.endswith(".csv")):
        return await m.answer("❌ Only .txt or .csv files are supported" if lang == "en" else ("❌ Підтримуються лише файли .txt або .csv" if lang == "uk" else "❌ Підтримиваются только файлы .txt или .csv"), parse_mode="HTML")
    chats = await read_uploaded_chat_list(doc)
    if not chats:
        return await m.answer("❌ Failed to read channels from file." if lang == "en" else ("❌ Не вдалося зчитати канали з файлу." if lang == "uk" else "❌ Не удалось прочитать каналы из файла."), parse_mode="HTML")
    db = SessionLocal()
    accounts = db.query(Account).filter(Account.owner_id == m.from_user.id, Account.approved == True).all()
    db.close()
    if not accounts:
        return await m.answer(
            ("❌ No approved accounts found. Add an account first." if lang == "en" else ("❌ Не знайдено затверджених акаунтів. Додайте акаунт спочатку." if lang == "uk" else "❌ Не найдено одобренных аккаунтов. Добавьте аккаунт сначала.")),
            parse_mode="HTML"
        )
    await state.update_data(neuro_chats=chats)
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        acc_name = getattr(acc, "phone", None) or f"ID {acc.id}"
        kb.row(types.InlineKeyboardButton(text=acc_name, callback_data=f"neuro_account_{acc.id}"))
    await m.answer(
        ("👤 <b>Select account for neuro-commenting:</b>" if lang == "en" else ("👤 <b>Оберіть акаунт для нейрокоментування:</b>" if lang == "uk" else "👤 <b>Выберите аккаунт для нейрокомментинга:</b>")),
        reply_markup=kb.as_markup(), parse_mode="HTML"
    )
    await state.set_state(UserStates.neuro_comment_account)

@dp.callback_query(UserStates.neuro_comment_frequency, F.data.startswith("neuro_interval_"))
async def neuro_comment_frequency_callback(c: types.CallbackQuery, state: FSMContext):
    lang = get_user_lang(c.from_user.id)
    interval_sec = int(c.data.split("neuro_interval_", 1)[1])
    data = await state.get_data()
    prompt = data.get("neuro_prompt")
    chats = data.get("neuro_chats") or []
    account_id = data.get("neuro_account_id")
    if not prompt or not chats or not account_id:
        await c.answer("❌ Data missing, please restart." if lang == "en" else ("❌ Дані відсутні, будь ласка, почніть заново." if lang == "uk" else "❌ Данные отсутствуют, пожалуйста, начните сначала."), show_alert=True)
        await state.clear()
        return
    await c.message.edit_text(
        ("🔄 Setting up neurocomment..." if lang == "en" else ("🔄 Налаштовую нейрокомент..." if lang == "uk" else "🔄 Настраиваю нейрокоммент...")),
        parse_mode="HTML"
    )
    result = await setup_neuro_comment(c.from_user.id, chats, prompt, interval_sec, account_id)
    await c.message.edit_text(result, parse_mode="HTML")
    await state.clear()

@dp.message(UserStates.spam_chats, F.content_type == "text")
async def spam_chats_get(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    chats = normalize_chat_lines((m.text or "").splitlines())
    if not chats:
        return await m.answer("❌ <b>Enter at least one chat</b>" if lang == "en" else ("❌ <b>Введіть хоча б один чат</b>" if lang == "uk" else "❌ <b>Введите хотя бы один чат</b>"), parse_mode="HTML")
    
    await state.update_data(chats=chats)
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="⏭️ Пропустить фото", callback_data="skip_photo"))
    
    await m.answer(
        "🖼️ <b>Upload image for campaign (optional)</b>\n\nOr tap skip." if lang == "en" else ("🖼️ <b>Завантажте фото для розсилки (опційно)</b>\n\nАбо натисніть пропустити." if lang == "uk" else "🖼️ <b>Загрузите фото для рассылки (опционально)</b>\n\nИли нажмите кнопку для пропуска."),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_photo)

@dp.message(UserStates.spam_chats, F.content_type == "document")
async def spam_chats_get_document(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    doc = m.document
    if not doc:
        return await m.answer("❌ File not received. Try again." if lang == "en" else ("❌ Файл не отримано. Спробуйте ще раз." if lang == "uk" else "❌ Файл не получен. Попробуйте снова."), parse_mode="HTML")

    name = (doc.file_name or "").lower()
    if not (name.endswith(".txt") or name.endswith(".csv") or name.endswith(".zip")):
        return await m.answer("❌ Only .txt, .csv or .zip files are supported" if lang == "en" else ("❌ Підтримуються лише файли .txt, .csv або .zip" if lang == "uk" else "❌ Поддерживаются только файлы .txt, .csv или .zip"), parse_mode="HTML")

    chats = await read_uploaded_chat_list(doc)
    if not chats:
        return await m.answer("❌ Failed to read chats from file." if lang == "en" else ("❌ Не вдалося зчитати чати з файлу." if lang == "uk" else "❌ Не удалось прочитать чаты из файла."), parse_mode="HTML")

    await state.update_data(chats=chats)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="⏭️ Пропустить фото", callback_data="skip_photo"))
    await m.answer(
        (f"✅ Chats loaded from file: <b>{len(chats)}</b>\n\n🖼️ Upload an image (optional) or skip."
         if lang == "en" else
         (f"✅ Чати завантажено з файлу: <b>{len(chats)}</b>\n\n🖼️ Завантажте фото (опційно) або пропустіть."
          if lang == "uk" else
          f"✅ Чаты загружены из файла: <b>{len(chats)}</b>\n\n🖼️ Загрузите фото для рассылки (опционально) или пропустите.")),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_photo)

@dp.callback_query(UserStates.spam_type, F.data.startswith("spam_type_"))
async def spam_type_callback(c: types.CallbackQuery, state: FSMContext):
    spam_type = c.data.split("spam_type_", 1)[1]  # simple or tagger
    await state.update_data(spam_type=spam_type)
    lang = get_user_lang(c.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.row(
        types.InlineKeyboardButton(text="30 сек", callback_data="interval_30"),
        types.InlineKeyboardButton(text="1 мин", callback_data="interval_60"),
        types.InlineKeyboardButton(text="3 мин", callback_data="interval_180")
    )
    kb.row(
        types.InlineKeyboardButton(text="5 мин", callback_data="interval_300"),
        types.InlineKeyboardButton(text="10 мин", callback_data="interval_600")
    )
    await c.message.edit_text(
        "⏱ <b>Выберите интервал между волнами:</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_interval)

@dp.message(UserStates.spam_photo, F.content_type == "photo")
async def spam_photo_get(m: types.Message, state: FSMContext):
    photo_id = m.photo[-1].file_id
    local_photo_path = await download_bot_photo_to_local(photo_id, m.from_user.id)
    if local_photo_path:
        await state.update_data(photo=local_photo_path)
        await m.answer("✅ Фото загружено и подготовлено к рассылке!", parse_mode="HTML")
    else:
        await state.update_data(photo=None)
        await m.answer("⚠️ Фото не удалось подготовить. Рассылка будет только с текстом.", parse_mode="HTML")
    lang = get_user_lang(m.from_user.id)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="📝 Простой спам", callback_data="spam_type_simple"))
    kb.row(types.InlineKeyboardButton(text="🏷️ Спам с тегером", callback_data="spam_type_tagger"))
    await m.answer(
        "🔧 <b>Выберите тип спама:</b>\n\n📝 <b>Простой спам:</b> обычная рассылка текста\n🏷️ <b>Спам с тегером:</b> рассылка с упоминанием пользователей",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_type)

@dp.callback_query(F.data == "skip_photo")
async def skip_photo_callback(c: types.CallbackQuery, state: FSMContext):
    lang = get_user_lang(c.from_user.id)
    await c.answer()
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="📝 Простой спам", callback_data="spam_type_simple"))
    kb.row(types.InlineKeyboardButton(text="🏷️ Спам с тегером", callback_data="spam_type_tagger"))
    await c.message.edit_text(
        "🔧 <b>Выберите тип спама:</b>\n\n📝 <b>Простой спам:</b> обычная рассылка текста\n🏷️ <b>Спам с тегером:</b> рассылка с упоминанием пользователей",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(UserStates.spam_type)

@dp.callback_query(UserStates.spam_interval, F.data.startswith("interval_"))
async def spam_interval_callback(c: types.CallbackQuery, state: FSMContext):
    try:
        delay_str = c.data.split("interval_", 1)[1]
        delay = int(delay_str)
        data = await state.get_data()
        
        if not data.get('chats') or not data.get('txt'):
            await c.message.edit_text("❌ Не удалось получить данные рассылки. Попробуйте ещё раз.", parse_mode="HTML")
            await state.clear()
            return
        
        photo_id = data.get('photo')
        spam_type = data.get('spam_type', 'simple')

        # Проверяем наличие пользователя
        db = SessionLocal()
        user = db.query(User).filter(User.user_id == c.from_user.id).first()
        db.close()
        
        if not user:
            await c.message.edit_text(
                "❌ <b>Пользователь не найден.</b>\n\n"
                "Нажмите /start для повторной регистрации.",
                parse_mode="HTML"
            )
            await state.clear()
            return
        
        # Фильтруем пустые чаты
        valid_chats = [chat.strip() for chat in data['chats'] if chat.strip()]
        if not valid_chats:
            await c.message.answer("❌ Список чатов пуст. Введите корректные данные.", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
            await state.clear()
            return
        
        # ПРОВЕРКА БАЛАНСА
        if not has_active_subscription(c.from_user.id):
            await c.message.answer(
                get_subscription_required_message(get_user_lang(c.from_user.id)),
                reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML"
            )
            await state.clear()
            return
        total_sends = len(valid_chats)  # одна волна = одно сообщение в каждый чат
        required_usd = total_sends / MESSAGES_PER_USD
        
        db = SessionLocal()
        acc = db.query(Account).filter(Account.owner_id == c.from_user.id).first()
        db.close()

        if not acc:
            await c.message.answer("❌ Аккаунт не найден. Добавьте аккаунт.", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
            await state.clear()
            return

        # Проверяем файл сессии
        import os
        session_path = ensure_account_session_file(acc)
        if not os.path.exists(session_path):
            await c.message.answer("❌ Файл сессии аккаунта не найден. Переавторизуйтесь.", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
            await state.clear()
            return

        # Предложить сохранить как кампанию
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text="💾 Сохранить как кампанию", callback_data=f"save_camp_{delay}"))
        kb.row(types.InlineKeyboardButton(text="🚀 Запустить", callback_data=f"launch_camp_{delay}"))
        kb.row(types.InlineKeyboardButton(text="❌ Отменить", callback_data="cancel_camp"))
        
        pending_campaign_drafts[c.from_user.id] = {
            "delay": delay,
            "valid_chats": valid_chats,
            "txt": data["txt"],
            "photo": photo_id,
            "spam_type": spam_type,
            "parse_mode": auto_detect_parse_mode(data["txt"]),
        }
        
        preview_text = data['txt'][:120] + ('...' if len(data['txt']) > 120 else '')
        preview_mode = pending_campaign_drafts[c.from_user.id]["parse_mode"] or 'HTML'
        await c.message.edit_text(
            f"📋 <b>ПРОВЕРКА ПЕРЕД РАССЫЛКОЙ</b>\n\n"
            f"📊 Чатов: <b>{len(valid_chats)}</b>\n"
            f"⏱ Интервал между волнами: <b>{delay}сек</b>\n"
            f"🔧 Тип спама: <b>{'Простой' if spam_type == 'simple' else 'С тегером'}</b>\n"
            f"🖼️ Фото: {'✅ Да' if photo_id else '❌ Нет'}\n\n"
            f"<b>Текст (превью):</b>\n{preview_text}",
            reply_markup=kb.as_markup(),
            parse_mode=preview_mode
        )
        await state.clear()
    except ValueError:
        await c.message.answer("❌ Введите число секунд (например: 5).", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
    except Exception as e:
        import html
        err = html.escape(str(e))
        await c.message.answer(f"❌ Ошибка: {err}", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
        await state.clear()

@dp.callback_query(F.data.startswith("save_camp_"))
async def save_campaign_handler(c: types.CallbackQuery, state: FSMContext):
    """Сохранить кампанию"""
    draft = pending_campaign_drafts.get(c.from_user.id)
    if not draft:
        return await c.answer("❌ Данные рассылки не найдены. Создайте её заново.", show_alert=True)
    await c.answer("Введите название кампании (макс 50 символов):", show_alert=False)
    await c.message.answer("📝 Введите название кампании (макс 50 символов):", parse_mode="HTML")
    await state.set_state(UserStates.save_campaign_name)
    await state.update_data(save_delay=draft["delay"])

@dp.message(UserStates.save_campaign_name)
async def process_campaign_name(m: types.Message, state: FSMContext):
    """Обработать имя кампании"""
    campaign_name = (m.text or "").strip()[:50]
    if not campaign_name:
        return await m.answer("❌ Название не может быть пустым.", parse_mode="HTML")
    
    await state.update_data(campaign_name=campaign_name)
    
    data = await state.get_data()
    draft = pending_campaign_drafts.get(m.from_user.id)
    if draft:
        parsed_mode = auto_detect_parse_mode(draft.get("txt", ""))
        await state.update_data(campaign_name=campaign_name, parse_mode=parsed_mode)
        await m.answer("✅ Кампания готова к сохранению.", parse_mode="HTML")
        await continue_campaign_save(m, state)
    else:
        await m.answer("❌ Данные кампании не найдены.", parse_mode="HTML")

async def continue_campaign_save(m: types.Message, state: FSMContext):
    data = await state.get_data()
    campaign_name = data.get("campaign_name")
    parse_mode = data.get("parse_mode")
    draft = pending_campaign_drafts.get(m.from_user.id)
    if not draft or not campaign_name:
        await state.clear()
        return await m.answer("❌ Данные кампании не найдены.", parse_mode="HTML")
    
    db = SessionLocal()
    try:
        campaign = Campaign(
            owner_id=m.from_user.id,
            name=campaign_name,
            text=draft["txt"],
            chats=json.dumps(draft.get("valid_chats", []), ensure_ascii=False),
            photo=draft.get("photo"),
            spam_type=draft.get("spam_type", "simple"),
            interval_sec=data.get("save_delay", DEFAULT_CAMPAIGN_INTERVAL_SEC),
            parse_mode=parse_mode,
        )
        db.add(campaign)
        db.commit()
        db.close()
        
        pending_campaign_drafts.pop(m.from_user.id, None)
        await state.clear()
        await m.answer("✅ Кампания сохранена!", reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
    except Exception as e:
        db.close()
        await m.answer(f"❌ Ошибка: {html.escape(str(e))}", parse_mode="HTML")

def auto_detect_parse_mode(text):
    """Автоматически определить parse_mode по содержимому"""
    if not text:
        return None
    # Проверяем HTML теги
    if any(tag in text for tag in [
        '<b>', '</b>', '<strong>', '</strong>', '<i>', '</i>', '<em>', '</em>',
        '<u>', '</u>', '<ins>', '</ins>', '<s>', '</s>', '<strike>', '</strike>',
        '<code>', '</code>', '<pre>', '</pre>', '<a ', '</a>', '<span ', '<div '
    ]):
        return "HTML"
    # Проверяем Markdown-запись: **bold**, *italic*, __bold__, _italic_, [text](url), `code`
    markdown_patterns = [
        r"(^|[^\S\r\n])\*\*[^\s].*?\*\*(?=[^\S\r\n]|$)",
        r"(^|[^\S\r\n])\*[^\*\s].*?\*(?=[^\S\r\n]|$)",
        r"(^|[^\S\r\n])__[^\s].*?__(?=[^\S\r\n]|$)",
        r"(^|[^\S\r\n])_[^_\s].*?_(?=[^\S\r\n]|$)",
        r"\[[^\]]+\]\([^\)]+\)",
        r"`[^`]+`",
    ]
    if any(re.search(pattern, text) for pattern in markdown_patterns):
        return "Markdown"
    return None


def normalize_parse_mode(text, parse_mode):
    if parse_mode:
        parse_mode = parse_mode.strip().lower()
        if parse_mode == "html" or parse_mode == "html_safe":
            if auto_detect_parse_mode(text) == "Markdown" and "<" not in text:
                return "Markdown"
            return "HTML"
        if parse_mode in ("markdown", "md", "tgmarkdown"):
            if auto_detect_parse_mode(text) == "HTML":
                return "HTML"
            return "Markdown"
    return auto_detect_parse_mode(text)

@dp.callback_query(F.data.startswith("format_"))
async def process_campaign_format(c: types.CallbackQuery, state: FSMContext):
    """Обработать выбор формата"""
    format_type = c.data.split("format_", 1)[1]
    parse_mode_map = {"none": None, "html": "HTML", "markdown": "Markdown"}
    parse_mode = parse_mode_map.get(format_type, None)
    
    data = await state.get_data()
    campaign_name = data.get("campaign_name")
    draft = pending_campaign_drafts.get(c.from_user.id)
    if not draft or not campaign_name:
        await state.clear()
        return await c.answer("❌ Данные кампании не найдены.", show_alert=True)
    
    db = SessionLocal()
    try:
        campaign = Campaign(
            owner_id=c.from_user.id,
            name=campaign_name,
            text=draft["txt"],
            chats=json.dumps(draft["valid_chats"], ensure_ascii=False),
            photo=draft["photo"],
            spam_type=draft.get("spam_type", "simple"),
            interval_sec=draft["delay"],
            successful_count=0,
            failed_count=0,
            clicks=0,
            spent_usd=0.0,
            parse_mode=parse_mode
        )
        db.add(campaign)
        db.commit()
        db.refresh(campaign)
        saved_count = db.query(Campaign).filter(Campaign.owner_id == c.from_user.id).count()
        logging.info(f"[CAMPAIGN] Saved campaign id={campaign.id} owner={campaign.owner_id} name={campaign.name} format={parse_mode} total_for_user={saved_count}")
    except Exception as e:
        db.rollback()
        logging.exception(f"[CAMPAIGN] Failed to save campaign for user={c.from_user.id} name={campaign_name}")
        await c.message.answer("❌ Не удалось сохранить кампанию. Попробуйте снова.", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
        await state.clear()
        db.close()
        return
    finally:
        db.close()

    pending_campaign_drafts.pop(c.from_user.id, None)
    
    await c.message.answer("✅ Кампания сохранена!\n\nЧтобы запустить, перейдите в \"📁 Мои кампании\"", reply_markup=get_user_kb(get_user_lang(c.from_user.id)), parse_mode="HTML")
    await state.clear()

@dp.callback_query(F.data.startswith("launch_camp_"))
async def launch_campaign_direct(c: types.CallbackQuery):
    """Запустить рассылку прямо сейчас"""
    uid = c.from_user.id
    draft = pending_campaign_drafts.get(uid)
    if not draft:
        return await c.answer("❌ Данные рассылки не найдены. Создайте её заново.", show_alert=True)
    if uid in spam_tasks and not spam_tasks[uid].done():
        return await c.answer("❌ Уже есть активная рассылка. Сначала остановите её.", show_alert=True)

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    acc = db.query(Account).filter(Account.owner_id == uid).first()
    db.close()

    if not user or user.is_banned:
        return await c.answer("⛔ Доступ ограничен", show_alert=True)
    if not acc:
        return await c.answer("❌ Нет аккаунта. Добавьте его в «Мои аккаунты».", show_alert=True)
    session_path = ensure_account_session_file(acc)
    if not os.path.exists(session_path):
        return await c.answer("❌ Сессия не найдена. Переавторизуйтесь.", show_alert=True)
    if not has_active_subscription(uid):
        return await c.answer(get_subscription_required_message(get_user_lang(uid)), show_alert=True)

    spam_tasks[uid] = asyncio.create_task(
        run_spam_logic(
            uid,
            session_path,
            draft["valid_chats"],
            draft["txt"],
            draft["delay"],
            photo=draft["photo"],
            campaign_id=None,
            spam_type=draft.get("spam_type", "simple"),
            parse_mode=draft.get("parse_mode"),
        )
    )
    pending_campaign_drafts.pop(uid, None)
    await c.answer("✅ Рассылка запущена", show_alert=True)

@dp.callback_query(F.data == "cancel_camp")
async def cancel_campaign(c: types.CallbackQuery):
    """Отменить рассылку"""
    await c.message.delete()
    await c.answer("❌ Отменено", show_alert=True)

async def send_spam_wave(client, uid, chats, text, photo, campaign_id, spam_type, account_id, account_phone, parse_mode):
    tasks = []
    for chat in chats:
        if chat.strip():
            tasks.append(send_to_chat(
                client,
                uid,
                chat.strip(),
                text,
                photo_id=photo,
                spam_type=spam_type,
                campaign_id=campaign_id,
                account_id=account_id,
                account_phone=account_phone,
                parse_mode=parse_mode,
            ))

    if not tasks:
        return 0, 0, 0, []

    results = await asyncio.gather(*tasks, return_exceptions=True)
    sent_count = sum(1 for r in results if r is True)
    fail_count = sum(1 for r in results if r is False)
    error_count = sum(1 for r in results if isinstance(r, Exception))
    return sent_count, fail_count, error_count, results

async def run_spam_logic_all_accounts(uid, accounts, chats, text, delay, photo=None, campaign_id=None, spam_type="simple", parse_mode=None, account_proxies: dict | None = None):
    spam_runtime_stats[uid] = {
        "last_wave_spent": 0.0,
        "session_spent": 0.0,
        "active_campaign_id": campaign_id,
        "active_chats_ref": chats,
        "active_accounts": [a.id for a in accounts],
    }
    if not has_active_subscription(uid):
        try:
            await bot.send_message(uid, get_subscription_required_message(get_user_lang(uid)), parse_mode="HTML")
        except Exception:
            pass
        return
    try:
        iteration = 0
        while True:
            iteration += 1
            logging.info(f"[SPAM] {uid} - Волна #{iteration} для всех аккаунтов ({len(accounts)} сессий)")

            if not has_active_subscription(uid):
                logging.warning(f"[SPAM] {uid} подписка отсутствует, прекращаю рассылку")
                try:
                    await bot.send_message(uid, get_subscription_required_message(get_user_lang(uid)), parse_mode="HTML")
                except Exception:
                    pass
                return

            total_sent = 0
            total_failed = 0
            total_error = 0
            for account in accounts:
                session_path = ensure_account_session_file(account)
                if not os.path.exists(session_path):
                    logging.warning(f"[SPAM] {uid} пропускаю аккаунт {account.phone}: файл сессии не найден")
                    continue

                account_proxy = None
                if account_proxies and str(account.id) in account_proxies:
                    account_proxy = account_proxies.get(str(account.id))
                elif account.proxy:
                    account_proxy = account.proxy

                telethon_proxy = None
                if account_proxy:
                    proxy_conf = parse_proxy_string(account_proxy)
                    telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
                    if account_proxy and not telethon_proxy:
                        logging.warning(f"[SPAM] Неверный прокси для аккаунта {account.phone}: {account_proxy}")

                client = TelegramClient(session_path, API_ID, API_HASH, proxy=telethon_proxy)
                try:
                    logging.info(f"[SPAM] {uid} подключаю аккаунт {account.phone}")
                    await client.connect()
                    if not await client.is_user_authorized():
                        logging.warning(f"[SPAM] {uid} аккаунт {account.phone} не авторизован")
                        try:
                            await bot.send_message(uid, f"❌ Аккаунт {account.phone} не авторизован. Пропускаю.", parse_mode="HTML")
                        except Exception:
                            pass
                        continue

                    sent_count, fail_count, error_count, results = await send_spam_wave(
                        client,
                        uid,
                        chats,
                        text,
                        photo,
                        campaign_id,
                        spam_type,
                        account.id,
                        account.phone,
                        parse_mode,
                    )
                    total_sent += sent_count
                    total_failed += fail_count
                    total_error += error_count

                    if campaign_id:
                        try:
                            db = SessionLocal()
                            camp = db.query(Campaign).filter(Campaign.id == campaign_id).first()
                            if camp:
                                camp.successful_count += sent_count
                                camp.failed_count += fail_count + error_count
                                db.commit()
                            db.close()
                        except Exception as e:
                            logging.warning(f"[SPAM] Не удалось обновить статистику кампании {campaign_id}: {e}")
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logging.error(f"[SPAM] Ошибка при запуске аккаунта {account.phone}: {e}")
                finally:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass

            if total_sent > 0:
                spam_runtime_stats.setdefault(uid, {"last_wave_spent": 0.0, "session_spent": 0.0})
                spam_runtime_stats[uid]["last_wave_spent"] = 0.0

            if total_sent == 0 and total_failed + total_error == len(accounts) * len(chats):
                logging.error(f"[SPAM] {uid} ни одна рассылка не удалась во всей волне, останавливаю рассылку")
                try:
                    await bot.send_message(uid, ("❌ Campaign stopped: no sends succeeded for all accounts." if get_user_lang(uid) == "en" else ("❌ Розсилку зупинено: жодна відправка не не вдалася на всіх акаунтах." if get_user_lang(uid) == "uk" else "❌ Рассылка остановлена: ни одна отправка не удалась на всех аккаунтах.")), parse_mode="HTML")
                except Exception:
                    pass
                return

            await asyncio.sleep(int(delay))
    except asyncio.CancelledError:
        logging.info(f"[SPAM] Рассылка {uid} отменена пользователем")
    except Exception as e:
        logging.error(f"[SPAM] Критическая ошибка {uid}: {str(e)}")
        import traceback
        logging.error(f"[SPAM] Traceback: {traceback.format_exc()}")
        try:
            await bot.send_message(uid, (f"❌ Campaign runtime error: {html.escape(str(e))}" if get_user_lang(uid) == "en" else (f"❌ Помилка запуску/роботи розсилки: {html.escape(str(e))}" if get_user_lang(uid) == "uk" else f"❌ Ошибка запуска/работы рассылки: {html.escape(str(e))}")), parse_mode="HTML")
        except Exception:
            pass
    finally:
        task = spam_tasks.get(uid)
        if task and task.done():
            spam_tasks.pop(uid, None)
        spam_runtime_stats.pop(uid, None)

        for account in accounts:
            try:
                session_path = ensure_account_session_file(account)
                client = TelegramClient(session_path, API_ID, API_HASH)
                await client.disconnect()
            except Exception:
                pass

async def run_spam_logic(uid, session, chats, text, delay, photo=None, campaign_id=None, spam_type="simple", account_id=None, account_phone=None, account_proxy=None, parse_mode=None):
    telethon_proxy = None
    if account_proxy:
        proxy_conf = parse_proxy_string(account_proxy)
        telethon_proxy = create_telethon_proxy(proxy_conf) if proxy_conf else None
        if account_proxy and not telethon_proxy:
            logging.warning(f"[SPAM] Неверный прокси для аккаунта {account_phone}: {account_proxy}")
    client = TelegramClient(session, API_ID, API_HASH, proxy=telethon_proxy)
    spam_runtime_stats[uid] = {
        "last_wave_spent": 0.0,
        "session_spent": 0.0,
        "active_campaign_id": campaign_id,
        "active_chats_ref": chats,
    }
    if not has_active_subscription(uid):
        try:
            await bot.send_message(uid, get_subscription_required_message(get_user_lang(uid)), parse_mode="HTML")
        except Exception:
            pass
        return
    try:
        logging.info(f"[SPAM] Попытка подключения клиента для {uid}")
        await client.connect()
        
        # Проверяем авторизацию
        if not await client.is_user_authorized():
            logging.error(f"[SPAM] Клиент {uid} не авторизован!")
            try:
                await bot.send_message(uid, "❌ Сессия аккаунта не авторизована. Добавьте аккаунт заново.", parse_mode="HTML")
            except Exception:
                pass
            return
        
        logging.info(f"[SPAM] Клиент {uid} успешно подключен. Начало рассылки. Чатов: {len(chats)}, Интервал: {delay}сек")
        
        iteration = 0
        while True:
            # Если соединение потеряно между волнами — пробуем восстановиться.
            if not client.is_connected():
                logging.warning(f"[SPAM] {uid} клиент отключен, пытаюсь переподключиться")
                try:
                    await client.connect()
                except Exception as e:
                    logging.error(f"[SPAM] {uid} переподключение не удалось: {e}")
                    try:
                        await bot.send_message(uid, "❌ Потеряно соединение с Telegram-сессией. Добавьте аккаунт заново.", parse_mode="HTML")
                    except Exception:
                        pass
                    return
                if not await client.is_user_authorized():
                    logging.error(f"[SPAM] {uid} после переподключения сессия не авторизована")
                    try:
                        await bot.send_message(uid, "❌ Сессия аккаунта недействительна. Переподключите аккаунт.", parse_mode="HTML")
                    except Exception:
                        pass
                    return

            iteration += 1
            logging.info(f"[SPAM] {uid} - Волна #{iteration}")
            
            # Отправляем сообщение одновременно во все чаты
            tasks = []
            for chat in chats:
                if chat.strip():
                    tasks.append(send_to_chat(
                        client,
                        uid,
                        chat.strip(),
                        text,
                        photo_id=photo,
                        spam_type=spam_type,
                        campaign_id=campaign_id,
                        account_id=account_id,
                        account_phone=account_phone,
                        parse_mode=parse_mode,
                    ))
            
            if tasks:
                if not has_active_subscription(uid):
                    logging.warning(f"[SPAM] {uid} подписка отсутствует, прекращаю рассылку")
                    try:
                        await bot.send_message(uid, get_subscription_required_message(get_user_lang(uid)), parse_mode="HTML")
                    except Exception:
                        pass
                    return

                results = await asyncio.gather(*tasks, return_exceptions=True)
                sent_count = sum(1 for r in results if r is True)
                fail_count = sum(1 for r in results if r is False)
                error_count = sum(1 for r in results if isinstance(r, Exception))
                logging.info(f"[SPAM] {uid} - Волна #{iteration}: отправлено {sent_count}/{len(chats)}, ошибок: {error_count}")

                if sent_count > 0:
                    spam_runtime_stats.setdefault(uid, {"last_wave_spent": 0.0, "session_spent": 0.0})
                    spam_runtime_stats[uid]["last_wave_spent"] = 0.0
                
                if error_count > 0:
                    logging.warning(f"[SPAM] {uid} - Были ошибки в волне #{iteration}")
            else:
                logging.warning(f"[SPAM] {uid} - Нет задач для отправки в волне #{iteration}")
            
            # Ждём интервал перед следующей волной
            await asyncio.sleep(int(delay))
    except asyncio.CancelledError:
        logging.info(f"[SPAM] Рассылка {uid} отменена пользователем")
    except Exception as e:
        logging.error(f"[SPAM] Критическая ошибка {uid}: {str(e)}")
        import traceback
        logging.error(f"[SPAM] Traceback: {traceback.format_exc()}")
        try:
            await bot.send_message(uid, (f"❌ Campaign runtime error: {html.escape(str(e))}" if get_user_lang(uid) == "en" else (f"❌ Помилка запуску/роботи розсилки: {html.escape(str(e))}" if get_user_lang(uid) == "uk" else f"❌ Ошибка запуска/работы рассылки: {html.escape(str(e))}")), parse_mode="HTML")
        except Exception:
            pass
    finally:
        task = spam_tasks.get(uid)
        if task and task.done():
            spam_tasks.pop(uid, None)
        spam_runtime_stats.pop(uid, None)
        try:
            await client.disconnect()
            logging.info(f"[SPAM] Клиент {uid} отключен")
        except Exception as e:
            logging.error(f"[SPAM] Ошибка отключения клиента {uid}: {e}")

async def get_recent_message_senders(client, entity, limit=50, max_users=30):
    """Вернуть последних уникальных авторов сообщений в чате."""
    senders = []
    seen = set()
    try:
        async for msg in client.iter_messages(entity, limit=limit):
            sender = None
            if hasattr(msg, 'sender') and msg.sender:
                sender = msg.sender
            elif hasattr(msg, 'from_id') and msg.from_id:
                try:
                    sender = await msg.get_sender()
                except Exception:
                    sender = None
            if not sender:
                continue
            sender_id = getattr(sender, 'id', None)
            if not sender_id or sender_id in seen:
                continue
            if getattr(sender, 'bot', False):
                continue
            seen.add(sender_id)
            senders.append(sender)
            if len(senders) >= max_users:
                break
    except Exception as e:
        logging.warning(f"[SPAM] Не удалось получить последних авторов сообщений: {e}")
    return senders


def build_hidden_mentions(participants, parse_mode):
    """Построить скрытые упоминания участников для тегера"""
    if not participants:
        return ""
    mentions = []
    zero_width = "\u200b"
    for p in participants[:30]:  # Ограничиваем до 30 упоминаний
        try:
            if parse_mode and parse_mode.lower() in ("html", "html_safe"):
                mentions.append(f"<a href=\"tg://user?id={p.id}\">{zero_width}</a>")
            else:
                mentions.append(f"[{zero_width}](tg://user?id={p.id})")
        except Exception:
            pass
    if not mentions:
        return ""
    return "".join(mentions) + "\n\n"

async def send_to_chat(client, uid, chat, text, photo_id=None, spam_type="simple", campaign_id=None, account_id=None, account_phone=None, parse_mode=None):
    try:
        if not client.is_connected():
            try:
                await client.connect()
            except Exception as e:
                logging.error(f"[SPAM] {uid} reconnect before send failed: {e}")
                return False

        normalized_chat = chat.strip()
        if normalized_chat.startswith("https://t.me/"):
            normalized_chat = normalized_chat.replace("https://t.me/", "").strip('/')
        elif normalized_chat.startswith("http://t.me/"):
            normalized_chat = normalized_chat.replace("http://t.me/", "").strip('/')
        elif normalized_chat.startswith("t.me/"):
            normalized_chat = normalized_chat.replace("t.me/", "").strip('/')

        logging.debug(f"[SPAM] {uid} отправка в {normalized_chat}")

        entity = None
        joined = False
        if normalized_chat.startswith("+") or "joinchat/" in normalized_chat:
            invite_code = normalized_chat
            if normalized_chat.startswith("+"):
                invite_code = normalized_chat[1:]
            if "joinchat/" in normalized_chat:
                invite_code = normalized_chat.split("joinchat/")[-1]

            try:
                result = await client(ImportChatInviteRequest(invite_code))
                if result.chats:
                    entity = result.chats[0]
                    joined = True
            except UserAlreadyParticipantError:
                pass
            except Exception as e:
                logging.warning(f"[SPAM] {uid} не удалось присоединиться по приглашению {normalized_chat}: {e}")

        if not entity:
            # Для публичных каналов/чатов пытаемся автоподписаться, затем отправить.
            if "/" not in normalized_chat and not normalized_chat.startswith("@"):
                normalized_chat = f"@{normalized_chat}"
            try:
                await client(JoinChannelRequest(normalized_chat))
                joined = True
            except Exception:
                pass
            entity = await client.get_entity(normalized_chat)

        if spam_type == "forward":
            # Handle forwarded message
            try:
                forward_data = json.loads(text)
                source_chat_id = forward_data.get("source_chat_id") or forward_data.get("chat_id")
                message_id = forward_data.get("source_message_id") or forward_data.get("message_id")
                if source_chat_id and message_id:
                    await client.forward_messages(entity, source_chat_id, [message_id])
                else:
                    # Fallback to sending text if forward data is incomplete
                    fallback_text = forward_data.get("text", "Forwarded message")
                    await client.send_message(entity, fallback_text, parse_mode=parse_mode)
            except json.JSONDecodeError:
                # If not JSON, send as text
                await client.send_message(entity, text, parse_mode=parse_mode)
        elif photo_id and is_supported_media_source(photo_id):
            await client.send_file(entity, photo_id, caption=text, parse_mode=parse_mode)
        else:
            if photo_id and not is_supported_media_source(photo_id):
                logging.warning(f"[SPAM] {uid} неподдерживаемый media source, отправляю только текст")
            parse_mode = normalize_parse_mode(text, parse_mode)
            if spam_type == "tagger":
                try:
                    recent_senders = await get_recent_message_senders(client, entity, limit=100, max_users=30)
                    if recent_senders:
                        hidden_mentions = build_hidden_mentions(recent_senders, parse_mode)
                        mention_ids = [p.id for p in recent_senders if p]
                        if hidden_mentions and mention_ids:
                            text = hidden_mentions + text
                            tagging_log = f"Тегеры ID: {','.join(map(str, mention_ids[:30]))}"
                            logging.info(f"[SPAM] {uid} скрытый тегер в {normalized_chat}: {tagging_log}")
                except Exception as e:
                    logging.warning(f"[SPAM] {uid} не удалось получить последних авторов для тегера: {e}")
            await client.send_message(entity, text, parse_mode=parse_mode)
        
        db = SessionLocal()
        u = db.query(User).filter(User.user_id == uid).first()
        if u:
            u.successful_spams += 1
            db.commit()
        db.close()
        
        chat_id = getattr(entity, 'id', None)
        log_details = {
            "chat": normalized_chat,
            "chat_id": chat_id,
            "account_id": account_id,
            "account_phone": account_phone,
            "spam_type": spam_type,
            "parse_mode": parse_mode,
            "joined": joined,
        }
        logging.info(f"[SPAM] {uid} успешно отправил в {normalized_chat} (chat_id={chat_id})")
        if campaign_id:
            add_campaign_log(campaign_id, account_id, "send_success", log_details)
            update_campaign_stats(campaign_id, success=True)
        if joined:
            add_log(uid, f"Автоподписка на {normalized_chat} перед отправкой")
        add_log(uid, f"Успешная отправка в {normalized_chat}")
        return True
    except Exception as e:
        error_msg = str(e)
        logging.error(f"[SPAM] Ошибка отправки {uid} в {chat}: {error_msg}")
        if campaign_id:
            add_campaign_log(campaign_id, account_id, "send_error", {
                "chat": chat,
                "chat_id": None,
                "account_id": account_id,
                "account_phone": account_phone,
                "error": error_msg[:300],
                "spam_type": spam_type,
            })
            update_campaign_stats(campaign_id, success=False)
        add_log(uid, f"Ошибка отправки в {chat}: {error_msg[:120]}")
        if "Cannot send requests while disconnected" in error_msg:
            try:
                await client.connect()
            except Exception as reconnect_err:
                logging.error(f"[SPAM] {uid} reconnect after disconnect failed: {reconnect_err}")
        
        if "FLOOD_WAIT" in error_msg:
            logging.warning(f"[SPAM] {uid} - FLOOD_WAIT в {chat}")
        elif "CHAT_WRITE_FORBIDDEN" in error_msg:
            logging.warning(f"[SPAM] {uid} - Нет прав на запись в {chat}")
        elif "CHANNEL_PRIVATE" in error_msg:
            logging.warning(f"[SPAM] {uid} - Приватный канал {chat}")
        elif "USERNAME_NOT_OCCUPIED" in error_msg:
            logging.warning(f"[SPAM] {uid} - Пользователь/чат не найден {chat}")
        elif "Cannot find any entity" in error_msg:
            logging.warning(f"[SPAM] {uid} - Ссылка приглашения не найдена или устарела: {chat}")
        
        return False

@dp.message(F.text == "🛑 Остановить рассылку")
async def stop_spam(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    if m.from_user.id in spam_tasks:
        spam_tasks[m.from_user.id].cancel()
        del spam_tasks[m.from_user.id]
        spam_runtime_stats.pop(m.from_user.id, None)
        await m.answer("🛑 <b>Campaign stopped manually.</b>" if lang == "en" else ("🛑 <b>Розсилку зупинено вручну.</b>" if lang == "uk" else "🛑 <b>Рассылка остановлена вручную.</b>"), reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")
    else:
        await m.answer("❌ <b>No active campaign.</b>" if lang == "en" else ("❌ <b>Немає активної розсилки.</b>" if lang == "uk" else "❌ <b>У вас нет активной рассылки.</b>"), reply_markup=get_user_kb(get_user_lang(m.from_user.id)), parse_mode="HTML")

@dp.message(F.text == "📊 Статус рассылки")
async def spam_status(m: types.Message):
    db = SessionLocal()
    campaigns = db.query(Campaign).filter(Campaign.owner_id == m.from_user.id).all()
    db.close()

    total_clicks = sum(c.clicks for c in campaigns)
    total_sent = sum(c.successful_count for c in campaigns)
    is_active = m.from_user.id in spam_tasks and not spam_tasks[m.from_user.id].done()

    text = format_panel(
        "Текущая активность сессии",
        [
            f"📡 Статус: <b>{'Активна' if is_active else 'Не активна'}</b>",
            f"✅ Успешных отправок по кампании: <b>{total_sent}</b>",
            f"👆 Кликов по ссылке: <b>{total_clicks}</b>",
        ]
    )
    await send_campaign_activity_card(m, text, reply_markup=get_user_kb(get_user_lang(m.from_user.id)))

# --- [ АДМИН-ПАНЕЛЬ (УПРАВЛЕНИЕ) ] ---

@dp.message(F.text == "📊 Статистика")
async def adm_stats(m: types.Message):
    if m.from_user.id != ADMIN_ID: return
    db = SessionLocal()
    u_count = db.query(func.count(User.id)).scalar()
    a_count = db.query(Account).count()
    sub_start = db.query(func.count(User.id)).filter(User.subscription_plan == "start").scalar()
    sub_pro = db.query(func.count(User.id)).filter(User.subscription_plan == "pro").scalar()
    sub_vip = db.query(func.count(User.id)).filter(User.subscription_plan == "vip").scalar()
    active_subs = db.query(func.count(User.id)).filter(User.subscription_until > datetime.now()).scalar()
    db.close()
    
    await m.answer(
        f"📊 <b>ОБЩАЯ СТАТИСТИКА:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Пользователей: {u_count}\n"
        f"📱 Аккаунтов в базе: {a_count}\n"
        f"⚙️ Активных задач: {len(spam_tasks)}\n\n"
        f"🗓️ <b>ПОДПИСКИ:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"Start: {sub_start}\n"
        f"Pro: {sub_pro}\n"
        f"VIP: {sub_vip}\n"
        f"Активных: {active_subs}", 
        parse_mode="HTML"
    )

@dp.message(F.text == "📜 Логи")
async def adm_logs_menu(m: types.Message):
    if m.from_user.id != ADMIN_ID: return
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="За сегодня", callback_data="log_1"),
           types.InlineKeyboardButton(text="За месяц", callback_data="log_30"))
    kb.row(types.InlineKeyboardButton(text="За все время", callback_data="log_all"))
    await m.answer("📜 <b>Выберите период для выгрузки логов:</b>", reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("log_"))
async def get_logs_data(c: types.CallbackQuery):
    period = c.data.split("_")[1]
    db = SessionLocal()
    query = db.query(Log)
    
    if period == "1":
        query = query.filter(Log.timestamp >= datetime.now() - timedelta(days=1))
    elif period == "30":
        query = query.filter(Log.timestamp >= datetime.now() - timedelta(days=30))
        
    logs = query.order_by(Log.timestamp.desc()).limit(25).all()
    db.close()
    
    if not logs:
        return await c.message.answer("📭 Логи за этот период пусты.")
    
    res = "📜 <b>ПОСЛЕДНИЕ СОБЫТИЯ:</b>\n\n"
    for l in logs:
        res += f"• <code>{l.user_id}</code>: {l.action} (<i>{l.timestamp.strftime('%H:%M')}</i>)\n"
    await c.message.answer(res, parse_mode="HTML")

@dp.callback_query(F.data.startswith("ban_user_"))
async def ban_user(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return await c.answer("❌ Только админ может управлять пользователями.", show_alert=True)

    target_id = int(c.data.split("_")[2])
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == target_id).first()
    if not user:
        db.close()
        return await c.answer("❌ Пользователь не найден.", show_alert=True)

    user.is_banned = True
    db.commit()
    db.close()

    await c.answer("⛔ Пользователь заблокирован.", show_alert=True)
    await c.message.answer(
        f"📊 Пользователь <code>{target_id}</code> <b>заблокирован</b>.",
        reply_markup=get_admin_kb(),
        parse_mode="HTML"
    )
    try:
        await bot.send_message(
            target_id,
            f"🛡️ <b>ВАШ АККАУНТ ЗАБЛОКИРОВАН</b>\n\n"
            f"⛔ От администратора ваш аккаунт был заблокирован.\n\n"
            f"ℹ️ <b>Причина:</b> Нарушение правил использования\n\n"
            f"📄 <b>Что далее?</b>\n"
            f"1. Обратитесь к поддержке\n"
            f"2. Объясните ситуацию\n"
            f"3. Подтвердите принятие правил\n\n"
            f"📋 Иначе вы не сможете использовать бот.",
            parse_mode="HTML"
        )
    except Exception:
        pass

@dp.callback_query(F.data.startswith("unban_user_"))
async def unban_user(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return await c.answer("❌ Только админ может управлять пользователями.", show_alert=True)

    target_id = int(c.data.split("_")[2])
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == target_id).first()
    if not user:
        db.close()
        return await c.answer("❌ Пользователь не найден.", show_alert=True)

    user.is_banned = False
    db.commit()
    db.close()

    await c.answer("✅ Пользователь разблокирован.", show_alert=True)
    await c.message.answer(
        f"📊 Пользователь <code>{target_id}</code> <b>разблокирован</b>.",
        reply_markup=get_admin_kb(),
        parse_mode="HTML"
    )
    try:
        await bot.send_message(
            target_id,
            f"🌟 <b>ПОЗДРАВЛЯЕМ! ВАШ АККАУНТ РАЗБЛОКИРОВАН</b>\n\n"
            f"✅ Администратор снял блокировку.\n\n"
            f"🚀 Вы можете продолжить работу!\n\n"
            f"📋 Помните о правилах использования:\n"
            f"• Не нарушайте политику платформы\n"
            f"• Используйте рассылки ответственно\n"
            f"• Соблюдайте интервалы между сообщениями\n\n"
            f"💬 По всем вопросам обращайтесь в поддержку.\n"
            f"Мы всегда готовы помочь!",
            parse_mode="HTML"
        )
    except Exception:
        pass

@dp.message(F.text == "📢 Рассылка по боту")
async def adm_broadcast_start(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID: return
    await m.answer("📢 <b>ОТПРАВЬТЕ СООБЩЕНИЕ:</b>\nМожно отправить ТЕКСТ или ФОТО С ОПИСАНИЕМ.", reply_markup=get_admin_menu_kb(), parse_mode="HTML")
    await state.set_state(AdminStates.broadcast_msg)

@dp.message(F.text == "🧪 Проверка прокси")
async def adm_proxy_check_start(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID: return
    await m.answer(
        "🧪 <b>Введите прокси для проверки</b>\n"
        "Формат: <code>ip:port</code>, <code>user:pass@ip:port</code> или <code>ip:port:user:pass</code>",
        reply_markup=get_admin_menu_kb(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.proxy_check)

@dp.message(AdminStates.proxy_check)
async def adm_proxy_check_exec(m: types.Message, state: FSMContext):
    proxy_config = parse_proxy_string((m.text or "").strip())
    if not proxy_config:
        await m.answer(
            "❌ Неверный формат прокси. Введите <code>ip:port</code> или <code>user:pass@ip:port</code>",
            parse_mode="HTML",
            reply_markup=get_admin_kb()
        )
        await state.clear()
        return
    
    progress_msg = await m.answer(
        "🔄 <b>Проверка прокси...</b>\n"
        "⏳ Подключение...",
        parse_mode="HTML"
    )
    
    result = await check_proxy_detailed(proxy_config)
    
    if result["valid"]:
        response_time = result.get("response_time", 0)
        country = result.get("country", "N/A")
        city = result.get("city", "N/A")
        isp = result.get("isp", "N/A")
        
        text = (
            "✅ <b>ПРОКСИ РАБОТАЕТ</b>\n\n"
            f"🌍 <b>Геолокация:</b> {country}, {city}\n"
            f"🏢 <b>ISP:</b> {isp}\n"
            f"⚡ <b>Время отклика:</b> {response_time:.2f}ms\n"
            f"✔️ <b>Статус:</b> Активен и стабилен"
        )
    else:
        error_msg = result.get("error", "Неизвестная ошибка")
        text = (
            f"❌ <b>ПРОКСИ НЕ РАБОТАЕТ</b>\n\n"
            f"<b>Ошибка:</b> {error_msg}\n"
            f"<b>Проверьте:</b>\n"
            f"• IP и порт\n"
            f"• Логин и пароль (если требуется)\n"
            f"• Живое ли подключение"
        )
    
    try:
        await progress_msg.edit_text(text, parse_mode="HTML")
    except Exception:
        pass
    
    await m.answer(text, reply_markup=get_admin_kb(), parse_mode="HTML")
    await state.clear()

@dp.message(AdminStates.broadcast_msg)
async def adm_broadcast_exec(m: types.Message, state: FSMContext):
    db = SessionLocal()
    users = db.query(User).all()
    db.close()
    
    count = 0
    await m.answer(f"⏳ Начинаю рассылку на {len(users)} чел...")
    
    for u in users:
        try:
            if m.photo:
                await bot.send_photo(u.user_id, m.photo[-1].file_id, caption=m.caption or "", parse_mode="HTML")
            else:
                await bot.send_message(u.user_id, m.text, parse_mode="HTML")
            count += 1
            await asyncio.sleep(0.05) # Защита от флуда
        except:
            continue
            
    await m.answer(f"✅ <b>Рассылка завершена!</b>\nПолучили: {count} пользователей.", reply_markup=get_admin_kb(), parse_mode="HTML")
    await state.clear()

@dp.message(F.text == "👥 Список юзеров")
async def adm_list_users(m: types.Message):
    if m.from_user.id != ADMIN_ID: return
    db = SessionLocal()
    users = db.query(User).order_by(User.created_at.desc()).limit(30).all()
    db.close()
    
    res = "👥 <b>ПОСЛЕДНИЕ ЮЗЕРЫ:</b>\n\n"
    for u in users:
        plan_key = (u.subscription_plan or "none").lower()
        plan = get_plan_details(plan_key)
        plan_label = plan["label"]["ru"] if plan else "Нет подписки"
        status = format_subscription_status(u, "ru")
        trial_flag = " (пробный)" if plan_key == "trial" else ""
        res += f"• <code>{u.user_id}</code> (@{u.username or '—'}) — {plan_label}{trial_flag} — {status}\n"
    await m.answer(res, parse_mode="HTML")

@dp.message(F.text == "🎁 Пробные пользователи")
async def adm_list_trial_users(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    now = datetime.now()
    users = db.query(User).filter(User.subscription_plan == "trial", User.subscription_until > now).order_by(User.created_at.desc()).limit(50).all()
    db.close()
    
    if not users:
        return await m.answer("🎁 <b>Активных пробных пользователей нет.</b>", parse_mode="HTML")

    res = "🎁 <b>АКТИВНЫЕ ПРОБНЫЕ ПОЛЬЗОВАТЕЛИ:</b>\n\n"
    for u in users:
        res += f"• <code>{u.user_id}</code> (@{u.username or '—'}) — {format_subscription_status(u, 'ru')}\n"
    await m.answer(res, parse_mode="HTML")

@dp.message(F.text == "🔍 Поиск профиля")
async def adm_search_profile(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID: return
    await m.answer("🔍 <b>Введите Telegram ID:</b>", reply_markup=get_admin_menu_kb(), parse_mode="HTML")
    await state.set_state(AdminStates.search_id)

@dp.message(lambda m: m.text and m.text.strip() in ("🗓️ Управление подписками", "Управление подписками"))
async def adm_manage_subscriptions(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await m.answer(
        "📅 <b>УПРАВЛЕНИЕ ПОДПИСКАМИ</b>\n\n"
        "Введите Telegram ID пользователя:",
        reply_markup=get_admin_menu_kb(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.manage_sub_user_id)

@dp.message(AdminStates.manage_sub_user_id)
async def adm_manage_sub_enter_id(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        uid = int((m.text or "").strip())
    except Exception:
        return await m.answer("❌ Введите корректный числовой Telegram ID.", parse_mode="HTML")
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    db.close()
    if not user:
        return await m.answer(f"❌ Пользователь {uid} не найден.", parse_mode="HTML")
    
    text = f"""📅 <b>Управление подпиской пользователя {uid}</b>

👤 Username: @{user.username or '—'}
📦 Текущий план: {get_plan_details(user.subscription_plan or 'none')['label']['ru'] if get_plan_details(user.subscription_plan or 'none') else 'Нет подписки'}
⏳ Активна до: {user.subscription_until.strftime('%Y-%m-%d %H:%M') if user.subscription_until else 'Нет активной'}

Выберите действие:"""
    
    kb = InlineKeyboardBuilder()
    admin_plans = ("start", "start_year", "pro", "pro_year", "vip", "vip_year")
    for plan_key in admin_plans:
        plan = get_plan_details(plan_key)
        if plan:
            plan_label = plan['label']['ru'] if plan['label'].get('ru') else plan_key
            kb.row(types.InlineKeyboardButton(text=f"✅ {plan_label}", callback_data=f"admin_grant_plan_{uid}_{plan_key}"))
    kb.row(types.InlineKeyboardButton(text="🎁 Дать пробный", callback_data=f"admin_grant_trial_{uid}"))
    kb.row(types.InlineKeyboardButton(text="🗑️ Отозвать подписку", callback_data=f"admin_revoke_sub_{uid}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back_menu"))
    
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.clear()

@dp.callback_query(F.data.startswith("admin_grant_plan_"))
async def admin_grant_plan_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    data = c.data.removeprefix("admin_grant_plan_")
    uid_str, plan_key = data.split("_", 1)
    uid = int(uid_str)
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    if user:
        activate_subscription(user, plan_key)
        db.commit()
        plan_label = get_plan_details(plan_key)['label']['ru'] if get_plan_details(plan_key) else plan_key
        await c.answer(f"✅ Подписка {plan_key} выдана пользователю {uid}", show_alert=True)
        try:
            await bot.send_message(
                uid,
                f"🎉 <b>Вам выдана подписка: {plan_label}</b>\n\n📅 Активна до: {user.subscription_until.strftime('%Y-%m-%d %H:%M')}.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    db.close()

@dp.callback_query(F.data.startswith("admin_grant_trial_"))
async def admin_grant_trial_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    uid = int(c.data.split("_")[3])
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    if user:
        activate_trial(user)
        db.commit()
        await c.answer(f"✅ Пробный период выдан пользователю {uid}", show_alert=True)
        try:
            await bot.send_message(
                uid,
                "🎁 <b>Вам выдан пробный период!</b>\n\n✅ Ваша подписка активирована на 1 день.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    db.close()

@dp.callback_query(F.data.startswith("admin_revoke_sub_"))
async def admin_revoke_sub_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    uid = int(c.data.split("_")[3])
    
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    if user:
        user.subscription_until = None
        user.subscription_plan = None
        db.commit()
        await c.answer(f"✅ Подписка отозвана у пользователя {uid}", show_alert=True)
        try:
            await bot.send_message(
                uid,
                "⚠️ <b>Ваша подписка была отозвана администратором.</b>\n\nДля доступа к функциям обновите тариф в разделе подписки.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    db.close()

@dp.callback_query(F.data == "admin_back_menu")
async def admin_back_menu_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    await c.message.delete()
    await c.answer()

# Управление акциями подписок
@dp.message(lambda m: m.text and m.text.strip() in ("🎁 Управление акциями", "Управление акциями"))
async def adm_manage_promotions(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    promotions = db.query(Promotion).filter(Promotion.active == True).all()
    db.close()
    
    text = "🎁 <b>УПРАВЛЕНИЕ АКЦИЯМИ ПОДПИСОК</b>\n\n"
    if not promotions:
        text += "Активных акций нет.\n"
    else:
        for promo in promotions:
            plan = get_plan_details(promo.plan_key)
            plan_name = plan['label']['ru'] if plan else promo.plan_key
            discount_info = f"{promo.discount_percent}% скидка" if promo.discount_percent else f"Цена: ${promo.discounted_price}"
            expires = f" до {promo.expires_at.strftime('%Y-%m-%d')}" if promo.expires_at else ""
            text += f"📦 {plan_name}: {discount_info}{expires}\n"
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="➕ Создать акцию", callback_data="admin_create_promo"))
    if promotions:
        kb.row(types.InlineKeyboardButton(text="🗑️ Удалить акцию", callback_data="admin_delete_promo"))
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back_main"))
    
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_create_promo")
async def admin_create_promo_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    kb = InlineKeyboardBuilder()
    for plan_key in SUBSCRIPTION_PLANS.keys():
        if plan_key != "trial":
            plan = SUBSCRIPTION_PLANS[plan_key]
            kb.row(types.InlineKeyboardButton(text=plan['label']['ru'], callback_data=f"admin_promo_plan_{plan_key}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promotions"))
    await c.message.edit_text("🎁 <b>ВЫБЕРИТЕ ТАРИФ ДЛЯ АКЦИИ</b>", reply_markup=kb.as_markup(), parse_mode="HTML")
    await c.answer()

@dp.callback_query(F.data.startswith("admin_promo_plan_"))
async def admin_promo_plan_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    plan_key = c.data.split("_", 3)[3]
    await state.update_data(promo_plan=plan_key)
    plan = SUBSCRIPTION_PLANS[plan_key]
    text = f"🎁 <b>АКЦИЯ ДЛЯ {plan['label']['ru']}</b>\n\nТекущая цена: ${plan['price']}\n\nВведите новую цену со скидкой (например, 40):"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promotions"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.promo_price)

@dp.message(AdminStates.promo_price)
async def admin_promo_price_handler(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        price = float(m.text.strip())
        if price <= 0:
            raise ValueError
    except:
        return await m.answer("❌ Введите корректную цену (число больше 0).")
    
    data = await state.get_data()
    plan_key = data['promo_plan']
    plan = SUBSCRIPTION_PLANS[plan_key]
    original_price = plan['price']
    discount_percent = round((1 - price / original_price) * 100, 1) if original_price > 0 else 0
    
    db = SessionLocal()
    # Deactivate existing promotion for this plan
    db.query(Promotion).filter(Promotion.plan_key == plan_key).update({"active": False})
    # Create new promotion
    promo = Promotion(plan_key=plan_key, discounted_price=price, discount_percent=discount_percent, active=True)
    db.add(promo)
    db.commit()
    db.close()
    
    await m.answer(f"✅ Акция создана!\n📦 {plan['label']['ru']}: ${price} ({discount_percent}% скидка)", reply_markup=get_admin_menu_kb())
    await state.clear()

@dp.callback_query(F.data == "admin_delete_promo")
async def admin_delete_promo_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    promotions = db.query(Promotion).filter(Promotion.active == True).all()
    db.close()
    
    if not promotions:
        return await c.answer("Нет активных акций.", show_alert=True)
    
    kb = InlineKeyboardBuilder()
    for promo in promotions:
        plan = get_plan_details(promo.plan_key)
        plan_name = plan['label']['ru'] if plan else promo.plan_key
        kb.row(types.InlineKeyboardButton(text=f"🗑️ {plan_name}", callback_data=f"admin_del_promo_{promo.id}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promotions"))
    await c.message.edit_text("🎁 <b>ВЫБЕРИТЕ АКЦИЮ ДЛЯ УДАЛЕНИЯ</b>", reply_markup=kb.as_markup(), parse_mode="HTML")
    await c.answer()

@dp.callback_query(F.data.startswith("admin_del_promo_"))
async def admin_del_promo_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    promo_id = int(c.data.split("_", 3)[3])
    db = SessionLocal()
    promo = db.query(Promotion).filter(Promotion.id == promo_id).first()
    if promo:
        promo.active = False
        db.commit()
        await c.answer("✅ Акция удалена.", show_alert=True)
    db.close()
    await adm_manage_promotions(c.message)

@dp.callback_query(F.data == "admin_back_promotions")
async def admin_back_promotions_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    await adm_manage_promotions(c.message)
    await c.answer()

# Управление промокодами
@dp.message(lambda m: m.text and m.text.strip() in ("🎫 Управление промокодами", "Управление промокодами"))
async def adm_manage_promo_codes(m: types.Message):
    if m.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    promo_codes = db.query(PromoCode).filter(PromoCode.active == True).all()
    db.close()
    
    text = "🎫 <b>УПРАВЛЕНИЕ ПРОМОКОДАМИ</b>\n\n"
    if not promo_codes:
        text += "Активных промокодов нет.\n"
    else:
        for pc in promo_codes:
            discount = f"{pc.discount_percent}%" if pc.discount_percent > 0 else f"${pc.discount_fixed}"
            usage = f"{pc.used_count}/{pc.usage_limit}" if pc.usage_limit else f"{pc.used_count}/∞"
            expires = f" до {pc.expires_at.strftime('%Y-%m-%d')}" if pc.expires_at else ""
            text += f"🎫 {pc.code}: {discount} скидка, использовано {usage}{expires}\n"
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="➕ Создать промокод", callback_data="admin_create_promo_code"))
    if promo_codes:
        kb.row(types.InlineKeyboardButton(text="🗑️ Удалить промокод", callback_data="admin_delete_promo_code"))
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back_main"))
    
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "admin_create_promo_code")
async def admin_create_promo_code_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    text = "🎫 <b>СОЗДАНИЕ ПРОМОКОДА</b>\n\nВведите код промокода (например, SAVE25):"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promo_codes"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.promo_code_name)

@dp.message(AdminStates.promo_code_name)
async def admin_promo_code_name_handler(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    code = m.text.strip().upper()
    if not code or len(code) < 3:
        return await m.answer("❌ Код должен быть не короче 3 символов.")
    
    db = SessionLocal()
    existing = db.query(PromoCode).filter(PromoCode.code == code).first()
    db.close()
    if existing:
        return await m.answer("❌ Такой промокод уже существует.")
    
    await state.update_data(promo_code=code)
    text = f"🎫 Промокод: <code>{code}</code>\n\nВыберите тип скидки:"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="📊 Процентная скидка", callback_data="admin_promo_type_percent"))
    kb.row(types.InlineKeyboardButton(text="💵 Фиксированная скидка", callback_data="admin_promo_type_fixed"))
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promo_codes"))
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.promo_code_type)

@dp.callback_query(F.data == "admin_promo_type_percent", AdminStates.promo_code_type)
async def admin_promo_type_percent_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    await state.update_data(promo_type="percent")
    text = "🎫 <b>ПРОЦЕНТНАЯ СКИДКА</b>\n\nВведите процент скидки (например, 25):"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back_promo_codes"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.promo_code_value)

@dp.callback_query(F.data == "admin_promo_type_fixed", AdminStates.promo_code_type)
async def admin_promo_type_fixed_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    await state.update_data(promo_type="fixed")
    text = "🎫 <b>ФИКСИРОВАННАЯ СКИДКА</b>\n\nВведите сумму скидки в USD (например, 10):"
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back_promo_codes"))
    await c.message.edit_text(text, reply_markup=kb.as_markup(), parse_mode="HTML")
    await state.set_state(AdminStates.promo_code_value)

@dp.message(AdminStates.promo_code_value)
async def admin_promo_code_value_handler(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        value = float(m.text.strip())
        if value <= 0:
            raise ValueError
    except:
        return await m.answer("❌ Введите корректное число больше 0.")
    
    data = await state.get_data()
    promo_type = data['promo_type']
    code = data['promo_code']
    
    db = SessionLocal()
    pc = PromoCode(
        code=code,
        discount_percent=value if promo_type == "percent" else 0,
        discount_fixed=value if promo_type == "fixed" else 0,
        active=True,
        created_by=m.from_user.id
    )
    db.add(pc)
    db.commit()
    db.close()
    
    discount_desc = f"{value}%" if promo_type == "percent" else f"${value}"
    await m.answer(f"✅ Промокод <code>{code}</code> создан!\nСкидка: {discount_desc}", reply_markup=get_admin_menu_kb(), parse_mode="HTML")
    await state.clear()

@dp.callback_query(F.data == "admin_delete_promo_code")
async def admin_delete_promo_code_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    db = SessionLocal()
    promo_codes = db.query(PromoCode).filter(PromoCode.active == True).all()
    db.close()
    
    if not promo_codes:
        return await c.answer("Нет активных промокодов.", show_alert=True)
    
    kb = InlineKeyboardBuilder()
    for pc in promo_codes:
        discount = f"{pc.discount_percent}%" if pc.discount_percent > 0 else f"${pc.discount_fixed}"
        kb.row(types.InlineKeyboardButton(text=f"🗑️ {pc.code} ({discount})", callback_data=f"admin_del_pc_{pc.id}"))
    kb.row(types.InlineKeyboardButton(text="◀️ Отмена", callback_data="admin_back_promo_codes"))
    await c.message.edit_text("🎫 <b>ВЫБЕРИТЕ ПРОМОКОД ДЛЯ УДАЛЕНИЯ</b>", reply_markup=kb.as_markup(), parse_mode="HTML")
    await c.answer()

@dp.callback_query(F.data.startswith("admin_del_pc_"))
async def admin_del_promo_code_del_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    pc_id = int(c.data.split("_", 3)[3])
    db = SessionLocal()
    pc = db.query(PromoCode).filter(PromoCode.id == pc_id).first()
    if pc:
        pc.active = False
        db.commit()
        await c.answer("✅ Промокод удален.", show_alert=True)
    db.close()
    await adm_manage_promo_codes(c.message)

@dp.callback_query(F.data == "admin_back_promo_codes")
async def admin_back_promo_codes_callback(c: types.CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return
    await state.clear()
    await adm_manage_promo_codes(c.message)
    await c.answer()

@dp.callback_query(F.data == "admin_back_main")
async def admin_back_main_callback(c: types.CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return
    await c.message.delete()
    await c.answer()

@dp.message(lambda m: m.text and m.text.strip() in ("💳 Пополнить пользователю", "Пополнить пользователю"))
async def adm_topup_start(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID: return
    await m.answer(
        "💳 <b>ПОПОЛНЕНИЕ БАЛАНСА ПОЛЬЗОВАТЕЛЯ</b>\n\n"
        "Введите Telegram ID пользователя:",
        reply_markup=get_admin_menu_kb(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.topup_user_id)

@dp.message(F.text == "⚖️ Установить баланс")
async def adm_set_balance_start(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await m.answer(
        "⚖️ <b>КОРРЕКТИРОВКА БАЛАНСА</b>\n\n"
        "Введите Telegram ID пользователя:",
        reply_markup=get_admin_menu_kb(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.set_balance_user_id)

@dp.message(AdminStates.set_balance_user_id)
async def adm_set_balance_user_id(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        uid = int((m.text or "").strip())
    except Exception:
        return await m.answer("❌ Введите корректный числовой Telegram ID.", parse_mode="HTML")

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    db.close()
    if not user:
        return await m.answer("❌ Пользователь не найден. Проверьте ID.", parse_mode="HTML")

    await state.update_data(set_balance_uid=uid)
    cur_bal = user_balance(user)
    await m.answer(
        f"✅ Пользователь найден: <code>{uid}</code>\n"
        f"💰 Текущий баланс: <b>${cur_bal:.2f}</b>\n\n"
        "Введите новое точное значение баланса в USD:",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.set_balance_amount)

@dp.message(AdminStates.set_balance_amount)
async def adm_set_balance_amount(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    uid = data.get("set_balance_uid")
    if not uid:
        await state.clear()
        return await m.answer("❌ Сессия корректировки сброшена. Повторите заново.", reply_markup=get_admin_kb(), parse_mode="HTML")

    try:
        new_balance_value = float((m.text or "").replace(",", ".").strip())
        if new_balance_value < 0:
            return await m.answer("❌ Баланс не может быть отрицательным.", parse_mode="HTML")
    except Exception:
        return await m.answer("❌ Введите сумму числом, например: 0, 5, 12.5", parse_mode="HTML")

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    if not user:
        db.close()
        await state.clear()
        return await m.answer("❌ Пользователь не найден. Операция отменена.", reply_markup=get_admin_kb(), parse_mode="HTML")

    old_balance = user_balance(user)
    user.balance = new_balance_value
    db.commit()
    db.close()
    add_log(m.from_user.id, f"Админ установил баланс user={uid}: ${old_balance:.2f} -> ${new_balance_value:.2f}")
    await m.answer(
        f"✅ Баланс пользователя <code>{uid}</code> обновлен.\n"
        f"📉 Было: <b>${old_balance:.2f}</b>\n"
        f"📈 Стало: <b>${new_balance_value:.2f}</b>",
        reply_markup=get_admin_kb(),
        parse_mode="HTML"
    )
    try:
        await bot.send_message(
            uid,
            f"⚖️ <b>БАЛАНС СКОРРЕКТИРОВАН АДМИНИСТРАТОРОМ</b>\n\n"
            f"💰 Новый баланс: <b>${new_balance_value:.2f}</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass

    await state.clear()

@dp.message(AdminStates.topup_user_id)
async def adm_topup_user_id(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        uid = int(m.text.strip())
    except Exception:
        return await m.answer("❌ Введите корректный числовой Telegram ID.", parse_mode="HTML")

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    db.close()
    if not user:
        return await m.answer("❌ Пользователь не найден. Проверьте ID.", parse_mode="HTML")

    await state.update_data(topup_uid=uid)
    await m.answer(
        f"✅ Пользователь найден: <code>{uid}</code>\n\n"
        "Теперь введите сумму пополнения в USD:",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.topup_amount)

@dp.message(AdminStates.topup_amount)
async def adm_topup_amount(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    data = await state.get_data()
    uid = data.get("topup_uid")
    if not uid:
        await state.clear()
        return await m.answer("❌ Сессия пополнения сброшена. Повторите заново.", reply_markup=get_admin_kb(), parse_mode="HTML")

    try:
        amount_usd = float((m.text or "").replace(",", ".").strip())
        if amount_usd <= 0:
            return await m.answer("❌ Сумма должна быть больше 0.", parse_mode="HTML")
    except Exception:
        return await m.answer("❌ Введите сумму числом, например: 10 или 12.5", parse_mode="HTML")

    db = SessionLocal()
    user = db.query(User).filter(User.user_id == uid).first()
    if not user:
        db.close()
        await state.clear()
        return await m.answer("❌ Пользователь не найден. Операция отменена.", reply_markup=get_admin_kb(), parse_mode="HTML")

    user.balance = user_balance(user) + amount_usd
    db.commit()
    new_balance = user_balance(user)
    db.close()

    add_log(m.from_user.id, f"Админ пополнил user={uid} на ${amount_usd:.2f}")
    await m.answer(
        f"✅ Пользователь <code>{uid}</code> пополнен.\n"
        f"💵 Начислено: <b>${amount_usd:.2f}</b>\n"
        f"💰 Новый баланс: <b>${new_balance:.2f}</b>",
        reply_markup=get_admin_kb(),
        parse_mode="HTML"
    )

    try:
        await bot.send_message(
            uid,
            f"💳 <b>БАЛАНС ПОПОЛНЕН АДМИНИСТРАТОРОМ</b>\n\n"
            f"💵 Начислено: <b>${amount_usd:.2f}</b>\n"
            f"💰 Текущий баланс: <b>${new_balance:.2f}</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass

    await state.clear()

@dp.message(AdminStates.search_id)
async def adm_search_exec(m: types.Message, state: FSMContext):
    try:
        uid = int(m.text)
        db = SessionLocal()
        u = db.query(User).filter(User.user_id == uid).first()
        if not u: 
            db.close()
            return await m.answer("❌ Юзер не найден.")

        accounts_count = db.query(Account).filter(Account.owner_id == uid).count()
        campaigns = db.query(Campaign).filter(Campaign.owner_id == uid).order_by(Campaign.created_at.desc()).all()
        logs = db.query(Log).filter(Log.user_id == uid).order_by(Log.timestamp.desc()).limit(10).all()
        db.close()

        total_campaigns = len(campaigns)
        total_sent = sum(c.successful_count for c in campaigns)
        total_failed = sum(c.failed_count for c in campaigns)
        total_clicks = sum(c.clicks for c in campaigns)
        created_at = u.created_at.strftime("%d.%m.%Y %H:%M") if u.created_at else "—"

        campaigns_preview = "\n".join(
            [
                f"• <b>{html.escape(c.name or 'Без названия')}</b> | чатов: {len(parse_campaign_chats(c.chats))} | "
                f"успех: {c.successful_count} | ошибки: {c.failed_count} | клики: {c.clicks}"
                for c in campaigns[:8]
            ]
        ) or "—"

        logs_preview = "\n".join(
            [f"• {html.escape(l.action or '—')} <i>({l.timestamp.strftime('%d.%m %H:%M') if l.timestamp else '—'})</i>" for l in logs]
        ) or "—"
        
        kb = InlineKeyboardBuilder()
        kb.row(
            types.InlineKeyboardButton(text="⛔ Заблокировать", callback_data=f"ban_user_{u.user_id}")
        )
        kb.row(types.InlineKeyboardButton(text="✅ Разблокировать", callback_data=f"unban_user_{u.user_id}"))
        plan_key = (u.subscription_plan or "none").lower()
        plan = get_plan_details(plan_key)
        plan_label = plan["label"]["ru"] if plan else "Нет подписки"
        status = format_subscription_status(u, "ru")
        subscription_until = u.subscription_until.strftime("%Y-%m-%d %H:%M") if u.subscription_until else "—"
        if u.subscription_until and plan:
            start_dt = u.subscription_until - timedelta(days=plan.get("duration_days", 0))
            activated_at = start_dt.strftime("%Y-%m-%d %H:%M") if plan.get("duration_days") else "—"
        else:
            activated_at = "—"

        await m.answer(
            f"🧾 <b>ПОЛНЫЙ ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            f"🆔 <b>ID:</b> <code>{u.user_id}</code>\n"
            f"👤 <b>Username:</b> @{u.username or '—'}\n"
            f"📅 <b>Регистрация:</b> {created_at}\n"
            f"💰 <b>Баланс:</b> ${user_balance(u):.2f}\n"
            f"📱 <b>Подключено аккаунтов:</b> {accounts_count}\n"
            f"📦 <b>План:</b> {plan_label}\n"
            f"⏳ <b>Подписка:</b> {status}\n"
            f"🟢 <b>Активна до:</b> {subscription_until}\n"
            f"🕒 <b>Активирована:</b> {activated_at}\n"
            f"🚀 <b>Успешных отправок (общ.):</b> {u.successful_spams}\n\n"
            f"📊 <b>СТАТИСТИКА КАМПАНИЙ</b>\n"
            f"• Кол-во кампаний: <b>{total_campaigns}</b>\n"
            f"• Успешных отправок: <b>{total_sent}</b>\n"
            f"• Ошибок: <b>{total_failed}</b>\n"
            f"• Клики: <b>{total_clicks}</b>\n\n"
            f"📁 <b>КАМПАНИИ (до 8):</b>\n{campaigns_preview}\n\n"
            f"📜 <b>ПОСЛЕДНИЕ ЛОГИ (10):</b>\n{logs_preview}",
            reply_markup=kb.as_markup(), parse_mode="HTML"
        )
        await state.clear()
    except:
        await m.answer("❌ Введите числовой ID.")

@dp.message(lambda m: ui_match("help", m.text))
async def help_cmd(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    header = "How to use" if lang == "en" else ("Як користуватися" if lang == "uk" else "Как пользоваться")
    description = []
    footer = "Use the buttons below for quick help and access." if lang == "en" else ("Використовуйте кнопки нижче для швидкої допомоги та доступу." if lang == "uk" else "Используйте кнопки ниже для быстрой помощи и доступа.")
    kb = InlineKeyboardBuilder()
    if lang == "ru":
        buttons = [
            ("👤 Профиль", "help_profile"),
            ("💰 Пополнить баланс", "help_topup"),
            ("🗓️ Подписка", "help_subscription"),
            ("🔍 Парсер", "help_parser"),
            ("➕ Инвайтер", "help_inviter"),
            ("🔎 Поиск каналов", "help_search_channels"),
            ("🧠 Нейрокомент", "help_neurocomment"),
            ("🤖 Автоответ", "help_auto_reply"),
        ]
    elif lang == "uk":
        buttons = [
            ("👤 Профіль", "help_profile"),
            ("💰 Поповнити баланс", "help_topup"),
            ("🗓️ Підписка", "help_subscription"),
            ("🔍 Парсер", "help_parser"),
            ("➕ Інвайтер", "help_inviter"),
            ("🔎 Пошук каналів", "help_search_channels"),
            ("🧠 Нейрокомент", "help_neurocomment"),
            ("🤖 Автовідповідь", "help_auto_reply"),
        ]
    else:
        buttons = [
            ("👤 Profile", "help_profile"),
            ("💰 Top up balance", "help_topup"),
            ("🗓️ Subscription", "help_subscription"),
            ("🔍 Parser", "help_parser"),
            ("➕ Inviter", "help_inviter"),
            ("🔎 Search channels", "help_search_channels"),
            ("🧠 Neurocomment", "help_neurocomment"),
            ("🤖 Auto reply", "help_auto_reply"),
        ]
    for text, callback_data in buttons:
        kb.row(types.InlineKeyboardButton(text=text, callback_data=callback_data))
    await m.answer(
        format_panel(header, description, footer),
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("help_"))
async def help_topic_callback(c: types.CallbackQuery):
    lang = get_user_lang(c.from_user.id)
    await c.answer()
    if c.data == "help_profile":
        title = "Profile" if lang == "en" else ("Профіль" if lang == "uk" else "Профиль")
        lines = [
            "View your ID, connected accounts, balance, current subscription and referral link." if lang == "en" else ("Перегляньте свій ID, підключені акаунти, баланс, поточну підписку та реферальне посилання." if lang == "uk" else "Просмотрите свой ID, подключенные аккаунты, баланс, текущую подписку и реферальную ссылку."),
            "Activate your 1-day trial or top up balance from this menu." if lang == "en" else ("Активуйте свій 1-денний trial або поповніть баланс у цьому меню." if lang == "uk" else "Активируйте свой 1-дневный trial или пополните баланс в этом меню."),
            "Use it first to unlock tool access." if lang == "en" else ("Використайте його спочатку, щоб розблокувати доступ до інструментів." if lang == "uk" else "Используйте его сначала, чтобы разблокировать доступ к инструментам."),
        ]
    elif c.data == "help_topup":
        title = "Top up balance" if lang == "en" else ("Поповнення балансу" if lang == "uk" else "Пополнение баланса")
        lines = [
            "Add funds to your account using CryptoBot or card payment." if lang == "en" else ("Додайте кошти на свій рахунок за допомогою CryptoBot або картки." if lang == "uk" else "Добавьте средства на свой счет с помощью CryptoBot или карты."),
            "Balance is required for subscription purchases and some paid actions." if lang == "en" else ("Баланс потрібен для покупки підписок та деяких платних дій." if lang == "uk" else "Баланс нужен для покупки подписок и некоторых платных действий."),
            "Open Profile and choose Top up balance to start." if lang == "en" else ("Відкрийте Профіль та оберіть Поповнити баланс." if lang == "uk" else "Откройте Профиль и выберите Пополнить баланс."),
        ]
    elif c.data == "help_subscription":
        title = "Subscription" if lang == "en" else ("Підписка" if lang == "uk" else "Подписка")
        lines = [
            "Select one of the available plans in the subscription menu." if lang == "en" else ("Виберіть один із доступних планів у меню підписки." if lang == "uk" else "Выберите один из доступных планов в меню подписки."),
            "Trial is a separate 1-day plan with Start-level features." if lang == "en" else ("Trial — окремий 1-денний план з можливостями Start." if lang == "uk" else "Trial — отдельный 1-дневный план с возможностями Start."),
            "Trial is the only free access option; buy a paid subscription to continue." if lang == "en" else ("Trial — єдиний безкоштовний варіант; купіть платну підписку для продовження." if lang == "uk" else "Trial — единственный бесплатный вариант; купите платную подписку для продолжения."),
        ]
    elif c.data == "help_parser":
        title = "Parser" if lang == "en" else ("Парсер" if lang == "uk" else "Парсер")
        lines = [
            "Search chats and collect active users for later invite campaigns." if lang == "en" else ("Шукайте чати та збирайте активних користувачів для майбутніх запрошень." if lang == "uk" else "Ищите чаты и собирайте активных пользователей для будущих приглашений."),
            "Parser usage is limited by your plan monthly quota." if lang == "en" else ("Використання парсера обмежено місячним лімітом вашого плану." if lang == "uk" else "Использование парсера ограничено месячным лимитом вашего плана."),
            "Open Tools and choose Parser to start." if lang == "en" else ("Відкрийте Інструменти та оберіть Парсер, щоб почати." if lang == "uk" else "Откройте Инструменты и выберите Парсер, чтобы начать."),
        ]
    elif c.data == "help_inviter":
        title = "Inviter" if lang == "en" else ("Інвайтер" if lang == "uk" else "Инвайтер")
        lines = [
            "Invite parsed users to your channel or group." if lang == "en" else ("Запрошуйте спарсених користувачів до свого каналу або групи." if lang == "uk" else "Приглашайте спарсенных пользователей в ваш канал или группу."),
            "Inviter works within the monthly limit of your subscription." if lang == "en" else ("Інвайтер працює в межах місячного ліміту підписки." if lang == "uk" else "Инвайтер работает в пределах месячного лимита подписки."),
            "If your plan does not include Inviter, upgrade subscription." if lang == "en" else ("Якщо ваш план не включає Інвайтер, оновіть підписку." if lang == "uk" else "Если ваш план не включает Инвайтер, обновите подписку."),
        ]
    elif c.data == "help_search_channels":
        title = "Search channels" if lang == "en" else ("Пошук каналів" if lang == "uk" else "Поиск каналов")
        lines = [
            "Find channels and groups by keywords and filters." if lang == "en" else ("Знаходьте канали та групи за ключовими словами та фільтрами." if lang == "uk" else "Находите каналы и группы по ключевым словам и фильтрам."),
            "This feature is also gated by your active subscription." if lang == "en" else ("Ця функція також доступна за активною підпискою." if lang == "uk" else "Эта функция также доступна при активной подписке."),
            "Open Tools and choose Search channels to use it." if lang == "en" else ("Відкрийте Інструменти та оберіть Пошук каналів." if lang == "uk" else "Откройте Инструменты и выберите Поиск каналов."),
        ]
    elif c.data == "help_neurocomment":
        title = "Neurocomment" if lang == "en" else ("Нейрокомент" if lang == "uk" else "Нейрокоммент")
        lines = [
            "Generate comment text automatically for your campaigns." if lang == "en" else ("Автоматично генеруйте текст коментарів для кампаній." if lang == "uk" else "Автоматически генерируйте текст комментариев для кампаний."),
            "You need at least one connected account and active subscription." if lang == "en" else ("Потрібен хоча б один підключений акаунт та активна підписка." if lang == "uk" else "Нужен хотя бы один подключенный аккаунт и активная подписка."),
            "Open Tools and choose Neurocomment to configure it." if lang == "en" else ("Відкрийте Інструменти та оберіть Нейрокомент." if lang == "uk" else "Откройте Инструменты и выберите Нейрокоммент."),
        ]
    elif c.data == "help_auto_reply":
        title = "Auto reply" if lang == "en" else ("Автовідповідь" if lang == "uk" else "Автоответ")
        lines = [
            "Set up automatic replies for your connected accounts." if lang == "en" else ("Налаштуйте автоматичні відповіді для підключених акаунтів." if lang == "uk" else "Настройте автоматические ответы для подключенных аккаунтов."),
            "Requires active subscription and at least one account." if lang == "en" else ("Потребує активної підписки та хоча б одного акаунта." if lang == "uk" else "Требует активной подписки и хотя бы одного аккаунта."),
            "Open Tools and choose Auto reply to configure." if lang == "en" else ("Відкрийте Інструменти та оберіть Автовідповідь." if lang == "uk" else "Откройте Инструменты и выберите Автоответ."),
        ]
    else:
        return

    await c.message.answer(format_panel(title, lines, None), parse_mode="HTML")

@dp.message(F.text == "👥 Рефералы")
async def ref_cmd(m: types.Message):
    """Показать реферальную информацию"""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    
    if not user:
        db.close()
        return await m.answer("❌ Пользователь не найден")
    
    # Подсчитываем рефералов
    referrals = db.query(Referral).filter(Referral.referrer_id == m.from_user.id).all()
    total_referrals = len(referrals)
    total_commission = sum(r.commission_earned for r in referrals)
    
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{user.referral_code}"
    
    text = (
        f"👥 <b>РЕФЕРАЛЬНАЯ ПРОГРАММА</b>\n\n"
        f"🔗 <b>Ваша ссылка:</b>\n<code>{ref_link}</code>\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"👤 Приглашено: <b>{total_referrals}</b>\n"
        f"💰 Комиссия: <b>${total_commission:.2f}</b>\n\n"
        f"📌 <b>Как это работает:</b>\n"
        f"• Приглашайте друзей по вашей реферальной ссылке\n"
        f"• За каждый платеж реферала вы получаете 10% комиссию\n"
        f"• Комиссия автоматически добавляется на ваш баланс\n"
        f"• Выводите в криптовалюте через /pay\n\n"
        f"🎁 <b>Рефералы:</b>"
    )
    
    if referrals:
        for idx, ref in enumerate(referrals[:10], 1):
            text += f"\n{idx}. Комиссия: ${ref.commission_earned:.2f}"
    else:
        text += "\nПока нет рефералов"
    
    db.close()
    
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="📋 Копировать ссылку", callback_data="copy_ref"))
    kb.row(types.InlineKeyboardButton(text="🏠 Главное меню", callback_data="close"))
    
    await m.answer(text, reply_markup=kb.as_markup(), parse_mode="HTML")

@dp.callback_query(F.data == "copy_ref")
async def copy_ref_link(c: types.CallbackQuery):
    """Показать реф. ссылку для копирования"""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == c.from_user.id).first()
    db.close()
    
    if not user:
        return await c.answer("❌ Ошибка", show_alert=True)

    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{user.referral_code}"

    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="🔗 Открыть ссылку", url=ref_link))

    await c.message.edit_text(
        f"📋 <b>ВАША РЕФЕРАЛЬНАЯ ССЫЛКА:</b>\n\n<code>{ref_link}</code>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

# Алиасы для новых названий кнопок (UI 2.0)
@dp.message(F.text == "📞 Поддержка")
async def support_cmd_short(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    await m.answer((f"💬 <b>Contact support:</b>\n{SUPPORT_LINK}" if lang == "en" else (f"💬 <b>Зв'язок з підтримкою:</b>\n{SUPPORT_LINK}" if lang == "uk" else f"💬 <b>Связь с админом:</b>\n{SUPPORT_LINK}")), parse_mode="HTML")

@dp.message(F.text == "💰 Баланс")
async def balance_cmd(m: types.Message):
    """Команда пополнения баланса под новым названием кнопки"""
    await cmd_pay(m)

@dp.message(F.text == "📁 Кампании")
async def campaigns_cmd(m: types.Message):
    """Команда кампаний под новым названием кнопки"""
    await my_campaigns(m)

@dp.message(F.text == "🛑 Стоп")
async def stop_cmd(m: types.Message):
    """Остановить рассылку с новым названием кнопки"""
    await stop_spam(m)

@dp.message(F.text == "📊 Статус")
async def status_short(m: types.Message):
    """Статус рассылки с коротким названием"""
    await spam_status(m)

@dp.message(F.text == "📂 Аккаунты")
async def accounts_cmd(m: types.Message):
    """Мои аккаунты с коротким названием"""
    await my_accs(m)

@dp.message(F.text == "➕ Аккаунт")
async def add_account_cmd(m: types.Message):
    """Добавить аккаунт с коротким названием"""
    await add_acc_start(m, FSMContext(storage=MemoryStorage()))

@dp.message(lambda m: ui_match("support", m.text))
async def support_cmd(m: types.Message):
    lang = get_user_lang(m.from_user.id)
    await m.answer((f"💬 <b>Contact support:</b>\n{SUPPORT_LINK}" if lang == "en" else (f"💬 <b>Зв'язок з підтримкою:</b>\n{SUPPORT_LINK}" if lang == "uk" else f"💬 <b>Связь с админом:</b>\n{SUPPORT_LINK}")), parse_mode="HTML")

@dp.message(Command("status"))
async def status_cmd(m: types.Message):
    """Показывает баланс пользователя"""
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    if not user:
        db.close()
        return await m.answer("❌ Пользователь не найден.", parse_mode="HTML")
    bal = user_balance(user)
    status_text = (
        f"📊 <b>СТАТУС АККАУНТА</b>\n\n"
        f"💰 <b>Баланс:</b> <b>${bal:.2f}</b>\n"
        f"📈 <b>Лимит по тарифу:</b> <b>~{int(bal * MESSAGES_PER_USD)}</b> сообщений\n"
        f"📈 <b>Успешных рассылок:</b> <b>{user.successful_spams}</b>\n\n"
        f"{'✅ Вы можете запускать рассылку.' if bal > 0 else '⚠️ Пополните баланс для продолжения рассылки.'}"
    )
    
    db.close()
    await m.answer(status_text, parse_mode="HTML")

# --- [ ОБРАБОТЧИКИ ПАРСЕРА И ИНВАЙТЕРА ] ---

@dp.message(lambda m: ui_match("parser", m.text))
async def parser_start(m: types.Message, state: FSMContext):
    """Главное меню парсера"""
    lang = get_user_lang(m.from_user.id)
    has_sub, err_msg = await check_plan_access(m.from_user.id, lang, "parser")
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        await m.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
        return

    # Проверка лимита вызовов парсера
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    reset_usage_if_needed(user)
    parser_limit = get_user_parser_limit(user)
    if hasattr(user, 'parser_calls_month') and user.parser_calls_month >= parser_limit:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        await m.answer(f"❌ <b>Лимит парсера исчерпан</b>\n\nИспользовано: {user.parser_calls_month}/{parser_limit}\nСброс через месяц.", reply_markup=kb.as_markup(), parse_mode="HTML")
        db.close()
        return
    plan_summary = get_user_plan_summary(user, lang)
    db.close()

    await state.set_state(UserStates.parser_menu)
    await m.answer(
        f"{plan_summary}\n\n🔍 <b>ПАРСЕР ЧАТОВ</b>\n\n"
        "Выберите функцию:",
        reply_markup=get_parser_menu_kb(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "parser_back", UserStates.parser_menu)
async def parser_back(c: types.CallbackQuery):
    """Вернуться в главное меню парсера"""
    await c.message.edit_text(
        "🔍 <b>ПАРСЕР ЧАТОВ</b>\n\n"
        "Выберите функцию:",
        reply_markup=get_parser_menu_kb(),
        parse_mode="HTML"
    )
    await c.answer()

@dp.callback_query(F.data == "parser_search_words")
async def parser_search_words(c: types.CallbackQuery, state: FSMContext):
    """Поиск по словам"""
    await state.set_state(UserStates.parser_source)
    await c.message.edit_text(
        "🔤 <b>Поиск по словам</b>\n\n"
        "Введите ссылку на чат-источник (например, @chat или https://t.me/chat):",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="parser_back")
        ).as_markup()
    )
    await c.answer()

@dp.callback_query(F.data == "parser_search_links")
async def parser_search_links(c: types.CallbackQuery, state: FSMContext):
    """Поиск по ссылкам"""
    await state.set_state(UserStates.parser_source)
    await c.message.edit_text(
        "🔗 <b>Поиск по ссылкам</b>\n\n"
        "Введите ссылку на чат-источник:",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="parser_back")
        ).as_markup()
    )
    await c.answer()

@dp.callback_query(F.data == "parser_parse_members")
async def parser_parse_members(c: types.CallbackQuery, state: FSMContext):
    """Парсить людей из чата"""
    await state.set_state(UserStates.parser_source)
    await c.message.edit_text(
        "👥 <b>Парсер участников</b>\n\n"
        "Введите ссылку на чат для парсинга участников:",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="parser_back")
        ).as_markup()
    )
    await c.answer()

@dp.callback_query(F.data == "parser_settings")
async def parser_settings(c: types.CallbackQuery, state: FSMContext):
    """Настройки парсера (фильтры)"""
    state_data = await state.get_data()
    filters = state_data.get("filters", {})
    
    await state.set_state(UserStates.parser_menu)
    
    # Строим текст с установленными фильтрами
    filters_info = ""
    if filters:
        filters_info = "\n\n<b>Установленные фильтры:</b>\n" + "\n".join([f"✅ • {k}: {v}" for k, v in filters.items()])
    
    await c.message.edit_text(
        "⚙️ <b>Настройки фильтров</b>\n\n"
        "Установите параметры фильтрации:" + filters_info,
        reply_markup=get_parser_filter_kb()
    )
    await c.answer()

@dp.callback_query(F.data.startswith("filter_"))
async def parser_filter_options(c: types.CallbackQuery, state: FSMContext):
    """Обработка выбора фильтра"""
    filter_type = c.data.replace("filter_", "")
    
    filters = {
        "activity": ("🟢 <b>Активность</b>\n\nВыберите период активности:", 
                    ["Нет", "1 день", "1 неделя", "1 месяц", "3 месяца"]),
        "messages": ("💬 <b>Минимум сообщений</b>\n\nВыберите минимум:", 
                    ["Нет", "1-5", "5-10", "10-50", "50+"]),
        "avatar": ("🖼️ <b>Аватар</b>\n\nВыберите опцию:", 
                  ["Любые", "С аватаром", "Без аватара"]),
        "bots": ("🤖 <b>Боты</b>\n\nВыберите опцию:", 
                ["Любые", "Только боты", "Без ботов"]),
        "deleted": ("🗑️ <b>Удаленные аккаунты</b>\n\nВыберите опцию:", 
                   ["Включить", "Исключить"]),
        "premium": ("⭐ <b>Premium аккаунты</b>\n\nВыберите опцию:", 
                   ["Любые", "Только Premium", "Без Premium"]),
        "format": ("📊 <b>Формат экспорта</b>\n\nВыберите формат:", 
                  ["TXT", "Excel"])
    }
    
    if filter_type in filters:
        title, options = filters[filter_type]
        kb = InlineKeyboardBuilder()
        for opt in options:
            kb.row(types.InlineKeyboardButton(text=opt, callback_data=f"set_{filter_type}_{opt}"))
        kb.row(types.InlineKeyboardButton(text="🔙 Назад", callback_data="parser_settings"))
        
        await c.message.edit_text(title, reply_markup=kb.as_markup(), parse_mode="HTML")
        await c.answer()

@dp.callback_query(F.data.startswith("set_"))
async def parser_set_filter(c: types.CallbackQuery, state: FSMContext):
    """Установить значение фильтра"""
    data_parts = c.data.split("_", 2)
    if len(data_parts) >= 3:
        filter_type = data_parts[1]
        value = "_".join(data_parts[2:])
        state_data = await state.get_data()
        filters = state_data.get("filters", {})
        filters[filter_type] = value
        await state.update_data(filters=filters)
        
        await c.answer(f"✅ Установлено: {value}", show_alert=False)
        # Вернуться к меню фильтров
        filters_text = "\n".join([f"✅ • {k}: {v}" for k, v in filters.items()])
        await c.message.edit_text(
            "⚙️ <b>Настройки фильтров</b>\n\n"
            f"Установленные фильтры:\n" +
            (filters_text if filters_text else "❌ Фильтры не установлены") +
            "\n\nЗагрузите список пользователей для парсинга.",
            reply_markup=get_parser_filter_kb()
        )

@dp.callback_query(F.data == "parser_download")
async def parser_download(c: types.CallbackQuery, state: FSMContext):
    """Скачать результаты парсера"""
    db = SessionLocal()
    parsed_users = db.query(ParsedUser).filter(ParsedUser.owner_id == c.from_user.id).all()
    db.close()
    
    if not parsed_users:
        await c.answer("❌ Нет спарсенных пользователей.", show_alert=True)
        return
    
    # Создать TXT файл
    lines = []
    for pu in parsed_users:
        username = f"@{pu.username}" if pu.username else f"[ID: {pu.user_id}]"
        lines.append(f"{pu.user_id} | {username} | {pu.first_name or ''} {pu.last_name or ''}")
    
    txt_content = "\n".join(lines)
    txt_file = io.BytesIO(txt_content.encode('utf-8'))
    
    await c.message.answer_document(
        FSInputFile(txt_file, filename=f"parsed_users_{int(datetime.now().timestamp())}.txt"),
        caption="📥 Результаты парсинга"
    )
    await c.answer()

@dp.message(UserStates.parser_source)
async def parser_process_source(m: types.Message, state: FSMContext):
    """Обработка ссылки на источник для парсера"""
    source = m.text.strip()
    if not source:
        return await m.answer("❌ Ссылка не может быть пустой.")
    
    state_data = await state.get_data()
    search_type = state_data.get("search_type", "members")
    
    await state.update_data(source=source)
    await state.set_state(UserStates.parser_search_query)
    
    if search_type == "members":
        await m.answer(
            "Введите количество пользователей для парсинга (0 = весь чат):",
            reply_markup=get_cancel_kb(get_user_lang(m.from_user.id))
        )
    else:
        await m.answer(
            "Введите поисковый запрос:",
            reply_markup=get_cancel_kb(get_user_lang(m.from_user.id))
        )

@dp.message(UserStates.parser_search_query)
async def parser_process_query(m: types.Message, state: FSMContext):
    """Обработка поискового запроса или количества"""
    lang = get_user_lang(m.from_user.id)
    query = m.text.strip()
    if not query:
        return await m.answer("❌ Введите корректное значение.")
    
    state_data = await state.get_data()
    source = state_data.get("source")
    
    if not source:
        await state.clear()
        return await m.answer("❌ Источник потерян. Начните заново.", reply_markup=get_cancel_kb(lang))
    
    if not has_active_subscription(m.from_user.id):
        await state.clear()
        return await m.answer(get_subscription_required_message(lang), reply_markup=get_cancel_kb(lang), parse_mode="HTML")

    await state.clear()
    await m.answer("🔄 Парсим данные... Это может занять время.", reply_markup=get_cancel_kb(lang))

    # Запустить парсинг (используем существующую функцию)
    try:
        count = int(query)
    except ValueError:
        count = 0

    task = asyncio.create_task(run_parser_job(m.from_user.id, m.chat.id, source, count, 0.0))
    set_active_job(m.from_user.id, 'parser', task)

async def run_parser_job(user_id: int, chat_id: int, chat_link: str, count: int, cost: float = 0.0):
    try:
        result, txt_file = await parse_chat(user_id, chat_link, chat_id, count)
        if result.startswith("❌") and cost:
            refund_balance(user_id, cost)

        await bot.send_message(chat_id, result, parse_mode="HTML")
        if txt_file and os.path.exists(txt_file):
            safe_filename = f"parsed_users_{user_id}_{int(datetime.now().timestamp())}.txt"
            doc = FSInputFile(txt_file, filename=safe_filename)
            await bot.send_document(chat_id, doc, caption="📄 Результаты парсинга")
    finally:
        clear_active_job(user_id, 'parser')

async def get_inviter_status(user_id: int, state_data: dict) -> str:
    """Получить статус инвайтера"""
    db = SessionLocal()
    accounts = db.query(Account).filter(
        Account.owner_id == user_id,
        Account.approved == True
    ).all()
    db.close()
    
    parsed_targets = state_data.get("parsed_targets", [])
    target_channel = state_data.get("target_channel", None)
    selected_account_id = state_data.get("selected_account")
    pause_seconds = state_data.get("pause_seconds", 1)
    proxy_string = state_data.get("inviter_proxy")
    
    # Статусы с галочками
    targets_status = "✅" if parsed_targets else "❌"
    target_status = "✅" if target_channel else "❌"
    account_status = "✅" if selected_account_id else "❌"
    proxy_status = "✅" if proxy_string else "❌"
    pause_status = "✅"
    
    proxy_display = proxy_string if proxy_string else "не задан"
    if proxy_string and len(proxy_string) > 30:
        proxy_display = proxy_string[:27] + "..."
    
    # Форматируем данные
    target_display = target_channel if target_channel else "не выбран"
    selected_account_info = "не выбран"
    if selected_account_id:
        for acc in accounts:
            if acc.id == selected_account_id:
                selected_account_info = f"{acc.phone}"
                break
    
    status = (
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        f"{targets_status} 📥 Пользователей загружено: <b>{len(parsed_targets)}</b>\n"
        f"{target_status} 🎯 Целевой чат: <b>{target_display}</b>\n"
        f"{account_status} 👤 Аккаунт: <b>{selected_account_info}</b>\n"
        f"{proxy_status} 🧳 Прокси: <b>{html.escape(proxy_display)}</b>\n"
        f"{pause_status} ⏱️ Пауза: <b>{pause_seconds} сек</b>\n\n"
        f"Выберите действие:"
    )
    return status

@dp.message(lambda m: ui_match("inviter", m.text))
async def inviter_start(m: types.Message, state: FSMContext):
    """Главное меню инвайтера"""
    lang = get_user_lang(m.from_user.id)
    has_sub, err_msg = await check_plan_access(m.from_user.id, lang, "inviter")
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        await m.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
        return

    # Проверка лимита вызовов инвайтера
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    reset_usage_if_needed(user)
    inviter_limit = get_user_inviter_limit(user)
    if hasattr(user, 'inviter_calls_month') and user.inviter_calls_month >= inviter_limit:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        await m.answer(f"❌ <b>Лимит инвайтера исчерпан</b>\n\nИспользовано: {user.inviter_calls_month}/{inviter_limit}\nСброс через месяц.", reply_markup=kb.as_markup(), parse_mode="HTML")
        db.close()
        return
    plan_summary = get_user_plan_summary(user, lang)
    db.close()

    state_data = await state.get_data()
    await state.set_state(UserStates.inviter_menu)
    
    status = await get_inviter_status(m.from_user.id, state_data)
    await m.answer(f"{plan_summary}\n\n{status}", reply_markup=get_inviter_menu_kb(), parse_mode="HTML")

@dp.callback_query(F.data == "inviter_upload")
async def inviter_upload(c: types.CallbackQuery, state: FSMContext):
    """Загрузить список пользователей"""
    await state.set_state(UserStates.inviter_upload_list)
    await c.message.edit_text(
        "📥 <b>Загрузить список</b>\n\n"
        "Отправьте TXT-файл парсера с пользователями\n"
        "или список @username / ID каждый в новой строке:\n\n"
        "<b>Примеры:</b>\n"
        "• @username\n"
        "• 123456789\n"
        "• @user1, @user2, @user3",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="inviter_back")
        ).as_markup(),
        parse_mode="HTML"
    )
    await c.answer()

@dp.callback_query(F.data == "inviter_target")
async def inviter_target(c: types.CallbackQuery, state: FSMContext):
    """Выбрать целевой чат"""
    await state.set_state(UserStates.inviter_target_chat)
    await c.message.edit_text(
        "🎯 <b>Целевой чат</b>\n\n"
        "Введите ссылку на канал/группу для инвайта:\n\n"
        "<b>Примеры:</b>\n"
        "• @channel\n"
        "• https://t.me/mychannel",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="inviter_back")
        ).as_markup(),
        parse_mode="HTML"
    )
    await c.answer()

@dp.callback_query(F.data == "inviter_accounts")
async def inviter_accounts(c: types.CallbackQuery, state: FSMContext):
    """Выбрать аккаунты для инвайта"""
    db = SessionLocal()
    accounts = db.query(Account).filter(
        Account.owner_id == c.from_user.id,
        Account.approved == True
    ).all()
    db.close()
    
    if not accounts:
        await c.answer("❌ У вас нет подключенных аккаунтов.", show_alert=True)
        return
    
    state_data = await state.get_data()
    selected_account = state_data.get("selected_account")
    
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        prefix = "✅" if acc.id == selected_account else "  "
        kb.row(types.InlineKeyboardButton(
            text=f"{prefix} 👤 {acc.phone}", 
            callback_data=f"select_account_{acc.id}"
        ))
    kb.row(types.InlineKeyboardButton(text="🔙 Назад", callback_data="inviter_back"))
    
    await c.message.edit_text(
        "👤 <b>Выберите аккаунт для инвайта:</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await c.answer()

@dp.callback_query(F.data.startswith("select_account_"))
async def select_account(c: types.CallbackQuery, state: FSMContext):
    """Выбрать аккаунт"""
    account_id = int(c.data.split("_")[2])
    await state.update_data(selected_account=account_id)
    await c.answer("✅ Аккаунт выбран.", show_alert=False)
    
    # Показать меню выбора аккаунтов с обновленной галочкой
    await inviter_accounts(c, state)

@dp.callback_query(F.data == "inviter_settings")
async def inviter_settings(c: types.CallbackQuery, state: FSMContext):
    """Настройки инвайтера"""
    await state.set_state(UserStates.inviter_settings_pause)
    await c.message.edit_text(
        "⚙️ <b>Настройки инвайтера</b>\n\n"
        "Введите паузу между инвайтами (в секундах, например, 5):",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="inviter_back")
        ).as_markup()
    )
    await c.answer()

@dp.callback_query(F.data == "inviter_proxy")
async def inviter_proxy(c: types.CallbackQuery, state: FSMContext):
    """Установить прокси для инвайта"""
    await state.set_state(UserStates.inviter_proxy)
    await c.message.edit_text(
        "🧳 <b>Введите прокси</b>\n\n"
        "Формат: <code>ip:port</code> или <code>user:pass@ip:port</code>\n"
        "\nПример: <code>1.2.3.4:3128</code>\n"
        "\nПример: <code>login:pass@1.2.3.4:3128</code>",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="🔙 Назад", callback_data="inviter_back")
        ).as_markup(),
        parse_mode="HTML"
    )
    await c.answer()

@dp.message(UserStates.inviter_proxy)
async def inviter_proxy_handler(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    raw_proxy = (m.text or "").strip()
    proxy_config = parse_proxy_string(raw_proxy)
    if not proxy_config:
        return await m.answer(
            "❌ Неверный формат прокси. Введите <code>ip:port</code> или <code>user:pass@ip:port</code>.",
            parse_mode="HTML",
            reply_markup=get_cancel_kb(lang)
        )
    
    progress_msg = await m.answer(
        "🔄 <b>Проверка прокси...</b>",
        parse_mode="HTML"
    )
    
    result = await check_proxy_detailed(proxy_config)
    if not result["valid"]:
        try:
            await progress_msg.delete()
        except Exception:
            pass
        return await m.answer(
            f"❌ <b>Прокси не работает</b>\n\n<b>Ошибка:</b> {result.get('error', 'Неизвестная ошибка')}\n\nПопробуйте другой прокси.",
            parse_mode="HTML",
            reply_markup=get_cancel_kb(lang)
        )
    
    country = result.get("country", "N/A")
    city = result.get("city", "N/A")
    response_time = result.get("response_time", 0)
    
    try:
        await progress_msg.delete()
    except Exception:
        pass
    
    await state.update_data(inviter_proxy=raw_proxy)
    success_msg = f"✅ <b>Прокси проверен и сохранен</b>\n\n🌍 <b>Геолокация:</b> {country}, {city}\n⚡ <b>Время отклика:</b> {response_time:.2f}ms\n\n<code>{html.escape(raw_proxy)}</code>"
    await m.answer(success_msg, parse_mode="HTML")
    await state.set_state(UserStates.inviter_menu)
    await m.answer(
        await get_inviter_status(m.from_user.id, await state.get_data()),
        reply_markup=get_inviter_menu_kb(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "inviter_start_btn")
async def inviter_start_btn(c: types.CallbackQuery, state: FSMContext):
    """Запустить инвайт"""
    state_data = await state.get_data()
    targets = state_data.get("parsed_targets")
    channel = state_data.get("target_channel")
    selected_account = state_data.get("selected_account")
    proxy_string = state_data.get("inviter_proxy")
    
    if not targets:
        await c.answer("❌ Загрузите список пользователей.", show_alert=True)
        return
    
    if not channel:
        await c.answer("❌ Выберите целевой чат.", show_alert=True)
        return
    
    if not has_active_subscription(c.from_user.id):
        return await c.answer(get_subscription_required_message(get_user_lang(c.from_user.id)), show_alert=True)

    await state.set_state(UserStates.inviter_running)
    await c.message.edit_text(
        f"🔄 <b>Инвайт запущен</b>\n\n"
        f"Целевой чат: {channel}\n"
        f"Пользователей: {len(targets)}\n\n"
        f"Статус: Идет инвайт...",
        reply_markup=InlineKeyboardBuilder().row(
            types.InlineKeyboardButton(text="⏹️ Стоп", callback_data="inviter_stop_btn")
        ).as_markup()
    )
    cost = 0.0
    
    task = asyncio.create_task(run_invite_job(
        c.from_user.id, 
        c.message.chat.id, 
        len(targets), 
        channel, 
        cost, 
        targets,
        selected_account,
        proxy_string
    ))
    set_active_job(c.from_user.id, 'invite', task)
    await c.answer()

@dp.callback_query(F.data == "inviter_stop_btn")
async def inviter_stop_btn(c: types.CallbackQuery, state: FSMContext):
    """Остановить инвайт"""
    task = get_active_job(c.from_user.id, 'invite')
    if task and not task.done():
        task.cancel()
        clear_active_job(c.from_user.id, 'invite')
        await c.answer("✅ Инвайт остановлен.", show_alert=False)
    else:
        await c.answer("⚠️ Активный инвайт не найден.", show_alert=True)
    
    await state.clear()
    await c.message.edit_text(
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        "Выберите действие:",
        reply_markup=get_inviter_menu_kb()
    )

@dp.callback_query(F.data == "inviter_back")
async def inviter_back(c: types.CallbackQuery, state: FSMContext):
    """Назад в меню инвайтера"""
    await state.set_state(UserStates.inviter_menu)
    await c.message.edit_text(
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        "Выберите действие:",
        reply_markup=get_inviter_menu_kb()
    )
    await c.answer()

@dp.message(UserStates.inviter_upload_list)
async def inviter_upload_list_handler(m: types.Message, state: FSMContext):
    """Обработка загрузки списка"""
    parsed_targets = None
    
    if m.document:
        lines = await read_uploaded_chat_list(m.document)
        parsed_targets = parse_parser_file_targets(lines)
    else:
        text = (m.text or "").strip()
        if text:
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            parsed_targets = parse_parser_file_targets(lines)
    
    if not parsed_targets:
        return await m.answer("❌ Не удалось распознать пользователей. Проверьте формат файла.")
    
    await state.update_data(parsed_targets=parsed_targets)
    await m.answer(f"✅ Загружено {len(parsed_targets)} пользователей.")
    
    # Вернуться в меню
    await state.set_state(UserStates.inviter_menu)
    await m.answer(
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        "Выберите действие:",
        reply_markup=get_inviter_menu_kb()
    )

@dp.message(UserStates.inviter_target_chat)
async def inviter_target_chat_handler(m: types.Message, state: FSMContext):
    """Обработка выбора целевого чата"""
    channel = m.text.strip()
    if not channel:
        return await m.answer("❌ Ссылка не может быть пустой.")
    
    await state.update_data(target_channel=channel)
    await m.answer(f"✅ Целевой чат: {channel}")
    
    # Вернуться в меню
    await state.set_state(UserStates.inviter_menu)
    await m.answer(
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        "Выберите действие:",
        reply_markup=get_inviter_menu_kb()
    )

@dp.message(UserStates.inviter_settings_pause)
async def inviter_settings_pause_handler(m: types.Message, state: FSMContext):
    """Обработка настройки паузы"""
    try:
        pause = int(m.text.strip())
        if pause < 1:
            raise ValueError
    except ValueError:
        return await m.answer("❌ Введите корректное число (не менее 1).")
    
    await state.update_data(pause_seconds=pause)
    await m.answer(f"✅ Пауза установлена: {pause} сек")
    
    # Вернуться в меню
    await state.set_state(UserStates.inviter_menu)
    await m.answer(
        "➕ <b>ИНВАЙТЕР</b>\n\n"
        "Выберите действие:",
        reply_markup=get_inviter_menu_kb()
    )

# Старые обработчики инвайтера удалены - используются новые в меню выше

async def old_inviter_count_callback(c: types.CallbackQuery, state: FSMContext):
    if not has_active_subscription(c.from_user.id):
        return await c.answer(get_subscription_required_message(get_user_lang(c.from_user.id)), show_alert=True)
    count = int(c.data.split("_")[1])
    cost = 0.0
    data = await state.get_data()
    channel_link = data.get("channel_link")
    parsed_targets = data.get("parsed_targets")
    selected_account = data.get("selected_account")
    if not channel_link:
        await c.answer("❌ Сначала отправьте ссылку на канал/группу.", show_alert=True)
        return
    await state.update_data(count=count, invite_cost=cost)
    await state.clear()
    await c.message.answer(
        f"🔄 Инвайтим {count} пользователей в {channel_link}... Это может занять время.",
        reply_markup=get_invite_stop_kb()
    )
    task = asyncio.create_task(run_invite_job(c.from_user.id, c.message.chat.id, count, channel_link, cost, parsed_targets, selected_account))
    set_active_job(c.from_user.id, 'invite', task)
    await c.answer()

@dp.callback_query(F.data == "invite_cancel")
async def inviter_cancel_callback(c: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    invite_cost = data.get("invite_cost")
    if invite_cost:
        refund_balance(c.from_user.id, invite_cost)
    await state.clear()
    await c.message.edit_text("❌ Отменено.")
    await c.answer()

@dp.callback_query(F.data == "invite_stop")
async def inviter_stop_callback(c: types.CallbackQuery, state: FSMContext):
    task = get_active_job(c.from_user.id, 'invite')
    if not task or task.done():
        await c.answer("⚠️ Активный инвайт не найден.", show_alert=True)
        return
    task.cancel()
    clear_active_job(c.from_user.id, 'invite')
    await state.clear()
    try:
        await c.message.edit_text("❌ Инвайт остановлен пользователем.")
    except Exception:
        pass
    await c.answer("Инвайт остановлен.", show_alert=True)

@dp.message(UserStates.inviter_targets)
async def inviter_process_targets(m: types.Message, state: FSMContext):
    data = await state.get_data()
    parsed_targets = None

    if m.document:
        lines = await read_uploaded_chat_list(m.document)
        parsed_targets = parse_parser_file_targets(lines)
        if not parsed_targets:
            return await m.answer("❌ Не удалось распознать пользователей из файла. Убедитесь, что это TXT-файл парсера.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))
    else:
        text = (m.text or "").strip()
        if not text:
            return await m.answer("❌ Отправьте список @username или id, либо загрузите TXT-файл.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))
        if re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/", text, re.IGNORECASE):
            return await m.answer("❌ Сначала отправьте список целей, затем ссылку на канал/группу.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        parsed_targets = parse_parser_file_targets(lines)
        if not parsed_targets:
            return await m.answer("❌ Не найдено ни одного @username или id. Отправьте список корректных целей.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))

    await state.update_data(parsed_targets=parsed_targets)
    await state.set_state(UserStates.inviter_channel_link)
    await m.answer(
        f"✅ Файл/список загружен. Найдено {len(parsed_targets)} целей.\n\nТеперь отправьте ссылку на канал/группу для инвайта (например, @channel или https://t.me/channel).",
        reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)), parse_mode="HTML"
    )

@dp.message(UserStates.inviter_channel_link)
async def inviter_process_channel(m: types.Message, state: FSMContext):
    data = await state.get_data()
    parsed_targets = data.get("parsed_targets")

    if m.document:
        lines = await read_uploaded_chat_list(m.document)
        parsed_targets = parse_parser_file_targets(lines)
        if not parsed_targets:
            return await m.answer("❌ Не удалось распознать пользователей из файла. Убедитесь, что это TXT-файл парсера.")
        await state.update_data(parsed_targets=parsed_targets)
        return await m.answer(
            f"✅ Файл парсера загружен. Найдено {len(parsed_targets)} целей. Теперь отправьте ссылку на канал/группу для инвайта.",
            reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)), parse_mode="HTML"
        )

    channel_link = (m.text or "").strip()
    if not channel_link:
        await state.clear()
        return await m.answer("❌ Ссылка не может быть пустой.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))

    await state.update_data(channel_link=channel_link)
    await state.set_state(UserStates.inviter_count)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="20", callback_data="invite_20"))
    kb.row(types.InlineKeyboardButton(text="50", callback_data="invite_50"))
    await m.answer(
        "➕ <b>Инвайтер</b>\n\nТеперь введите количество пользователей для инвайта или выберите кнопку ниже.\n\n💳 Цена: 0.01 USD за пользователя.",
        reply_markup=kb.as_markup(), parse_mode="HTML"
    )

@dp.message(UserStates.inviter_count)
async def inviter_process_count(m: types.Message, state: FSMContext):
    try:
        count = int(m.text.strip())
        if count <= 0:
            raise ValueError
    except ValueError:
        return await m.answer("❌ Введите корректное число.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))

    if not has_active_subscription(m.from_user.id):
        return await m.answer(get_subscription_required_message(get_user_lang(m.from_user.id)), parse_mode="HTML")

    cost = 0.0
    data = await state.get_data()
    channel_link = data.get("channel_link")
    parsed_targets = data.get("parsed_targets")
    if not channel_link:
        await state.clear()
        return await m.answer("❌ Ссылка потеряна. Начните инвайтер заново.", reply_markup=get_cancel_kb(get_user_lang(m.from_user.id)))

    await state.clear()
    active = get_active_job(m.from_user.id, 'invite')
    if active and not active.done():
        refund_balance(m.from_user.id, cost)
        return await m.answer("⚠️ Уже выполняется задача инвайта. Дождитесь её окончания.", parse_mode="HTML")

    await m.answer(
        f"🔄 Инвайтим {count} пользователей в {channel_link}... Это может занять время.",
        reply_markup=get_invite_stop_kb()
    )
    task = asyncio.create_task(run_invite_job(m.from_user.id, m.chat.id, count, channel_link, cost, parsed_targets))
    set_active_job(m.from_user.id, 'invite', task)

async def run_invite_job(user_id: int, chat_id: int, count: int, channel_link: str, invite_cost: float, parsed_targets=None, account_id: int = None, proxy: str = None):
    try:
        result, txt_file = await invite_users(user_id, count, channel_link, parsed_targets, chat_id, account_id, proxy)
        if result.startswith("❌") and invite_cost:
            refund_balance(user_id, invite_cost)

        await bot.send_message(chat_id, result, parse_mode="HTML")
        if txt_file and os.path.exists(txt_file):
            safe_filename = f"invite_results_{int(datetime.now().timestamp())}.txt"
            doc = FSInputFile(txt_file, filename=safe_filename)
            await bot.send_document(chat_id, doc, caption="📄 Результаты инвайта")
    except asyncio.CancelledError:
        await bot.send_message(chat_id, "❌ Инвайт остановлен пользователем.")
        return
    finally:
        clear_active_job(user_id, 'invite')

# --- [ ОБРАБОТЧИКИ ПОИСКА КАНАЛОВ И СПАМА В КОММЕНТАРИИ ] ---

@dp.message(lambda m: ui_match("search_channels", m.text))
async def search_channels_start(m: types.Message, state: FSMContext):
    lang = get_user_lang(m.from_user.id)
    has_sub, err_msg = await check_plan_access(m.from_user.id, lang, "search_channels")
    if not has_sub:
        kb = InlineKeyboardBuilder()
        kb.row(types.InlineKeyboardButton(text=ui_label(lang, "subscription"), callback_data="subscription_menu"))
        return await m.answer(f"❌ {err_msg}", reply_markup=kb.as_markup())
    db = SessionLocal()
    user = db.query(User).filter(User.user_id == m.from_user.id).first()
    db.close()
    plan_summary = get_user_plan_summary(user, lang)
    await m.answer(
        f"{plan_summary}\n\n🔎 <b>Поиск каналов/групп</b>\n\nВведите ключевые слова или название канала/группы для поиска.",
        reply_markup=get_cancel_kb(lang), parse_mode="HTML"
    )
    await state.set_state(UserStates.search_query)

@dp.message(UserStates.search_query)
async def handle_search_query(message: types.Message, state: FSMContext):
    query = (message.text or "").strip()
    if not query:
        return await message.answer("❌ Введите запрос для поиска.")
    await state.update_data(search_query=query)
    kb = InlineKeyboardBuilder()
    kb.row(types.InlineKeyboardButton(text="Все", callback_data='search_type_all'))
    kb.row(types.InlineKeyboardButton(text="Каналы", callback_data='search_type_channels'))
    kb.row(types.InlineKeyboardButton(text="Группы", callback_data='search_type_groups'))
    await message.answer("Выберите тип поиска:", reply_markup=kb.as_markup())
    await state.set_state(UserStates.search_type)

@dp.callback_query(F.data.startswith('search_type_'), UserStates.search_type)
async def handle_search_type(callback: types.CallbackQuery, state: FSMContext):
    search_type = callback.data.split('_')[-1]  # all, channels, groups
    await state.update_data(search_type=search_type)
    await callback.message.edit_text("Введите минимальное количество подписчиков (или 0 для без минимума):")
    await state.set_state(UserStates.search_min_subs)

@dp.message(UserStates.search_min_subs)
async def handle_min_subs(message: types.Message, state: FSMContext):
    try:
        min_subs = int(message.text)
        await state.update_data(search_min_subs=min_subs)
        await message.answer("Введите максимальное количество подписчиков (или 0 для без максимума):", reply_markup=get_cancel_kb(get_user_lang(message.from_user.id)))
        await state.set_state(UserStates.search_max_subs)
    except ValueError:
        await message.answer("Введите число!")

@dp.message(UserStates.search_max_subs)
async def handle_max_subs(message: types.Message, state: FSMContext):
    try:
        max_subs = int(message.text)
        await state.update_data(search_max_subs=max_subs)
        await message.answer("Введите количество каналов/групп для поиска:", reply_markup=get_cancel_kb(get_user_lang(message.from_user.id)))
        await state.set_state(UserStates.search_limit)
    except ValueError:
        await message.answer("Введите число!")

@dp.message(UserStates.search_limit)
async def handle_search_limit(message: types.Message, state: FSMContext):
    try:
        limit = int(message.text)
        data = await state.get_data()
        search_query = data.get('search_query', '').strip()
        search_type = data.get('search_type', 'all')
        min_subs = data.get('search_min_subs', 0)
        max_subs = data.get('search_max_subs', 0)

        if not search_query:
            await state.clear()
            return await message.answer("❌ Запрос потерян. Начните поиск заново.")

        await message.answer("🔍 Ищу каналы/группы...")
        await run_search_job(message.from_user.id, message.chat.id, search_query, search_type, min_subs, max_subs, limit)
        await state.finish()
    except ValueError:
        await message.answer("Введите число!")

async def run_search_job(user_id: int, chat_id: int, query: str, target_type: str, min_subs: int, max_subs: int, limit: int):
    try:
        result, txt_file = await search_channels(user_id, query, target_type, min_subs, max_subs, limit, chat_id)
        if result.startswith("❌"):
            refund_balance(user_id, SEARCH_CHANNELS_COST_USD)

        await bot.send_message(chat_id, result, parse_mode="HTML")
        if txt_file and os.path.exists(txt_file):
            safe_query = re.sub(r"[^a-zA-Z0-9_-]+", "_", query.strip())[:100]
            safe_filename = f"search_channels_{safe_query}.txt" if safe_query else f"search_channels_{int(datetime.now().timestamp())}.txt"
            doc = FSInputFile(txt_file, filename=safe_filename)
            await bot.send_document(chat_id, doc, caption="📄 Найденные каналы")
    finally:
        clear_active_job(user_id, 'search')

# Для спама в комментарии: пока простая настройка
@dp.message(Command("comment_spam"))
async def comment_spam_start(m: types.Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return await m.answer("❌ Только для админа.")
    await state.set_state(UserStates.comment_spam_channel)
    await m.answer("Отправьте ID канала для спама в комментарии.")

@dp.message(UserStates.comment_spam_channel)
async def comment_spam_channel_process(m: types.Message, state: FSMContext):
    try:
        channel_id = int(m.text.strip())
        await state.update_data(channel_id=channel_id)
        await state.set_state(UserStates.comment_spam_text)
        await m.answer("Отправьте текст комментария.")
    except ValueError:
        await m.answer("❌ Введите корректный ID канала.")

@dp.message(UserStates.comment_spam_text)
async def comment_spam_text_process(m: types.Message, state: FSMContext):
    data = await state.get_data()
    channel_id = data.get("channel_id")
    text = m.text.strip()
    await state.clear()
    if not text:
        return await m.answer("❌ Текст не может быть пустым.")

    result = await setup_comment_spam(ADMIN_ID, channel_id, text)
    await m.answer(result)

import threading
import uvicorn
from fastapi import FastAPI

# Проверка работоспособности прокси
async def check_proxy(proxy: dict) -> bool:
    """Проверка работоспособности прокси."""
    proxy_type = proxy.get("type", "http")
    http_test_url = "http://example.com"

    async def check_http(proxy_url: str) -> bool:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(http_test_url, proxy=proxy_url, timeout=5) as response:
                    return response.status == 200
        except Exception as e:
            logging.debug(f"HTTP proxy check failed: {proxy_url}. Error: {e}")
        return False

    def check_socks(proxy_config: dict, socks_type: str) -> bool:
        try:
            sock = socks.socksocket()
            proxy_const = socks.SOCKS5 if socks_type == "socks5" else socks.SOCKS4
            sock.set_proxy(
                proxy_const,
                proxy_config["ip"],
                proxy_config["port"],
                username=proxy_config.get("username"),
                password=proxy_config.get("password")
            )
            sock.settimeout(5)
            sock.connect(("example.com", 80))
            sock.sendall(b"GET / HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n")
            data = sock.recv(1024)
            return b"HTTP/" in data
        except Exception as e:
            logging.debug(f"SOCKS proxy check failed: {proxy_config['ip']}:{proxy_config['port']} ({socks_type}). Error: {e}")
        finally:
            try:
                sock.close()
            except Exception:
                pass
        return False

    if proxy_type == "http":
        proxy_url = (
            f"http://{proxy['username']}:{proxy['password']}@{proxy['ip']}:{proxy['port']}"
            if proxy.get("username") else f"http://{proxy['ip']}:{proxy['port']}"
        )
        if await check_http(proxy_url):
            return True
        # Если HTTP не прошел, попробуем проверить SOCKS-прокси на этом порту.
        if await asyncio.to_thread(check_socks, proxy, "socks5"):
            return True
        if await asyncio.to_thread(check_socks, proxy, "socks4"):
            return True
        return False

    if proxy_type in ("socks5", "socks4"):
        if await asyncio.to_thread(check_socks, proxy, proxy_type):
            return True
        # Попытка возврата на HTTP при неудаче SOCKS
        proxy_url = (
            f"http://{proxy['username']}:{proxy['password']}@{proxy['ip']}:{proxy['port']}"
            if proxy.get("username") else f"http://{proxy['ip']}:{proxy['port']}"
        )
        return await check_http(proxy_url)

    return False


async def check_proxy_detailed(proxy: dict) -> dict:
    """Проверка прокси с получением информации о геолокации и времени отклика."""
    proxy_type = proxy.get("type", "http")
    result = {
        "valid": False,
        "response_time": 0,
        "country": "Unknown",
        "city": "Unknown",
        "isp": "Unknown",
        "error": "Unknown error"
    }
    
    async def check_http_detailed(proxy_url: str) -> tuple[bool, float, dict]:
        """Проверка HTTP прокси и получение информации."""
        test_urls = [
            "https://ipinfo.io/json",
            "https://httpbin.org/ip",
            "https://api.ipify.org?format=json",
            "https://ifconfig.me/all.json"
        ]
        for url in test_urls:
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
                    start_time = time.time()
                    async with session.get(url, proxy=proxy_url) as response:
                        elapsed = (time.time() - start_time) * 1000
                        if response.status == 200:
                            data = {}
                            try:
                                data = await response.json()
                            except Exception:
                                pass
                            if "ipinfo.io" in url:
                                return True, elapsed, {
                                    "country": data.get("country", "N/A"),
                                    "city": data.get("city", "N/A"),
                                    "isp": data.get("org", data.get("isp", "N/A"))
                                }
                            return True, elapsed, {
                                "country": data.get("country", "N/A"),
                                "city": data.get("city", "N/A"),
                                "isp": data.get("org", data.get("isp", "N/A"))
                            }
            except Exception as e:
                logging.debug(f"HTTP detailed check failed: {proxy_url} -> {url}. Error: {e}")
        return False, 0, {}

    def check_socks_detailed(proxy_config: dict, socks_type: str) -> tuple[bool, float, dict]:
        """Проверка SOCKS прокси и получение информации."""
        try:
            sock = socks.socksocket()
            proxy_const = socks.SOCKS5 if socks_type == "socks5" else socks.SOCKS4
            sock.set_proxy(
                proxy_const,
                proxy_config["ip"],
                proxy_config["port"],
                username=proxy_config.get("username"),
                password=proxy_config.get("password")
            )
            sock.settimeout(10)
            start_time = time.time()
            sock.connect(("ipinfo.io", 80))
            sock.sendall(b"GET /json HTTP/1.1\r\nHost: ipinfo.io\r\nConnection: close\r\n\r\n")
            elapsed = (time.time() - start_time) * 1000
            data = sock.recv(4096).decode('utf-8', errors='ignore')
            if "HTTP/" in data and "200" in data:
                return True, elapsed, {"country": "N/A", "city": "N/A", "isp": "N/A"}
        except Exception as e:
            logging.debug(f"SOCKS detailed check failed: {proxy_config['ip']}:{proxy_config['port']} ({socks_type}). Error: {e}")
        finally:
            try:
                sock.close()
            except Exception:
                pass
        return False, 0, {}

    if proxy_type == "http":
        proxy_url = (
            f"http://{proxy['username']}:{proxy['password']}@{proxy['ip']}:{proxy['port']}"
            if proxy.get("username") else f"http://{proxy['ip']}:{proxy['port']}"
        )
        valid, response_time, geo_data = await check_http_detailed(proxy_url)
        if valid:
            result.update({
                "valid": True,
                "response_time": response_time,
                "country": geo_data.get("country", "N/A"),
                "city": geo_data.get("city", "N/A"),
                "isp": geo_data.get("isp", "N/A")
            })
            return result
        
        # Если HTTP не прошёл, попробуем SOCKS на том же порту.
        valid, response_time, geo_data = await asyncio.to_thread(check_socks_detailed, proxy, "socks5")
        if valid:
            result.update({
                "valid": True,
                "response_time": response_time,
                "error": None
            })
            return result
            
        valid, response_time, geo_data = await asyncio.to_thread(check_socks_detailed, proxy, "socks4")
        if valid:
            result.update({
                "valid": True,
                "response_time": response_time,
                "error": None
            })
            return result
        
        result["error"] = "HTTP proxy не отвечает"
        return result

    if proxy_type in ("socks5", "socks4"):
        valid, response_time, geo_data = await asyncio.to_thread(check_socks_detailed, proxy, proxy_type)
        if valid:
            result.update({
                "valid": True,
                "response_time": response_time,
                "error": None
            })
            return result
        
        proxy_url = (
            f"http://{proxy['username']}:{proxy['password']}@{proxy['ip']}:{proxy['port']}"
            if proxy.get("username") else f"http://{proxy['ip']}:{proxy['port']}"
        )
        valid, response_time, geo_data = await check_http_detailed(proxy_url)
        if valid:
            result.update({
                "valid": True,
                "response_time": response_time,
                "country": geo_data.get("country", "N/A"),
                "city": geo_data.get("city", "N/A"),
                "isp": geo_data.get("isp", "N/A")
            })
            return result
        
        result["error"] = "SOCKS proxy не отвечает"
        return result

    result["error"] = "Неизвестный тип прокси"
    return result


def parse_proxy_string(raw_proxy: str) -> dict | None:
    """Разбирает строку прокси и возвращает dict для проверки."""
    if not raw_proxy:
        return None
    proxy = raw_proxy.strip()
    proxy_type = None
    if proxy.lower().startswith("socks5://"):
        proxy_type = "socks5"
        proxy = proxy[len("socks5://"):]
    elif proxy.lower().startswith("socks4://"):
        proxy_type = "socks4"
        proxy = proxy[len("socks4://"):]
    elif proxy.lower().startswith("http://") or proxy.lower().startswith("https://"):
        proxy_type = "http"
        proxy = re.sub(r"^https?://", "", proxy, flags=re.IGNORECASE)

    username = None
    password = None
    if "@" in proxy:
        creds, proxy = proxy.rsplit("@", 1)
        if ":" not in creds:
            return None
        username, password = creds.split(":", 1)

    parts = proxy.split(":")
    if len(parts) == 2:
        host, port = parts
    elif len(parts) == 4:
        host, port, username, password = parts
    else:
        return None

    if not port.isdigit() or not host:
        return None

    proxy_type = proxy_type or ("socks5" if int(port) in (1080, 1081) else "http")
    return {
        "ip": host,
        "port": int(port),
        "username": username,
        "password": password,
        "type": proxy_type,
    }


def format_proxy_string(proxy) -> str:
    username = getattr(proxy, "username", None)
    password = getattr(proxy, "password", None)
    if username and password:
        return f"{username}:{password}@{proxy.ip}:{proxy.port}"
    return f"{proxy.ip}:{proxy.port}"


def create_telethon_proxy(proxy_config: dict) -> tuple | None:
    if not proxy_config:
        return None
    proxy_type = proxy_config.get("type", "http")
    if proxy_type == "socks5":
        proxy_tuple = [socks.SOCKS5, proxy_config["ip"], proxy_config["port"]]
    elif proxy_type == "socks4":
        proxy_tuple = [socks.SOCKS4, proxy_config["ip"], proxy_config["port"]]
    else:
        proxy_tuple = [socks.HTTP, proxy_config["ip"], proxy_config["port"]]

    username = proxy_config.get("username")
    password = proxy_config.get("password")
    if username or password:
        proxy_tuple.append(username)
        proxy_tuple.append(password)
    return tuple(proxy_tuple)


def get_telethon_proxy(raw_proxy: str | None) -> tuple | None:
    if not raw_proxy:
        return None
    proxy_conf = parse_proxy_string(raw_proxy)
    return create_telethon_proxy(proxy_conf) if proxy_conf else None

# Создаем простейшее приложение для пинга
app = FastAPI()

@app.get("/")
async def root():
    return {"status": "alive", "team": "ONYX"}

def run_web_server():
    # Railway автоматически передает порт в переменные окружения
    port = int(os.environ.get("PORT", 8080))
    # Запуск сервера на 0.0.0.0 обязателен для Railway
    uvicorn.run(app, host="0.0.0.0", port=port)

async def main():
    logging.basicConfig(level=logging.INFO)
    
    # 1. Запускаем Веб-сервер (FastAPI) в отдельном потоке
    # Это позволит Railway видеть, что приложение "живое"
    threading.Thread(target=run_web_server, daemon=True).start()
    
    # 2. Запуск задачи спама в комментарии
    asyncio.create_task(comment_on_new_posts())
    # 2b. Запуск автоответчика в личных сообщениях
    asyncio.create_task(run_auto_reply_loop())
    # 2c. Запуск проверки напоминаний об истечении подписки
    asyncio.create_task(subscription_expiry_reminder_loop())
    
    # 3. Запуск самого бота
    logging.info("ONYX Bot is starting...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
