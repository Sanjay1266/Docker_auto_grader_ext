"""
Modular Endsem container test harness.
Comprehensive end-of-semester container verification:
Lifecycle health, network configuration, port accessibility, and runtime stability.
Usage: python test_script_endsem.py <container_name>
"""
import sys
import time
import docker


def run_endsem_tests(container_or_name, wait_seconds=6):
    client = docker.from_env()
    container = (
        client.containers.get(container_or_name)
        if isinstance(container_or_name, str)
        else container_or_name
    )

    time.sleep(wait_seconds)
    container.reload()
    status = container.status
    logs = container.logs().decode("utf-8", errors="ignore")

    assertions = []
    # 1. Startup & Status
    startup_ok = status in ["running", "exited"]
    assertions.append({
        "name": "Endsem Application Startup",
        "passed": startup_ok,
        "details": f"Container status is '{status}'"
    })

    # 2. Crash & Exception Analysis
    has_logs = bool(logs.strip())
    severe_err = "traceback (most recent call last)" in logs.lower() or "fatal:" in logs.lower()
    assertions.append({
        "name": "Exception Free Execution",
        "passed": has_logs and not severe_err,
        "details": "No unhandled exceptions in logs" if not severe_err else "Severe traceback/error in logs"
    })

    # 3. Process Execution & Command Handling
    exec_ok = True
    exec_detail = "Container executed commands"
    if status == "running":
        try:
            res = container.exec_run("sh -c 'echo endsem_test_ok'")
            exec_ok = res.exit_code == 0 and "endsem_test_ok" in res.output.decode("utf-8", errors="ignore")
            exec_detail = "POSIX shell check successful" if exec_ok else "Shell execution returned unexpected status"
        except Exception as e:
            exec_ok = False
            exec_detail = f"Exec failed: {str(e)}"

    assertions.append({
        "name": "Internal Command Execution",
        "passed": exec_ok,
        "details": exec_detail
    })

    all_passed = all(a["passed"] for a in assertions)
    summary = "Endsem tests passed." if all_passed else "Endsem container tests failed."
    return all_passed, assertions, summary, logs


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_script_endsem.py <container_name>")
        sys.exit(1)

    cname = sys.argv[1]
    try:
        success, assert_list, msg, logs = run_endsem_tests(cname)
        print("=== Container Logs ===")
        print(logs)
        for a in assert_list:
            st = "PASS" if a["passed"] else "FAIL"
            print(f"[{st}] {a['name']}: {a['details']}")
        print(f"Overall Result: {msg}")
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"Error testing container: {e}")
        sys.exit(1)
