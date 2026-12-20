"""📰 Analyste actus : lit en continu les actualités finance / crypto / macro et en tire un avis par actif.

Sources (gratuites, sans compte) :
- Yahoo Finance (recherche d'actualités par mot-clé) ;
- flux RSS : CoinDesk, Cointelegraph, Decrypt, The Block, Réserve fédérale, BCE, Investing.com ;
- indice Fear & Greed crypto (alternative.me) ;
- calendrier des décisions de la Fed (desk/data/macro_calendar.csv).

Deux cerveaux :
- par défaut, un lexique financier pondéré (anglais + français), gratuit et instantané ;
- en option (NEWS_LLM=true), Claude lit les titres et rend un avis structuré. Payant : au plus un
  appel par heure et seulement si les titres ont changé.

Le résultat (NewsBrief) ne déclenche jamais d'achat : il peut seulement bloquer, réduire une taille,
ou demander au Superviseur de resserrer un stop. Les titres sont des données, jamais des ordres.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from ..config import NewsParams

log = logging.getLogger("desk")
UA = {"User-Agent": "Mozilla/5.0 (trading-desk research bot)"}
CALENDAR = Path(__file__).resolve().parent.parent / "data" / "macro_calendar.csv"

RSS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "The Block": "https://www.theblock.co/rss.xml",
    "Fed": "https://www.federalreserve.gov/feeds/press_all.xml",
    "BCE": "https://www.ecb.europa.eu/rss/press.html",
    "Investing": "https://www.investing.com/rss/news_25.rss",
}
YAHOO_QUERIES = ["bitcoin", "ethereum", "solana", "crypto", "stock market", "federal reserve"]

ASSET_WORDS = {
    "BTC": ["bitcoin", "btc", "ibit", "saylor", "microstrategy"],
    "ETH": ["ethereum", "ether ", "eth ", "vitalik"],
    "SOL": ["solana", " sol "],
}
MACRO_WORDS = ["fed", "fomc", "powell", "inflation", "cpi", "rates", "taux", "bce", "ecb", "recession", "récession",
               "tariff", "droits de douane", "jobs report", "payrolls", "treasury", "dollar", "s&p", "nasdaq",
               "stock market", "wall street", "crypto market", "sec ", "bourse", "marchés"]

# lexique pondéré : +2/-2 fort, +1/-1 modéré
LEXICON = {
    # négatif fort : risques d'événement
    "hack": -2, "hacked": -2, "exploit": -2, "stolen": -2, "drained": -2, "piratage": -2,
    "bankrupt": -2, "bankruptcy": -2, "faillite": -2, "insolvent": -2, "collapse": -2, "effondrement": -2,
    "depeg": -2, "halts withdrawals": -2, "suspends withdrawals": -2, "fraud": -2, "fraude": -2,
    "ban": -1.5, "interdiction": -1.5, "lawsuit": -1.5, "sues": -1.5, "crackdown": -1.5, "liquidations": -1.5,
    "crash": -2, "plunge": -1.5, "plunges": -1.5, "tumble": -1.5, "tumbles": -1.5, "selloff": -1.5,
    "sell-off": -1.5, "chute": -1.5, "dégringole": -1.5, "capitulation": -1.5,
    # négatif modéré
    "falls": -1, "drops": -1, "slides": -1, "slump": -1, "bearish": -1, "outflows": -1, "baisse": -1,
    "recule": -1, "fear": -1, "peur": -1, "warning": -1, "hawkish": -1, "rate hike": -1, "hausse des taux": -1,
    "short": -0.5, "shorting": -1, "downgrade": -1, "cuts target": -1, "slashes": -1, "inflation surge": -1,
    "recession": -1, "récession": -1, "tariffs": -0.5, "delist": -1.5, "delisting": -1.5,
    # positif modéré
    "rises": 1, "gains": 1, "climbs": 1, "rally": 1, "rallies": 1, "bullish": 1, "inflows": 1, "hausse": 1,
    "rebound": 1, "rebond": 1, "upgrade": 1, "approval": 1, "approves": 1, "approved": 1, "adoption": 1,
    "rate cut": 1, "baisse des taux": 1, "dovish": 1, "partnership": 0.5, "record high": 1.5,
    "all-time high": 1.5, "plus haut historique": 1.5, "surge": 1.5, "surges": 1.5, "soars": 1.5, "bondit": 1.5,
    "etf approval": 2, "strategic reserve": 1.5, "accumulates": 1, "buys": 0.5,
    "falling": -1, "fall": -1, "underwater": -1, "loses": -1, "losses": -1, "outflow": -1, "risk-off": -1,
    "raises rates": -1, "hikes": -1, "sanctions": -1, "war": -1.5, "guerre": -1.5, "attack": -1, "default": -1.5,
    "fears": -1, "sinks": -1.5, "jumps": 1, "jump": 1, "soaring": 1.5, "inflow": 1, "record inflows": 1.5,
    "risk-on": 1, "rate cuts": 1, "cuts rates": 1, "s'envole": 1.5, "flambe": 1.5, "rechute": -1, "plonge": -1.5,
}
_LEX = [(re.compile(r"(?<![\w'])" + re.escape(w) + r"(?![\w])"), w, v) for w, v in LEXICON.items()]
EVENT_RISK = ["hack", "exploit", "stolen", "drained", "halts withdrawals", "suspends withdrawals", "bankrupt",
              "insolvent", "depeg", "piratage", "faillite", "delist", "outage", "network halted", "chain halt"]


@dataclass
class Headline:
    ts: datetime
    source: str
    title: str
    score: float = 0.0
    assets: list[str] = field(default_factory=list)


@dataclass
class AssetView:
    score: float = 0.0          # -1 (très négatif) .. +1 (très positif)
    risk: str = "normal"        # normal | élevé (événement grave : hack, faillite, retrait suspendu...)
    n: int = 0
    reasons: list[str] = field(default_factory=list)


@dataclass
class NewsBrief:
    at: datetime
    assets: dict[str, AssetView]
    macro: AssetView
    fear_greed: int | None = None
    blackout: str | None = None     # ex. « décision de la Fed à 19:00 UTC »
    summary: str = ""
    source: str = "lexique"

    def view(self, symbol: str) -> AssetView:
        base = symbol.split("/")[0]
        a = self.assets.get(base, AssetView())
        # l'actif hérite d'un tiers du climat macro
        return AssetView(score=max(-1, min(1, a.score + self.macro.score / 3)),
                         risk=a.risk if a.risk != "normal" else self.macro.risk, n=a.n, reasons=a.reasons)


def neutral() -> NewsBrief:
    return NewsBrief(datetime.now(timezone.utc), {}, AssetView(), summary="aucune actu (mode neutre)")


def score_title(title: str) -> float:
    t = f" {title.lower()} "
    s, seen = 0.0, []
    for rx, word, w in sorted(_LEX, key=lambda x: -len(x[1])):
        if rx.search(t) and not any(word in longer for longer in seen):  # « rate cut » ne compte pas en plus de « rate cuts »
            s += w
            seen.append(word)
    if re.search(r"\b(not|no|pas|won't|denies|fails to)\b", t):
        s *= 0.5  # négation : on atténue au lieu d'inverser (prudence)
    return max(-1.0, min(1.0, s / 3))


def tag_assets(title: str) -> list[str]:
    t = " " + re.sub(r"[^\w&$' ]", " ", title.lower()) + " "
    tags = [a for a, words in ASSET_WORDS.items() if any(w in t for w in words)]
    if any(w in t for w in MACRO_WORDS):
        tags.append("MACRO")
    return tags


def parse_rss(xml_text: str, source: str) -> list[Headline]:
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for item in root.iter():
        if not item.tag.endswith("item") and not item.tag.endswith("entry"):
            continue
        title = date = None
        for ch in item:
            tag = ch.tag.split("}")[-1]
            if tag == "title":
                title = (ch.text or "").strip()
            elif tag in ("pubDate", "published", "updated", "date"):
                date = (ch.text or "").strip()
        if not title or not date:
            continue
        try:
            ts = parsedate_to_datetime(date) if not date[:4].isdigit() else datetime.fromisoformat(date.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        out.append(Headline(ts, source, title))
    return out


def load_calendar(path: Path = CALENDAR) -> list[tuple[datetime, str]]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return [(datetime.fromisoformat(r["utc"]).replace(tzinfo=timezone.utc), r["event"])
                for r in csv.DictReader(f) if not r["utc"].startswith("#")]


class NewsAnalyst:
    def __init__(self, p: NewsParams, journal, symbols: list[str], http=requests):
        self.p, self.journal, self.http = p, journal, http
        self.bases = [s.split("/")[0] for s in symbols]
        self.brief = neutral()
        self._last = 0.0
        self._llm_last = 0.0
        self._llm_hash = ""
        self._llm_view: dict | None = None
        self.calendar = load_calendar()

    # ------------------------------------------------------------------ collecte
    def _get(self, url: str, **kw) -> requests.Response | None:
        try:
            r = self.http.get(url, headers=UA, timeout=10, **kw)
            r.raise_for_status()
            return r
        except Exception as e:  # une source en panne ne doit jamais bloquer la salle
            log.debug("actus : %s indisponible (%s)", url, e)
            return None

    def collect(self) -> list[Headline]:
        heads: list[Headline] = []
        for q in YAHOO_QUERIES:
            r = self._get("https://query1.finance.yahoo.com/v1/finance/search",
                          params={"q": q, "newsCount": 15, "quotesCount": 0})
            for n in (r.json().get("news", []) if r else []):
                heads.append(Headline(datetime.fromtimestamp(n["providerPublishTime"], timezone.utc),
                                      n.get("publisher", "Yahoo"), n.get("title", "")))
        for name, url in RSS.items():
            r = self._get(url)
            if r:
                heads += parse_rss(r.text, name)
        seen, out = set(), []
        for h in heads:
            k = h.title.lower()[:90]
            if h.title and k not in seen:
                seen.add(k)
                out.append(h)
        return out

    def fear_greed(self) -> int | None:
        r = self._get("https://api.alternative.me/fng/")
        try:
            return int(r.json()["data"][0]["value"]) if r else None
        except (KeyError, ValueError, IndexError):
            return None

    # ------------------------------------------------------------------ analyse
    def analyse(self, heads: list[Headline], now: datetime, fng: int | None) -> NewsBrief:
        recent = [h for h in heads if now - timedelta(hours=24) <= h.ts <= now + timedelta(minutes=5)]
        views = {b: AssetView() for b in self.bases}
        macro = AssetView()
        acc: dict[str, list[tuple[float, float, Headline]]] = {b: [] for b in [*self.bases, "MACRO"]}
        for h in recent:
            h.score, h.assets = score_title(h.title), tag_assets(h.title)
            w = math.exp(-(now - h.ts).total_seconds() / 3600 / 6)  # demi-vie ~4 h
            for a in h.assets:
                if a in acc:
                    acc[a].append((h.score, w, h))
            if any(k in h.title.lower() for k in EVENT_RISK) and (now - h.ts) < timedelta(hours=6):
                for a in (h.assets if any(x in self.bases for x in h.assets) else ["MACRO"]):
                    v = views.get(a, macro)
                    v.risk = "élevé"
                    v.reasons.append(f"⚠️ {h.source} : {h.title[:110]}")
        for a, items in acc.items():
            v = views.get(a, macro)
            if items:
                tw = sum(w for _, w, _ in items)
                # moyenne pondérée, rétrécie vers 0 quand il y a peu de titres (prudence statistique)
                v.score = round(sum(s * w for s, w, _ in items) / tw * min(1.0, len(items) / 5), 2)
                v.n = len(items)
                top = sorted(items, key=lambda x: -abs(x[0]) * x[1])[:3]
                v.reasons += [f"{'🔺' if s > 0 else '🔻' if s < 0 else '▫️'} {h.source} : {h.title[:110]}"
                              for s, _, h in top if s != 0]
        if fng is not None:  # Fear & Greed : extrêmes = prudence contrarienne légère
            adj = -0.1 if fng >= 85 else 0.05 if fng <= 15 else 0.0
            for v in views.values():
                v.score = round(max(-1, min(1, v.score + adj)), 2)
        brief = NewsBrief(now, views, macro, fng, self.blackout(now))
        if self.p.llm:
            self._llm(brief, recent, now)
        brief.summary = self.summary(brief)
        return brief

    def blackout(self, now: datetime) -> str | None:
        win = timedelta(minutes=self.p.macro_blackout_minutes)
        for t, ev in self.calendar:
            if t - win <= now <= t + win:
                return f"{ev} à {t:%H:%M} UTC"
        return None

    def _llm(self, brief: NewsBrief, heads: list[Headline], now: datetime) -> None:
        """Avis de Claude, fusionné avec le lexique (Claude compte pour 2/3)."""
        titles = sorted(heads, key=lambda h: h.ts, reverse=True)[:60]
        digest = hashlib.sha1("|".join(h.title for h in titles).encode()).hexdigest()
        due = time.time() - self._llm_last >= self.p.llm_minutes * 60 and digest != self._llm_hash
        if due and titles:
            try:
                from .news_llm import ask_claude
                self._llm_view = ask_claude(titles, self.bases, now, self.p.llm_model)
                self._llm_last, self._llm_hash = time.time(), digest
            except Exception as e:
                self.journal.say("actus", f"analyse Claude indisponible ({e.__class__.__name__}), je garde le lexique.",
                                 "warning")
        if not self._llm_view:
            return
        brief.source = "Claude + lexique"
        for a in self._llm_view.get("assets", []):
            v = brief.assets.get(a["asset"]) if a["asset"] != "MACRO" else brief.macro
            if v is None:
                continue
            v.score = round(max(-1, min(1, (2 * a["score"] + v.score) / 3)), 2)
            if a["risk"] == "élevé":
                v.risk = "élevé"
            if a.get("reason"):
                v.reasons.insert(0, f"🤖 {a['reason']}")

    def summary(self, b: NewsBrief) -> str:
        parts = []
        for base in self.bases:
            v = b.view(base + "/X")
            mood = "positif" if v.score > 0.15 else "négatif" if v.score < -0.15 else "neutre"
            parts.append(f"{base} {mood} ({v.score:+.2f}, {v.n} titres{', RISQUE ÉLEVÉ' if v.risk == 'élevé' else ''})")
        txt = "Climat : " + " | ".join(parts) + f" | macro {b.macro.score:+.2f}"
        if b.fear_greed is not None:
            txt += f" | Fear & Greed {b.fear_greed}"
        if b.blackout:
            txt += f" | ⏳ {b.blackout}"
        return txt

    # ------------------------------------------------------------------ boucle
    def refresh(self, now: datetime | None = None, force: bool = False) -> NewsBrief:
        if not self.p.enabled:
            return self.brief
        now = now or datetime.now(timezone.utc)
        if not force and time.time() - self._last < self.p.refresh_minutes * 60:
            self.brief.blackout = self.blackout(now)
            return self.brief
        self._last = time.time()
        old = self.brief
        heads = self.collect()
        self.brief = self.analyse(heads, now, self.fear_greed())
        if not heads:
            self.journal.say("actus", "aucune source d'actualité joignable, je reste neutre.", "warning")
        elif self.brief.summary != old.summary:
            self.journal.say("actus", f"{len(heads)} titres lus ({self.brief.source}). {self.brief.summary}")
            for base in self.bases:
                v = self.brief.assets.get(base)
                if v and v.risk == "élevé" and old.assets.get(base, AssetView()).risk != "élevé":
                    self.journal.say("actus", f"ALERTE {base} : " + "; ".join(v.reasons[:2]), "warning", alert=True)
        return self.brief
