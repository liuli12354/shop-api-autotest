"""商品查询与详情接口测试。"""

from pathlib import Path

import allure
import pytest
import yaml

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "product_cases.yaml"
with open(DATA_FILE, encoding="utf-8") as f:
    PRODUCT_DATA = yaml.safe_load(f)


@allure.feature("商品模块")
@allure.story("分页与关键词检索")
@pytest.mark.parametrize(
    "case",
    PRODUCT_DATA["list_cases"],
    ids=[c["id"] for c in PRODUCT_DATA["list_cases"]],
)
def test_list_products(client, case):
    resp = client.get("/api/products", params=case["params"])
    assert resp.status_code == case["expect_status"]

    if case["expect_status"] == 200:
        body = resp.json()
        assert body["total"] == case["expect_total"]
        assert len(body["items"]) == case["expect_len"]


@allure.feature("商品模块")
@allure.story("商品详情查询")
@pytest.mark.parametrize(
    "case",
    PRODUCT_DATA["detail_cases"],
    ids=[c["id"] for c in PRODUCT_DATA["detail_cases"]],
)
def test_get_product_detail(client, case):
    resp = client.get(f"/api/products/{case['product_id']}")
    assert resp.status_code == case["expect_status"]

    if case["expect_status"] == 200:
        assert resp.json()["name"] == case["expect_name"]
