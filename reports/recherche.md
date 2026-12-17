# Recherche autonome du 17 décembre 2026

Objectif : vérifier si la stratégie choisie est solide, ou si elle a juste eu de la chance sur une période. Tous les tests incluent les frais IBKR Tiered (0,05 %, minimum 1,25 € par ordre) et des parts entières. Données brutes dans `research/results/`.

## 1. Les 5 enseignements principaux

1. **Avec 200 €, l'ennemi n°1 ce sont les frais, pas la stratégie.** Chaque changement de ligne coûte 2,50 € (une vente et un achat), soit 1,25 % du capital. Avec 3 à 4 changements par an, cela fait environ **2 % de rendement perdu chaque année**. À 1 000 €, ce coût tombe à 0,5 %, et à 2 000 € à 0,4 %.
2. **Les filtres de tendance réduisent fortement les grosses chutes, sans miracle sur le rendement.** Sur 33 ans de S&P 500 (1994 à 2026), la règle « actions si le cours est au-dessus de sa moyenne 10 mois, sinon monétaire » rapporte environ 9,8 % par an contre 10,4 % en achat simple. Mais la pire chute tombe de **-55 % à -25 %** (2008 : -10 % au lieu de -55 % ; 2000-2002 : -12 % au lieu de -47 %).
3. **Sur la période récente (2010 à 2026), garder simplement le MSCI World a fait mieux** : 11,5 % par an, mais avec une chute de -33 %, au-delà de ta limite de -25 %. C'est une période de hausse presque ininterrompue, où les stratégies de tendance sont toujours en retard. Elles se rattrapent lors des krachs longs (2000, 2008), absents de cet échantillon européen.
4. **Les paramètres comptent moins qu'on ne le croit.** Sur 1 ligne, les variantes à 6, 9 et 12 mois, avec ou sans filtre anti-faux signaux, donnent toutes entre 7 et 10 % par an, avec une pire chute de -22 % à -30 %. Celle qui sort première change selon la date de départ : choisir « la meilleure » serait du surapprentissage. La variante 1 mois, elle, est mauvaise (trop d'ordres).
5. **La version multi-ETF n'a de sens qu'à partir d'environ 5 000 à 10 000 €.** En ETF européens, elle est très stable (pire chute -12 %) mais rapporte peu (3,5 % par an). Les obligations ont beaucoup pesé en 2022, et la cible de volatilité à 10 % est trop prudente. À retravailler plus tard si le capital augmente.

## 2. Variante prometteuse, à surveiller

« MSCI World si sa tendance 10 mois est positive, sinon l'or si sa tendance est positive, sinon le monétaire » : **8,5 % par an et une pire chute de -20 % depuis 2010**, contre 7,6 % et -28 % pour la règle actuelle (200 €).
Mais avec une moyenne de 8 ou 12 mois au lieu de 10, la pire chute remonte vers -26 %. L'avantage est donc en partie de la chance. **Je garde la règle actuelle dans le bot** et je ferai tourner cette variante en parallèle pendant le paper trading pour comparer en conditions réelles.

## 3. Ce qu'un professionnel retiendrait

- Les attentes réalistes pour ce bot : **6 à 9 % par an en moyenne, avec des années négatives et une chute possible de -20 à -30 %**. Aucun backtest honnête ne promet plus.
- Le vrai levier avec un petit capital, c'est **d'ajouter de l'argent régulièrement**. Passer de 200 € à 1 000 € fait gagner plus (environ 1,7 % de frais en moins par an) que n'importe quel réglage de la stratégie.
- Le coupe-circuit en mode « pause et alerte » est le bon choix : dans tous les tests, vendre automatiquement à -25 % aurait figé la perte juste avant la remontée.

## 4. Limites

Les cours passés ne prédisent pas l'avenir. L'historique des ETF européens commence en 2009-2010, d'où l'utilisation de proxys américains pour les périodes plus anciennes. Les ordres sont simulés au cours de clôture, sans écart achat-vente.
