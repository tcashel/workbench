#!/usr/bin/env python3
"""Run bounded, persistent cross-provider collaborations and parallel councils (Antigravity, Claude Code, Codex, OpenCode)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid


TURN_TIMEOUT_SECONDS = 900
COUNCIL_TIMEOUT_SECONDS = 300
PROVIDERS = ("agy", "claude", "codex", "opencode")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
AGY_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
RECURSION_MARKERS = ("COLLABORATE_WITH_AGENT_ACTIVE", "WORKBENCH_BRIDGE_ACTIVE")
EDIT_MARKERS = ("implement", "edit", "change", "build", "fix", "write", "refactor")
REVIEW_MARKERS = ("review", "audit", "pass/fail", "pass or fail", "final verdict")
ADVISOR_MARKERS = ("advise", "strategy", "critique", "think through", "plan", "product")
CALLER_DEFAULT_TARGET = {
    "claude": "codex",
    "codex": "claude",
    "agy": "codex",
    "opencode": "codex",
}


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, text=True, capture_output=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git command failed")
    return result.stdout.strip()


def repo_root(candidate: Path) -> Path:
    return Path(run_git(candidate, "rev-parse", "--show-toplevel")).resolve()


def git_dir_path(repo: Path) -> Path:
    git_dir = Path(run_git(repo, "rev-parse", "--git-dir"))
    if not git_dir.is_absolute():
        git_dir = repo / git_dir
    return git_dir.resolve()


def git_common_dir(repo: Path) -> Path:
    common = Path(run_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = repo / common
    return common.resolve()


def state_root(repo: Path) -> Path:
    # Separate from legacy codex-collaborators/ so older controllers cannot resume v3/agy manifests.
    root = git_dir_path(repo) / "workbench-bridge"
    root.mkdir(parents=True, exist_ok=True)
    return root


def worktree_base_dir(repo: Path) -> Path:
    root = git_common_dir(repo) / "workbench-worktrees"
    root.mkdir(parents=True, exist_ok=True)
    return root


def ro_worktree_base_dir(repo: Path) -> Path:
    root = git_common_dir(repo) / "workbench-ro"
    root.mkdir(parents=True, exist_ok=True)
    return root


def current_branch(repo: Path) -> str:
    res = subprocess.run(
        ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )
    return res.stdout.strip() if res.returncode == 0 else "(detached)"


def is_checkout_dirty(repo: Path) -> bool:
    res = subprocess.run(
        ["git", "status", "--porcelain=v1", "--untracked-files=normal"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )
    return bool(res.stdout.strip())


def validate_task_id(task_id: str) -> str:
    if not task_id or any(
        char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
        for char in task_id
    ):
        raise ValueError("task-id must contain only letters, digits, hyphens, and underscores")
    return task_id


def normalize_lease(repo: Path, raw: str) -> str:
    repo = repo.resolve()
    path = (repo / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
    try:
        relative = path.relative_to(repo)
    except ValueError as error:
        raise ValueError(f"lease is outside repository: {raw}") from error
    if str(relative) == ".":
        raise ValueError("repository-root leases are not allowed")
    normalized = relative.as_posix().rstrip("/")
    git_dir = git_dir_path(repo)
    if path == git_dir or git_dir in path.parents or normalized == ".git" or normalized.startswith(".git/"):
        raise ValueError("git-internal leases are not allowed")
    return normalized


def paths_overlap(left: str, right: str) -> bool:
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def path_is_leased(path: str, leases: list[str]) -> bool:
    return any(path == lease or path.startswith(lease + "/") for lease in leases)


def manifest_path(repo: Path, task_id: str) -> Path:
    validate_task_id(task_id)
    return state_root(repo) / task_id / "manifest.json"


def load_manifest(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"collaboration not found: {path.parent.name}")
    return json.loads(path.read_text())


def save_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


@contextlib.contextmanager
def task_lock(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "lock").open("a+") as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(f"collaboration is already running: {directory.name}") from error
        yield


def infer_role(prompt: str) -> str:
    lowered = prompt.lower()
    if any(marker in lowered for marker in REVIEW_MARKERS):
        return "reviewer"
    if any(marker in lowered for marker in EDIT_MARKERS):
        return "collaborator"
    if any(marker in lowered for marker in ADVISOR_MARKERS):
        return "advisor"
    return "advisor"


def status_snapshot(repo: Path, *, include_ignored: bool = True) -> dict[str, str]:
    git_args = ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"]
    if include_ignored:
        git_args.append("--ignored=matching")
    raw = subprocess.run(
        git_args,
        cwd=repo,
        capture_output=True,
        check=True,
    ).stdout
    entries = raw.split(b"\0")
    snapshot: dict[str, str] = {}
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry:
            continue
        text = entry.decode("utf-8", errors="surrogateescape")
        code, path = text[:2], text[3:]
        original_path: str | None = None
        if code[0] in "RC" and index < len(entries):
            original_path = entries[index].decode("utf-8", errors="surrogateescape")
            index += 1
        target = repo / path
        fingerprint = metadata_tree_fingerprint(target) if code in {"??", "!!"} else digest_path(target)
        # Include the two-character git status code so staging/unstaging changes are detected.
        snapshot[path] = f"{code}:{fingerprint}"
        if original_path is not None:
            snapshot[original_path] = f"{code}:{digest_path(repo / original_path)}"
    snapshot.update(sensitive_git_snapshot(repo))
    snapshot[".git/HEAD-branch"] = current_branch(repo)
    return snapshot


def digest_path(path: Path) -> str:
    if not path.exists() and not path.is_symlink():
        return "absent"
    if path.is_symlink():
        return "symlink:" + os.readlink(path)
    if path.is_dir():
        digest = hashlib.sha256()
        for child in sorted(candidate for candidate in path.rglob("*") if candidate.is_file() or candidate.is_symlink()):
            digest.update(child.relative_to(path).as_posix().encode())
            digest.update(digest_path(child).encode())
        return "tree:" + digest.hexdigest()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def metadata_fingerprint(path: Path) -> str:
    """Track untracked drift without reading potentially huge pre-existing artifacts."""
    if not path.exists() and not path.is_symlink():
        return "absent"
    details = path.lstat()
    if path.is_symlink():
        return f"symlink:{os.readlink(path)}:{details.st_mtime_ns}"
    return f"{details.st_mode}:{details.st_size}:{details.st_mtime_ns}"


def metadata_tree_fingerprint(path: Path) -> str:
    if not path.is_dir() or path.is_symlink():
        return metadata_fingerprint(path)
    digest = hashlib.sha256()
    for root, directories, files in os.walk(path, followlinks=False):
        directories.sort()
        files.sort()
        root_path = Path(root)
        for name in directories + files:
            child = root_path / name
            digest.update(child.relative_to(path).as_posix().encode())
            digest.update(metadata_fingerprint(child).encode())
    return "metadata-tree:" + digest.hexdigest()


def sensitive_git_snapshot(repo: Path) -> dict[str, str]:
    snapshot = {}
    for name in ("config", "config.worktree", "hooks", "info/exclude"):
        target = Path(run_git(repo, "rev-parse", "--git-path", name))
        if not target.is_absolute():
            target = repo / target
        snapshot[f".git/{name}"] = digest_path(target)
    return snapshot


def leased_hashes(repo: Path, leases: list[str]) -> dict[str, str]:
    return {lease: digest_path(repo / lease) for lease in leases}


def changed_paths(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}


def committed_paths(repo: Path, before_head: str, after_head: str) -> set[str]:
    if before_head == after_head:
        return set()
    raw = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", before_head, after_head],
        cwd=repo, capture_output=True, check=True,
    ).stdout
    return {path.decode("utf-8", errors="surrogateescape") for path in raw.split(b"\0") if path}


def assert_no_conflicting_leases(repo: Path, task_id: str, leases: list[str], *, isolated_worktree: bool = False) -> None:
    if isolated_worktree:
        return
    for candidate in state_root(repo).glob("*/manifest.json"):
        existing = load_manifest(candidate)
        if existing.get("task_id") == task_id or existing.get("worktree_path"):
            continue
        if existing.get("status") not in {"active", "blocked-by-policy", "blocked-by-drift", "failed", "timed-out"}:
            continue
        for requested in leases:
            for held in existing.get("leases", []):
                if paths_overlap(requested, held):
                    raise RuntimeError(
                        f"lease conflict: {requested} overlaps {held} held by {existing['task_id']}"
                    )


def read_prompt(args: argparse.Namespace) -> str:
    if args.prompt is not None:
        prompt = args.prompt
    elif args.prompt_file is not None:
        prompt = Path(args.prompt_file).read_text()
    elif not sys.stdin.isatty():
        prompt = sys.stdin.read()
    else:
        raise ValueError("provide --prompt, --prompt-file, or stdin")
    if not prompt.strip():
        raise ValueError("prompt must not be empty")
    return prompt


def claude_arguments(manifest: dict, *, resume: bool) -> list[str]:
    permission = "auto" if manifest["role"] == "collaborator" else "plan"
    arguments = [
        "claude", "--print", "--verbose",
        "--output-format", "stream-json", "--include-hook-events",
        "--permission-mode", permission, "--permission-prompts", "none",
    ]
    if manifest.get("model"):
        arguments.extend(["--model", manifest["model"]])
    if manifest.get("effort"):
        help_result = subprocess.run(["claude", "--help"], text=True, capture_output=True, timeout=10, check=False)
        match = re.search(r"--effort\s+<[^>]+>.*?(?=\n\s*--|\Z)", help_result.stdout, re.S)
        if help_result.returncode or not match:
            raise ValueError("installed Claude CLI does not advertise --effort; omit --effort or update the CLI")
        if not re.search(r"\b" + re.escape(manifest["effort"]) + r"\b", match.group()):
            raise ValueError(f"installed Claude CLI does not advertise effort {manifest['effort']}")
        arguments.extend(["--effort", manifest["effort"]])
    if resume:
        arguments.extend(["--resume", manifest["session_id"]])
    else:
        arguments.extend(["--session-id", manifest["session_id"], "--name", manifest["name"]])
    return arguments


def codex_arguments(manifest: dict, *, resume: bool) -> list[str]:
    sandbox = "workspace-write" if manifest["role"] == "collaborator" else "read-only"
    arguments = ["codex", "exec", "--sandbox", sandbox]
    if manifest.get("model"):
        arguments.extend(["--model", manifest["model"]])
    if manifest.get("effort"):
        arguments.extend(["-c", "model_reasoning_effort=" + manifest["effort"]])
    if resume:
        arguments.extend(["resume", "--json", manifest["session_id"], "-"])
    else:
        arguments.extend(["--json", "-"])
    return arguments


def agy_arguments(manifest: dict, prompt: str, *, resume: bool) -> list[str]:
    arguments = [
        "agy", "--sandbox", "--disable-slash-commands",
        "--output-format", "stream-json",
    ]
    if manifest["role"] == "collaborator":
        arguments.extend(["--mode", "accept-edits"])
    if manifest.get("model"):
        arguments.extend(["--model", manifest["model"]])
    if manifest.get("effort"):
        if manifest["effort"] not in AGY_EFFORTS:
            raise ValueError(
                f"Antigravity CLI does not support effort {manifest['effort']}; use one of: {', '.join(AGY_EFFORTS)}"
            )
        arguments.extend(["--effort", manifest["effort"]])
    if resume:
        arguments.extend(["--conversation", manifest["session_id"]])
    arguments.append("--print=" + prompt)
    return arguments


def opencode_arguments(manifest: dict, *, resume: bool) -> list[str]:
    agent = "build" if manifest["role"] == "collaborator" else "plan"
    arguments = [
        "opencode", "run",
        "--format", "json",
        "--agent", agent,
    ]
    if resume:
        arguments.extend(["--session", manifest["session_id"]])
    else:
        arguments.extend(["--archived", "--title", manifest["name"]])
    model = manifest.get("model")
    effort = manifest.get("effort")
    if effort:
        if not model:
            raise ValueError(
                "OpenCode CLI sets reasoning effort via model variant (provider/model#variant); "
                "pass --model provider/model with --effort, or include #variant in --model"
            )
        if "#" in model:
            raise ValueError(
                f"OpenCode model {model!r} already specifies a #variant; omit --effort or remove the #variant suffix"
            )
        model = f"{model}#{effort}"
    if model:
        arguments.extend(["--model", model])
    return arguments


def provider_arguments(manifest: dict, full_prompt: str, *, resume: bool) -> tuple[list[str], str]:
    provider = manifest["provider"]
    if provider == "claude":
        return claude_arguments(manifest, resume=resume), full_prompt
    if provider == "codex":
        return codex_arguments(manifest, resume=resume), full_prompt
    if provider == "agy":
        return agy_arguments(manifest, full_prompt, resume=resume), ""
    if provider == "opencode":
        return opencode_arguments(manifest, resume=resume), full_prompt
    raise ValueError(f"unsupported provider: {provider}")


def events(output: str):
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def assistant_result(output: str, session_id: str | None = None) -> str | None:
    # Only use this turn's output. A previous transcript can contain stale success.
    result_text: str | None = None
    agy_deltas: dict[int, list[str]] = {}
    agy_latest_step: int | None = None
    opencode_step_texts: list[str] = []
    opencode_last_text: str | None = None
    for event in events(output):
        # Claude
        if event.get("type") == "result" and isinstance(event.get("result"), str):
            result_text = event["result"]
        # Codex
        item = event.get("item", {})
        if event.get("type") == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
            result_text = item.get("text")
        message = event.get("message")
        if isinstance(message, dict) and message.get("role") == "assistant":
            blocks = message.get("content", [])
            texts = [block.get("text", "") for block in blocks if isinstance(block, dict) and block.get("type") == "text"]
            if texts:
                result_text = "\n".join(texts)
        # OpenCode
        if event.get("type") == "step_start":
            if opencode_step_texts:
                opencode_last_text = "\n".join(opencode_step_texts).strip()
                opencode_step_texts = []
        if event.get("type") == "text":
            part = event.get("part")
            if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str) and part["text"].strip():
                opencode_step_texts.append(part["text"])
        # Antigravity (agy)
        if event.get("event") == "step_update":
            update = event.get("step_update")
            if isinstance(update, dict) and update.get("step_type") == "agent_response":
                delta = update.get("text_delta")
                if isinstance(delta, str) and delta:
                    try:
                        step_idx = int(update.get("step_index", 0))
                    except (TypeError, ValueError):
                        step_idx = 0
                    agy_deltas.setdefault(step_idx, []).append(delta)
                    agy_latest_step = step_idx
        if event.get("event") == "result":
            payload = event.get("result")
            if isinstance(payload, dict) and isinstance(payload.get("response"), str) and payload["response"].strip():
                result_text = payload["response"]
    if opencode_step_texts:
        opencode_last_text = "\n".join(opencode_step_texts).strip()
    if result_text:
        return result_text
    if opencode_last_text:
        return opencode_last_text
    if agy_latest_step is not None:
        combined = "".join(agy_deltas.get(agy_latest_step, [])).strip()
        if combined:
            return combined
    return None


def provider_failure(output: str, provider: str) -> str | None:
    failure = None
    metadata_missing = False
    for event in events(output):
        if provider == "codex":
            item = event.get("item", {})
            if isinstance(item, dict) and "Model metadata for" in str(item) and "not found" in str(item):
                metadata_missing = True
            if event.get("type") in {"turn.failed", "error"}:
                error = event.get("error", event)
                failure = str(error.get("message", error) if isinstance(error, dict) else error)
        elif provider == "opencode":
            if event.get("type") == "error":
                error = event.get("error", event)
                if isinstance(error, dict):
                    failure = str(error.get("message") or error.get("type") or error)
                else:
                    failure = str(error)
            elif event.get("type") == "step_finish":
                part = event.get("part")
                if isinstance(part, dict) and str(part.get("reason", "")).lower() in {"error", "cancelled", "canceled"}:
                    failure = f"OpenCode finished with reason {part.get('reason')}"
        elif provider == "agy":
            if event.get("event") == "result":
                payload = event.get("result")
                if not isinstance(payload, dict):
                    failure = "Antigravity returned a malformed result payload"
                else:
                    status = str(payload.get("status", "")).upper()
                    if status != "SUCCESS":
                        failure = str(
                            payload.get("error")
                            or payload.get("finished_reason")
                            or (f"Antigravity reported status {status}" if status else "Antigravity result missing status")
                        )
        elif event.get("type") == "result" and (event.get("is_error") or str(event.get("subtype", "")).startswith("error")):
            failure = str(event.get("result") or event.get("errors") or "Claude reported a failed turn")
    if failure and metadata_missing:
        failure += " (Model metadata is missing; the Codex CLI may be too old for this model.)"
    return failure


def filtered_stderr(stderr: str) -> str:
    return "\n".join(line for line in stderr.splitlines() if not (
        "rmcp::transport" in line.lower() or
        ("mcp" in line.lower() and any(noise in line.lower() for noise in ("authrequired", "auth required", "authentication required")))
    )).strip()


def provider_outcome(output: str, manifest: dict) -> str | None:
    """Record generated identities and require a successful terminal event."""
    terminal = False
    failure = None
    provider = manifest["provider"]
    for event in events(output):
        kind = event.get("type")
        agy_event = event.get("event")
        if provider == "codex":
            if kind == "thread.started":
                identifier = event.get("thread_id")
                try:
                    uuid.UUID(identifier)
                except (ValueError, TypeError, AttributeError):
                    return "provider returned an invalid thread ID"
                if manifest.get("session_id") and manifest["session_id"] != identifier:
                    return "provider resumed a different thread"
                manifest["session_id"] = identifier
            if kind == "turn.completed":
                terminal = True
            if kind in {"turn.failed", "error"}:
                error = event.get("error", event)
                failure = str(error.get("message", error) if isinstance(error, dict) else error)
        elif provider == "opencode":
            sid = event.get("sessionID")
            if isinstance(sid, str) and sid.strip():
                if manifest.get("session_id") and manifest["session_id"] != sid:
                    return "provider resumed a different session"
                manifest["session_id"] = sid
            if kind == "step_finish":
                part = event.get("part")
                if isinstance(part, dict):
                    reason = str(part.get("reason", "")).lower()
                    if reason in {"stop", "end_turn", "length"}:
                        terminal = True
                    elif reason in {"error", "cancelled", "canceled"}:
                        failure = f"OpenCode finished with reason {part.get('reason')}"
            if kind == "error":
                error = event.get("error", event)
                if isinstance(error, dict):
                    failure = str(error.get("message") or error.get("type") or error)
                else:
                    failure = str(error)
        elif provider == "agy":
            if agy_event == "init":
                identifier = event.get("conversation_id")
                if not isinstance(identifier, str) or not identifier.strip():
                    return "provider returned an invalid conversation ID"
                if manifest.get("session_id") and manifest["session_id"] != identifier:
                    return "provider resumed a different conversation"
                manifest["session_id"] = identifier
            if agy_event == "result":
                payload = event.get("result")
                if not isinstance(payload, dict):
                    failure = "Antigravity returned a malformed result payload"
                else:
                    terminal = True
                    identifier = payload.get("conversation_id")
                    if isinstance(identifier, str) and identifier.strip():
                        if manifest.get("session_id") and manifest["session_id"] != identifier:
                            return "provider resumed a different conversation"
                        manifest["session_id"] = identifier
                    status = str(payload.get("status", "")).upper()
                    if status != "SUCCESS":
                        failure = str(
                            payload.get("error")
                            or payload.get("finished_reason")
                            or (f"Antigravity reported status {status}" if status else "Antigravity result missing status")
                        )
        elif kind == "result":
            terminal = True
            if event.get("is_error") or str(event.get("subtype", "")).startswith("error"):
                failure = str(event.get("result") or event.get("errors") or "Claude reported a failed turn")
    if failure:
        return provider_failure(output, provider) or failure
    if not manifest.get("session_id"):
        return "provider did not return a resumable session ID"
    if not terminal:
        return "provider did not report a completed turn"
    if not assistant_result(output):
        return "provider completed without assistant text"
    return None


def policy_denial_reason(output: str, stderr: str) -> str | None:
    """Recognize structured hook and headless permission denials without misclassifying ordinary tool errors."""
    for event in events(output):
        if event.get("type") == "result" and event.get("permission_denials"):
            return "provider denied tool permissions: " + json.dumps(event["permission_denials"], sort_keys=True)
        if event.get("type") == "system" and event.get("subtype") == "permission_denied":
            return str(event.get("decision_reason") or event.get("message") or "provider denied tool permission")
        # OpenCode structured permission denials
        if event.get("type") == "error" and isinstance(event.get("error"), dict):
            oc_err = event["error"]
            oc_type = str(oc_err.get("type") or "").lower()
            oc_msg = str(oc_err.get("message") or "").lower()
            if "permission" in oc_type or any(
                phrase in oc_msg
                for phrase in ("permission denied", "permission rejected", "denied by hook", "blocked by dcg", "requires approval")
            ):
                return str(oc_err.get("message") or oc_err.get("type") or "OpenCode denied tool permission")
        # Antigravity hook/policy termination or tool-level permission denial
        if event.get("event") == "result":
            payload = event.get("result")
            if isinstance(payload, dict):
                finished = str(payload.get("finished_reason", "")).lower()
                if "custom_hook" in finished or "permission_denied" in finished:
                    return str(payload.get("error") or payload.get("finished_reason") or "Antigravity hook denied the turn")
        if event.get("event") == "step_update":
            update = event.get("step_update")
            if isinstance(update, dict):
                err = str(update.get("error") or "").lower()
                if err and any(phrase in err for phrase in ("permission denied", "denied by hook", "blocked by dcg", "requires approval", "not allowed in headless")):
                    return str(update.get("error"))
        event_kind = f"{event.get('type', '')} {event.get('subtype', '')}".lower()
        if "hook" not in event_kind:
            continue
        payloads = [event]
        for payload in payloads:
            nested = payload.get("hookSpecificOutput")
            if isinstance(nested, dict):
                payloads.append(nested)
            stdout = payload.get("stdout")
            if isinstance(stdout, str):
                payloads.extend(events(stdout))
            decision_value = payload.get("decision", payload.get("permissionDecision", ""))
            detail = decision_value if isinstance(decision_value, dict) else {}
            decision = str(detail.get("behavior", decision_value)).lower()
            outcome = str(payload.get("outcome", "")).lower()
            if decision in {"deny", "denied", "block", "blocked"} or outcome in {"deny", "denied", "block", "blocked"} or payload.get("continue") is False:
                return str(
                    payload.get("reason")
                    or payload.get("permissionDecisionReason")
                    or detail.get("message")
                    or payload.get("message")
                    or payload.get("stderr")
                    or payload.get("output")
                    or event.get("stderr")
                    or "provider hook denied the turn"
                )
    lowered_stderr = stderr.lower()
    if "hook" in lowered_stderr and any(word in lowered_stderr for word in ("block", "deny", "denied")):
        return stderr.strip()
    if any(phrase in lowered_stderr for phrase in ("permission denied for tool", "denied tool permission", "blocked in headless mode")):
        return stderr.strip()
    return None


def collaboration_prompt(manifest: dict, prompt: str) -> str:
    if manifest["role"] == "collaborator":
        scope = "You may edit only these repository-relative paths: " + json.dumps(manifest["leases"])
        if manifest.get("worktree_path"):
            scope += "\nYou are running in an isolated git worktree reserved for this task."
    else:
        scope = "Read-only: do not edit files or change repository state."
    return (
        f"You are the {manifest['role']} in a bounded collaboration.\n{scope}\n"
        "Preserve existing work and normal project configuration, hooks, and permissions. "
        "Do not commit, stage, reset, revert, or change branches. Do not launch other agents or "
        "invoke bridge or collaborate-with-agent recursively. If an action is blocked, report the "
        "exact reason; do not weaken protections or retry a denied action.\n\n"
        "Task from the parent agent:\n" + prompt
    )


def execute_provider(arguments: list[str], repo: Path, stdin_text: str, timeout: float) -> subprocess.CompletedProcess:
    environment = os.environ.copy()
    for marker in RECURSION_MARKERS:
        environment[marker] = "1"
    # A separate group lets timeouts stop child tools as well as the CLI itself.
    with subprocess.Popen(
        arguments,
        cwd=repo,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=environment,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(stdin_text, timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                stdout, stderr = process.communicate()
            code = 124 if isinstance(error, subprocess.TimeoutExpired) else 130
            reason = f"provider timed out after {timeout:g} seconds" if code == 124 else "provider interrupted"
            return subprocess.CompletedProcess(arguments, code, stdout, stderr + "\n" + reason)
    return subprocess.CompletedProcess(arguments, process.returncode, stdout, stderr)


@contextlib.contextmanager
def disposable_ro_worktree(repo: Path):
    """Run Antigravity read-only roles in a disposable detached worktree so it can never mutate the live checkout."""
    if is_checkout_dirty(repo):
        raise RuntimeError(
            "Antigravity headless mode cannot mechanically block file edits on a dirty checkout; "
            "commit your changes first (so bridge can snapshot HEAD into a disposable worktree) "
            "or use --provider claude / --provider codex to review uncommitted edits"
        )
    base_sha = run_git(repo, "rev-parse", "HEAD")
    wt_path = ro_worktree_base_dir(repo) / f"ro-{uuid.uuid4().hex[:12]}"
    run_git(repo, "worktree", "add", "--detach", str(wt_path), base_sha)
    try:
        yield wt_path.resolve()
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(wt_path)],
            cwd=repo,
            text=True,
            capture_output=True,
            check=False,
        )
        if wt_path.exists():
            shutil.rmtree(wt_path, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=repo, check=False, capture_output=True)


def execution_repo(repo: Path, manifest: dict) -> Path:
    worktree = manifest.get("worktree_path")
    if worktree:
        path = Path(worktree)
        if not path.exists():
            raise RuntimeError(f"isolated worktree no longer exists: {path}")
        return path
    return repo


def session_was_started(output: str, manifest: dict, returncode: int, outcome_error: str | None) -> bool:
    if manifest.get("session_started", False):
        return True
    provider = manifest["provider"]
    for event in events(output):
        if provider == "codex" and event.get("type") == "thread.started":
            return True
        if provider == "claude" and event.get("session_id") == manifest.get("session_id"):
            return True
        if provider == "agy" and event.get("event") == "init" and event.get("conversation_id"):
            return True
        if provider == "opencode" and isinstance(event.get("sessionID"), str) and event["sessionID"].strip():
            return True
    return returncode == 0 and not outcome_error


def run_turn(repo: Path, manifest_path_value: Path, manifest: dict, prompt: str, *, resume: bool) -> int:
    target_repo = execution_repo(repo, manifest)
    use_disposable_ro = manifest["provider"] == "agy" and manifest["role"] != "collaborator"

    before_head = run_git(target_repo, "rev-parse", "HEAD")
    expected_head = manifest.get("current_head", manifest.get("base_sha"))
    if resume and expected_head and before_head != expected_head:
        manifest["status"] = "blocked-by-drift"
        manifest["block_reason"] = "HEAD changed since the previous turn"
        save_manifest(manifest_path_value, manifest)
        raise RuntimeError(manifest["block_reason"])
    expected_hashes = manifest.get("lease_hashes", {})
    current_hashes = leased_hashes(target_repo, manifest.get("leases", []))
    if resume and current_hashes != expected_hashes:
        manifest["status"] = "blocked-by-drift"
        manifest["block_reason"] = "leased paths changed since the previous turn"
        save_manifest(manifest_path_value, manifest)
        raise RuntimeError(manifest["block_reason"])

    full_prompt = collaboration_prompt(manifest, prompt)
    arguments, stdin_text = provider_arguments(manifest, full_prompt, resume=resume)

    def invoke_in(exec_dir: Path, include_ignored: bool) -> tuple[subprocess.CompletedProcess, list[str], list[str], str, str]:
        before = status_snapshot(exec_dir, include_ignored=include_ignored)
        exec_before_head = run_git(exec_dir, "rev-parse", "HEAD")
        try:
            comp = execute_provider(
                arguments,
                exec_dir,
                stdin_text,
                manifest.get("timeout_seconds", TURN_TIMEOUT_SECONDS),
            )
        except OSError as error:
            comp = subprocess.CompletedProcess(arguments, 127, "", str(error))
        after = status_snapshot(exec_dir, include_ignored=include_ignored)
        exec_after_head = run_git(exec_dir, "rev-parse", "HEAD")
        chg = sorted(changed_paths(before, after) | committed_paths(exec_dir, exec_before_head, exec_after_head))
        out = [p for p in chg if not path_is_leased(p, manifest.get("leases", []))]
        return comp, chg, out, exec_before_head, exec_after_head

    if use_disposable_ro:
        with disposable_ro_worktree(target_repo) as ro_wt:
            completed, changed, outside, exec_before_head, exec_after_head = invoke_in(ro_wt, include_ignored=False)
        after_head = run_git(target_repo, "rev-parse", "HEAD")
    else:
        include_ignored = not bool(manifest.get("worktree_path"))
        completed, changed, outside, exec_before_head, exec_after_head = invoke_in(target_repo, include_ignored=include_ignored)
        after_head = exec_after_head

    head_moved = exec_before_head != exec_after_head

    turn = int(manifest.get("turn_count", 0)) + 1
    turn_path = manifest_path_value.parent / f"turn-{turn:03d}.jsonl"
    turn_path.write_text(completed.stdout)
    if completed.stderr:
        (manifest_path_value.parent / f"turn-{turn:03d}.stderr").write_text(completed.stderr)

    manifest.update({
        "turn_count": turn,
        "updated_at": int(time.time()),
        "last_exit_code": completed.returncode,
        "last_changed_paths": changed,
    })

    policy_reason = policy_denial_reason(completed.stdout, completed.stderr)
    outcome_error = provider_outcome(completed.stdout, manifest)
    manifest["session_started"] = session_was_started(completed.stdout, manifest, completed.returncode, outcome_error)
    if head_moved:
        manifest["status"] = "blocked-by-drift"
        manifest["block_reason"] = f"provider moved HEAD ({exec_before_head[:12]} -> {exec_after_head[:12]}); commits and branch switches are forbidden"
    elif outside:
        manifest["status"] = "blocked-by-drift"
        manifest["block_reason"] = "provider changed paths outside its lease: " + ", ".join(outside)
    else:
        manifest["current_head"] = after_head
        manifest["lease_hashes"] = leased_hashes(target_repo, manifest.get("leases", []))

    if manifest["status"] == "blocked-by-drift":
        pass
    elif policy_reason:
        manifest["status"] = "blocked-by-policy"
        manifest["block_reason"] = policy_reason
    elif completed.returncode == 124:
        manifest["status"] = "timed-out"
        manifest["block_reason"] = (
            f"provider timed out after {manifest.get('timeout_seconds', TURN_TIMEOUT_SECONDS):g} seconds; "
            "inspect work, then acknowledge --accept-current-state and resume if the session started"
        )
    elif completed.returncode != 0 or outcome_error:
        manifest["status"] = "failed"
        manifest["block_reason"] = (
            provider_failure(completed.stdout, manifest["provider"])
            or filtered_stderr(completed.stderr)
            or outcome_error
            or f"provider exited {completed.returncode}"
        )
    elif manifest["role"] == "reviewer":
        manifest["status"] = "complete"
        manifest.pop("block_reason", None)
    else:
        manifest["status"] = "active"
        manifest.pop("block_reason", None)
    save_manifest(manifest_path_value, manifest)

    result = assistant_result(completed.stdout, manifest.get("session_id"))
    if result:
        print(result)
    if manifest.get("worktree_path"):
        print(
            f"[worktree: {manifest['worktree_path']} | branch: {manifest['worktree_branch']}]",
            file=sys.stderr,
        )
    if manifest["status"].startswith("blocked"):
        print(f"collaboration {manifest['status']}: {manifest['block_reason']}", file=sys.stderr)
        return 3
    if manifest["status"] in {"failed", "timed-out"}:
        print(f"collaboration {manifest['status']}: {manifest['block_reason']}", file=sys.stderr)
        return completed.returncode or 1
    return completed.returncode


def create_isolated_worktree(repo: Path, task_id: str, base_sha: str) -> tuple[Path, str, str]:
    token = uuid.uuid4().hex[:8]
    wt_path = worktree_base_dir(repo) / f"{task_id}-{token}"
    branch = f"bridge/{task_id}-{token}"
    run_git(repo, "worktree", "add", "-b", branch, str(wt_path), base_sha)
    return wt_path.resolve(), branch, token


def start(args: argparse.Namespace) -> int:
    reject_recursion()
    provider = args.provider or CALLER_DEFAULT_TARGET[args.caller]
    if not shutil.which(provider):
        raise FileNotFoundError(f"{provider} CLI is not installed or is not on PATH")
    repo = repo_root(Path(args.repo))
    path = manifest_path(repo, args.task_id)
    prompt = read_prompt(args)
    leases = sorted({normalize_lease(repo, lease) for lease in args.lease})
    inferred = infer_role(prompt)
    role = (
        "reviewer" if inferred == "reviewer" else "collaborator" if leases else "advisor"
    ) if args.role == "auto" else args.role
    if role == "collaborator" and not leases:
        raise ValueError("collaborator role requires at least one --lease")
    if role != "collaborator" and leases:
        raise ValueError("only collaborator role may hold leases")
    if args.worktree and role != "collaborator":
        raise ValueError("--worktree is only supported for the collaborator role")

    # Validate provider arguments and read-only preconditions BEFORE provisioning any manifest or worktree.
    session_id = str(uuid.uuid4()) if provider == "claude" else None
    preview_manifest = {
        "provider": provider,
        "role": role,
        "name": f"collaboration-{role}-{args.task_id}",
        "model": args.model,
        "effort": args.effort,
        "session_id": session_id,
        "leases": leases,
    }
    provider_arguments(preview_manifest, collaboration_prompt(preview_manifest, prompt), resume=False)
    if provider == "agy" and role != "collaborator" and is_checkout_dirty(repo):
        raise RuntimeError(
            "Antigravity headless mode cannot mechanically block file edits on a dirty checkout; "
            "commit your changes first (so bridge can snapshot HEAD into a disposable worktree) "
            "or use --provider claude / --provider codex to review uncommitted edits"
        )

    with task_lock(state_root(repo)):
        if path.exists():
            previous = load_manifest(path)
            if previous.get("status") not in {"released", "complete"}:
                raise RuntimeError(f"collaboration already exists: {args.task_id}")
            archive_id = previous.get("session_id") or str(previous.get("created_at", int(time.time())))
            archive = path.parent / f"manifest-{archive_id}.json"
            path.replace(archive)
        assert_no_conflicting_leases(repo, args.task_id, leases, isolated_worktree=args.worktree)
        base_sha = run_git(repo, "rev-parse", "HEAD")
        wt_path: Path | None = None
        wt_branch: str | None = None
        wt_token: str | None = None
        if args.worktree:
            wt_path, wt_branch, wt_token = create_isolated_worktree(repo, args.task_id, base_sha)
        target_repo = wt_path or repo
        manifest = {
            "version": 3,
            "task_id": args.task_id,
            "name": f"collaboration-{role}-{args.task_id}",
            "provider": provider,
            "caller": args.caller,
            "model": args.model,
            "effort": args.effort,
            "role": role,
            "session_id": session_id,
            "session_started": False,
            "timeout_seconds": args.timeout,
            "repo": str(repo),
            "worktree_path": str(wt_path) if wt_path else None,
            "worktree_branch": wt_branch,
            "worktree_token": wt_token,
            "worktree_cleaned": False,
            "base_sha": base_sha,
            "current_head": run_git(target_repo, "rev-parse", "HEAD"),
            "leases": leases,
            "lease_hashes": leased_hashes(target_repo, leases),
            "status": "active",
            "turn_count": 0,
            "created_at": int(time.time()),
            "updated_at": int(time.time()),
        }
        save_manifest(path, manifest)
    with task_lock(path.parent):
        return run_turn(repo, path, manifest, prompt, resume=False)


def resume(args: argparse.Namespace) -> int:
    reject_recursion()
    repo = repo_root(Path(args.repo))
    path = manifest_path(repo, args.task_id)
    with task_lock(path.parent):
        manifest = load_manifest(path)
        if manifest["role"] == "reviewer":
            raise RuntimeError("reviewer sessions are fresh and cannot be resumed")
        if manifest["status"] not in {"active", "blocked-by-policy"}:
            raise RuntimeError(f"collaboration cannot resume from status {manifest['status']}")
        if not manifest.get("session_id") or not manifest.get("session_started", True):
            raise RuntimeError("provider session did not start; release this task and start a new one")
        prompt = read_prompt(args)
        if args.timeout is not None:
            manifest["timeout_seconds"] = args.timeout
        return run_turn(repo, path, manifest, prompt, resume=True)


def show_status(args: argparse.Namespace) -> int:
    repo = repo_root(Path(args.repo))
    print(json.dumps(load_manifest(manifest_path(repo, args.task_id)), indent=2, sort_keys=True))
    return 0


def release(args: argparse.Namespace) -> int:
    reject_recursion()
    repo = repo_root(Path(args.repo))
    path = manifest_path(repo, args.task_id)
    with task_lock(path.parent):
        manifest = load_manifest(path)
        wt_path = manifest.get("worktree_path")
        wt_branch = manifest.get("worktree_branch")
        already_cleaned = bool(manifest.get("worktree_cleaned"))
        if args.cleanup_worktree and wt_path and not already_cleaned:
            wt = Path(wt_path).resolve()
            expected_base = worktree_base_dir(repo).resolve()
            if expected_base not in wt.parents:
                raise RuntimeError(f"refusing to remove worktree outside workbench-worktrees: {wt}")
            if wt.exists():
                remove_args = ["worktree", "remove"]
                if args.force:
                    remove_args.append("--force")
                remove_args.append(str(wt))
                run_git(repo, *remove_args)
            manifest["worktree_removed"] = True
            save_manifest(path, manifest)
            if wt_branch:
                delete_flag = "-D" if args.force else "-d"
                branch_check = subprocess.run(
                    ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{wt_branch}"],
                    cwd=repo,
                    check=False,
                )
                if branch_check.returncode == 0:
                    run_git(repo, "branch", delete_flag, wt_branch)
            manifest["worktree_cleaned"] = True
        manifest["status"] = "released"
        manifest["updated_at"] = int(time.time())
        manifest.pop("block_reason", None)
        save_manifest(path, manifest)
    if wt_path and not args.cleanup_worktree and not already_cleaned:
        print(f"released {args.task_id} (worktree kept at {wt_path}, branch {wt_branch}; pass --cleanup-worktree to remove)")
    else:
        print(f"released {args.task_id}")
    return 0


def acknowledge(args: argparse.Namespace) -> int:
    reject_recursion()
    if not args.accept_current_state:
        raise ValueError("acknowledge requires --accept-current-state")
    repo = repo_root(Path(args.repo))
    path = manifest_path(repo, args.task_id)
    with task_lock(path.parent):
        manifest = load_manifest(path)
        target_repo = execution_repo(repo, manifest)
        head = run_git(target_repo, "rev-parse", "HEAD")
        hashes = leased_hashes(target_repo, manifest.get("leases", []))
        changes = []
        if head != manifest.get("current_head", manifest.get("base_sha")):
            changes.append(f"HEAD: {manifest.get('current_head', manifest.get('base_sha'))} -> {head}")
        changes.extend(
            "leased path changed: " + lease
            for lease in sorted(changed_paths(manifest.get("lease_hashes", {}), hashes))
        )
        if manifest["status"] not in {"blocked-by-drift", "failed", "timed-out"} and not (
            manifest["status"] == "active" and changes
        ):
            raise RuntimeError(f"nothing to acknowledge from status {manifest['status']}")
        for change in changes:
            print(change)
        assert_no_conflicting_leases(
            repo,
            args.task_id,
            manifest.get("leases", []),
            isolated_worktree=bool(manifest.get("worktree_path")),
        )
        manifest["current_head"] = run_git(target_repo, "rev-parse", "HEAD")
        manifest["lease_hashes"] = leased_hashes(target_repo, manifest.get("leases", []))
        manifest["status"] = "active"
        manifest["updated_at"] = int(time.time())
        manifest.pop("block_reason", None)
        save_manifest(path, manifest)
    print(f"acknowledged current state for {args.task_id}")
    return 0


def run_council_member(provider: str, repo: Path, prompt: str, *, effort: str | None, timeout: float) -> dict:
    started = time.monotonic()
    try:
        if not shutil.which(provider):
            return {
                "provider": provider,
                "status": "unavailable",
                "elapsed_seconds": 0.0,
                "response": None,
                "error": f"{provider} CLI is not installed or not on PATH",
            }
        manifest = {
            "provider": provider,
            "role": "advisor",
            "name": f"council-{provider}-{int(time.time())}",
            "session_id": str(uuid.uuid4()) if provider == "claude" else None,
            "model": None,
            "effort": effort,
            "leases": [],
        }
        full_prompt = collaboration_prompt(manifest, prompt)
        arguments, stdin_text = provider_arguments(manifest, full_prompt, resume=False)

        ro_drift: list[str] = []
        if provider == "agy":
            with disposable_ro_worktree(repo) as ro_wt:
                ro_before = status_snapshot(ro_wt, include_ignored=False)
                ro_head_before = run_git(ro_wt, "rev-parse", "HEAD")
                completed = execute_provider(arguments, ro_wt, stdin_text, timeout)
                ro_after = status_snapshot(ro_wt, include_ignored=False)
                ro_head_after = run_git(ro_wt, "rev-parse", "HEAD")
                ro_drift = sorted(changed_paths(ro_before, ro_after) | committed_paths(ro_wt, ro_head_before, ro_head_after))
                if ro_head_before != ro_head_after:
                    ro_drift.append(".git/HEAD")
        else:
            completed = execute_provider(arguments, repo, stdin_text, timeout)

        elapsed = round(time.monotonic() - started, 2)
        policy_reason = policy_denial_reason(completed.stdout, completed.stderr)
        outcome_error = provider_outcome(completed.stdout, manifest)
        text = assistant_result(completed.stdout, manifest.get("session_id"))
        if ro_drift:
            status = "blocked-by-drift"
            error_msg = "provider mutated its read-only snapshot: " + ", ".join(ro_drift)
        elif policy_reason:
            status, error_msg = "blocked-by-policy", policy_reason
        elif completed.returncode == 124:
            status, error_msg = "timed-out", f"provider timed out after {timeout:g} seconds"
        elif completed.returncode != 0 or outcome_error:
            status = "failed"
            error_msg = (
                provider_failure(completed.stdout, provider)
                or filtered_stderr(completed.stderr)
                or outcome_error
                or f"provider exited {completed.returncode}"
            )
        else:
            status, error_msg = "ok", None
        return {
            "provider": provider,
            "status": status,
            "session_id": manifest.get("session_id"),
            "elapsed_seconds": elapsed,
            "response": text,
            "error": error_msg,
        }
    except Exception as error:
        return {
            "provider": provider,
            "status": "failed",
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "response": None,
            "error": str(error),
        }


def council(args: argparse.Namespace) -> int:
    reject_recursion()
    repo = repo_root(Path(args.repo))
    prompt = read_prompt(args)
    if args.providers is not None:
        selected = [p.strip() for p in args.providers.split(",") if p.strip()]
        if not selected:
            raise ValueError("council --providers must not be empty")
        invalid = [p for p in selected if p not in PROVIDERS]
        if invalid:
            raise ValueError(f"unknown council provider(s): {', '.join(invalid)}; choose from {', '.join(PROVIDERS)}")
        selected = list(dict.fromkeys(selected))
    else:
        selected = list(PROVIDERS)

    before = status_snapshot(repo)
    before_head = run_git(repo, "rev-parse", "HEAD")

    results_by_provider: dict[str, dict] = {}
    drift: list[str] = []
    try:
        with ThreadPoolExecutor(max_workers=len(selected)) as pool:
            futures = {
                pool.submit(
                    run_council_member,
                    provider,
                    repo,
                    prompt,
                    effort=args.effort,
                    timeout=args.timeout,
                ): provider
                for provider in selected
            }
            for future in as_completed(futures):
                provider = futures[future]
                try:
                    results_by_provider[provider] = future.result()
                except Exception as error:
                    results_by_provider[provider] = {
                        "provider": provider,
                        "status": "failed",
                        "elapsed_seconds": 0.0,
                        "response": None,
                        "error": str(error),
                    }
    finally:
        after = status_snapshot(repo)
        after_head = run_git(repo, "rev-parse", "HEAD")
        drift = sorted(changed_paths(before, after) | committed_paths(repo, before_head, after_head))
        if before_head != after_head:
            drift.append(".git/HEAD")

    ordered = [results_by_provider[p] for p in selected if p in results_by_provider]
    member_drift = any(entry["status"] == "blocked-by-drift" for entry in ordered)

    if args.json:
        print(json.dumps({"repo": str(repo), "drift": drift, "results": ordered}, indent=2))
    else:
        for entry in ordered:
            header = f"## {entry['provider']} ({entry['status']}, {entry['elapsed_seconds']}s)"
            print(header)
            if entry.get("response"):
                print(entry["response"].strip())
            if entry.get("error"):
                print(f"\nError: {entry['error']}")
            print()
        if drift:
            print("council blocked-by-drift: repository changed during read-only council: " + ", ".join(drift), file=sys.stderr)

    if drift or member_drift:
        return 3
    if not any(entry["status"] == "ok" for entry in ordered):
        return 1
    return 0


def discover_claude_models(home: Path) -> dict:
    info: dict = {"provider": "claude", "installed": bool(shutil.which("claude")), "default": None, "aliases": [], "models": []}
    settings_path = home / ".claude" / "settings.json"
    if settings_path.is_file():
        try:
            settings = json.loads(settings_path.read_text())
        except (OSError, json.JSONDecodeError):
            settings = {}
        if isinstance(settings, dict):
            if isinstance(settings.get("model"), str) and settings["model"].strip():
                info["default"] = settings["model"].strip()
            found: list[str] = []
            avail = settings.get("availableModels")
            if isinstance(avail, list):
                found.extend(m.strip() for m in avail if isinstance(m, str) and m.strip())
            model_settings = settings.get("modelSettings")
            if isinstance(model_settings, dict):
                found.extend(k.strip() for k in model_settings.keys() if isinstance(k, str) and k.strip())
            info["models"] = list(dict.fromkeys(found))
    if info["installed"]:
        try:
            help_res = subprocess.run(["claude", "--help"], text=True, capture_output=True, timeout=10, check=False)
            match = re.search(r"--model\s+<[^>]+>.*?(?=\n\s+-|\Z)", help_res.stdout, re.S)
            if help_res.returncode == 0 and match:
                aliases = re.findall(r"'([a-z0-9][a-z0-9._-]*)'", match.group())
                info["aliases"] = list(dict.fromkeys(aliases))
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def discover_codex_models(home: Path) -> dict:
    info: dict = {"provider": "codex", "installed": bool(shutil.which("codex")), "default": None, "aliases": [], "models": []}
    config_path = home / ".codex" / "config.toml"
    catalog_path: Path | None = None
    if config_path.is_file():
        try:
            for raw_line in config_path.read_text().splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("["):
                    break
                m_default = re.match(r'^model\s*=\s*"([^"]+)"', line)
                if m_default:
                    info["default"] = m_default.group(1).strip()
                m_catalog = re.match(r'^model_catalog_json\s*=\s*"([^"]+)"', line)
                if m_catalog:
                    catalog_path = Path(os.path.expanduser(m_catalog.group(1).strip()))
        except OSError:
            pass
    if catalog_path and catalog_path.is_file():
        try:
            data = json.loads(catalog_path.read_text())
            entries = data.get("models", data) if isinstance(data, dict) else data
            if isinstance(entries, list):
                slugs = []
                for entry in entries:
                    if isinstance(entry, str) and entry.strip():
                        slugs.append(entry.strip())
                    elif isinstance(entry, dict):
                        slug = entry.get("slug") or entry.get("id") or entry.get("name")
                        if isinstance(slug, str) and slug.strip():
                            slugs.append(slug.strip())
                info["models"] = list(dict.fromkeys(slugs))
        except (OSError, json.JSONDecodeError):
            pass
    return info


def discover_opencode_models(home: Path) -> dict:
    info: dict = {"provider": "opencode", "installed": bool(shutil.which("opencode")), "default": None, "aliases": [], "models": []}
    for filename in ("opencode.jsonc", "opencode.json"):
        cfg = home / ".config" / "opencode" / filename
        if not cfg.is_file():
            continue
        try:
            text = cfg.read_text()
            match = re.search(r'"model"\s*:\s*"([^"]+)"', text)
            if match:
                info["default"] = match.group(1).strip()
                break
        except OSError:
            pass
    if info["installed"]:
        try:
            res = subprocess.run(["opencode", "models"], text=True, capture_output=True, timeout=10, check=False)
            if res.returncode == 0:
                lines = [line.strip() for line in res.stdout.splitlines() if line.strip() and "/" in line and not line.strip().startswith("#")]
                info["models"] = list(dict.fromkeys(lines))
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def discover_agy_models(home: Path) -> dict:
    return {"provider": "agy", "installed": bool(shutil.which("agy")), "default": None, "aliases": [], "models": []}


def list_models(args: argparse.Namespace) -> int:
    home = Path.home()
    discoverers = {
        "agy": discover_agy_models,
        "claude": discover_claude_models,
        "codex": discover_codex_models,
        "opencode": discover_opencode_models,
    }
    selected = [args.provider] if args.provider else list(PROVIDERS)
    results = [discoverers[p](home) for p in selected]
    if args.json:
        print(json.dumps({"providers": results}, indent=2))
        return 0
    for item in results:
        status = "installed" if item["installed"] else "not installed"
        default = item["default"] or "(CLI default)"
        print(f"## {item['provider']} ({status}) — default: {default}")
        if item["aliases"]:
            print("  aliases: " + ", ".join(item["aliases"]))
        if item["models"]:
            print("  models:  " + ", ".join(item["models"]))
        elif item["installed"] and not item["aliases"]:
            print("  models:  (uses CLI default; pass --model to override)")
    return 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    subparsers = result.add_subparsers(dest="command", required=True)
    for command in ("start", "resume"):
        child = subparsers.add_parser(command)
        child.add_argument("--task-id", required=True)
        child.add_argument("--repo", default=".")
        prompt_group = child.add_mutually_exclusive_group()
        prompt_group.add_argument("--prompt")
        prompt_group.add_argument("--prompt-file")
        child.add_argument(
            "--timeout",
            type=positive_timeout,
            default=TURN_TIMEOUT_SECONDS if command == "start" else None,
            help="seconds per turn; persists on resume (default: 900)",
        )
        if command == "start":
            route = child.add_mutually_exclusive_group(required=True)
            route.add_argument("--caller", choices=PROVIDERS, help="call a different default provider")
            route.add_argument("--provider", choices=PROVIDERS, help="explicit provider target")
            child.add_argument("--model", help="provider model; omitted uses its configured default")
            child.add_argument("--effort", choices=EFFORTS, help="provider reasoning effort; stored and reused on resume")
            child.add_argument("--role", choices=("auto", "advisor", "collaborator", "reviewer"), default="auto")
            child.add_argument("--lease", action="append", default=[])
            child.add_argument(
                "--worktree",
                action="store_true",
                help="run collaborator in an isolated git worktree on branch bridge/<task-id>-<token>",
            )
    for command in ("status", "release", "acknowledge"):
        child = subparsers.add_parser(command)
        child.add_argument("--task-id", required=True)
        child.add_argument("--repo", default=".")
        if command == "acknowledge":
            child.add_argument("--accept-current-state", action="store_true")
        if command == "release":
            child.add_argument("--cleanup-worktree", action="store_true", help="remove isolated worktree and branch")
            child.add_argument("--force", action="store_true", help="force worktree and branch removal even if dirty or unmerged")
    council_parser = subparsers.add_parser("council", help="run read-only parallel opinions across providers")
    council_parser.add_argument("--repo", default=".")
    council_prompt = council_parser.add_mutually_exclusive_group()
    council_prompt.add_argument("--prompt")
    council_prompt.add_argument("--prompt-file")
    council_parser.add_argument("--providers", help="comma-separated subset of agy,claude,codex,opencode (default: all installed)")
    council_parser.add_argument("--effort", choices=EFFORTS, help="reasoning effort forwarded to providers")
    council_parser.add_argument("--timeout", type=positive_timeout, default=COUNCIL_TIMEOUT_SECONDS)
    council_parser.add_argument("--json", action="store_true", help="emit structured JSON")
    models_parser = subparsers.add_parser("models", help="list configured defaults, aliases, and local model slugs per installed provider")
    models_parser.add_argument("--provider", choices=PROVIDERS, help="inspect a single provider")
    models_parser.add_argument("--json", action="store_true", help="emit structured JSON")
    return result


def reject_recursion() -> None:
    if any(os.environ.get(marker) for marker in RECURSION_MARKERS):
        raise RuntimeError("recursive collaboration is not allowed; return to the parent agent")


def positive_timeout(value: str) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive finite number")
    return seconds


def main() -> int:
    args = parser().parse_args()
    try:
        return {
            "start": start,
            "resume": resume,
            "status": show_status,
            "release": release,
            "acknowledge": acknowledge,
            "council": council,
            "models": list_models,
        }[args.command](args)
    except (FileNotFoundError, RuntimeError, ValueError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
