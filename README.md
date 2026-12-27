<div align="center">
  <img src="docs/assets/logo.svg" alt="LeanPilot" width="620">
  <p><strong>A self-built terminal AI agent for Lean 4 formal proofs.</strong><br>
  Written from scratch — no coding-agent framework, no extension packs, <strong>zero third-party runtime dependencies</strong>.</p>
  <p>
    <a href="README.md">English</a> ·
    <a href="README.zh-CN.md">简体中文</a> ·
    <a href="README.ja.md">日本語</a> ·
    <a href="README.ko.md">한국어</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-v0.8.0-2f81f7?style=flat-square" alt="version">
    <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="python">
    <img src="https://img.shields.io/badge/runtime%20dependencies-0-3fb950?style=flat-square" alt="dependencies">
    <img src="https://img.shields.io/badge/tools-16-8957e5?style=flat-square" alt="tools">
    <img src="https://img.shields.io/badge/tests-129%20passed-3fb950?style=flat-square" alt="tests">
    <img src="https://img.shields.io/badge/license-MIT-f0b429?style=flat-square" alt="license">
  </p>
</div>

---

**LeanPilot** is a terminal-native AI agent that works on Lean 4 projects the way a coding agent works on ordinary code: you describe the goal in natural language, it reads files, searches local sources and the web, checks proof goals, tries tactics safely, edits the proof, runs `lake build`, and finally passes an independent verification gate. It speaks both OpenAI-compatible and Anthropic APIs (tested primarily with DeepSeek), runs on Linux, macOS and Windows PowerShell, and keeps every byte of its runtime logic inside the Python standard library — **16 tools, 0 dependencies**.

Unlike a general-purpose coding agent wrapped with a Lean prompt, LeanPilot is designed around proof state: it can query the exact goal at a source position, trial-run a tactic without touching the file, maintain a dependency-ordered proof blueprint, and verify that no `sorry`, custom axiom, or altered theorem statement slips through.

## Why LeanPilot

- **From scratch, not a fork.** Every module — agent loop, LLM clients, terminal UI, Lean LSP client, paper parsers — is self-developed.
- **Proof-aware toolchain.** Goal inspection, single-step tactic trial, semantic theorem search, blueprint scheduling, and an axiom-checking verification gate.
- **Research-friendly.** Search arXiv / Semantic Scholar, pull theorem statements out of LaTeX sources, and match them to candidate Mathlib declarations.
- **Predictable cost.** Token usage is printed after every turn; repeated identical tool calls are blocked from the third attempt; context is trimmed automatically.
- **Pleasant to live in.** Rounded banner, spinner while the model thinks, ✓ / ✗ icons for tool results, Enter-to-approve confirmations, Tab completion, persistent history, and a one-command setup wizard.

## See it in action

All screenshots below are rendered from **real terminal sessions** (captured over a pty, then drawn to SVG by [`scripts/ansi_to_svg.py`](scripts/ansi_to_svg.py)) against a small `showcase` Lean project with a DeepSeek `deepseek-flash` model.

### 1. Configure once — `leanpilot --setup`

Answer five prompts; LeanPilot writes `~/.leanpilot/config.json` with `600` permissions. The API key is hidden while typing.

<img src="docs/screenshots/01-setup.svg" alt="leanpilot setup wizard" width="777">

### 2. Launch — banner, `/help`, `/status`

The banner shows model, provider, masked key, working directory and the tool count. `/status` reports cumulative tokens and blueprint progress.

<img src="docs/screenshots/02-startup.svg" alt="leanpilot startup banner, /help and /status" width="912">

### 3. Ask in natural language — inspect, trial, edit, check

> *"Prove `Showcase.mul_one` in Basic.lean: check the goal with `lean_goal`, trial the tactic with `lean_step`, then `edit`, `lean_check`, update the blueprint and run `lean_verify`."*

The agent inspected the blueprint, read the file, queried the goal `⊢ n * 1 = n`, trial-ran `induction n with | zero => rfl | succ k ih => rw [Nat.succ_mul, ih]` via `lean_step` (no remaining goals, no warnings), wrote the proof back with `edit`, and compiled with `lean_check`.

