# Unified Docker Auto-Grader & Submission Evaluator

An enterprise-grade, automated grading and metadata discovery platform for Docker container submissions. The system merges high-concurrency Docker Hub API inspection with sandboxed, resource-bounded container execution to evaluate university computer science and DevOps assignments.

---

## 🌟 Key Highlights & Architecture

The application implements a **2-stage automated grading pipeline**:

1. **Stage 1: Pre-Flight Docker Hub Discovery & Automated Profile Resolution (Async API Crawler)**
   - **Dual Roster Format**: Supports rosters with direct image strings (e.g. `ipfs/go-ipfs:v0.12.0`) **AND profile rosters** containing student Docker Hub handles (e.g. `docker_profile.xlsx` with `Roll No`, `Name`, `Docker Username`).
   - **Automated Repository Resolution**: For profile rosters, queries Docker Hub API to automatically discover the student's repository matching the chosen assignment (`ipfs`, `webscraper`, `dbconnector`, `midterm`, `endsem`) or custom keyword pattern.
   - Queries Docker Hub v2 API asynchronously under an `asyncio.Semaphore(5)` concurrency ceiling.
   - Validates repository and tag existence without pulling heavy images.
   - Extracts cryptographic layer digests, compressed image sizes, and `last_pushed` timestamps.
   - Calculates lateness duration against an assignment deadline in the configured timezone (`Asia/Kolkata` by default).

