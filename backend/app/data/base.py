"""客服工具及知识检索共用的数据接口。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    order_id: str
    status: str
    product: str
    amount: float
    date: str


@dataclass(frozen=True)
class Shipment:
    order_id: str
    carrier: str
    tracking_no: str
    location: str
    estimated: str
    status: str


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    price: float
    features: list[str]
    warranty: str


@dataclass(frozen=True)
class ReturnPolicy:
    category: str
    policy: str


@dataclass(frozen=True)
class KnowledgeDoc:
    id: str
    title: str
    content: str


class ECommerceDataProvider(ABC):
    """实现全部方法后，可用无参构造函数接入系统。"""

    @abstractmethod
    def get_order(self, order_id: str) -> Order | None:
        ...

    @abstractmethod
    def list_orders(self) -> list[Order]:
        ...

    @abstractmethod
    def get_shipment(self, order_id: str) -> Shipment | None:
        ...

    @abstractmethod
    def list_shipments(self) -> list[Shipment]:
        ...

    @abstractmethod
    def get_product(self, product_id: str) -> Product | None:
        ...

    @abstractmethod
    def list_products(self) -> list[Product]:
        ...

    @abstractmethod
    def get_return_policy(self, category: str) -> ReturnPolicy | None:
        ...

    @abstractmethod
    def list_return_policy_categories(self) -> list[str]:
        ...

    @abstractmethod
    def get_all_knowledge_docs(self) -> list[KnowledgeDoc]:
        ...

    @abstractmethod
    def get_knowledge_doc(self, doc_id: str) -> KnowledgeDoc | None:
        ...
