"""Graphe LangGraph : Collecteur → Fusion → Risque → Indexeur."""

from typing import Any

from langgraph.graph import END, START, StateGraph

from osint.agents.collector import collect
from osint.agents.deps import Deps
from osint.agents.fusion import fuse
from osint.agents.indexer import index
from osint.agents.risk import assess
from osint.agents.state import PipelineState


def build_graph(deps: Deps):
    async def collector(state: PipelineState) -> dict[str, Any]:
        return await collect(state, deps)

    async def fusion(state: PipelineState) -> dict[str, Any]:
        return await fuse(state, deps)

    async def risk(state: PipelineState) -> dict[str, Any]:
        return await assess(state, deps)

    async def indexer(state: PipelineState) -> dict[str, Any]:
        return await index(state, deps)

    graph = StateGraph(PipelineState)
    graph.add_node("collector", collector)
    graph.add_node("fusion", fusion)
    graph.add_node("risk", risk)
    graph.add_node("indexer", indexer)
    graph.add_edge(START, "collector")
    graph.add_edge("collector", "fusion")
    graph.add_edge("fusion", "risk")
    graph.add_edge("risk", "indexer")
    graph.add_edge("indexer", END)
    return graph.compile()
