"""Lancement du bot crypto.

    python -m crypto.bot              # boucle infinie (Docker)
    python -m crypto.bot --once       # un seul passage (test)
    python -m crypto.bot --status     # affiche l'état et quitte

Modes (variable MODE dans .env) :
- paper   : cours réels publics de l'exchange, ordres simulés, aucune clé API (par défaut)
- testnet : vrais ordres sur Binance Spot Testnet (clés testnet.binance.vision)
- live    : vrais ordres, vrai argent. Exige ALLOW_LIVE=true.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .broker import CcxtBroker, PaperBroker
from .config import BotConfig, load
from .engine import Engine
from .notifier import Telegram
from .storage import Store

log = logging.getLogger("bot")


def setup_logging(db_path: str) -> None:
    logdir = Path(db_path).parent / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for h in (logging.StreamHandler(sys.stdout), RotatingFileHandler(logdir / "bot.log", maxBytes=2_000_000, backupCount=5)):
        h.setFormatter(fmt)
        log.addHandler(h)
    log.setLevel(logging.INFO)


def make_broker(cfg: BotConfig, mode: str):
    if mode == "paper":
        return PaperBroker(cfg.exchange, cfg.symbol, cfg.timeframe, cfg.capital, cfg.risk.taker_fee, cfg.risk.slippage)
    if mode == "testnet":
        return CcxtBroker(cfg.exchange, cfg.symbol, cfg.timeframe, cfg.api_key, cfg.api_secret, True, cfg.stop_limit_offset)
    if mode == "live":
        if not cfg.allow_live:
            raise SystemExit("MODE=live refusé : ajoute ALLOW_LIVE=true dans .env quand tu es prêt (vrai argent).")
        return CcxtBroker(cfg.exchange, cfg.symbol, cfg.timeframe, cfg.api_key, cfg.api_secret, False, cfg.stop_limit_offset)
    raise SystemExit(f"MODE inconnu : {mode} (paper, testnet ou live)")


def handle_commands(tg: Telegram, engine: Engine, store: Store) -> None:
    for cmd in tg.commands():
        if cmd == "/status":
            tg.send(engine.status())
        elif cmd == "/pause":
            engine.set_paused(True, "demandé sur Telegram. La position éventuelle garde son stop.")
        elif cmd == "/resume":
            engine.set_paused(False)
        elif cmd == "/trades":
            rows = store.closed_trades()[-10:]
            tg.send("\n".join(f"{t['entry_time'][:10]} {t['reason']} {t['pnl']:+.2f} ({t['r_multiple']:+.2f} R)"
                              for t in rows) or "Aucun trade clos.")
        else:
            tg.send("Commandes : /status /pause /resume /trades")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--env", default=".env")
    args = ap.parse_args()

    cfg = load(args.env)
    mode = os.environ.get("MODE", "paper").lower()
    setup_logging(cfg.db_path)
    store = Store(cfg.db_path)
    if store.get("mode") not in (None, mode):
        raise SystemExit(f"La base {cfg.db_path} appartient au mode {store.get('mode')} : "
                         f"change DB_PATH pour le mode {mode}.")
    store.set("mode", mode)

    broker = make_broker(cfg, mode)
    if mode == "paper":
        broker.restore(store.get("paper_account"))
    tag = {"paper": "[PAPER] ", "testnet": "[TESTNET] ", "live": "[RÉEL] "}[mode]
    tg = Telegram(cfg.telegram_token, cfg.telegram_chat_id, tag)
    engine = Engine(cfg, broker, store, tg.send)

    if args.status:
        print(engine.status())
        return

    s = cfg.strategy
    exits = f"TP {s.tp_atr} ATR" if s.tp_atr else "sans TP"
    if s.trail_atr:
        exits += f", stop suiveur {s.trail_atr} ATR"
    tg.send(f"🤖 Bot démarré : {cfg.symbol} {cfg.timeframe} sur {cfg.exchange}, capital {cfg.capital:,.0f}, "
            f"risque {cfg.risk.risk_per_trade:.0%}/trade, SL {s.sl_atr} ATR, {exits}"
            + (" (DRY RUN)" if cfg.dry_run else ""))
    engine.reconcile()

    errors, last_report = 0, store.get("last_report_day")
    while True:
        try:
            engine.on_tick()
            engine.on_candles(broker.candles())
            if mode == "paper":
                store.set("paper_account", broker.dump())
            handle_commands(tg, engine, store)
            store.set("heartbeat", time.time())
            now = datetime.now(timezone.utc)
            if now.hour == cfg.daily_report_hour_utc and last_report != now.date().isoformat():
                last_report = now.date().isoformat()
                store.set("last_report_day", last_report)
                tg.send("☀️ Rapport du jour\n" + engine.status())
            if errors:
                tg.send("✅ Connexion rétablie.")
            errors = 0
        except KeyboardInterrupt:
            raise
        except SystemExit:
            raise
        except Exception as e:  # réseau, exchange indisponible... on réessaie
            errors += 1
            log.exception("erreur (%d d'affilée)", errors)
            store.log("error", repr(e))
            if errors in (3, 20, 100):
                tg.send(f"⚠️ {errors} erreurs d'affilée : {e!r}. Le stop reste posé sur l'exchange.")
        if args.once:
            break
        time.sleep(min(cfg.poll_seconds * (1 + min(errors, 10)), 600))


if __name__ == "__main__":
    main()
