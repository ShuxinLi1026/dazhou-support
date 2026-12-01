const apiBase = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

export interface Thought {
  agent: string;
  status: "running" | "completed" | "error";
  input?: string | null;
  output?: string | null;
  detail?: string | null;
}

export interface Ticket {
  ticket_id: string;
  issue_category: string;
  ticket_summary: string;
  timestamp: string;
  urgency: string;
  detail: string;
  suggested_action: string;
}

interface ChatResponse {
  reply: string;
  intent: string;
  thought_chain: Thought[];
  escalation_ticket: Ticket | null;
}

export async function sendMessage(message: string): Promise<ChatResponse> {
  const response = await fetch(apiBase + "/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });

  if (!response.ok) {
    const problem = await response.json().catch(() => ({ detail: "请求失败" }));
    const detail = typeof problem?.detail === "string" && problem.detail;
    throw new Error(detail || "HTTP " + response.status);
  }

  return response.json();
}
