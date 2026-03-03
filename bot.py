# #!/bin/bash

# ═══════════════════════════════════════════════
#  اسکریپت نصب و راه‌اندازی ربات کوکوین - مخصوص کالی لینوکس
# ═══════════════════════════════════════════════

echo "🚀 شروع فرآیند نصب در کالی لینوکس..."

# ۱. بروزرسانی و نصب پایتون و ابزارهای سیستم
sudo apt update
sudo apt install -y python3 python3-pip python3-venv git curl

# ۲. ایجاد پوشه پروژه
mkdir -p ~/kucoin-bot && cd ~/kucoin-bot

# ۳. ایجاد محیط مجازی (Virtual Environment) برای جلوگیری از تداخل سیستمی
python3 -m venv venv
source venv/bin/activate

# ۴. نصب کتابخانه‌های پایتون درون محیط مجازی
pip install --upgrade pip
pip install requests pandas pandas_ta python-dotenv colorama
cat > .env << 'ENVEOF'
KUCOIN_API_KEY=69a457dcf40afc0001277f9b
KUCOIN_SECRET_KEY=b02b0bc8-6990-45e1-9054-57643b8d29f0
KUCOIN_PASSPHRASE=ahmad555

EXCHANGE_MODE=sandbox

SYMBOL=BTC-USDT
TIMEFRAME=5min

POLL_INTERVAL_MIN=10
POLL_INTERVAL_MAX=30

RISK_PER_TRADE_PCT=2.0
STOP_LOSS_PCT=1.0
TAKE_PROFIT_PCT=1.5

EMA_PERIOD=200
BB_LENGTH=20
BB_STD=2.0
RSI_PERIOD=14
RSI_OVERSOLD=35.0
RSI_OVERBOUGHT=65.0
MACD_FAST=12
MACD_SLOW=26
MACD_SIGNAL=9

CANDLE_LIMIT=300
TRADE_COOLDOWN_SECONDS=120
MAX_API_RETRIES=3
ENVEOF

echo "✅ .env ساخته شد"

# ═══════════════════════════════════════════════
#  قدم ۴: ساخت فایل ربات
# ═══════════════════════════════════════════════
cat > bot.py << 'PYEOF'
#!/usr/bin/env python3
"""
CRYPTO CONFLUENCE SCALPER v4.0 — KuCoin
Single-File Bot: EMA200 + BB(20,2) + RSI(14) + MACD(12,26,9)
"""

import math, os, random, sys, time, traceback
import hashlib, hmac, base64, json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

import requests
import pandas as pd
import pandas_ta as ta
from colorama import Back, Fore, Style, init as colorama_init
from dotenv import load_dotenv

colorama_init(autoreset=True)

_PROJECT_ROOT = Path(__file__).resolve().parent
_ENV_FILE = _PROJECT_ROOT / ".env"
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE, override=True)
else:
    load_dotenv(override=True)
    print(f"{Fore.YELLOW}[CONFIG] .env not found{Style.RESET_ALL}")

def _get(key, default=None, required=False):
    value = os.getenv(key, default)
    if required:
        if value is None or value.strip() == "" or value.strip().startswith("paste_"):
            print(f"\n{Fore.RED}FATAL: Missing: {key}")
            print(f"Create .env file with your KuCoin credentials{Style.RESET_ALL}\n")
            sys.exit(1)
    return value if value is not None else (default or "")

def _to_float(key, default):
    try: return float(_get(key, default))
    except: return float(default)

def _to_int(key, default):
    try: return int(float(_get(key, default)))
    except: return int(default)

