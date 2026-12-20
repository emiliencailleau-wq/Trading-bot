"""Le « fil » de la salle de marché : chaque agent y écrit ce qu'il pense et décide.

Tout est gardé dans SQLite (table events), affiché dans la console / bot.log,
et les messages importants partent sur Telegram.
"""
from __future__ import annotations

import logging

log = logging.getLogger("desk")

AGENTS = {
    "actus": "📰 Analyste actus",
    "stratege": "🧠 Stratège",
    "superviseur": "🛡️ Superviseur",
    "trader": "⚡ Trader",
    "salle": "🏦 Salle",
}


class Journal:
    def __init__(self, store=None, notify=lambda msg: None, quiet: bool = False):
        self.store, self.notify, self.quiet = store, notify, quiet
        self.lines: list[str] = []

    def say(self, agent: str, msg: str, level: str = "info", alert: bool = False) -> None:
        line = f"{AGENTS.get(agent, agent)} : {msg}"
        self.lines.append(line)
        if len(self.lines) > 500:
            del self.lines[:100]
        if not self.quiet:
            getattr(log, "warning" if level == "warning" else "error" if level == "error" else "info")(line)
        if self.store is not None:
            self.store.log(level, line)
        if alert:
            self.notify(line)
