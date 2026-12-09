import json
from pathlib import Path
import sqlite3
from threading import RLock

from .s3_wire import epoch
from .storage import DatabaseLease


def dump(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lease = DatabaseLease(path.resolve())
        self.lock = RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS samples(
            cursor INTEGER PRIMARY KEY, node TEXT, session TEXT, seq INTEGER,
            ts REAL, payload TEXT, UNIQUE(node, session, seq));
        CREATE INDEX IF NOT EXISTS samples_by_node_time ON samples(node, ts);
        CREATE TABLE IF NOT EXISTS states(topic TEXT PRIMARY KEY, payload TEXT);
        CREATE TABLE IF NOT EXISTS events(
            cursor INTEGER PRIMARY KEY, type TEXT, key TEXT, ts REAL, payload TEXT,
            UNIQUE(type, key));
        CREATE TABLE IF NOT EXISTS outbox(
            cursor INTEGER PRIMARY KEY, topic TEXT, payload TEXT, retain INTEGER);
        CREATE TABLE IF NOT EXISTS reports(key TEXT PRIMARY KEY, payload TEXT);
        """)

    def close(self):
        with self.lock:
            self.db.close()
            self.lease.close()

    def put_sample(self, sample, topic=None):
        payload = sample.model_dump_json()
        with self.lock, self.db:
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO samples(node, session, seq, ts, payload) VALUES(?,?,?,?,?)",
                (sample.nodo, sample.sesion, sample.seq, epoch(sample.ts), payload),
            )
            if cursor.rowcount and topic:
                self.db.execute("INSERT INTO outbox(topic,payload,retain) VALUES(?,?,0)", (topic, payload))

    def samples(self, node=None, since=0, limit=300):
        with self.lock:
            rows = self.db.execute(
                """SELECT payload FROM samples WHERE ts>=? AND (? IS NULL OR node=?)
                ORDER BY ts DESC, cursor DESC LIMIT ?""", (since, node, node, limit)
            ).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    def samples_after(self, cursor, limit=2000):
        with self.lock:
            rows = self.db.execute(
                "SELECT cursor,payload FROM samples WHERE cursor>? ORDER BY cursor LIMIT ?", (cursor, limit)
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    def state(self, topic):
        with self.lock:
            row = self.db.execute("SELECT payload FROM states WHERE topic=?", (topic,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_state(self, topic, value):
        with self.lock, self.db:
            self.db.execute("REPLACE INTO states VALUES(?,?)", (topic, dump(value)))

    def event(self, kind, key, now, value):
        with self.lock, self.db:
            result = self.db.execute("INSERT OR IGNORE INTO events(type,key,ts,payload) VALUES(?,?,?,?)",
                                     (kind, key, now, dump(value)))
            return result.lastrowid if result.rowcount else None

    def event_by_id(self, kind, key):
        with self.lock:
            row = self.db.execute("SELECT payload FROM events WHERE type=? AND key=?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else None

    def reserve_command(self, command, now, manual_until):
        payload = command.model_dump_json()
        manual = command.origen == "manual"
        with self.lock, self.db:
            self.db.executemany("INSERT INTO events(type,key,ts,payload) VALUES(?,?,?,?)",
                                [(kind, command.id, now, payload)
                                 for kind in ("reserva", "manual" if manual else "frecuencia")])
            if manual:
                self.db.execute("REPLACE INTO states VALUES(?,?)", ("manual_hasta", dump(manual_until)))

    def events(self, kind, since=0, limit=100):
        with self.lock:
            rows = self.db.execute(
                "SELECT ts,payload FROM events WHERE type=? AND ts>=? ORDER BY cursor DESC LIMIT ?",
                (kind, since, limit),
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    def pending(self):
        with self.lock:
            return self.db.execute("SELECT * FROM outbox ORDER BY cursor LIMIT 1").fetchone()

    def uploaded(self, cursor):
        with self.lock, self.db:
            self.db.execute("DELETE FROM outbox WHERE cursor=?", (cursor,))

    def report(self, key, value):
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO reports VALUES(?,?)", (key, dump(value)))

    def reports(self):
        with self.lock:
            return [(row[0], json.loads(row[1])) for row in self.db.execute(
                "SELECT key,payload FROM reports ORDER BY rowid LIMIT 20"
            ).fetchall()]

    def report_synced(self, key):
        with self.lock, self.db:
            self.db.execute("DELETE FROM reports WHERE key=?", (key,))
