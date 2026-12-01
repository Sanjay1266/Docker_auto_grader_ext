import pytest
from unittest.mock import MagicMock
from docker.errors import ImageNotFound, DockerException, APIError

from app.services.execution_engine import DockerExecutionEngine
from app.services.test_runner import TestRunner


def test_docker_daemon_offline():
    mock_client = MagicMock()
    mock_client.ping.side_effect = DockerException("Cannot connect to the Docker daemon")

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="test/image:latest",
        assignment_type="dbconnector",
        test_fn=lambda c: (True, [], "ok", "")
    )

    assert result.status == "ERROR"
    assert "Docker daemon not reachable" in result.stderr


def test_image_pull_failure():
    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.images.pull.side_effect = ImageNotFound("Repository not found")

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="student/missing:latest",
        assignment_type="dbconnector",
        test_fn=lambda c: (True, [], "ok", "")
    )

    assert result.status == "PULL_FAILED"
    assert "not found" in result.stderr.lower()


def test_sandboxed_execution_success_and_cleanup():
    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.images.pull.return_value = True

    mock_container = MagicMock()
    mock_container.status = "running"
    mock_container.logs.return_value = b"Connected to Database successfully\n"
    mock_container.attrs = {
        "Config": {"Entrypoint": ["python"], "Cmd": ["app.py"]},
        "NetworkSettings": {"Ports": {"8080/tcp": [{"HostPort": "55123"}]}},
        "State": {"ExitCode": 0},
    }
    exec_res = MagicMock()
    exec_res.exit_code = 0
    exec_res.output = b"env ok"
    mock_container.exec_run.return_value = exec_res
    mock_client.containers.create.return_value = mock_container

    def dummy_test(c):
        c.exec_run("env")
        return True, [{"name": "Keyword Check", "passed": True, "details": "Found Connected"}], "Passed", "Connected"

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="student/dbconnector:latest",
        assignment_type="dbconnector",
        test_fn=dummy_test,
        extra_env={"DB_HOST": "localhost"}
    )

    # Verify resource caps on create()
    create_kwargs = mock_client.containers.create.call_args[1]
    assert create_kwargs["mem_limit"] == "512m"
    assert create_kwargs["nano_cpus"] == 1_000_000_000
    assert create_kwargs["detach"] is True
    mock_container.start.assert_called_once()

    # Verify runtime metadata and executed commands captured
    assert result.status == "PASS"
    assert result.container_cmd == "python app.py"
    assert result.assigned_ports == {"8080/tcp": "55123"}
    assert len(result.commands_executed) == 1
    assert result.commands_executed[0].command == "env"
    assert result.commands_executed[0].exit_code == 0
    assert len(result.assertions) >= 2  # Image Pull + Keyword Check

    # Verify guaranteed cleanup in finally block
    mock_container.remove.assert_called_once_with(force=True)


def test_guaranteed_cleanup_on_start_failure():
    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.images.pull.return_value = True

    mock_container = MagicMock()
    mock_container.start.side_effect = APIError("port is already allocated")
    mock_client.containers.create.return_value = mock_container

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="student/ipfs:latest",
        assignment_type="ipfs",
        test_fn=lambda c: (True, [], "ok", "")
    )

    assert result.status == "FAIL"
    assert "port is already allocated" in result.stderr
    # Even when start() fails, container must still be removed so no orphan stays behind
    mock_container.remove.assert_called_once_with(force=True)


def test_guaranteed_cleanup_on_exception():
    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.images.pull.return_value = True

    mock_container = MagicMock()
    mock_container.attrs = {}
    mock_client.containers.create.return_value = mock_container

    def failing_test(c):
        raise RuntimeError("Unexpected failure during test inspection")

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="student/crasher:latest",
        assignment_type="ipfs",
        test_fn=failing_test
    )

    assert result.status == "FAIL"
    assert "Unexpected failure" in result.stderr
    mock_container.remove.assert_called_once_with(force=True)


def test_runner_uses_ephemeral_ports_for_concurrency():
    mock_engine = MagicMock()
    runner = TestRunner(execution_engine=mock_engine)

    runner.run_assignment_test("u/ipfs:latest", "ipfs")
    ipfs_ports = mock_engine.run_sandboxed_container.call_args[1]["ports"]
    assert ipfs_ports == {"4001/tcp": None, "5001/tcp": None, "8080/tcp": None}

    runner.run_assignment_test("u/db:latest", "dbconnector")
    db_ports = mock_engine.run_sandboxed_container.call_args[1]["ports"]
    assert db_ports == {"8080/tcp": None}

    runner.run_assignment_test("u/scraper:latest", "webscraper")
    scraper_ports = mock_engine.run_sandboxed_container.call_args[1]["ports"]
    assert scraper_ports == {"8080/tcp": None}
