"""模拟电商服务的 SQLite 存储与初始化数据。"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "shop.db"

SEED_USERS = [
    ("zhangsan", "123456"),
    ("lisi", "abcdef"),
]

SEED_PRODUCTS = [
    ("机械键盘", 299.0, 10),
    ("无线鼠标", 129.5, 1),
    ("显示器支架", 199.0, 0),
    ("Type-C 扩展坞", 159.0, 5),
]


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                stock INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                total_price REAL NOT NULL,
                status TEXT NOT NULL,
                idempotency_key TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                UNIQUE(user_id, idempotency_key)
            );
            """
        )


def reset_db(db_path: Path = DB_PATH) -> None:
    """清空业务数据并重置自增主键，保证每条用例执行前状态一致。"""
    init_db(db_path)
    with get_conn(db_path) as conn:
        conn.execute("DELETE FROM orders")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('users', 'products', 'orders')")
        conn.executemany("INSERT INTO users (username, password) VALUES (?, ?)", SEED_USERS)
        conn.executemany(
            "INSERT INTO products (name, price, stock) VALUES (?, ?, ?)",
            SEED_PRODUCTS,
        )
