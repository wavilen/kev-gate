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

GEPA tuning, 2026-11-28: full-corpus band accuracy 36/39, sacred block 6/6.
Tuned question specs are in `tuning/results/`.

## Credits

- **GEPA** — Lakshya A Agrawal et al., "GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning", arXiv:2507.19457 (ICLR 2026); library https://github.com/gepa-ai/gepa (pip `gepa`, v0.1.4 used) — tuning pipeline.
- **Ten Levels of Jev** — https://github.com/disler/ten-levels-of-jev — the gate design ports levels 4/6/8–10.
- **llama.cpp** — https://github.com/ggml-org/llama.cpp — server runtime (`/v1/systemone`).
- **Kev-4B** — https://huggingface.co/ggml-org/Kev-4B-GGUF — the decision model.
- **omp** — the coding-agent platform this extension targets (TypeScript extension API `@oh-my-pi/pi-coding-agent`).

## License

MIT — see [LICENSE](LICENSE).