"""Dev settings (TECH_SPEC D57): alternatives a learner tries before one becomes the default.

They're for those the `dev_settings` feature flag is on for (D56), and saved on the account so
they follow it to any device. Everyone else gets the defaults. Which AI models teach someone
and whether the advisor may search the web are set by an admin instead (D96).

To add one: a field here (with its default), a control on the Account page's Dev settings, and
read it where it applies.
"""

from dataclasses import asdict, dataclass, replace
from typing import Any

# How the map's graph is drawn (frontend/src/components/graph, D58): the web, whole or framed
# on the learner's place, or in levels. Used wherever a graph is shown: while a map is drawn,
# in its review, and in the course's Graph tab (its Outline tab is the same for everyone).
# A saved choice no longer listed ("outline", before D63) falls back to the default.
MAP_VIEWS = ("fit", "focus", "layers")


@dataclass(frozen=True, slots=True)
class DevOptions:
    map_view: str = "layers"  # Levels (D63)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> DevOptions:
        """Saved options, with anything no longer known left out."""
        data = data or {}
        options = cls()
        if data.get("map_view") in MAP_VIEWS:
            options = replace(options, map_view=data["map_view"])
        return options


DEFAULTS = DevOptions()
