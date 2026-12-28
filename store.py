import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import mongomock
import psycopg
from pymongo import MongoClient

ROOT = Path(__file__).parent
SLOTS = ("09", "11", "14", "16")


class Store:
    """One disposable campaign per database. Only seed a new, empty database."""

    def __init__(self, live=False):
        self.live = live
        self.day = (
            datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
        ).isoformat()
        if live:
            self.db = psycopg.connect(
                os.getenv(
                    "DATABASE_URL", "postgresql://postgres:mock@localhost:55432/repairs"
                )
            )
            self.db.execute("SET TIME ZONE 'Asia/Kolkata'")
            self.client = MongoClient(
                os.getenv("MONGO_URL", "mongodb://localhost:57017"),
                serverSelectionTimeoutMS=4000,
            )
            self.client.admin.command("ping")
        else:
            self.db = sqlite3.connect(":memory:")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.client = mongomock.MongoClient()
        self.logs = self.client.repairs.calls
        for statement in (ROOT / "schema.sql").read_text().split(";"):
            if statement.strip():
                self.sql(statement)
        if not self.sql("SELECT 1 FROM customers LIMIT 1").fetchone():
            self.seed()
        self.db.commit()

    def sql(self, query, *args):
        return self.db.execute(query.replace("?", "%s") if self.live else query, args)

    def seed(self):
        for i, name in enumerate(("Asha", "Dev", "Ira"), 1):
            self.sql("INSERT INTO technicians VALUES (?,?)", i, name)
        for i, name in enumerate(
            [
                "Aman",
                "Bina",
                "Chitra",
                "Deep",
                "Esha",
                "Farah",
                "Gita",
                "Hari",
                "Indu",
                "Jay",
                "Kavi",
                "Leela",
                "Mohan",
                "Nila",
            ],
            1,
        ):
            self.sql("INSERT INTO customers(id,name) VALUES (?,?)", i, name)
            if i <= 10:
                self.sql(
                    "INSERT INTO visits(id,customer,day,status) VALUES (?,?,?,'pending')",
                    i,
                    i,
                    self.day,
                )
                self.sql(
                    "INSERT INTO schedule(visit,day,tech,slot) VALUES (?,?,?,?)",
                    i,
                    self.day,
                    (i - 1) % 3 + 1,
                    "16" if i == 6 else SLOTS[(i - 1) // 3],
                )
            else:
                self.sql(
                    "INSERT INTO waiting_list(customer,priority,slot) VALUES (?,?,?)",
                    i,
                    i - 10,
                    ("09", "11", "14", "16")[i - 11],
                )

    def pending(self):
        return [
            r[0]
            for r in self.sql(
                """SELECT v.id FROM visits v JOIN customers c ON c.id=v.customer
            WHERE day=? AND status='pending' AND NOT do_not_call ORDER BY v.id""",
                self.day,
            )
        ]

    def report(self):
        query = (ROOT / "schedule.sql").read_text()
        if self.live:
            return self.sql(query).fetchall()
        return self.sql(query.replace("CURRENT_DATE + 1", "?"), self.day).fetchall()

    def assign(self, visit, target):
        # The unique index arbitrates races. Roll back a conflicting move safely.
        for tech in range(1, 4):
            self.sql("SAVEPOINT move")
            try:
                self.sql(
                    "UPDATE schedule SET tech=?, slot=?, dispatch=TRUE WHERE visit=?",
                    tech,
                    target,
                    visit,
                )
            except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
                self.sql("ROLLBACK TO SAVEPOINT move")
            else:
                self.sql("RELEASE SAVEPOINT move")
                return True
            self.sql("RELEASE SAVEPOINT move")
        return False

    def release(self, visit):
        tech, slot = self.sql(
            "DELETE FROM schedule WHERE visit=? RETURNING tech,slot", visit
        ).fetchone()
        return self.fill(visit, tech, slot)

    def fill(self, visit, tech, slot):
        row = self.sql(
            """SELECT customer FROM waiting_list JOIN customers ON customers.id=customer
            WHERE slot=? AND assigned IS NULL AND NOT do_not_call ORDER BY priority LIMIT 1""",
            slot,
        ).fetchone()
        if not row:
            return None
        customer = row[0]
        reason = (
            f"First pre-approved standby for {slot}:00 after visit {visit} released it."
        )
        self.sql(
            "INSERT INTO visits VALUES (?,?,?,'standby',?)",
            customer,
            customer,
            self.day,
            reason,
        )
        self.sql(
            "INSERT INTO schedule VALUES (?,?,?,?,TRUE)", customer, self.day, tech, slot
        )
        self.sql(
            "UPDATE waiting_list SET assigned=? WHERE customer=?", customer, customer
        )
        return {"visit": customer, "reason": reason}
