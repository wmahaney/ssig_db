"""Where the store lives, and safety checks for stores on external drives.

Resolution order for the store directory:

1. ``--store PATH`` on the command line;
2. the ``SSIG_STORE`` environment variable;
3. ``store`` in the user config file (``python -m ssig.harvest init`` / ``move``
   write it): ``~/.config/ssig/config.json`` (Linux/macOS, or
   ``$XDG_CONFIG_HOME/ssig``), ``%APPDATA%\\ssig\\config.json`` (Windows);
4. ``~/ssig_store``.

Commands that write (``run``, ``compact``, ``extract``, ``move``) warn and ask
y/n before writing when (a) there is no store at the path yet, (b) the store is
on the system/home disk rather than a separate drive, or (c) the store was
created on another mount point than the one the path is on now (typically: the
external drive is not mounted). ``--yes`` answers yes for unattended runs; with
no terminal and no ``--yes`` the answer is no. ``STORE.json`` records the mount
point the store was created on.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid

DEFAULT_STORE = "~/ssig_store"


class StoreError(SystemExit):
    pass


def config_path() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    else:
        base = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(base, "ssig", "config.json")


def load_config() -> dict:
    try:
        with open(config_path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(**kv) -> str:
    cfg = load_config()
    cfg.update(kv)
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, path)
    return path


def resolve_store(cli_value: str | None) -> tuple[str, str]:
    """Return (absolute path, where it came from)."""
    for value, src in ((cli_value, "--store"), (os.environ.get("SSIG_STORE"), "$SSIG_STORE"),
                       (load_config().get("store"), config_path())):
        if value:
            return _abs(value), src
    return _abs(DEFAULT_STORE), "default"


def _abs(p: str) -> str:
    return os.path.abspath(os.path.expanduser(p))


def mount_point(path: str) -> str:
    """The mount point containing path (walking up to an existing ancestor)."""
    p = os.path.realpath(path)
    while not os.path.exists(p):
        p = os.path.dirname(p)
    while not os.path.ismount(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def system_mounts() -> set[str]:
    """Mount points of the operating-system disk and of the home directory."""
    roots = {mount_point(os.path.abspath(os.sep)), mount_point(os.path.expanduser("~"))}
    return roots


def confirm(question: str, assume_yes: bool = False) -> bool:
    """Ask a y/n question on the terminal. --yes answers yes; with no terminal
    (cron, nohup without --yes) the answer is no, so nothing unexpected happens."""
    if assume_yes:
        print(f"{question} [y/N] y (--yes)")
        return True
    if not sys.stdin or not sys.stdin.isatty():
        print(f"{question} [y/N] n (no terminal; pass --yes to proceed unattended)")
        return False
    try:
        ans = input(f"{question} [y/N] ").strip().lower()
    except EOFError:
        return False
    return ans in ("y", "yes")


def check_store(root: str, source: str = "", allow_mount_change: bool = False,
                assume_yes: bool = False, ask: bool = True) -> dict:
    """Make sure root is a usable store, asking the user where something looks wrong.

    * root missing (or an empty directory): warn, offer to create a store there;
    * the store is not on a separate drive (it is on the system/home disk): warn
      with the free space and ask whether to continue;
    * the store was created on another mount point (e.g. a drive that is now
      unmounted, so the path resolves to the internal disk): warn and ask.
    Answering no exits without writing anything. ``ask=False`` (read-only
    commands) skips the questions but still requires an existing store.
    """
    def refuse(msg):
        raise StoreError(msg)

    mnt = mount_point(root)
    on_system = mnt in system_mounts()
    where = f"on the system disk ({mnt})" if on_system else f"on the drive mounted at {mnt}"
    info_path = os.path.join(root, "STORE.json")
    exists = os.path.isdir(root)
    if not exists or (not os.path.exists(info_path) and not os.listdir(root)):
        if not ask:
            refuse(f"no store at {root} (from {source or 'default'}).")
        print(f"WARNING: there is no store at {root} (from {source or 'default'}), {where}.")
        if on_system:
            print("  If you meant a store on an external drive, the drive may not be mounted.")
        if not confirm(f"Create a new store at {root}?", assume_yes):
            refuse("nothing done.")
        init_store(root, set_default=False)
        return json.load(open(info_path))
    if not os.path.exists(info_path):
        refuse(f"{root} is not empty and is not an ssig store (no STORE.json); choose another directory.")
    with open(info_path) as f:
        info = json.load(f)
    rec = info.get("mount_point")
    if ask and rec and rec != mnt and not allow_mount_change:
        print(f"WARNING: the store {root} was created on the filesystem mounted at {rec}, "
              f"but that path is now {where}. Is the drive mounted?")
        if not confirm("Use it at its current location anyway?", assume_yes):
            refuse("nothing done.")
        info["mount_point"] = mnt
        _write_info(root, info)
    elif ask and on_system:
        free = shutil.disk_usage(root).free
        print(f"WARNING: the store {root} is {where}, not on a separate drive; "
              f"{free / 1e9:.1f} GB free there.")
        if not confirm("Write to it anyway?", assume_yes):
            refuse("nothing done. Move it with: python -m ssig.harvest move --to <drive>/ssig_store")
    try:
        fd, tmp = tempfile.mkstemp(dir=root, prefix=".write-test-")
        os.close(fd)
        os.remove(tmp)
    except OSError as e:
        refuse(f"store {root} is not writable: {e}")
    return info


def init_store(root: str, set_default: bool = True) -> dict:
    from .harvest import STORE_FORMAT
    root = _abs(root)
    info_path = os.path.join(root, "STORE.json")
    if os.path.exists(info_path):
        with open(info_path) as f:
            info = json.load(f)
    else:
        if os.path.isdir(root) and os.listdir(root):
            raise StoreError(f"{root} is not empty and is not a store; choose an empty or new directory")
        os.makedirs(root, exist_ok=True)
        info = {"store_format": STORE_FORMAT, "layout": "see docs/STORE.md",
                "store_id": uuid.uuid4().hex,
                "created": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()}
    info["mount_point"] = mount_point(root)
    _write_info(root, info)
    if set_default:
        save_config(store=root)
    return info


def _write_info(root, info):
    from .sparse import atomic_write_text
    atomic_write_text(os.path.join(root, "STORE.json"), json.dumps(info, indent=2))


def tree_stats(root: str) -> tuple[int, int]:
    files = size = 0
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.startswith(".write-test-") or f == "harvest.lock":
                continue
            files += 1
            size += os.path.getsize(os.path.join(d, f))
    return files, size


def move_store(src: str, dst: str, delete_source: bool = False, set_default: bool = True,
               log=print) -> dict:
    """Copy a store to dst (e.g. on an external drive), verify, and make it the default.

    The copy goes to ``dst.partial`` first and is renamed only after verification,
    so an interrupted move leaves the source untouched and no half store at dst.
    """
    src, dst = _abs(src), _abs(dst)
    if os.path.exists(dst):
        raise StoreError(f"destination {dst} already exists")
    db = sqlite3.connect(os.path.join(src, "catalog.sqlite"))
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    files, size = tree_stats(src)
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    free = shutil.disk_usage(parent).free
    if free < size * 1.05 + 50e6:
        raise StoreError(f"not enough space at {parent}: need {size / 1e9:.2f} GB, free {free / 1e9:.2f} GB")
    partial = dst + ".partial"
    if os.path.exists(partial):
        shutil.rmtree(partial)
    log(f"copying {files} files ({size / 1e9:.2f} GB) to {dst} ...")
    shutil.copytree(src, partial, ignore=shutil.ignore_patterns("harvest.lock", ".write-test-*",
                                                                ".*.tmp-*"))
    f2, s2 = tree_stats(partial)
    if (f2, s2) != (files, size):
        raise StoreError(f"verification failed: {f2} files / {s2} bytes copied, expected "
                         f"{files} / {size}; source kept, partial copy at {partial}")
    db = sqlite3.connect(os.path.join(partial, "catalog.sqlite"))
    ok = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    if ok != "ok":
        raise StoreError(f"catalog integrity check failed on the copy: {ok}")
    os.replace(partial, dst)
    with open(os.path.join(dst, "STORE.json")) as f:
        info = json.load(f)
    info["mount_point"] = mount_point(dst)
    info.setdefault("store_id", uuid.uuid4().hex)
    _write_info(dst, info)
    if set_default:
        save_config(store=dst)
    if delete_source:
        shutil.rmtree(src)
    log(f"moved: {dst} verified ({files} files, {size / 1e9:.2f} GB)"
        + ("; source deleted" if delete_source else f"; source kept at {src}"))
    return {"files": files, "bytes": size, "dst": dst, "source_deleted": delete_source}


# ------------------------------------------------------------ work directory
WORK_SUBDIR = "ssig_work"


def resolve_work(cli_value: str | None) -> tuple[str | None, str]:
    """Directory for intermediate files, or (None, 'store') to keep them in <store>/tmp.

    Order: ``--work-dir``, ``$SSIG_WORK``, ``work_dir`` in the config file
    (``python -m ssig.harvest workdir PATH`` saves it).
    """
    for value, src in ((cli_value, "--work-dir"), (os.environ.get("SSIG_WORK"), "$SSIG_WORK"),
                       (load_config().get("work_dir"), config_path())):
        if value:
            return _abs(value), src
    return None, "store"


def check_work(path: str, source: str, store_root: str, assume_yes: bool = False,
               ask: bool = True) -> str:
    """Return the directory to use for intermediate files, creating ``path/ssig_work``.

    Intermediate files are: SQLite temporary files (VACUUM), Python temporary
    files, unpacked shard snapshots during ``merge``, and downloaded shard tars.
    They can always be deleted when no harvester is running. (The small
    write-then-rename temp file of each pack must stay next to the pack, on the
    store's own disk; that is what makes the rename atomic.)

    Warn and ask y/n when the directory is on the system/home disk, which
    usually means the flash drive is not plugged in or not mounted. Answering no
    exits without writing. Read-only commands (``ask=False``) fall back to the
    store's own tmp directory instead of asking.
    """
    fallback = os.path.join(store_root, "tmp")
    mnt = mount_point(path)
    if mnt in system_mounts() and mnt != mount_point(store_root):
        if not ask:
            return fallback
        free = shutil.disk_usage(mnt).free
        missing = "" if os.path.isdir(path) else " and does not exist yet"
        print(f"WARNING: the work directory {path} (from {source}) is on the system disk ({mnt})"
              f"{missing}, not on a separate drive; {free / 1e9:.1f} GB free there. "
              f"Is the flash drive mounted?")
        if not confirm("Put intermediate files there anyway?", assume_yes):
            raise StoreError("nothing done. Mount the drive, or pass another --work-dir.")
    work = os.path.join(path, WORK_SUBDIR)
    try:
        os.makedirs(work, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=work, prefix=".write-test-")
        os.close(fd)
        os.remove(tmp)
    except OSError as e:
        raise StoreError(f"work directory {work} is not writable: {e}")
    return work
