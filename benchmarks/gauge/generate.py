"""Generate independent gauge traces. Running this file prints the chosen split."""
import json
import random
import sys


def traces(seed, count):
    rng = random.Random(seed)
    result = {}
    for i in range(count):
        x, velocity = rng.uniform(-5, 5), rng.uniform(-1, 1)
        inertia = (0.25, 0.7, 0.9)[i % 3]
        noise = (0.15, 0.55)[i % 2]
        row = []
        for _ in range(39 + 3 * (i % 5)):
            velocity = inertia * velocity + rng.gauss(0, 0.64)
            x += velocity
            row.append(round(x + rng.gauss(0, noise), 2))
        result[f"g{i+1:02d}"] = row
    return result


if __name__ == "__main__":
    seed, count = {"development": (73215, 6), "holdout": (604921, 12)}[sys.argv[1]]
    print(json.dumps(traces(seed, count), indent=2))
