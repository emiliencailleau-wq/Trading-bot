"""Configuration de la salle de marché, lue dans .env (voir .env.desk.example)."""
from __future__ import annotations

import os

from dotenv import load_dotenv
from pydantic import BaseModel, Field


class StrategyParams(BaseModel):
    """Règles du Stratège. Valeurs = milieu du plateau robuste (research/results/fast/robustesse_1h.csv)."""
    timeframe: str = "1h"          # décisions à chaque bougie 1 h clôturée
    breakout_bars: int = 48        # cassure du plus haut des 48 dernières heures
    volume_ratio: float = 1.5      # volume de la bougie > 1,5 x la moyenne 50 bougies
    ema_trend_1h: int = 200        # prix au-dessus de l'EMA 200 en 1 h
    trail_atr: float = 8.0         # stop initial et suiveur : 8 ATR(1 h) sous la clôture
    # tendance de fond en 4 h : EMA 20 > EMA 50 et clôture > EMA 200 ; sortie si EMA 20 < EMA 50


class RiskParams(BaseModel):
    capital: float = 500.0
    risk_per_trade: float = 0.01       # 1 % du capital perdu si le stop est touché
    max_positions: int = 3
    max_position_frac: float = 0.45    # une position ne dépasse jamais 45 % du capital
    max_exposure: float = 0.95
    max_drawdown: float = 0.25         # coupe-circuit : pause + alerte, aucune vente forcée
    daily_loss_limit: float = 0.03     # -3 % sur la journée : plus de nouvelle entrée jusqu'à demain
    max_trades_per_day: int = 6        # garde-fou contre l'emballement (frais)
    min_stop_to_cost: float = 8.0      # distance du stop >= 8 x les frais aller-retour
    taker_fee: float = 0.002           # OKX Europe, compte spot, niveau de base
    maker_fee: float = 0.001
    slippage: float = 0.0005


class NewsParams(BaseModel):
    enabled: bool = True
    refresh_minutes: int = 15
    block_score: float = -0.45         # actus franchement négatives : pas de nouvel achat
    half_size_score: float = -0.15     # actus plutôt négatives : taille divisée par 2
    llm: bool = False                  # analyse par Claude (clé ANTHROPIC_API_KEY requise, payant)
    llm_model: str = "claude-opus-5-5"
    llm_minutes: int = 60              # au plus un appel par heure, et seulement si les titres ont changé
    macro_blackout_minutes: int = 60   # pas d'achat 1 h avant / après une décision de la Fed


class DeskConfig(BaseModel):
    mode: str = "paper"                # paper | demo (OKX démo) | live
    exchange: str = "myokx"            # OKX Europe (MiCA). Données paper : n'importe quel exchange ccxt
    symbols: list[str] = Field(default_factory=lambda: ["BTC/USDC", "ETH/USDC", "SOL/USDC"])
    api_key: str = ""
    api_secret: str = ""
    api_password: str = ""             # « passphrase » OKX
    allow_live: bool = False
    poll_seconds: int = 20
    db_path: str = "data/desk.sqlite"
    telegram_token: str = ""
    telegram_chat_id: str = ""
    daily_report_hour_utc: int = 7
    strategy: StrategyParams = Field(default_factory=StrategyParams)
    risk: RiskParams = Field(default_factory=RiskParams)
    news: NewsParams = Field(default_factory=NewsParams)

    @property
    def round_trip_cost(self) -> float:
        return 2 * (self.risk.taker_fee + self.risk.slippage)


def _b(v: str) -> bool:
    return v.strip().lower() in {"1", "true", "yes", "oui"}


def load(env_file: str | None = ".env") -> DeskConfig:
    if env_file:
        load_dotenv(env_file)
    e = os.environ.get
    return DeskConfig(
        mode=e("MODE", "paper").lower(),
        exchange=e("EXCHANGE", "myokx"),
        symbols=[s.strip() for s in e("SYMBOLS", "BTC/USDC,ETH/USDC,SOL/USDC").split(",") if s.strip()],
        api_key=e("API_KEY", ""), api_secret=e("API_SECRET", ""), api_password=e("API_PASSWORD", ""),
        allow_live=_b(e("ALLOW_LIVE", "false")),
        poll_seconds=int(e("POLL_SECONDS", "20")),
        db_path=e("DB_PATH", "data/desk.sqlite"),
        telegram_token=e("TELEGRAM_TOKEN", ""), telegram_chat_id=e("TELEGRAM_CHAT_ID", ""),
        daily_report_hour_utc=int(e("DAILY_REPORT_HOUR_UTC", "7")),
        strategy=StrategyParams(
            breakout_bars=int(e("BREAKOUT_BARS", "48")), volume_ratio=float(e("VOLUME_RATIO", "1.5")),
            trail_atr=float(e("TRAIL_ATR", "8"))),
        risk=RiskParams(
            capital=float(e("CAPITAL", "500")), risk_per_trade=float(e("RISK_PER_TRADE", "0.01")),
            max_positions=int(e("MAX_POSITIONS", "3")), max_drawdown=float(e("MAX_DRAWDOWN", "0.25")),
            daily_loss_limit=float(e("DAILY_LOSS_LIMIT", "0.03")),
            max_trades_per_day=int(e("MAX_TRADES_PER_DAY", "6")),
            taker_fee=float(e("TAKER_FEE", "0.002")), maker_fee=float(e("MAKER_FEE", "0.001"))),
        news=NewsParams(
            enabled=_b(e("NEWS", "true")), llm=_b(e("NEWS_LLM", "false")),
            llm_model=e("NEWS_LLM_MODEL", "claude-opus-5-5"), llm_minutes=int(e("NEWS_LLM_MINUTES", "60"))),
    )
