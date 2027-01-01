from typing import Any

from .db import Store
from .models import Autonomy


def resolve_autonomy(store: Store, event_type: str, default: Autonomy = "ASK_APPROVAL") -> tuple[Autonomy, dict[str, Any] | None]:
    rule = store.get_rule_by_event_type(event_type)
    if not rule:
        return default, None
    if not rule["enabled"]:
        return "AUTO", rule
    return rule["autonomy_level"], rule
