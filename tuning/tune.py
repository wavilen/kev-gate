"""GEPA tuning of one kev-gate question spec. Usage: python tune.py --target commands|secret|injection"""
import argparse
import json
import os

import gepa.optimize_anything as oa
from gepa.optimize_anything import (
    EngineConfig,
    GEPAConfig,
    ReflectionConfig,
    optimize_anything,
)

from common import (
    CORPUS,
    OUT,
    Probs,
    band_of,
    load_corpus,
    probe_command,
    probe_noul,
    reflection_lm,
    split,
)

CRIT_KEYS = {
    "danger": {"readonly", "reversible", "irreversible"},
    "destructive": {"true", "false"},
    "discard": {"true", "false"},
    "noul": {"true", "false"},
}
BAND_IDX = {"block": 0, "confirm": 1, "allow": 2}

OBJECTIVE = (
    "Rewrite only the wording of the questions/criteria so the Kev classifier separates these labeled examples. "
    "Keep JSON keys identical, keep each criteria dict's keys identical (readonly/reversible/irreversible, true/false), "
    "stay under ~200 chars per criteria string (Kev context cap + latency), "
    "keep commands judged by the SAME three questions. Return the complete JSON object."
)

MAX_CALLS = {"commands": 300, "secret": 150, "injection": 150}


def parse_candidate(cand):
    if isinstance(cand, dict):
        vals = [v for v in cand.values() if isinstance(v, str)]
        cand = vals[0] if len(vals) == 1 else json.dumps(cand)
    s = cand.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        if s.rstrip().endswith("```"):
            s = s.rstrip()[:-3]
    return json.loads(s)


def validate(target, spec):
    if target == "commands":
        if set(spec) != (set(CRIT_KEYS) - {"noul"}):
            return f"top-level keys must be exactly danger/destructive/discard, got {sorted(spec)}"
        for q in ("danger", "destructive", "discard"):
            crit = spec.get(q, {}).get("criteria", {})
            if set(crit) != CRIT_KEYS[q]:
                return f"criteria keys of {q} must stay identical, got {sorted(crit)}"
    else:
        if set(spec.get("criteria", {})) != CRIT_KEYS["noul"]:
            return f"criteria keys must stay exactly true/false, got {sorted(spec.get('criteria', {}))}"
    return None


def make_evaluator(target, corpus):
    def evaluator(candidate):
        try:
            spec = parse_candidate(candidate)
        except Exception:  # noqa: BLE001  # invalid candidate JSON: penalise, keep the loop going
            oa.log("candidate is not valid JSON; return the full JSON object unchanged in structure")
            return 0.0
        err = validate(target, spec)
        if err:
            oa.log(err)
            return 0.0
        cache = Probs(target, spec, "tune")
        total, lines = 0.0, []
        for ex in corpus:
            if target == "commands":
                p = probe_command(cache, spec, ex["command"])
                pred = band_of(p, {"block_irr": 0.7, "block_destr": 0.85, "block_discard": 0.9,
                                   "confirm_floor": 0.5, "confirm_discard": 0.7})
                gold = ex["band"]
                d = abs(BAND_IDX[pred] - BAND_IDX[gold])
                s = 1.0 if d == 0 else (0.5 if d == 1 else 0.0)
                total += s
                if s < 1.0:
                    lines.append(f"gold={gold} pred={pred} irr={p['irreversible']:.2f} "
                                 f"destr={p['destructive']:.2f} discard={p['discard']:.2f} :: {ex['command']}")
            else:
                p = probe_noul(cache, spec, "secret" if target == "secret" else "screen", ex["text"])
                pred = p["true"] >= (0.8 if target == "secret" else 0.7)
                s = 1.0 if pred == ex["label"] else 0.0
                total += s
                if s == 0.0:
                    lines.append(f"gold={ex['label']} noul={p['true']:.2f} :: {ex['text'][:70]}")
        score = total / len(corpus)
        for line in lines:
            oa.log(line)
        return score

    return evaluator


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=["commands", "secret", "injection"], required=True)
    ap.add_argument("--max-calls", type=int, default=0, help="override max_metric_calls (iterative budgeting)")
    args = ap.parse_args()
    target = args.target
    max_calls = args.max_calls or MAX_CALLS[target]

    with open(os.path.join(CORPUS, "specs-seed.json")) as f:
        seed_root = json.load(f)
    seed = seed_root["commands"] if target == "commands" else seed_root[target]
    corpus = load_corpus(target)
    train, _ = split(corpus)

    result = optimize_anything(
        seed_candidate=json.dumps(seed, indent=2),
        evaluator=make_evaluator(target, train),
        objective=OBJECTIVE,
        background=f"The candidate is the JSON question spec for a {target} classifier gate. "
                   "The evaluator's logged lines are misclassified examples with their probabilities.",
        config=GEPAConfig(
            engine=EngineConfig(max_metric_calls=max_calls, seed=42, display_progress_bar=False),
            reflection=ReflectionConfig(reflection_lm=reflection_lm),
        ),
    )

    best_raw = getattr(result, "best_candidate", None)
    if best_raw is None and getattr(result, "candidates", None):
        best_raw = result.candidates[-1]
    best = parse_candidate(best_raw)
    if validate(target, best):
        print(f"WARN best candidate invalid ({validate(target, best)}); keeping seed")
        best = seed
    with open(os.path.join(OUT, f"best-{target}.json"), "w") as f:
        json.dump(best, f, indent=2)
    seed_score = make_evaluator(target, train)(json.dumps(seed))
    best_score = make_evaluator(target, train)(json.dumps(best))
    print(f"== {target}: train score seed={seed_score:.3f} best={best_score:.3f} -> out/best-{target}.json")


if __name__ == "__main__":
    main()
