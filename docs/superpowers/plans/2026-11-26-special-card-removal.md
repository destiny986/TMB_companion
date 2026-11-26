# Special Card Removal Implementation Plan

Goal: allow removing added special cards before their first appearance.
Architecture: atomic deck edits in Engine, existing SQLite/revision/receipt
pipeline, checkbox drafts submitted together. Python/FastAPI and plain JS.
Spec: ../specs/2026-11-26-special-card-removal-design.md
Execution: superpowers:executing-plans, inline implementation, final fresh review.

## Tasks

- [x] Engine/API: test then implement update_specials with add_card_ids and
  remove_card_ids lists. Reject malformed/empty changes, duplicates, overlapping
  lists, unavailable additions and removals. Removal requires membership in
  catalog.specials, added_specials and deck, and absence from seen. Change deck
  and added_specials, shuffle deck once; preserve all other game state.
  Keep add_specials compatible. Publish added/removable alongside available.
- [x] Persistence/API tests: websocket delivery to two clients, durable removal,
  exact deck order after restart, duplicate receipt, stale revision, invalid
  request atomicity and compatibility of old saves/actions.
- [x] Browser: initial checked state, enabled removal only before appearance,
  explanatory labels, Apply sends delta against opening snapshot. Disable Apply
  when unchanged/offline/busy; close cancels draft. Preserve conflict recovery.
  Update launcher label, README and browser coverage for desktop/mobile, mixed
  edits, remove-all, cancellation, retry/error, shown locks and stale drafts.
- [x] Verification: focused tests RED then GREEN; full pytest suite; diff check
  and independent final review. Fix material findings and verify again.

## Interfaces

POST /api/actions kind=update_specials,
payload={add_card_ids: string[], remove_card_ids: string[]} (both required).
special_cards entries add added: bool and removable: bool; available retains
its addition-only meaning. No SQLite migration. Existing add_specials unchanged.

## Review focus

Empty deck after removing last special; returned shown cards; busy/offline
updates must not enable unchanged Apply; stale modal drafts; atomic mixed edits.

## Verification

Run .\\venv\\Scripts\\python.exe -m pytest -q; expect all unit, API and browser
tests to pass. Observe exactly one shuffle rather than asserting random order
must differ. Baseline before implementation: 36 passed, 6 browser deselected.

Final result: 59 tests passed, including 8 real-browser tests. Independent review
found one issue with error feedback behind the dialog; fixed with an inline
live alert and verified by a failing-then-passing browser regression.
