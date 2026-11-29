"""The catalog: a single SQLite file indexing everything in a store.

Tables
------
``graphs``    one row per graph. ``kind = 'base'`` rows own a matrix file
              (``path``, relative to the store root, plus ``sha256``);
              ``kind = 'composite'`` rows (e.g. L = {2, 3}) have no file and list
              the ids of the base graphs whose matrices are summed (``components``).
``metadata``  one row per (graph, extractor): the extractor's version and its
              JSON output. Re-running an extractor with a higher version replaces
              the row, so invariants can be recomputed or added later without
              touching the matrices.
``tasks``     one row per unit of harvesting work (e.g. "elliptic, p = 1009"),
              with status ``done`` / ``failed``. This is the checkpoint: a restarted
              harvest skips tasks that are ``done``.

SQLite runs in WAL mode and every write is one transaction, so killing the
process at any point leaves the catalog consistent. Only the parent harvest
process writes to it.
"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS graphs (
    id TEXT PRIMARY KEY,
    family TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('base', 'composite')),
    dimension INTEGER NOT NULL,
    p INTEGER NOT NULL,
    L TEXT NOT NULL,              -- JSON list of isogeny degrees
    N INTEGER NOT NULL DEFAULT 1,
    level_structure TEXT NOT NULL DEFAULT 'none',
    polarization TEXT NOT NULL DEFAULT 'principal',
    mu TEXT,
    params TEXT NOT NULL,          -- full JSON parameters
    n_vertices INTEGER NOT NULL,
    nnz INTEGER,
    path TEXT,                     -- base: matrix file relative to store root
    sha256 TEXT,
    components TEXT,               -- composite: JSON list of base ids
    created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS graphs_by_params ON graphs (family, dimension, p, N);
CREATE TABLE IF NOT EXISTS metadata (
    graph_id TEXT NOT NULL REFERENCES graphs(id),
    extractor TEXT NOT NULL,
    version INTEGER NOT NULL,
    data TEXT NOT NULL,            -- JSON object
    seconds REAL,
    computed TEXT NOT NULL,
    PRIMARY KEY (graph_id, extractor)
);
CREATE TABLE IF NOT EXISTS tasks (
    key TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    detail TEXT,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS info (key TEXT PRIMARY KEY, value TEXT);
"""

CATALOG_VERSION = 1


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


class Catalog:
    def __init__(self, path: str):
        self.path = path
        self.db = sqlite3.connect(path, timeout=60)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO info VALUES ('catalog_version', ?)",
                        (str(CATALOG_VERSION),))
        self.db.commit()

    def close(self):
        self.db.close()

    # ------------------------------------------------------------- tasks
    def task_status(self, key: str) -> str | None:
        r = self.db.execute("SELECT status FROM tasks WHERE key=?", (key,)).fetchone()
        return r[0] if r else None

    def done_tasks(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT key FROM tasks WHERE status='done'")}

    def set_task(self, key: str, status: str, detail: str | None = None):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?)",
                            (key, status, detail, _now()))

    # ------------------------------------------------------------ graphs
    def record(self, graph_rows: list[dict], meta_rows: list[dict], task_key: str | None = None,
               detail: str | None = None):
        """Insert graphs + metadata (+ mark task done) in ONE transaction."""
        with self.db:
            for g in graph_rows:
                self.db.execute(
                    "INSERT OR REPLACE INTO graphs (id,family,kind,dimension,p,L,N,level_structure,"
                    "polarization,mu,params,n_vertices,nnz,path,sha256,components,created) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (g["id"], g["family"], g["kind"], g["dimension"], g["p"], json.dumps(g["L"]),
                     g.get("N", 1), g.get("level_structure", "none"),
                     g.get("polarization", "principal"), g.get("mu"), json.dumps(g["params"]),
                     g["n"], g.get("nnz"), g.get("path"), g.get("sha256"),
                     json.dumps(g["components"]) if g.get("components") else None, _now()))
            packs = {(g["path"].split("#")[0], g["sha256"]) for g in graph_rows
                     if g.get("path") and "#" in g["path"]}
            for f, sha in packs:  # a pack rewrite changes the checksum of all its graphs
                self.db.execute("UPDATE graphs SET sha256=? WHERE substr(path, 1, ?) = ?",
                                (sha, len(f) + 1, f + "#"))
            for m in meta_rows:
                self.db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?,?,?,?,?)",
                                (m["graph_id"], m["extractor"], m["version"],
                                 json.dumps(m["data"]), m.get("seconds"), _now()))
            if task_key:
                self.db.execute("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?)",
                                (task_key, "done", detail, _now()))

    def graph(self, gid: str) -> dict | None:
        cur = self.db.execute("SELECT * FROM graphs WHERE id=?", (gid,))
        r = cur.fetchone()
        if not r:
            return None
        d = dict(zip([c[0] for c in cur.description], r))
        d["n"] = d.pop("n_vertices")
        for k in ("L", "params", "components"):
            if d.get(k):
                d[k] = json.loads(d[k])
        return d

    def graphs(self, where: str = "1=1", args: tuple = ()) -> list[dict]:
        cur = self.db.execute(f"SELECT id FROM graphs WHERE {where} ORDER BY dimension, N, p, L",
                              args)
        return [self.graph(r[0]) for r in cur.fetchall()]

    def metadata(self, gid: str) -> dict[str, dict]:
        """extractor -> {"version": v, "data": {...}}"""
        return {e: {"version": v, "data": json.loads(d)} for e, v, d in self.db.execute(
            "SELECT extractor, version, data FROM metadata WHERE graph_id=?", (gid,))}

    def stale(self, extractor: str, version: int) -> list[str]:
        """Graph ids missing this extractor at >= version."""
        return [r[0] for r in self.db.execute(
            "SELECT g.id FROM graphs g LEFT JOIN metadata m ON m.graph_id=g.id AND m.extractor=? "
            "WHERE m.version IS NULL OR m.version < ? ORDER BY g.p", (extractor, version))]

    def counts(self) -> dict:
        q = lambda s: self.db.execute(s).fetchone()[0]  # noqa: E731
        return {"graphs": q("SELECT COUNT(*) FROM graphs"),
                "base": q("SELECT COUNT(*) FROM graphs WHERE kind='base'"),
                "metadata_rows": q("SELECT COUNT(*) FROM metadata"),
                "tasks_done": q("SELECT COUNT(*) FROM tasks WHERE status='done'"),
                "tasks_failed": q("SELECT COUNT(*) FROM tasks WHERE status='failed'"),
                "max_p": q("SELECT MAX(p) FROM graphs")}
