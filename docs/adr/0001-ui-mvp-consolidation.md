# ADR-0001: UI MVP Consolidation — Dashboard, Review History split, three-panel Results

**Status:** Accepted
**Date:** 2026-08-09

## Context

`Code_Review_Agent_Incremental_Implementation.md` §7 (Epic P6) shipped the dashboard SPEC §6.2 specifies: `RepositorySelector.tsx` (UI-01–03), `ReviewProgress.tsx` (UI-04), `FindingsBrowser.tsx` (UI-05/08, combined findings-browser-and-history), `ReportView.tsx` (UI-11), `RepositoryConfig.tsx`/`GlobalSettings.tsx`/`Statistics.tsx` (UI-09/10/06). A direct read of the real `frontend/src/pages/*.tsx` files confirmed this is genuinely built and matches SPEC — this ADR does not dispute any of it.

`Code_Review_Agent_UI_development_plan.md` (`Project Documents/`) proposes restructuring three parts of that dashboard: a Dashboard screen combining the PR-trigger flow with a "recent reviews" summary, a Review History screen split out of the combined findings-browser component, and a three-panel Files/Code-Diff/Findings Results view merging `FindingsBrowser`/`ReportView`. The third item requires new backend API surface (a per-file diff endpoint) that SPEC §15.4 does not currently define. Per SPEC §4.1 and `Code_Review_Agent_Implementation_Plan.md` §16, a screen-structure change plus new API surface requires an ADR before implementation, and per Plan §16 a Product Owner scope decision before it is scheduled.

The UI development plan itself left four implementation questions open (§4 of that document): whether to build a Cancel action on the Progress screen, what "re-run" means for a review's identity, how much the new diff endpoint should return, and whether review-level summary metrics (files reviewed, lines changed, overall assessment, confidence) should be added to the backend or derived client-side.

## Decision

Approved, acting in both Tech Lead and Product Owner capacity for this project. Scope, restated as concrete calls on the plan's open questions:

1. **Dashboard** (`Dashboard.tsx`, new) — merges `RepositorySelector`'s selection/trigger flow with a "Recent Reviews" list backed by the existing `GET /api/v1/reviews` (no new endpoint). Supersedes `HomePage` in `App.tsx`.
2. **Review History** (`ReviewHistory.tsx`, new) — split out of the combined findings-browser-as-history component, backed by the same existing `GET /api/v1/reviews`, extended with `repository` and `started_at` on `ReviewSummary` (additive DTO fields, not a breaking change).
3. **Review Results** (`ReviewResults.tsx`, new) — three-panel Files/Code-Diff/Findings layout, superseding the disjoint `FindingsBrowser`+`ReportView` pairing for the interactive review view. `ReportView`/`FindingsBrowser` are not deleted — `ReportView` remains reachable as the "full report" export view already linked from `App.tsx`; `FindingsBrowser`'s filter/accept-reject logic is absorbed into the new Findings panel, not rewritten.
4. **New endpoint — diff scope:** `GET /api/v1/reviews/{review_id}/files/{file_path}/diff`, returning the **unified diff of changed hunks only** (matching the Diff Analyzer's existing review scope, SPEC §17 — "only changed hunks + surrounding context are reviewed unless an engine explicitly requests full-file context"). Full-file source is out of scope for this increment; if a finding references a line outside the returned hunks, the code panel shows what the diff provides and does not fall back to a second full-file fetch.
5. **Rerun:** `POST /api/v1/reviews/{review_id}/rerun` creates a **new** `Review` row (new `review_id`) with the same target, rather than mutating the original. Reviews remain immutable historical records, consistent with SPEC §16.6's history/audit design (SPEC FR-CORE-05) — a rerun is a new review that happens to share a target, not an edit of the old one.
6. **Cancel:** **not built in this increment.** No backend cancel endpoint exists and adding one (arq task cancellation, worker-side interruption handling) is materially more scope than a UI increment — out of scope here per the same "don't fake unimplemented actions" principle the UI development plan's own §10/§15 already apply to Dismiss. The Progress screen ships without a Cancel button; revisit as a separate backend-first increment if needed.
7. **Review-level summary metrics** (`overall_assessment`, `confidence`, `files_reviewed`, `lines_changed`): **derived client-side** from the diff endpoint (item 4) and the existing findings list, not added to the backend. `files_reviewed`/`lines_changed` are computable from the diff data already being fetched for the Code panel; `overall_assessment`/`confidence` are not derivable from existing data and are **omitted** from this increment's Results screen rather than fabricated — a future increment if wanted, not blocking this one.
8. **Dismiss** — no new endpoint; wired to the existing `POST /api/v1/findings/{id}/feedback` with `{"action": "mute"}`, per the UI development plan §2.3.

Everything else in `Code_Review_Agent_UI_development_plan.md` §2–§3 (file list, sequencing) stands as written and is the literal-content reference for implementation, playing the same role for this increment that `Code_Review_Agent_Incremental_Implementation.md` §7 played for Epic P6.

## Consequences

- `Code_Review_Agent_Implementation_Plan.md` gains a new Epic (P6b) in §8 with story-level acceptance criteria derived from items 1–8 above, and an entry in §9's schedule.
- `Code_Review_Agent_Incremental_Implementation.md` §11.1 is updated from "pending ADR" to reference this decision as the literal-content brief for the new epic.
- `Code_Review_Agent_SPEC.md` §6.2a is updated to "Accepted (ADR-0001)"; `ReviewSummary`'s two new fields and the diff/rerun endpoints are recorded there as the SPEC-level record of this decision (full §15.4 endpoint-table rows to be added by whoever implements `CRA-P6b-01`, consistent with how this SPEC has always let literal content lag its architectural record by one document layer).
- `Code_Review_Agent_STD.md`/`Code_Review_Agent_STP.md` move this increment from "not yet test-designed / unscheduled" to "scheduled, test design authored alongside the code" (Plan §3's "test alongside, not after" principle), not to "already tested" — no test case exists yet.
- Existing Epic P6 screens (`RepositorySelector`, `ReviewProgress`, `RepositoryConfig`, `GlobalSettings`, `Statistics`) are **not** rewritten or re-gated by this decision; only the findings/report/history surface is restructured.
- No change to `app/agents/*`, `app/workflows/*`, or any review-logic module — this remains a UI+thin-API-layer change per the UI development plan's own core architectural principle (§ "Core Architectural Principle" in the source prompt).