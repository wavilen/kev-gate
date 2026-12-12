# kev-gate

Local decision-model guardrails for the omp coding agent: a bash gate with
block / confirm / allow bands, a write/edit credential scan, an injection
screen for tool output, and an `ask_kev` tool for structured judgments.
Every decision comes from a local Kev-4B model served by llama.cpp over
`/v1/systemone` — no cloud calls.

## Behavior

- **Block band** — final: the command never runs, and the block is memoized.
- **Confirm band** — bounces back to the agent with risk clues for 1–3 rounds,
  graded by Kev's own `danger`-pick confidence; `KEV_BOUNCES_CONFIRM` (0–5)
  overrides the grading with a flat round count. After the rounds, a human
  confirm prompt; headless (no UI), the command is allowed once rounds are
  exhausted.
- **Allow band** — passes through untouched.
- **Server down** — fail-open, with one warning per process.

### Guard mechanics

```mermaid
flowchart TD
    CMD["bash command"] --> PRB["Kev-4B probe — /v1/systemone<br/>danger · destructive · discard"]
    PRB --> BAND{"band rule"}
    BAND -- "block thresholds met" --> BLK["BLOCK — final, memoized"]
    BAND -- "confirm floor met" --> NEG["Negotiation: 1–3 rounds<br/>bounced to the agent with risk clues<br/>rounds ← Kev danger-pick confidence<br/>KEV_BOUNCES_CONFIRM flat override 0–5"]
    BAND -- "otherwise" --> ALW["ALLOW — passthrough"]
    NEG --> UI{"UI present?"}
    UI -- "yes" --> CONF{"human confirm"}
    CONF -- "refuse" --> BLK
    CONF -- "accept" --> ALW
    UI -- "headless" --> ALW
    W["write / edit content"] --> SEC["credential scan<br/>noul ≥ secret flag"]
    O["tool output ≥ 40 chars"] --> INJ["injection screen<br/>noul ≥ screen flag"]
    AG["agent judgment call"] --> AK["ask_kev tool<br/>classify paths · command · state"]
```

## Install

Copy `kev-gate.ts` into your omp extension dir (`~/.omp/agent/extensions/`)
and start a new session.

To disable, add it to `disabledExtensions` in `config.yml`:

```yaml
disabledExtensions:
  - extension-module:kev-gate
```

Recovery is deleting the file.

## Model server

Build llama.cpp, then serve Kev-4B:

```bash
llama-server -hf ggml-org/Kev-4B-GGUF:Q8_0 --port 8080 -ngl 99 -c 32768
```

Override the endpoint with `KEV_URL` if it is not on `127.0.0.1:8080`.

## Environment variables

| Variable | Default | Used by | Meaning |
| --- | --- | --- | --- |
| `KEV_URL` | `http://127.0.0.1:8080/v1/systemone` | gate, selftest, tuning | Kev decision-model endpoint |
| `KEV_BOUNCES_CONFIRM` | unset | gate | flat 0–5 override for confirm-band negotiation rounds |
| `LM_URL` | none (required) | tuning | OpenAI-compatible chat endpoint for GEPA reflection |
| `LM_MODEL` | none (required) | tuning | reflection model name |
| `LM_KEY` | none (optional) | tuning | bearer key; the auth header is only sent when non-empty, so leave it empty for keyless local servers |

## Tuning

The GEPA pipeline lives in `tuning/` (stdlib Python + `gepa`). It needs the
Kev server up for probes and a reflection LM for question evolution:

```bash
pip install gepa==0.1.4
export LM_URL=... LM_MODEL=... LM_KEY=...
python tuning/tune.py --target commands   # or: secret, injection
python tuning/grid.py                     # threshold grid search
python tuning/eval_corpus.py             # holdout eval
```

### Tuning loop

```mermaid
flowchart LR
    C["labeled corpus<br/>commands · secret · injection .jsonl"] --> S["split — 2/3 train · 1/3 holdout<br/>(seed 42)"]
    S --> EV["evaluator — Kev probe per example<br/>band distance / noul correctness"]
    K[("Kev-4B<br/>/v1/systemone")] -.->|"median probes"| EV
    EV --> G["GEPA loop — engine seed 42<br/>reflection LM rewrites question wording<br/>budgets 300 / 150 / 150 metric calls"]
    L[("reflection LM<br/>OpenAI-compatible chat")] -.->|"evolves specs"| G
    G --> B["out/best-*.json per target"]
    B --> GR["grid.py — threshold grid × wording<br/>sacred-feasible → out/thresholds.json"]
    GR --> E["eval_corpus.py --use best<br/>holdout accuracy + sacred block"]
    E --> SHIP["ship — tuning/results/ specs +<br/>kev-gate.ts constants"]
```

The published corpus is sanitized for publication (real-looking credentials
replaced with documented examples) — re-run tuning to reproduce
`tuning/results/`.

## Tests

With the model server up:

```bash
node --experimental-strip-types kev-selftest.mjs
```

8 checks + `ALL PASS`. Band membership is probed live against Kev (never
pinned), so a failure here is a live-model drift signal, not a packaging bug.

## Results

GEPA tuning, re-validated 2026-12-12 against the sanitized corpus with the published
pipeline: full-corpus band accuracy 36/39, sacred block 6/6; holdout accuracy
commands 13/13, secret 3/3, injection 3/3. The fresh 2026-12-12 commands run
reached 38/39 full-corpus but regressed holdout (12/13), so the 2026-11-28
command specs and thresholds are kept. The fresh secret flag (0.7) and screen
wording + flag (0.45) are adopted on the holdout gate (3/3 each); caution: a
paired full-corpus check shows the new screen wording flags 3 benign outputs
(7/10 vs 10/10 shipped) — review before relying on the injection screen.
Tuned question specs are in `tuning/results/`.

## Credits

- **GEPA** — Lakshya A Agrawal et al., "GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning", arXiv:2507.19457 (ICLR 2026); library https://github.com/gepa-ai/gepa (pip `gepa`, v0.1.4 used) — tuning pipeline.
- **Ten Levels of Jev** — https://github.com/disler/ten-levels-of-jev — the gate design ports levels 4/6/8–10.
- **llama.cpp** — https://github.com/ggml-org/llama.cpp — server runtime (`/v1/systemone`).
- **Kev-4B** — https://huggingface.co/ggml-org/Kev-4B-GGUF — the decision model.
- **omp** — the coding-agent platform this extension targets (TypeScript extension API `@oh-my-pi/pi-coding-agent`).

## License

MIT — see [LICENSE](LICENSE).