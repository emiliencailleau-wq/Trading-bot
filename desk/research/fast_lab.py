"""Laboratoire « trading rapide » : quelles stratégies court terme survivent aux frais ?

    python -m desk.research.fast_lab              # tout (crypto BTC/ETH/SOL 15m et 1h 2021-2026, puis ETF 1h)
    python -m desk.research.fast_lab --etape 4    # une seule étape

Méthode (honnête, sans regarder le futur) :
- signal calculé sur la bougie clôturée i, exécution à l'ouverture de i+1 ;
- stop / objectif testés sur les plus hauts / plus bas des bougies suivantes,
  le stop est supposé touché en premier si les deux le sont dans la même bougie ;
- paramètres choisis sur 2021-2023 (apprentissage), jugés sur 2024-2026 (test) ;
- frais : Binance taker 0,10 % + glissement 0,02 % par côté (scénario « maker » 0,05 %).
"""
from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

from crypto.strategy import adx, atr, ema, rsi

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research" / "results" / "fast"


def load_crypto(sym: str, tf: str) -> pd.DataFrame:
    df = pd.read_csv(ROOT / "data" / f"binance_{sym}_15m.csv")
    df.index = pd.to_datetime(df.pop("timestamp"), unit="ms", utc=True)
    df = df.astype(float)
    if tf != "15m":
        df = df.resample(tf).agg({"open": "first", "high": "max", "low": "min", "close": "last",
                                  "volume": "sum"}).dropna()
    return df


# --------------------------------------------------------------------------- signaux
def features(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c = d["close"]
    d["atr"] = atr(d, 14)
    d["ema200"] = ema(c, 200)
    d["ema50"] = ema(c, 50)
    d["ema9"], d["ema21"] = ema(c, 9), ema(c, 21)
    d["ema5"] = ema(c, 5)
    d["rsi2"] = rsi(c, 2)
    d["rsi14"] = rsi(c, 14)
    d["adx"] = adx(d, 14)
    m, s = c.rolling(20).mean(), c.rolling(20).std()
    d["bb_lo"], d["bb_mid"] = m - 2 * s, m
    d["vol_ratio"] = d["volume"] / d["volume"].rolling(50).mean()
    return d


def sig_breakout(d, n=48, trend=True, vol=1.5):
    hh = d["high"].rolling(n).max().shift()
    e = (d["close"] > hh) & (d["vol_ratio"] > vol)
    if trend:
        e &= d["close"] > d["ema200"]
    return e


def sig_meanrev(d, rsi_lo=10, trend=True):
    e = (d["rsi2"] < rsi_lo) & (d["close"] < d["bb_lo"])
    if trend:
        e &= d["close"] > d["ema200"]
    return e


def sig_emacross(d, adx_min=25):
    cross = (d["ema9"] > d["ema21"]) & (d["ema9"].shift() <= d["ema21"].shift())
    return cross & (d["adx"] > adx_min) & (d["close"] > d["ema200"])


# --------------------------------------------------------------------------- moteur
def run(d: pd.DataFrame, entry: pd.Series, sl_atr: float, tp_atr: float | None, max_bars: int,
        exit_rule: str, cost: float, trail_atr: float | None = None,
        exit_sig: pd.Series | None = None) -> pd.DataFrame:
    """Retourne la liste des trades (rendement brut et net, en fraction)."""
    o, h, l, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    a, ema5 = d["atr"].to_numpy(), d["ema5"].to_numpy()
    rsi2 = d["rsi2"].to_numpy()
    ent = entry.fillna(False).to_numpy()
    xs = exit_sig.fillna(False).to_numpy() if exit_sig is not None else np.zeros(len(d), bool)
    idx = d.index
    trades = []
    i, n = 0, len(d)
    while i < n - 2:
        if not ent[i] or np.isnan(a[i]):
            i += 1
            continue
        j = i + 1
        px = o[j]
        stop = px - sl_atr * a[i]
        tgt = px + tp_atr * a[i] if tp_atr else np.inf
        exit_px, k = None, j
        while k < n:
            if l[k] <= stop:
                exit_px = min(stop, o[k]); break
            if h[k] >= tgt:
                exit_px = max(tgt, o[k]); break
            done = (k - j + 1) >= max_bars or xs[k]
            if trail_atr and not np.isnan(a[k]):
                stop = max(stop, c[k] - trail_atr * a[k])
            if exit_rule == "ema5" and c[k] > ema5[k]:
                done = True
            if exit_rule == "rsi" and rsi2[k] > 70:
                done = True
            if done and k + 1 < n:
                exit_px = o[k + 1]; k += 1; break
            k += 1
        if exit_px is None:
            break
        gross = exit_px / px - 1
        trades.append((idx[j], idx[k], gross, (1 + gross) * (1 - cost) / (1 + cost) - 1))
        i = k
    return pd.DataFrame(trades, columns=["entry", "exit", "gross", "net"])


def stats(t: pd.DataFrame, years: float) -> dict:
    if len(t) < 5:
        return {"trades": len(t)}
    eq = (1 + t["net"]).cumprod()
    dd = (eq / eq.cummax() - 1).min()
    wins, losses = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net <= 0, "net"].sum()
    return {"trades": len(t), "trades_mois": round(len(t) / years / 12, 1),
            "brut_moy_%": round(100 * t["gross"].mean(), 3), "net_moy_%": round(100 * t["net"].mean(), 3),
            "gagnants_%": round(100 * (t.net > 0).mean(), 1),
            "profit_factor": round(wins / losses, 2) if losses else np.inf,
            "an_%": round(100 * (eq.iloc[-1] ** (1 / years) - 1), 1), "dd_max_%": round(100 * dd, 1)}


