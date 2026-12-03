"""
Benchmark of POST /api/v2/ideas on a real Uvicorn server (not collected by pytest).

    python backend/tests/bench_ideas.py [--burners N] [--settle S] [--label TEXT]

Starts ``python -m uvicorn backend.main:app`` on a free localhost port, so it never touches port 8000, and times:

- ``first``: the first request with the test-343 inventory, made ``--settle`` seconds after the health check passes
  (the server's warm-up starts the worker pool in the background at start-up);
- ``repeat``: the same request again, served from the in-memory cache;
- ``other``: a second, different inventory, uncached, on the warm pool.

``--burners N`` starts N processes that spin the CPU for the whole measurement, as controlled contention.
They and the server are stopped at the end. Output is one JSON object on stdout.

Limitations:
- The inventory matches the pieces that test 343 has at that point: names, sizes, thicknesses and categories.
  It is built here, not captured from the browser, so the UI's payload may differ in fields that do not change
  the search (for example ``flute_dir``).
- Timings depend on the machine and on whatever else runs; each condition is one sample per request.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _mat(mid: str, name: str, cat: str, length: float, width: float, t: float) -> dict:
    return {"id": mid, "name": name, "category": cat, "length_mm": length, "width_mm": width,
            "thickness_mm": t, "quantity": 1}


INVENTORY_343 = [
    _mat("desk", "Old desk offcut", "cardboard", 400, 300, 4.0),
    _mat("cereal", "Cereal box side", "cardboard", 140, 140, 4.0),
    _mat("tray", "Small tray", "cardboard", 90, 60, 4.0),
    _mat("ply", "Plywood strip", "plywood", 400, 200, 6.0),
]
INVENTORY_OTHER = [
    _mat("lid", "Shoebox lid", "cardboard", 300, 200, 4.0),
    _mat("box", "Box side", "cardboard", 350, 250, 4.0),
]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _post(url: str, body: dict, timeout: float = 300.0) -> tuple[float, int, int]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        payload = json.loads(r.read().decode("utf-8"))
        status = r.status
    return time.perf_counter() - t0, status, len(payload.get("ideas", []))


def _wait_health(base: str, proc: subprocess.Popen, limit: float = 60.0) -> float:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limit:
        if proc.poll() is not None:
            raise RuntimeError(f"server exited with {proc.returncode}")
        try:
            with urllib.request.urlopen(f"{base}/api/health", timeout=2) as r:
                if r.status == 200:
                    return time.perf_counter() - t0
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("server did not become healthy")


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.kill()
    proc.wait(timeout=30)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--burners", type=int, default=0)
    ap.add_argument("--settle", type=float, default=20.0)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(args.burners)]
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(port),
                               "--log-level", "warning"], cwd=ROOT)
    out: dict = {"label": args.label, "cpus": os.cpu_count(), "burners": args.burners, "settle_s": args.settle}
    try:
        out["health_s"] = round(_wait_health(base, server), 2)
        time.sleep(args.settle)
        url = f"{base}/api/v2/ideas"
        for name, body in (("first", {"materials": INVENTORY_343}), ("repeat", {"materials": INVENTORY_343}),
                           ("other", {"materials": INVENTORY_OTHER})):
            dt, status, n = _post(url, body)
            out[name] = {"s": round(dt, 2), "status": status, "ideas": n}
    finally:
        _stop(server)
        for b in burners:
            _stop(b)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
