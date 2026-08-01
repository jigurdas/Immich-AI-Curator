import pytest

from immich_ai_curator.core.events import EventBus, NewAssetDetected
from immich_ai_curator.core.plugin import BasePlugin, PluginRegistry
from immich_ai_curator.core.rules import RuleEngine
from immich_ai_curator.core.workflows import Workflow, WorkflowEngine, WorkflowNode


class DummyPlugin(BasePlugin):
    name = "dummy"

    async def initialize(self) -> None:
        self.initialized = True

    async def analyze(self, payload: dict) -> dict:
        return {"plugin": self.name, "ok": True}

    async def shutdown(self) -> None:
        self.initialized = False


@pytest.mark.asyncio
async def test_plugin_registry_and_event_bus() -> None:
    registry = PluginRegistry()
    plugin = DummyPlugin()
    registry.register(plugin)

    assert registry.get("dummy") is plugin

    bus = EventBus()
    received: list[dict] = []

    async def handler(event: NewAssetDetected) -> None:
        received.append({"asset_id": event.asset_id})

    bus.subscribe(NewAssetDetected, handler)
    await bus.publish(NewAssetDetected(asset_id="asset-1"))

    assert received == [{"asset_id": "asset-1"}]


def test_rule_engine_evaluates_yaml_rules() -> None:
    engine = RuleEngine()
    rules = [
        {
            "name": "School Notes",
            "when": {"tag": "notes"},
            "action": {"album": "School Notes"},
        }
    ]

    result = engine.evaluate({"tags": ["notes"]}, rules)

    assert result[0]["action"] == {"album": "School Notes"}


@pytest.mark.asyncio
async def test_workflow_engine_runs_nodes() -> None:
    class EchoPlugin(BasePlugin):
        name = "echo"

        async def initialize(self) -> None:
            return None

        async def analyze(self, payload: dict) -> dict:
            return {"echo": payload.get("value")}

        async def shutdown(self) -> None:
            return None

    workflow = Workflow(
        name="demo",
        nodes=[WorkflowNode(name="echo", plugin=EchoPlugin())],
    )
    engine = WorkflowEngine()
    result = await engine.run(workflow, {"value": "ok"})

    assert result[0]["echo"] == "ok"
