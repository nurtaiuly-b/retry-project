"""Web UI for the simulator. No extra packages needed (Python standard library + numpy).

    python -m ui.server            # then open http://localhost:8090
    python -m ui.server --port 9000

What it does: you pick a scenario and two retry policies (A and B). The server runs the
simulator twice with the same seed (about 2 seconds) and the page shows both runs side
by side: retries, the capacity service B had to buy, success rate, latency.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from retrysim import ALL_POLICIES, ALL_SCENARIOS, EXT_POLICIES, SimConfig, make_policy, run  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIGURES = os.path.join(ROOT, "results", "figures")
SHOW_S = 300                         # seconds of each run shown on the charts
SIGNAL_POLICIES = {"adaptive_budget", "signal_budget", "stale_budget_v1", "stale_budget_v2"}
BLACKOUT = (25.0, 150.0)
EVENT = {"stable": None, "mild": (30, SHOW_S), "heavy": (30, SHOW_S), "burst": (30, 40),
         "transient": (30, 90), "degrade": (30, 90)}
POOL = None


def policy_kwargs(spec):
    """Turn the options of the page into constructor arguments of a policy."""
    name = spec["policy"]
    kw = {}
    if name in SIGNAL_POLICIES:
        kw["feedback_delay_s"] = float(spec.get("delay", 0))
        if spec.get("blackout"):
            kw["blackout"] = BLACKOUT
        ratio = float(spec.get("budget", 0.2))
        if ratio != 0.2:             # same shape of budget, different size
            kw.update(max_ratio=ratio, min_per_s=10.0 * ratio / 0.2, max_tokens=300.0 * ratio / 0.2)
    if name in ("retryguard", "retryguard_fast", "guard_budget") and spec.get("interval"):
        kw["interval_s"] = float(spec["interval"])
    return kw


def simulate(job):
    scenario, spec, seed = job
    m, ts = run(ALL_SCENARIOS[scenario], make_policy(spec["policy"], **policy_kwargs(spec)), seed, SimConfig())
    keys = ["offered_per_s", "retries_per_s", "capacity", "capacity_alive", "new_per_s", "succeeded_per_s", "failed_per_s"]
    return {"metrics": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()},
            "series": {k: [round(float(x), 1) for x in ts[k][:SHOW_S]] for k in keys}}


def meta():
    return {
        "policies": [{"name": n, "label": make_policy(n).label, "ours": n in EXT_POLICIES,
                      "signal": n in SIGNAL_POLICIES} for n in ALL_POLICIES],
        "scenarios": [{"name": n, "description": s.description, "event": EVENT[n]} for n, s in ALL_SCENARIOS.items()],
        "figures": sorted(f for f in os.listdir(FIGURES) if f.endswith(".png")) if os.path.isdir(FIGURES) else [],
        "show_s": SHOW_S,
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/meta":
            return self._json(meta())
        if path.startswith("/figures/"):
            name = os.path.basename(path)
            full = os.path.join(FIGURES, name)
            if name.endswith(".png") and os.path.isfile(full):
                with open(full, "rb") as f:
                    return self._send(200, f.read(), "image/png")
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/api/run":
            return self._send(404, b"not found", "text/plain")
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            scenario = req["scenario"]
            a, b = req["A"], req["B"]
            seed = int(req.get("seed", 0))
            if scenario not in ALL_SCENARIOS or a["policy"] not in ALL_POLICIES or b["policy"] not in ALL_POLICIES:
                raise ValueError("unknown scenario or policy")
        except (KeyError, ValueError, TypeError) as e:
            return self._json({"error": str(e)}, 400)
        ra, rb = POOL.map(simulate, [(scenario, a, seed), (scenario, b, seed)])
        self._json({"scenario": scenario, "event": EVENT[scenario], "A": ra, "B": rb})

    def log_message(self, fmt, *args):        # keep the terminal quiet
        pass


def main():
    global POOL
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    a = ap.parse_args()
    POOL = ProcessPoolExecutor(max_workers=2)
    list(POOL.map(abs, [1, 2]))              # start the workers now, so the first click is fast
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"Retry simulator UI: http://localhost:{a.port}   (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        POOL.shutdown(cancel_futures=True)


if __name__ == "__main__":
    main()
