"""预读当前进程的知识文档。"""

from app.knowledge_base.vector_store import _load_docs


def seed_knowledge_base() -> None:
    print(f"知识库加载完成：{len(_load_docs())} 篇文档")


def seed_sample_orders() -> None:
    print("模拟订单数据已就绪")
