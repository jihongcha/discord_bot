"""Local, opt-in birthday data and per-day announcement ledger."""
from contextlib import closing
from datetime import date
import os
from pathlib import Path
import re
import sqlite3


def parse_birthday(value: str) -> str:
    # A leap year validates February 29 without collecting a birth year.
    match = re.fullmatch(r"([0-9]{2})/([0-9]{2})", value.strip())
    if not match:
        raise ValueError("Use MM/DD.")
    month, day = map(int, match.groups())
    date(2000, month, day)
    return f"{month:02d}/{day:02d}"


class BirthdayStore:
    def __init__(self, directory: Path):
        self.path = directory / "community.sqlite3"

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Create the file with private permissions before SQLite opens it.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        if os.name == "posix":
            os.chmod(self.path, 0o600)
        con = sqlite3.connect(self.path, timeout=5)
        con.execute("PRAGMA secure_delete = ON")
        return con

    def initialize(self):
        with closing(self._connect()) as con, con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS birthdays (
                    guild_id TEXT NOT NULL, user_id TEXT NOT NULL, month_day TEXT NOT NULL,
                    PRIMARY KEY (guild_id, user_id)
                );
                CREATE TABLE IF NOT EXISTS daily_attempts (
                    guild_id TEXT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL,
                    PRIMARY KEY (guild_id, kind, day)
                );
            """)

    def save(self, guild_id: int, user_id: int, month_day: str):
        valid = parse_birthday(month_day)
        with closing(self._connect()) as con, con:
            con.execute("INSERT INTO birthdays VALUES (?, ?, ?) ON CONFLICT(guild_id,user_id) "
                        "DO UPDATE SET month_day=excluded.month_day", (str(guild_id), str(user_id), valid))

    def get(self, guild_id: int, user_id: int) -> str | None:
        with closing(self._connect()) as con:
            row = con.execute("SELECT month_day FROM birthdays WHERE guild_id=? AND user_id=?",
                              (str(guild_id), str(user_id))).fetchone()
            return row[0] if row else None

    def delete(self, guild_id: int, user_id: int) -> bool:
        with closing(self._connect()) as con, con:
            cur = con.execute("DELETE FROM birthdays WHERE guild_id=? AND user_id=?",
                              (str(guild_id), str(user_id)))
            return cur.rowcount > 0

    def due(self, guild_id: int, day: date) -> list[int]:
        with closing(self._connect()) as con:
            rows = con.execute("SELECT user_id FROM birthdays WHERE guild_id=? AND month_day=? ORDER BY user_id",
                               (str(guild_id), day.strftime("%m/%d"))).fetchall()
            return [int(row[0]) for row in rows]

    def claim_daily(self, guild_id: int, kind: str, day: date) -> bool:
        # Claim before attempting posting: no duplicate after reconnect/restart.
        # A crash or failed network request can skip that day's announcement.
        with closing(self._connect()) as con, con:
            con.execute("DELETE FROM daily_attempts WHERE day < date(?, '-31 days')", (day.isoformat(),))
            cur = con.execute("INSERT OR IGNORE INTO daily_attempts VALUES (?, ?, ?)",
                              (str(guild_id), kind, day.isoformat()))
            return cur.rowcount == 1
