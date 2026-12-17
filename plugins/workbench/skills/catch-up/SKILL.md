---
name: catch-up
description: Re-enter an old thread, stale branch, or aging PR with minimal cognitive load. Checks live Git and GitHub first to decide DROP vs. CONTINUE, audits base-branch conceptual conflicts (MODERNIZE / REWORK / CLOSE), and delivers a 15-second ELI5. Use when asked to "catch up", "catch me up", or "modernize" a branch or PR.
---

# Catch Up

Get back into flow on stale work in 15 seconds, or clear it out cleanly if it is no longer needed. Modernize the idea, not just the branch: a clean rebase does not prove an implementation still fits.

## Guardrails
- Read the existing Outcome Note (`~/.local/state/workbench/<repo>-<slug>.md`) and recover past rationale from `juice` when present, but always treat live Git and GitHub as ground truth. Never restore old permissions from a past transcript.
- Use a disposable worktree if the active checkout has uncommitted user edits.
- Never merge or close a teammate's PR. Ask before closing even your own open PRs or deleting branches unless the user explicitly authorized closure.
- Stop task-started processes or resources (dev servers, watchers, tunnels, temp databases) **strictly by recorded handle** (task ID, PID after checking its command line, DB/branch name) — never by port, process name, or pattern. Leave shared data and user-owned dirty files untouched and note them.

## 1. Check if the work is still needed
Fetch latest `origin` and inspect the PR, branch, reviews, and base-branch commits since divergence:
- Was our PR already merged or closed?
- Does the problem still exist on the default branch (not already fixed, removed, or obsoleted by newer architecture)?
- Is a teammate already further along (merged fix or further-along open PR)?
- Is the remaining work still worth the user's attention?

Choose **DROP** only when the evidence is clear. Choose **CONTINUE** when the work still matters or when dropping is a borderline call.

## 2A. DROP — confirm, clean up, record
1. Report the concrete evidence for dropping (link the merged/superseding PR or commits) and ask before closing open PRs or deleting remote branches unless already authorized.
2. Clean up only verified task-started handles (never by port, process name, or wildcard).
3. Update the Outcome Note's `Now` / `Next` lines if one exists (mark dropped with the reason).

## 2B. CONTINUE — audit conceptual drift, then modernize or flag rework
Before rebasing, inspect base-branch changes since divergence for **conceptual conflicts**:
- Did APIs, types, schemas, or ownership boundaries change?
- Was the touched code deleted, moved, or intentionally simplified?
- Would landing this restore old behavior or create two ways to do the same thing?

Pick a disposition **before pushing**:
- **MODERNIZE:** Goal and design still fit. Rebase onto the freshly fetched base (in a disposable worktree if the active checkout is dirty), resolve conflicts to preserve newer invariants, inspect `git range-diff` and the final diff, run focused checks for the touched area, and push with `--force-with-lease` against the recorded pre-rebase head SHA (if a PR/remote branch exists and updating it was requested or clearly part of catching up; otherwise leave local and note it).
- **REWORK:** The goal still holds, but a mechanical rebase preserves the wrong design. Stop before pushing and outline the smallest credible rewrite.
- **CLOSE:** Base-branch changes superseded the work after all. Cite concrete evidence, stop without rebasing, and recommend closing.

Update the Outcome Note (`Now`, `Proof`, `Next`) if one exists.

## 3. 15-second ELI5 report
Lead with the disposition (`DROP`, `MODERNIZE`, `REWORK`, or `CLOSE`) and keep the summary scannable (no commit logs or diff play-by-play):

- **What this is:** One sentence on the problem and why it still matters (or why it doesn't).
- **Where it's at:** PR/issue link, what is built, rebase/drift status, and live CI/review state.
- **What's left:** 1–3 bullets on actual blockers or remaining work.
- **Next step:** One concrete action or single decision, recommendation first.
