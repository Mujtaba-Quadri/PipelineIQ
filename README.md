# PipelineIQ

**Find out which reports a failed job puts at risk, then verify when they recover.**

PipelineIQ is a local dashboard for monitoring scheduled jobs, tracing SQL dependencies and investigating slow runs. The included shop demo shows why a successful retry alone does not guarantee that a business report is current.

[**Watch the 41-second demo**](https://raw.githubusercontent.com/Mujtaba-Quadri/PipelineIQ/main/docs/media/shop-demo.mp4) · [Quick start](#quick-start) · [Architecture](#architecture) · [Connect a job](docs/guide.md#connect-a-job) · [Run the tests](docs/guide.md#verification)

[![Animated PipelineIQ run showing failure and recovery. Select to open the full video.](docs/media/preview.gif)](https://raw.githubusercontent.com/Mujtaba-Quadri/PipelineIQ/main/docs/media/shop-demo.mp4)

*14-second preview, accelerated. The full recording shows one complete run at interview speed. [Open the MP4 in the repository](docs/media/shop-demo.mp4) if your browser downloads the video.*

## Quick start

You need **Python 3.11**, **JDK 21**, **Maven 3.9**, **Node.js 24** with npm, and Git. Set `JAVA_HOME` to the JDK directory and put the tools on your PATH. The first build requires an internet connection. There is no cloud account or API key to obtain.

### Windows x64 · tested

Open PowerShell or Command Prompt in a short, writable path and run:

```powershell
git clone https://github.com/Mujtaba-Quadri/PipelineIQ.git
cd PipelineIQ
py -3.11 bootstrap.py
```

If the Windows Python launcher is unavailable, use `python bootstrap.py` with Python 3.11. The installer creates a virtual environment, installs locked dependencies including the Windows PostgreSQL binaries, builds the UI and Java service, and launches the app.

1. Open [127.0.0.1:8101](http://127.0.0.1:8101) if a browser did not open automatically.
2. Copy the **owner key** from the terminal into the sign-in form. Keep the key private during screen sharing.
3. Select **Shop demo → Interview / 36 seconds → Start demo**. The server runs all five jobs. No extra scripts or data downloads are needed for this demo.
4. Select **Export run** to save the incident history as JSON. Stop the server with **Ctrl+C** and wait for PostgreSQL to shut down.

For later launches, double-click `Run.bat` or run `.venv\Scripts\python.exe launch.py`. To populate the separate **Anomalies** tab, follow the [archive instructions](docs/guide.md#reproduce-the-archive).

<details>
<summary>macOS and Linux setup · unverified</summary>

Install the same prerequisites and PostgreSQL 17 locally. Add the directory containing `initdb`, `pg_ctl` and `postgres` to your PATH. Use an unprivileged account. The launcher creates a separate cluster inside the checkout.

```sh
git clone https://github.com/Mujtaba-Quadri/PipelineIQ.git
cd PipelineIQ
python3.11 bootstrap.py
# On subsequent launches
.venv/bin/python launch.py
```

</details>

## What to watch for

The shop uses synthetic orders, real PostgreSQL constraints and a scheduled sequence of faults. The same sequence runs in six minutes at normal speed.

| Interview time | What happens | What to check |
|---|---|---|
| 0 s | Two valid orders arrive | Five healthy jobs, ₹2,050 in sales and 98 units left |
| 6–12 s | Order 1002 repeats, then the feed goes missing | PostgreSQL rejects the duplicate. Dependent jobs wait and the last good report stays visible. |
| 15–18 s | A corrected batch arrives | Import, validation and inventory recover. The report still needs fresh revenue. |
| 24 s | A deliberately delayed revenue query crosses 500 ms | Revenue shows **Slow**. This demo uses a fixed latency budget. |
| 36 s | Revenue runs normally and the report publishes | Five healthy jobs, ₹2,500 in sales and 97 units left |

<details>
<summary>Compare the outage and the recovered pipeline</summary>

![During the outage, three jobs are blocked and the published report still shows ₹2,050](docs/media/incident.png)

![Five healthy jobs and the corrected sales report after the scheduled recovery](docs/media/recovery.png)

</details>

## Architecture

```mermaid
flowchart TB
    UI["React + TypeScript<br/>React Flow dashboard"]
    JOB["Your scheduled job<br/>signal_job.py or HTTP client"]
    API["Spring Boot · 8101<br/>Sessions, REST API and event history"]
    SHOP["Spring scheduler<br/>Five shop jobs"]
    DB[("PostgreSQL 17 · 55439<br/>Events, definitions and demo tables")]
    PY["FastAPI · 8112<br/>Private analysis service"]
    SQL["SQLGlot + breadth-first search<br/>Table dependencies and impact paths"]
    ML["Isolation Forest<br/>Live runtime scoring"]
    WF["WfCommons archive<br/>Optional offline scoring"]
    FILES[("Local summary and scores CSV")]

    UI <-->|Session cookie| API
    JOB -->|Bearer token| API
    API <-->|JDBC| DB
    API -->|Start or stop| SHOP
    SHOP -->|Savepoints and job events| DB
    API <-->|Private HTTP| PY
    PY --> SQL
    PY --> ML
    WF --> FILES
    API -->|Read exports| FILES
```

| Workspace | Question it answers | How it works |
|---|---|---|
| **Impact map** | What depends on this table? | SQLGlot parses PostgreSQL definitions without executing them. Breadth-first search finds one shortest path to each reachable object. |
| **Monitors** | Did my job fail or miss a signal? | Authenticated events, expected intervals, per-job locking and duplicate detection preserve run history. |
| **Anomalies** | Which tasks ran unusually slowly? | A separate model per workflow and task category scores the complete historical dataset. |
| **Shop demo** | When is a report safe to publish again? | A scheduled simulation uses separate tables, dependency checks and transactional rollback. |

### Trace a failure

The sample starts at `raw.orders`. One direct dependency and three indirect dependencies are at risk. Select `clean_orders` to change the starting point. Check the event history before concluding that a downstream job actually failed.

![Interactive SQL dependency graph with four objects at risk](docs/media/impact.png)

### Reproduce a runtime investigation

The pinned [WfCommons Pegasus snapshot](https://github.com/wfcommons/pegasus-instances/tree/b84cba5e61e7ad7cad5d11cf8eaef99204f91739) contains **103,976 task executions** across 135 files and seven workflows. The reference run flagged **14,159 slow outliers** in 48 peer groups. These are candidates for review. The dataset does not establish incident labels or classification accuracy.

<details>
<summary>See the anomaly dashboard</summary>

![Runtime analysis with task groups, durations and slow-outlier counts](docs/media/archive.png)

</details>

## Operating scope

PipelineIQ runs on loopback for one trusted local owner. It does not discover production databases, page an on-call team or repair source data. Shop demo faults and corrections are scripted. Live monitoring requires an instrumented job. Keep `.local/` private and do not expose these ports to the internet.

**[Read the operator and developer guide](docs/guide.md)** for event examples, setup troubleshooting, testing, data provenance and implementation details.
