"""登录鉴权接口测试。"""

from pathlib import Path

import allure
import pytest
import yaml

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "auth_cases.yaml"
with open(DATA_FILE, encoding="utf-8") as f:
    AUTH_CASES = yaml.safe_load(f)


@allure.feature("用户鉴权")
@allure.story("登录接口正反向校验")
@pytest.mark.parametrize("case", AUTH_CASES, ids=[c["id"] for c in AUTH_CASES])
def test_login_cases(client, case):
    resp = client.post("/api/auth/login", json=case["payload"])
    assert resp.status_code == case["expect_status"]

    if case["expect_token"]:
        body = resp.json()
        assert body.get("token")
        assert isinstance(body.get("user_id"), int)
    else:
        assert "token" not in resp.json()
