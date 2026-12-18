"""极简本地电商模拟服务，用于接口自动化测试与数据库落库校验。"""

import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from .db import get_conn, reset_db

# 内存保存登录态：token -> user_id
TOKENS: dict[str, int] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    reset_db()
    yield


app = FastAPI(title="Mock Shop API", version="1.0.0", lifespan=lifespan)


class LoginRequest(BaseModel):
    username: str
    password: str


class CreateOrderRequest(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0, le=999)


def get_current_user(authorization: str | None = Header(default=None)) -> int:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未提供有效认证凭据")
    token = authorization[len("Bearer ") :].strip()
    user_id = TOKENS.get(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="登录状态无效或已过期")
    return user_id


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/test/reset")
def reset_for_test():
    TOKENS.clear()
    reset_db()
    return {"ok": True}


@app.post("/api/auth/login")
def login(body: LoginRequest):
    username = body.username.strip()
    password = body.password
    if not username or not password:
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")
    if len(username) > 64 or len(password) > 64:
        raise HTTPException(status_code=400, detail="用户名或密码长度超限")

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, password FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if row is None or row["password"] != password:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token = secrets.token_hex(16)
    TOKENS[token] = row["id"]
    return {"token": token, "user_id": row["id"], "username": row["username"]}


@app.get("/api/products")
def list_products(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=50),
    keyword: str | None = Query(default=None),
):
    offset = (page - 1) * size
    with get_conn() as conn:
        if keyword and keyword.strip():
            pattern = f"%{keyword.strip()}%"
            total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM products WHERE name LIKE ?",
                (pattern,),
            ).fetchone()["cnt"]
            rows = conn.execute(
                "SELECT id, name, price, stock FROM products WHERE name LIKE ? ORDER BY id LIMIT ? OFFSET ?",
                (pattern, size, offset),
            ).fetchall()
        else:
            total = conn.execute("SELECT COUNT(*) AS cnt FROM products").fetchone()["cnt"]
            rows = conn.execute(
                "SELECT id, name, price, stock FROM products ORDER BY id LIMIT ? OFFSET ?",
                (size, offset),
            ).fetchall()

    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [dict(r) for r in rows],
    }


@app.get("/api/products/{product_id}")
def get_product(product_id: int):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, name, price, stock FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="商品不存在")
    return dict(row)


@app.post("/api/orders")
def create_order(
    body: CreateOrderRequest,
    user_id: int = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    idem_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None

    conn = get_conn()
    try:
        # 显式开启写锁事务，防止并发读取导致库存扣减不一致
        conn.execute("BEGIN IMMEDIATE")

        if idem_key is not None:
            existed = conn.execute(
                "SELECT id, product_id, quantity, total_price, status FROM orders "
                "WHERE user_id = ? AND idempotency_key = ?",
                (user_id, idem_key),
            ).fetchone()
            if existed is not None:
                conn.rollback()
                return {
                    "order_id": existed["id"],
                    "product_id": existed["product_id"],
                    "quantity": existed["quantity"],
                    "total_price": existed["total_price"],
                    "status": existed["status"],
                    "duplicate": True,
                }

        product = conn.execute(
            "SELECT id, price, stock FROM products WHERE id = ?",
            (body.product_id,),
        ).fetchone()
        if product is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="商品不存在")
        if product["stock"] < body.quantity:
            conn.rollback()
            raise HTTPException(status_code=400, detail="商品库存不足")

        total_price = round(product["price"] * body.quantity, 2)
        conn.execute(
            "UPDATE products SET stock = stock - ? WHERE id = ?",
            (body.quantity, body.product_id),
        )
        cur = conn.execute(
            "INSERT INTO orders (user_id, product_id, quantity, total_price, status, idempotency_key) "
            "VALUES (?, ?, ?, ?, 'CREATED', ?)",
            (user_id, body.product_id, body.quantity, total_price, idem_key),
        )
        order_id = cur.lastrowid
        conn.commit()
        return {
            "order_id": order_id,
            "product_id": body.product_id,
            "quantity": body.quantity,
            "total_price": total_price,
            "status": "CREATED",
            "duplicate": False,
        }
    except HTTPException:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/api/orders/{order_id}")
def get_order(order_id: int, user_id: int = Depends(get_current_user)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, user_id, product_id, quantity, total_price, status, created_at "
            "FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    if row["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="无权查看他人订单")
    return dict(row)


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: int, user_id: int = Depends(get_current_user)):
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, user_id, product_id, quantity, status FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()
        if row is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="订单不存在")
        if row["user_id"] != user_id:
            conn.rollback()
            raise HTTPException(status_code=403, detail="无权操作他人订单")
        if row["status"] != "CREATED":
            conn.rollback()
            raise HTTPException(status_code=400, detail="当前订单状态不可取消")

        conn.execute("UPDATE orders SET status = 'CANCELLED' WHERE id = ?", (order_id,))
        conn.execute(
            "UPDATE products SET stock = stock + ? WHERE id = ?",
            (row["quantity"], row["product_id"]),
        )
        conn.commit()
        return {"order_id": order_id, "status": "CANCELLED"}
    except HTTPException:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
