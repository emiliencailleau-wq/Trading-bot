# Guide : lancer la salle de marché à 4 agents (Windows)

La salle trade BTC, ETH et SOL contre USDC. Quatre agents travaillent ensemble et écrivent tout ce qu'ils
pensent dans le journal : 📰 l'Analyste actus, 🧠 le Stratège, 🛡️ le Superviseur et ⚡ le Trader.
Résultats et explications : [reports/desk/rapport.md](../reports/desk/rapport.md).

## Étape 1 : installation (une seule fois, 10 minutes)

1. Installe Python 3.12 depuis https://www.python.org/downloads/ (coche **« Add python.exe to PATH »**).
2. Installe Git depuis https://git-scm.com/download/win (options par défaut).
3. Ouvre l'application **Invite de commandes** (touche Windows, tape `cmd`, Entrée) et colle ces lignes une par une :

```
git clone https://github.com/emiliencailleau-wq/trading-bot.git
cd trading-bot
pip install -r requirements-desk.txt
copy .env.desk.example .env
notepad .env
```

4. Dans le Bloc-notes qui s'ouvre, laisse `MODE=paper`. Remplis Telegram si tu veux les alertes sur ton téléphone
   (voir [GUIDE_BOT_CRYPTO.md](GUIDE_BOT_CRYPTO.md), section 1). Enregistre et ferme.

## Étape 2 : paper trading (au moins 4 semaines, aucune clé, aucun argent)

Dans l'Invite de commandes, depuis le dossier `trading-bot` :

```
python -m desk --news      # ce que pense l'Analyste actus en ce moment
python -m desk --once      # un passage complet pour vérifier que tout marche
python -m desk             # la salle tourne en continu : laisse la fenêtre ouverte
```

Pour voir l'état depuis une autre fenêtre : `python -m desk --status`.
Le journal complet est dans `data\logs\desk.log`. Le PC doit rester allumé (désactive la mise en veille),
ou utilise un VPS avec Docker (section 5).

Ce que tu verras, par exemple :

```
🧠 Stratège : SOL/USDC → BUY (cassure du plus haut 48 h (122.83) avec volume x3.9; tendance 4 h haussière)
🛡️ Superviseur : SOL/USDC : ✅ accordé (risque 1.0% du capital, stop à 7.7%)
⚡ Trader : 🟢 ACHAT 0.52811 SOL/USDC à 123.55 (65.25 USDC). Stop posé à 114.09, risque 4.99.
📰 Analyste actus : ALERTE ETH : ⚠️ CoinDesk : Major exchange hacked, ether drained
```

Il est normal que la salle ne fasse rien pendant plusieurs jours : elle attend une vraie tendance.

### Commandes Telegram
`/status` capital et positions, `/actus` avis de l'Analyste, `/trades` 10 derniers trades,
`/journal` 15 dernières lignes du journal, `/pause` plus aucun achat, `/resume` reprise.

## Étape 3 : compte démo OKX (2 semaines, vrais ordres, faux argent)

1. Crée un compte sur **OKX** (version Europe) et vérifie ton identité.
2. Passe en **mode Démo** (menu Trading → Démo), puis Profil → **API** → créer une clé API démo :
   droits **Lecture** et **Trade** uniquement, jamais **Retrait**. Note la clé, le secret et la passphrase.
3. Dans `.env` : `MODE=demo`, `API_KEY=...`, `API_SECRET=...`, `API_PASSWORD=` (la passphrase),
   `DB_PATH=data/desk-demo.sqlite`. Relance `python -m desk --once`, puis `python -m desk`.
4. Vérifie dans OKX (mode Démo) qu'après chaque achat un **ordre conditionnel** (le stop) apparaît.

## Étape 4 : réel (seulement si paper et démo se sont bien passés)

- [ ] Au moins 4 semaines de paper et 2 semaines de démo sans anomalie.
- [ ] Les stops apparaissent bien sur OKX et `/pause` fonctionne.
- [ ] Clé API **réelle** avec Lecture + Trade, **sans Retrait**, si possible limitée à ton adresse IP.
- [ ] Le compte contient au moins `CAPITAL` en USDC. Commence avec une partie seulement (par exemple 200 €).
- [ ] `.env` : `MODE=live`, `ALLOW_LIVE=true`, `DB_PATH=data/desk-live.sqlite`, et `TAKER_FEE` égal à tes vrais frais.

## Option : l'Analyste actus avec Claude

Par défaut, l'Analyste lit les titres avec un lexique financier (gratuit). Pour qu'il les lise avec Claude :
`pip install anthropic`, crée une clé sur https://console.anthropic.com, puis dans `.env` :
`NEWS_LLM=true` et `ANTHROPIC_API_KEY=...`. Coût : environ 0,02 $ par analyse, au plus une par heure
et seulement si les titres ont changé, soit moins de 0,50 $ par jour.
Avec 500 € de capital, c'est jusqu'à ~3 % par an de frais en plus : à activer quand le capital grossit.

## 5. VPS avec Docker (optionnel)

```
git clone https://github.com/emiliencailleau-wq/trading-bot.git && cd trading-bot
cp .env.desk.example .env.desk && nano .env.desk
docker compose up -d --build desk
docker compose logs -f desk
```

## Sécurités

- Chaque position a un **stop posé sur l'exchange** : elle reste protégée si le PC s'éteint. Au redémarrage,
  le Trader vérifie que chaque stop existe et le repose si besoin.
- **Coupe-circuit à -25 %** du capital : pause + alerte, aucune vente forcée. `/resume` pour relancer.
- -3 % sur une journée : plus d'achat jusqu'au lendemain. Maximum 3 positions, 1 % de risque chacune.
- La salle n'achète jamais sur des données de plus de 90 minutes, ni 1 h avant/après une décision de la Fed
  (dates dans `desk/data/macro_calendar.csv`, à compléter chaque année).

## Fiscalité (France)

Plus-values crypto imposées au PFU lors d'une conversion en euros ; un échange crypto ↔ USDC n'est pas imposable.
Un compte sur une plateforme étrangère se déclare chaque année (formulaire 3916-bis).
