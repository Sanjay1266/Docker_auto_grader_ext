"""
Modular IPFS container test harness.
Compatible with CLI invocation: python test_script_ipfs.py <container_name> [host_port]
And module import: run_ipfs_tests(container_name_or_obj, client=None)
"""
import sys
import time
import requests
import docker


def wait_for_ipfs_daemon(container, host_port=5001, max_retries=10, delay=3):
    api_url = f"http://127.0.0.1:{host_port}/api/v0/version"
    for i in range(max_retries):
        try:
            r = requests.post(api_url, timeout=3)
            if r.status_code == 200:
                return True, "IPFS API reachable via host port."
        except Exception:
            pass

        try:
            if hasattr(container, "exec_run"):
                res = container.exec_run("pgrep ipfs")
                if res.exit_code == 0 and res.output:
                    return True, "IPFS daemon is running inside container."
        except Exception:
            pass

        time.sleep(delay)
    return False, "IPFS daemon did not start in time."


def run_ipfs_tests(container_or_name, host_port=5001):
    client = docker.from_env()
    container = (
        client.containers.get(container_or_name)
        if isinstance(container_or_name, str)
        else container_or_name
    )

    ready, ready_msg = wait_for_ipfs_daemon(container, host_port=host_port)
    assertions = []
    assertions.append({"name": "Daemon Readiness", "passed": ready, "details": ready_msg})

    if not ready:
        return False, assertions, f"IPFS readiness check failed: {ready_msg}"

    # 1. Check version
    ver_res = container.exec_run("ipfs version")
    ver_passed = ver_res.exit_code == 0
    ver_out = ver_res.output.decode("utf-8", errors="ignore").strip() if ver_res.output else ""
    assertions.append({
        "name": "IPFS Version Check",
        "passed": ver_passed,
        "details": ver_out if ver_passed else f"Exit code {ver_res.exit_code}"
    })
    if not ver_passed:
        return False, assertions, f"Failed ipfs version: {ver_out}"

    # 2. Add test file
    container.exec_run("sh -c 'echo HelloFromAutoGrader > /tmp/test.txt'")
    add_res = container.exec_run("ipfs add /tmp/test.txt")
    add_out = add_res.output.decode("utf-8", errors="ignore").strip() if add_res.output else ""
    add_passed = add_res.exit_code == 0 and "added" in add_out
    file_hash = None
    if add_passed and len(add_out.split()) > 1:
        file_hash = add_out.split()[1]

    assertions.append({
        "name": "IPFS Add File",
        "passed": add_passed,
        "details": add_out if add_passed else "Failed to add test file"
    })
    if not add_passed or not file_hash:
        return False, assertions, f"Failed ipfs add: {add_out}"

    # 3. Cat file back
    cat_res = container.exec_run(f"ipfs cat {file_hash}")
    cat_out = cat_res.output.decode("utf-8", errors="ignore").strip() if cat_res.output else ""
    cat_passed = cat_res.exit_code == 0 and "HelloFromAutoGrader" in cat_out
    assertions.append({
        "name": "IPFS Cat File",
        "passed": cat_passed,
        "details": cat_out if cat_passed else "Failed to retrieve added file content"
    })
    if not cat_passed:
        return False, assertions, f"Failed ipfs cat: {cat_out}"

    # 4. Swarm peers (optional/warning check)
    peer_res = container.exec_run("ipfs swarm peers")
    peer_passed = peer_res.exit_code == 0
    assertions.append({
        "name": "IPFS Swarm Peers Check",
        "passed": peer_passed,
        "details": "Swarm peers query executed" if peer_passed else "Peer query returned non-zero"
    })

    return True, assertions, "All IPFS tests executed successfully."


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_script_ipfs.py <container_name> [host_port]")
        sys.exit(1)

    cname = sys.argv[1]
    hport = int(sys.argv[2]) if len(sys.argv) > 2 else 5001
    try:
        success, assert_list, msg = run_ipfs_tests(cname, host_port=hport)
        for a in assert_list:
            status = "PASS" if a["passed"] else "FAIL"
            print(f"[{status}] {a['name']}: {a['details']}")
        print(f"Overall Result: {msg}")
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"Error testing container: {e}")
        sys.exit(1)
