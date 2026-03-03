# ╔══════════════════════════════════════════════════════════════╗
# ║            KUCOIN SCALPING BOT — CONFIGURATION              ║
# ║                                                              ║
# ║  این فایل فقط روی سیستم خودت باشد!                         ║
# ║  هرگز در اینترنت منتشر نکن!                                ║
# ╚══════════════════════════════════════════════════════════════╝

# ── کلیدهای API کوکوین ──────────────────────────────────────
# از https://www.kucoin.com/account/api بسازید
KUCOIN_API_KEY=کلید_api_اینجا
KUCOIN_SECRET_KEY=سکرت_کی_اینجا
KUCOIN_PASSPHRASE=پسفریز_اینجا

# ── حالت صرافی ───────────────────────────────────────────────
# sandbox = تستنت (پول مجاز��، امن)
# live    = واقعی (پول واقعی!)
EXCHANGE_MODE=sandbox

# ── جفت‌ارز و تایم‌فریم ──────────────────────────────────────
# فرمت کوکوین: BTC-USDT (با خط تیره)
SYMBOL=BTC-USDT
TIMEFRAME=5min

# ── بازه پولینگ (ثانیه) ──────────────────────────────────────
POLL_INTERVAL_MIN=10
POLL_INTERVAL_MAX=30

# ── مدیریت ریسک ──────────────────────────────────────────────
RISK_PER_TRADE_PCT=2.0
STOP_LOSS_PCT=1.0
TAKE_PROFIT_PCT=1.5

# ── پارامترهای اندیکاتور ─────────────────────────────────────
EMA_PERIOD=200
BB_LENGTH=20
BB_STD=2.0
RSI_PERIOD=14
RSI_OVERSOLD=35.0
RSI_OVERBOUGHT=65.0
MACD_FAST=12
MACD_SLOW=26
MACD_SIGNAL=9

# ── تنظیمات عملیاتی ──────────────────────────────────────────
CANDLE_LIMIT=300
TRADE_COOLDOWN_SECONDS=120
MAX_API_RETRIES=3