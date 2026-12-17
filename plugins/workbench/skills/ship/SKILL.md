---
name: ship
description: Package, verify, and land changes cleanly with stacked PRs, problem-first descriptions, a concise reviewer map, CI watching, and an explicit merge gate. Use when preparing, watching, or merging authorized pull requests.
---

# Ship

Land work in small, reviewable, high-trust pull requests without stalling on ceremony.

## Structure and Stacking
- **Never work on the user's main checkout** for multi-file changes or plugin repos; use a separate worktree and feature branch.
- **Stack multi-step work** so each PR shows one focused change and CI runs per slice:
  - On `github.com` where `gh stack` is available, use native stacked PRs (`gh stack`). Ask once before running `gh stack sync` if it force-pushes shared branches.
  - On GitHub Enterprise Server (or anywhere `gh stack` is not supported), stack with plain Git branches (`gh pr create --base <parent-branch>`), then retarget and rebase each child PR onto the default branch after its parent lands — or land focused sequential PRs.
- **Separate generated data** (migration snapshots, fixtures, screenshots, lockfile refreshes) into dedicated commits and label them clearly in the PR body so large diffs never look opaque.
- **No model names in commit messages or PR descriptions.** Describe the engineering change, not which model wrote it.
- **Preserve contributor credit** when continuing or taking over existing work: keep verified Git authorship and human co-author trailers (never guess emails) and link the original PR when superseding one.

## Opening or Updating a PR
1. Check whether a PR already exists for the branch (`gh pr view`) and review the full diff against the latest base branch before filing.
2. Scan the title, description, quotes, and attachments for secrets or private details.
3. If the repository has its own PR description skill or template, follow it. Otherwise use this structure:
   - **Problem first (2–3 plain sentences):** Lead with the user's problem and the outcome, not an implementation inventory of helper functions renamed or deleted.
   - **Reviewer map:** Risky or load-bearing files first, paired with the exact test or live check that pins each one.
   - **Verification:** Commands run and observed results (distinguish unit tests, integration tests, and real user-journey checks; if no permanent test cleared the repo's bar, note `Tests kept: none` and cite the direct proof).
   - **Security / infra delta** *(only if touched)*: new dependencies, permissions, env vars, CI/deploy files, or secret-scan note.
4. Open a real PR (not a draft) once ready for CI unless the user asked for a draft. If `gh pr create` hits GitHub GraphQL rate limits, fall back to REST (`gh api repos/<owner>/<repo>/pulls -f title=... -f head=... -f base=... -F body=@<file>`).

## Watching CI and Handling Feedback
- **Never write hand-rolled `sleep` polling loops.** Watch CI with `gh pr checks --watch --fail-fast`, or wait on review/state events with `gh event listen --resource <PR_URL>`.
- Act only on checks and comments newer than the latest push. Verify every human or bot finding against the actual code before editing; separate real failures from CI flakes.
- After review fixes, check `git diff --shortstat <base>`. If review churn starts growing the PR meaningfully, stop and check with the user.
- If posting a GitHub comment on the user's behalf, keep it direct (lead with the conclusion and concrete evidence) and disclose that it is agent-authored without adding model names.

## Merge Gate and Discipline
- **Respect merge authority:** Ask before merging to `main` unless the user explicitly authorized merging this PR or workstream.
- **Merge gate (all true on the latest commit before merging):**
  - Direct proof covers every change in the diff.
  - Required checks are green (for routine, well-verified PRs with green CI + your own verification, do not stall waiting on slow advisory review bots).
  - No human review still requests changes.
  - Branch is up to date with its base and mergeable (`git fetch` and check — if `BEHIND`, `DIRTY`, or new base commits touch the PR's files, rebase and re-verify first).
- **Risky or core PRs** (auth, money, schemas, deploys, cross-language contracts): run an independent cross-family `bridge` review using its severity-gated brief before pushing, then fix real issues with proof-of-bite checks.
- Preserve the repo's merge convention (merge commits vs. squash). Never use `--admin` or bypass branch protection or no-push-to-main hooks.
