"""
Modular Midterm container test harness.
Evaluates container process startup, health, environment handling, and service logs.
Usage: python test_script_midterm.py <container_name>
"""
import sys
import time
import docker


def run_midterm_tests(container_or_name, wait_seconds=5):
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
    # 1. Container state running or exited normally
    is_alive = status in ["running", "exited"]
    assertions.append({
        "name": "Container Lifecycle Status",
        "passed": is_alive,
        "details": f"Container status is '{status}'"
    })

    # 2. Check logs are not empty and don't contain fatal crashes
    has_logs = bool(logs.strip())
    no_crash = "fatal error" not in logs.lower() and "panic:" not in logs.lower()
    assertions.append({
        "name": "Runtime Output Integrity",
        "passed": has_logs and no_crash,
        "details": "Container logs clean and non-empty" if (has_logs and no_crash) else "Crash or empty logs detected"
    })

    # 3. Environment or process verification
    exec_check = True
    details = "Process check passed"
    if status == "running":
        try:
            res = container.exec_run("env")
            exec_check = res.exit_code == 0
            details = "Container exec environment responsive" if exec_check else "Exec command failed"
        except Exception as e:
            exec_check = False
            details = f"Exec check error: {str(e)}"

    assertions.append({
        "name": "Container Exec Responsiveness",
        "passed": exec_check,
        "details": details
    })

    all_passed = all(a["passed"] for a in assertions)
    summary = "Midterm tests passed." if all_passed else "Midterm container tests failed."
    return all_passed, assertions, summary, logs


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_script_midterm.py <container_name>")
        sys.exit(1)

    cname = sys.argv[1]
    try:
        success, assert_list, msg, logs = run_midterm_tests(cname)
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
