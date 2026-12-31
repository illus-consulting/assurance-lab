#!/usr/bin/env python3
"""Writes synthetic GPS traces. The seed is fixed, so the output never changes."""
import json
import random

random.seed(20261229)
rows, n = [], 0
for trip in range(1, 9):
    lat, lon = 33.9 + random.random() / 10, -117.5 + random.random() / 10
    t = 1772352000 + trip * 86400
    for _ in range(25):
        n += 1
        lat += random.uniform(-0.002, 0.004)
        lon += random.uniform(-0.002, 0.004)
        t += 5
        rows.append({"point_id": "p-%06d" % n, "driver_id": "d-%02d" % (trip % 3 + 1), "trip": "t-%04d" % trip,
                     "lat": round(lat, 5), "lon": round(lon, 5), "recorded_at": t})
with open("traces.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
print("wrote %d points" % len(rows))
