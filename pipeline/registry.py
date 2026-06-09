"""Agent registry.

Each agent registers a spec: a read-only `suggest(project)` and a writing
`act(project, user)`. The runtime picks which to call based on autonomy. Keeping
the registry here (and having other apps register into it) avoids import cycles —
the runtime never imports the agent implementations directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class AgentSpec:
    key: str
    name: str
    description: str
    suggest: Callable          # (project) -> str   (read-only)
    act: Callable              # (project, user) -> str  (writes artifacts)
    default_triggers: list = field(default_factory=list)  # [(kind, verb_or_cron)]


REGISTRY: dict[str, AgentSpec] = {}


def register(spec: AgentSpec):
    REGISTRY[spec.key] = spec


def get(key: str) -> AgentSpec | None:
    return REGISTRY.get(key)


def all_specs():
    return list(REGISTRY.values())
