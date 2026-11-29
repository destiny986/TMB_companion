# Special Card Actions Implementation Plan

**Goal:** Implement the approved design in
`docs/superpowers/specs/2026-11-27-special-card-actions-design.md`.

**Architecture:** Extend Engine.update_specials with placement while keeping
the existing API envelope, save schema and revision/deduplication machinery.
Render the special-card dialog from confirmed snapshots on each update.

**Tech stack:** Python/FastAPI/SQLite; vanilla JS/CSS/SVG; pytest/Playwright.

## Task 1: Engine and API

- [x] Update tests for no-shuffle removal, top insertion, returned-card removal,
  re-addition, invalid placement, current-card exclusion and empty decks; see RED.
- [x] Implement placement defaulting to shuffle, top list prepend, and removal
  without shuffling. Update shared availability/removability rules.
- [x] Verify engine and API, including persistence, two-client sync, revisions,
  duplicate requests and legacy calls.

## Task 2: Dialog and synchronization

- [x] Replace checkbox browser scenarios with immediate icon actions; see RED.
- [x] Add shuffle/top/remove SVG buttons, legend, reasons and 44px targets.
- [x] Refresh from snapshots; preserve scroll and keyboard focus; capture revision
  per click; block pending dismissal and actions; retain dialog on conflicts.
- [x] Verify mobile/desktop, two clients, failures, conflicts, reconnect, pending
  controls, keyboard use and current/returned/played card states.

## Task 3: Documentation and verification

- [x] Update README and preserve the approved design and plan.
- [x] Run `venv/Scripts/python.exe -m pytest -m "not browser"` and
  `venv/Scripts/python.exe -m pytest -m browser`; inspect screenshots.
- [x] Review final changes and resolve material findings before delivery.

Defaults: re-added cards retain their seen/history entries; later explicit
shuffles include cards previously put on top. No pinned-card state or DB migration.
