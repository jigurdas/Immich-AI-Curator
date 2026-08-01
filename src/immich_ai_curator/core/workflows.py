from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from immich_ai_curator.core.plugin import BasePlugin


@dataclass(slots=True)
class WorkflowNode:
    name: str
    plugin: BasePlugin


@dataclass(slots=True)
class Workflow:
    name: str
    nodes: list[WorkflowNode] = field(default_factory=list)


class WorkflowEngine:
    async def run(self, workflow: Workflow, payload: dict[str, Any]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for node in workflow.nodes:
            await node.plugin.initialize()
            result = await node.plugin.analyze(payload)
            await node.plugin.shutdown()
            results.append(result)
        return results
