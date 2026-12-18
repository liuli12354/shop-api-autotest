"""Pytest 公共配置：自动拉起本地被测服务、每条用例前重置状态、提供登录客户端与数据库检查器。"""

import logging
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest
import requests
import yaml

from core.client import APIClient
from core.db_checker import DBChecker

ROOT_DIR = Path(__file__).resolve().parent.parent


def _setup_logging() -> None:
    log_dir = ROOT_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    logger = logging.getLogger("shop_autotest")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        fh = logging.FileHandler(log_dir / "autotest.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)


_setup_logging()


@pytest.fixture(scope="session")
def settings() -> dict:
    with open(ROOT_DIR / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="session", autouse=True)
def mock_server(settings):
    """整个测试会话拉起一次本地 uvicorn 服务，结束后自动关闭。"""
    parsed = urlparse(settings["base_url"])
    host = parsed.hostname or "127.0.0.1"
    port = str(parsed.port or 8000)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "mock_shop.app:app", "--host", host, "--port", port],
        cwd=str(ROOT_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    health_url = f"{settings['base_url'].rstrip('/')}/health"
    deadline = time.time() + 12
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            err = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            raise RuntimeError(f"模拟服务提前退出: {err}")
        try:
            if requests.get(health_url, timeout=1).status_code == 200:
                ready = True
                break
        except requests.RequestException:
            time.sleep(0.2)

    if not ready:
        proc.terminate()
        raise RuntimeError("模拟服务在 12 秒内未就绪")

    yield
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.fixture(scope="function", autouse=True)
def reset_state(settings):
    """每条用例前重置数据库与登录态，避免库存和订单数据串扰。"""
    resp = requests.post(f"{settings['base_url'].rstrip('/')}/api/test/reset", timeout=5)
    assert resp.status_code == 200


@pytest.fixture(scope="function")
def client(settings):
    c = APIClient(
        base_url=settings["base_url"],
        timeout=settings["timeout"],
        max_retries=settings["max_retries"],
    )
    yield c
    c.close()


def _login_client(settings: dict, username: str, password: str) -> APIClient:
    c = APIClient(
        base_url=settings["base_url"],
        timeout=settings["timeout"],
        max_retries=settings["max_retries"],
    )
    resp = c.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, f"前置登录失败: {resp.text}"
    c.set_token(resp.json()["token"])
    return c


@pytest.fixture(scope="function")
def auth_client(settings):
    c = _login_client(settings, "zhangsan", "123456")
    yield c
    c.close()


@pytest.fixture(scope="function")
def other_auth_client(settings):
    c = _login_client(settings, "lisi", "abcdef")
    yield c
    c.close()


@pytest.fixture(scope="session")
def db_checker(settings) -> DBChecker:
    return DBChecker(ROOT_DIR / settings["db_path"])