@dataclass(frozen=True)
class TradingConfig:
    api_key: str = field(default_factory=lambda: _get("KUCOIN_API_KEY", required=True))
    secret_key: str = field(default_factory=lambda: _get("KUCOIN_SECRET_KEY", required=True))
    passphrase: str = field(default_factory=lambda: _get("KUCOIN_PASSPHRASE", required=True))
    exchange_mode: str = field(default_factory=lambda: _get("EXCHANGE_MODE", "sandbox").strip().lower())
    symbol: str = field(default_factory=lambda: _get("SYMBOL", "BTC-USDT").strip())
    timeframe: str = field(default_factory=lambda: _get("TIMEFRAME", "5min").strip())
    poll_min: int = field(default_factory=lambda: _to_int("POLL_INTERVAL_MIN", "10"))
    poll_max: int = field(default_factory=lambda: _to_int("POLL_INTERVAL_MAX", "30"))
    risk_pct: float = field(default_factory=lambda: _to_float("RISK_PER_TRADE_PCT", "2.0"))
    sl_pct: float = field(default_factory=lambda: _to_float("STOP_LOSS_PCT", "1.0"))
    tp_pct: float = field(default_factory=lambda: _to_float("TAKE_PROFIT_PCT", "1.5"))
    ema_period: int = field(default_factory=lambda: _to_int("EMA_PERIOD", "200"))
    bb_length: int = field(default_factory=lambda: _to_int("BB_LENGTH", "20"))
    bb_std: float = field(default_factory=lambda: _to_float("BB_STD", "2.0"))
    rsi_period: int = field(default_factory=lambda: _to_int("RSI_PERIOD", "14"))
    rsi_oversold: float = field(default_factory=lambda: _to_float("RSI_OVERSOLD", "35.0"))
    rsi_overbought: float = field(default_factory=lambda: _to_float("RSI_OVERBOUGHT", "65.0"))
    macd_fast: int = field(default_factory=lambda: _to_int("MACD_FAST", "12"))
    macd_slow: int = field(default_factory=lambda: _to_int("MACD_SLOW", "26"))
    macd_signal: int = field(default_factory=lambda: _to_int("MACD_SIGNAL", "9"))
    candle_limit: int = field(default_factory=lambda: _to_int("CANDLE_LIMIT", "300"))
    cooldown: int = field(default_factory=lambda: _to_int("TRADE_COOLDOWN_SECONDS", "120"))
    max_retries: int = field(default_factory=lambda: _to_int("MAX_API_RETRIES", "3"))

    @property
    def is_sandbox(self): return self.exchange_mode != "live"
    @property
    def mode_label(self): return "SANDBOX" if self.is_sandbox else "LIVE"
    @property
    def base_url(self):
        return "https://openapi-sandbox.kucoin.com" if self.is_sandbox else "https://api.kucoin.com"
    @property
    def kucoin_symbol(self): return self.symbol.replace("/", "-")
    @property
    def kline_type(self):
        m = {"1m":"1min","3m":"3min","5m":"5min","15m":"15min","30m":"30min",
             "1h":"1hour","2h":"2hour","4h":"4hour","6h":"6hour","8h":"8hour",
             "12h":"12hour","1d":"1day","1w":"1week","1min":"1min","3min":"3min",
             "5min":"5min","15min":"15min","30min":"30min","1hour":"1hour",
             "2hour":"2hour","4hour":"4hour","6hour":"6hour","8hour":"8hour",
             "12hour":"12hour","1day":"1day","1week":"1week"}
        return m.get(self.timeframe, "5min")

    def print_summary(self):
        mc = Fore.YELLOW if self.is_sandbox else Fore.RED
        print(f"\n{Fore.CYAN}{'='*60}")
        print(f"  KUCOIN SCALPER CONFIG")
        print(f"{'='*60}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}Mode     : {mc}{self.mode_label}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}URL      : {Fore.CYAN}{self.base_url}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}Symbol   : {Fore.CYAN}{self.kucoin_symbol}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}TF       : {Fore.CYAN}{self.kline_type}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}Risk     : {Fore.CYAN}{self.risk_pct}%{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}SL       : {Fore.RED}{self.sl_pct}%{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}TP       : {Fore.GREEN}{self.tp_pct}%{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}EMA      : {Fore.CYAN}{self.ema_period}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}BB       : {Fore.CYAN}({self.bb_length},{self.bb_std}){Style.RESET_ALL}")
        print(f"  {Fore.WHITE}RSI      : {Fore.CYAN}{self.rsi_period} (OS<{self.rsi_oversold}/OB>{self.rsi_overbought}){Style.RESET_ALL}")
        print(f"  {Fore.WHITE}MACD     : {Fore.CYAN}({self.macd_fast},{self.macd_slow},{self.macd_signal}){Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'='*60}{Style.RESET_ALL}\n")

settings = TradingConfig()

class KuCoinAPIError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(f"KuCoin [{code}]: {message}")

