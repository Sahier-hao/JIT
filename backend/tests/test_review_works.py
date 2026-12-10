"""个人审查工作单的服务端持久化、账号隔离与乐观并发。"""
import pytest
from fastapi.testclient import TestClient

from jit_baseline.api import create_app
from jit_baseline.catalog_storage import CatalogStorage

PASSWORD = 'test-review-pw'
KEY = 'owner/repository#1'


def _work(key, scratch="", revision=0):
    owner, rest = key.split("/", 1)
    name, number = rest.rsplit("#", 1)
    return {
        "key": key, "owner": owner, "name": name, "number": int(number),
        "latestSnapshotId": "snapshot-1", "viewedSnapshotId": "snapshot-1",
        "remoteState": "open", "checkedAt": "2026-12-09T00:00:00Z", "checkError": "",
        "interest": "active", "revision": revision, "savedAt": "",
        "rounds": {
            "snapshot-1": {
                "source": {"snapshotId": "snapshot-1"},
                "progress": {}, "questions": [], "currentFile": "", "scratch": scratch,
                "conclusion": None,
            },
        },
    }


@pytest.fixture
def client(tmp_path):
    store = CatalogStorage(tmp_path / "catalog.sqlite3")
    store.initialize()
    app = create_app(tmp_path / "missing", database=store.path,
                     artifact_root=tmp_path / "artifacts")
    with TestClient(app) as value:
        yield value


def _register(client, username):
    assert client.post("/api/user/register",
                       json={"username": username, "password": PASSWORD}).status_code == 201
    return client.get("/api/user/session").json()


def test_work_is_scoped_to_the_authenticated_account(client):
    _register(client, "reviewer-a")
    saved = client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 0, "work": _work(KEY, "A 的笔记"),
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1
    listed = client.get("/api/v1/user/review-works").json()["works"]
    assert [item["key"] for item in listed] == [KEY]
    assert listed[0]["work"]["rounds"]["snapshot-1"]["scratch"] == "A 的笔记"

    client.post("/api/user/logout")
    _register(client, "reviewer-b")
    assert client.get("/api/v1/user/review-works").json()["works"] == []
    assert client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 0, "work": _work(KEY, "B 的笔记"),
    }).status_code == 200
    assert client.get("/api/v1/user/review-works").json()["works"][0]["work"]["rounds"]["snapshot-1"]["scratch"] == "B 的笔记"

    client.post("/api/user/logout")
    assert client.post("/api/user/login",
                       json={"username": "reviewer-a", "password": PASSWORD}).status_code == 200
    assert client.get("/api/v1/user/review-works").json()["works"][0]["work"]["rounds"]["snapshot-1"]["scratch"] == "A 的笔记"


def test_stale_revision_is_rejected_without_overwriting(client):
    _register(client, "reviewer")
    assert client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 0, "work": _work(KEY, "first"),
    }).status_code == 200
    second = client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 1, "work": _work(KEY, "second", revision=1),
    })
    assert second.status_code == 200 and second.json()["revision"] == 2
    stale = client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 1, "work": _work(KEY, "stale", revision=1),
    })
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "REVIEW_WORK_CONFLICT"
    current = client.get("/api/v1/user/review-works").json()["works"][0]
    assert current["revision"] == 2
    assert current["work"]["rounds"]["snapshot-1"]["scratch"] == "second"


def test_import_is_explicit_and_never_overwrites(client):
    _register(client, "reviewer")
    body = {"works": [{"key": KEY, "work": _work(KEY, "imported")}]}
    first = client.post("/api/v1/user/review-works/import", json=body)
    assert first.status_code == 200, first.text
    assert first.json()["created"][0]["key"] == KEY
    assert client.get("/api/v1/user/review-works").json()["works"][0]["work"]["rounds"]["snapshot-1"]["scratch"] == "imported"

    changed = client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 1, "work": _work(KEY, "edited", revision=1),
    })
    assert changed.status_code == 200
    again = client.post("/api/v1/user/review-works/import", json=body)
    assert again.status_code == 200
    assert again.json()["created"] == []
    assert again.json()["skipped"][0]["key"] == KEY
    assert client.get("/api/v1/user/review-works").json()["works"][0]["work"]["rounds"]["snapshot-1"]["scratch"] == "edited"


def test_reminder_reads_are_per_account(client):
    _register(client, "reviewer-a")
    marked = client.put("/api/v1/user/reminder-reads", json={"eventIds": ["e1", "e2"]})
    assert marked.status_code == 200
    assert set(marked.json()["eventIds"]) == {"e1", "e2"}
    client.post("/api/user/logout")
    _register(client, "reviewer-b")
    assert client.get("/api/v1/user/reminder-reads").json()["eventIds"] == []
    client.put("/api/v1/user/reminder-reads", json={"eventIds": ["e3"]})
    assert client.get("/api/v1/user/reminder-reads").json()["eventIds"] == ["e3"]


@pytest.mark.parametrize("mutate,status", [
    (lambda value: value.update(key="other/repo#1"), 422),
    (lambda value: value["rounds"]["snapshot-1"].update(scratch="x" * 200_001), 422),
    (lambda value: value.update(latestSnapshotId="missing"), 422),
])
def test_invalid_work_is_rejected(client, mutate, status):
    _register(client, "reviewer")
    value = _work(KEY)
    mutate(value)
    response = client.put("/api/v1/user/review-works", json={
        "key": KEY, "expectedRevision": 0, "work": value,
    })
    assert response.status_code == status
    assert client.get("/api/v1/user/review-works").json()["works"] == []


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/v1/user/review-works").status_code == 401
    assert client.put("/api/v1/user/review-works", json={}).status_code == 401
    assert client.get("/api/v1/user/reminder-reads").status_code == 401
