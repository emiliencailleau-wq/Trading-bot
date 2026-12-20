"""Alertes et commandes Telegram (python-telegram-bot).

Commandes acceptées uniquement depuis TELEGRAM_CHAT_ID :
/status  /pause  /resume  /trades  /aide
Sans token configuré, les messages vont seulement dans le journal.
"""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("bot")


class Telegram:
    def __init__(self, token: str, chat_id: str, prefix: str = ""):
        self.enabled = bool(token and chat_id)
        self.chat_id, self.prefix, self.offset = str(chat_id), prefix, None
        if self.enabled:
            from telegram import Bot

            self.loop = asyncio.new_event_loop()
            self.bot = Bot(token)
            self.loop.run_until_complete(self.bot.initialize())

    def send(self, text: str) -> None:
        if not self.enabled:
            return
        try:
            self.loop.run_until_complete(self.bot.send_message(self.chat_id, f"{self.prefix}{text}"[:4000]))
        except Exception as e:  # une alerte ratée ne doit jamais arrêter le bot
            log.warning("Telegram : envoi impossible (%s)", e)

    def commands(self) -> list[str]:
        """Nouvelles commandes reçues depuis le dernier appel (non bloquant)."""
        if not self.enabled:
            return []
        try:
            updates = self.loop.run_until_complete(
                self.bot.get_updates(offset=self.offset, timeout=0, allowed_updates=["message"]))
        except Exception as e:
            log.warning("Telegram : lecture des commandes impossible (%s)", e)
            return []
        out = []
        for u in updates:
            self.offset = u.update_id + 1
            m = u.message
            if m and m.text and str(m.chat.id) == self.chat_id:
                out.append(m.text.strip().split()[0].split("@")[0].lower())
        return out
