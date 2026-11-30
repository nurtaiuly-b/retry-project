# Windows version of run_all.sh: tests -> baseline benchmarks -> sweep -> extension experiments -> figures
$ErrorActionPreference = "Stop"
python -m pytest -q;                 if ($LASTEXITCODE) { exit 1 }
python run_benchmarks.py --seeds 20; if ($LASTEXITCODE) { exit 1 }
python run_sweep.py --seeds 10;      if ($LASTEXITCODE) { exit 1 }
python make_plots.py;                if ($LASTEXITCODE) { exit 1 }
python run_extended.py --seeds 20;   if ($LASTEXITCODE) { exit 1 }
python make_plots_ext.py;            if ($LASTEXITCODE) { exit 1 }
"All done. Web UI:  python -m ui.server   ->  http://localhost:8090"
