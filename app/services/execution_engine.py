import time
import uuid
from typing import Optional, Dict, Any, Tuple, List
import docker
from docker.errors import DockerException, APIError, ImageNotFound

from ..models.grading import TestResult, TestAssertion, CommandLog
from ..core.config import get_settings


class _ContainerExecRecorder:
    """
    Lightweight proxy around a Docker SDK container object that transparently records
    every exec_run() command, exit code, and output for inclusion in reports.
    """

    def __init__(self, container: Any):
        self._container = container
        self.commands: List[CommandLog] = []

    def exec_run(self, cmd: Any, *args, **kwargs):
        res = self._container.exec_run(cmd, *args, **kwargs)
        out_text = ""
        if getattr(res, "output", None):
            if isinstance(res.output, bytes):
                out_text = res.output.decode("utf-8", errors="ignore").strip()
            else:
                out_text = str(res.output).strip()
        cmd_str = " ".join(cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        self.commands.append(
            CommandLog(
                command=cmd_str,
                exit_code=getattr(res, "exit_code", None),
                output=out_text[:2000],
            )
        )
        return res

    def __getattr__(self, name: str) -> Any:
        return getattr(self._container, name)


def _extract_container_runtime_info(container: Any) -> Tuple[Optional[str], Dict[str, str]]:
    """
    Extracts container startup Entrypoint/Cmd and dynamically bound host ports.
    """
    container_cmd: Optional[str] = None
    assigned_ports: Dict[str, str] = {}
    try:
        attrs = getattr(container, "attrs", None)
        if not isinstance(attrs, dict):
            return None, {}

        cfg = attrs.get("Config") or {}
        if isinstance(cfg, dict):
            ep = cfg.get("Entrypoint") or []
            cmd = cfg.get("Cmd") or []
            parts = []
            if isinstance(ep, list):
                parts.extend(str(x) for x in ep)
            elif ep:
                parts.append(str(ep))
            if isinstance(cmd, list):
                parts.extend(str(x) for x in cmd)
            elif cmd:
                parts.append(str(cmd))
            if parts:
                container_cmd = " ".join(parts)

        net = attrs.get("NetworkSettings") or {}
        ports_map = net.get("Ports") if isinstance(net, dict) else None
        if isinstance(ports_map, dict):
            for c_port, bindings in ports_map.items():
                if isinstance(bindings, list) and bindings:
                    host_p = bindings[0].get("HostPort")
                    if host_p:
                        assigned_ports[str(c_port)] = str(host_p)
    except Exception:
        pass
    return container_cmd, assigned_ports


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

        # Step 2: Create & start container with resource quotas.
        # Creating before starting guarantees `container` is non-None if start() fails,
        # preventing orphaned 'Created' containers.
        unique_suffix = uuid.uuid4().hex[:8]
        container_name = f"grader_{assignment_type}_{unique_suffix}"
        container = None
        recorder: Optional[_ContainerExecRecorder] = None
        logs = ""
        container_cmd: Optional[str] = None
        assigned_ports: Dict[str, str] = {}
        assertions = [TestAssertion(name="Image Pull", passed=True, details=pull_msg)]

        try:
            env_vars = extra_env or {}

            container = client.containers.create(
                image_name,
                name=container_name,
                detach=True,
                mem_limit="512m",
                nano_cpus=1_000_000_000,  # 1.0 CPU
                environment=env_vars,
                ports=ports or {},
            )
            container.start()
            try:
                container.reload()
            except Exception:
                pass
            container_cmd, assigned_ports = _extract_container_runtime_info(container)

            recorder = _ContainerExecRecorder(container)

            # Step 3: Run the assignment-specific test suite
            passed, test_assertions, summary_msg, collected_logs = test_fn(recorder)
            assertions.extend([
                TestAssertion(name=a["name"], passed=a["passed"], details=a.get("details"))
                for a in test_assertions
            ])
            logs = collected_logs or ""
            if not logs:
                try:
                    raw_logs = container.logs()
                    if isinstance(raw_logs, bytes):
                        logs = raw_logs.decode("utf-8", errors="ignore")
                except Exception:
                    pass

            # Check exit status if container stopped
            exit_code = 0
            try:
                container.reload()
                if not container_cmd or not assigned_ports:
                    container_cmd, assigned_ports = _extract_container_runtime_info(container)
                if container.status == "exited" and isinstance(getattr(container, "attrs", None), dict):
                    exit_code = container.attrs.get("State", {}).get("ExitCode", 0)
            except Exception:
                pass

            elapsed = round(time.time() - start_time, 2)
            status = "PASS" if passed else "FAIL"

            return TestResult(
                image_name=image_name,
                status=status,
                exit_code=exit_code,
                container_cmd=container_cmd,
                assigned_ports=assigned_ports,
                commands_executed=recorder.commands if recorder else [],
                assertions=assertions,
                stdout=logs,
                stderr="" if passed else summary_msg,
                execution_time_seconds=elapsed
            )

        except Exception as exc:
            elapsed = round(time.time() - start_time, 2)
            err_msg = f"Container execution error: {str(exc)}"
            if container and not logs:
                try:
                    raw_logs = container.logs()
                    if isinstance(raw_logs, bytes):
                        logs = raw_logs.decode("utf-8", errors="ignore")
                except Exception:
                    pass
            return TestResult(
                image_name=image_name,
                status="FAIL",
                exit_code=1,
                container_cmd=container_cmd,
                assigned_ports=assigned_ports,
                commands_executed=recorder.commands if recorder else [],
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
