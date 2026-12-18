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



def test_capability_metadata_includes_resources_and_gpu(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    metadata = collect_host_metadata(str(root))
    assert metadata["capabilities_version"] == 1
    assert "memory_available_bytes" in metadata
    assert "cpu_load_normalized" in metadata
    assert "disk" in metadata
    assert "gpu" in metadata
    assert metadata["disk"]["free_bytes"] > 0


def test_heartbeat_sends_refreshed_capability_metadata(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    fake = Fake()
    worker = Worker("http://localhost:8765", "t", "hp-local", "HP Local", [str(root)], fake)
    worker.heartbeat()
    call = fake.calls[-1]
    assert call[0] == "POST"
    assert call[2]["json"]["metadata"]["capabilities_version"] == 1


def test_heartbeat_validates_mapped_workspace_paths(tmp_path):
    root = tmp_path / "workspace-root"
    project_dir = root / "demo"
    project_dir.mkdir(parents=True)
    fake = Fake()
    fake.post = lambda url, **kwargs: Resp({
        "status": "online",
        "workspace_checks": [{"project_id": "demo", "workspace": str(project_dir)}]
    })
    worker = Worker("http://localhost:8765", "t", "hp-local", "HP Local", [str(root)], fake)
    worker.heartbeat()
    assert worker._workspace_validation["demo"]["exists"] is True
    assert worker._workspace_validation["demo"]["accessible"] is True


def test_m43_worker_applies_only_new_files_and_never_overwrites(tmp_path):
    from agent_eva_worker.agent import Worker

    class Response:
        def __init__(self, body=None): self.body = body or {}
        def raise_for_status(self): pass
        def json(self): return self.body

    class Session:
        def __init__(self):
            self.posts = []
            self.headers = {}
        def get(self, *args, **kwargs):
            return Response({'change': {
                'change_set_id': 'change-1', 'workspace': str(tmp_path),
                'files': [{'path': 'src/generated.cpp', 'content': 'int generated() { return 1; }'}]
            }})
        def post(self, *args, **kwargs):
            self.posts.append(kwargs.get('json'))
            return Response()

    session = Session()
    worker = Worker(server_url='http://localhost', token='secret', worker_id='w1',
                    roots=[str(tmp_path)], session=session)
    result = worker.apply_approved_change_once()
    assert result['status'] == 'applied'
    target = tmp_path / 'src/generated.cpp'
    assert target.read_text() == 'int generated() { return 1; }'
    assert session.posts[0]['result']['commands_executed'] is False

    class ExistingSession(Session):
        def get(self, *args, **kwargs):
            return Response({'change': {
                'change_set_id': 'change-2', 'workspace': str(tmp_path),
                'files': [{'path': 'src/generated.cpp', 'content': 'overwrite'}]
            }})
    existing = Worker(server_url='http://localhost', token='secret', worker_id='w1',
                      roots=[str(tmp_path)], session=ExistingSession())
    failed = existing.apply_approved_change_once()
    assert failed['status'] == 'failed'
    assert target.read_text() == 'int generated() { return 1; }'