<img src="docs/screenshots/03-proof-flow.svg" alt="leanpilot proof workflow: blueprint, read, lean_goal, lean_step, edit, lean_check" width="984">

### 4. Independent verification gate — theorem and whole project

`lean_verify` checks four things: no `sorry` in any target, no custom `axiom`, `#print axioms` restricted to `propext` / `Classical.choice` / `Quot.sound`, and the statement matching the blueprint word-for-word. Passing the single theorem marks the blueprint node as `proved`; calling `lean_verify` with the blueprint alone then re-verifies every proved node file by file.

<img src="docs/screenshots/04-verify.svg" alt="leanpilot lean_verify single theorem and project-level verification" width="984">

## Quick start

**Requirements:** Python ≥ 3.10. Lean 4 is optional for the Lean tools — install it via [elan](https://github.com/leanprover/elan) and make sure `lean` / `lake` are on `PATH` or in `~/.elan/bin`.

```bash
git clone https://github.com/lizhengyang-byte/leanpilot.git
cd leanpilot
pip install .
```

Or run without installing:

```bash
python3 -m leanpilot --version
```

Then configure and start:

```bash
leanpilot --setup        # interactive wizard → ~/.leanpilot/config.json
cd /path/to/lean-project
leanpilot                # interactive session
```

Non-interactive single shot:

```bash
leanpilot -p "Read Proofs.lean, fill the sorry in Demo.mul_one and verify it"
```

Run `leanpilot --help` for all flags.

## Configuration

Precedence: command-line flags > environment variables > `~/.leanpilot/config.json`.

| Variable | Purpose |
|---|---|
| `LEANPILOT_PROVIDER` | `openai` (OpenAI-compatible, default) or `anthropic` |
| `LEANPILOT_API_KEY` | Generic API key |
| `LEANPILOT_BASE_URL` | API base URL |
| `LEANPILOT_MODEL` | Model name |
| `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | Auto-detected per vendor |
| `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | Optional, improves web search (keyless fallback otherwise) |
| `LEANPILOT_MATHLIB_PATH` | Extra Mathlib root for local `lean_search` |
| `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_S2_URL` / `LEANPILOT_ARXIV_EPRINT_URL` | Override paper endpoints |
| `LEANPILOT_LEANSEARCH_URL` / `LEANPILOT_LOOGLE_URL` | Override theorem search endpoints |
| `SEMANTIC_SCHOLAR_API_KEY` | Optional, lifts Semantic Scholar rate limits |
| `NO_COLOR` | Disable colors and animations |

Example `~/.leanpilot/config.json` (created by `--setup`, chmod `600`):

```json
{
  "provider": "openai",
  "api_key": "sk-...",
  "base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",
  "max_steps": 30,
  "timeout": 300
}
```

PowerShell and bash examples:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:LEANPILOT_MODEL   = "deepseek-chat"
```

```bash
export DEEPSEEK_API_KEY="sk-..."
```

`--setup` offers presets for DeepSeek, OpenAI and Anthropic; keys are never printed or committed (the banner only shows e.g. `sk-***2e13`).

## Usage

| Flag | Description |
|---|---|
| `-p, --print TASK` | One-shot run, exits afterwards (no confirmation prompts) |
| `-y, --yes` | Skip per-tool confirmations in interactive mode |
| `--setup` | Interactive configuration wizard |
| `--model` / `--base-url` / `--api-key` / `--provider` | Temporarily override configuration |
| `--max-steps N` | Max model calls per task (default 30) |
| `--max-tokens N` | Max tokens per reply |
| `--version` | Print version |

In-session commands: `/clear` resets context and usage, `/status` shows model, usage and blueprint progress, `/help` shows help, `/exit` (or `Ctrl-D`) quits. Type `/` then `Tab` to complete; arrow keys walk history stored in `~/.leanpilot/history`. End a line with `\` to continue a long task on the next line. When a mutating tool asks for confirmation: `Enter` or `y` allows, `n` denies, `a` allows all for the session.

On Windows the `bash` tool automatically switches to `powershell -Command`.

## The 16 tools

| Tool | What it does | Notes |
|---|---|---|
| `read` | Read a text file | Line numbers; `offset` / `limit` paging; lists directories |
| `write` | Create or overwrite a file | Creates parent directories |
| `edit` | Exact string replacement | `old_string` must match uniquely; `replace_all=true` replaces every occurrence |
| `bash` | Run a shell command | Combined output + exit code; default timeout 120 s (max 600 s); long output keeps head and tail |
| `web_search` | Web search | Title / URL / snippet; 5 results by default; Tavily → Brave → DuckDuckGo → Bing fallback |
| `web_fetch` | Fetch page text | Strips scripts/styles, extracts main text (default 20k chars) |
| `lean_build` | `lake build [targets]` | Structured errors / warnings; detects the false success when `defaultTargets` is unset; timeout 600 s (max 1800 s) |
| `lean_check` | Check one Lean file | `lake env lean <file>` or `lean <file>`; error and warning lists |
| `lean_diagnostics` | Live LSP diagnostics | Errors / warnings / info with 1-based line and column |
| `lean_goal` | Proof goal at a position | 1-based line, column; returns `case … ⊢ …`; says so explicitly when there is no goal |
| `lean_step` | Trial-run one tactic line | `mode=insert` (default, indentation follows the line, +2 after `by`) or `mode=replace` (for `sorry` / `skip`); returns remaining goals and new diagnostics without writing the file |
| `lean_search` | Theorem search | `source=auto` (local then online) / `local` / `leansearch` / `loogle`; name, type, module, docs, local location; reports each fallback reason |
| `paper_search` | Paper search | `source=auto` (arXiv then Semantic Scholar) / `arxiv` / `s2`; title, authors, year, links, abstract |
| `paper_theorems` | Theorem list from a paper | arXiv id / URL / local `.tex`; parses theorem-like LaTeX environments (title, label, line, statement); `match_mathlib=true` proposes Mathlib candidates for the first 6; `save_tex` saves merged source; LaTeX-only (pure PDF reports an error) |
| `blueprint` | Persistent proof blueprint | `action=init / add / update / status / next / show / graph`; nodes carry `id`, `statement`, `lean_name`, `file`, `deps`, `status` (`pending` / `proved` / `failed` / `blocked`), `notes`; default file `leanpilot_blueprint.json`; `next` only returns nodes whose dependencies are all proved; rejects cycles, unknown deps, duplicate ids |
| `lean_verify` | Independent verification gate | ① no `sorry` (or target must not depend on `sorryAx`); ② no custom `axiom` declarations; ③ `#print axioms` limited to `propext` / `Classical.choice` / `Quot.sound`; ④ statement compared with the blueprint word-for-word (whitespace folded); ⑤ with only `blueprint` given, verifies every proved node grouped by file and summarizes (project-level gate). Lists every failure reason |

**Lean tool notes.** The LSP session is reused per project root and resynchronized when the file hash changes; a timed-out request closes the process and the next call restarts it. A large Mathlib project must have its dependency cache ready — warm it with `lean_build` or `lake exe cache get` first. `lean_build` / `lean_check` terminate the whole child process tree on timeout.

**Search notes.** Local `lean_search` scans `.lean` declarations under the current directory (and `LEANPILOT_MATHLIB_PATH` or `.lake/packages/mathlib/Mathlib`) with a 6-second budget, skipping `.lake` / `.git`. LeanSearch uses `POST https://leansearch.net/search`; Loogle uses `GET https://loogle.lean-lang.org/json?query=...`; if a service misbehaves LeanPilot degrades and reports why.

**Blueprint & verify notes.** The blueprint is plain JSON you can read, diff and commit; it is the single source of truth for resuming work. The intended loop is: plan (`init` / `add`) → prove (`next` picks nodes) → fix (`lean_check` / `lean_diagnostics`) → accept (`lean_verify` passes, then `update status=proved`). The system prompt encodes this discipline. `lean_verify` writes a temporary copy (`__leanpilot_verify_<file>.lean` with `#print axioms` appended) and deletes it afterwards; source files are never modified. Namespaces are tracked to build fully qualified names.

## Design and architecture

- **Agent loop:** request model → stream tool calls → execute → feed results back, until a plain answer or `--max-steps`. Each turn emits a `thinking` event the CLI turns into a spinner.
- **Context protection:** hard truncation of individual tool results, automatic compression of the oldest oversized tool outputs when history grows, and a loop guard that blocks the 3rd consecutive identical tool call.
- **Resilience:** retries on 429 / 500 / 502 / 503 / 504 / 529 (3 attempts, `Retry-After` respected up to 10 s).
- **Terminal UI:** truecolor / 256-color palette with `NO_COLOR` and `TERM=dumb` fallbacks, ASCII icon fallback for non-UTF-8 terminals, readline completion and history saved across sessions.

```
leanpilot/
├── leanpilot/
│   ├── cli.py        CLI entry: interactive loop, one-shot mode, setup wizard, continuation lines
│   ├── config.py     Config loading, vendor presets and auto-detection
│   ├── llm.py        OpenAI-compatible / Anthropic clients, message conversion, retries
│   ├── agent.py      Agent loop, history compression, loop guard
│   ├── prompt.py     System prompt
│   ├── ui.py         Colors, icons, banner, spinner, confirmation prompt
│   ├── lean_lsp.py   Minimal Lean 4 LSP client (stdlib only)
│   └── tools/
│       ├── __init__.py    Tool registry and confirmation gate
│       ├── fs.py         read / write / edit
│       ├── bash.py       bash / PowerShell
│       ├── web.py        web_search / web_fetch
│       ├── lean.py       lean_build / lean_check / lean_diagnostics / lean_goal / lean_step
│       ├── lean_search.py lean_search (local / LeanSearch / Loogle)
│       ├── papers.py     paper_search / paper_theorems
│       ├── blueprint.py  blueprint
│       └── verify.py     lean_verify
├── tests/            129 tests (4 online tests skipped by default)
├── scripts/          ansi_to_svg.py — render real pty captures into README screenshots
├── docs/             ROADMAP.md, screenshots/, assets/
├── CHANGELOG.md
└── pyproject.toml
```

## Testing

```bash
python -m unittest discover -s tests -v
```

129 tests: unit tests for every tool, CLI end-to-end tests that spin up a local fake OpenAI-compatible server and drive the full model → tool call → result → final answer loop (no real key needed), real Lean integration tests (require `lean` / `lake`), and 4 online tests that are skipped unless `LEANPILOT_ONLINE_TESTS=1`.

## Roadmap

- **v0.1** Core: six tools, dual APIs, interactive / one-shot modes, token usage display.
- **v0.2** Lean layer: build, file check, LSP diagnostics, goal query, single-step tactic trial.
- **v0.3** Theorem search: local sources + LeanSearch + Loogle with graceful fallback.
- **v0.4** Papers: arXiv / Semantic Scholar search, LaTeX theorem extraction, Mathlib candidate matching.
- **v0.5** Long-horizon orchestration: JSON proof blueprint with dependency scheduling; independent verification gate.
- **v0.6** Robustness: transient retries, loop guard, project-level verification, `/status`.
- **v0.7** Terminal experience: redesigned UI, spinner, Enter-to-approve, Tab completion and history.
- **v0.8** Human polish: `--setup` wizard, multi-line continuation, actionable error hints; this README with multilingual versions and real terminal screenshots.

Details in [docs/ROADMAP.md](docs/ROADMAP.md) (Chinese) and [CHANGELOG.md](CHANGELOG.md) (Chinese).

## Versioning

Semantic Versioning (`MAJOR.MINOR.PATCH`); while `0.x`, minor bumps add capabilities. Every release is tagged locally (`v0.1.0` … `v0.8.0`) and recorded in [CHANGELOG.md](CHANGELOG.md). Commits use conventional prefixes: `feat` / `fix` / `docs` / `test` / `chore` / `refactor`.

## License

[MIT](LICENSE)

## Acknowledgements

LeanPilot stands on the Lean 4 and Mathlib communities, and integrates with LeanSearch, Loogle, arXiv and Semantic Scholar. It is an independent tool and is not affiliated with these projects.
