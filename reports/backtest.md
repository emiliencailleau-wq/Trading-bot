# Backtest de la stratégie : résultats (décembre 2026)

Données : cours de clôture ajustés des dividendes (Yahoo Finance). Frais simulés : tarif IBKR Tiered, 0,05 % par ordre, minimum 1,25 par ordre. Signaux calculés à chaque fin de mois.
Coupe-circuit : le bot vend tout et s'arrête si le compte perd 25 % par rapport au capital de départ.

![Courbes](equity.png)

## Tableau

|                  | A. Dual momentum 1 ligne, 200 (proxies US)   | A2. Idem sans coupe-circuit   | B. Dual momentum 1 ligne, 200 EUR (ETF UCITS réels, parts entières)   | C. Trend following 8 ETF, 10 000 (proxies US)   | D. Même stratégie 8 ETF avec seulement 200   | Réf. Acheter et garder S&P 500, 200   | Réf2. Idem sans coupe-circuit   |
|:-----------------|:---------------------------------------------|:------------------------------|:----------------------------------------------------------------------|:------------------------------------------------|:---------------------------------------------|:--------------------------------------|:--------------------------------|
| Période          | 2008-06 à 2026-12                            | 2008-06 à 2026-12             | 2010-12 à 2026-12                                                     | 2008-06 à 2026-12                               | 2008-06 à 2026-12                            | 2008-06 à 2026-12                     | 2008-06 à 2026-12               |
| Capital final    | 140.1                                        | 200.6                         | 646.1                                                                 | 27078.17                                        | 144.93                                       | 140.42                                | 1506.56                         |
| Rendement annuel | -1.9%                                        | 0.0%                          | 7.6%                                                                  | 5.5%                                            | -1.7%                                        | -1.9%                                 | 11.6%                           |
| Volatilité       | 5.7%                                         | 17.3%                         | 14.4%                                                                 | 8.6%                                            | 3.3%                                         | 4.6%                                  | 19.7%                           |
| Sharpe (rf=0)    | -0.3                                         | 0.09                          | 0.58                                                                  | 0.67                                            | -0.47                                        | -0.39                                 | 0.66                            |
| Pire baisse      | -33.0%                                       | -48.7%                        | -28.4%                                                                | -17.5%                                          | -26.9%                                       | -30.8%                                | -47.2%                          |
| Pire année       | -30.0%                                       | -23.6%                        | -16.1%                                                                | -8.2%                                           | -15.5%                                       | -29.8%                                | -29.0%                          |
| Ordres           | 6                                            | 119                           | 57                                                                    | 1193                                            | 46                                           | 2                                     | 1                               |
| Ordres/an        | 0.3                                          | 6.4                           | 3.6                                                                   | 64.6                                            | 2.5                                          | 0.1                                   | 0.1                             |
| Frais totaux     | 7.5                                          | 148.75                        | 71.25                                                                 | 1731.01                                         | 57.5                                         | 2.5                                   | 1.25                            |
| Coupe-circuit    | 2008-12-01                                   | non déclenché                 | non déclenché                                                         | non déclenché                                   | 2009-04-03                                   | 2008-10-09                            | non déclenché                   |

## Ce qu'il faut en retenir

1. **La version 8 ETF (C) est la meilleure stratégie** : environ 5,5 % par an, pire baisse de -17,5 %, jamais plus de -8,2 % sur une année civile. Elle n'a jamais touché le coupe-circuit. Elle gagne moins que le S&P 500 pendant ce long marché haussier, mais avec trois fois moins de baisse.
2. **Avec 200 €, les frais mangent la stratégie.** La même version 8 ETF avec 200 € (D) perd de l'argent, et le dual momentum sur 1 ligne (A2) dépense 149 € de frais en 18 ans pour un gain nul. Un minimum de 1,25 € par ordre coûte environ 0,6 % du capital à chaque ordre.
3. **La version 1 ligne en ETF européens (B) est la seule qui tient avec 200 €** : 7,6 % par an depuis fin 2010, pire baisse -28 %, environ 3,6 ordres par an. Elle aurait dépassé votre limite de -25 % d'un cheveu sans déclencher le coupe-circuit, car la baisse s'est faite depuis un plus haut.
4. **Le coupe-circuit à -25 % du capital de départ se déclenche en 2008 pour presque tout**, y compris l'achat simple du S&P 500, qui aurait ensuite fait x7,5. Démarrer juste avant un krach est le pire scénario. Il vaut mieux garder le coupe-circuit comme alarme qui met le bot en pause et vous demande une décision, plutôt que comme une vente définitive.

## Limites

- Les versions A, C et D utilisent des ETF américains (en USD), car ils ont plus d'historique. Un résident européen ne peut pas les acheter : le bot réel utilisera leurs équivalents UCITS.
- Le passé ne garantit rien. Ces chiffres servent à comparer les règles entre elles, pas à prédire un rendement.
