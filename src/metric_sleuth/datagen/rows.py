"""各表一行数据的格式（NamedTuple），字段名与数据库列名一致。

主键、外键等约束写在 docker/mysql/init/02-shop-schema.sql 里，由数据库检查；
这里只描述一行有哪些字段、是什么类型。外键字段就是普通的 int，存另一张表的 id。
"""



from datetime import date, datetime
from decimal import Decimal
from typing import Literal, NamedTuple

# 订单状态，取值与 orders 表的 CHECK 约束 chk_orders_status 一致
OrderStatus = Literal["pending", "paid", "cancelled", "refunded"]

# ========== 维度表 ==========


class ProvinceRow(NamedTuple):
    __tablename__ = "provinces"
    id: int
    province_name: str
    region: str


class CategoryRow(NamedTuple):
    __tablename__ = "categories"
    id: int
    category_name: str
    top_category: str


class ChannelRow(NamedTuple):
    __tablename__ = "channels"
    id: int
    channel_name: str


class ProductRow(NamedTuple):
    __tablename__ = "products"
    id: int
    product_name: str
    category_id: int  # 外键 → categories.id
    current_price: Decimal
    listed_at: datetime


class UserRow(NamedTuple):
    __tablename__ = "users"
    id: int
    user_name: str
    registered_at: datetime
    register_channel_id: int  # 外键 → channels.id
    current_province_id: int  # 外键 → provinces.id


# ========== 事实表 ==========


class OrderRow(NamedTuple):
    __tablename__ = "orders"
    id: int
    user_id: int  # 外键 → users.id
    channel_id: int  # 外键 → channels.id
    ship_province_id: int  # 外键 → provinces.id
    status: OrderStatus
    ordered_at: datetime
    paid_at: datetime | None  # 未支付的订单为空
    goods_amount: Decimal
    discount_amount: Decimal
    paid_amount: Decimal


class OrderItemRow(NamedTuple):
    __tablename__ = "order_items"
    id: int
    order_id: int  # 外键 → orders.id
    product_id: int  # 外键 → products.id
    quantity: int
    list_price: Decimal
    unit_price: Decimal
    allocated_discount: Decimal
    paid_amount: Decimal


class TrafficRow(NamedTuple):
    __tablename__ = "daily_traffic"
    id: int
    stat_date: date
    channel_id: int  # 外键 → channels.id
    province_id: int  # 外键 → provinces.id
    category_id: int  # 外键 → categories.id
    sessions: int
