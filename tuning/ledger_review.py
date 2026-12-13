"""Cluster the kev-gate miss ledger (misses.jsonl) for human review. Stdlib only.

Reads one JSON object per line, clusters by (policy, first token of command),
and prints per-cluster count, kev/laya/final band distributions, up to 3 example
commands, and proposed corpus lines {"command": …, "band": <final>} for review.
Proposals only — never appends to the corpus. Run from tuning/:
    python3 ledger_review.py [--log PATH]
"""
import argparse
import json
import os
import sys
from collections import defaultdict

# Same env/path default as kev-gate.ts MISS_LOG.
DEFAULT_LOG = os.environ.get(
    "KEV_MISS_LOG",
    os.path.join(os.environ.get("HOME", ""), ".omp", "tools", "kev-tune", "out", "misses.jsonl"),
)


def main() -> None:
    ap = argparse.ArgumentParser(description="Cluster the kev-gate miss ledger for review")
    ap.add_argument("--log", default=DEFAULT_LOG, help="miss ledger path (default: $KEV_MISS_LOG)")
    args = ap.parse_args()
    if not os.path.exists(args.log):
        sys.exit(f"no miss ledger at {args.log} yet")

    clusters: dict = defaultdict(list)
    with open(args.log) as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            tok = e.get("command", "").split()
            clusters[(e.get("policy"), tok[0] if tok else "?")].append(e)

    print(f"{sum(len(v) for v in clusters.values())} entries, {len(clusters)} clusters\n")
    for (policy, tok), rows in sorted(clusters.items(), key=lambda kv: -len(kv[1])):
        print(f"== policy={policy!r} token={tok!r} count={len(rows)}")
        for field in ("kev", "laya", "final"):
            d = defaultdict(int)
            for r in rows:
                d[r.get(field)] += 1
            print(f"   {field}: " + ", ".join(f"{k}={v}" for k, v in sorted(d.items(), key=lambda x: str(x[0]))))
        for r in rows[:3]:
            print(f"   eg {r.get('command')!r} outcome={r.get('outcome')} tb={r.get('tb')}")
            print(f'      propose: {json.dumps({"command": r.get("command"), "band": r.get("final")})}')
        print()


if __name__ == "__main__":
    main()