class KuCoinClient:
    def __init__(self, api_key, secret, passphrase, base_url):
        self.api_key = api_key
        self.secret = secret.encode("utf-8")
        self.passphrase = passphrase
        self.base_url = base_url
        self.signed_passphrase = base64.b64encode(
            hmac.new(self.secret, passphrase.encode("utf-8"), hashlib.sha256).digest()
        ).decode("utf-8")
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "KC-API-KEY": self.api_key,
            "KC-API-KEY-VERSION": "2",
        })

    def _sign(self, timestamp, method, endpoint, body=""):
        msg = f"{timestamp}{method.upper()}{endpoint}{body}"
        sig = hmac.new(self.secret, msg.encode("utf-8"), hashlib.sha256).digest()
        return base64.b64encode(sig).decode("utf-8")

    def _request(self, method, endpoint, params=None, data=None, signed=True):
        url = urljoin(self.base_url, endpoint)
        body_str = json.dumps(data) if data else ""
        sign_ep = f"{endpoint}?{'&'.join(f'{k}={v}' for k,v in params.items())}" if params else endpoint
        headers = {}
        if signed:
            ts = str(int(time.time() * 1000))
            headers = {
                "KC-API-SIGN": self._sign(ts, method, sign_ep, body_str),
                "KC-API-TIMESTAMP": ts,
                "KC-API-PASSPHRASE": self.signed_passphrase,
            }
        try:
            resp = self.session.request(method.upper(), url, params=params,
                data=body_str if body_str else None, headers=headers, timeout=30)
            if resp.status_code == 429:
                raise KuCoinAPIError("429", "Rate limit")
            result = resp.json()
            if result.get("code") == "200000":
                return result.get("data", {})
            raise KuCoinAPIError(result.get("code","?"), result.get("msg","Unknown"))
        except requests.exceptions.Timeout:
            raise KuCoinAPIError("TIMEOUT", "Request timed out")
        except requests.exceptions.ConnectionError:
            raise KuCoinAPIError("CONNECTION", "Connection failed")
        except json.JSONDecodeError:
            raise KuCoinAPIError("PARSE", "Invalid JSON")

    def get_ticker(self, symbol):
        return self._request("GET", "/api/v1/market/orderbook/level1", params={"symbol": symbol}, signed=False)

    def get_kline_data(self, symbol, kline_type, start_at=None, end_at=None):
        p = {"symbol": symbol, "type": kline_type}
        if start_at: p["startAt"] = str(start_at)
        if end_at: p["endAt"] = str(end_at)
        return self._request("GET", "/api/v1/market/candles", params=p, signed=False)

    def get_symbol_info(self, symbol):
        syms = self._request("GET", "/api/v2/symbols", signed=False)
        for s in syms:
            if s.get("symbol") == symbol: return s
        raise KuCoinAPIError("NOT_FOUND", f"{symbol} not found")

    def get_accounts(self, currency=None, account_type="trade"):
        p = {"type": account_type}
        if currency: p["currency"] = currency
        return self._request("GET", "/api/v1/accounts", params=p)

    def get_usdt_balance(self):
        for a in self.get_accounts(currency="USDT", account_type="trade"):
            if a.get("currency") == "USDT": return float(a.get("available", 0))
        return 0.0

    def get_asset_balance(self, currency):
        for a in self.get_accounts(currency=currency, account_type="trade"):
            if a.get("currency") == currency: return float(a.get("available", 0))
        return 0.0

    def create_market_order(self, symbol, side, size=None, funds=None):
        d = {"clientOid": f"bot_{int(time.time()*1000)}", "side": side.lower(),
             "symbol": symbol, "type": "market"}
        if size: d["size"] = size
        elif funds: d["funds"] = funds
        else: raise ValueError("size or funds required")
        return self._request("POST", "/api/v1/orders", data=d)

    def create_stop_order(self, symbol, side, size, stop_price, stop_type="loss"):
        d = {"clientOid": f"stop_{int(time.time()*1000)}", "side": side.lower(),
             "symbol": symbol, "type": "market", "stopPrice": stop_price,
             "stop": stop_type, "size": size}
        return self._request("POST", "/api/v1/stop-order", data=d)

    def cancel_all_stop_orders(self, symbol):
        return self._request("DELETE", "/api/v1/stop-order/cancel", params={"symbol": symbol})

    def cancel_all_orders(self, symbol):
        return self._request("DELETE", "/api/v1/orders", params={"symbol": symbol})

    def get_open_stop_orders(self, symbol):
        r = self._request("GET", "/api/v1/stop-order", params={"symbol": symbol})
        return r.get("items", []) if isinstance(r, dict) else r

    def test_connection(self):
        try:
            self._request("GET", "/api/v1/timestamp", signed=False)
            return True
        except: return False

@dataclass(frozen=True)
class IndicatorSnapshot:
    timestamp: pd.Timestamp
    open: float; high: float; low: float; close: float; volume: float
    ema_value: float; price_above_ema: bool; price_below_ema: bool
    bb_upper: float; bb_middle: float; bb_lower: float
    touches_lower_bb: bool; touches_upper_bb: bool
    rsi: float; is_oversold: bool; is_overbought: bool
    macd_line: float; macd_signal_line: float
    macd_histogram: float; macd_prev_histogram: float
    macd_bullish_cross: bool; macd_bearish_cross: bool