2. **Stage 2: Sandboxed Dynamic Container Execution**
   - Automatically pulls verified student images.
   - Spawns isolated containers with strict resource quotas:
     - CPU limit: `--cpus 1.0` (`nano_cpus=1_000_000_000`)
     - Memory limit: `-m 512m` (`mem_limit="512m"`)
   - Dispatches assignment-tailored functional test harnesses:
     - **IPFS Distributed Storage Node**: Validates daemon readiness, CLI commands (`ipfs version`, `ipfs add`, `ipfs cat`), and swarm peer discovery.
     - **Multi-tier Database Connector**: Verifies database connection parameters (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`) and connection log patterns.
     - **Asynchronous Web Scraper**: Verifies network scraping markers (`<h1>`, `<h2>`, news headlines).
     - **Midterm & Endsem Practicals**: Performs health, lifecycle, environment, and internal command executions.
   - **Guaranteed Cleanup**: Containers are stopped and removed in a `try...finally` block (`container.remove(force=True)`).

3. **Multi-Sheet Styled Excel Reporting**
   - Generates executive-ready `.xlsx` workbooks with 3 worksheets:
     1. **Executive Summary**: KPI metrics, pass/fail counts, and proportion statistics.
     2. **Detailed Results**: Roll numbers, student names, image tags, cryptographic digests, submission timestamps, lateness status, container exit codes, scores, and colored status badges.
     3. **Execution Logs**: Sanitized container stdout and stderr diagnostics.
   - **Spreadsheet Security**: Incorporates `set_safe_cell()` to sanitize all text inputs and neutralize CSV/Excel Formula Injection (DDE attacks).

4. **Zero-Build Vanilla JS Dashboard**
   - Single-Page Application (SPA) built with semantic HTML5, modern CSS3, and ES6+ JavaScript.
   - Requires zero Node.js, npm, or Webpack tooling.
   - Supports HTML5 Drag-and-Drop, `localStorage` session persistence, real-time polling every 2 seconds, instant search/filter, and modal log viewers.

---

## 📁 Repository Structure

```
Docker_auto_grader_ext/
├── app/
│   ├── __init__.py
│   ├── main.py                     # FastAPI application factory, CORS, static mounts
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py               # Pydantic BaseSettings, environment configuration
│   │   ├── exceptions.py           # Custom exception definitions & HTTP handlers
│   │   └── security.py             # Formula injection defense (set_safe_cell)
│   ├── models/
│   │   ├── __init__.py
│   │   ├── roster.py               # Student, RosterItem, RosterUploadResponse schemas
│   │   ├── docker_hub.py           # Docker Hub API tag/layer response schemas
│   │   └── grading.py              # TestResult, AssignmentConfig, EvaluationJob schemas
│   ├── services/
│   │   ├── __init__.py
│   │   ├── roster_parser.py        # In-memory streaming openpyxl Excel parser
│   │   ├── docker_hub_client.py    # Asynchronous HTTPX client (Semaphore(5), backoff)
│   │   ├── execution_engine.py     # Docker SDK container lifecycle, isolation, timeouts
│   │   ├── test_runner.py          # Dynamic test runner (IPFS, DBConnector, WebScraper, etc.)
│   │   ├── job_coordinator.py      # Background async job manager & in-memory state
│   │   └── report_generator.py     # Multi-sheet styled openpyxl Excel report builder
│   ├── api/
│   │   ├── __init__.py
│   │   ├── router.py               # Central APIRouter aggregation
│   │   └── endpoints/
│   │       ├── roster.py           # POST /api/roster/upload, GET /api/roster/{id}
│   │       ├── evaluate.py         # POST /api/evaluate/start, /api/evaluate/validate-only
│   │       ├── jobs.py             # GET /api/jobs/{id}/status, GET /api/jobs/{id}/logs
│   │       └── reports.py          # GET /api/reports/{id}/download
│   └── static/
│       ├── css/
│       │   └── style.css           # Modern clean responsive CSS with status badges
│       ├── js/
│       │   └── app.js              # Vanilla ES6+ SPA (Drag-drop, localStorage, polling)
│       └── index.html              # Zero-build single-page application dashboard
├── tests/
│   ├── __init__.py
│   ├── test_script_ipfs.py         # Modular IPFS container test harness
│   ├── test_script_dbconnector.py  # Modular DB connector container test harness
│   ├── test_script_webscraper.py   # Modular web scraper container test harness
│   ├── test_script_midterm.py      # Midterm container test harness
│   ├── test_script_endsem.py       # Endsem container test harness
│   └── unit/                       # Offline unit test suite (100% mocked network)
│       ├── __init__.py
│       ├── test_api_endpoints.py   # FastAPI HTTP endpoint tests
│       ├── test_roster_parser.py   # openpyxl parsing & malicious file injection tests
│       ├── test_docker_hub.py      # Mocked Docker Hub API & rate-limiting tests
│       ├── test_execution.py       # Mocked Docker daemon container lifecycle tests
│       └── test_security.py        # Formula injection sanitization unit tests
├── submissions/                    # Reference student submission lists
│   ├── ipfs.txt
│   ├── dbconnector.txt
│   ├── webscraper.txt
│   ├── midterm.txt
│   └── endsem.txt
├── sample_roster.xlsx              # Reference Excel roster template for instructors
├── requirements.txt                # Pinned Python package dependencies
├── .env.example                    # Sample environment configuration file
└── pytest.ini                      # Pytest configuration
```

---

## 🚀 Quickstart & Setup

### 1. Prerequisites
- Python 3.10+
- (Optional for Stage 2) Docker Engine / Docker Desktop running locally

### 2. Installation
Clone or navigate to the repository and install the dependencies:
```bash
pip install -r requirements.txt
```

### 3. Environment Configuration
Copy the sample environment file:
```bash
cp .env.example .env
```
Default parameters in `.env`:
```ini
DISPLAY_TZ=Asia/Kolkata
SUBMISSION_DATE_BASIS=last_push
GITHUB_README_LOOKUP=false
MAX_UPLOAD_MB=2
MAX_STUDENTS=500
ROSTER_TTL_HOURS=12
MAX_ROSTERS=50
JOB_TTL_HOURS=2
DOCKER_CONCURRENCY=3
DOCKER_HUB_RATE_LIMIT_SEMAPHORE=5
CONTAINER_TIMEOUT_SECONDS=45
```

### 4. Running the Web Application
Launch the server using Uvicorn:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Open your browser at:
`http://localhost:8000`

---

## 🧪 Running the Offline Test Suite

Run the complete offline test suite with pytest:
```bash
pytest tests/unit -v
```
All 22 unit and API tests execute offline with 100% mocked network and Docker calls.

---

## 📖 API Endpoints Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | System health check and runtime configuration |
| `POST` | `/api/roster/upload` | Upload `.xlsx` class roster; rejects `.xlsm` with HTTP 400 |
| `GET` | `/api/roster/{roster_id}` | Retrieve parsed roster metadata and student list |
| `GET` | `/api/roster/template/download` | Download `sample_roster.xlsx` reference template |
| `POST` | `/api/evaluate/start` | Launch full 2-stage evaluation (Docker Hub check + container testing) |
| `POST` | `/api/evaluate/validate-only` | Launch Stage 1 pre-flight check only (metadata & lateness) |
| `GET` | `/api/jobs/{job_id}/status` | Query job progress percentage, counts, and student results |
| `GET` | `/api/jobs/{job_id}/logs` | Query container stdout, stderr, and assertions |
| `GET` | `/api/reports/{job_id}/download` | Stream styled 3-sheet Excel report workbook |

---

## 🔒 Security & Defense-in-Depth

- **Macro Rejection**: Workbooks with the `.xlsm` extension are rejected immediately with HTTP 400.
- **In-Memory Streaming**: File uploads are processed directly in RAM (`io.BytesIO`) using `openpyxl` with `read_only=True` and `data_only=True`. Files are never persisted to disk.
- **Formula Injection (DDE) Neutralization**: All spreadsheet cell values are checked using `set_safe_cell()`. If a value starts with `=`, `+`, `-`, `@`, `\t`, or `\r`, a single quote (`'`) is prepended to neutralize formula execution in Microsoft Excel and LibreOffice Calc.
- **Resource Sandboxing**: Containers run with strict memory bounds (512 MB) and CPU limits (1.0 core) to prevent runaway code or memory leaks from affecting the host.
