#!/usr/bin/env bash
# Reproduce everything: tests -> baseline benchmarks -> sweep -> extension experiments -> figures
set -e
python3 -m pytest -q
python3 run_benchmarks.py --seeds 20
python3 run_sweep.py --seeds 10
python3 make_plots.py
python3 run_extended.py --seeds 20
python3 make_plots_ext.py
echo "All done. Web UI:  python3 -m ui.server   ->  http://localhost:8090"
