"""SQLite 查询封装：用于在接口断言之外校验数据库真实落库状态。"""

import sqlite3
from pathlib import Path


class DBChecker:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)

    def _query_one(self, sql: str, params: tuple = ()) -> dict | None:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def get_product_stock(self, product_id: int) -> int | None:
        row = self._query_one("SELECT stock FROM products WHERE id = ?", (product_id,))
        return row["stock"] if row else None

    def get_order(self, order_id: int) -> dict | None:
        return self._query_one(
            "SELECT id, user_id, product_id, quantity, total_price, status, idempotency_key "
            "FROM orders WHERE id = ?",
            (order_id,),
        )

    def count_orders(self, user_id: int | None = None) -> int:
        if user_id is None:
            row = self._query_one("SELECT COUNT(*) AS cnt FROM orders")
        else:
            row = self._query_one("SELECT COUNT(*) AS cnt FROM orders WHERE user_id = ?", (user_id,))
        return row["cnt"] if row else 0
