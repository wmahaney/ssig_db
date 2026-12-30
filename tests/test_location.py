"""Store location: config/env resolution, mount and existence checks, init, move."""
import json
import os

import pytest

from ssig import location
from ssig.harvest import Store, harvest, main
from ssig.location import StoreError, check_store, init_store, move_store, resolve_store


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", tempfile.tempdir)
    for v in ("TMPDIR", "SQLITE_TMPDIR"):
        if v in os.environ:
            monkeypatch.setenv(v, os.environ[v])
        else:
            monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.delenv("SSIG_STORE", raising=False)


def test_resolution_order(tmp_path, monkeypatch):
    assert resolve_store(None)[1] == "default"
    location.save_config(store=str(tmp_path / "fromcfg"))
    assert resolve_store(None) == (str(tmp_path / "fromcfg"), location.config_path())
    monkeypatch.setenv("SSIG_STORE", str(tmp_path / "fromenv"))
    assert resolve_store(None)[0] == str(tmp_path / "fromenv")
    assert resolve_store(str(tmp_path / "cli"))[0] == str(tmp_path / "cli")


def test_missing_store_asks_before_creating(tmp_path, capsys):
    target = str(tmp_path / "drive" / "ssig_store")
    with pytest.raises(StoreError, match="no store"):
        check_store(target, ask=False)  # read-only commands never create
    with pytest.raises(StoreError, match="nothing done"):
        check_store(target)  # no terminal and no --yes: the answer is no
    assert not os.path.exists(target)
    assert "WARNING: there is no store" in capsys.readouterr().out
    check_store(target, assume_yes=True)
    assert os.path.exists(os.path.join(target, "STORE.json"))
    (tmp_path / "junk").mkdir()
    (tmp_path / "junk" / "a.txt").write_text("x")
    with pytest.raises(StoreError, match="not an ssig store"):
        check_store(str(tmp_path / "junk"), assume_yes=True)


def test_system_disk_warning(tmp_path, capsys, monkeypatch):
    root = str(tmp_path / "s")
    init_store(root, set_default=False)
    monkeypatch.setattr(location, "system_mounts", lambda: {location.mount_point(root)})
    with pytest.raises(StoreError, match="nothing done"):
        check_store(root)
    assert "not on a separate drive" in capsys.readouterr().out
    check_store(root, assume_yes=True)
    check_store(root, ask=False)  # status/export do not ask
    monkeypatch.setattr("builtins.input", lambda _: "y")
    monkeypatch.setattr("sys.stdin", type("T", (), {"isatty": lambda self: True})())
    check_store(root)  # interactive yes
    monkeypatch.setattr("builtins.input", lambda _: "n")
    with pytest.raises(StoreError):
        check_store(root)


def test_separate_drive_does_not_ask(tmp_path, monkeypatch):
    root = str(tmp_path / "s")
    init_store(root, set_default=False)
    monkeypatch.setattr(location, "system_mounts", lambda: {"/definitely-not-this"})
    check_store(root)  # no question, no error


def test_run_without_yes_does_not_create_store(tmp_path):
    target = tmp_path / "mnt" / "drive" / "ssig_store"
    with pytest.raises(SystemExit):
        main(["run", "--store", str(target), "--pmax", "20", "--jobs", "1"])
    assert not target.exists()


def test_mount_change_asks(tmp_path, monkeypatch):
    root = str(tmp_path / "s")
    init_store(root, set_default=False)
    info = json.load(open(os.path.join(root, "STORE.json")))
    info["mount_point"] = "/media/some-drive"
    json.dump(info, open(os.path.join(root, "STORE.json"), "w"))
    with pytest.raises(StoreError, match="nothing done"):
        check_store(root)
    check_store(root, assume_yes=True)
    assert json.load(open(os.path.join(root, "STORE.json")))["mount_point"] != "/media/some-drive"


def test_init_sets_default_and_refuses_nonempty(tmp_path):
    root = str(tmp_path / "s")
    info = init_store(root)
    assert resolve_store(None)[0] == root and info["mount_point"]
    check_store(root, assume_yes=True)
    junk = tmp_path / "junk"
    junk.mkdir()
    (junk / "file.txt").write_text("x")
    with pytest.raises(StoreError, match="not empty"):
        init_store(str(junk))


def test_move_store(tmp_path):
    src = str(tmp_path / "home_store")
    init_store(src)
    store = Store(src)
    harvest(store, "elliptic", {"ells": [2, 3], "sets": [[2, 3]], "pmin": 2, "pmax": 150,
                                "sets_pmax": None}, jobs=2)
    n = store.catalog.counts()["graphs"]
    store.catalog.close()
    dst = str(tmp_path / "drive" / "ssig_store")
    out = move_store(src, dst, delete_source=False, log=lambda *_: None)
    assert out["files"] > 0 and os.path.exists(src)
    assert resolve_store(None)[0] == dst
    check_store(dst, assume_yes=True)
    moved = Store(dst)
    assert moved.catalog.counts()["graphs"] == n
    row = moved.catalog.graph("d1.N1.p149.L2-3")
    assert moved.load_graph(row).degree == 7
    with pytest.raises(StoreError, match="already exists"):
        move_store(src, dst, log=lambda *_: None)
    # resumes on the new location
    assert harvest(moved, "elliptic", {"ells": [2, 3], "sets": [], "pmin": 2, "pmax": 200,
                                       "sets_pmax": None}, jobs=2) == 11


