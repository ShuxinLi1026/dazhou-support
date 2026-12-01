"""在 Vercel 冷启动时加载知识库，并导出同一个 ASGI 应用。"""

from app.knowledge_base.loader import seed_knowledge_base
from app.main import app as app


seed_knowledge_base()
