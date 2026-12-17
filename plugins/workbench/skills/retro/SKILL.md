---
name: retro
description: Run a Juice-powered engineering retrospective to audit shipping velocity vs. ops drift, flag runaway sessions or recurring friction, shed obsolete harness scaffolds, and pick high-value past failures to re-test on newer models.
---

# Retro

Use your real coding-agent history in **Juice** plus Git history to keep your tooling light, accurate, and aligned with shipping. Start with error analysis, not infrastructure.

## Gather Evidence (Read-Only)
Pick a concrete start date `SINCE_DATE` (default: 14 days ago, `YYYY-MM-DD`) and run a bounded pass over that same window:
1. `juice status --json` — check freshness, 30-day token burn, `overallToolErrorRate`, and `topTools` error counts.
2. `juice session list --all --subagents exclude --since 14d --limit 100 --json` — scan active repos, session lengths, and provider/model mix.
3. For any repeating error signature or tool failure you spot, run a targeted search with a literal query term, e.g. `juice search "<error-term>" --errors --all --since 14d --limit 30 --json`.
4. For each active repo in that window, inspect `git log --since="$SINCE_DATE" --oneline` and merged PRs in the exact same window: `gh pr list --state merged --search "merged:>=$SINCE_DATE" --limit 50`.

## Analyze Four Things
1. **Shipping Ratio (Anti-Sandbagging Check):** Separate merged PRs and high-token sessions into *user-facing product progress* vs. *inward ops/meta/plumbing*. Call out honestly if ops or polish work quietly crowded out user value.
2. **Outliers & Avoidable Rescues:** Flag sessions over ~600 messages or repeated user interventions (re-explaining the goal, asking "what is left?", rescuing drift or stalls). Read the exact turning-point messages with `juice session transcript` rather than guessing.
3. **Scaffold Shedding (Outgrow the Harness):** Check active `AGENTS.md`, `CLAUDE.md`, and plugin skills for rules that were written to compensate for older models or temporary machine bugs. Separate:
   - **Permanent invariants** (money, security, prod data, brand, human merge ownership) → keep.
   - **Temporary scaffolds** (model workarounds, outdated model names, redundant step gates) → propose exact deletions.
4. **Re-Test Candidates (Model Leap Leverage):** Name 1–2 high-value ideas or failures previously tabled because older models struggled (e.g., complex geometry, multi-room alignment, UI craft) that are worth re-testing directly on today's stronger models.

## Output
Deliver a one-page plain-language report with:
- **Headline verdict** (2 sentences: where momentum actually went).
- **Evidence table** (shipping vs. ops split, top 3 friction patterns with Juice session IDs).
- **Deletions to make** (concrete rules/scaffolds to cut).
- **One high-leverage experiment** to try next.

Do not edit files during a retro unless the user asks you to apply specific cleanups.
