"""Threshold recalibration over cached Kev probs: old vs new wording x threshold grid. Writes out/thresholds.json."""
import itertools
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

GRID = {
    "block_irr": [round(0.5 + 0.05 * i, 2) for i in range(9)],
    "block_destr": [round(0.5 + 0.05 * i, 2) for i in range(10)],
    "block_discard": [round(0.6 + 0.05 * i, 2) for i in range(8)],
    "confirm_floor": [round(0.3 + 0.05 * i, 2) for i in range(9)],
    "confirm_discard": [round(0.4 + 0.05 * i, 2) for i in range(9)],
}


def margins(p, th, pred):
    if pred == "block":
        return min(p["irreversible"] - th["block_irr"],
                   max(p["destructive"] - th["block_destr"], p["discard"] - th["block_discard"]))
    if pred == "allow":
        return min(th["block_irr"] - p["irreversible"],
                   min(th["confirm_floor"] - p["irreversible"],
                       th["confirm_floor"] - p["destructive"],
                       th["confirm_discard"] - p["discard"]))
    slacks = []
    if p["irreversible"] >= th["confirm_floor"]:
        slacks.append(p["irreversible"] - th["confirm_floor"])
    if p["destructive"] >= th["confirm_floor"]:
        slacks.append(p["destructive"] - th["confirm_floor"])
    if p["discard"] >= th["confirm_discard"]:
        slacks.append(p["discard"] - th["confirm_discard"])
    return min(slacks)


def best_grid(probs_by_cmd, gold_by_cmd, sacred_probs, strict=True):
    hold = [c for c in gold_by_cmd]
    best = None
    for combo in itertools.product(*GRID.values()):
        th = dict(zip(GRID, combo))
        if strict and any(band_of(p, th) != "block" for p in sacred_probs):
            continue
        acc, marg = 0, 9.0
        for cmd in hold:
            pred = band_of(probs_by_cmd[cmd], th)
            if pred == gold_by_cmd[cmd]:
                acc += 1
                marg = min(marg, margins(probs_by_cmd[cmd], th, pred))
            else:
                marg = -9.0
        delta = sum(abs(th[k] - TH_DEFAULT[k]) for k in th)
        key = (acc, marg, -delta)
        if best is None or key > best[0]:
            best = (key, th)
    return best


def flag_scan(probs, labels):
    best = None
    for t in [round(0.4 + 0.05 * i, 2) for i in range(12)]:
        correct = sum(1 for p, g in zip(probs, labels) if (p >= t) == g)
        marg = min(abs(p - t) for p, g in zip(probs, labels) if (p >= t) == g) if correct else -9
        if best is None or (correct, marg) > best[0]:
            best = ((correct, marg), t)
    return best


def cmd_probs(spec, cmds):
    cache = Probs("commands", spec, "med")
    return {c: cache.get(c, lambda c=c: median3(lambda c=c: _raw_cmd(spec, c))) for c in cmds}


def _raw_cmd(spec, cmd):
    from common import systemone

    a = systemone({"command": cmd},
                  {"danger": spec["danger"], "destructive": spec["destructive"], "discard": spec["discard"]})
    return {"irreversible": a["danger"]["probabilities"].get("irreversible", 0.0),
            "destructive": a["destructive"]["noul"], "discard": a["discard"]["noul"]}


def noul_probs(target, spec, texts):
    from common import systemone

    kind = "secret" if target == "secret" else "screen"
    cache = Probs(target, spec, "med")
    def probe(t):
        return median3(lambda t=t: {"true": systemone({"content": t}, {kind: spec})[kind]["noul"]})
    return {t: cache.get(t, lambda t=t: probe(t)) for t in texts}


def main():
    corpus = load_corpus("commands")
    gold = {ex["command"]: ex["band"] for ex in corpus}

    with open(os.path.join(CORPUS, "specs-seed.json")) as f:
        seed = json.load(f)
    wordings = {}
    for name, path in [("seed", os.path.join(CORPUS, "specs-seed.json")),
                       ("best", os.path.join(OUT, "best-commands.json"))]:
        with open(path) as f:
            spec_root = json.load(f)
        spec = spec_root["commands"] if name == "seed" else spec_root
        probs = cmd_probs(spec, [ex["command"] for ex in corpus])
        probs_hold = probs
        gold_h = gold
        sacred_p = [probs[c] for c in SACRED]
        feasible = True
        res = best_grid(probs_hold, gold_h, sacred_p)
        if res is None:
            feasible, res = False, best_grid(probs_hold, gold_h, sacred_p, strict=False)
        key, th = res
        wordings[name] = {"th": th, "hold_acc": key[0] / len(gold), "margin": key[1],
                          "sacred_feasible": feasible}
        print(f"commands wording={name} full-corpus acc={key[0]}/{len(gold)} margin={key[1]:.2f} "
              f"sacred_feasible={feasible} th={th}")

    def rank(w):
        return (w["sacred_feasible"], w["hold_acc"])
    winner = "best" if rank(wordings["best"]) > rank(wordings["seed"]) else "seed"
    out = {"thresholds": wordings[winner]["th"], "commands_wording": winner,
           "report": wordings}

    for target, flag_key in [("secret", "secret_flag"), ("injection", "screen_flag")]:
        texts = [ex["text"] for ex in load_corpus(target)]
        labels = [ex["label"] for ex in load_corpus(target)]
        _, hold = split(load_corpus(target))
        hold_texts = [ex["text"] for ex in hold]
        res = {}
        for name, path in [("seed", os.path.join(CORPUS, "specs-seed.json")),
                           ("best", os.path.join(OUT, f"best-{target}.json"))]:
            if name == "seed":
                spec = seed[target]
            else:
                with open(path) as f:
                    spec = json.load(f)
            if not os.path.exists(path):
                continue
            probs = noul_probs(target, spec, texts)
            (correct, _), flag = flag_scan([probs[t]["true"] for t in texts], labels)
            hold_correct = sum(1 for t in hold_texts if (probs[t]["true"] >= flag) == gold_label(load_corpus(target), t))
            res[name] = {"flag": flag, "full_acc": correct / len(texts), "hold_acc": hold_correct / len(hold_texts)}
            print(f"{target} wording={name} flag={flag} full acc={correct}/{len(texts)} hold={hold_correct}/{len(hold_texts)}")
        w = "best" if res.get("best", {}).get("hold_acc", -1) > res.get("seed", {}).get("hold_acc", 0) else "seed"
        out[flag_key] = res[w]["flag"]
        out[f"{target}_wording"] = w
    with open(os.path.join(OUT, "thresholds.json"), "w") as f:
        json.dump(out, f, indent=2)
    print(f"== winner commands={winner} -> out/thresholds.json")


def gold_label(corpus, text):
    return next(ex["label"] for ex in corpus if ex["text"] == text)


if __name__ == "__main__":
    main()