class IndicatorEngine:
    def __init__(self): self._cfg = settings

    def compute(self, df):
        mn = self._cfg.ema_period + 10
        if df is None or len(df) < mn:
            print(f"  {Fore.YELLOW}[IND] Need {mn} rows, got {len(df) if df is not None else 0}{Style.RESET_ALL}")
            return None
        try:
            d = df.copy()
            e = ta.ema(d["close"], length=self._cfg.ema_period)
            if e is None: return None
            d["ema"] = e
            bb = ta.bbands(d["close"], length=self._cfg.bb_length, std=self._cfg.bb_std)
            if bb is None: return None
            bl, bs = self._cfg.bb_length, self._cfg.bb_std
            d["bb_l"]=bb[f"BBL_{bl}_{bs}"]; d["bb_m"]=bb[f"BBM_{bl}_{bs}"]; d["bb_u"]=bb[f"BBU_{bl}_{bs}"]
            r = ta.rsi(d["close"], length=self._cfg.rsi_period)
            if r is None: return None
            d["rsi"] = r
            mc = ta.macd(d["close"], fast=self._cfg.macd_fast, slow=self._cfg.macd_slow, signal=self._cfg.macd_signal)
            if mc is None: return None
            t = f"{self._cfg.macd_fast}_{self._cfg.macd_slow}_{self._cfg.macd_signal}"
            d["ml"]=mc[f"MACD_{t}"]; d["ms"]=mc[f"MACDs_{t}"]; d["mh"]=mc[f"MACDh_{t}"]
            d.dropna(subset=["ema","bb_l","bb_u","rsi","mh"], inplace=True)
            if len(d)<2: return None
            c,p = d.iloc[-1], d.iloc[-2]
            cl=float(c["close"]); lo=float(c["low"]); hi=float(c["high"])
            ev=float(c["ema"]); bbl=float(c["bb_l"]); bbm=float(c["bb_m"]); bbu=float(c["bb_u"])
            rv=float(c["rsi"]); ml=float(c["ml"]); ms=float(c["ms"])
            mh=float(c["mh"]); mhp=float(p["mh"])
            return IndicatorSnapshot(
                timestamp=c.name, open=float(c["open"]), high=hi, low=lo, close=cl, volume=float(c["volume"]),
                ema_value=ev, price_above_ema=(cl>ev), price_below_ema=(cl<ev),
                bb_upper=bbu, bb_middle=bbm, bb_lower=bbl,
                touches_lower_bb=(lo<=bbl or cl<=bbl), touches_upper_bb=(hi>=bbu or cl>=bbu),
                rsi=rv, is_oversold=(rv<self._cfg.rsi_oversold), is_overbought=(rv>self._cfg.rsi_overbought),
                macd_line=ml, macd_signal_line=ms, macd_histogram=mh, macd_prev_histogram=mhp,
                macd_bullish_cross=(mhp<0 and mh>=0), macd_bearish_cross=(mhp>0 and mh<=0))
        except Exception as ex:
            print(f"  {Fore.YELLOW}[IND] Error: {ex}{Style.RESET_ALL}")
            return None

@dataclass(frozen=True)
class PositionPlan:
    side: str; entry_price: float; quantity: float; quantity_str: str
    notional_usdt: float; risk_usdt: float
    stop_loss: float; stop_loss_str: str
    take_profit: float; take_profit_str: str; risk_reward: float

class RiskManager:
    def __init__(self):
        self._cfg = settings
        self._c = {"base_min_size":0.00001,"base_increment":0.00001,
                    "price_increment":0.01,"min_funds":0.1}

    def load_market_info(self, client, symbol):
        try:
            i = client.get_symbol_info(symbol)
            self._c = {
                "base_min_size":float(i.get("baseMinSize",0.00001)),
                "base_increment":float(i.get("baseIncrement",0.00001)),
                "price_increment":float(i.get("priceIncrement",0.01)),
                "min_funds":float(i.get("minFunds",0.1)),
            }
            print(f"  {Fore.CYAN}[RISK] Market: minQty={self._c['base_min_size']}, "
                  f"step={self._c['base_increment']}, minFunds=${self._c['min_funds']}{Style.RESET_ALL}")
        except Exception as e:
            print(f"  {Fore.YELLOW}[RISK] Market info error: {e}{Style.RESET_ALL}")

    def _round_qty(self, qty):
        inc = self._c["base_increment"]
        if inc > 0:
            r = math.floor(qty/inc)*inc
            dec = max(0, -int(math.log10(inc)))
            r = round(r, dec)
            return r, f"{r:.{dec}f}"
        return qty, str(qty)

    def _round_price(self, price):
        inc = self._c["price_increment"]
        if inc > 0:
            r = round(round(price/inc)*inc, 10)
            dec = max(0, -int(math.log10(inc)))
            r = round(r, dec)
            return r, f"{r:.{dec}f}"
        return price, str(price)

    def exit_levels(self, entry, side):
        sl_m=self._cfg.sl_pct/100; tp_m=self._cfg.tp_pct/100
        if side=="long": sl=entry*(1-sl_m); tp=entry*(1+tp_m)
        else: sl=entry*(1+sl_m); tp=entry*(1-tp_m)
        return self._round_price(sl), self._round_price(tp)

    def build_plan(self, side, entry_price, balance):
        if balance<=0 or entry_price<=0: return None
        risk_amt = balance*(self._cfg.risk_pct/100)
        raw = risk_amt/entry_price
        qty, qs = self._round_qty(raw)
        if qty < self._c["base_min_size"] or qty*entry_price < self._c["min_funds"]: return None
        (sl,sls),(tp,tps) = self.exit_levels(entry_price, side)
        not_v = round(qty*entry_price,2); risk_u = round(risk_amt,2)
        rd = abs(entry_price-sl); rwd = abs(tp-entry_price)
        rr = round(rwd/rd,2) if rd>0 else 0
        return PositionPlan(side=side,entry_price=entry_price,quantity=qty,quantity_str=qs,
            notional_usdt=not_v,risk_usdt=risk_u,stop_loss=sl,stop_loss_str=sls,
            take_profit=tp,take_profit_str=tps,risk_reward=rr)

