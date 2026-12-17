# Severity-Gated Reviewer Brief

Use this template when invoking `bridge` with `--role reviewer` (or a review-focused `council`) so reviewers surface real bugs instead of padding the diff with nits or low-value tests.

## Round 1 brief

```text
Review only. Do not edit, commit, push, comment on PRs, or launch subagents.
Repo: <absolute path>
Base: <sha> (inspect with `git diff <base> [-- <paths>]` plus untracked files in `git status --short`)
Intent: <1–2 sentences on the user-visible outcome>
Out of scope: <what is frozen or intentionally untouched>
Checks: <commands run and results; note missing or pre-failing checks>

Read surrounding code. Find real bugs, broken callers, security/data-loss risks, or mismatches with intent.
Skip style nits unless they hide a bug. Favor the smallest change.
Flag unneeded code, defensive guards, or low-value tests (say whether to delete, trim, or fold).
Do not ask for tests on rare edge cases, UI polish, or nits. Only ask for a test if you name the realistic regression and why existing checks miss it.

Severity:
- blocker: intent is broken, or data/security/correctness is compromised
- should: real bug callers will hit
- nit: everything else (rare edge cases, alternative paths, style, or bare "add a test" asks are nits no matter how labeled)

Reply format:
VERDICT: APPROVE or CHANGES
S1 [blocker|should|nit] <file>:<line> <issue>. Fix: <smallest concrete suggestion>
```

## Handling findings (parent agent)

Verify every finding and its severity against the actual code before editing:
- **Agree (`blocker` / `should`):** Make the smallest fix (prefer deleting or narrowing code over adding helpers or options) and prove it bites. Keep a permanent test only if it clears the repo's testing bar.
- **Disagree:** Reject with concrete evidence (`file:line`, test output, or runtime proof).
- **Nit or out of scope:** Decline in one line and note as a follow-up if worth keeping.

After applying fixes, run `git diff --shortstat <base>` and compare against the pre-review diff. If review changes caused the PR to grow meaningfully, stop and check with the user before doing more.

## Follow-up round (only if needed)

Run a follow-up review only if a `blocker` or `should` remains open or behavior code changed. Send:
1. The original intent and base SHA.
2. What you fixed or disputed (with evidence) and the diff since the previous round.
3. Instruction to check **only** open findings and changed code, marking each prior ID `resolved` or `still open: <reason>`.
