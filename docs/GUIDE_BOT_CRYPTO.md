# Guide : lancer le bot crypto BTC/USDC

Le bot applique la stratégie V1.1 en 4h : entrées de la V1 (croisement EMA 20/50, prix au-dessus de l'EMA 200,
ADX > 20, RSI < 70), stop initial à 2 ATR, puis stop suiveur à 3 ATR et sortie si EMA 20 < EMA 50.
Pour revenir à la V1 d'origine (objectif fixe 4 ATR), mets `TP_ATR=4` et `TRAIL_ATR=none` dans `.env`.

## Les 3 modes

| Mode | Prix | Ordres | Clés API | Usage |
|---|---|---|---|---|
| `paper` | réels (Kraken ou Binance) | simulés par le bot | aucune | **étape 1 : 2 à 4 semaines** |
| `testnet` | Binance Testnet | vrais ordres, faux argent | testnet.binance.vision | étape 2 : tester les vrais ordres stop |
| `live` | Kraken | vrais ordres, vrai argent | Kraken (trading uniquement) | étape 3, avec `ALLOW_LIVE=true` |

Chaque mode a sa propre base SQLite : change `DB_PATH` quand tu passes d'un mode à l'autre
(par exemple `data/paper.sqlite`, `data/testnet.sqlite`, `data/live.sqlite`).

## 1. Telegram (5 minutes)

1. Dans Telegram, écris à **@BotFather** et envoie `/newbot`, puis copie le token qu'il te donne.
2. Écris n'importe quel message à ton nouveau bot.
3. Ouvre `https://api.telegram.org/bot<TOKEN>/getUpdates` dans un navigateur et relève le nombre `"chat":{"id": ...}`.
4. Mets ces deux valeurs dans `.env` (`TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`).

Commandes à envoyer au bot : `/status`, `/pause`, `/resume`, `/trades`. Le bot n'obéit qu'à ton chat.
Tu reçois une alerte à chaque achat, vente, erreur réseau répétée ou déclenchement du coupe-circuit,
ainsi qu'un rapport chaque matin (`DAILY_REPORT_HOUR_UTC=7`, soit 8 h à Paris en hiver).

## 2. Lancer en paper trading sur ton PC (Windows)

```
git clone https://github.com/emiliencailleau-wq/trading-bot.git
cd trading-bot
pip install -r requirements-crypto.txt
copy .env.example .env
```

Ouvre `.env`, remplis Telegram et laisse `MODE=paper`. Ensuite :

```
python -m crypto.bot --once     # un passage pour vérifier que tout marche
python -m crypto.bot            # en continu (laisser la fenêtre ouverte)
python -m crypto.bot --status   # état, dans une autre fenêtre
```

Le PC doit rester allumé. Pour 2 à 4 semaines sans interruption, le VPS (étape 4) est plus simple.

## 3. Binance Spot Testnet (vrais ordres, faux argent)

1. Va sur https://testnet.binance.vision, connecte-toi avec GitHub et clique sur « Generate HMAC_SHA256 Key ».
2. Dans `.env`, mets `MODE=testnet`, `EXCHANGE=binance`, `API_KEY=...`, `API_SECRET=...` et `DB_PATH=data/testnet.sqlite`.
3. Si le bot répond que `BTC/USDC` n'existe pas sur le testnet, mets `SYMBOL=BTC/USDT`.

Le testnet crédite des soldes fictifs importants. Le bot n'en utilise que `CAPITAL` (500), plus ses gains.
Le testnet est parfois remis à zéro par Binance : le bot le détecte (stop absent) et t'alerte.

## 4. Déploiement sur un VPS Linux avec Docker

```
git clone https://github.com/emiliencailleau-wq/trading-bot.git && cd trading-bot
cp .env.example .env && nano .env
docker compose up -d --build
docker compose logs -f          # suivre le journal
docker compose ps               # « healthy » = le bot tourne
docker compose restart          # après une modification de .env
```

La base et les journaux sont dans `./data` sur le VPS et sont conservés entre les redémarrages.
Le conteneur redémarre tout seul après un plantage ou un redémarrage du VPS.
Au démarrage, le bot vérifie que le stop de la position ouverte est toujours sur l'exchange et le repose si besoin.

## 5. Passage en réel (après 2 à 4 semaines de paper sans anomalie)

Checklist avant `MODE=live` :
- [ ] Les trades paper ou testnet correspondent aux signaux attendus (compare avec `/trades`).
- [ ] Les alertes Telegram arrivent bien, y compris `/pause` et `/resume`.
- [ ] La clé API Kraken a seulement les droits « Query funds », « Query open orders & trades », « Create & modify orders »
      et « Cancel/close orders ». **Jamais le droit de retrait.**
- [ ] Le compte Kraken contient au moins `CAPITAL` en USDC.
- [ ] `.env` contient `MODE=live`, `EXCHANGE=kraken`, `ALLOW_LIVE=true` et `DB_PATH=data/live.sqlite`.

## Sécurités intégrées

- **Stop posé sur l'exchange** (stop-limit, limite 0,5 % sous le déclenchement) : la position reste protégée même si le bot ou le VPS s'arrête.
  Si le cours passe sous la limite sans exécution, le bot vend au marché.
- **Coupe-circuit à -25 %** du capital de départ : le bot se met en pause et t'alerte. Il ne vend rien ;
  la position éventuelle garde son stop. Envoie `/resume` pour relancer.
- **Signaux uniquement sur bougies clôturées.** Le bot ne vend jamais plus que ce qu'il a acheté et n'engage jamais plus de 95 % de son capital.
- `DRY_RUN=true` : le bot calcule et annonce ses signaux sans passer aucun ordre.
- Après un arrêt, le bot reprend là où il en était (base SQLite) et ne rejoue pas une bougie déjà traitée.

## Fiscalité (France)

Les plus-values crypto sont imposées à la flat tax (PFU, environ 30 %, taux à vérifier pour l'année) lors d'une conversion en euros. Un échange BTC ↔ USDC n'est pas imposable.
Un compte sur une plateforme étrangère (Kraken, Binance) se déclare chaque année sur le formulaire 3916-bis.
