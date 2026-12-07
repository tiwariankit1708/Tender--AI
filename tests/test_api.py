"""Tests for job-based evaluation & jobs API endpoints (Day 12)."""

import sys
import tempfile
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

import app.routers.evaluate as evaluation_module
from app.core.deps import get_job_store, get_pipeline
from app.main import app
from app.schemas.pipeline import Criterion, JobState
from app.services.job_store import JobStore


class InstantPipeline:
    def __init__(self, store: JobStore):
        self.store = store

    async def run(self, job_id: str) -> None:
        job = self.store.get(job_id)
        job.criteria = [
            Criterion(id="C1", category="eligibility", requirement="Turnover")
        ]
        job.state = JobState.DONE
        self.store.save(job)


def make_client(tmp_path: Path, monkeypatch, exists: bool = True) -> TestClient:
    store = JobStore(tmp_path)
    app.dependency_overrides[get_job_store] = lambda: store
    app.dependency_overrides[get_pipeline] = lambda: InstantPipeline(store)
    monkeypatch.setattr(
        evaluation_module, "document_exists", lambda doc_id, doc_type: exists
    )
    return TestClient(app)


def test_start_and_poll(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    try:
        r = client.post("/evaluate/T1", json={"bidder_id": "B1"})
        assert r.status_code == 202
        job_id = r.json()["job_id"]

        p = client.get(f"/jobs/{job_id}").json()
        assert p["state"] == "done" and p["total"] == 1

        res = client.get(f"/jobs/{job_id}/results").json()
        assert res["results"][0]["criterion_id"] == "C1"
    finally:
        app.dependency_overrides.clear()


def test_unknown_documents_return_404(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, exists=False)
    try:
        assert (
            client.post("/evaluate/NOPE", json={"bidder_id": "B1"}).status_code
            == 404
        )
    finally:
        app.dependency_overrides.clear()


def test_missing_body_is_422_and_unknown_job_is_404(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    try:
        assert client.post("/evaluate/T1", json={}).status_code == 422
        assert client.get("/jobs/doesnotexist").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_resume_of_finished_job_is_409(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    try:
        job_id = client.post("/evaluate/T1", json={"bidder_id": "B1"}).json()[
            "job_id"
        ]
        assert client.post(f"/jobs/{job_id}/resume").status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_duplicate_start_returns_existing_job(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    existing = store.create("T1", "B1")
    existing.state = JobState.PAUSED
    store.save(existing)

    app.dependency_overrides[get_job_store] = lambda: store
    app.dependency_overrides[get_pipeline] = lambda: InstantPipeline(store)
    monkeypatch.setattr(
        evaluation_module, "document_exists", lambda doc_id, doc_type: True
    )
    client = TestClient(app)
    try:
        r = client.post("/evaluate/T1", json={"bidder_id": "B1"})
        assert r.status_code == 202
        data = r.json()
        assert data["job_id"] == existing.job_id
        assert data["already_exists"] is True
        assert data["state"] == "paused"
    finally:
        app.dependency_overrides.clear()


def test_orphan_recovery_and_resume_paused_job(tmp_path, monkeypatch):
    store = JobStore(tmp_path)
    orphan = store.create("T1", "B1")
    orphan.state = JobState.RUNNING
    store.save(orphan)

    assert store.mark_orphans_paused() == 1
    assert store.get(orphan.job_id).state == JobState.PAUSED

    app.dependency_overrides[get_job_store] = lambda: store
    app.dependency_overrides[get_pipeline] = lambda: InstantPipeline(store)
    client = TestClient(app)
    try:
        r = client.post(f"/jobs/{orphan.job_id}/resume")
        assert r.status_code == 202
        jobs_list = client.get("/jobs").json()
        assert len(jobs_list) == 1
        assert jobs_list[0]["state"] == "done"
    finally:
        app.dependency_overrides.clear()


if __name__ == "__main__":
    class _SimpleMonkeypatch:
        def __init__(self):
            self._undo = []

        def setattr(self, target, name, value):
            old = getattr(target, name)
            setattr(target, name, value)
            self._undo.append((target, name, old))

        def undo(self):
            for target, name, old in reversed(self._undo):
                setattr(target, name, old)

    for fn in (
        test_start_and_poll,
        test_unknown_documents_return_404,
        test_missing_body_is_422_and_unknown_job_is_404,
        test_resume_of_finished_job_is_409,
        test_duplicate_start_returns_existing_job,
        test_orphan_recovery_and_resume_paused_job,
    ):
        mp = _SimpleMonkeypatch()
        try:
            with tempfile.TemporaryDirectory() as td:
                fn(Path(td), mp)
                print(f"PASS: {fn.__name__}")
        finally:
            mp.undo()
