"""评测基线回归：离线模式下 20/20 必须全过。"""
import json
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def test_eval_baseline_all_pass():
    proc = subprocess.run(
        [sys.executable, "-m", "eval.run_eval", "--offline"],
        cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8", timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads((BASE_DIR / "eval" / "report.json").read_text(encoding="utf-8"))
    summary = report["summary"]
    assert summary["total"] == 20
    assert summary["passed"] == 20
    assert summary["intent_accuracy"] == 1.0
    assert summary["handoff_accuracy"] == 1.0
    assert summary["retrieval_hit_rate"] == 1.0
