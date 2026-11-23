"""
Modular Web Scraper container test harness.
Usage: python test_script_webscraper.py <container_name>
"""
import sys
import time
import docker


def run_webscraper_tests(container_or_name, wait_seconds=5):
    client = docker.from_env()
    container = (
        client.containers.get(container_or_name)
        if isinstance(container_or_name, str)
        else container_or_name
    )

    time.sleep(wait_seconds)
    logs = container.logs().decode("utf-8", errors="ignore")

    assertions = []
    has_logs = bool(logs.strip())
    assertions.append({
        "name": "Scraper Log Output Produced",
        "passed": has_logs,
        "details": "Container generated output logs" if has_logs else "No logs found"
    })

    keywords = ["Scraping", "<h1>", "<h2>", "title", "news", "http"]
    matched = [k for k in keywords if k.lower() in logs.lower()]
    found = len(matched) > 0

    assertions.append({
        "name": "Web Scraping HTML/Extraction Match",
        "passed": found,
        "details": f"Found scrape markers: {matched}" if found else "Missing scraping markers"
    })

    success = has_logs and found
    summary = "Web scraper output looks valid." if success else "Expected scraper output not found."
    return success, assertions, summary, logs


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_script_webscraper.py <container_name>")
        sys.exit(1)

    cname = sys.argv[1]
    try:
        success, assert_list, msg, logs = run_webscraper_tests(cname)
        print("=== Container Logs ===")
        print(logs)
        for a in assert_list:
            status = "PASS" if a["passed"] else "FAIL"
            print(f"[{status}] {a['name']}: {a['details']}")
        print(f"Overall Result: {msg}")
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"Error testing container: {e}")
        sys.exit(1)
