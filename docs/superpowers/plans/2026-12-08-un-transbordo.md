# Viajes con un transbordo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** Compare direct and one-transfer journeys in a single list and map.
**Architecture:** Index potential transfer links from historical patterns, verify candidate walks with the existing provider, and expose the combined result through an additive API.
**Tech Stack:** Python, FastAPI, TypeScript, React, Leaflet, pytest, Vitest and Playwright.
**Spec:** docs/superpowers/specs/2026-12-08-un-transbordo-design.md

## Global constraints

- Preserve the direct API, the 52 catalog patterns and their hashes.
- A transfer uses two distinct route codes, two forward bus sections of at least 25 m each and three provider walks. Respect boarding and alighting exclusions at all four stops.
- Accept at most 15 m gap at each end of each walk. Apply 300/500/800 m to each outer walk and 300 m to the middle walk.
- One request allows at most 24 direct and 12 transfer walk invocations, at most four active provider calls shared by both searches, and one 30 s deadline. Cancel and await outstanding work on timeout or caller cancellation.
- Up to three alternatives, ordered by total walk distance, transfer count, bus distance and stable identity. Keep the top alternative from each available mode before filling the third slot. Keep route/operator labels, the 2016 notice and suggested stopping status.
- Use local fixtures in CI and public references for real provider checks. Keep the API key in the backend.

## Task 1 — Transfer search

**Files:** Add rutas_duitama/transfers.py and tests/planner/test_transfers.py. Reuse geometry.py, domain.py and providers/base.py. Expose build_transfer_index(catalog) and TransferPlanner.plan(query), with immutable transfer alternatives including two directed bus sections and three walks.

- [ ] Write tests for two forward bus sections linked by a 120 m pedestrian path, a crossing with no_path, a 301 m path, gaps greater than 15 m, and a return on the same route code. Include a loop with repeated coordinates and assert the chosen occurrences are ordered on their respective patterns.
- [ ] Run the focused pytest file and confirm missing transfer functionality.
- [ ] Implement an index built once per catalog from pattern vertices and samples spaced at most 40 m apart. Query adjacent grid cells for links within 300 m, verify by geographic distance, preserve distinct occurrences and bound candidates. Flag truncation and sampling as a limited search. Rank candidate journeys by straight-line walking lower bound, bus distance and stable position keys. Keep up to four candidate journeys, taking the best from each distinct ordered route pair first. Verify all three walks using the existing provider and gap validation. Keep search cancellation and distinguish technical failures from no_path.
- [ ] Rerun tests and verify the index and walk invocations are bounded. Commit the transfer search.

## Task 2 — Combined API and contract

**Files:** Modify rutas_duitama/api/app.py and api/schemas.py. Add tests/api/test_journey_options.py. Save examples and OpenAPI in the existing contract directory and mirror them to the frontend.

**Interface:** POST /api/v1/journeys/options takes DirectRequest. Return the existing result metadata, with no_journey replacing no_direct in this endpoint. Each alternative is tagged kind=direct with a journey field containing AlternativeSchema, or kind=transfer with id, first and second fields containing directed bus sections, and legs ordered walk/bus/walk/bus/walk. Sections contain pattern_id, route_code, direction, operator, boarding, alighting and operational_validity. Use existing leg/provenance types and suggested-point fields. The transfer walk provides the first alighting endpoint and second boarding endpoint.

- [ ] Add API tests for mixed results, only transfer, direct success when transfer fails, both modes without a path, deadline and four-call concurrency with a delayed test provider. Assert the direct endpoint still uses its current shape.
- [ ] Run focused tests and confirm the endpoint is missing.
- [ ] Implement strict response models, section geometry and provenance validation and combined ranking. Manage one provider semaphore and deadline for the whole request. Preserve partial candidates on deadline and return existing sanitized 503 or 504 if a technical failure or deadline prevents any result. Preserve coverage and close-point outcomes. Keep route registration and OpenAPI explicit.
- [ ] Regenerate the OpenAPI snapshot, add examples for both modes and run backend suite. Commit the API and examples.

## Task 3 — Common list and map

**Files:** Modify frontend src/planner/types.ts, client.ts, usePlanner.ts, JourneyForm.tsx, JourneyResults.tsx, src/map/PlannerLayers.tsx and App.tsx as needed. Update e2e/planner.spec.ts and scripts/planner-network-smoke.mjs.

- [ ] Add a parser test with the shared mixed response and reject malformed transfers, wrong leg order and mismatched catalog hashes. Add a browser test that selects a two-bus result and checks five distinct tramos, route labels and the transfer markers on desktop and mobile. Verify cancel/edit clears old map layers and that the direct result is still selectable.
- [ ] Run focused tests and confirm the missing combined flow.
- [ ] Use the combined API through the existing hook and keep its abort guards. Render common cards showing bus routes, transfer count and walking distances. Draw each bus leg in its own color and each walk independently. Keep route geometry validation, map fitting, keyboard access and the historical warning.
- [ ] Run frontend tests, lint, typecheck, build and Playwright. Commit UI and mirrored contracts.

## Task 4 — Integration

- [ ] Verify one deterministic transfer through the real HTTP API and browser using injected test providers. Query a public reference pair with real services and record whether any transfer was returned and the observed latency, without claiming current operations.
- [ ] Verify existing direct journeys, contract parity, geolocation/address fallback, historical explorer and mobile layout. Review both diffs before publication.
- [ ] Leave the existing direct-planner PRs available for independent integration. Publish transfer changes as separate PRs based on the matching direct-planner branches if those remain open. If the direct work has merged, base the transfer PRs on main and verify the resulting diffs.
