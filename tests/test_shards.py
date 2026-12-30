"""Shards: plan, snapshot, merge (the pieces the ARC scripts rely on)."""
import json
import os
import sqlite3
import subprocess
import sys
import time

import numpy as np

from ssig.harvest import Store, harvest, main
from ssig.shards import coverage, merge, plan_shards, snapshot

OPTS = {"ells": [2, 3], "sets": [[2, 3]], "sets_pmax": None}


def _run(root, pmin, pmax, **kw):
    s = Store(str(root))
    harvest(s, "elliptic", {**OPTS, "pmin": pmin, "pmax": pmax}, jobs=2, **kw)
    return s


def _dump(store):
    db = store.catalog.db
    graphs = {r[0]: r[1:] for r in db.execute(
        "SELECT id, kind, p, L, n_vertices, nnz, components FROM graphs")}
    meta = {(r[0], r[1]): (r[2], json.loads(r[3])) for r in db.execute(
        "SELECT graph_id, extractor, version, data FROM metadata")}
    tasks = {r[0]: r[1] for r in db.execute("SELECT key, status FROM tasks")}
    return graphs, meta, tasks


def _same_matrices(a, b):
    for gid in [r[0] for r in a.catalog.db.execute("SELECT id FROM graphs")]:
        A = a.load_graph(a.catalog.graph(gid))
        B = b.load_graph(b.catalog.graph(gid))
        assert (A.A != B.A).nnz == 0 and np.array_equal(A.labels, B.labels), gid


def test_plan_covers_range_and_balances():
    rows = plan_shards(1000, 200000, 8)
    assert rows[0]["pmin"] == 1000 and rows[-1]["pmax"] == 200000
    for r, s in zip(rows, rows[1:]):
        assert s["pmin"] == r["pmax"] + 1
    shares = [r["share"] for r in rows]
    assert abs(sum(shares) - 1) < 1e-9 and max(shares) < 0.2  # ideal is 0.125
    # later shards are narrower in p because big primes cost more
    assert rows[-1]["pmax"] - rows[-1]["pmin"] < rows[0]["pmax"] - rows[0]["pmin"]
    assert len(plan_shards(2, 20, 50)) == len([2, 3, 5, 7, 11, 13, 17, 19])


def test_shards_merge_equals_single_run(tmp_path):
    ref = _run(tmp_path / "ref", 2, 400)
    a = _run(tmp_path / "a", 2, 200)
    b = _run(tmp_path / "b", 201, 400)
    dest = Store(str(tmp_path / "dest"))
    snapshot(b.root, str(tmp_path / "b.tar"))
    s1 = merge(dest, a.root)
    s2 = merge(dest, str(tmp_path / "b.tar"))
    assert s1["graphs_added"] + s2["graphs_added"] == len(_dump(ref)[0])
    g_ref, m_ref, t_ref = _dump(ref)
    g, m, t = _dump(dest)
    assert g == g_ref and t == t_ref
    assert {k: v[0] for k, v in m.items()} == {k: v[0] for k, v in m_ref.items()}
    assert m[("d1.N1.p401.L2", "spectral")] == m_ref[("d1.N1.p401.L2", "spectral")] if \
        ("d1.N1.p401.L2", "spectral") in m_ref else True
    _same_matrices(ref, dest)
    assert coverage(dest)["ranges"] == [[2, 397]]
    # merging again changes nothing
    again = merge(dest, a.root)
    assert again["graphs_added"] == 0 and again["graphs_skipped"] > 0
    assert _dump(dest)[0] == g_ref
    # the harvester sees the merged store as complete
    assert harvest(dest, "elliptic", {**OPTS, "pmin": 2, "pmax": 400}, jobs=1) == 0


def test_merge_into_overlapping_store_adds_missing_degrees(tmp_path):
    """Destination has L={2} for some p; the shard has {2},{3},{2,3}: packs are merged."""
    dest = Store(str(tmp_path / "dest"))
    harvest(dest, "elliptic", {"ells": [2], "sets": [], "pmin": 2, "pmax": 150}, jobs=1)
    src = _run(tmp_path / "src", 100, 300)
    st = merge(dest, src.root)
    assert st["packs_merged"] > 0 and st["packs_copied"] > 0
    ref = _run(tmp_path / "ref", 100, 300)
    for gid in _dump(ref)[0]:
        row = dest.catalog.graph(gid)
        assert row is not None
        G = dest.load_graph(row)
        H = ref.load_graph(ref.catalog.graph(gid))
        assert (G.A != H.A).nnz == 0
    # checksums in the catalog match the (rewritten) pack files
    import hashlib
    for gid, path, sha in dest.catalog.db.execute(
            "SELECT id, path, sha256 FROM graphs WHERE kind='base'"):
        f = os.path.join(dest.root, path.split("#")[0])
        assert hashlib.sha256(open(f, "rb").read()).hexdigest() == sha, gid


