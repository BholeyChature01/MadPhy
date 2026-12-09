"""Stand-in for SU2_CFD in tests: writes a uniform exit plane at the case's prediction.

FAKE_SU2_MODE=fail exits 1; FAKE_SU2_MODE=hang sleeps until killed. Not a solver.
"""

import csv
import json
import math
import os
import sys
import time
from pathlib import Path

mode = os.environ.get("FAKE_SU2_MODE", "ok")
assert Path(sys.argv[-1]).is_file(), "config file missing"
print("fake SU2 starting", flush=True)
if mode == "fail":
    print("fake SU2 error", flush=True)
    sys.exit(1)
if mode == "hang":
    time.sleep(60)
pr = json.loads(Path("predictions.json").read_text(encoding="utf-8"))
g, me = pr["gas"], pr["predicted"]["exit_mach"]
gam, r = g["gamma"], g["gas_constant"]
te = g["total_temperature"] / (1 + 0.5 * (gam - 1) * me * me)
pe = g["total_pressure"] * (te / g["total_temperature"]) ** (gam / (gam - 1))
rho, u = pe / (r * te), me * math.sqrt(gam * r * te)
with open("surface_flow.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["PointID", "x", "y", "Density", "Momentum_x", "Momentum_y", "Pressure"])
    for k in range(21):
        y = pr["geometry"]["exit_radius"] * k / 20
        w.writerow([k, pr["geometry"]["exit_x"], y, rho, rho * u, 0.0, pe])
for i in range(3):
    print(f"iter {i}", flush=True)
