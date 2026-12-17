#!/usr/bin/env python3
"""Offline unit and integration tests for bridge.py (no real model calls)."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


CONTROLLER = Path(__file__).with_name("bridge.py")
SPEC = importlib.util.spec_from_file_location("bridge", CONTROLLER)
assert SPEC and SPEC.loader
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)

THREAD_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
AGY_CONV_ID = "11111111-2222-4333-8444-555555555555"
OPENCODE_SESSION_ID = "ses_0123456789abcdef"

FAKE_PROVIDER = r'''
import json
import os
from pathlib import Path
import subprocess
import sys
import time

provider = Path(sys.argv[0]).name
arguments = sys.argv[1:]
if arguments == ["--help"]:
    print(os.environ.get(
        "FIXTURE_HELP",
        "--effort <level> Effort (low, medium, high, xhigh, max)\n"
        "  --model <model> Model for the current session. Use an alias (e.g. 'fable', 'opus', or 'sonnet').\n",
    ))
    sys.exit(0)
if provider == "opencode" and arguments == ["models"]:
    print(os.environ.get("FIXTURE_OPENCODE_MODELS", "example-gemini/model-neon\nexample-openai/model-terra"))
    sys.exit(0)
stdin_prompt = sys.stdin.read()
prompt = stdin_prompt
for arg in arguments:
    if arg.startswith("--print="):
        prompt = arg.split("=", 1)[1]

log_path = os.environ.get("FIXTURE_CALLS")
if log_path:
    with open(log_path, "a") as stream:
        stream.write(json.dumps({
            "provider": provider,
            "arguments": arguments,
            "cwd": os.getcwd(),
            "prompt": prompt,
            "collab_active": os.environ.get("COLLABORATE_WITH_AGENT_ACTIVE"),
            "bridge_active": os.environ.get("WORKBENCH_BRIDGE_ACTIVE"),
        }) + "\n")

mode = os.environ.get(f"FIXTURE_MODE_{provider.upper()}", os.environ.get("FIXTURE_MODE", "success"))
sleep_s = float(os.environ.get("FIXTURE_SLEEP", "0"))
if sleep_s > 0:
    time.sleep(sleep_s)

if mode == "edit-allowed-and-ignored":
    Path("allowed.txt").write_text("updated by " + provider + "\n")
    Path("build").mkdir(exist_ok=True)
    Path("build/cache.tmp").write_text("ignored build output\n")
elif mode == "edit-outside":
    Path("outside.txt").write_text("unauthorized edit\n")
elif mode == "stage-allowed":
    subprocess.run(["git", "add", "allowed.txt"], check=True)
elif mode == "commit-allowed":
    Path("allowed.txt").write_text("committed by child\n")
    subprocess.run(["git", "add", "allowed.txt"], check=True)
    subprocess.run(["git", "commit", "-qm", "unauthorized child commit"], check=True)
elif mode == "switch-branch":
    subprocess.run(["git", "checkout", "-q", "-b", "rogue-branch"], check=True)
elif mode == "council-mutate":
    Path("allowed.txt").write_text("mutated in council\n")
elif mode == "timeout":
    if provider == "agy":
        print(json.dumps({"event": "init", "conversation_id": os.environ["FIXTURE_AGY_CONV"]}), flush=True)
        print(json.dumps({"event": "step_update", "step_update": {
            "conversation_id": os.environ["FIXTURE_AGY_CONV"],
            "step_index": 1,
            "state": "ACTIVE",
            "step_type": "agent_response",
            "text_delta": "partial agy ",
        }}), flush=True)
        print(json.dumps({"event": "step_update", "step_update": {
            "conversation_id": os.environ["FIXTURE_AGY_CONV"],
            "step_index": 1,
            "state": "ACTIVE",
            "step_type": "agent_response",
            "text_delta": "progress",
        }}), flush=True)
    elif provider == "codex":
        print(json.dumps({"type": "thread.started", "thread_id": os.environ["FIXTURE_THREAD"]}), flush=True)
        print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "partial codex"}}), flush=True)
    elif provider == "opencode":
        oc_sid = os.environ["FIXTURE_OPENCODE_SESSION"]
        print(json.dumps({"type": "step_start", "sessionID": oc_sid, "part": {"type": "step-start"}}), flush=True)
        print(json.dumps({"type": "text", "sessionID": oc_sid, "part": {"type": "text", "text": "partial opencode"}}), flush=True)
    else:
        sid = arguments[arguments.index("--session-id") + 1] if "--session-id" in arguments else arguments[arguments.index("--resume") + 1]
        print(json.dumps({"type": "system", "session_id": sid}), flush=True)
        print(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "partial claude"}]}}), flush=True)
    time.sleep(20)

reply = os.environ.get("FIXTURE_REPLY", "done")
if provider == "agy":
    conv_id = os.environ.get("FIXTURE_AGY_CONV_OVERRIDE", os.environ["FIXTURE_AGY_CONV"])
    print(json.dumps({"event": "init", "conversation_id": conv_id}))
    if mode == "hook-denial":
        print(json.dumps({"event": "result", "result": {
            "conversation_id": conv_id,
            "status": "ERROR",
            "response": "",
            "error": "blocked by dcg hook",
            "finished_reason": "TERMINAL_CUSTOM_HOOK",
        }}))
        sys.exit(1)
    if mode == "soft-permission-denial":
        print("permission denied for tool run_command", file=sys.stderr)
        print(json.dumps({"event": "result", "result": {
            "conversation_id": conv_id,
            "status": "SUCCESS",
            "response": "Tried to run tool.\n",
        }}))
        sys.exit(0)
    if mode == "malformed-missing-status":
        print(json.dumps({"event": "result", "result": {
            "conversation_id": conv_id,
            "response": "looks fine without status\n",
        }}))
        sys.exit(0)
    if mode == "malformed-non-dict-result":
        print(json.dumps({"event": "step_update", "step_update": {
            "conversation_id": conv_id,
            "step_index": 1,
            "state": "DONE",
            "step_type": "agent_response",
            "text_delta": "delta text",
        }}))
        print(json.dumps({"event": "result", "result": "not-a-dict"}))
        sys.exit(0)
    if mode == "provider-error":
        print(json.dumps({"event": "result", "result": {
            "conversation_id": conv_id,
            "status": "ERROR",
            "response": "",
            "error": "agy backend error",
        }}))
        sys.exit(1)
    print(json.dumps({"event": "step_update", "step_update": {
        "conversation_id": conv_id,
        "step_index": 1,
        "state": "DONE",
        "step_type": "agent_response",
        "text_delta": f"agy reply: {reply}",
    }}))
    print(json.dumps({"event": "result", "result": {
        "conversation_id": conv_id,
        "status": "SUCCESS",
        "response": f"agy reply: {reply}\n",
    }}))
elif provider == "opencode":
    oc_sid = os.environ.get("FIXTURE_OPENCODE_SESSION_OVERRIDE", os.environ["FIXTURE_OPENCODE_SESSION"])
    if mode == "provider-error":
        print(json.dumps({"type": "error", "sessionID": oc_sid, "error": {"type": "provider.no-route", "message": "Model unavailable: bogus/model"}}))
        sys.exit(1)
    if mode == "permission-denial":
        print(json.dumps({"type": "error", "sessionID": oc_sid, "error": {"type": "permission.denied", "message": "permission denied for edit"}}))
        sys.exit(1)
    if mode == "truncated-tool-calls":
        print(json.dumps({"type": "step_start", "sessionID": oc_sid, "part": {"type": "step-start"}}))
        print(json.dumps({"type": "text", "sessionID": oc_sid, "part": {"type": "text", "text": "calling tool..."}}))
        print(json.dumps({"type": "step_finish", "sessionID": oc_sid, "part": {"type": "step-finish", "reason": "tool-calls"}}))
        sys.exit(0)
    if mode == "multi-step":
        print(json.dumps({"type": "step_start", "sessionID": oc_sid, "part": {"type": "step-start"}}))
        print(json.dumps({"type": "text", "sessionID": oc_sid, "part": {"type": "text", "text": "intermediate note"}}))
        print(json.dumps({"type": "step_finish", "sessionID": oc_sid, "part": {"type": "step-finish", "reason": "tool-calls"}}))
        print(json.dumps({"type": "step_start", "sessionID": oc_sid, "part": {"type": "step-start"}}))
        print(json.dumps({"type": "text", "sessionID": oc_sid, "part": {"type": "text", "text": f"opencode final: {reply}"}}))
        print(json.dumps({"type": "step_finish", "sessionID": oc_sid, "part": {"type": "step-finish", "reason": "stop"}}))
        sys.exit(0)
    print(json.dumps({"type": "step_start", "sessionID": oc_sid, "part": {"type": "step-start"}}))
    print(json.dumps({"type": "text", "sessionID": oc_sid, "part": {"type": "text", "text": f"opencode reply: {reply}"}}))
    print(json.dumps({"type": "step_finish", "sessionID": oc_sid, "part": {"type": "step-finish", "reason": "stop"}}))
elif provider == "codex":
    print(json.dumps({"type": "thread.started", "thread_id": os.environ["FIXTURE_THREAD"]}))
    if mode == "provider-error":
        print(json.dumps({"type": "turn.failed", "error": {"message": "codex backend error"}}))
        sys.exit(1)
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": f"codex reply: {reply}"}}))
    print(json.dumps({"type": "turn.completed", "usage": {}}))
else:
    if mode == "provider-error":
        print(json.dumps({"type": "result", "is_error": True, "result": "claude backend error"}))
        sys.exit(1)
    print(json.dumps({"type": "result", "is_error": False, "result": f"claude reply: {reply}"}))
'''


class BridgeArgumentTests(unittest.TestCase):
    def test_agy_advisor_arguments_are_sandboxed_and_never_use_plan_mode(self):
        manifest = {"provider": "agy", "role": "advisor", "session_id": None}
        args = bridge.agy_arguments(manifest, "Check this", resume=False)
        self.assertIn("--sandbox", args)
        self.assertIn("--disable-slash-commands", args)
        self.assertNotIn("--mode", args)
        self.assertNotIn("--dangerously-skip-permissions", args)
        self.assertTrue(any(a == "--print=Check this" for a in args))

    def test_agy_collaborator_uses_accept_edits_and_resume_uses_conversation(self):
        manifest = {"provider": "agy", "role": "collaborator", "session_id": AGY_CONV_ID, "effort": "high"}
        args = bridge.agy_arguments(manifest, "Continue", resume=True)
        self.assertIn("--mode", args)
        self.assertIn("accept-edits", args)
        self.assertIn("--conversation", args)
        self.assertIn(AGY_CONV_ID, args)
        self.assertIn("--effort", args)
        self.assertIn("high", args)

    def test_agy_rejects_minimal_effort(self):
        manifest = {"provider": "agy", "role": "advisor", "effort": "minimal"}
        with self.assertRaisesRegex(ValueError, "Antigravity CLI does not support effort minimal"):
            bridge.agy_arguments(manifest, "Hi", resume=False)

    def test_opencode_arguments_respect_roles_resume_model_and_never_pass_auto(self):
        adv_manifest = {"provider": "opencode", "role": "advisor", "name": "collaboration-advisor-t1", "session_id": None}
        adv_args = bridge.opencode_arguments(adv_manifest, resume=False)
        self.assertEqual(adv_args[:6], ["opencode", "run", "--format", "json", "--agent", "plan"])
        self.assertIn("--archived", adv_args)
        self.assertIn("--title", adv_args)
        self.assertNotIn("--auto", adv_args)

        collab_manifest = {
            "provider": "opencode",
            "role": "collaborator",
            "name": "collaboration-collaborator-t2",
            "session_id": OPENCODE_SESSION_ID,
            "model": "example-provider/example-model",
            "effort": "high",
        }
        collab_args = bridge.opencode_arguments(collab_manifest, resume=True)
        self.assertEqual(collab_args[:6], ["opencode", "run", "--format", "json", "--agent", "build"])
        self.assertIn("--session", collab_args)
        self.assertIn(OPENCODE_SESSION_ID, collab_args)
        self.assertNotIn("--archived", collab_args)
        self.assertNotIn("--auto", collab_args)
        self.assertIn("--model", collab_args)
        self.assertIn("example-provider/example-model#high", collab_args)

    def test_opencode_rejects_effort_without_model_or_conflicting_variant(self):
        with self.assertRaisesRegex(ValueError, "provider/model#variant"):
            bridge.opencode_arguments({"provider": "opencode", "role": "advisor", "name": "t", "effort": "high"}, resume=False)
        with self.assertRaisesRegex(ValueError, "already specifies a #variant"):
            bridge.opencode_arguments(
                {"provider": "opencode", "role": "advisor", "name": "t", "model": "p/m#low", "effort": "high"},
                resume=False,
            )

    def test_lead_skill_and_agent_body_stay_in_sync(self):
        plugin_root = CONTROLLER.parents[3]
        skill_text = (plugin_root / "skills/lead/SKILL.md").read_text()
        agent_text = (plugin_root / "agents/lead.md").read_text()
        skill_body = skill_text.split("---", 2)[2].split("\n## Task:", 1)[0].strip()
        agent_body = agent_text.split("---", 2)[2].split("\n## Task\n", 1)[0].strip()
        self.assertEqual(skill_body, agent_body)


class BridgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.binary = self.root / "bin"
        self.binary.mkdir()
        self.log = self.root / "calls.jsonl"
        self.environment = os.environ.copy()
        for marker in bridge.RECURSION_MARKERS:
            self.environment.pop(marker, None)
        self.environment.update({
            "PATH": str(self.binary),
            "FIXTURE_CALLS": str(self.log),
            "FIXTURE_THREAD": THREAD_ID,
            "FIXTURE_AGY_CONV": AGY_CONV_ID,
            "FIXTURE_OPENCODE_SESSION": OPENCODE_SESSION_ID,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        })
        git = shutil.which("git")
        if not git:
            self.skipTest("git is required")
        (self.binary / "git").symlink_to(git)
        for provider in ("agy", "claude", "codex", "opencode"):
            script = self.binary / provider
            script.write_text(f"#!{sys.executable}\n" + FAKE_PROVIDER)
            script.chmod(0o755)
        for git_args in (
            ["init", "-q"],
            ["config", "user.name", "Fixture"],
            ["config", "user.email", "fixture@example.invalid"],
        ):
            self.git(*git_args)
        (self.repo / ".gitignore").write_text("build/\n")
        (self.repo / "allowed.txt").write_text("initial\n")
        (self.repo / "outside.txt").write_text("untouched\n")
        self.git("add", ".gitignore", "allowed.txt", "outside.txt")
        self.git("commit", "-qm", "fixture")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.environment,
            text=True, capture_output=True, check=True,
        )

    def invoke(self, *args, extra_env=None, timeout=15):
        env = self.environment.copy()
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, str(CONTROLLER), *args],
            env=env, text=True, input="", capture_output=True,
            check=False, timeout=timeout,
        )

    def manifest(self, task_id):
        return json.loads((self.repo / ".git/workbench-bridge" / task_id / "manifest.json").read_text())

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_state_isolated_from_legacy_codex_collaborators(self):
        res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "iso-state",
            "--provider", "codex", "--role", "advisor", "--prompt", "Advise",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.repo / ".git/workbench-bridge/iso-state/manifest.json").exists())
        self.assertFalse((self.repo / ".git/codex-collaborators").exists())

    def test_agy_readonly_runs_in_disposable_worktree_and_refuses_dirty_checkout(self):
        # Clean checkout succeeds in a disposable detached worktree that is removed after the turn.
        start_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "agy-adv",
            "--provider", "agy", "--role", "advisor", "--prompt", "Advise on architecture",
        )
        self.assertEqual(start_res.returncode, 0, start_res.stdout + start_res.stderr)
        call = self.calls()[-1]
        self.assertIn("workbench-ro/ro-", call["cwd"])
        self.assertFalse(Path(call["cwd"]).exists())
        self.assertEqual(call["collab_active"], "1")
        self.assertEqual(call["bridge_active"], "1")

        # Mutation inside agy's disposable worktree never touches the parent checkout and reports drift.
        mut_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "agy-mut",
            "--provider", "agy", "--role", "reviewer", "--prompt", "Review",
            extra_env={"FIXTURE_MODE": "council-mutate"},
        )
        self.assertEqual(mut_res.returncode, 3)
        self.assertEqual(self.manifest("agy-mut")["status"], "blocked-by-drift")
        self.assertEqual((self.repo / "allowed.txt").read_text(), "initial\n")

        # Dirty checkout is refused cleanly before launching agy.
        (self.repo / "allowed.txt").write_text("dirty uncommitted edit\n")
        dirty_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "agy-dirty",
            "--provider", "agy", "--role", "advisor", "--prompt", "Advise",
        )
        self.assertEqual(dirty_res.returncode, 2)
        self.assertIn("dirty checkout", dirty_res.stderr)
        self.assertFalse((self.repo / ".git/workbench-bridge/agy-dirty").exists())

    def test_agy_hook_denial_soft_denial_and_malformed_results_fail_closed(self):
        for mode, expected_code, expected_status in (
            ("hook-denial", 3, "blocked-by-policy"),
            ("soft-permission-denial", 3, "blocked-by-policy"),
            ("malformed-missing-status", 1, "failed"),
            ("malformed-non-dict-result", 1, "failed"),
        ):
            with self.subTest(mode=mode):
                task = f"agy-{mode}"
                res = self.invoke(
                    "start", "--repo", str(self.repo), "--task-id", task,
                    "--provider", "agy", "--role", "advisor", "--prompt", "Check",
                    extra_env={"FIXTURE_MODE": mode},
                )
                self.assertEqual(res.returncode, expected_code, res.stdout + res.stderr)
                self.assertEqual(self.manifest(task)["status"], expected_status)

    def test_agy_timeout_recovers_streamed_text_delta(self):
        res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "agy-to",
            "--provider", "agy", "--role", "advisor", "--timeout", "0.4",
            "--prompt", "Slow task", extra_env={"FIXTURE_MODE": "timeout"},
        )
        self.assertEqual(res.returncode, 124)
        self.assertIn("partial agy progress", res.stdout)
        self.assertEqual(self.manifest("agy-to")["status"], "timed-out")

    def test_drift_detects_staging_branch_switch_and_leased_commit(self):
        # 1. Staging an already-modified file changes status code (" M" -> "M ") and triggers drift.
        (self.repo / "allowed.txt").write_text("pre-existing unstaged edit\n")
        stage_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "drift-stage",
            "--provider", "codex", "--role", "advisor", "--prompt", "Advise",
            extra_env={"FIXTURE_MODE": "stage-allowed"},
        )
        self.assertEqual(stage_res.returncode, 3)
        self.assertEqual(self.manifest("drift-stage")["status"], "blocked-by-drift")
        self.git("reset", "-q", "HEAD", "allowed.txt")
        self.git("checkout", "--", "allowed.txt")

        # 2. Switching branches at the same SHA triggers drift.
        branch_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "drift-branch",
            "--provider", "codex", "--role", "advisor", "--prompt", "Advise",
            extra_env={"FIXTURE_MODE": "switch-branch"},
        )
        self.assertEqual(branch_res.returncode, 3)
        self.assertEqual(self.manifest("drift-branch")["status"], "blocked-by-drift")
        self.git("checkout", "-q", "-")
        self.git("branch", "-D", "rogue-branch")

        # 3. Committing even leased-only files triggers drift because commits are forbidden.
        commit_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "drift-commit",
            "--provider", "codex", "--role", "collaborator", "--worktree",
            "--lease", "allowed.txt", "--prompt", "Implement",
            extra_env={"FIXTURE_MODE": "commit-allowed"},
        )
        self.assertEqual(commit_res.returncode, 3)
        self.assertIn("moved HEAD", self.manifest("drift-commit")["block_reason"])

    def test_invalid_effort_leaves_no_orphan_worktree_or_manifest(self):
        res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "bad-eff",
            "--provider", "agy", "--role", "collaborator", "--worktree",
            "--effort", "minimal", "--lease", "allowed.txt", "--prompt", "Edit",
        )
        self.assertEqual(res.returncode, 2)
        self.assertFalse((self.repo / ".git/workbench-bridge/bad-eff").exists())
        wt_dir = self.repo / ".git/workbench-worktrees"
        self.assertEqual(list(wt_dir.glob("*")) if wt_dir.exists() else [], [])

    def test_worktree_collaborator_unique_tokens_and_idempotent_cleanup(self):
        res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "wt-ok",
            "--provider", "codex", "--role", "collaborator", "--worktree",
            "--lease", "allowed.txt", "--prompt", "Implement slice",
            extra_env={"FIXTURE_MODE": "edit-allowed-and-ignored"},
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        m = self.manifest("wt-ok")
        self.assertEqual(m["status"], "active")
        wt = Path(m["worktree_path"])
        self.assertTrue(wt.exists())
        self.assertTrue(m["worktree_token"])
        self.assertTrue(m["worktree_branch"].startswith("bridge/wt-ok-"))
        self.assertEqual((wt / "allowed.txt").read_text(), "updated by codex\n")
        self.assertEqual((self.repo / "allowed.txt").read_text(), "initial\n")

        # Dirty worktree refuses cleanup without --force, succeeds with --force, and repeat cleanup is safe no-op.
        clean_refused = self.invoke("release", "--repo", str(self.repo), "--task-id", "wt-ok", "--cleanup-worktree")
        self.assertEqual(clean_refused.returncode, 2)
        clean_forced = self.invoke("release", "--repo", str(self.repo), "--task-id", "wt-ok", "--cleanup-worktree", "--force")
        self.assertEqual(clean_forced.returncode, 0, clean_forced.stderr)
        self.assertFalse(wt.exists())
        repeat = self.invoke("release", "--repo", str(self.repo), "--task-id", "wt-ok", "--cleanup-worktree", "--force")
        self.assertEqual(repeat.returncode, 0, repeat.stderr)

    def test_council_runs_concurrently_rejects_empty_providers_and_detects_drift(self):
        empty = self.invoke("council", "--repo", str(self.repo), "--providers", "", "--prompt", "Compare")
        self.assertEqual(empty.returncode, 2)
        self.assertIn("must not be empty", empty.stderr)

        # True concurrency check: 3 providers sleeping 0.45s each must complete well under 1.2s total.
        started = time.monotonic()
        res = self.invoke(
            "council", "--repo", str(self.repo), "--prompt", "Compare approaches", "--json",
            extra_env={"FIXTURE_MODE_CLAUDE": "provider-error", "FIXTURE_SLEEP": "0.45"},
        )
        elapsed = time.monotonic() - started
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertLess(elapsed, 1.2, f"council appeared sequential ({elapsed:.2f}s)")
        payload = json.loads(res.stdout)
        by_provider = {entry["provider"]: entry for entry in payload["results"]}
        self.assertEqual(by_provider["agy"]["status"], "ok")
        self.assertEqual(by_provider["codex"]["status"], "ok")
        self.assertEqual(by_provider["opencode"]["status"], "ok")
        self.assertEqual(by_provider["claude"]["status"], "failed")
        self.assertEqual(payload["drift"], [])

        # Mutation by agy inside council is isolated from parent checkout and still exits 3.
        mut = self.invoke(
            "council", "--repo", str(self.repo), "--providers", "agy,codex", "--prompt", "Advise",
            extra_env={"FIXTURE_MODE_AGY": "council-mutate"},
        )
        self.assertEqual(mut.returncode, 3)
        self.assertEqual((self.repo / "allowed.txt").read_text(), "initial\n")

    def test_opencode_lifecycle_multistep_errors_timeout_and_worktree(self):
        # Multi-step advisor start returns final step text and stores resumable session ID.
        start_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "oc-adv",
            "--provider", "opencode", "--role", "advisor", "--prompt", "Review architecture",
            extra_env={"FIXTURE_MODE": "multi-step", "FIXTURE_REPLY": "step2"},
        )
        self.assertEqual(start_res.returncode, 0, start_res.stdout + start_res.stderr)
        self.assertEqual(start_res.stdout.strip(), "opencode final: step2")
        self.assertEqual(self.manifest("oc-adv")["session_id"], OPENCODE_SESSION_ID)

        # Resume verifies session continuity and passes --session.
        resume_res = self.invoke(
            "resume", "--repo", str(self.repo), "--task-id", "oc-adv", "--prompt", "Follow up",
            extra_env={"FIXTURE_REPLY": "second"},
        )
        self.assertEqual(resume_res.returncode, 0, resume_res.stdout + resume_res.stderr)
        self.assertIn("--session", self.calls()[-1]["arguments"])
        self.assertEqual(resume_res.stdout.strip(), "opencode reply: second")

        # Mismatched session ID on resume fails closed.
        mismatch = self.invoke(
            "resume", "--repo", str(self.repo), "--task-id", "oc-adv", "--prompt", "Again",
            extra_env={"FIXTURE_OPENCODE_SESSION_OVERRIDE": "ses_other"},
        )
        self.assertEqual(mismatch.returncode, 1)
        self.assertIn("different session", self.manifest("oc-adv")["block_reason"])

        # Permission denial -> blocked-by-policy (3); model error and truncated tool-calls -> failed (1).
        for mode, expected_code, expected_status in (
            ("permission-denial", 3, "blocked-by-policy"),
            ("provider-error", 1, "failed"),
            ("truncated-tool-calls", 1, "failed"),
        ):
            with self.subTest(mode=mode):
                task = f"oc-{mode}"
                res = self.invoke(
                    "start", "--repo", str(self.repo), "--task-id", task,
                    "--provider", "opencode", "--role", "advisor", "--prompt", "Check",
                    extra_env={"FIXTURE_MODE": mode},
                )
                self.assertEqual(res.returncode, expected_code, res.stdout + res.stderr)
                self.assertEqual(self.manifest(task)["status"], expected_status)

        # Timeout recovers partial streamed OpenCode text.
        to_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "oc-to",
            "--provider", "opencode", "--role", "advisor", "--timeout", "0.4",
            "--prompt", "Slow", extra_env={"FIXTURE_MODE": "timeout"},
        )
        self.assertEqual(to_res.returncode, 124)
        self.assertIn("partial opencode", to_res.stdout)
        self.assertEqual(self.manifest("oc-to")["status"], "timed-out")

        # Collaborator with --worktree isolates edits and cleans up cleanly.
        wt_res = self.invoke(
            "start", "--repo", str(self.repo), "--task-id", "oc-wt",
            "--provider", "opencode", "--role", "collaborator", "--worktree",
            "--lease", "allowed.txt", "--prompt", "Implement slice",
            extra_env={"FIXTURE_MODE": "edit-allowed-and-ignored"},
        )
        self.assertEqual(wt_res.returncode, 0, wt_res.stdout + wt_res.stderr)
        wt = Path(self.manifest("oc-wt")["worktree_path"])
        self.assertEqual((wt / "allowed.txt").read_text(), "updated by opencode\n")
        self.assertEqual((self.repo / "allowed.txt").read_text(), "initial\n")
        cleanup = self.invoke("release", "--repo", str(self.repo), "--task-id", "oc-wt", "--cleanup-worktree", "--force")
        self.assertEqual(cleanup.returncode, 0, cleanup.stderr)
        self.assertFalse(wt.exists())

    def test_council_auto_discovers_installed_providers_without_agy(self):
        # Simulates a work machine where claude, codex, and opencode are installed but agy is not.
        (self.binary / "agy").unlink()
        res = self.invoke("council", "--repo", str(self.repo), "--prompt", "Compare", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        by_provider = {entry["provider"]: entry for entry in json.loads(res.stdout)["results"]}
        self.assertEqual(by_provider["agy"]["status"], "unavailable")
        self.assertEqual(by_provider["claude"]["status"], "ok")
        self.assertEqual(by_provider["codex"]["status"], "ok")
        self.assertEqual(by_provider["opencode"]["status"], "ok")

    def test_models_discovers_defaults_aliases_and_local_catalogs(self):
        fake_home = self.root / "home"
        (fake_home / ".claude").mkdir(parents=True)
        (fake_home / ".claude/settings.json").write_text(json.dumps({
            "model": "opus",
            "modelSettings": {"claude-fable-5-2": {"effortLevel": "xhigh"}},
        }))
        (fake_home / ".codex").mkdir(parents=True)
        catalog_file = fake_home / ".codex/catalog.json"
        catalog_file.write_text(json.dumps({"models": [{"slug": "example.gpt-sol"}, {"slug": "example.gpt-terra"}]}))
        (fake_home / ".codex/config.toml").write_text(
            f'model = "example.gpt-terra"\nmodel_catalog_json = "{catalog_file}"\n\n[other]\nmodel = "ignored"\n'
        )
        (fake_home / ".config/opencode").mkdir(parents=True)
        (fake_home / ".config/opencode/opencode.jsonc").write_text('{\n  "model": "example-gemini/model-neon"\n}\n')
        (self.binary / "agy").unlink()

        res = self.invoke("models", "--json", extra_env={"HOME": str(fake_home)})
        self.assertEqual(res.returncode, 0, res.stderr)
        by_provider = {p["provider"]: p for p in json.loads(res.stdout)["providers"]}
        self.assertFalse(by_provider["agy"]["installed"])
        self.assertEqual(by_provider["claude"]["default"], "opus")
        self.assertEqual(by_provider["claude"]["aliases"], ["fable", "opus", "sonnet"])
        self.assertIn("claude-fable-5-2", by_provider["claude"]["models"])
        self.assertEqual(by_provider["codex"]["default"], "example.gpt-terra")
        self.assertEqual(by_provider["codex"]["models"], ["example.gpt-sol", "example.gpt-terra"])
        self.assertEqual(by_provider["opencode"]["default"], "example-gemini/model-neon")
        self.assertEqual(by_provider["opencode"]["models"], ["example-gemini/model-neon", "example-openai/model-terra"])

        single = self.invoke("models", "--provider", "claude", extra_env={"HOME": str(fake_home)})
        self.assertEqual(single.returncode, 0, single.stderr)
        self.assertIn("claude (installed)", single.stdout)
        self.assertIn("aliases: fable, opus, sonnet", single.stdout)

    def test_recursion_marker_blocks_all_state_changing_commands(self):
        for cmd in (
            ["start", "--repo", str(self.repo), "--task-id", "rec", "--provider", "agy", "--prompt", "Hi"],
            ["resume", "--repo", str(self.repo), "--task-id", "rec", "--prompt", "Hi"],
            ["release", "--repo", str(self.repo), "--task-id", "rec", "--cleanup-worktree", "--force"],
            ["acknowledge", "--repo", str(self.repo), "--task-id", "rec", "--accept-current-state"],
            ["council", "--repo", str(self.repo), "--prompt", "Hi"],
        ):
            with self.subTest(cmd=cmd[0]):
                res = self.invoke(*cmd, extra_env={"WORKBENCH_BRIDGE_ACTIVE": "1"})
                self.assertEqual(res.returncode, 2)
                self.assertIn("recursive collaboration is not allowed", res.stderr)


if __name__ == "__main__":
    unittest.main()
