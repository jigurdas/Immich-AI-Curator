from __future__ import annotations

from typing import Any


class RuleEngine:
    def evaluate(self, payload: dict[str, Any], rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
        matched: list[dict[str, Any]] = []
        for rule in rules:
            when = rule.get("when", {})
            if not when:
                continue
            if "tag" in when and any(tag in payload.get("tags", []) for tag in [when["tag"]]):
                matched.append(rule)
        return matched
