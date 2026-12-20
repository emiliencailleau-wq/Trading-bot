# Backtest crypto : BTC trend following 4h, 2017-2026

Mis à jour le 19/12/2026. Données : archives officielles Binance (`crypto/binance_vision.py`),
BTC/USDT en 1h du 17/08/2017 au 18/12/2026, agrégées en 4h. BTC/USDT sert de référence parce que
BTC/USDC a des trous sur Binance en 2022-2023. L'écart de prix médian entre les deux est de 0,05 %.
Capital 500, risque 1 % par trade, frais 0,10 % maker / 0,26 % taker et 0,05 % de slippage.

Commandes : `python run_crypto_backtest.py --csv data/binance_BTCUSDT_1h.csv` et `python research/crypto_robustness.py`.

## Résultat principal (sept. 2017 → déc. 2026, 9,3 ans)

| 4h, frais spec | V1 (TP 4 ATR, ta spec) | **V1.1 (stop suiveur 3 ATR, sans TP)** | Buy & hold BTC |
|---|---|---|---|
| Capital final | 546 | **871** | 5 900 |
| Performance par an | +1,0 % | **+6,2 %** | +30 % |
| Pire baisse | -8,6 % | **-9,5 %** | -84 % |
| Sharpe | 0,34 | **1,05** | – |
| Trades | 38 | 38 | – |
| Trades gagnants | 45 % | 42 % | – |
| Profit factor | 1,38 | **3,76** | – |
| R moyen par trade | +0,24 | **+1,56** | – |
| Frais élevés (0,25/0,40 % + 0,10 %) | +0,5 %/an | +5,7 %/an | – |

V1.1 reprend exactement les entrées de la V1 et le stop initial à 2 ATR. Seule la sortie change :
au lieu d'un objectif fixe à 4 ATR, le stop remonte à chaque clôture à « plus haut des clôtures − 3 ATR »,
et la sortie de tendance EMA 20 < EMA 50 reste active.

**En 1h, les deux versions perdent environ 8 % par an (-57 % sur 9 ans)**, avec 185 trades dont 26 % de gagnants. C'est confirmé : le 1h est à exclure.

![Courbe de capital](equity.png)

## Pourquoi la V1 gagne si peu

Le trend following gagne grâce à quelques très grosses tendances. L'objectif fixe à 4 ATR les coupe :
le trade de décembre 2020 sort à +1,8 R en V1, alors qu'il fait +17 R en V1.1. Sans ces queues de distribution,
il reste +0,24 R par trade, et les frais en mangent la moitié.

## Robustesse (research/results/crypto/)

1. **Hors échantillon.** Tout a été calé sur 2017-2021, puis testé sur 2022-2026 sans rien changer :
   la V1 passe de +1,8 %/an à +0,3 %/an, la V1.1 de +10,7 %/an à **+2,5 %/an**. La V1.1 reste positive mais
   ralentit nettement : 2021-2026 est presque plat jusqu'au trade d'août 2026 (+16 R).
2. **Autre marché (ETH, jamais utilisé pour le calage).** V1 : -0,2 %/an. V1.1 : **+3,1 %/an**, pire baisse -11,7 %.
3. **Stop suiveur de 2 à 5 ATR.** Toutes les valeurs sont positives sur BTC, en calage comme hors échantillon.
   3 ATR est la valeur standard et la meilleure sur ETH. Ce n'est pas un réglage choisi au hasard sur un pic.
4. **Paramètres de la V1 (54 combinaisons voisines).** Seulement 52 % sont rentables, avec une médiane de +0,03 %/an.
   La V1 ne tient que grâce au choix exact de ses paramètres, ce qui est un signe de fragilité.
5. **Date de départ (2018 à 2025).** La V1 reste entre -0,4 et +1,7 %/an quelle que soit la date.
6. **Monte Carlo (5 000 tirages de l'ordre des trades clos).** Pour la V1.1, la pire baisse médiane est de -5 %,
   avec 5 % des cas au-delà de -9,4 % et 1 % au-delà de -12 %. Il faut y ajouter le gain latent rendu
   avant que le stop suiveur ne sorte, d'où les -9,5 % réels. Le coupe-circuit à -25 % reste loin.
   La plus longue série réelle de pertes est de 5 trades.
7. **Variantes rejetées.** Entrer dès que EMA 20 > EMA 50, sans attendre un croisement frais, multiplie les trades
   par 8 et la pire baisse par 2 à 3, pour un résultat moins bon hors échantillon.

## Ce qu'il faut en attendre honnêtement

- Environ +3 à +6 % par an avec une pire baisse autour de -10 à -12 %. C'est loin des +30 %/an du BTC,
  mais sans ses -84 %. Avec 1 % de risque, le bot n'est investi que 6 % du temps.
- Le résultat dépend de 3 ou 4 grosses tendances en 9 ans. Il peut se passer 1 à 2 ans sans gain (2021-2025).
- Avec 500 €, cela fait environ 15 à 30 € par an. Le bot sert d'abord à valider la méthode avant d'augmenter le capital.

## Hypothèses du moteur

- Signal lu à la clôture de la bougie, ordre au marché à l'ouverture suivante (taker + slippage).
- Stop exécuté au niveau du stop moins le slippage, ou à l'ouverture si le cours ouvre déjà en dessous.
  Si une bougie touche à la fois le stop et l'objectif, c'est le stop qui est compté.
- Le vrai moteur du bot (`crypto/engine.py`) a été rejoué bougie par bougie sur 2017-2026 :
  **37 trades sur 38 sont identiques au backtest**, avec un résultat de 371,33 contre 370,95. Le seul écart est une entrée décalée
  d'une bougie, à cause d'une coupure de données Binance en novembre 2020.
