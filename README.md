# Workbench (`trippstack`)

[![CI](https://github.com/tcashel/workbench/actions/workflows/ci.yml/badge.svg)](https://github.com/tcashel/workbench/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

One zero-config engineering workbench shared across **Claude Code**, **Codex**, **OpenCode**, and **Antigravity (`agy`)** — loaded from a single `plugins/workbench/skills/` directory with no duplicated skill files, no hardcoded model names, and no `npm install` step.

## Why these five skills

Most coding-agent workflows fail in the same five places. Each skill in `workbench` exists to close one of those failure modes without adding ceremony:

| Skill | Failure mode it prevents | How it works |
|---|---|---|
| **`lead`** *(skill + session agent)* | **Goal drift & endless polish loops.** Agents refactor unrelated files, chase synthetic scores, or trap PRs in 5-round review cycles. | Splits work into **Jam** (fast throwaway prototypes, contrasting options) vs. **Ship** (one-sentence user-visible finish line + frozen out-of-scope). Caps review churn with a `git diff --shortstat` scope-creep stop and optional 8-line cross-session Outcome Notes. |
| **`bridge`** *(Python CLI + council)* | **Single-model blind spots & checkout collisions.** Calling one model family misses obvious bugs; letting a second agent edit your live checkout corrupts work or trips on build artifacts. | Zero-setup stdlib Python bridge across **`claude`**, **`codex`**, **`opencode`**, and **`agy`** using each CLI's own configured default model. Runs parallel `council` across whichever providers are installed, severity-gated cross-family reviews (`blocker`/`should`/`nit` with anti-padding rules), and `--worktree` + `--lease` isolation with fail-closed drift detection. |
| **`ship`** | **Opaque mega-PRs & `sleep`-loop babysitting.** Agents dump 800-line diffs with implementation inventories, wait on slow advisory bots, or break on GitHub Enterprise Server. | Uses `gh stack` on `github.com` (and plain Git stacked branches on GitHub Enterprise Server), writes problem-first PRs with a concise **Reviewer map**, watches CI with `gh pr checks --watch --fail-fast`, and enforces a live merge gate without ever using `--admin`. |
| **`catch-up`** | **Blindly rebasing stale branches that no longer fit.** A clean Git rebase does not prove an old PR wasn't superseded or broken by newer architecture on `main`. | Checks live Git and GitHub **first** to pick **DROP vs. CONTINUE** (borderline → Continue, cleanup strictly by recorded handle). Audits base-branch conceptual conflicts (`MODERNIZE` / `REWORK` / `CLOSE`) and outputs a 15-second ELI5 (*What this is / Where it's at / What's left / Next step*). |
| **`retro`** | **Harness rot.** Prompt rules written for last year's models quietly slow down newer models and crowd out actual shipping. | Reads 14 days of real `juice` session history and Git commits to measure shipping-vs-ops ratio, flag runaway sessions, cut obsolete scaffolds, and surface previously tabled ideas worth re-testing on stronger models. |

### How they fit together

```text
New task         ──▶  lead (Jam / Ship + finish line)
                        │
                        ├──▶  bridge (parallel council / severity-gated reviewer / --worktree slice)
                        │
                        └──▶  ship (stacked PR + problem-first Reviewer map → CI watch → merge gate)

Stale branch/PR  ──▶  catch-up (live Git/GitHub check → DROP vs CONTINUE → conceptual rebase → 15s ELI5)

Every ~2 weeks   ──▶  retro (Juice + Git audit → shed obsolete scaffolds & pick re-tests)
```

## Install

All four hosts load from the exact same `plugins/workbench/` directory.

### Claude Code

```bash
claude plugin marketplace add tcashel/workbench
claude plugin install workbench@trippstack
```

Start a whole session as the lead with `claude --agent workbench:lead`, or invoke inside any running session with `/workbench:lead`, `/workbench:bridge`, `/workbench:ship`, `/workbench:catch-up`, `/workbench:retro`.

### Codex (CLI and Desktop)

```bash
codex plugin marketplace add https://github.com/tcashel/workbench.git
codex plugin add workbench@trippstack
```

Invoke with `$lead`, `$bridge`, `$ship`, `$catch-up`, `$retro` in any task.

### Antigravity (`agy`)

Clone this repo and install the plugin folder:

```bash
agy plugin install /path/to/workbench/plugins/workbench
```

Start a session with `agy --agent workbench:lead` or invoke the skills directly.

### OpenCode (V2)

OpenCode discovers skills directly from the shared `skills/` directory with live reload — no copying needed.

1. Clone this repo (for example, to `~/repos/personal/workbench`).
2. Add the shared `skills/` directory to `~/.config/opencode/opencode.jsonc` (or `opencode.json`):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "skills": [
    "~/repos/personal/workbench/plugins/workbench/skills"
  ]
}
```

3. *(Optional)* Symlink the session-wide `lead` agent so you can select `lead` as a primary agent in OpenCode:

```bash
mkdir -p ~/.config/opencode/agents
ln -s ~/repos/personal/workbench/plugins/workbench/agents/lead.md ~/.config/opencode/agents/lead.md
```

Load any skill with `@lead`, `@bridge`, `@ship`, `@catch-up`, or `@retro` (or let the model invoke it via the `skill` tool).

### Portable standalone (`npx skills`)

For any other host supporting the Agent Skills standard:

```bash
npx skills add https://github.com/tcashel/workbench.git --list
```

### Referencing from a team marketplace (no vendoring)

Both Claude Code and Codex support referencing `workbench` from another marketplace's `.claude-plugin/marketplace.json` via a pinned `git-subdir` entry (zero vendored files, immutable commit SHA):

```json
{
  "name": "workbench",
  "source": {
    "source": "git-subdir",
    "url": "https://github.com/tcashel/workbench.git",
    "path": "plugins/workbench",
    "ref": "v1.1.0",
    "sha": "6caa46de27e0e8ff27e4db105a1335c1ebccc3e6"
  },
  "version": "1.1.0",
  "description": "Accountable lead workflow, multi-provider agent bridge and council (Claude Code, Codex, OpenCode, Antigravity), stacked-PR shipping, stale-work catch-up, and Juice-powered retros."
}
```

## Prerequisites

- **Required for `bridge`:** Python 3.10+, Git, macOS or Linux, and at least one authenticated provider CLI on `PATH` (`claude`, `codex`, `opencode`, `agy`).
- **Optional:** `gh stack` for stacked PRs on `github.com` (falls back to plain Git branch stacking on GitHub Enterprise Server), and `juice` for `retro` and cross-session recall in `lead` / `catch-up`.

## Verification

Run the offline unit and provider-contract tests (no live model calls):

```bash
python3 -B -m unittest discover -s plugins/workbench/skills/bridge/scripts -p 'test_*.py'
```

## License

Apache 2.0 — see [LICENSE](LICENSE).
