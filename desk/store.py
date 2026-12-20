"""Persistance SQLite de la salle de marché (positions, journal, capital). Survit aux redémarrages."""
from __future__ import annotations

from crypto.storage import Store as _Base


class Store(_Base):
    def __init__(self, path: str):
        super().__init__(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS decisions (ts TEXT, symbol TEXT, agent TEXT, action TEXT, detail TEXT)")
        self.db.commit()

    def open_trades(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM trades WHERE exit_time IS NULL ORDER BY id")]

    def open_trade_for(self, symbol: str) -> dict | None:
        row = self.db.execute("SELECT * FROM trades WHERE exit_time IS NULL AND symbol=? ORDER BY id DESC LIMIT 1",
                              (symbol,)).fetchone()
        return dict(row) if row else None

    def trades_since(self, iso: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM trades WHERE entry_time >= ? ORDER BY id", (iso,))]

    def realized_since(self, iso: str) -> float:
        return self.db.execute("SELECT COALESCE(SUM(pnl),0) FROM trades WHERE exit_time >= ?", (iso,)).fetchone()[0]

    def decision(self, ts: str, symbol: str, agent: str, action: str, detail: str) -> None:
        self.db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)", (ts, symbol, agent, action, detail))
        self.db.commit()
