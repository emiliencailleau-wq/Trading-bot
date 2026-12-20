"""Télécharge un long historique de bougies via ccxt (à lancer sur ton PC).

    pip install ccxt
    python -m crypto.fetch_ccxt --exchange binance --symbol BTC/USDC --timeframe 1h --since 2019-01-01

Binance est utilisé pour l'historique car l'API OHLC publique de Kraken ne renvoie que
les 720 dernières bougies. Aucune clé API n'est nécessaire (données publiques).
Le fichier produit se passe ensuite au backtest : python run_crypto_backtest.py --csv <fichier>
"""
import argparse
import time
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def fetch(exchange: str, symbol: str, timeframe: str, since: str) -> pd.DataFrame:
    import ccxt

    ex = getattr(ccxt, exchange)({"enableRateLimit": True})
    since_ms = ex.parse8601(f"{since}T00:00:00Z")
    step = ex.parse_timeframe(timeframe) * 1000
    rows = []
    while True:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=1000)
        if not batch:
            break
        rows += batch
        since_ms = batch[-1][0] + step
        print(f"{len(rows)} bougies, jusqu'à {ex.iso8601(batch[-1][0])}", end="\r")
        if len(batch) < 2 or since_ms > ex.milliseconds():
            break
        time.sleep(ex.rateLimit / 1000)
    df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df = df.drop_duplicates("timestamp").sort_values("timestamp")
    return df.iloc[:-1]  # dernière bougie en cours


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exchange", default="binance")
    ap.add_argument("--symbol", default="BTC/USDC")
    ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--since", default="2019-01-01")
    a = ap.parse_args()
    df = fetch(a.exchange, a.symbol, a.timeframe, a.since)
    DATA_DIR.mkdir(exist_ok=True)
    out = DATA_DIR / f"{a.exchange}_{a.symbol.replace('/', '')}_{a.timeframe}.csv"
    df.to_csv(out, index=False)
    print(f"\n{len(df)} bougies enregistrées dans {out}")


if __name__ == "__main__":
    main()
