"""Retrieve demo knowledge and ask the model to answer from it."""

from app.agents.llm_client import call_llm
from app.knowledge_base.vector_store import get_vector_store

KNOWLEDGE_SYSTEM_PROMPT = """你是一个电商智能客服的知识库问答助手。根据用户的问题和检索到的相关文档，给出准确、友好的回答。

规则：
1. 如果检索到的文档足以回答问题，基于文档内容回答
2. 如果文档不足以回答，诚实告知并建议转向人工客服
3. 回答要简洁友好，不要过长
4. 引用文档内容时说明来源"""


def knowledge_node(state):
    question = state["user_message"]
    result = get_vector_store().query(query_texts=[question], n_results=3)
    documents = (result["documents"] or [[]])[0]
    context = "\n\n".join(
        f"[文档{number}] {document}"
        for number, document in enumerate(documents, start=1)
    )
    user_prompt = f"用户问题：{question}\n\n检索到的相关文档：\n{context}"
    response = call_llm(
        messages=[
            {"role": "system", "content": KNOWLEDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.3,
    )
    excerpts = "\n".join(f"• {document[:80]}..." for document in documents)
    record = {
        "agent": "knowledge",
        "status": "completed",
        "input": f"检索到 {len(documents)} 条相关文档",
        "output": response["content"],
        "detail": excerpts or "未找到相关文档",
    }
    return {
        "retrieved_docs": documents,
        "thought_chain": [*state.get("thought_chain", []), record],
    }
