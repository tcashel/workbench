---
name: bridge
description: Bring Claude Code, Codex, OpenCode, or Antigravity (agy) into an active task as an advisor, isolated collaborator, fresh reviewer, or parallel multi-provider council. Zero config files — each CLI uses its own configured default model unless overridden.
---

# Bridge

Keep the calling agent responsible for user intent, repository ownership, and final integration. Invoke other providers strictly through their unmodified, already-authenticated local CLIs (`claude`, `codex`, `opencode`, `agy`). Requires Python 3.10+, Git, and macOS or Linux.

## Locate the controller
Resolve `scripts/bridge.py` relative to **this installed `SKILL.md`**, including when loaded from a plugin cache or OpenCode skills directory. Set `bridge` to that absolute path. Do not assume the target repository contains this skill.

## Context boundary and provider choice (zero config files)
- **Authorized scope only:** Calling another provider sends the prompt and any repository context it reads to that provider under its existing account. Share only the context needed for the user's task, never include secrets or unrelated private data, and never weaken hooks or credentials.
- **No hardcoded model lists — live discovery when a model is named:**
  - When the user doesn't specify a model, omit `--model` so each CLI uses **its own configured default model**.
  - When the user asks for a specific model or nickname (for example, *"ask fable for a review"*, *"use sol 6.2"*, *"review with neon"*), run `python3 "$bridge" models` first (local, instant, zero API calls) to discover each installed CLI's configured default, built-in family aliases (such as Claude's `fable`, `opus`, `sonnet`), and local model catalog on **this** machine. Pass the exact `--provider <cli> --model <slug-or-alias>` to `bridge.py`. Never guess a slug or silently fall back to the default model if a requested model is rejected.
- Use `--provider claude|codex|opencode|agy` to pick a target directly, or `--caller claude|codex|opencode|agy` to route to a different default family (`claude` → `codex`, `codex` → `claude`, `opencode` → `codex`, `agy` → `codex`). Never infer the caller from environment variables.
- Pass `--effort LEVEL` only when needed (`none|low|medium|high|xhigh|max`; `minimal` is Codex-only; OpenCode applies effort via `provider/model#variant`, so pass `--model provider/model` with `--effort` or include `#variant` directly in `--model`).

## Roles and commands

### 1. Parallel Council (multi-family ideation, critique, or plan review)
Run read-only opinions in parallel across all installed providers (automatically picking up whichever of `claude`, `codex`, `opencode`, and `agy` are on `PATH`, or a subset via `--providers`) and synthesize findings into **Corroborated** (2+ models agree — act first), **Unique** (judge on merits), and **Conflicting** (surface the tradeoff cleanly):

```bash
python3 "$bridge" council --repo /absolute/path/to/repo \
  --prompt-file /tmp/council-brief.md
```

Note: Antigravity (`agy`) headless mode cannot mechanically block file writes on a dirty checkout, so read-only `agy` runs require a clean checkout (and execute inside a disposable detached worktree that is deleted afterward). To review uncommitted edits without committing first, pass `--providers claude,codex,opencode` (or whichever subset is installed) or target `claude`, `codex`, or `opencode` directly.

### 2. Advisor or Fresh Reviewer (read-only)
- `advisor`: strategy, design, second opinion; supports persistent `resume`.
- `reviewer`: fresh read-only review of a diff or artifact; cannot be resumed. Always pick a **different model family** than the author, and structure the prompt using [references/reviewer-brief.md](references/reviewer-brief.md) (`VERDICT`, `blocker`/`should`/`nit` severity contract, anti-bloat test rules, and open-findings-only follow-ups).

```bash
python3 "$bridge" start --repo /absolute/path/to/repo \
  --provider codex --task-id diff-review --role reviewer \
  --prompt-file /tmp/review-brief.md
```

### 3. Collaborator (bounded editing slice — prefer `--worktree`)
Pass `--worktree` to run the collaborator in an isolated git worktree (`branch: bridge/<task-id>-<token>`) so parallel edits and build caches (`.nuxt`, `target`, `node_modules`) never trip `blocked-by-drift` on the parent checkout:

```bash
python3 "$bridge" start --repo /absolute/path/to/repo \
  --provider codex --task-id viewer-shadows --role collaborator --worktree \
  --lease src/components/viewer --lease tests/viewer \
  --prompt-file /tmp/slice-brief.md
```

Because collaborators do not commit, review the uncommitted diff in the returned worktree (`git -C <worktree> diff`), integrate the changes onto your feature branch (either apply the patch directly or commit in the worktree and cherry-pick), run your own integration checks, then clean up the disposable worktree and branch:

```bash
python3 "$bridge" release --repo /absolute/path/to/repo \
  --task-id viewer-shadows --cleanup-worktree --force
```

For follow-ups on an active `advisor` or `collaborator`:

```bash
python3 "$bridge" resume --repo /absolute/path/to/repo \
  --task-id design-advice --prompt-file /tmp/follow-up.md
python3 "$bridge" status --repo /absolute/path/to/repo --task-id design-advice
```

## Safety and failure handling
- Keep temporary prompt files outside the target repo (e.g., `/tmp/`). Never put credentials or secrets in prompts (Antigravity's CLI receives `--print=<prompt>` as an argument).
- Ask collaborators to report in their final message (not a file), run the real build/test command, and use their patch/edit tool rather than shell redirects.
- Never weaken permissions, disable hooks, or bypass denials. On `blocked-by-drift` or `timed-out`, inspect the state first, then explicitly run `acknowledge --repo REPO --task-id TASK --accept-current-state` before `resume`.
- Children inherit recursion guards (`COLLABORATE_WITH_AGENT_ACTIVE=1`, `WORKBENCH_BRIDGE_ACTIVE=1`) and must never invoke `bridge` or launch nested providers.

Read [references/provider-contract.md](references/provider-contract.md) when diagnosing CLI flags or event streams.
