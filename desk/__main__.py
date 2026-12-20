"""Lancer la salle de marché.

    python -m desk                 # en continu (laisser la fenêtre ouverte)
    python -m desk --once          # un seul passage, pour vérifier que tout marche
    python -m desk --status        # état des positions et du capital
    python -m desk --news          # ce que pense l'Analyste actus en ce moment
    python -m desk.backtest        # rejouer 2021-2026

Modes (MODE dans .env) :
  paper : vrais cours, ordres simulés, aucune clé API (par défaut, commencer ici)
  demo  : vrais ordres sur le compte de démonstration OKX (faux argent)
  live  : vrai argent, exige ALLOW_LIVE=true
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from crypto.notifier import Telegram

from .agents.news import NewsAnalyst
from .broker import LiveDesk, PaperDesk
from .config import DeskConfig, load
from .journal import Journal
from .market import min_history, signals
from .room import TradingRoom
from .store import Store

log = logging.getLogger("desk")


def setup_logging(db_path: str) -> None:
    if sys.platform == "win32":  # emojis dans la console Windows
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    logdir = Path(db_path).parent / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M")
    for h in (logging.StreamHandler(sys.stdout),
              RotatingFileHandler(logdir / "desk.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)
    log.setLevel(logging.INFO)


def make_broker(cfg: DeskConfig):
    fee, slip = cfg.risk.taker_fee, cfg.risk.slippage
    if cfg.mode == "paper":
        return PaperDesk(cfg.exchange, cfg.symbols, cfg.risk.capital, fee, slip, cfg.strategy.timeframe)
    if cfg.mode in ("demo", "live"):
        if not (cfg.api_key and cfg.api_secret):
            raise SystemExit("API_KEY / API_SECRET (et API_PASSWORD pour OKX) manquants dans .env")
        if cfg.mode == "live" and not cfg.allow_live:
            raise SystemExit("MODE=live refusé : mets ALLOW_LIVE=true dans .env quand tu es prêt (vrai argent).")
        return LiveDesk(cfg.exchange, cfg.symbols, cfg.api_key, cfg.api_secret, cfg.api_password,
                        demo=cfg.mode == "demo", tf=cfg.strategy.timeframe)
    raise SystemExit(f"MODE inconnu : {cfg.mode} (paper, demo ou live)")


def commands(tg: Telegram, room: TradingRoom, news: NewsAnalyst) -> None:
    for cmd in tg.commands():
        if cmd == "/status":
            tg.send(room.status())
        elif cmd == "/actus":
            b = news.refresh(force=True)
            tg.send("📰 " + b.summary + "\n" + "\n".join(
                r for base in news.bases for r in b.view(base + "/X").reasons[:2]))
        elif cmd == "/pause":
            room.set_paused(True, "demandé sur Telegram.")
        elif cmd == "/resume":
            room.set_paused(False)
        elif cmd == "/trades":
            rows = room.store.closed_trades()[-10:]
            tg.send("\n".join(f"{t['exit_time'][:16]} {t['symbol']} {t['reason'][:30]} {t['pnl']:+.2f}"
                              for t in rows) or "Aucun trade clos.")
        elif cmd == "/journal":
            tg.send("\n".join(room.journal.lines[-15:]) or "Journal vide.")
        else:
            tg.send("Commandes : /status /actus /trades /journal /pause /resume")


def step(room: TradingRoom, broker, news: NewsAnalyst, cfg: DeskConfig) -> None:
    room.brief = news.refresh()
    room.on_tick()
    need = min_history(cfg.strategy) + 50
    for sym in cfg.symbols:
        df = broker.candles(sym, need)
        if len(df) < min_history(cfg.strategy):
            room.journal.say("salle", f"{sym} : historique insuffisant ({len(df)} bougies).", "warning")
            continue
        d = signals(df, cfg.strategy)
        last = d.index[-1]
        age = (datetime.now(timezone.utc) - last.to_pydatetime()).total_seconds() / 60 - 60
        room.on_bar(sym, d.iloc[-1], int(last.value // 10**6), data_age_min=max(age, 0))
    if cfg.mode == "paper":
        room.store.set("paper_account", broker.dump())
    room.store.set("heartbeat", time.time())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--news", action="store_true")
    ap.add_argument("--env", default=".env")
    a = ap.parse_args()

    cfg = load(a.env)
    setup_logging(cfg.db_path)
    store = Store(cfg.db_path)
    if store.get("mode") not in (None, cfg.mode):
        raise SystemExit(f"La base {cfg.db_path} appartient au mode {store.get('mode')} : change DB_PATH.")
    store.set("mode", cfg.mode)
    tag = {"paper": "[PAPER] ", "demo": "[DÉMO] ", "live": "[RÉEL] "}.get(cfg.mode, "")
    tg = Telegram(cfg.telegram_token, cfg.telegram_chat_id, tag)
    journal = Journal(store, tg.send)
    news = NewsAnalyst(cfg.news, journal, cfg.symbols)

    if a.news:
        b = news.refresh(force=True)
        print(b.summary)
        for base in news.bases:
            for r in b.view(base + "/X").reasons[:4]:
                print(f"  {base} {r}")
        return

    broker = make_broker(cfg)
    if cfg.mode == "paper":
        broker.restore(store.get("paper_account"))
    room = TradingRoom(cfg, broker, store, journal, news)
    if a.status:
        print(room.status())
        return

    journal.say("salle", f"ouverture : {', '.join(cfg.symbols)} sur {cfg.exchange} ({cfg.mode}), capital "
                         f"{cfg.risk.capital:,.0f}, risque {cfg.risk.risk_per_trade:.0%}/trade, "
                         f"max {cfg.risk.max_positions} positions. Actus : "
                         f"{'Claude + lexique' if cfg.news.llm else 'lexique'}.", alert=True)
    errors, last_report = 0, store.get("last_report_day")
    while True:
        try:
            step(room, broker, news, cfg)
            commands(tg, room, news)
            now = datetime.now(timezone.utc)
            if now.hour == cfg.daily_report_hour_utc and last_report != now.date().isoformat():
                last_report = now.date().isoformat()
                store.set("last_report_day", last_report)
                tg.send("☀️ Rapport du jour\n" + room.status())
            if errors:
                journal.say("salle", "✅ connexion rétablie.", alert=True)
            errors = 0
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:  # réseau, exchange... on réessaie, les stops restent posés
            errors += 1
            log.exception("erreur (%d d'affilée)", errors)
            store.log("error", repr(e))
            if errors in (3, 20, 100):
                tg.send(f"⚠️ {errors} erreurs d'affilée : {e!r}. Les stops restent posés sur l'exchange.")
        if a.once:
            print(room.status())
            break
        time.sleep(min(cfg.poll_seconds * (1 + min(errors, 10)), 600))


if __name__ == "__main__":
    main()
