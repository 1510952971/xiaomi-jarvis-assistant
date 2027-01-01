from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..models import ActionType, Option


@dataclass
class SkillPlan:
    event_type: str
    title: str
    summary: str
    context: dict[str, Any] = field(default_factory=dict)
    options: list[Option] = field(default_factory=list)
    auto_actions: list[tuple[ActionType, dict[str, Any]]] = field(default_factory=list)
    auto_jobs: list[tuple[datetime, str, dict[str, Any]]] = field(default_factory=list)
    memory_updates: dict[str, tuple[Any, str]] = field(default_factory=dict)
