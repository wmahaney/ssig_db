"""The interface every graph family implements.

A *family* (e.g. supersingular elliptic curves with no level structure;
later Gamma_0(N) level structure; superspecial surfaces) knows how to

1. enumerate units of work (:class:`Task`), in a fixed order, from options; and
2. turn one task into base graphs (which own a sparse matrix on disk) and
   composite graphs (sums of base graphs, stored only as references).

Tasks must be picklable and deterministic: the harvester runs them in worker
processes and uses ``Task.key`` as the checkpoint key.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

from ..sparse import SparseGraph

FAMILIES: dict[str, type["Family"]] = {}


def register(cls):
    FAMILIES[cls.name] = cls
    return cls


def get_family(name: str, **options) -> "Family":
    if name not in FAMILIES:
        raise KeyError(f"unknown family {name!r}; known: {sorted(FAMILIES)}")
    return FAMILIES[name](**options)


@dataclass(frozen=True)
class Task:
    family: str
    key: str  # stable key, e.g. "elliptic:p=1009" (used for logging and failures)
    payload: dict  # JSON-able arguments for Family.run
    graph_ids: tuple = ()  # ids this task produces; it is skipped if all exist
    sort_key: tuple = ()


@dataclass
class Composite:
    id: str
    params: dict
    components: list[str]  # ids of base graphs in the same TaskResult


@dataclass
class TaskResult:
    base: list[SparseGraph] = field(default_factory=list)
    composites: list[Composite] = field(default_factory=list)


class Family:
    name: str = "abstract"
    dimension: int = 1

    def __init__(self, **options):
        self.options = options

    def tasks(self) -> Iterator[Task]:
        raise NotImplementedError

    def run(self, payload: dict, have: set[str] = frozenset(), load=None) -> TaskResult:
        """Build the graphs of one task.

        ``have`` is the set of graph ids already in the store: do not return them
        again. ``load(id)`` loads such a graph's matrix if it is needed (e.g. as a
        component of a new composite).
        """
        raise NotImplementedError

    def pack_path(self, payload: dict) -> str:
        """Path (relative to the store root) of the pack holding this task's base graphs."""
        raise NotImplementedError

    def options_json(self) -> dict:
        return dict(self.options)
