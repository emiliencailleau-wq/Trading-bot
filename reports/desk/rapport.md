# Salle de marché à 4 agents : rapport d'entraînement (20 décembre 2026)

## En bref

- **Le scalping (15 minutes) perd de l'argent sur toutes les variantes testées**, une fois les frais payés.
  C'est la conclusion la plus importante de l'entraînement.
- La version retenue décide **toutes les heures** sur BTC, ETH et SOL, mais ne garde que les signaux
  alignés avec la tendance 4 h. Elle fait ~4 trades par mois au total et garde une position **5 jours en médiane**.
- Backtest 2021-2026 de la salle complète (les vrais agents, bougie par bougie), 500 €, frais OKX Europe :
  **+9,2 %/an, pire baisse -20 %**. Sur 2024-2026, une période que les règles n'ont jamais vue :
  **+4,4 %/an, pire baisse -17,5 %**, alors qu'ETH a perdu 32 % et SOL 41 % sur la même période.
- **Les frais font tout** : à 0,10 % par ordre la salle fait +13,4 %/an, à 0,40 % +5,6 %/an.
- Plateforme : **OKX Europe** (agréé MiCA). Binance ne permet plus de trader depuis la France
  (juillet 2026), et Kraken Pro est trop cher pour ce rythme.

![Courbe de capital](equity.png)

## 1. Ce qui a été testé (≈ 1 900 configurations)

Données : bougies Binance 15 minutes de janvier 2021 à décembre 2026 pour BTC, ETH et SOL
(209 000 bougies par actif), et 2 ans de bougies 1 h Yahoo pour 5 ETF UCITS (IWDA, CSPX, EQQQ, SXR8, EUNL).
Méthode : signal sur bougie close, exécution à l'ouverture suivante, stop supposé touché en premier.
Paramètres choisis sur 2021-2023, jugés sur 2024-2026.

| Famille testée | Unité | Résultat médian sur 2024-2026 (frais 0,12 %/côté) |
|---|---|---|
| Cassure de plus haut + volume | 15 min | **-55 %/an** |
| Retour à la moyenne (RSI 2, Bollinger) | 15 min | **-35 %/an** |
| Croisement EMA 9/21 + ADX | 15 min | -16 %/an |
| Cassure de plus haut + volume | 1 h | -17 %/an |
| Retour à la moyenne | 1 h | -11 %/an |
| Même chose avec filtre de tendance journalière | 15 min / 1 h | toujours négatif |
| ETF intraday (frais IBKR avec 500 €) | 1 h | 99 % des variantes perdent |

