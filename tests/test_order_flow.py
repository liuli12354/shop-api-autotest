"""订单链路测试：接口断言 + SQLite 落库校验 + 幂等与权限边界。"""

from pathlib import Path

import allure
import pytest
import yaml

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "order_cases.yaml"
with open(DATA_FILE, encoding="utf-8") as f:
    ORDER_CASES = yaml.safe_load(f)


@allure.feature("订单模块")
@allure.story("下单参数校验与库存落库一致性")
@pytest.mark.parametrize("case", ORDER_CASES, ids=[c["id"] for c in ORDER_CASES])
def test_create_order_cases(auth_client, db_checker, case):
    pid = case["check_product_id"]
    stock_before = db_checker.get_product_stock(pid)
    order_count_before = db_checker.count_orders()

    resp = auth_client.post("/api/orders", json=case["payload"])
    assert resp.status_code == case["expect_status"]

    stock_after = db_checker.get_product_stock(pid)
    assert stock_after == stock_before + case["expect_stock_delta"]

    if case["expect_status"] == 200:
        body = resp.json()
        assert body["total_price"] == case["expect_total_price"]
        assert db_checker.count_orders() == order_count_before + 1

        db_order = db_checker.get_order(body["order_id"])
        assert db_order is not None
        assert db_order["product_id"] == case["payload"]["product_id"]
        assert db_order["quantity"] == case["payload"]["quantity"]
        assert db_order["total_price"] == case["expect_total_price"]
        assert db_order["status"] == "CREATED"
    else:
        assert db_checker.count_orders() == order_count_before


@allure.feature("订单模块")
@allure.story("鉴权边界")
def test_create_order_without_token_rejected(client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    resp = client.post("/api/orders", json={"product_id": 1, "quantity": 1})
    assert resp.status_code == 401
    assert db_checker.get_product_stock(1) == stock_before
    assert db_checker.count_orders() == 0


@allure.feature("订单模块")
@allure.story("鉴权边界")
def test_create_order_with_forged_token_rejected(client, db_checker):
    client.set_token("fake-token-000000")
    resp = client.post("/api/orders", json={"product_id": 1, "quantity": 1})
    assert resp.status_code == 401
    assert db_checker.count_orders() == 0


@allure.feature("订单模块")
@allure.story("鉴权边界")
def test_create_order_invalid_auth_header_prefix(client):
    resp = client.post(
        "/api/orders",
        json={"product_id": 1, "quantity": 1},
        headers={"Authorization": "Basic abcdef"},
    )
    assert resp.status_code == 401


@allure.feature("订单模块")
@allure.story("幂等性校验")
def test_idempotent_repeat_order_only_deducts_once(auth_client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    headers = {"Idempotency-Key": "req-20261217-001"}

    r1 = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 2}, headers=headers)
    r2 = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 2}, headers=headers)

    assert r1.status_code == 200 and r1.json()["duplicate"] is False
    assert r2.status_code == 200 and r2.json()["duplicate"] is True
    assert r1.json()["order_id"] == r2.json()["order_id"]
    assert db_checker.get_product_stock(1) == stock_before - 2
    assert db_checker.count_orders() == 1


@allure.feature("订单模块")
@allure.story("幂等性校验")
def test_distinct_idempotency_keys_create_two_orders(auth_client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    r1 = auth_client.post(
        "/api/orders",
        json={"product_id": 1, "quantity": 1},
        headers={"Idempotency-Key": "req-a"},
    )
    r2 = auth_client.post(
        "/api/orders",
        json={"product_id": 1, "quantity": 1},
        headers={"Idempotency-Key": "req-b"},
    )

    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["order_id"] != r2.json()["order_id"]
    assert db_checker.get_product_stock(1) == stock_before - 2
    assert db_checker.count_orders() == 2


@allure.feature("订单模块")
@allure.story("订单查询与越权控制")
def test_query_own_order_matches_db(auth_client, db_checker):
    created = auth_client.post("/api/orders", json={"product_id": 4, "quantity": 2}).json()
    resp = auth_client.get(f"/api/orders/{created['order_id']}")
    assert resp.status_code == 200

    body = resp.json()
    db_order = db_checker.get_order(created["order_id"])
    assert body["id"] == db_order["id"]
    assert body["total_price"] == db_order["total_price"] == 318.0
    assert body["status"] == db_order["status"] == "CREATED"


@allure.feature("订单模块")
@allure.story("订单查询与越权控制")
def test_query_nonexistent_order_returns_404(auth_client):
    resp = auth_client.get("/api/orders/99999")
    assert resp.status_code == 404


@allure.feature("订单模块")
@allure.story("订单查询与越权控制")
def test_other_user_cannot_view_order(auth_client, other_auth_client):
    created = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 1}).json()
    resp = other_auth_client.get(f"/api/orders/{created['order_id']}")
    assert resp.status_code == 403


@allure.feature("订单模块")
@allure.story("取消订单与库存回滚")
def test_cancel_order_restores_stock(auth_client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    created = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 4}).json()
    assert db_checker.get_product_stock(1) == stock_before - 4

    cancel_resp = auth_client.post(f"/api/orders/{created['order_id']}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"
    assert db_checker.get_product_stock(1) == stock_before
    assert db_checker.get_order(created["order_id"])["status"] == "CANCELLED"


@allure.feature("订单模块")
@allure.story("取消订单与库存回滚")
def test_repeat_cancel_order_rejected_without_double_restore(auth_client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    created = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 3}).json()
    oid = created["order_id"]

    assert auth_client.post(f"/api/orders/{oid}/cancel").status_code == 200
    second = auth_client.post(f"/api/orders/{oid}/cancel")
    assert second.status_code == 400
    assert db_checker.get_product_stock(1) == stock_before


@allure.feature("订单模块")
@allure.story("取消订单与库存回滚")
def test_other_user_cannot_cancel_order(auth_client, other_auth_client, db_checker):
    stock_before = db_checker.get_product_stock(1)
    created = auth_client.post("/api/orders", json={"product_id": 1, "quantity": 2}).json()
    oid = created["order_id"]

    resp = other_auth_client.post(f"/api/orders/{oid}/cancel")
    assert resp.status_code == 403
    assert db_checker.get_order(oid)["status"] == "CREATED"
    assert db_checker.get_product_stock(1) == stock_before - 2


@allure.feature("订单模块")
@allure.story("取消订单与库存回滚")
def test_cancel_nonexistent_order_returns_404(auth_client):
    resp = auth_client.post("/api/orders/88888/cancel")
    assert resp.status_code == 404
