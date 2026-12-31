# Running and extending PipelineIQ

[Back to the project](../README.md) · [Watch the local recording](media/shop-demo.mp4)

## Connect a job

Start the app and sign in. In **Monitors**, register `raw.orders` with a 300-second interval. The name must exactly match the object used in your SQL if you want to trace impact. In a second terminal at the repository root, run the following on Windows.

```powershell
.venv\Scripts\python.exe signal_job.py raw.orders --run python demo/import_orders.py demo/duplicate.csv
.venv\Scripts\python.exe signal_job.py raw.orders --run python demo/import_orders.py demo/corrected.csv
```

The first command intentionally exits with code 1. A duplicate primary key rolls back the import in a temporary SQLite database. The second imports three orders totaling INR 2,500. Choose **History** to see both runs and **Trace impact** to examine the graph. This command-line fixture is independent of the five-job PostgreSQL Shop demo.

To instrument your own program, place its executable and arguments after `--run`. The wrapper sends a start event, measures elapsed time, sends a completion event and returns the child process's exit code. It must reach PipelineIQ before starting the command. Only use it with trusted local programs. For non-Windows commands, use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.

### Send events directly

For an existing scheduler, POST JSON to `http://127.0.0.1:8101/api/events` with `Content-Type: application/json` and a bearer token from the local `INGEST_KEY`. The wrapper reads the key automatically. Use the ingestion key only for events. Keep the owner key out of job configurations.

```json
{
  "job": "raw.orders",
  "eventId": "orders-2026-01-15-0900-finish",
  "status": "success",
  "durationMs": 1275,
  "note": "Imported the morning batch"
}
```

- Register the job first. Use `running`, `success` or `failure` and a nonnegative integer duration in milliseconds.
- Use a distinct event ID for each signal. Retry an identical event with the same ID. Reusing the ID with changed content returns HTTP 409. A row lock and a unique database constraint protect against simultaneous duplicates.
- The interval is the maximum expected gap between signals. Emit intermediate heartbeats for long-running jobs. An overdue status is calculated on workspace reads. The dashboard polls every five seconds. Events are ordered by server receipt, so a delayed signal can change the displayed state.
- Manual test signals count toward live statistics. Keep secrets and personal information out of notes and exports.

## Read the graph

In **Impact map**, paste simple PostgreSQL definitions or load a SQL file. Start with this example and enter `raw.orders` as the failed object.

```sql
CREATE VIEW clean_orders AS SELECT * FROM raw.orders;
CREATE VIEW revenue AS SELECT * FROM clean_orders;
CREATE VIEW weekly_report AS SELECT * FROM revenue;
```

Expect one direct and two indirect dependencies. **Trace impact** previews a change. **Save SQL** replaces the single owner's stored definitions. **Export report** saves graph paths and the latest matching signals as JSON.

The parser resolves scoped table references. Each edge points from input to output. Breadth-first search visits each reachable node once, so traversal is O(V + E). Storing one full path per object can require quadratic space on long chains. Use consistent schema qualification. Unused common table expressions can introduce extra edges. Dynamic SQL, database search paths and column-level lineage are outside scope.

## Reproduce the archive

Run `py -3.11 bootstrap.py --archive` on a fresh checkout. On an existing Windows installation, run these commands with the app stopped.

```powershell
.venv\Scripts\python.exe fetch_traces.py
.venv\Scripts\python.exe runtime_model.py
.venv\Scripts\python.exe launch.py
```

The source is the [WfCommons Pegasus execution archive](https://github.com/wfcommons/pegasus-instances/tree/b84cba5e61e7ad7cad5d11cf8eaef99204f91739). The downloader checks the pinned manifest and Git blob identities of all 135 JSON files, approximately 315 MB uncompressed. It reads task metadata without running commands from the traces. The archive and derived CSV stay under `.local/`.

For each of the 48 workflow/category groups, the model applies `log1p` to duration and fits a 64-tree Isolation Forest with seed 42 and full-size samples. A duration must exceed twice the peer median and have a positive anomaly score (the negated decision function). All 103,976 runs participate in retrospective fitting and scoring. Workload size or hardware differences can explain outliers. This is not a held-out evaluation.

Live scoring uses a different baseline. Once a job has ten successful signals, each new success is compared against all its earlier successes. Synchronous refitting can become expensive with long histories. The **Shop demo** uses its own fixed 500 ms query budget and no external data.

## Verification

Stop the app before running integration checks. A clean install with the archive and tests is available through `py -3.11 bootstrap.py --test`. On an already built checkout with the archive present:

```powershell
.venv\Scripts\python.exe -m unittest -v
.venv\Scripts\python.exe launch.py --test
```

The launcher uses a separate `pipeline_test` schema. These tests cover private API access, sign-in and logout, graph traversal, concurrent duplicate events, conflicting retries, signal expiry, command execution, CSV row counts and the full scheduled fault/recovery sequence.

For the optional browser checks, install Google Chrome, then run in PowerShell:

```powershell
.venv\Scripts\python.exe -m pip install playwright
$env:PI_BROWSER = (Resolve-Path .venv\Lib\site-packages).Path
.venv\Scripts\python.exe launch.py --test
```

## Project map

| File | Responsibility |
|---|---|
| [bootstrap.py](../bootstrap.py) and [launch.py](../launch.py) | Build, local keys, service lifecycle and readiness |
| [main.tsx](../main.tsx) and [style.css](../style.css) | React views, interactive dependency graph and incident timeline |
| [Pipeline.java](../src/main/java/iq/Pipeline.java) | Spring REST endpoints, sessions, monitor registration and event history |
| [ShopDemo.java](../src/main/java/iq/ShopDemo.java) | Scheduled fault simulation, transaction savepoints and recovery detection |
| [schema.sql](../src/main/resources/schema.sql) | PostgreSQL tables, event identity constraints and indexes |
| [server.py](../server.py) and [runtime_model.py](../runtime_model.py) | Dependency traversal and anomaly scoring |
| [integration.py](../integration.py) and [shop_checks.py](../shop_checks.py) | End-to-end tests |

## Troubleshooting

| Symptom | Check |
|---|---|
| Python version or build error | Use Python 3.11, a JDK with `javac`, Maven 3.9 and Node 24. Restart your terminal after changing PATH. Use a short checkout path on Windows. |
| PostgreSQL binary missing | Windows x64 requires npm optional dependencies. On macOS or Linux install PostgreSQL 17 and put its bin directory on PATH. Never run initdb as root. |
| Port already in use | Stop the previous launcher with Ctrl+C. The UI uses 8101, the analysis service 8112 and the local database 55439. Use StopDB.bat only for an orphaned project database after the app exits. |
| Sign-in expired | Re-enter the key shown by the launcher. Local keys persist in .local/keys.json. Protect this file and back it up with the stopped database. |
| Anomalies tab has no data | Run the archive commands above. A fresh basic install still supports live job scoring and the shop demo. |
| Code changed but the UI looks unchanged | Rebuild with `npm run build` for frontend changes or `mvn package` for Java changes, then restart. |
