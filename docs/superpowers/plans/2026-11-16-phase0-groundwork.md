# Phase 0 Groundwork Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put JARVIS on a secure, measured footing: Python 3.12 worker, the four security fixes, an outbound allowlist, encrypted storage, a metrics log with a hardware ledger, a private benchmark, and a model bake-off.

**Architecture:** The FastAPI worker keeps its current shape. Each new concern is one small module under `backend/app/` with its own test file. `main.py` only wires them in. The Electron shell picks a random port and always passes a token.

**Tech Stack:** Python 3.12, FastAPI, httpx, SQLite, `cryptography` (AES-GCM), `keyring`, `psutil`, `nvidia-smi`, Ollama, Electron, Vite, `unittest`.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md` (sections Core principle, Security, Build order row 0).

## Global Constraints

- Worker Python is **3.12**, in `.venv312` at the repo root. The old `.venv` (3.14) is left alone because a running JARVIS instance holds it.
- The worker listens on `127.0.0.1` only, on a port chosen at random per launch.
- The worker refuses to start without `JARVIS_AUTH_TOKEN`. Every endpoint returns 401 without the right token. Comparison is constant-time.
- All outbound HTTP from the worker goes through `app.egress`. No other backend module constructs an `httpx` client.
- Phase 0 allowlist is empty apart from loopback (`127.0.0.1`, `localhost`, `::1`). Later phases add hosts by name.
- No secrets, benchmark prompts, or user data in the repo. They live in the data directory.
- Tests use `unittest`, run with `npm run test:backend`, and never touch the real Windows credential store (`JARVIS_VAULT_KEY` overrides it).
- New files are UTF-8 without a byte-order mark.
- Dependencies are pinned with hashes.

## Review Focus

1. **Token variable set but empty** (`JARVIS_AUTH_TOKEN=""`). Must be treated as missing: the worker refuses to start. Test in Task 2.
2. **Allowlisted host redirects to an unlisted host.** The redirect target must be blocked too. Test in Task 3.
3. **`nvidia-smi` missing or failing.** The ledger returns `gpu: null` and keeps sampling CPU and RAM. Test in Task 5.
4. **Vault blob tampered with or opened with the wrong key.** Raises `VaultError`, never returns garbage. Test in Task 4.
5. **Model returns malformed tool arguments or no tool call.** The benchmark and bake-off score it as a failure and continue; they never crash. Tests in Tasks 6 and 7.

---

## File Structure

```
backend/requirements.in          direct dependencies
backend/requirements.txt         hash-pinned lock (generated)
backend/app/security.py          token requirement and check, security status
backend/app/egress.py            the only place that builds HTTP clients; allowlist
backend/app/vault.py             AES-GCM sealing, key from Windows credential store
backend/app/metrics.py           metrics table: record, query, prune
backend/app/ledger.py            hardware sampling and budgets
backend/app/llm.py               one chat() call to Ollama, returns text, tool calls, timing
backend/app/benchmark.py         private benchmark tasks, checks, runner, summary
backend/app/main.py              wiring, endpoints (modified)
backend/bakeoff_cases.json       tool-calling cases for the bake-off
scripts/bakeoff.py               runs cases against models, writes a report
scripts/check-security.mjs       checks the built page policy and the shell's host binding
scripts/hooks/pre-commit         secret scan
desktop/main.cjs                 random port, new venv path (modified)
vite.config.ts                   strips unsafe-eval from the production page (modified)
tests/test_security.py  test_egress.py  test_vault.py  test_metrics_ledger.py  test_benchmark.py  test_bakeoff.py
docs/bakeoff/2026-11-16.md       bake-off report (generated)
```

---

### Task 1: Python 3.12 environment with hash-pinned dependencies

**Files:** Create `backend/requirements.in`; regenerate `backend/requirements.txt`; modify `desktop/main.cjs` (venv path), `package.json` (`test:backend`), `.gitignore`, `README.md`.

- [ ] Step 1: Write `backend/requirements.in` with the current pins plus `cryptography`, `keyring`, `psutil`.
- [ ] Step 2: `py -3.12 -m venv .venv312`, install `pip-tools`, run `pip-compile --generate-hashes backend/requirements.in -o backend/requirements.txt`.
- [ ] Step 3: `pip install --require-hashes -r backend/requirements.txt`.
- [ ] Step 4: Point `desktop/main.cjs`, `package.json` and the README at `.venv312`; add `.venv312/` to `.gitignore`.
- [ ] Step 5: Run `npm run test:backend`. Expected: the existing tests pass on 3.12.
- [ ] Step 6: Commit.

### Task 2: Authentication fails closed

**Files:** Create `backend/app/security.py`, `tests/test_security.py`; modify `backend/app/main.py` (`auth`, `lifespan`).

**Interfaces — Produces:**
- `security.require_token() -> str` raises `RuntimeError("JARVIS_AUTH_TOKEN is required")` when the variable is unset or empty.
- `security.token_ok(presented: str | None) -> bool` uses `hmac.compare_digest`; false when either side is missing.
- `security.status() -> dict` with keys `token_required: True`, `ollama_loopback: bool` (false when `JARVIS_OLLAMA_URL` or `OLLAMA_HOST` names a non-loopback host).
- `GET /security` returns `security.status()`.

- [ ] Step 1: Tests: `test_require_token_rejects_missing_and_empty`, `test_token_ok_matches_only_exact`, `test_every_route_requires_token` (iterates `app.routes`, calls each without a token, asserts 401), `test_lifespan_refuses_without_token`, `test_status_flags_remote_ollama`.
- [ ] Step 2: Run; expect failures.
- [ ] Step 3: Implement and wire in.
- [ ] Step 4: Run; expect pass.
- [ ] Step 5: Commit.

### Task 3: Outbound gateway

**Files:** Create `backend/app/egress.py`, `tests/test_egress.py`; modify `backend/app/main.py` (replace the three `httpx.AsyncClient(...)` uses).

**Interfaces — Produces:**
- `egress.EgressBlocked(Exception)` with attribute `host`.
- `egress.ALLOWED_HOSTS: set[str]` (empty in phase 0) and `egress.allow(host: str) -> None`.
- `egress.is_allowed(url: str) -> bool`: loopback names and allowlisted hostnames only; any other scheme than http/https is refused.
- `egress.client(**kwargs) -> httpx.AsyncClient` whose request hook raises `EgressBlocked` before any connection. The hook also fires on redirects.
- `egress.blocked_log: collections.deque` of the last 100 `(iso_time, host)` pairs.

- [ ] Step 1: Tests: `test_loopback_allowed`, `test_unlisted_host_blocked_before_connect` (uses `httpx.MockTransport` that fails the test if reached), `test_allow_adds_host`, `test_redirect_to_unlisted_host_blocked`, `test_non_http_scheme_refused`, `test_only_egress_builds_clients` (scans `backend/app/*.py` and asserts the text `httpx.AsyncClient(` and `httpx.Client(` appear only in `egress.py`).
- [ ] Step 2: Run; expect failures.
- [ ] Step 3: Implement; switch `main.py` to `egress.client`.
- [ ] Step 4: Run all tests; expect pass.
- [ ] Step 5: Commit.

### Task 4: Vault

**Files:** Create `backend/app/vault.py`, `tests/test_vault.py`.

**Interfaces — Produces:**
- `vault.VaultError(Exception)`.
- `vault.key() -> bytes` (32 bytes): from `JARVIS_VAULT_KEY` (base64) when set, otherwise from `keyring` service `JARVIS`, name `vault-key`, created on first use.
- `vault.seal(plaintext: bytes, aad: bytes = b"") -> bytes`: `b"v1" + 12-byte nonce + AES-256-GCM ciphertext`.
- `vault.unseal(blob: bytes, aad: bytes = b"") -> bytes`; raises `VaultError` on any failure.
- `vault.put(connection, name: str, value) -> None` and `vault.get(connection, name: str, default=None)`: JSON values sealed into table `secure_kv(name TEXT PRIMARY KEY, blob BLOB NOT NULL, updated_at TEXT NOT NULL)`, with the name as `aad`.
- `vault.setup(connection) -> None` creates the table.

- [ ] Step 1: Tests: `test_roundtrip`, `test_two_seals_differ`, `test_tampered_blob_raises`, `test_wrong_key_raises`, `test_wrong_aad_raises`, `test_kv_roundtrip_and_no_plaintext_in_db_file` (writes a marker string, closes the database, asserts the marker bytes are absent from the file), `test_swapped_rows_raise` (a blob stored under one name cannot be read under another).
- [ ] Steps 2–5: fail, implement, pass, commit.

### Task 5: Metrics and hardware ledger

**Files:** Create `backend/app/metrics.py`, `backend/app/ledger.py`, `tests/test_metrics_ledger.py`; modify `backend/app/main.py` (setup, sampler task, `GET /ledger`).

**Interfaces — Produces:**
- `metrics.setup(connection)`; table `metrics(id INTEGER PRIMARY KEY, ts TEXT, name TEXT, value REAL, tags TEXT)` with an index on `(name, ts)`.
- `metrics.record(connection, name: str, value: float, **tags) -> None`.
- `metrics.series(connection, name: str, since: str | None = None, limit: int = 500) -> list[dict]`.
- `metrics.prune(connection, keep_days: int = 30) -> int`.
- `ledger.BUDGET = {"vram_mb": {"desktop": 1024, "llm": 8704, "speech": 1024, "perception": 512}, "cpu_percent_avg": 5.0}`.
- `ledger.parse_nvidia_smi(text: str) -> dict | None` for the CSV line `name, memory.total, memory.used, utilization.gpu, temperature.gpu, power.draw`.
- `ledger.sample(run=subprocess.run) -> dict` with keys `ts`, `gpu` (dict or `None`), `cpu_percent`, `ram_used_mb`, `ram_total_mb`, `disk_free_gb`, `worker_cpu_percent`, `worker_rss_mb`.
- `ledger.record(connection, sample: dict) -> None` writes `gpu.vram_used_mb`, `gpu.util`, `cpu.percent`, `ram.used_mb`, `worker.cpu_percent`, `worker.rss_mb`.
- `GET /ledger` returns `{"sample": ..., "budget": BUDGET}`. A background task samples every 30 s and prunes once a day.

- [ ] Step 1: Tests: `test_record_and_series`, `test_prune_removes_old_rows`, `test_parse_nvidia_smi_line`, `test_parse_nvidia_smi_garbage_returns_none`, `test_sample_survives_missing_nvidia_smi` (injected `run` raises `FileNotFoundError`; `gpu` is `None`, CPU fields present), `test_ledger_endpoint`.
- [ ] Steps 2–5: fail, implement, pass, commit.

### Task 6: Model client and private benchmark

**Files:** Create `backend/app/llm.py`, `backend/app/benchmark.py`, `tests/test_benchmark.py`; modify `backend/app/main.py` (endpoints; `/command` and `/vision` call `llm.chat`).

**Interfaces — Produces:**
- `llm.ChatResult` dataclass: `text: str`, `tool_calls: list[dict]` (each `{"name": str, "arguments": dict}`), `eval_tokens: int`, `seconds: float`, `model: str`.
- `async llm.chat(messages: list[dict], *, model: str | None = None, tools: list[dict] | None = None, images: list[str] | None = None, timeout: float = 90.0, options: dict | None = None) -> ChatResult`. Malformed or string-encoded tool arguments are parsed when possible and otherwise become `{}`. Raises `llm.ModelUnavailable` on transport or shape errors.
- `benchmark.setup(connection)`; tables `bench_tasks(id, prompt, check_kind, check_value, tools TEXT, approved_for_cloud INTEGER DEFAULT 0, created_at)` and `bench_results(id, task_id, model, passed INTEGER, seconds REAL, eval_tokens INTEGER, output TEXT, run_at)`.
- `benchmark.check(kind: str, value: str, result: ChatResult) -> bool` for kinds `contains` (case-insensitive), `regex`, `tool` (value is a tool name, optionally `name:{"arg": "value"}` requiring those arguments to match).
- `benchmark.add_task(connection, prompt, check_kind, check_value, tools=None) -> dict`; rejects unknown kinds and invalid regexes with `ValueError`.
- `async benchmark.run(connection, model: str, ask=llm.chat) -> dict` returning `{"model", "tasks", "passed", "seconds", "eval_tokens", "passed_per_gpu_minute"}`; a task whose `ask` raises counts as failed.
- Endpoints: `GET /bench/tasks`, `POST /bench/tasks`, `POST /bench/run`, `GET /bench/summary` (latest run per model).

- [ ] Step 1: Tests: `test_chat_parses_tool_calls_and_string_arguments`, `test_chat_bad_arguments_become_empty`, `test_chat_raises_model_unavailable`, `test_check_contains_regex_tool`, `test_check_tool_with_arguments`, `test_add_task_rejects_bad_kind_and_bad_regex`, `test_run_scores_and_survives_failing_model`, `test_bench_endpoints`.
- [ ] Steps 2–5: fail, implement, pass, commit.

### Task 7: Model bake-off

**Files:** Create `backend/bakeoff_cases.json`, `scripts/bakeoff.py`, `tests/test_bakeoff.py`, `docs/bakeoff/2026-11-16.md` (generated).

**Interfaces — Produces:**
- `bakeoff_cases.json`: `{"tools": [...JARVIS tool schemas...], "cases": [{"id", "prompt", "expect": {"tool": name | null, "args": {...}}}]}`. At least 24 cases: single tool, argument extraction, choosing among similar tools, cases where no tool should be called, and two-step requests.
- `scripts/bakeoff.py --models a,b --out path`: for each model records load time, tokens per second, peak VRAM, and per-case pass or fail; writes a Markdown report with a summary table and the failed cases.
- `score(case: dict, tool_calls: list[dict]) -> bool` importable for tests. Argument comparison is case-insensitive for strings, and expected arguments are a subset.

- [ ] Step 1: Tests: `test_score_exact`, `test_score_wrong_tool`, `test_score_no_tool_expected`, `test_score_argument_subset_case_insensitive`, `test_score_malformed_calls_fail`, `test_cases_file_is_valid` (every expected tool exists in the schemas; ids unique; at least 24 cases).
- [ ] Steps 2–4: fail, implement, pass.
- [ ] Step 5: Run the bake-off on the pulled models and commit the report.

### Task 8: Shell hardening

**Files:** Modify `desktop/main.cjs` (random port), `vite.config.ts` (production page policy); create `scripts/check-security.mjs`; add `check:security` to `package.json`.

- [ ] Step 1: `scripts/check-security.mjs` fails when `dist/index.html` contains `unsafe-eval` or `ws://`, when `desktop/main.cjs` contains a fixed port literal for the worker, or when it lacks `'--host', '127.0.0.1'`.
- [ ] Step 2: Run `npm run build && npm run check:security`; expect failure.
- [ ] Step 3: `main.cjs`: get a free port by listening on port 0 on `127.0.0.1`, then start the worker on it. `vite.config.ts`: a build-only plugin rewrites the policy meta tag to drop `'unsafe-eval'` and the `ws://127.0.0.1:5173` source.
- [ ] Step 4: Run again; expect pass. Add a Python test `test_worker_not_reachable_off_loopback` that starts the worker on `127.0.0.1` and asserts a connection to the machine's LAN address is refused (skipped when the machine has no LAN address).
- [ ] Step 5: Commit.

### Task 9: Secret scan hook and checks

**Files:** Create `scripts/hooks/pre-commit`; modify `README.md` (checks section), `package.json` (`audit:backend`).

- [ ] Step 1: The hook scans staged text for private keys, GitHub and common API token shapes, and long quoted values assigned to names containing `secret`, `token`, `password`, or `api_key`. It exits non-zero and prints the file and line.
- [ ] Step 2: `git config core.hooksPath scripts/hooks`. Verify: staging a file with a fake GitHub token is refused; a normal commit passes.
- [ ] Step 3: `npm audit` and `pip-audit -r backend/requirements.txt`; record results in the commit message. Fix or note anything found.
- [ ] Step 4: Commit and push.

---

## Out of scope for phase 0, recorded so it is not forgotten

- Speech model downloads go through the Hugging Face client, not through `app.egress`. Phase 1 replaces the speech model and closes this by fetching models through a pinned, checksum-verified downloader.
- Vision scoring in the bake-off needs real webcam frames. It runs in phase 4.
- Electron fuses and packaging belong to the packaging milestone.
