import pytest
from unittest.mock import MagicMock, patch
from docker.errors import ImageNotFound, DockerException

from app.services.execution_engine import DockerExecutionEngine
from app.models.grading import TestResult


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
    mock_client.containers.run.return_value = mock_container

    # Mock test function that passes
    def dummy_test(c):
        return True, [{"name": "Keyword Check", "passed": True, "details": "Found Connected"}], "Passed", "Connected"

    engine = DockerExecutionEngine(docker_client=mock_client)
    result = engine.run_sandboxed_container(
        image_name="student/dbconnector:latest",
        assignment_type="dbconnector",
        test_fn=dummy_test,
        extra_env={"DB_HOST": "localhost"}
    )

    # Verify resource caps
    run_kwargs = mock_client.containers.run.call_args[1]
    assert run_kwargs["mem_limit"] == "512m"
    assert run_kwargs["nano_cpus"] == 1_000_000_000
    assert run_kwargs["detach"] is True

    # Verify test result
    assert result.status == "PASS"
    assert len(result.assertions) >= 2  # Image Pull + Keyword Check

    # Verify guaranteed cleanup in finally block
    mock_container.remove.assert_called_once_with(force=True)


def test_guaranteed_cleanup_on_exception():
    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.images.pull.return_value = True

    mock_container = MagicMock()
    mock_client.containers.run.return_value = mock_container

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
    # Must still clean up container
    mock_container.remove.assert_called_once_with(force=True)
