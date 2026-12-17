# Workbench (`trippstack`)

Portable engineering workbench plugin shared by **Claude Code**, **Codex**, **Antigravity (`agy`)**, and **OpenCode** from a single `plugins/workbench/skills/` directory — no duplicated skill copies across hosts.

## What's included

One plugin containing five zero-config skills plus a session-wide `lead` agent:

- **`lead`** (skill + session agent `lead`): Accountable lead workflow with explicit **Jam** (throwaway prototypes, contrasting options) vs. **Ship** (user-visible finish line, frozen scope, capped review loops + diff-growth stop) modes, an optional 8-line cross-session Outcome Note, and plain-language reporting. Uses each host's configured default model with no hardcoded model names.
- **`bridge`** (`scripts/bridge.py` + `references/reviewer-brief.md`): Zero-setup Python bridge across **Claude Code (`claude`)**, **Codex (`codex`)**, **OpenCode (`opencode`)**, and **Antigravity (`agy`)** using each unmodified, already-authenticated CLI's own configured default model. Supports parallel `council` across whichever providers are installed on the machine, severity-gated cross-family reviews, `--worktree` + `--lease` isolation, and fail-closed drift detection.
- **`ship`**: Stacked PRs (`gh stack` on `github.com`, plain Git branch stacking on GitHub Enterprise Server), problem-first PR descriptions + concise reviewer map, `gh pr checks --watch` CI monitoring, and an explicit merge gate.
- **`catch-up`**: Re-enter stale threads, branches, or old PRs via a live Git/GitHub **DROP vs. CONTINUE** check, base-branch conceptual-conflict audit (`MODERNIZE` / `REWORK` / `CLOSE`), handle-only resource cleanup, and a 15-second ELI5 summary.
- **`retro`**: Prompt-only retrospective powered by the `juice` CLI and Git history to audit shipping-vs-ops ratio, flag runaway sessions, shed obsolete harness scaffolds, and pick tabled failures to re-test on newer models.

## Install

All four hosts load from the exact same `plugins/workbench/` directory.

### Claude Code

```bash
claude plugin marketplace add tcashel/workbench
claude plugin install workbench@trippstack
```

Start a full session as the lead with `claude --agent workbench:lead`, or invoke inside a running session with `/workbench:lead`, `/workbench:bridge`, `/workbench:ship`, `/workbench:catch-up`, `/workbench:retro`.

### Codex (CLI and Desktop)

```bash
codex plugin marketplace add https://github.com/tcashel/workbench.git
codex plugin add workbench@trippstack
```

Invoke with `$lead`, `$bridge`, `$ship`, `$catch-up`, `$retro` in a new task.

### Antigravity (`agy`)

Clone this repo and install the plugin folder:

```bash
agy plugin install /path/to/workbench/plugins/workbench
```

Start a full session with `agy --agent workbench:lead` or invoke the skills directly.

### OpenCode (V2)

OpenCode discovers skills directly from the shared `skills/` directory with live reload — no copying or duplication needed.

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

OpenCode picks up changes immediately without a restart. Load any skill with `@lead`, `@bridge`, `@ship`, `@catch-up`, or `@retro` (or let the model invoke it via the `skill` tool).

### Portable standalone (`npx skills`)

For any other host supporting the Agent Skills standard:

```bash
npx skills add https://github.com/tcashel/workbench.git --list
```

## Prerequisites

- **Required for `bridge`:** Python 3.10+, Git, macOS or Linux, and at least one authenticated provider CLI on `PATH` (`claude`, `codex`, `opencode`, `agy`).
- **Optional:** `gh stack` for stacked PRs in `ship`, and `juice` for `retro` and cross-session recall in `lead`.

## Verification

Run the offline unit and provider-contract tests (no live model calls):

```bash
python3 -B -m unittest discover -s plugins/workbench/skills/bridge/scripts -p 'test_*.py'
```

## License

Apache 2.0 — see [LICENSE](LICENSE).
