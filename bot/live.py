"""Exécution sur Interactive Brokers via IB Gateway.

Par défaut : simulation (aucun ordre). Avec --execute : ordres réels, mais
uniquement sur un compte papier (numéro commençant par DU) sauf si --live.

Coupe-circuit : si la valeur du compte tombe à -25 % du capital de départ, le bot
écrit le fichier PAUSE, alerte et ne passe plus aucun ordre tant que PAUSE existe.
Il ne vend rien automatiquement (choix d'Emilien, 2026-12-17)."""
import argparse
import json
import logging
import math
from datetime import datetime
from pathlib import Path

from bot import signal as sig

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state.json"
PAUSE = ROOT / "PAUSE"
LOG = ROOT / "logs" / "bot.log"
MAX_LOSS = 0.25
FEE_BUFFER = 2.0  # euros gardés pour payer les frais


def setup_logging():
    LOG.parent.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG, encoding="utf-8"), logging.StreamHandler()])


def alert(msg: str):
    """Alerte : journal + fichier ALERTE.txt bien visible. (Email/notification à brancher plus tard.)"""
    logging.critical(msg)
    (ROOT / "ALERTE.txt").write_text(f"{datetime.now():%Y-%m-%d %H:%M} {msg}\n", encoding="utf-8")


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(s: dict):
    STATE.write_text(json.dumps(s, indent=2, default=str))


def check_kill_switch(nlv: float, state: dict) -> bool:
    """Retourne True si le bot doit être en pause."""
    if PAUSE.exists():
        logging.warning("Fichier PAUSE présent : aucun ordre. Supprime-le pour relancer le bot.")
        return True
    start = state.setdefault("capital_depart", nlv)
    if nlv <= start * (1 - MAX_LOSS):
        PAUSE.write_text(f"Pause déclenchée le {datetime.now():%Y-%m-%d} : valeur {nlv:.2f} pour un départ de {start:.2f}\n")
        alert(f"COUPE-CIRCUIT : compte à {nlv:.2f} EUR, soit {nlv / start - 1:.1%} depuis le départ "
              f"({start:.2f} EUR). Bot en pause, aucune vente automatique. Décide toi-même puis supprime PAUSE.")
        return True
    return False


def plan_orders(target: str, holdings: dict, nlv: float, cash: float, prices: dict) -> list[tuple]:
    """holdings : {ticker Yahoo: quantité}. Renvoie [(action, ticker, quantité)]."""
    held = [t for t, q in holdings.items() if q > 0]
    if held == [target]:
        return []
    orders = [("SELL", t, holdings[t]) for t in held if t != target]
    available = cash + sum(holdings[t] * prices[t] for t in held if t != target) - FEE_BUFFER
    qty = math.floor(available / prices[target])
    if qty > 0:
        orders.append(("BUY", target, qty))
    return orders


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="passer réellement les ordres")
    ap.add_argument("--live", action="store_true", help="autoriser un compte réel (pas seulement papier)")
    ap.add_argument("--port", type=int, default=4002, help="4002 = IB Gateway papier, 4001 = réel")
    ap.add_argument("--client-id", type=int, default=7)
    a = ap.parse_args()
    setup_logging()

    s = sig.compute()
    logging.info("Signal au %s : %s (momentum 12 mois %s)", s.as_of.date(), s.target, s.momentum)

    from ib_async import IB, MarketOrder, Stock
    ib = IB()
    ib.connect("127.0.0.1", a.port, clientId=a.client_id)
    try:
        account = ib.managedAccounts()[0]
        is_paper = account.startswith("DU")
        logging.info("Connecté au compte %s (%s)", account, "papier" if is_paper else "RÉEL")
        if a.execute and not is_paper and not a.live:
            raise SystemExit("Compte réel détecté : ajoute --live si c'est voulu. Aucun ordre passé.")

        vals = {v.tag: float(v.value) for v in ib.accountSummary(account)
                if v.tag in ("NetLiquidation", "TotalCashValue") and v.currency == "EUR"}
        nlv, cash = vals["NetLiquidation"], vals["TotalCashValue"]
        state = load_state()
        if check_kill_switch(nlv, state):
            save_state(state); return

        by_symbol = {v["symbol"]: k for k, v in sig.UNIVERSE.items()}
        holdings = {by_symbol[p.contract.symbol]: p.position for p in ib.positions(account)
                    if p.contract.symbol in by_symbol}
        orders = plan_orders(s.target, holdings, nlv, cash, s.last_prices)
        logging.info("Valeur %.2f EUR, cash %.2f, positions %s, ordres prévus %s", nlv, cash, holdings, orders)

        for action, t, qty in orders:
            u = sig.UNIVERSE[t]
            c = Stock(u["symbol"], "SMART", u["currency"], primaryExchange=u["exchange"])
            ib.qualifyContracts(c)
            if not a.execute:
                logging.info("[SIMULATION] %s %s %s", action, qty, u["symbol"]); continue
            trade = ib.placeOrder(c, MarketOrder(action, qty, account=account))
            while not trade.isDone():
                ib.waitOnUpdate(timeout=30)
            logging.info("Ordre %s %s %s : %s", action, qty, u["symbol"], trade.orderStatus.status)
        state.update(last_run=datetime.now().isoformat(), last_signal=s.target, last_nlv=nlv)
        save_state(state)
    finally:
        ib.disconnect()


if __name__ == "__main__":
    main()
