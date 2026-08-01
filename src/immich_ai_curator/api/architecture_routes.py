from fastapi import APIRouter

from immich_ai_curator.core.events import EventBus, NewAssetDetected
from immich_ai_curator.core.graph import GraphEdge, GraphNode, GraphProvider
from immich_ai_curator.core.plugin import BasePlugin, PluginRegistry
from immich_ai_curator.core.rules import RuleEngine
from immich_ai_curator.core.workflows import Workflow, WorkflowEngine, WorkflowNode

router = APIRouter(prefix="/api/architecture", tags=["architecture"])


class EchoPlugin(BasePlugin):
    name = "echo"

    async def initialize(self) -> None:
        return None

    async def analyze(self, payload: dict) -> dict:
        return {"echo": payload.get("value", "ok")}

    async def shutdown(self) -> None:
        return None


@router.get("/plugins")
def plugins() -> list[str]:
    registry = PluginRegistry()
    registry.register(EchoPlugin())
    return [plugin.name for plugin in registry.list()]


@router.post("/events/new-asset")
async def publish_new_asset(asset_id: str) -> dict[str, str]:
    bus = EventBus()
    seen: list[str] = []

    async def handler(event: NewAssetDetected) -> None:
        seen.append(event.asset_id)

    bus.subscribe(NewAssetDetected, handler)
    await bus.publish(NewAssetDetected(asset_id=asset_id))
    return {"asset_id": asset_id, "observed": seen}


@router.post("/rules/evaluate")
def evaluate_rules() -> list[dict]:
    engine = RuleEngine()
    return engine.evaluate({"tags": ["notes"]}, [{"name": "School Notes", "when": {"tag": "notes"}, "action": {"album": "School Notes"}}])


@router.post("/workflows/run")
async def run_workflow() -> list[dict]:
    workflow = Workflow(name="demo", nodes=[WorkflowNode(name="echo", plugin=EchoPlugin())])
    engine = WorkflowEngine()
    return await engine.run(workflow, {"value": "demo"})


@router.get("/graph")
def graph() -> dict[str, list[object]]:
    provider = GraphProvider()
    provider.add_node(GraphNode(node_id="asset-1", node_type="Photo", properties={"name": "sample"}))
    provider.add_edge(GraphEdge(source="asset-1", target="trip-1", relation="belongs_to", properties={}))
    return {"nodes": [node.__dict__ for node in provider.nodes], "edges": [edge.__dict__ for edge in provider.edges]}
