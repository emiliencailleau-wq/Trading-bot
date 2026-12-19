# Backtest crypto V1 : BTC/USDC trend following long-only

Lancé le 19/12/2026 avec `python run_crypto_backtest.py`. Capital 500 USDC, risque 1 % par trade,
spécifications V1 exactes (EMA 20/50/200, RSI 14 < 70, ADX 14 > 20, SL 2 ATR, TP 4 ATR,
sortie si EMA 20 < EMA 50, cooldown 2 bougies après un stop, position plafonnée à 95 % du solde).

**Période testée : 22/01/2025 → 19/12/2026 (23 mois)**, après 200 bougies 4h de chauffe pour l'EMA 200.
Pendant cette période le BTC a perdu 55 % (pire baisse -66 %).

## Résultats (frais de la spec : 0,10 % maker / 0,26 % taker + 0,05 % de slippage)

| | 4h | 1h | Buy & hold BTC |
|---|---|---|---|
| Capital final | **507 USDC** | 412 USDC | 225 USDC |
| Performance totale | **+1,4 %** | -17,6 % | -55 % |
| Pire baisse | **-1,9 %** | -19,3 % | -66 % |
| Nombre de trades | 6 | 34 | – |
| Trades gagnants | 50 % | 26 % | – |
| Profit factor | 1,36 | 0,40 | – |
| Frais payés | 7 USDC | 60 USDC | – |
| Temps investi | 3 % | 3 % | 100 % |
| Sorties stop / objectif / tendance | 3 / 3 / 0 | 21 / 9 / 4 | – |

Sensibilité aux frais (fichier `resultats.csv`) :

| | 4h | 1h |
|---|---|---|
| Sans frais (référence théorique) | +3,0 % | -4,9 % |
| Frais spec | +1,4 % | -17,6 % |
| Frais élevés (0,25 / 0,40 % + 0,10 % slip) | +0,4 % | -26,9 % |

![Courbe de capital](equity.png)

## Lecture

1. **4h : la stratégie protège le capital mais ne prouve rien encore.** +1,4 % quand le BTC fait -55 %,
   avec une pire baisse de -1,9 %. Mais 6 trades en 23 mois, c'est beaucoup trop peu pour conclure :
   un seul trade de plus ou de moins change le signe du résultat. Les 4 filtres cumulés (croisement *frais*
   + prix > EMA 200 + ADX > 20 + RSI < 70) ne laissent passer qu'environ 3 signaux par an.
2. **1h : à abandonner.** La stratégie perd même sans frais (-4,9 %). En 1h l'ATR est petit, donc le stop
   à 2 ATR est à ~1 % du prix : la taille de position monte au plafond de 95 % du capital et les frais
   aller-retour (~0,6 % avec le slippage) coûtent environ 0,5 R par trade. Résultat : 60 USDC de frais,
   soit 12 % du capital, et 26 % de trades gagnants seulement.
3. **Un stop coûte en réalité ~1,3 R et un objectif rapporte ~1,7 R** (frais + slippage), donc le ratio
   1:2 théorique devient environ 1:1,3. Il faut gagner au moins ~43 % des trades pour être rentable.

## Hypothèses du moteur (conservatrices)

- Signal lu à la clôture de la bougie, ordre au marché à l'ouverture suivante (taker + slippage).
- Stop-Loss = stop-market : exécuté au stop moins le slippage, ou à l'ouverture si le prix ouvre sous le stop.
- Take-Profit = ordre limite : exécuté au prix objectif, frais maker.
- Si une bougie touche le stop et l'objectif, on compte le stop.
- Le test `tests/test_crypto.py` vérifie l'absence de look-ahead (indicateurs identiques sur données tronquées),
  le risque ≤ 1 %, le plafond 95 % et le cooldown.

## Limites

- Données Yahoo `BTC-USD` (moyenne multi-exchanges), pas exactement le carnet BTC/USDC de Kraken ou Binance.
- Yahoo ne fournit l'horaire que sur 2 ans, et ces 2 ans sont un marché baissier : la stratégie n'a pas été
  testée sur une vraie phase haussière longue (2020-2021, 2023-2024).

## Prochaine étape recommandée

Tester le 4h sur 2019-2026 (≈ 25-40 trades attendus) avant le paper trading. Sur ton PC :

```
pip install ccxt
python -m crypto.fetch_ccxt --exchange binance --symbol BTC/USDC --timeframe 1h --since 2019-01-01
python run_crypto_backtest.py --csv data/binance_BTCUSDC_1h.csv
```

Ne pas changer les paramètres sur la base de ces 6 trades : ce serait du surajustement.
