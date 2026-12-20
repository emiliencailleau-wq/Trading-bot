# trading-bot

Bot de trading trend following pour Interactive Brokers (IBKR), en Python.

- `bot/data.py` : téléchargement des cours (Yahoo Finance)
- `bot/strategies.py` : dual momentum 1 ligne (petit capital) et trend following 8 ETF avec volatilité cible
- `bot/backtest.py` : backtest avec frais IBKR Tiered et coupe-circuit
- `run_backtest.py` : lance les backtests, écrit `reports/backtest.md`

```
pip install -r requirements.txt
python run_backtest.py
```

## Lancer le bot (compte papier IBKR)

1. Installer [IB Gateway](https://www.interactivebrokers.ie/fr/trading/ib-api.php), se connecter avec le compte **papier**, et activer l'API (port 4002, « Read-Only API » décoché).
2. `pip install -r requirements.txt`
3. Simulation (aucun ordre) : `python -m bot.live`
4. Ordres sur le compte papier : `python -m bot.live --execute`

Le bot refuse de passer des ordres sur un compte réel sans `--live`.
À lancer une fois par mois (fin de mois). Journal : `logs/bot.log`.

**Coupe-circuit** : à -25 % du capital de départ, le bot crée `PAUSE` et `ALERTE.txt` et ne passe plus d'ordre. Il ne vend rien. Supprimer `PAUSE` pour le relancer.

Tests : `python -m pytest tests`

## Bot crypto BTC/USDC (V1.1, prêt pour le paper trading)

Trend following long-only sur BTC/USDC en 4h : EMA 20/50/200, RSI, ADX, stop 2 ATR puis stop suiveur 3 ATR, risque 1 %/trade.
**Guide de lancement : [docs/GUIDE_BOT_CRYPTO.md](docs/GUIDE_BOT_CRYPTO.md)**. Résultats : [reports/crypto/backtest.md](reports/crypto/backtest.md).

- `crypto/strategy.py` : indicateurs et signaux (bougies clôturées)
- `crypto/backtest.py` : moteur de backtest (frais maker/taker, slippage, SL/TP, stop suiveur, cooldown)
- `crypto/engine.py` : décisions du bot en temps réel (mêmes règles que le backtest)
- `crypto/broker.py` : ccxt (Testnet / réel), paper trading sur cours réels, rejeu historique
- `crypto/bot.py` : boucle principale, Telegram, coupe-circuit ; `crypto/storage.py` : SQLite
- `crypto/binance_vision.py` : historique complet Binance depuis 2017
- `research/crypto_robustness.py` : robustesse (walk-forward, ETH, paramètres, Monte Carlo)
- `Dockerfile`, `docker-compose.yml`, `.env.example` : déploiement VPS

```
pip install -r requirements-crypto.txt
python -m crypto.binance_vision --symbol BTCUSDT
python run_crypto_backtest.py --csv data/binance_BTCUSDT_1h.csv
python -m crypto.bot --once
```
