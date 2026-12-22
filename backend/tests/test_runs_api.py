"""预测与优化接口集成测试：机制、权限、确定性、约束。"""
from datetime import date, datetime, time

from sqlalchemy import select, update

from app.models import OperationLog, Order, OrderItem, WasteRecord


def audit_targets(engine, action):
    with engine.connect() as conn:
        return conn.scalars(select(OperationLog.target).where(OperationLog.action == action)
                            .order_by(OperationLog.id)).all()


def test_forecast_single_dish(client_with_long_data):
    client, engine = client_with_long_data
    resp = client.post("/api/forecast/runs", json={"dish_id": 1, "horizon": 14})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["run_id"] >= 1
    assert data["metrics"]["chosen"]["mae"] is not None
    assert data["metrics"]["seasonal_naive"]["mae"] is not None
    run_id = data["run_id"]
    detail = client.get(f"/api/forecast/runs/{run_id}").json()["data"]
    assert len(detail["series"]) == 3                 # 三个时段
    assert all(len(s["points"]) == 14 for s in detail["series"])
    assert all("actual" in p and "lower" in p for s in detail["series"] for p in s["points"])
    assert client.get("/api/forecast/runs").json()["data"][0]["id"] == run_id
    assert audit_targets(engine, "forecast.run") == [f"forecast_run:{run_id}"]


def test_forecast_insufficient_span(client_with_data):
    client, _ = client_with_data
    resp = client.post("/api/forecast/runs", json={"horizon": 14})
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001
    assert "数据跨度不足" in resp.json()["msg"]


def test_future_sales_cannot_change_fixed_origin_predictions(client_with_long_data):
    client, engine = client_with_long_data
    params = {"dish_id": 1, "horizon": 14}

    def forecast():
        response = client.post("/api/forecast/runs", json=params)
        assert response.status_code == 200
        run = response.json()["data"]
        return client.get(f"/api/forecast/runs/{run['run_id']}").json()["data"]

    before = forecast()
    first_day = date.fromisoformat(before["target_start"])
    held_out = select(Order.id).where(Order.dining_time >= datetime.combine(first_day, time.min))
    with engine.begin() as conn:
        conn.execute(update(OrderItem).where(OrderItem.order_id.in_(held_out))
                     .values(quantity=OrderItem.quantity + 100))
        conn.execute(update(WasteRecord).where(WasteRecord.date >= first_day)
                     .values(wasted_qty=WasteRecord.wasted_qty + 100))
    after = forecast()
    assert before["params"]["prep_suggestions"] == after["params"]["prep_suggestions"]
    assert before["mae"] != after["mae"]
    for old, new in zip(before["series"], after["series"], strict=True):
        for a, b in zip(old["points"], new["points"], strict=True):
            for field in ("date", "predicted", "lower", "upper"):
                assert a[field] == b[field]


def test_forecast_requires_manager(client_with_long_data):
    client, _ = client_with_long_data
    token = client.post("/api/auth/login",
                        json={"username": "viewer", "password": "Viewer@123"}).json()["data"]["token"]
    resp = client.post("/api/forecast/runs", json={"dish_id": 1},
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["code"] == 2002
    assert resp.json()["msg"] == "权限不足"


def test_forecast_missing_dish(client_with_long_data):
    client, _ = client_with_long_data
    resp = client.post("/api/forecast/runs", json={"dish_id": 99999})
    assert resp.status_code == 404
    assert resp.json()["msg"] == "菜品不存在"


def test_optimization_run_and_determinism(client_with_data):
    client, engine = client_with_data
    a = client.post("/api/optimization/runs", json={}).json()["data"]
    assert sum(a["counts"].values()) == 120
    assert len(a["dishes"]) == 120
    assert {d["action"] for d in a["dishes"]} <= {"推广", "保留", "汰换"}
    b = client.post("/api/optimization/runs", json={}).json()["data"]
    assert a["dishes"] == b["dishes"]                 # 固定输入完全可复现
    detail = client.get(f"/api/optimization/runs/{a['run_id']}").json()["data"]
    assert detail["counts"] == a["counts"]
    assert audit_targets(engine, "optimization.run") == [f"optimization_run:{r['run_id']}" for r in (a, b)]


def test_optimization_protected_not_removed(client_with_data):
    client, _ = client_with_data
    first = client.post("/api/optimization/runs", json={}).json()["data"]
    lowest = min(first["dishes"], key=lambda d: d["score"])["dish_id"]
    second = client.post("/api/optimization/runs", json={"protected": [lowest]}).json()["data"]
    target = next(d for d in second["dishes"] if d["dish_id"] == lowest)
    assert target["action"] != "汰换"


def test_optimization_invalid_period(client_with_data):
    client, _ = client_with_data
    resp = client.post("/api/optimization/runs", json={"period_days": 3})
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001
    assert "参数校验失败" in resp.json()["msg"]