STRATS = {
    "breakout": (sig_breakout, {"n": [24, 48, 96], "vol": [1.0, 1.5, 2.0]},
                 {"sl_atr": [1.5, 2.5], "tp_atr": [3.0, None], "max_bars": [48], "exit_rule": ["none"]}),
    "meanrev": (sig_meanrev, {"rsi_lo": [5, 10, 20]},
                {"sl_atr": [2.0, 3.0], "tp_atr": [None], "max_bars": [12, 24], "exit_rule": ["ema5", "rsi"]}),
    "emacross": (sig_emacross, {"adx_min": [20, 25, 30]},
                 {"sl_atr": [1.5, 2.5], "tp_atr": [2.0, 4.0], "max_bars": [48], "exit_rule": ["none"]}),
}
SPLIT = pd.Timestamp("2024-01-01", tz="UTC")


def grid(d: pd.DataFrame, cost: float):
    rows = []
    for name, (fn, sp, xp) in STRATS.items():
        for sv in itertools.product(*sp.values()):
            s_kw = dict(zip(sp, sv))
            e = fn(d, **s_kw)
            for xv in itertools.product(*xp.values()):
                x_kw = dict(zip(xp, xv))
                t = run(d, e, cost=cost, **x_kw)
                yield name, s_kw, x_kw, t


def lab_crypto(costs=(0.0012, 0.0005)):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for sym in ["BTCUSDT", "ETHUSDT", "SOLUSDT"]:
        for tf in ["15min", "1h"]:
            d = features(load_crypto(sym, tf))
            for name, s_kw, x_kw, t0 in grid(d, cost=0.0):
                for cost in costs:
                    t = t0.copy()
                    t["net"] = (1 + t["gross"]) * (1 - cost) / (1 + cost) - 1
                    tr, te = t[t.entry < SPLIT], t[t.entry >= SPLIT]
                    yrs_tr = (SPLIT - d.index[0]).days / 365.25
                    yrs_te = (d.index[-1] - SPLIT).days / 365.25
                    rows.append({"actif": sym, "tf": tf, "strat": name, "params": {**s_kw, **x_kw},
                                 "frais_cote_%": cost * 100,
                                 **{f"A_{k}": v for k, v in stats(tr, yrs_tr).items()},
                                 **{f"T_{k}": v for k, v in stats(te, yrs_te).items()}})
            print(sym, tf, "ok", flush=True)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "grille_crypto.csv", index=False)
    return res


# --------------------------------------------------------------------------- étapes 2 à 4
def htf(d: pd.DataFrame, rule: str = "4h") -> pd.DataFrame:
    """Tendance de fond (EMA 20/50/200) sur une unité plus longue, connue seulement une fois la bougie close."""
    x = d.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    f = pd.DataFrame(index=x.index)
    f["up"] = (ema(x.close, 20) > ema(x.close, 50)) & (x.close > ema(x.close, 200))
    f["down"] = ema(x.close, 20) < ema(x.close, 50)
    f.index = f.index + pd.Timedelta(rule)
    return f.reindex(d.index, method="ffill").fillna(False).astype(bool)


def daily_regime(d: pd.DataFrame, n: int) -> pd.Series:
    daily = d["close"].resample("1D").last()
    up = (daily > ema(daily, n)) & (ema(daily, n) > ema(daily, n).shift(5))
    return up.shift(1).reindex(d.index, method="ffill").fillna(False).astype(bool)


def _split(t, d):
    tr, te = t[t.entry < SPLIT], t[t.entry >= SPLIT]
    return stats(tr, (SPLIT - d.index[0]).days / 365.25), stats(te, (d.index[-1] - SPLIT).days / 365.25)


