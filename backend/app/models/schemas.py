from typing import TypedDict

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


class SSEEvent(BaseModel):
    event: str = Field(pattern=r"^(thought|tool_call|message|error|done)$")
    data: dict


class AgentState(TypedDict, total=False):
    user_message: str
    messages: list
    intent: str | None
    retrieved_docs: list
    tool_results: list
    escalation_ticket: dict | None
    final_response: str | None
    thought_chain: list
