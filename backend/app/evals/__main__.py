"""CLI: python -m app.evals --dataset gold-20 --profile default [--pack 1.0.0]"""
import argparse
import time

from ..ai.gateway import active_profile
from ..core.jobs import run_workers
from ..db import migrate
from ..pipeline import process  # noqa: F401
from . import runner


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="gold-20")
    ap.add_argument("--profile", default=None)
    ap.add_argument("--pack", default=None)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    migrate()
    rid = runner.start_run(a.dataset, a.profile or active_profile(), a.pack, label="cli")
    print("run", rid)
    run_workers(a.workers, kinds=["eval_case"])
    while True:
        s = runner.run_summary(rid)
        print(f"\r{s['done']}/{s['total']}", end="", flush=True)
        if s["status"] == "done":
            break
        time.sleep(2)
    m = s["metrics"]
    print(f"\ndecision {m['decision_accuracy']:.0%} · amount exact {m['amount_exact_rate']:.0%} · MAE ₹{m['amount_mae']:,.0f} "
          f"· fields {m['field_f1_micro']:.0%} · ₹{m['cost_inr_per_claim']:.2f}/claim")
    print("report: evals/reports/" + rid + ".md")


if __name__ == "__main__":
    main()
