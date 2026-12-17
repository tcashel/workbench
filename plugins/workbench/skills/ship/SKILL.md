---
name: ship
description: Package and land changes cleanly with GitHub stacked PRs, isolated generated commits, a concise reviewer map, and fast verification. Use when preparing PRs or merging authorized work.
---

# Ship

Land work in small, reviewable, high-trust pull requests without stalling on ceremony.

## Structure
- **Never work on the user's main checkout** for multi-file changes or plugin repos; use a separate worktree and feature branch.
- **Stack multi-step work** with GitHub's native stacked PRs (`gh stack`) so each PR shows one focused change, CI runs per slice, and the whole stack can merge together in one deploy. Ask once before running `gh stack sync` if it force-pushes shared branches.
- **Separate generated data** (migration snapshots, fixtures, screenshots, lockfile refreshes) into dedicated commits and label them clearly in the PR body so large diffs never look opaque.
- **No model names in commit messages or PR descriptions.** Describe the engineering change, not which model wrote it.

## PR Body (Reviewer Map)
Keep the PR description scannable and self-contained:
1. **What the user can try / what changed** (2–3 plain sentences).
2. **Reviewer map:** Risky or load-bearing files first, and the exact test or live check that pins each one.
3. **Verification:** Commands run and observed results (distinguish unit tests, integration tests, and real user-journey checks).
4. **Security / infra delta** (only if touched): new dependencies, permissions, env vars, CI/deploy files, or secret-scan note.

## Review and Merge Discipline
- **Respect merge authority:** Ask before merging to `main` unless the user has explicitly authorized merging this PR or workstream.
- **Routine, well-verified PRs** (docs, scripts, targeted fixes with green tests): once merge is authorized, merge on green CI plus your own verification without waiting on slow automated PR review bots.
- **Risky or core PRs** (auth, money, schemas, deploys, cross-language contracts): run an independent cross-family `bridge` review before pushing (and a security-specialist review for auth/crypto/egress), then fix with proof-of-bite tests.
- Check the repo's merge convention (merge commits vs. squash) and preserve it. Never bypass branch protection or no-push-to-main hooks.
