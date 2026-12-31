from collections import defaultdict, deque
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope
from fastapi import FastAPI, HTTPException
from fastapi import Request
from fastapi.responses import JSONResponse
import os, secrets
from runtime_model import score
import statistics
from pydantic import BaseModel, Field

app = FastAPI(title="PipelineIQ")


class Scenario(BaseModel):
    sql: str
    failed: str = Field(max_length=200)


def key(table):
    return ".".join(p.sql(dialect="postgres") if p.args.get("quoted")
                    else p.name.lower() for p in table.parts)


def analyze(sql, failed):
    graph = defaultdict(set)
    definitions = set()
    for stmt in sqlglot.parse(sql, read="postgres"):
        if stmt is None:
            continue
        if (not isinstance(stmt, exp.Create) or stmt.kind not in ("VIEW", "TABLE")
                or not isinstance(stmt.this, exp.Table)
                or not isinstance(stmt.expression, exp.Query)):
            raise ValueError("Use CREATE VIEW or CREATE TABLE followed by AS SELECT.")
        name = key(stmt.this)
        if name in definitions:
            raise ValueError(f"Duplicate definition for {name}.")
        definitions.add(name)
        graph[name]
        for scope in traverse_scope(stmt.expression):
            for source in scope.sources.values():
                if isinstance(source, exp.Table):
                    graph[key(source)].add(name)
    if not definitions:
        raise ValueError("Add a view or table definition.")
    root = failed.strip()
    if root not in graph:
        root = root.lower()
    if root not in graph:
        raise ValueError("Choose a source or view in the SQL. Available: " + ", ".join(sorted(graph)))
    paths = {root: [root]}
    queue = deque([root])
    while queue:
        node = queue.popleft()
        for child in sorted(graph[node]):
            if child not in paths:
                paths[child] = paths[node] + [child]
                queue.append(child)
    return dict(root=root, direct=sorted(graph[root] - {root}),
                affected=[p for p in paths.values() if len(p) > 1],
                other=sorted(set(graph) - set(paths)), nodes=sorted(graph),
                edges=[[name,target] for name in sorted(graph) for target in sorted(graph[name])])


@app.post("/api/analyze")
def impact(data: Scenario):
    try:
        return analyze(data.sql, data.failed)
    except (ValueError, sqlglot.errors.SqlglotError, RecursionError) as error:
        raise HTTPException(400, str(error)[:500]) from error



@app.middleware("http")
async def internal(request: Request, call_next):
    key = os.environ.get("ENGINE_KEY")
    if request.url.path != "/ready" and (not key or not secrets.compare_digest(
            request.headers.get("X-Engine", ""), key)):
        return JSONResponse({"detail": "Private analysis service"},status_code=401)
    return await call_next(request)


@app.get("/ready")
def ready():
    return {"ready": True}


class Timings(BaseModel):
    history: list[int] = Field(min_length=10)
    value: int = Field(ge=0)


@app.post("/score")
def runtime(data: Timings):
    median = statistics.median(data.history)
    value = float(score(data.history, [data.value])[0])
    return dict(score=value, median=median, flagged=value > 0 and data.value > 2*median)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1",port=8112)
