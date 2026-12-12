from __future__ import annotations

from collections.abc import Iterable
from itertools import product


def build_state_space(var_domains: list[tuple[str, list[str]]]) -> Iterable[dict[str, str]]:
    """
    Builds the full sample space as dict assignments:
      [{"c1":"H","c2":"T"}, ...]
    """
    names = [n for n, _ in var_domains]
    domains = [d for _, d in var_domains]
    for combo in product(*domains):
        yield dict(zip(names, combo, strict=True))
