"""建议工单状态机与接口测试：全流程、非法迁移（连 msg 断言）、权限、效果落库。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session

from app.models import User
from app.services import suggestion_service as service
from tests.factories import database


def create(client, title="测试建议"):
    return client.post("/api/suggestions", json={
        "type": "menu_change", "title": title, "content": {"dish_id": 1, "action": "汰换"},
    }).json()["data"]


def test_full_closed_loop(client_with_data):
    client, _ = client_with_data
    suggestion = create(client)
    assert suggestion["status"] == "draft"
    sid = suggestion["id"]

    approved = client.post(f"/api/suggestions/{sid}/review",
                           json={"approve": True, "note": "同意"}).json()["data"]
    assert approved["status"] == "approved"
    assert approved["reviewed_by_name"] == "admin"

    executed = client.post(f"/api/suggestions/{sid}/execute",
                           json={"note": "已调整菜单"}).json()["data"]
    assert executed["status"] == "in_progress"
    assert executed["executed_at"]
    event_time = datetime.fromisoformat(executed["events"][-1]["created_at"])
    assert 0 <= (event_time - datetime.fromisoformat(executed["executed_at"])).total_seconds() < 10
    assert executed["events"][0]["from_label"] == "新建"

    evaluated = client.post(f"/api/suggestions/{sid}/evaluate",
                            json={"note": "观察两周"}).json()["data"]
    assert evaluated["status"] == "closed"
    assert evaluated["effect_count"] >= 4          # 满意度在空窗口可能缺省
    assert len(evaluated["effects"]) == evaluated["effect_count"]
    assert {e["metric"] for e in evaluated["effects"]} >= {"revenue", "orders", "waste_rate"}
    transitions = [(e["from"], e["to"]) for e in evaluated["events"]]
    assert ("in_progress", "evaluating") in transitions
    assert ("evaluating", "closed") in transitions


def test_reject_path(client_with_data):
    client, _ = client_with_data
    sid = create(client, "驳回测试")["id"]
    rejected = client.post(f"/api/suggestions/{sid}/review",
                           json={"approve": False, "note": "收益不足"}).json()["data"]
    assert rejected["status"] == "rejected"
    resp = client.post(f"/api/suggestions/{sid}/execute", json={"note": ""})
    assert resp.status_code == 400
    assert "状态不允许" in resp.json()["msg"]


def test_illegal_transition_msg(client_with_data):
    client, _ = client_with_data
    sid = create(client)["id"]
    resp = client.post(f"/api/suggestions/{sid}/execute", json={"note": ""})
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001
    assert resp.json()["msg"] == "状态不允许：当前待审批，无法执行"
    client.post(f"/api/suggestions/{sid}/review", json={"approve": True})
    again = client.post(f"/api/suggestions/{sid}/review", json={"approve": True})
    assert again.status_code == 400
    assert "无法采纳" in again.json()["msg"]


def test_viewer_forbidden_write_but_can_read(client_with_data):
    client, _ = client_with_data
    token = client.post("/api/auth/login",
                        json={"username": "viewer", "password": "Viewer@123"}).json()["data"]["token"]
    resp = client.post("/api/suggestions", json={"type": "other", "title": "越权测试"},
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["msg"] == "权限不足"
    listing = client.get("/api/suggestions", headers={"Authorization": f"Bearer {token}"})
    assert listing.status_code == 200


def test_missing_suggestion(client_with_data):
    client, _ = client_with_data
    resp = client.get("/api/suggestions/99999")
    assert resp.status_code == 404
    assert resp.json()["msg"] == "建议工单不存在"


def test_list_filter_by_status(client_with_data):
    client, _ = client_with_data
    create(client, "建议 A")
    sid = create(client, "建议 B")["id"]
    client.post(f"/api/suggestions/{sid}/review", json={"approve": True})
    approved = client.get("/api/suggestions", params={"status": "approved"}).json()["data"]
    assert approved["total"] == 1
    assert approved["items"][0]["title"] == "建议 B"


@settings(max_examples=18, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(steps=st.lists(st.sampled_from(["approve", "reject", "execute", "evaluate"]), max_size=10))
@example(steps=["approve", "execute", "evaluate", "evaluate"])
def test_status_sequence_matches_model(client_with_data, steps):
    # 夹具共享只读经营数据，每个生成用例创建独立工单。
    client, _ = client_with_data
    sid = create(client)["id"]
    path = f"/api/suggestions/{sid}"
    state, edges = "draft", [("new", "draft")]
    transitions = {("draft", "approve"): "approved", ("draft", "reject"): "rejected",
                   ("approved", "execute"): "in_progress", ("in_progress", "evaluate"): "closed"}
    for step in steps:
        is_review = step in ("approve", "reject")
        response = client.post(path + "/" + ("review" if is_review else step),
                               json={"approve": step == "approve"} if is_review else {})
        target = transitions.get((state, step))
        assert response.status_code == (200 if target else 400)
        if target:
            if step == "evaluate":
                edges.extend([(state, "evaluating"), ("evaluating", "closed")])
            else:
                edges.append((state, target))
            state = target
        current = client.get(path).json()["data"]
        assert current["status"] == state
        assert [(e["from"], e["to"]) for e in current["events"]] == edges


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(votes=st.lists(st.booleans(), min_size=2, max_size=6))
@example(votes=[True, False, True, False])
def test_competing_reviews_claim_only_one_transition(client_with_data, votes):
    client, _ = client_with_data
    path = f"/api/suggestions/{create(client)['id']}"
    with ThreadPoolExecutor(len(votes)) as pool:
        attempts = list(pool.map(lambda approve: client.post(path + "/review", json={"approve": approve}), votes))
    assert sorted(r.status_code for r in attempts) == [200] + [400] * (len(votes) - 1)
    winner = next(vote for vote, r in zip(votes, attempts, strict=True) if r.status_code == 200)
    current = client.get(path).json()["data"]
    assert current["status"] == ("approved" if winner else "rejected")
    assert [e["to"] for e in current["events"]] == ["draft", current["status"]]


@settings(max_examples=8, deadline=None)
@given(approve=st.booleans(), keep_loaded=st.booleans(), decision_before_read=st.booleans())
def test_concurrent_review_never_splits_header_and_events(approve, keep_loaded, decision_before_read):
    with TemporaryDirectory() as tmp:
        engine = database(Path(tmp) / "review.db")
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA journal_mode=WAL")
            with Session(engine) as db:
                user = User(username="测试", role="manager", password_hash="unused")
                db.add(user)
                db.flush()
                sid = service.create_suggestion(db, user, "other", "复核", {})["id"]
            original = service._username_map

            def decide():
                with Session(engine) as writer:
                    service.review(writer, sid, writer.get(User, 1), approve, "复核")

            def decide_after_read(db):
                with patch.object(service, "_username_map", original):
                    decide()
                return original(db)

            with Session(engine, expire_on_commit=False) as reader:
                loaded = service._get(reader, sid) if keep_loaded else None
                if decision_before_read:
                    decide()
                    record = service.detail(reader, sid)
                else:
                    with patch.object(service, "_username_map", decide_after_read):
                        record = service.detail(reader, sid)
                target = "approved" if approve else "rejected"
                assert record["status"] == record["events"][-1]["to"]
                assert record["status"] == (target if decision_before_read else "draft")
                current = service.detail(reader, sid)
                assert current["status"] == current["events"][-1]["to"] == target
                assert len(current["events"]) == 2
                assert loaded is None or loaded.status == target
        finally:
            engine.dispose()


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(ordinal=st.integers(1, 27))
@example(ordinal=14)
@example(ordinal=27)
def test_evaluation_without_two_complete_windows_rolls_back(client_with_data, ordinal):
    client, _ = client_with_data
    path = f"/api/suggestions/{create(client)['id']}"
    assert client.post(path + "/review", json={"approve": True}).status_code == 200
    before = client.post(path + "/execute", json={}).json()["data"]
    with patch("app.services.suggestion_service.data_max_date", return_value=date.fromordinal(ordinal)):
        response = client.post(path + "/evaluate", json={})
    assert response.status_code == 400 and "日期" in response.json()["msg"]
    assert client.get(path).json()["data"] == before
    assert client.post(path + "/evaluate", json={}).json()["data"]["status"] == "closed"
