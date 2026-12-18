# shop-api-autotest — 电商核心业务接口自动化测试框架

围绕登录鉴权、商品查询、下单扣库存、订单查询与取消等核心链路搭建的分层接口自动化测试项目。使用本地极简 FastAPI + SQLite 模拟电商后端，重点验证**接口返回断言与数据库落库状态的一致性**，可直接一键在本地或 GitHub Actions 中运行。

## 功能与测试覆盖

- **数据驱动分层**：测试数据（YAML）与请求封装、断言脚本解耦，新增正反向用例无需修改测试代码
- **鉴权与会话封装**：`APIClient` 统一处理 `base_url`、Bearer Token 注入、请求/响应日志落盘及瞬时 502/503/504 重试
- **接口 + 数据库双端校验**：下单、幂等重试、越权拦截、取消订单回滚库存后，直接查询 SQLite 核对 `products.stock` 与 `orders` 表记录
- **状态隔离**：通过 `session` 级 fixture 自动拉起/关闭本地服务，`function` 级 fixture 每条用例前重置数据库，避免用例间数据串扰
- **报告与 CI**：支持生成单文件 HTML 报告和 Allure 结果目录，配置 GitHub Actions 自动回归

## 用例统计（本地实测）

当前共 **54 条**自动化测试用例（实测 `pytest -v` 全部通过，耗时约 5.4s）：

| 测试文件 | 覆盖范围 | 用例数 |
| :--- | :--- | :---: |
| `tests/test_auth.py` | 正常登录、空白裁剪、错密码、空字段、超长输入、SQL 注入特征串、缺参 | 12 |
| `tests/test_product.py` | 分页边界、关键词检索、非法参数、商品详情与不存在 ID | 14 |
| `tests/test_order_flow.py` | 下单库存扣减、边界/超库存/缺货、未登录与伪造 Token、幂等键防重、越权查/删、取消回滚库存 | 28 |

## 快速开始（Windows PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 一键运行全量测试并生成 HTML 报告与 Allure 结果
pytest -v --html=report.html --self-contained-html --alluredir=allure-results
```

如需单独启动模拟后端查看 Swagger 文档：

```powershell
uvicorn mock_shop.app:app --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000/docs
```

## 目录结构

```text
shop-api-autotest/
├── mock_shop/
│   ├── db.py                  # SQLite 建表与测试重置数据
│   └── app.py                 # 模拟电商服务（登录、商品、下单、查询、取消）
├── config/
│   └── settings.yaml          # 接口地址、超时与数据库路径配置
├── data/
│   ├── auth_cases.yaml        # 登录正反向数据
│   ├── product_cases.yaml     # 商品分页与详情数据
│   └── order_cases.yaml       # 下单边界与库存扣减数据
├── core/
│   ├── client.py              # Requests 封装（Token、日志、重试）
│   └── db_checker.py          # SQLite 直查断言工具
├── tests/
│   ├── conftest.py            # 服务启停、状态重置与登录 fixture
│   ├── test_auth.py
│   ├── test_product.py
│   └── test_order_flow.py
├── .github/workflows/ci.yml   # GitHub Actions 自动回归配置
└── pytest.ini
```

## 设计说明

1. **库存扣减事务**：模拟后端在下单与取消订单时显式使用 `BEGIN IMMEDIATE` 写锁事务，保证校验库存、扣减库存与写入订单原子执行。
2. **幂等防重**：`orders` 表对 `(user_id, idempotency_key)` 建唯一约束，同一 `Idempotency-Key` 重复请求直接返回原订单且不重复扣减库存。
3. **测试隔离**：每条用例运行前调用 `/api/test/reset` 重置表数据与自增序列，确保任意顺序或单独执行单条用例都能稳定通过。
