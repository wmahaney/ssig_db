"""Graph families. Adding a family = adding one module here that subclasses
:class:`ssig.families.base.Family` and decorates it with ``@register``.
"""
from .base import FAMILIES, Family, Task, TaskResult, get_family, register  # noqa: F401
from . import elliptic  # noqa: F401  (registers "elliptic")
from . import elliptic_gamma0  # noqa: F401  (registers "elliptic_gamma0")