class ScalpingBot:
    def __init__(self):
        self.cfg=settings; self.client=None
        self.indicators=IndicatorEngine(); self.risk=RiskManager()
        self.base_currency=""; self.quote_currency=""
        self.in_position=False; self.position_side=None
        self.entry_price=0.0; self.position_qty=0.0; self.position_qty_str="0"
        self.stop_loss=0.0; self.take_profit=0.0
        self.sl_order_id=None; self.tp_order_id=None
        self.last_trade_ts=0.0; self.last_candle_ts=None
        self.tick=0; self.trades=0; self.wins=0; self.losses=0; self.net_pnl=0.0

    def connect(self):
        self._header("CONNECTING TO KUCOIN")
        self.client = KuCoinClient(self.cfg.api_key, self.cfg.secret_key,
            self.cfg.passphrase, self.cfg.base_url)
        if self.cfg.is_sandbox: self._info("Sandbox ACTIVE")
        else: self._warn("LIVE TRADING!")
        parts = self.cfg.kucoin_symbol.split("-")
        self.base_currency=parts[0]; self.quote_currency=parts[1]
        if self.client.test_connection(): self._ok("API connected")
        else: raise ConnectionError("Cannot reach KuCoin")
        try:
            bal = self.client.get_usdt_balance()
            self._ok(f"Balance: ${bal:,.2f} USDT")
        except KuCoinAPIError as e: self._fail(f"Auth: {e}"); raise
        self.risk.load_market_info(self.client, self.cfg.kucoin_symbol)

    def _fetch_candles(self):
        for att in range(1, self.cfg.max_retries+1):
            try:
                tf_sec = {"1min":60,"3min":180,"5min":300,"15min":900,"30min":1800,
                    "1hour":3600,"2hour":7200,"4hour":14400,"6hour":21600,
                    "8hour":28800,"12hour":43200,"1day":86400,"1week":604800
                }.get(self.cfg.kline_type, 300)
                end_at=int(time.time()); start_at=end_at-(self.cfg.candle_limit*tf_sec)
                raw = self.client.get_kline_data(self.cfg.kucoin_symbol, self.cfg.kline_type, start_at, end_at)
                if not raw or len(raw)<self.cfg.ema_period:
                    self._warn(f"Only {len(raw) if raw else 0} candles"); return None
                df = pd.DataFrame(raw, columns=["timestamp","open","close","high","low","volume","turnover"])
                df["timestamp"]=pd.to_datetime(df["timestamp"].astype(int), unit="s", utc=True)
                df=df.sort_values("timestamp").reset_index(drop=True)
                df.set_index("timestamp", inplace=True)
                df=df[["open","high","low","close","volume"]].astype(float)
                df=df[~df.index.duplicated(keep="last")]
                return df
            except KuCoinAPIError as e:
                if e.code=="429": w=min(2**att,60); self._warn(f"Rate limit {w}s"); time.sleep(w)
                elif e.code in("TIMEOUT","CONNECTION"): w=min(5*att,60); self._warn(f"{e.message} {w}s"); time.sleep(w)
                else: self._fail(f"API: {e}"); return None
            except Exception as e: self._fail(f"Fetch: {e}"); return None
        return None

    def _get_price(self):
        try:
            t=self.client.get_ticker(self.cfg.kucoin_symbol)
            p=t.get("price"); return float(p) if p else None
        except: return None

    def _evaluate(self, snap):
        lc = {"Price>EMA200":snap.price_above_ema,"BB Lower":snap.touches_lower_bb,
              f"RSI<{self.cfg.rsi_oversold}":snap.is_oversold,"MACD Bull":snap.macd_bullish_cross}
        sc = {"Price<EMA200":snap.price_below_ema,"BB Upper":snap.touches_upper_bb,
              f"RSI>{self.cfg.rsi_overbought}":snap.is_overbought,"MACD Bear":snap.macd_bearish_cross}
        self._confluence("LONG",lc); self._confluence("SHORT",sc)
        if all(lc.values()): return "long"
        if all(sc.values()): return "short"
        return None

    def _execute_entry(self, plan):
        self._header(f"EXECUTING {plan.side.upper()}")
        self._info(f"Qty: {plan.quantity_str} | Price: ~{plan.entry_price:,.2f}")
        self._info(f"Notional: ${plan.notional_usdt:,.2f} | Risk: ${plan.risk_usdt:,.2f}")
        self._info(f"SL: {plan.stop_loss_str} | TP: {plan.take_profit_str} | RR: 1:{plan.risk_reward}")
        try:
            if plan.side=="long":
                funds=str(round(plan.notional_usdt,2))
                r=self.client.create_market_order(self.cfg.kucoin_symbol,"buy",funds=funds)
            else:
                r=self.client.create_market_order(self.cfg.kucoin_symbol,"sell",size=plan.quantity_str)
            self._ok(f"FILLED — ID: {r.get('orderId','?')}")
            time.sleep(1)
            actual = self._get_price() or plan.entry_price
            (sl,sls),(tp,tps) = self.risk.exit_levels(actual, plan.side)
            sl_id=self._place_sl(plan,sls,plan.side)
            tp_id=self._place_tp(plan,tps,plan.side)
            self.in_position=True; self.position_side=plan.side
            self.entry_price=actual; self.position_qty=plan.quantity
            self.position_qty_str=plan.quantity_str
            self.stop_loss=sl; self.take_profit=tp
            self.sl_order_id=sl_id; self.tp_order_id=tp_id
            self.last_trade_ts=time.time(); self.trades+=1
            return True
        except KuCoinAPIError as e: self._fail(f"Order: {e}")
        except Exception as e: self._fail(f"Error: {e}"); traceback.print_exc()
        return False

    def _place_sl(self, plan, price_str, side):
        try:
            s="sell" if side=="long" else "buy"
            st="loss" if side=="long" else "entry"
            r=self.client.create_stop_order(self.cfg.kucoin_symbol,s,plan.quantity_str,price_str,st)
            oid=r.get("orderId","?"); self._ok(f"SL @ {price_str} ID:{oid}"); return oid
        except Exception as e: self._warn(f"SL failed: {e}"); return None

    def _place_tp(self, plan, price_str, side):
        try:
            s="sell" if side=="long" else "buy"
            st="entry" if side=="long" else "loss"
            r=self.client.create_stop_order(self.cfg.kucoin_symbol,s,plan.quantity_str,price_str,st)
            oid=r.get("orderId","?"); self._ok(f"TP @ {price_str} ID:{oid}"); return oid
        except Exception as e: self._warn(f"TP failed: {e}"); return None

    def _monitor(self, price):
        if not self.in_position: return
        try:
            stops=self.client.get_open_stop_orders(self.cfg.kucoin_symbol)
            ids={o.get("id") for o in stops}
            if self.sl_order_id and self.sl_order_id not in ids:
                self._info("SL triggered"); self._cancel_stops(); self._record(price,"SL Exchange"); self._reset(); return
            if self.tp_order_id and self.tp_order_id not in ids:
                self._info("TP triggered"); self._cancel_stops(); self._record(price,"TP Exchange"); self._reset(); return
        except: pass
        hit_sl=hit_tp=False
        if self.position_side=="long": hit_sl=price<=self.stop_loss; hit_tp=price>=self.take_profit
        else: hit_sl=price>=self.stop_loss; hit_tp=price<=self.take_profit
        if hit_sl: self._close_local("SL Local",price)
        elif hit_tp: self._close_local("TP Local",price)

    def _close_local(self, reason, price):
        self._header(f"CLOSING �� {reason}")
        try:
            self._cancel_stops()
            if self.position_side=="long":
                self.client.create_market_order(self.cfg.kucoin_symbol,"sell",size=self.position_qty_str)
            else:
                f=str(round(self.position_qty*price*1.005,2))
                self.client.create_market_order(self.cfg.kucoin_symbol,"buy",funds=f)
            self._ok(f"Closed @ ~{price:,.2f}")
            self._record(price,reason)
        except Exception as e: self._fail(f"Close: {e}")
        finally: self._reset()

    def _cancel_stops(self):
        try: self.client.cancel_all_stop_orders(self.cfg.kucoin_symbol); self._info("Stops cancelled")
        except Exception as e: self._warn(f"Cancel: {e}")

    def _record(self, exit_price, reason=""):
        if self.position_side=="long": pp=(exit_price-self.entry_price)/self.entry_price*100
        else: pp=(self.entry_price-exit_price)/self.entry_price*100
        pu=self.position_qty*abs(exit_price-self.entry_price)
        if pp<0: pu=-pu
        self.net_pnl+=pu
        if pp>=0: self.wins+=1; self._ok(f"WIN +{pp:.2f}% (+${pu:.2f}) [{reason}]")
        else: self.losses+=1; self._fail(f"LOSS {pp:.2f}% (${pu:.2f}) [{reason}]")

    def _reset(self):
        self.in_position=False; self.position_side=None; self.entry_price=0
        self.position_qty=0; self.position_qty_str="0"; self.stop_loss=0
        self.take_profit=0; self.sl_order_id=None; self.tp_order_id=None
        self.last_candle_ts=None

    def run(self):
        self._header("BOT RUNNING")
        while True:
            try:
                self.tick+=1
                ts=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                pl=self.position_side.upper() if self.position_side else "FLAT"
                print(f"\n{'─'*66}")
                print(f"{Fore.CYAN}  TICK #{self.tick:<6}| {ts} | {self.cfg.kucoin_symbol} | {Fore.MAGENTA}{pl}{Style.RESET_ALL}")
                print(f"{'─'*66}")

                df=self._fetch_candles()
                if df is None: self._warn("No data"); self._sleep(); continue

                snap=self.indicators.compute(df)
                if snap is None: self._warn("Indicators failed"); self._sleep(); continue

                self._dashboard(snap)
                price=snap.close

                if self.in_position:
                    self._monitor(price)
                    if self.in_position: self._pos_card(price)
                    self._stats(); self._sleep(); continue

                elapsed=time.time()-self.last_trade_ts
                if elapsed<self.cfg.cooldown:
                    self._info(f"Cooldown: {self.cfg.cooldown-elapsed:.0f}s"); self._stats(); self._sleep(); continue

                if snap.timestamp==self.last_candle_ts:
                    self._info("Same candle"); self._stats(); self._sleep(); continue

                signal=self._evaluate(snap)
                if signal:
                    self.last_candle_ts=snap.timestamp
                    self._header(f"SIGNAL: {signal.upper()}")
                    if signal=="long":
                        bal=self.client.get_usdt_balance()
                        if not bal or bal<=0: self._fail("No USDT"); self._sleep(); continue
                    else:
                        bb=self.client.get_asset_balance(self.base_currency)
                        if not bb or bb<=0: self._fail(f"No {self.base_currency}"); self._sleep(); continue
                        bal=bb*price
                    plan=self.risk.build_plan(signal,price,bal)
                    if not plan: self._warn("Plan rejected"); self._sleep(); continue
                    if signal=="short" and plan.quantity>bb:
                        self._warn(f"Need {plan.quantity} but have {bb}"); self._sleep(); continue
                    self._execute_entry(plan)
                else: self._info("No signal")
                self._stats(); self._sleep()

            except KeyboardInterrupt: self._header("STOPPED"); self._final(); break
            except KuCoinAPIError as e:
                if e.code=="429": self._warn("Rate limit 30s"); time.sleep(30)
                else: self._fail(f"API: {e}"); time.sleep(10)
            except Exception as e: self._fail(f"Error: {e}"); traceback.print_exc(); time.sleep(self.cfg.poll_max)

    def _sleep(self): time.sleep(random.randint(self.cfg.poll_min, self.cfg.poll_max))

    def _dashboard(self, s):
        et=f"{Fore.GREEN}▲ ABOVE" if s.price_above_ema else f"{Fore.RED}▼ BELOW"
        print(f"  {Fore.WHITE}Price {s.close:<12,.2f}EMA200 {s.ema_value:<12,.2f}{et}{Style.RESET_ALL}")
        bt=f"{Fore.GREEN}↓ LOWER" if s.touches_lower_bb else (f"{Fore.RED}↑ UPPER" if s.touches_upper_bb else f"{Fore.YELLOW}— inside")
        print(f"  {Fore.WHITE}BB_L  {s.bb_lower:<12,.2f}BB_U   {s.bb_upper:<12,.2f}{bt}{Style.RESET_ALL}")
        rc,rl=(Fore.GREEN,"OVERSOLD ✓") if s.is_oversold else ((Fore.RED,"OVERBOUGHT ✓") if s.is_overbought else (Fore.YELLOW,"neutral"))
        print(f"  {rc}RSI   {s.rsi:<12.2f}{rl}{Style.RESET_ALL}")
        if s.macd_bullish_cross: mc,ml=Fore.GREEN,"BULL CROSS ✓"
        elif s.macd_bearish_cross: mc,ml=Fore.RED,"BEAR CROSS ✓"
        else: sg="+" if s.macd_histogram>=0 else ""; mc,ml=Fore.YELLOW,f"Hist {sg}{s.macd_histogram:.6f}"
        print(f"  {mc}MACD  {s.macd_line:<12.6f}Sig    {s.macd_signal_line:<12.6f}{ml}{Style.RESET_ALL}")

    def _confluence(self, label, conds):
        met=sum(conds.values()); tot=len(conds)
        hdr=Fore.GREEN if met==tot else (Fore.YELLOW if met>=2 else Fore.WHITE)
        parts=[f"{Fore.GREEN}✓ {n}" if v else f"{Fore.RED}✗ {n}" for n,v in conds.items()]
        print(f"  {hdr}[{label} {met}/{tot}] {f'{Fore.WHITE} | '.join(parts)}{Style.RESET_ALL}")

    def _pos_card(self, price):
        if not self.in_position: return
        pnl=((price-self.entry_price)/self.entry_price*100) if self.position_side=="long" else ((self.entry_price-price)/self.entry_price*100)
        pc=Fore.GREEN if pnl>=0 else Fore.RED; sg="+" if pnl>=0 else ""
        print(f"  {Fore.MAGENTA}┌── POSITION {'─'*42}┐{Style.RESET_ALL}")
        print(f"  {Fore.MAGENTA}│ {self.position_side.upper():<5} Entry:{self.entry_price:<10,.2f} Qty:{self.position_qty_str:<10} {pc}PnL:{sg}{pnl:.2f}%{Fore.MAGENTA} │{Style.RESET_ALL}")
        print(f"  {Fore.MAGENTA}│ SL:{self.stop_loss:<10,.2f} TP:{self.take_profit:<10,.2f} {'─'*18} │{Style.RESET_ALL}")
        print(f"  {Fore.MAGENTA}└{'─'*53}┘{Style.RESET_ALL}")

    def _stats(self):
        if not self.trades: return
        wr=self.wins/self.trades*100; pc=Fore.GREEN if self.net_pnl>=0 else Fore.RED
        sg="+" if self.net_pnl>=0 else ""
        print(f"  {Fore.CYAN}📊 T:{self.trades} {Fore.GREEN}W:{self.wins} {Fore.RED}L:{self.losses} {Fore.CYAN}WR:{wr:.1f}% {pc}PnL:{sg}${self.net_pnl:.2f}{Style.RESET_ALL}")

    def _final(self):
        wr=self.wins/self.trades*100 if self.trades else 0
        pc=Fore.GREEN if self.net_pnl>=0 else Fore.RED; sg="+" if self.net_pnl>=0 else ""
        print(f"\n{Fore.CYAN}{'='*55}")
        print(f"  SESSION RESULTS")
        print(f"{'='*55}{Style.RESET_ALL}")
        print(f"  Ticks: {self.tick} | Trades: {self.trades}")
        print(f"  {Fore.GREEN}Wins: {self.wins}{Style.RESET_ALL} | {Fore.RED}Losses: {self.losses}{Style.RESET_ALL}")
        print(f"  WinRate: {wr:.1f}% | PnL: {pc}{sg}${self.net_pnl:.2f}{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'='*55}{Style.RESET_ALL}\n")

    @staticmethod
    def _header(m): print(f"\n{Back.BLUE}{Fore.WHITE} === {m} === {Style.RESET_ALL}")
    @staticmethod
    def _info(m): t=datetime.now(timezone.utc).strftime("%H:%M:%S"); print(f"  {Fore.YELLOW}[{t} i] {m}{Style.RESET_ALL}")
    @staticmethod
    def _ok(m): t=datetime.now(timezone.utc).strftime("%H:%M:%S"); print(f"  {Fore.GREEN}[{t} ✓] {m}{Style.RESET_ALL}")
    @staticmethod
    def _warn(m): t=datetime.now(timezone.utc).strftime("%H:%M:%S"); print(f"  {Fore.YELLOW}[{t} !] {m}{Style.RESET_ALL}")
    @staticmethod
    def _fail(m): t=datetime.now(timezone.utc).strftime("%H:%M:%S"); print(f"  {Fore.RED}[{t} X] {m}{Style.RESET_ALL}")

