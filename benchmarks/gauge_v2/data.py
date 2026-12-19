"""Independent, precommitted traces and two changed-input replay cases."""
from hashlib import sha256
import json
import random

from benchmarks.gauge.generate import traces
from benchmarks.gauge.oracle import BASE
from .prepare import HERE


def noisy(seed, n):
    rng = random.Random(seed)
    return {
        k: [(round(100 * x) + rng.randint(-200, 200)) / 100 for x in row]
        for k, row in traces(seed, n).items()
    }


def splits():
    development = json.loads((BASE / "development.json").read_text())
    return {
        "holdout": traces(817643, 12),
        "stress": noisy(817644, 12),
        "shift": noisy(20261219, 6),
        "ties": {k: [float(i)] * len(v) for i, (k, v) in enumerate(development.items())},
    }


def digests(data):
    return {
        key: sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        for key, rows in data.items()
    }


def locked():
    data = splits()
    if digests(data) != json.loads((HERE / "splits.sha256.json").read_text()):
        raise ValueError("Evaluation data differ from the committed digests")
    return data


def cents(data):
    return [[round(x * 100) for x in row] for row in data.values()]
