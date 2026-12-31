"""Score every task in the pinned WfCommons snapshot. No task commands are run."""
import csv
import json
import statistics
from collections import defaultdict, Counter
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest


def score(values, test=None):
    # Log time keeps a single extremely long job from dominating the split range.
    x = np.log1p(np.array(values, dtype=float)).reshape(-1, 1)
    model = IsolationForest(n_estimators=64, max_samples=1.0, random_state=42, n_jobs=1)
    model.fit(x)
    return -model.decision_function(x if test is None else np.log1p(test).reshape(-1,1))


def build():
    base = Path(".local")
    tasks = defaultdict(list)
    counts = Counter()
    files = sorted((base/"traces").rglob("*.json"))
    if len(files) != 135:
        raise RuntimeError("Run fetch_traces.py first")
    for file in files:
        group = file.parts[-3]
        counts[group] += 1
        for task in json.loads(file.read_bytes())["workflow"]["tasks"]:
            tasks[group,task["category"]].append((file.stem,task["name"],task["runtimeInSeconds"]))
    report = []
    total = flags = 0
    with (base/"scores.csv").open("w",newline="",encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["workflow","category","run","task","seconds","median","score","flag"])
        for (group,category), rows in sorted(tasks.items()):
            values = [r[-1] for r in rows]
            median = statistics.median(values)
            scores = score(values)
            flagged = int(((scores > 0) & (np.array(values)>2*median)).sum())
            total += len(values)
            flags += flagged
            idx = int(np.argmax(values))
            report.append(dict(group=group,category=category,count=len(rows),median=median,
                               flags=flagged, example=rows[idx], peak=float(scores[idx])))
            for row,s in zip(rows,scores):
                writer.writerow([group,category,*row,median,round(float(s),8),int(s>0 and row[-1]>2*median)])
    assert total == 103976
    summary = dict(files=counts,total=total,flags=flags,groups=report)
    (base/"summary.json").write_text(json.dumps(summary))
    print(counts, total, flags, len(report))


if __name__ == "__main__":
    build()
