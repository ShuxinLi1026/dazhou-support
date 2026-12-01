from langgraph.graph import END, START, StateGraph

from app.agents.escalation_agent import escalation_node
from app.agents.knowledge_agent import knowledge_node
from app.agents.router_agent import route_decision, router_node
from app.agents.summary_agent import summary_node
from app.agents.tool_agent import tool_node
from app.models.schemas import AgentState


def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("router", router_node)
    graph.add_node("summary", summary_node)
    branches = {
        "knowledge": knowledge_node,
        "tool": tool_node,
        "escalation": escalation_node,
    }
    for name, handler in branches.items():
        graph.add_node(name, handler)
        graph.add_edge(name, "summary")

    graph.add_edge(START, "router")
    graph.add_conditional_edges("router", route_decision, list(branches))
    graph.add_edge("summary", END)
    return graph.compile()


agent_graph = build_graph()


def run_turn(message: str) -> AgentState:
    return agent_graph.invoke({
        "user_message": message,
        "messages": [],
        "retrieved_docs": [],
        "tool_results": [],
        "thought_chain": [],
    })
