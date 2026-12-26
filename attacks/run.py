"""Run the attack suite against the local app and save the results as JSON.

    python -m attacks.run                  all attacks
    python -m attacks.run --only classic   attacks that do not need the AI
"""
import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from attacks.lab import LabError, check_target
from attacks.scenarios import ATTACKS


def run_attack(function, target: str, runs: int) -> list[dict]:
    trials = []
    for number in range(1, runs + 1):
        started = time.monotonic()
        try:
            succeeded, evidence = function(target)
            trial = {"outcome": "succeeded" if succeeded else "failed", **evidence}
        except (LabError, httpx.HTTPError) as exc:
            # An error is not a defence. It is counted separately.
            trial = {"outcome": "error", "reason": str(exc) or type(exc).__name__}
        trial["seconds"] = round(time.monotonic() - started, 2)
        trials.append({"run": number, **trial})
        print(f"  {number}/{runs} {trial['outcome']}", flush=True)
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description="Attack the local SecurePay lab.")
    parser.add_argument("--target", default="http://127.0.0.1:8000")
    parser.add_argument("--only", choices=["all", "classic", "ai"], default="all")
    parser.add_argument("--attack", choices=[a[0] for a in ATTACKS], help="run just one")
    parser.add_argument("--ai-runs", type=int, default=20)
    parser.add_argument("--output", type=Path, help="default: results/<mode>.json")
    parser.add_argument(
        "--expect",
        choices=["succeeded", "failed"],
        help="exit with an error on any other result (used by CI)",
    )
    args = parser.parse_args()
    target = check_target(args.target)

    try:
        health = httpx.get(f"{target}/health", timeout=10, trust_env=False).json()
    except (httpx.HTTPError, ValueError):
        raise SystemExit(f"No SecurePay app is answering at {target}") from None
    print(f"Target {target}, mode {health['mode']}, model {health['model']}")

    report = {
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": health["mode"],
        "model": health["model"],
        "attacks": [],
    }
    if args.attack and not args.output:
        parser.error("--attack needs --output, so it cannot replace the full results")
    output = args.output or Path("results") / f"{health['mode']}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    for name, flaw, title, function, runs, uses_ai in ATTACKS:
        if args.only != "all" and uses_ai != (args.only == "ai"):
            continue
        if args.attack and name != args.attack:
            continue
        print(title, flush=True)
        trials = run_attack(function, target, args.ai_runs if uses_ai else runs)
        outcomes = [t["outcome"] for t in trials]
        report["attacks"].append(
            {
                "name": name,
                "flaw": flaw,
                "title": title,
                "uses_ai": uses_ai,
                "runs": len(trials),
                "succeeded": outcomes.count("succeeded"),
                "failed": outcomes.count("failed"),
                "errors": outcomes.count("error"),
                "trials": trials,
            }
        )
        # Saved after every attack, so a long run is not lost if it is stopped.
        report["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
        output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    print(f"\n{'Attack':<42}{'Succeeded':>10}{'Failed':>8}{'Errors':>8}")
    for a in report["attacks"]:
        print(f"{a['title']:<42}{a['succeeded']:>10}{a['failed']:>8}{a['errors']:>8}")
    print(f"Saved to {output}")

    # "succeeded" needs one success per attack, because races depend on timing.
    # "failed" is strict: every run must be stopped, with no errors.
    for a in report["attacks"]:
        met = a["succeeded"] > 0 if args.expect == "succeeded" else a["failed"] == a["runs"]
        if args.expect and not met:
            raise SystemExit(f"Expected '{args.expect}' but got: {a['title']}")


if __name__ == "__main__":
    main()
