"use client";

import { useEffect, useId, useRef, useState } from "react";
import { sendMessage, type Thought, type Ticket } from "@/lib/api";

type Message =
  | { role: "user"; content: string }
  | {
      role: "assistant";
      content: string;
      thoughts?: Thought[];
      ticket?: Ticket | null;
      error?: boolean;
    };

const brandName = "答舟智能客服";

const welcome: Message = {
  role: "assistant",
  content: "你好！我是" + brandName + "。我可以帮你查询产品信息、追踪订单、处理售后问题等。有什么可以帮你的？",
};

const agentLabels: Record<string, string> = {
  router: "分流",
  knowledge: "知识库",
  tool: "工具",
  escalation: "升级",
  summary: "汇总",
};

function ProcessingSteps({ thoughts }: { thoughts: Thought[] }) {
  const [expanded, setExpanded] = useState(false);
  const listId = useId();

  return (
    <div className="processing">
      <button
        type="button"
        className="processing-toggle"
        aria-expanded={expanded}
        aria-controls={listId}
        onClick={() => setExpanded(!expanded)}
      >
        <span>Agent 处理过程</span>
        <span aria-hidden="true" className="processing-dots">
          {thoughts.map((step, index) => (
            <span key={index} className="step-dot" data-status={step.status} />
          ))}
        </span>
        <span className="toggle-label">{expanded ? "收起" : "展开"}</span>
      </button>
      <ol className="steps" id={listId} hidden={!expanded}>
        {thoughts.map((step, index) => (
          <li className="step" key={index}>
            <div className="step-title">
              <strong>{agentLabels[step.agent] ?? step.agent}</strong>
              <span className="step-status" data-status={step.status}>{step.status}</span>
            </div>
            {step.detail && <p>{step.detail}</p>}
            {step.output && <p className="step-output">{step.output}</p>}
          </li>
        ))}
      </ol>
    </div>
  );
}

function TicketCard({ ticket }: { ticket: Ticket }) {
  return (
    <section className="ticket" aria-label="工单已生成">
      <h3>工单已生成</h3>
      <dl>
        <div><dt>编号：</dt><dd>{ticket.ticket_id}</dd></div>
        <div><dt>类别：</dt><dd>{ticket.issue_category}</dd></div>
        <div><dt>摘要：</dt><dd>{ticket.ticket_summary}</dd></div>
      </dl>
    </section>
  );
}

function MessageBubble({ message }: { message: Message }) {
  if (message.role === "user") {
    return (
      <div className="message user-message">
        <p className="bubble">{message.content}</p>
      </div>
    );
  }

  return (
    <article className="message assistant-message">
      <span className="agent-label">{brandName}</span>
      <p className="bubble" role={message.error ? "alert" : undefined}>{message.content}</p>
      {!!message.thoughts?.length && <ProcessingSteps thoughts={message.thoughts} />}
      {message.ticket && <TicketCard ticket={message.ticket} />}
    </article>
  );
}

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([welcome]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const sending = useRef(false);
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, pending]);

  async function submitMessage() {
    const text = draft.trim();
    if (sending.current || !text) return;

    sending.current = true;
    setPending(true);
    setDraft("");
    setMessages((current) => [...current, { role: "user", content: text }]);

    try {
      const response = await sendMessage(text);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: response.reply,
          thoughts: response.thought_chain,
          ticket: response.escalation_ticket,
        },
      ]);
    } catch (error) {
      const detail = error instanceof Error ? error.message : "请求失败";
      setMessages((current) => [
        ...current,
        { role: "assistant", content: "抱歉，处理时出了点问题：" + detail, error: true },
      ]);
    } finally {
      sending.current = false;
      setPending(false);
    }
  }

  return (
    <div className="help-desk">
      <aside className="desk-sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <h1>{brandName}</h1>
        </div>
        <div className="examples">
          <h2>常见问题</h2>
          <ul>
            <li>你们有什么产品？</li>
            <li>查询订单 ORD-001</li>
            <li>怎么退货？</li>
          </ul>
        </div>
      </aside>

      <main className="workspace" aria-labelledby="chat-title">
        <header className="chat-header">
          <h2 id="chat-title">客服对话</h2>
          <span className="online"><span aria-hidden="true" />在线</span>
        </header>

        <div className="chat-log" role="log" aria-label="聊天记录" ref={log}>
          <div className="chat-content">
            {messages.map((message, index) => <MessageBubble message={message} key={index} />)}
            {pending && (
              <div className="message assistant-message" role="status" aria-label="正在处理">
                <span className="agent-label">{brandName}</span>
                <div className="bubble typing" aria-hidden="true">
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                  <span className="typing-dot" />
                </div>
              </div>
            )}
          </div>
        </div>

        <footer className="composer">
          <form onSubmit={(event) => {
            event.preventDefault();
            void submitMessage();
          }}>
            <div className="compose-fields">
              <textarea
                aria-label="输入你的问题"
                aria-describedby="send-shortcuts"
                value={draft}
                placeholder="输入你的问题..."
                rows={1}
                disabled={pending}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    event.currentTarget.form?.requestSubmit();
                  }
                }}
              />
              <button type="submit" className="send" disabled={pending || !draft.trim()}>
                发送 <span aria-hidden="true">↑</span>
              </button>
            </div>
            <p id="send-shortcuts" className="shortcuts">
              <span><kbd>Enter</kbd> 发送</span>
              <span><kbd>Shift</kbd> + <kbd>Enter</kbd> 换行</span>
            </p>
          </form>
        </footer>
      </main>
    </div>
  );
}
