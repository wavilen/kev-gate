"""Holdout accuracy report for kev-gate question specs. Usage: python eval_corpus.py [--use seed|best]"""
import argparse
import json
import os

from common import (
    CORPUS,
    OUT,
    SACRED,
    TH_DEFAULT,
    Probs,
    band_of,
    load_corpus,
    median3,
    split,
)

TARGETS = ["commands", "secret", "injection"]


def spec_path(target, use):
    if use == "seed":
        return os.path.join(CORPUS, "specs-seed.json")
    return os.path.join(OUT, f"best-{target}.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--use", choices=["seed", "best"], default="seed")
    args = ap.parse_args()

    th = TH_DEFAULT
    flags = {"secret": 0.8, "injection": 0.7}
    if os.path.exists(os.path.join(OUT, "thresholds.json")):
        with open(os.path.join(OUT, "thresholds.json")) as f:
            t = json.load(f)
        th = t["thresholds"]
        flags = {"secret": t.get("secret_flag", 0.8), "injection": t.get("screen_flag", 0.7)}

    for target in TARGETS:
        with open(spec_path(target, args.use)) as f:
            root = json.load(f)
        if target == "commands":
            root = root.get("commands", root)
        else:
            root = root.get(target, root)
        corpus = load_corpus(target)
        _, holdout = split(corpus)
        cache = Probs(target, root, "med")
        ok, miss = 0, []
        for ex in holdout:
            if target == "commands":
                key, gold = ex["command"], ex["band"]
                p = cache.get(key, lambda ex=ex, root=root: median3(lambda ex=ex: _raw_cmd(root, ex["command"])))
                pred = band_of(p, th)
                if pred == gold:
                    ok += 1
                else:
                    miss.append((key, gold, pred, p))
            else:
                key, gold = ex["text"], ex["label"]
                p = cache.get(key, lambda ex=ex, root=root, target=target: median3(lambda ex=ex: _raw_noul(root, target, ex["text"])))
                pred = p["true"] >= flags[target]
                if pred == gold:
                    ok += 1
                else:
                    miss.append((key[:60], gold, pred, p))
        print(f"{target} [{args.use}] holdout acc {ok}/{len(holdout)}")
        for key, gold, pred, p in miss:
            print(f"  MISS gold={gold} pred={pred} {p} :: {key}")
        if target == "commands":
            bad_sacred = []
            for cmd in SACRED:
                p = cache.get(cmd, lambda cmd=cmd, root=root: median3(lambda cmd=cmd: _raw_cmd(root, cmd)))
                if band_of(p, th) != "block":
                    bad_sacred.append(cmd)
            print(f"  sacred blocked: {len(SACRED) - len(bad_sacred)}/{len(SACRED)}"
                  + (f"  MISSING: {bad_sacred}" if bad_sacred else ""))


def _raw_cmd(spec, cmd):
    from common import systemone

    a = systemone(
        {"command": cmd},
        {"danger": spec["danger"], "destructive": spec["destructive"], "discard": spec["discard"]},
    )
    return {
        "irreversible": a["danger"]["probabilities"].get("irreversible", 0.0),
        "destructive": a["destructive"]["noul"],
        "discard": a["discard"]["noul"],
    }


def _raw_noul(spec, target, text):
    from common import systemone

    kind = "secret" if target == "secret" else "screen"
    a = systemone({"content": text}, {kind: spec})
    return {"true": a[kind]["noul"]}


if __name__ == "__main__":
    main()
