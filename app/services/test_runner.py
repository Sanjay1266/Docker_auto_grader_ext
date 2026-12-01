from typing import Optional, Tuple
from ..models.grading import TestResult
from .execution_engine import DockerExecutionEngine
from tests.test_script_ipfs import wait_for_ipfs_daemon
from tests.test_script_dbconnector import run_dbconnector_tests
from tests.test_script_webscraper import run_webscraper_tests
from tests.test_script_midterm import run_midterm_tests
from tests.test_script_endsem import run_endsem_tests


def _resolve_host_port(container, container_port: str, default_port: int) -> int:
    try:
        container.reload()
        attrs = getattr(container, "attrs", None)
        if isinstance(attrs, dict):
            ports_map = attrs.get("NetworkSettings", {}).get("Ports", {})
            bindings = ports_map.get(container_port)
            if isinstance(bindings, list) and bindings:
                host_p = bindings[0].get("HostPort")
                if host_p:
                    return int(host_p)
    except Exception:
        pass
    return default_port


def _read_logs_safe(container) -> str:
    try:
        if hasattr(container, "logs"):
            raw = container.logs()
            if isinstance(raw, bytes):
                return raw.decode("utf-8", errors="ignore")
            return str(raw or "")
    except Exception:
        pass
    return ""


def _ipfs_container_adapter(container) -> Tuple[bool, list, str, str]:
    host_port = _resolve_host_port(container, "5001/tcp", 5001)
    ready, ready_msg = wait_for_ipfs_daemon(container, host_port=host_port, max_retries=6, delay=2)
    assertions = [{"name": "Daemon Readiness", "passed": ready, "details": f"{ready_msg} (host_port={host_port})"}]
    if not ready:
        return False, assertions, f"IPFS readiness check failed: {ready_msg}", _read_logs_safe(container)

    # IPFS version
    ver_res = container.exec_run("ipfs version")
    ver_passed = ver_res.exit_code == 0
    ver_out = ver_res.output.decode("utf-8", errors="ignore").strip() if ver_res.output else ""
    assertions.append({"name": "IPFS Version Check", "passed": ver_passed, "details": ver_out or f"Exit {ver_res.exit_code}"})
    if not ver_passed:
        return False, assertions, "Failed ipfs version", _read_logs_safe(container) or ver_out

    # Add file
    container.exec_run("sh -c 'echo HelloFromContainer > /tmp/test.txt'")
    add_res = container.exec_run("ipfs add /tmp/test.txt")
    add_out = add_res.output.decode("utf-8", errors="ignore").strip() if add_res.output else ""
    add_passed = add_res.exit_code == 0 and "added" in add_out
    file_hash = add_out.split()[1] if (add_passed and len(add_out.split()) > 1) else None
    assertions.append({"name": "IPFS Add File", "passed": add_passed, "details": add_out or "Failed to add test file"})
    if not add_passed or not file_hash:
        return False, assertions, "Failed ipfs add", _read_logs_safe(container) or add_out

    # Cat file
    cat_res = container.exec_run(f"ipfs cat {file_hash}")
    cat_out = cat_res.output.decode("utf-8", errors="ignore").strip() if cat_res.output else ""
    cat_passed = cat_res.exit_code == 0 and "HelloFromContainer" in cat_out
    assertions.append({"name": "IPFS Cat File", "passed": cat_passed, "details": cat_out or "Failed to cat file"})
    if not cat_passed:
        return False, assertions, "Failed ipfs cat", _read_logs_safe(container) or cat_out

    # Swarm peers
    peer_res = container.exec_run("ipfs swarm peers")
    peer_passed = peer_res.exit_code == 0
    assertions.append({"name": "IPFS Swarm Peers Check", "passed": peer_passed, "details": "Peers checked"})

    return True, assertions, "All IPFS tests passed.", _read_logs_safe(container)


class TestRunner:
    """
    Coordinates assignment configurations and dispatches testing to the execution engine.
    Uses ephemeral host ports (None) so concurrent student containers never collide on host ports.
    """
    __test__ = False

    def __init__(self, execution_engine: Optional[DockerExecutionEngine] = None):
        self.engine = execution_engine or DockerExecutionEngine()

    def run_assignment_test(
        self,
        image_name: str,
        assignment_type: str,
        timeout_seconds: Optional[int] = None
    ) -> TestResult:
        normalized_type = assignment_type.lower().strip()

        if normalized_type == "ipfs":
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="ipfs",
                test_fn=_ipfs_container_adapter,
                timeout_seconds=timeout_seconds,
                ports={"4001/tcp": None, "5001/tcp": None, "8080/tcp": None}
            )

        elif normalized_type == "dbconnector":
            db_env = {
                "DB_HOST": "dummyhost",
                "DB_PORT": "5432",
                "DB_USER": "admin",
                "DB_PASS": "password",
                "DB_NAME": "testdb"
            }
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="dbconnector",
                test_fn=lambda c: run_dbconnector_tests(c, wait_seconds=4),
                timeout_seconds=timeout_seconds,
                extra_env=db_env,
                ports={"8080/tcp": None}
            )

        elif normalized_type == "webscraper":
            scraper_env = {"TARGET_URL": "https://news.ycombinator.com"}
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="webscraper",
                test_fn=lambda c: run_webscraper_tests(c, wait_seconds=4),
                timeout_seconds=timeout_seconds,
                extra_env=scraper_env,
                ports={"8080/tcp": None}
            )

        elif normalized_type == "midterm":
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="midterm",
                test_fn=lambda c: run_midterm_tests(c, wait_seconds=4),
                timeout_seconds=timeout_seconds
            )

        elif normalized_type == "endsem":
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="endsem",
                test_fn=lambda c: run_endsem_tests(c, wait_seconds=4),
                timeout_seconds=timeout_seconds
            )

        else:
            return self.engine.run_sandboxed_container(
                image_name=image_name,
                assignment_type="generic",
                test_fn=lambda c: run_midterm_tests(c, wait_seconds=3),
                timeout_seconds=timeout_seconds
            )