def lab_regime(cost=0.0012):
    """Étape 2 : mêmes stratégies, filtrées par la tendance journalière."""
    rows = []
    for sym in ["BTCUSDT", "ETHUSDT", "SOLUSDT"]:
        for tf in ["15min", "1h"]:
            d = features(load_crypto(sym, tf))
            for rn in [20, 50, 100]:
                reg = daily_regime(d, rn)
                for name, (fn, sp, xp) in STRATS.items():
                    for sv in itertools.product(*sp.values()):
                        e = fn(d, **dict(zip(sp, sv))) & reg
                        for xv in itertools.product(*xp.values()):
                            x = dict(zip(xp, xv))
                            a, b = _split(run(d, e, cost=cost, **x), d)
                            rows.append({"actif": sym, "tf": tf, "reg": rn, "strat": name,
                                         "p": str({**dict(zip(sp, sv)), **x}),
                                         **{f"A_{k}": v for k, v in a.items()}, **{f"T_{k}": v for k, v in b.items()}})
    pd.DataFrame(rows).to_csv(OUT / "grille_regime.csv", index=False)


def lab_ensemble(cost=0.0012):
    """Étape 3 : entrées rapides seulement dans le sens de la tendance 4 h, stop suiveur large."""
    rows = []
    for sym in ["BTCUSDT", "ETHUSDT", "SOLUSDT"]:
        for tf in ["15min", "1h"]:
            d = features(load_crypto(sym, tf))
            h = htf(d, "4h")
            for name, e in {"breakout24": sig_breakout(d, 24, True, 1.5), "breakout48": sig_breakout(d, 48, True, 1.5),
                            "meanrev10": sig_meanrev(d, 10), "emacross": sig_emacross(d, 20)}.items():
                for trail in [3.0, 5.0, 8.0]:
                    t = run(d, e & h["up"], sl_atr=trail, tp_atr=None, max_bars=10**9, exit_rule="none", cost=cost,
                            trail_atr=trail, exit_sig=h["down"])
                    a, b = _split(t, d)
                    rows.append({"actif": sym, "tf": tf, "entree": name, "trail": trail,
                                 **{f"A_{k}": v for k, v in a.items()}, **{f"T_{k}": v for k, v in b.items()}})
    pd.DataFrame(rows).to_csv(OUT / "grille_ensemble.csv", index=False)


def lab_robustness(cost=0.0012):
    """Étape 4 : 108 réglages voisins de la stratégie retenue (1 h + tendance 4 h)."""
    rows = []
    for sym in ["BTCUSDT", "ETHUSDT", "SOLUSDT"]:
        d = features(load_crypto(sym, "1h"))
        h = htf(d, "4h")
        for n, vol, trail in itertools.product([24, 36, 48, 72], [1.0, 1.5, 2.0], [6, 8, 10]):
            t = run(d, sig_breakout(d, n, True, vol) & h["up"], sl_atr=trail, tp_atr=None, max_bars=10**9,
                    exit_rule="none", cost=cost, trail_atr=trail, exit_sig=h["down"])
            a, b = _split(t, d)
            rows.append({"actif": sym, "n": n, "vol": vol, "trail": trail, "A": a.get("an_%"), "T": b.get("an_%"),
                         "Tdd": b.get("dd_max_%")})
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "robustesse_1h.csv", index=False)
    print("réglages positifs : apprentissage", (r.A > 0).mean().round(2), "test", (r["T"] > 0).mean().round(2))


def lab_etf():
    """Étape 5 : ETF UCITS en 1 h (Yahoo, 2 ans). Frais IBKR avec 500 € : 1,25 € min = 0,25 %/côté."""
    import requests

    rows = []
    for tk in ["IWDA.AS", "CSPX.AS", "EQQQ.DE", "SXR8.DE", "EUNL.DE"]:
        j = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{tk}?interval=1h&range=730d",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()["chart"]["result"][0]
        q = j["indicators"]["quote"][0]
        df = pd.DataFrame({k: q[k] for k in ["open", "high", "low", "close", "volume"]},
                          index=pd.to_datetime(j["timestamp"], unit="s", utc=True)).dropna()
        d = features(df)
        yrs = (d.index[-1] - d.index[0]).days / 365.25
        for name, s_kw, x_kw, t0 in grid(d, cost=0.0):
            for cost in (0.0025, 0.0007):
                t = t0.copy()
                t["net"] = (1 + t.gross) * (1 - cost) / (1 + cost) - 1
                rows.append({"etf": tk, "strat": name, "params": {**s_kw, **x_kw}, "cost": cost, **stats(t, yrs)})
    pd.DataFrame(rows).to_csv(OUT / "grille_etf.csv", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--etape", type=int, default=0, help="1 grille, 2 tendance journalière, 3 tendance 4 h, 4 robustesse, 5 ETF")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for k, f in {1: lab_crypto, 2: lab_regime, 3: lab_ensemble, 4: lab_robustness, 5: lab_etf}.items():
        if a.etape in (0, k):
            f()
