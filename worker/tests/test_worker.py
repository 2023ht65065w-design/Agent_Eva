import pytest

from agent_eva_worker.agent import Worker, collect_host_metadata


class Resp:
    def __init__(self, data=None):
        self.data = data or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class Fake:
    def __init__(self):
        self.headers = {}
        self.calls = []
        self.next_task = None

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return Resp({"status": "ok"})

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return Resp({"task": self.next_task})


def test_workspace_boundary(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    worker = Worker("http://localhost:8765", "t", "worker", "Worker", [str(root)], Fake())
    assert worker.allowed_workspace(str(root / "project")).is_relative_to(root)
    with pytest.raises(ValueError):
        worker.allowed_workspace(str(outside))


def test_missing_workspace_root_rejected(tmp_path):
    worker = Worker("http://localhost:8765", "t", roots=[str(tmp_path / "missing")])
    with pytest.raises(ValueError):
        worker.validate_config()


def test_register_and_empty_poll_includes_host_metadata(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    fake = Fake()
    worker = Worker("http://localhost:8765", "t", "hp-local", "HP Local", [str(root)], fake)
    worker.register()
    assert worker.poll_once() is None
    assert len(fake.calls) == 2
    registration = fake.calls[0][2]["json"]
    assert registration["worker_id"] == "hp-local"
    assert registration["metadata"]["system"]
    assert "available_tools" in registration["metadata"]


def test_ping_task_is_reported_with_worker_identity(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    fake = Fake()
    fake.next_task = {"task_id": "task-1", "task_type": "ping", "workspace": str(root / "project")}
    worker = Worker("http://localhost:8765", "t", "hp-local", "HP Local", [str(root)], fake)
    result = worker.poll_once()
    assert result["status"] == "completed"
    assert result["result"]["message"] == "pong"
    submitted = fake.calls[-1][2]["json"]
    assert submitted["worker_id"] == "hp-local"
    assert submitted["result"]["workspace_validated"] is True


def test_outside_workspace_ping_fails_closed(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    fake = Fake()
    fake.next_task = {"task_id": "task-2", "task_type": "ping", "workspace": str(outside)}
    worker = Worker("http://localhost:8765", "t", "hp-local", "HP Local", [str(root)], fake)
    result = worker.poll_once()
    assert result["status"] == "failed"
    assert "outside configured worker roots" in result["result"]["error"]


def test_metadata_is_json_compatible():
    metadata = collect_host_metadata()
    assert metadata["system"]
    assert metadata["python_version"]
    assert isinstance(metadata["available_tools"], dict)
