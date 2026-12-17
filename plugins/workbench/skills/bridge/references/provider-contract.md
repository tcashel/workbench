# Provider contracts

`bridge.py` owns each provider's complete argument vector and exposes no arbitrary flag passthrough. Every adapter drives only the user's unmodified, already-authenticated local CLI and inherits normal configuration, rules, hooks, and permissions, adding only `COLLABORATE_WITH_AGENT_ACTIVE=1` and `WORKBENCH_BRIDGE_ACTIVE=1` to prevent recursive calls.

State is stored under `<git-dir>/workbench-bridge/` (isolated from the legacy `codex-collaborators/` directory so older controllers cannot resume workbench manifests).

Never add permission/sandbox bypass flags (`--dangerously-skip-permissions`, `--bypassPermissions`, `--safe-mode`, `--bare`, `--auto`), read OAuth token files directly, or call private provider API endpoints.

## OpenCode (`opencode`)

```text
opencode run --format json --agent plan|build
  (--archived --title NAME | --session SESSION_ID)
  [--model PROVIDER/MODEL[#VARIANT]]
```

- **Read-only vs. editing:** Advisors, reviewers, and council members use OpenCode's built-in `plan` agent (which denies `edit` tools across the workspace); collaborators use `build`. Never passes `--auto`, so user permission rules (such as `.env` guards and hooks) remain intact. Post-turn Git snapshots fail closed with exit code `3` if any mutation occurs outside `--lease`.
- **Prompt delivery:** Prompts pass via stdin. New sessions pass `--archived --title NAME` so bridged turns do not clutter interactive OpenCode session lists.
- **Model & effort:** Omit `--model` to use OpenCode's configured default model. OpenCode selects reasoning effort via `#variant` on `--model` (`provider/model#variant`); passing `--effort` requires `--model provider/model` without an existing `#variant`.
- **Identity & parsing:** Captures `sessionID` from JSON events and verifies continuity on `--session` resume. Collects `type == "text"` parts per step (returning the final non-empty step's text, or partial text on timeout) and requires a terminal `type == "step_finish"` whose `part.reason` is `"stop"`, `"end_turn"`, or `"length"` (never `"tool-calls"`). Treats `type == "error"` events as failures (or `blocked-by-policy` on permission denials).

## Antigravity (`agy`)

```text
agy --sandbox --disable-slash-commands --output-format stream-json
  [--mode accept-edits] [--model MODEL] [--effort LEVEL]
  [--conversation CONVERSATION_ID] --print=<PROMPT>
```

- **ToS compliance:** Invokes only the user's unmodified local `agy` CLI through its documented headless `--print` interface. Never touches `~/.gemini/oauth_creds.json` or calls Google endpoints directly.
- **Read-only enforcement (structural):** `agy --print --sandbox` restricts terminal commands but does not mechanically block workspace file writes. Therefore, for read-only roles (`advisor`, `reviewer`, `council`), `bridge.py` refuses dirty checkouts and executes `agy` inside a disposable detached git worktree (`<git-common-dir>/workbench-ro/ro-<id>`) at `HEAD`, verifies zero mutations inside that worktree, and deletes it in a `finally` block. Collaborators add `--mode accept-edits` while keeping `--sandbox` and user hooks active.
- **Prompt delivery:** `agy` CLI currently requires `--print=<PROMPT>` (it does not accept plain text over stdin for `--print`). Keep prompts bounded and never pass secrets or credentials.
- **Identity & parsing:** Captures `conversation_id` from `{"event":"init"}` / `{"event":"result"}`. Requires terminal `{"event":"result"}` with a dict payload and `status == "SUCCESS"`. Accumulates `step_update` `text_delta` chunks so timeouts still surface the last streamed assistant message. Rejects `--effort minimal` (unsupported by `agy`).

## Claude Code (`claude`)

```text
claude --print --verbose --output-format stream-json --include-hook-events
  --permission-mode plan|auto --permission-prompts none
  [--model MODEL] [--effort LEVEL]
  (--session-id UUID --name NAME | --resume UUID)
```

Advisors, reviewers, and council members use `plan`; collaborators use `auto`. Prompts pass via stdin. Explicit `--effort` is validated against installed `claude --help` before provisioning worktrees or manifests.

## Codex (`codex`)

```text
codex exec --sandbox read-only|workspace-write [--model MODEL]
  [-c model_reasoning_effort=LEVEL] [resume] --json [THREAD_ID] -
```

Advisors, reviewers, and council members use `read-only`; collaborators use `workspace-write`. Prompts pass via stdin. Captures the UUID from `thread.started.thread_id` and requires `turn.completed`.

## Drift & Worktree isolation (`--worktree`)

- Snapshots include Git porcelain status codes (`M `, ` M`, `??`, etc.), current branch name, sensitive `.git/*` files, and `HEAD` SHA — so staging changes, switching branches, or making unauthorized commits (even on leased files) all fail closed with exit code `3`.
- When `--worktree` is passed for a `collaborator`, `bridge.py` creates a uniquely named isolated worktree under `<git-common-dir>/workbench-worktrees/<task-id>-<token>` on branch `bridge/<task-id>-<token>`. Because that checkout is exclusive to the task, ignored build artifacts (`.nuxt`, `target`, `node_modules`) do not trigger `blocked-by-drift`, while any tracked or non-ignored untracked edit outside `--lease` still fails closed with exit code `3`.

## Model discovery (`models` subcommand)

`python3 bridge.py models [--provider agy|claude|codex|opencode] [--json]` inspects each installed CLI's local configuration and catalogs without making model API calls:

- **`claude`**: reads `~/.claude/settings.json` (`model`, `availableModels`, `modelSettings`) and parses advertised built-in aliases from `claude --help` (for example `fable`, `opus`, `sonnet`).
- **`codex`**: reads top-level `model` and `model_catalog_json` from `~/.codex/config.toml` and lists slugs from the referenced catalog JSON.
- **`opencode`**: reads `model` from `~/.config/opencode/opencode.jsonc` / `opencode.json` and runs `opencode models`.
- **`agy`**: reports install availability (uses its own configured default unless overridden via `--model`).

## Verification

Run the offline unit and provider-contract tests (no real model calls):

```bash
python3 -B -m unittest discover -s /absolute/path/to/this/skill/scripts -p 'test_*.py'
```
