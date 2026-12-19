"""Configuration du bot, lue dans l'environnement / le fichier .env (voir .env.example)."""
from __future__ import annotations

import os
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from .backtest import RiskConfig
from .strategy import StrategyConfig


class BotConfig(BaseModel):
    # exchange
    exchange: Literal["binance", "kraken"] = "binance"
    testnet: bool = True
    api_key: str = ""
    api_secret: str = ""
    symbol: str = "BTC/USDC"
    timeframe: str = "4h"
    # argent géré par le bot : il n'utilise jamais plus que ce capital + ses gains,
    # même si le compte contient davantage (cas du Testnet, crédité de gros soldes fictifs)
    capital: float = 500.0
    max_drawdown: float = 0.25          # coupe-circuit : pause + alerte, ne vend rien
    stop_limit_offset: float = 0.005    # stop-limit : limite 0,5 % sous le déclenchement
    poll_seconds: int = 30
    dry_run: bool = False               # calcule les signaux, ne passe aucun ordre
    allow_live: bool = False            # garde-fou : obligatoire pour un compte réel
    db_path: str = "data/bot.sqlite"
    # telegram
    telegram_token: str = ""
    telegram_chat_id: str = ""
    daily_report_hour_utc: int = 7
    strategy: StrategyConfig = Field(default_factory=StrategyConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)


def _b(v: str) -> bool:
    return v.strip().lower() in {"1", "true", "yes", "oui"}


def _opt_float(v: str) -> float | None:
    return None if v.strip().lower() in {"", "none", "0"} else float(v)


def load(env_file: str | None = ".env") -> BotConfig:
    if env_file:
        load_dotenv(env_file)
    e = os.environ.get
    strat = StrategyConfig(
        tp_atr=_opt_float(e("TP_ATR", "none")),
        trail_atr=_opt_float(e("TRAIL_ATR", "3")),
        sl_atr=float(e("SL_ATR", "2")),
        adx_min=float(e("ADX_MIN", "20")),
        rsi_max=float(e("RSI_MAX", "70")),
        cooldown_bars=int(e("COOLDOWN_BARS", "2")),
    )
    capital = float(e("CAPITAL", "500"))
    risk = RiskConfig(capital=capital, risk_per_trade=float(e("RISK_PER_TRADE", "0.01")))
    return BotConfig(
        exchange=e("EXCHANGE", "binance"),
        testnet=_b(e("TESTNET", "true")),
        api_key=e("API_KEY", ""),
        api_secret=e("API_SECRET", ""),
        symbol=e("SYMBOL", "BTC/USDC"),
        timeframe=e("TIMEFRAME", "4h"),
        capital=capital,
        max_drawdown=float(e("MAX_DRAWDOWN", "0.25")),
        poll_seconds=int(e("POLL_SECONDS", "30")),
        dry_run=_b(e("DRY_RUN", "false")),
        allow_live=_b(e("ALLOW_LIVE", "false")),
        db_path=e("DB_PATH", "data/bot.sqlite"),
        telegram_token=e("TELEGRAM_TOKEN", ""),
        telegram_chat_id=e("TELEGRAM_CHAT_ID", ""),
        daily_report_hour_utc=int(e("DAILY_REPORT_HOUR_UTC", "7")),
        strategy=strat,
        risk=risk,
    )
