"""Persistance SQLite : état du bot, trades, journal. Survit aux redémarrages du conteneur."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT, entry_time TEXT, entry_price REAL, qty REAL,
                initial_stop REAL, stop REAL, target REAL,
                exit_time TEXT, exit_price REAL, reason TEXT,
                fees REAL DEFAULT 0, pnl REAL, r_multiple REAL,
                entry_order_id TEXT, stop_order_id TEXT
            );
            CREATE TABLE IF NOT EXISTS events (ts TEXT, level TEXT, message TEXT);
            CREATE TABLE IF NOT EXISTS equity (ts TEXT PRIMARY KEY, equity REAL, price REAL);
            """
        )
        self.db.commit()

    # état clé/valeur (JSON)
    def get(self, key: str, default: Any = None) -> Any:
        row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (key, json.dumps(value)))
        self.db.commit()

    # trades
    def open_trade(self) -> dict | None:
        row = self.db.execute("SELECT * FROM trades WHERE exit_time IS NULL ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def insert_trade(self, **kw) -> int:
        cols = ",".join(kw)
        cur = self.db.execute(f"INSERT INTO trades ({cols}) VALUES ({','.join('?' * len(kw))})", tuple(kw.values()))
        self.db.commit()
        return cur.lastrowid

    def update_trade(self, trade_id: int, **kw) -> None:
        sets = ",".join(f"{k}=?" for k in kw)
        self.db.execute(f"UPDATE trades SET {sets} WHERE id=?", (*kw.values(), trade_id))
        self.db.commit()

    def closed_trades(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM trades WHERE exit_time IS NOT NULL ORDER BY id")]

    def realized_pnl(self) -> float:
        return self.db.execute("SELECT COALESCE(SUM(pnl), 0) FROM trades WHERE exit_time IS NOT NULL").fetchone()[0]

    def log(self, level: str, message: str) -> None:
        self.db.execute("INSERT INTO events VALUES (?, ?, ?)", (now(), level, message))
        self.db.commit()

    def record_equity(self, ts: str, equity: float, price: float) -> None:
        self.db.execute("INSERT OR REPLACE INTO equity VALUES (?, ?, ?)", (ts, equity, price))
        self.db.commit()