def test_cli_end_to_end(tmp_path, capsys):
    root = str(tmp_path / "drive" / "store")
    with pytest.raises(SystemExit):  # system disk, no terminal, no --yes
        main(["init", "--store", root])
    main(["init", "--store", root, "--yes"])
    main(["run", "--pmax", "60", "--jobs", "1", "--ells", "2", "--sets", "", "--yes"])  # default store
    main(["status"])
    out = capsys.readouterr().out
    assert '"max_p": 59' in out
    assert os.path.isdir(os.path.join(root, "tmp")) and os.path.exists(os.path.join(root, "logs", "harvest.log"))


# ------------------------------------------------------------ work directory
loc = location
def test_work_dir_resolution_and_use(tmp_path, monkeypatch, capsys):
    from ssig.harvest import main
    from ssig.location import resolve_work
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.delenv("SSIG_WORK", raising=False)
    assert resolve_work(None) == (None, "store")
    store, flash = str(tmp_path / "store"), str(tmp_path / "flash")
    os.makedirs(flash)
    # pretend the flash drive is a separate mount
    monkeypatch.setattr(loc, "system_mounts", lambda: {"/nonexistent-system"})
    main(["workdir", "--store", store, flash])
    assert resolve_work(None)[0] == flash
    monkeypatch.setenv("SSIG_WORK", str(tmp_path / "env"))
    assert resolve_work(None)[1] == "$SSIG_WORK"
    assert resolve_work(flash) == (flash, "--work-dir")
    monkeypatch.delenv("SSIG_WORK")
    import tempfile
    old = tempfile.tempdir
    try:
        main(["run", "--store", store, "--yes", "--pmax", "40", "--ells", "2", "--sets", "",
              "--jobs", "1", "--max-store-gb", "0", "--min-free-gb", "0"])
        assert tempfile.gettempdir() == os.path.join(flash, "ssig_work")
        assert os.environ["SQLITE_TMPDIR"] == os.path.join(flash, "ssig_work")
        capsys.readouterr()
        main(["where", "--store", store])
        assert json.loads(capsys.readouterr().out)["work_dir"] == flash
        main(["workdir", "--store", store, "--clear"])
        assert resolve_work(None) == (None, "store")
    finally:
        tempfile.tempdir = old


def test_work_dir_on_system_disk_asks(tmp_path, monkeypatch, capsys):
    """An unmounted flash drive resolves to the system disk: warn and ask, --yes proceeds."""
    store = str(tmp_path / "store")
    os.makedirs(store)
    work = str(tmp_path / "media" / "FLASH")
    monkeypatch.setattr(loc, "mount_point",
                        lambda p: "/sys-disk" if "media" in p else "/store-disk")
    monkeypatch.setattr(loc, "system_mounts", lambda: {"/sys-disk"})
    monkeypatch.setattr(loc.shutil, "disk_usage", lambda p: type("U", (), {"free": 9e9})())
    with pytest.raises(SystemExit):
        loc.check_work(work, "--work-dir", store, assume_yes=False)  # no terminal -> no
    out = capsys.readouterr().out
    assert "WARNING" in out and "flash drive mounted" in out and not os.path.exists(work)
    assert loc.check_work(work, "--work-dir", store, assume_yes=True) == os.path.join(work, "ssig_work")
    # read-only commands never ask: they fall back to the store's tmp
    assert loc.check_work(work + "2", "x", store, ask=False) == os.path.join(store, "tmp")


def test_multiprocessing_temp_dir_stays_off_work_dir(tmp_path):
    """The work dir may be a FAT/exFAT drive, which cannot hold the worker-launch socket."""
    import subprocess
    import sys
    store, flash = str(tmp_path / "store"), str(tmp_path / "flash")
    os.makedirs(flash)
    code = ("import sys, multiprocessing as mp, multiprocessing.util as u\n"
            "from ssig.harvest import main\n"
            "if __name__ == '__main__':\n"
            "    mp.set_start_method('forkserver')\n"
            "    main(['run', '--store', sys.argv[1], '--work-dir', sys.argv[2], '--yes', '--pmax', '40',\n"
            "          '--ells', '2', '--sets', '', '--jobs', '2', '--max-store-gb', '0', '--min-free-gb', '0'])\n"
            "    assert not u.get_temp_dir().startswith(sys.argv[2])\n")
    script = tmp_path / "run.py"
    script.write_text(code)
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {**os.environ, "PYTHONPATH": repo, "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    env.pop("TMPDIR", None)
    subprocess.run([sys.executable, str(script), store, flash], check=True, env=env, cwd=repo, timeout=120)
    assert Store(store).catalog.counts()["tasks_failed"] == 0