Pourquoi : en 15 minutes, le gain brut moyen d'un trade est de 0,05 à 0,10 %, alors qu'un aller-retour
coûte 0,25 à 0,50 %. Les meilleures configurations de 2021-2023 (jusqu'à +130 %/an sur le papier) se sont
toutes effondrées sur 2024-2026 : c'était du surajustement. Sur les ETF, avec 500 € chez IBKR, un ordre
coûte au minimum 1,25 €, soit 0,25 % : impossible de gagner sur des mouvements intraday de 0,05 %.

Fichiers : `research/results/fast/grille_crypto.csv`, `grille_regime.csv`, `grille_ensemble.csv`, `grille_etf.csv`.

## 2. Ce qui fonctionne : entrées rapides dans le sens de la tendance de fond

Seule famille positive à la fois en apprentissage et en test, **sur les 3 actifs** :
une cassure en 1 h acceptée seulement quand la tendance 4 h est haussière, et un stop suiveur large.

Robustesse : sur 108 réglages voisins (cassure 24/36/48/72 h, volume x1/1,5/2, stop 6/8/10 ATR),
**88 % sont positifs en apprentissage et 90 % en test** (`research/results/fast/robustesse_1h.csv`).
Le réglage retenu (48 h, x1,5, 8 ATR) est au milieu du plateau, pas sur un pic.

## 3. Résultats de la salle complète

| Période | Capital final (départ 500) | Par an | Pire baisse | Trades/mois | Gagnants | Frais payés |
|---|---|---|---|---|---|---|
| 2021-2026 | 840 | +9,2 % | -20,0 % | 4,3 | 31 % | 124 |
| 2021-2023 (apprentissage) | 736 | +14,3 % | -20,0 % | 4,5 | 28 % | 48 |
| **2024-2026 (test)** | **567** | **+4,4 %** | **-17,5 %** | 4,1 | 34 % | 51 |
| 2021-2026, frais 0,10 % | 1 048 | +13,4 % | -18,3 % | 4,4 | 31 % | 77 |
| 2021-2026, frais 0,40 % | 687 | +5,6 % | -21,1 % | 3,0 | 33 % | 115 |

Par année : 2021 +29,7 %, 2022 -9,8 %, 2023 +26,0 %, 2024 +15,1 %, 2025 +0,4 %, 2026 -1,3 %.

À lire honnêtement :
- Seuls 31 % des trades gagnent : beaucoup de petites pertes (-1 % du capital au plus), quelques gros gains.
  Il faut accepter de longues séries : jusqu'à 16 pertes d'affilée dans le backtest (chacune ≤ 1 % du capital).
- SOL fait l'essentiel du gain (+243 €), ETH +86 €, BTC à peine +10 € sur 6 ans.
- Garder 1/3 de chaque crypto sans rien faire aurait rapporté davantage sur 6 ans (×4, grâce à SOL),
  mais avec des baisses de -90 % (2022) et -80 % (2025-2026). La salle échange ce potentiel contre une
  pire baisse de -20 %. Le coupe-circuit à -25 % n'a jamais été touché.
- L'Analyste actus n'est **pas** dans ces chiffres : il n'existe pas d'archive d'actualités datées à
  la minute pour 2021-2026. Son rôle est défensif (bloquer, réduire, resserrer), et son effet devra
  être mesuré en paper trading.

## 4. Les 4 agents

| Agent | Rôle | Peut… | Ne peut pas… |
|---|---|---|---|
| 📰 Analyste actus | lit Yahoo Finance, CoinDesk, Cointelegraph, Decrypt, The Block, Fed, BCE, Investing.com, le Fear & Greed, et le calendrier de la Fed. Score par actif et alerte d'événement grave (piratage, faillite, retraits suspendus). Option : Claude lit les titres. | bloquer un achat, diviser une taille par 2, faire resserrer un stop | déclencher un achat |
| 🧠 Stratège | à chaque bougie 1 h close : tendance 4 h + cassure 48 h + volume, stop suiveur 8 ATR, sortie si la tendance 4 h se retourne | proposer achat, vente, remontée de stop | passer un ordre |
| 🛡️ Superviseur | chef de salle : coupe-circuit -25 % (pause, sans vente forcée), -3 % par jour, 3 positions max, 95 % d'exposition max, 6 achats/jour max, données périmées, stop trop proche des frais | refuser tout achat, mettre la salle en pause | bloquer une vente ou un stop |
| ⚡ Trader | calcule la taille (1 % de risque), achète, pose le stop **sur l'exchange**, le remonte, vérifie toutes les 20 s qu'il existe toujours | exécuter | décider seul |

## 5. Plateforme

| Plateforme | Trading spot depuis la France | Frais niveau de base | Verdict |
|---|---|---|---|
| Binance | **non** depuis juillet 2026 (MiCA) | 0,10 % | impossible |
| Kraken Pro | oui | 0,40 % maker / 0,80 % taker (sept. 2026) | trop cher pour ce rythme |
| **OKX Europe** | oui, agréé MiCA | 0,10 % maker / 0,20 % taker (compte spot) | **retenu** ; compte démo gratuit, API ccxt `myokx` |

Les frais OKX se vérifient dans ton compte (Profil → Niveau de frais) avant le passage en réel.

Sources : [crypto.news, Binance en France](https://crypto.news/binance-users-in-france-lose-trading-access-after-mica-deadline/),
[cryptoticker, frais OKX](https://cryptoticker.io/en/okx-fees/), [calendrier de la Fed](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm).

## 6. Limites

- Les données historiques viennent de Binance (paires USDT) ; OKX USDC a des prix quasi identiques mais un carnet
  moins profond : le glissement réel peut être un peu plus élevé que les 0,05 % supposés.
- Les ordres OKX (stop conditionnel au marché, compte démo) sont vérifiés hors ligne contre ccxt, pas encore contre
  le vrai serveur : le premier lancement en mode `demo` sert à ça.
- Une stratégie qui a marché de 2021 à 2026 peut ne plus marcher. D'où : paper trading 4 semaines, démo 2 semaines,
  puis réel avec une petite partie du capital.

Reproduire : `python -m desk.research.fast_lab`, puis `python -m desk.research.make_report`.
