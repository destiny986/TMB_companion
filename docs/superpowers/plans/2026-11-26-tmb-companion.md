# TMB Companion Implementation Plan

Execution: superpowers:executing-plans, inline implementation and one final review.
Spec: ../specs/2026-11-26-tmb-companion-design.md

## Tasks

1. Catalog and pure engine: test the real 97-card data, seven tyrants,
   generation, day routing, replacement, return, specials and exhaustion.
2. SQLite service and FastAPI: persist exact state atomically, validate and
   deduplicate commands, protect revisions and publish full public snapshots.
3. Responsive two-page browser UI: counters, local flip/audio, confirmations,
   history, special-card selection, new-game/reset and offline/reconnect.
4. Local launcher and connection modal: discover IPv4 adapters, generate
   local QR links with Segno, launch Uvicorn and print LAN URLs.
5. Real browser tests, documentation, final independent review and fixes.

## Interfaces

Catalog.load(Path) -> Catalog; Engine(Catalog, RNG).new(tyrant_id) -> dict;
Engine.apply(state, kind, payload) -> new dict, DomainError on refusal.
Store/Service: command(action_id, expected_revision, game_id, kind, payload)
atomically returns public {revision, game}; conflicting commands return409.
GET /api/state, POST /api/game, POST /api/actions, WS /ws,
catalog media URLs and GET /api/connection (+ local QR endpoint).

## Review Focus

Unicode media paths; same-card reissue resetting local presentation;
simultaneous and replayed commands; process restart preserving next draw;
multiple adapters and localhost-independent QR URLs.

## Acceptance

All unit/API tests pass. Two browser contexts share state, keep flip/audio
local, reconnect correctly and render at desktop/mobile sizes. QR contains
the selected LAN address and actual port. Mobile-camera scan is manual QA.