BANNER = f"""
{Fore.CYAN}
  ╔═══════════════════════════════════════════════╗
  ║   ⚡ KUCOIN CONFLUENCE SCALPER v4.0 ⚡       ║
  ║   EMA200 + BB(20,2) + RSI(14) + MACD        ║
  ║   All 4 must align for entry                 ║
  ╚═══════════════════════════════════════════════╝
{Style.RESET_ALL}"""

def main():
    print(BANNER)
    print(f"{Fore.YELLOW}  Pre-flight...{Style.RESET_ALL}")
    v=sys.version_info
    print(f"  {Fore.GREEN}✓ Python {v.major}.{v.minor}.{v.micro}{Style.RESET_ALL}")
    for i,p in {"requests":"requests","pandas":"pandas","pandas_ta":"pandas_ta","dotenv":"python-dotenv","colorama":"colorama"}.items():
        try: m=__import__(i); print(f"  {Fore.GREEN}✓ {p} ({getattr(m,'__version__','?')}){Style.RESET_ALL}")
        except: print(f"  {Fore.RED}✗ {p} missing{Style.RESET_ALL}"); sys.exit(1)
    print(f"  {Fore.GREEN}✓ Config OK{Style.RESET_ALL}")
    settings.print_summary()
    if not settings.is_sandbox:
        print(f"\n{Back.RED}{Fore.WHITE}  ⚠ LIVE MODE! Type CONFIRM: {Style.RESET_ALL}")
        if input().strip()!="CONFIRM": print("Aborted"); sys.exit(0)
    bot=ScalpingBot()
    try: bot.connect()
    except Exception as e: print(f"{Fore.RED}FATAL: {e}{Style.RESET_ALL}"); sys.exit(1)
    try: bot.run()
    except KeyboardInterrupt: print(f"\n{Fore.YELLOW}Bye!{Style.RESET_ALL}")

if __name__ == "__main__":
    main()
PYEOF

echo "✅ bot.py ساخته شد"

# ═══════════════════════════════════════════════
#  قدم ۵: تأیید فایل‌ها
# ═══════════════════════════════════════════════
echo ""
echo "📁 فایل‌های ساخته شده:"
ls -la ~/kucoin-bot/
echo ""
echo "📄 محتوای .env:"
cat ~/kucoin-bot/.env
echo ""
echo "═══════════════════════════════════════════════"
echo "  ✅ همه چیز آماده است!"
echo ""
echo "  برای اجرا:"
echo "    cd ~/kucoin-bot"
echo "    python bot.py"
echo "═══════════════════════════════════════════════"