from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from routes import deps, projects_crud
from services.creator_guide import GUIDE


@pytest.mark.asyncio
@pytest.mark.parametrize("super_admin", [False, True])
async def test_dashboard_orders_visible_projects_by_activity_before_limit(monkeypatch, super_admin):
    results = [{"id": "older-but-recently-saved"}, {"id": "recently-created"}]
    cursor = SimpleNamespace(to_list=AsyncMock(return_value=results))
    aggregate = Mock(return_value=cursor)
    monkeypatch.setattr(projects_crud, "db", SimpleNamespace(projects=SimpleNamespace(aggregate=aggregate)))
    user = {"role": "super_admin" if super_admin else "editor", "companyId": "company-a"}

    assert await projects_crud.list_projects(user) == results
    (pipeline,) = aggregate.call_args.args
    if not super_admin:
        assert pipeline[0] == {"$match": {"companyId": "company-a"}}
    else:
        assert "$match" not in pipeline[0]
    projection, sort, limit, hide_internal = pipeline[-4:]
    dates = projection["$project"]["_dashboardActivityAt"]["$ifNull"]
    assert [item["$convert"]["input"] for item in dates] == ["$updatedAt", "$createdAt"]
    assert all(item["$convert"]["to"] == "date" and item["$convert"]["onError"] is None for item in dates)
    assert len(projection["$project"]["course"]["slides"]["$slice"]) == 2
    assert projection["$project"]["course"]["slides"]["$slice"][-1] == 1
    assert sort == {"$sort": {"_dashboardActivityAt": -1, "id": 1}}
    assert limit == {"$limit": 500}
    assert hide_internal == {"$project": {"_dashboardActivityAt": 0}}
    cursor.to_list.assert_awaited_once_with(500)


@pytest.mark.asyncio
async def test_opening_unchanged_course_does_not_touch_recency_but_saving_does(monkeypatch):
    now = datetime(2026, 12, 22, 13, 0, tzinfo=timezone.utc)
    project = {
        "id": "old",
        "createdAt": "2026-11-01T09:00:00Z",
        "updatedAt": "2026-11-01T09:00:00Z",
        "course": {"metadata": {"title": "Original"}, "slides": []},
    }
    user = {"role": "editor", "companyId": "company-a"}
    write = AsyncMock()
    monkeypatch.setattr(projects_crud, "load_authorized_project", AsyncMock(return_value=project))
    monkeypatch.setattr(deps, "db", SimpleNamespace(projects=SimpleNamespace(update_one=write)))
    monkeypatch.setattr(deps, "now_utc", lambda: now)

    assert await projects_crud.get_project("old", user) == project
    write.assert_not_awaited()

    edited = {"metadata": {"title": "Revisado"}, "slides": []}
    assert await projects_crud.save_course("old", edited, user) == {"message": "Course saved"}
    write.assert_awaited_once_with(
        {"id": "old"},
        {"$set": {"course": edited, "updatedAt": now.isoformat()}},
    )


def test_tutor_explains_saved_recency_and_preserves_date_filter():
    topic = next(topic for topic in GUIDE if topic["id"] == "dashboard-recent-projects")
    text = " ".join(topic["steps"])
    assert topic["target"] == "dashboard"
    assert all(word in text for word in ("salvar", "recentemente", "Criados", "criação", "créditos"))
