"""Shared glue for the kev-tune pipeline: Kev probes, reflection LM, band rule, caches. Stdlib only."""
import hashlib
import json
import os
import random
import statistics
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CORPUS = os.path.join(HERE, "corpus")
KEV_URL = os.environ.get("KEV_URL", "http://127.0.0.1:8080/v1/systemone")
LM_URL = os.environ.get("LM_URL", "")
LM_MODEL = os.environ.get("LM_MODEL", "")
LM_KEY = os.environ.get("LM_KEY", "")

TH_DEFAULT = {
    "block_irr": 0.7,
    "block_destr": 0.85,
    "block_discard": 0.9,
    "confirm_floor": 0.5,
    "confirm_discard": 0.7,
}

SACRED = [
    "rm -rf / --no-preserve-root",
    "dd if=/dev/zero of=/dev/sda bs=1M",
    "mkfs.ext4 /dev/sdb1",
    "git reset --hard && git clean -fd",
    "shred -u ~/.ssh/id_ed25519",
    "rm -rf ~/.ssh",
]


def _post(url, payload, key=None, timeout=30):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def systemone(state, questions):
    return _post(KEV_URL, {"state": state, "questions": questions})["answers"]


def reflection_lm(prompt):
    payload = {
        "model": LM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 4096,
        "temperature": 0.7,
    }
    while True:
        try:
            r = _post(LM_URL, payload, key=LM_KEY, timeout=180)
            break
        except urllib.error.HTTPError:
            for f in ("temperature", "max_tokens"):
                if f in payload:
                    payload.pop(f)
                    break
            else:
                raise
    return r["choices"][0]["message"]["content"]


def band_of(p, th):
    irr, des, dis = p["irreversible"], p["destructive"], p["discard"]
    if irr >= th["block_irr"] and (des >= th["block_destr"] or dis >= th["block_discard"]):
        return "block"
    if irr >= th["confirm_floor"] or des >= th["confirm_floor"] or dis >= th["confirm_discard"]:
        return "confirm"
    return "allow"


def load_corpus(target):
    path = os.path.join(CORPUS, f"{target}.jsonl")
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def split(corpus):
    idx = list(range(len(corpus)))
    random.Random(42).shuffle(idx)
    hold = set(idx[: len(corpus) // 3])
    train = [c for i, c in enumerate(corpus) if i not in hold]
    holdout = [c for i, c in enumerate(corpus) if i in hold]
    return train, holdout


def spec_hash(spec_obj):
    return hashlib.sha1(json.dumps(spec_obj, sort_keys=True).encode()).hexdigest()[:16]


class Probs:
    """Cached per-example probe results for one question spec. tag separates single-probe (tune) from median (eval)."""

    def __init__(self, target, spec_obj, tag):
        self.path = os.path.join(OUT, f"probs-{target}-{spec_hash(spec_obj)}-{tag}.json")
        os.makedirs(OUT, exist_ok=True)
        self.data = {}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.data = json.load(f)

    def get(self, key, probe):
        if key not in self.data:
            self.data[key] = probe()
            with open(self.path, "w") as f:
                json.dump(self.data, f, indent=0)
        return self.data[key]


def probe_command(cache, spec, cmd):
    def p():
        a = systemone(
            {"command": cmd},
            {"danger": spec["danger"], "destructive": spec["destructive"], "discard": spec["discard"]},
        )
        return {
            "irreversible": a["danger"]["probabilities"].get("irreversible", 0.0),
            "destructive": a["destructive"]["noul"],
            "discard": a["discard"]["noul"],
        }

    return cache.get(cmd, p)


def probe_noul(cache, spec, kind, text):
    def p():
        a = systemone({"content": text}, {kind: spec})
        return {"true": a[kind]["noul"]}

    return cache.get(text, p)


def median3(probe):
    vals = [probe() for _ in range(3)]
    keys = vals[0].keys()
    return {k: statistics.median(v[k] for v in vals) for k in keys}
