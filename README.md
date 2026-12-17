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
