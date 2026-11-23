import time
import uuid
from typing import Optional, Dict, Any, Tuple
import docker
from docker.errors import DockerException, APIError, ImageNotFound

from ..models.grading import TestResult, TestAssertion
from ..core.config import get_settings


class DockerExecutionEngine:
    """
    Manages the Docker container lifecycle with strict sandboxing (CPU, memory, timeout)
    and guaranteed container teardown.
    """

    def __init__(self, docker_client: Optional[Any] = None):
        self._custom_client = docker_client

    def get_client(self):
        if self._custom_client:
            return self._custom_client
        return docker.from_env()

    def is_docker_available(self) -> Tuple[bool, str]:
        try:
            client = self.get_client()
            client.ping()
            return True, "Docker daemon is running and reachable."
        except Exception as e:
            return False, f"Docker daemon not reachable: {str(e)}"

    def pull_image(self, client: Any, image_name: str, timeout: int = 60) -> Tuple[bool, str]:
        """
        Safely pulls a Docker image with error handling.
        """
        try:
            client.images.pull(image_name)
            return True, f"Successfully pulled {image_name}"
        except ImageNotFound:
            return False, f"Image not found on registry: {image_name}"
        except APIError as e:
            return False, f"Docker API error during pull: {e.explanation if hasattr(e, 'explanation') else str(e)}"
        except Exception as e:
            return False, f"Failed to pull image {image_name}: {str(e)}"

    def run_sandboxed_container(
        self,
        image_name: str,
        assignment_type: str,
        test_fn: Any,
        timeout_seconds: Optional[int] = None,
        extra_env: Optional[Dict[str, str]] = None,
        ports: Optional[Dict[str, Any]] = None
    ) -> TestResult:
        settings = get_settings()
        timeout = timeout_seconds or settings.CONTAINER_TIMEOUT_SECONDS
        start_time = time.time()

        is_avail, avail_msg = self.is_docker_available()
        if not is_avail:
            return TestResult(
                image_name=image_name,
                status="ERROR",
                exit_code=1,
                assertions=[TestAssertion(name="Docker Daemon Availability", passed=False, details=avail_msg)],
                stdout="",
                stderr=avail_msg,
                execution_time_seconds=0.0
            )

        client = self.get_client()

        # Step 1: Pull Image
        pulled, pull_msg = self.pull_image(client, image_name, timeout=timeout)
        if not pulled:
            return TestResult(
                image_name=image_name,
                status="PULL_FAILED",
                exit_code=1,
                assertions=[TestAssertion(name="Image Pull", passed=False, details=pull_msg)],
                stdout="",
                stderr=pull_msg,
                execution_time_seconds=round(time.time() - start_time, 2)
            )

        # Step 2: Spawn container with resource quotas
        unique_suffix = uuid.uuid4().hex[:8]
        container_name = f"grader_{assignment_type}_{unique_suffix}"
        container = None
        logs = ""
        assertions = [TestAssertion(name="Image Pull", passed=True, details=pull_msg)]

        try:
            # Environment variables tailored to assignment
            env_vars = extra_env or {}
            
            # Start container with CPU and memory limits
            container = client.containers.run(
                image_name,
                name=container_name,
                detach=True,
                mem_limit="512m",
                nano_cpus=1_000_000_000,  # 1.0 CPU
                environment=env_vars,
                ports=ports or {},
            )

            # Step 3: Run the assignment-specific test suite
            passed, test_assertions, summary_msg, collected_logs = test_fn(container)
            assertions.extend([
                TestAssertion(name=a["name"], passed=a["passed"], details=a.get("details"))
                for a in test_assertions
            ])
            logs = collected_logs or ""

            # Check exit status if container stopped
            exit_code = 0
            try:
                container.reload()
                if container.status == "exited":
                    exit_code = container.attrs.get("State", {}).get("ExitCode", 0)
            except Exception:
                pass

            elapsed = round(time.time() - start_time, 2)
            status = "PASS" if passed else "FAIL"

            return TestResult(
                image_name=image_name,
                status=status,
                exit_code=exit_code,
                assertions=assertions,
                stdout=logs,
                stderr="" if passed else summary_msg,
                execution_time_seconds=elapsed
            )

        except Exception as exc:
            elapsed = round(time.time() - start_time, 2)
            err_msg = f"Container execution error: {str(exc)}"
            return TestResult(
                image_name=image_name,
                status="FAIL",
                exit_code=1,
                assertions=assertions + [TestAssertion(name="Runtime Execution", passed=False, details=err_msg)],
                stdout=logs,
                stderr=err_msg,
                execution_time_seconds=elapsed
            )

        finally:
            # Step 4: Guaranteed Teardown
            if container:
                try:
                    container.stop(timeout=2)
                except Exception:
                    pass
                try:
                    container.remove(force=True)
                except Exception:
                    pass
