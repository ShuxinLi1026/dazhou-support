"""核对演示数据、检索顺序和自定义数据源接入。"""

import json
import os
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
import unittest

from app.data.base import KnowledgeDoc, Product
from app.data.demo_provider import DemoDataProvider
from app.knowledge_base.vector_store import get_vector_store


class MarkerProvider(DemoDataProvider):
    """用一个独立标记验证工具和知识库都选中了自定义类。"""

    product = Product("P-MARKER", "复现验收商品", 123.45, ["验收标记"], "1个月")
    document = KnowledgeDoc("doc-marker", "验收标记", "这是自定义数据源的标记文档。")

    def __init__(self):
        super().__init__()
        self.document_reads = 0

    def get_product(self, product_id):
        return self.product if product_id == self.product.product_id else None

    def get_all_knowledge_docs(self):
        self.document_reads += 1
        return [self.document]


class DemoDataTests(unittest.TestCase):
    def test_a1_demo_records(self):
        provider = DemoDataProvider()
        before = date.today()
        shipments = provider.list_shipments()
        after = date.today()
        categories = provider.list_return_policy_categories()
        self.assertEqual(
            (len(provider.list_orders()), len(shipments), len(provider.list_products()),
             len(categories), len(provider.get_all_knowledge_docs())),
            (3, 2, 3, 3, 9),
        )

        order = provider.get_order("ORD-001")
        self.assertEqual((order.status, order.product, order.amount), ("shipped", "智能蓝牙耳机 Pro", 299))
        self.assertIsNotNone(provider.get_order("ORD-003"))
        self.assertIsNone(provider.get_shipment("ORD-003"))
        self.assertEqual(categories, ["electronics", "clothing", "books"])

        for shipment, offset, carrier, tracking_no in (
            (shipments[0], 1, "顺丰快递", "SF1234567890"),
            (shipments[1], 3, "中通快递", "ZT9876543210"),
        ):
            self.assertEqual((shipment.carrier, shipment.tracking_no), (carrier, tracking_no))
            self.assertIn(
                shipment.estimated,
                [(day + timedelta(days=offset)).strftime("%m月%d日") for day in (before, after)],
            )
            self.assertEqual(provider.get_shipment(shipment.order_id), shipment)

    def test_a2_relevant_documents(self):
        provider = DemoDataProvider()
        result = get_vector_store().query(["智能蓝牙耳机 Pro 续航多久"])
        self.assertEqual(
            result,
            {
                "documents": [[provider.get_knowledge_doc(key).content
                               for key in ("prod_01", "prod_03", "prod_02")]],
                "metadatas": [[
                    {"source": "智能蓝牙耳机 Pro"},
                    {"source": "无线充电板"},
                    {"source": "机械键盘 K8"},
                ]],
                "distances": [[0.775, 0.9512195121951219, 0.9814814814814815]],
            },
        )

    def test_a3_zero_relevance_keeps_document_order(self):
        first_documents = DemoDataProvider().get_all_knowledge_docs()[:3]
        result = get_vector_store().query("12345")
        self.assertEqual(
            result,
            {
                "documents": [[document.content for document in first_documents]],
                "metadatas": [[
                    {"source": "退货政策"},
                    {"source": "配送说明"},
                    {"source": "账户安全"},
                ]],
                "distances": [[1, 1, 1]],
            },
        )

    def test_custom_provider_in_new_process(self):
        program = """
import json
from app.agents.tool_agent import _execute_tool
from app.data.config import get_data_provider
from app.knowledge_base.vector_store import get_vector_store

provider = get_data_provider()
product = json.loads(_execute_tool("get_product_info", {"product_id": "P-MARKER"}))
reads_before = provider.document_reads
index = get_vector_store()
result = index.query("验收标记")
index.query("验收标记")
print(json.dumps({
    "product": product["product"]["name"],
    "price": product["product"]["price"],
    "documents": result["documents"],
    "sources": result["metadatas"],
    "reads_before": reads_before,
    "reads_after": provider.document_reads,
    "shared_provider": provider is get_data_provider(),
}))
"""
        test_path = Path(__file__).resolve()
        env = dict(os.environ, DATA_PROVIDER="test_data:MarkerProvider", PYTHONPATH=str(test_path.parent))
        child = subprocess.run(
            [sys.executable, "-B", "-c", program],
            cwd=test_path.parents[1],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(
            json.loads(child.stdout),
            {
                "product": "复现验收商品",
                "price": 123.45,
                "documents": [["这是自定义数据源的标记文档。"]],
                "sources": [[{"source": "验收标记"}]],
                "reads_before": 0,
                "reads_after": 1,
                "shared_provider": True,
            },
        )