def test_merge_takes_newer_metadata_and_done_over_failed(tmp_path):
    a = _run(tmp_path / "a", 2, 60)
    b = _run(tmp_path / "b", 2, 60)
    with b.catalog.db as db:
        db.execute("UPDATE metadata SET version = version + 1, data='{\"x\": 1}' "
                   "WHERE extractor='basic' AND graph_id='d1.N1.p53.L2'")
    with a.catalog.db as db:
        db.execute("UPDATE tasks SET status='failed' WHERE key='elliptic:p=59'")
        db.execute("UPDATE metadata SET version = version + 5 "
                   "WHERE extractor='girth' AND graph_id='d1.N1.p53.L3'")
    merge(a, b.root)
    md = a.catalog.metadata("d1.N1.p53.L2")["basic"]
    assert md["data"] == {"x": 1}
    girth_b = b.catalog.metadata("d1.N1.p53.L3")["girth"]["version"]
    assert a.catalog.metadata("d1.N1.p53.L3")["girth"]["version"] == girth_b + 5  # kept newer
    assert a.catalog.task_status("elliptic:p=59") == "done"


def test_snapshot_while_running_is_consistent(tmp_path):
    root = str(tmp_path / "live")
    proc = subprocess.Popen([sys.executable, "-m", "ssig.harvest", "run", "--store", root, "--yes",
                             "--pmin", "2", "--pmax", "3000", "--ells", "2,3", "--sets", "2,3",
                             "--jobs", "2", "--max-store-gb", "0", "--min-free-gb", "0"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    snaps = []
    try:
        while not os.path.exists(os.path.join(root, "catalog.sqlite")):
            time.sleep(0.1)
        for k in range(3):
            time.sleep(1)
            snaps.append(str(tmp_path / f"s{k}.tar"))
            snapshot(root, snaps[-1])
    finally:
        proc.terminate()
        proc.wait()
    sizes = []
    for k, tar in enumerate(snaps):
        d = Store(str(tmp_path / f"d{k}"))
        merge(d, tar)
        for r in d.catalog.db.execute("SELECT id FROM graphs").fetchall():
            d.load_graph(d.catalog.graph(r[0]))  # every referenced pack/graph is present
        assert d.catalog.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        sizes.append(d.catalog.counts()["graphs"])
    assert sizes[-1] > 0 and sizes == sorted(sizes)


def test_last_run_records_completion(tmp_path):
    s = _run(tmp_path / "x", 2, 100, max_tasks=3)
    lr = json.loads(s.catalog.db.execute("SELECT value FROM info WHERE key='last_run'").fetchone()[0])
    assert lr["complete"] is False and lr["completed"] == 3
    harvest(s, "elliptic", {**OPTS, "pmin": 2, "pmax": 100}, jobs=2)
    lr = json.loads(s.catalog.db.execute("SELECT value FROM info WHERE key='last_run'").fetchone()[0])
    assert lr["complete"] is True


def test_cli_plan_snapshot_merge(tmp_path, capsys):
    a, b, d = (str(tmp_path / x) for x in "abd")
    main(["run", "--store", a, "--yes", "--pmin", "2", "--pmax", "80", "--ells", "2", "--sets", "",
          "--jobs", "1", "--max-store-gb", "0", "--min-free-gb", "0"])
    main(["run", "--store", b, "--yes", "--pmin", "81", "--pmax", "160", "--ells", "2", "--sets", "",
          "--jobs", "1", "--max-store-gb", "0", "--min-free-gb", "0"])
    main(["snapshot", "--store", b, "--to", str(tmp_path / "b.tar")])
    capsys.readouterr()
    main(["plan", "--store", str(tmp_path / "none"), "--pmin", "2", "--pmax", "1000", "--shards", "3"])
    out = capsys.readouterr().out.strip().splitlines()
    assert out[0].startswith("#") and len(out) == 4
    main(["merge", "--store", d, "--yes", a, str(tmp_path / "b.tar")])
    main(["status", "--store", d, "--coverage"])
    out = capsys.readouterr().out
    status = json.loads(out[out.rindex('{\n  "store"'):])
    assert status["coverage"]["ranges"] == [[3, 157]]  # no 2-isogeny graph at p = 2
