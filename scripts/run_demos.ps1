# Reproduce every committed demo artifact (Windows PowerShell). Requires Ollama with qwen2.5:3b.
# Each run is unattended (--auto), exactly as it would run at the review.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
& $py -u -m forgeai build --brief demos/hr/brief.md --docs demos/hr/docs --out runs/hr --auto
& $py -u -m forgeai build --brief demos/spares/brief.md --docs demos/spares/docs --out runs/spares --auto
& $py -u -m forgeai regress --run runs/hr --docs demos/hr/docs_v2 --out runs/hr_regression
& $py -u -m forgeai compare --run runs/hr --definition demos/hr/human_baseline/agent.json --out runs/hr_vs_human
