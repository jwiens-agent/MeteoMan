# T28 test handoff — Front end: location and stations

Branch `feat/t28-location` (worktree branch `wt/t_0a7b7c11`). Frontend only; no API, schema, package.json or CI change.

## Setup
```
cd frontend && npm ci
cd .. && uv sync --locked
```
## Code you are testing
- `frontend/src/features/location/LocationStep.tsx` — the whole step. Props (all optional): `stations` (a `LocationApi`: `searchStations(q)`, `nearbyStations(lat, lon)`), `loadConfig` (returns `ConfigOut`), `debounceMs` (default 300), `onChange(selection)`.
- `frontend/src/features/location/api.ts` — default station calls (plain `fetch`, errors as `ApiError`). `client.ts` has no station calls and is out of scope for T28, so they live here.
- `frontend/src/components/MapView.tsx` — Leaflet used directly via `import L from "leaflet"` (default import). Mock with `vi.mock("leaflet", () => ({ default: { map, tileLayer, layerGroup, circleMarker, marker } }))`. The click handler is registered with `map.on("click", cb)`; `cb` gets `{ latlng: { lat, lng } }`.
- `validate.ts` — `parseLatLon`, `REANALYSIS_WARNING`.
- Mounted in `frontend/src/App.tsx` for steps "Location" and "Stations" (one component; state is kept when switching between the two).

## Test cases (vitest, mocked API and mocked Leaflet)
| # | Input | Expected | Criterion |
|---|-------|----------|-----------|
| 1 | Type "chi" then "chic" quickly in the search box | `searchStations` called once, with "chic", after the debounce; result button shows name, ID, country | search results render |
| 2 | Click a result | `onChange({mode:"station", station})`; lat/lon fields filled; `nearbyStations(lat, lon)` called; "Selected station" status | selecting sets the location |
| 3 | Fire the mocked map click at (41.5, −87.5) | Latitude "41.5", Longitude "-87.5"; `nearbyStations(41.5, -87.5)`; list shows POR "1973–2025", a progress bar (value 90 for 0.9), distance | map click → nearby |
| 4 | Lat 95 / lon 10; lat 10 / lon −181; "abc"; empty lon; then Find nearby stations | `role=alert` with a matching message; `nearbyStations` not called | invalid entry error |
| 5 | Valid lat/lon, then "Use reanalysis at this point" | `role=status` shows "Reanalysis (ERA5) smooths local extremes, which matters for design days."; `onChange({mode:"reanalysis", lat, lon})`. Warning absent before the click | F3 warning |
| 6 | Config with `tile_url` and `tile_attribution` | `tileLayer` called with that URL; footer shows the attribution text | config-driven map/footer |
| 7 | Search or config rejects | `role=alert` shows the message | failure paths |

## Edge cases
- Boundary values lat 90 / lon −180 accepted; 90.1, `Infinity`, blank rejected.
- A map click after a station choice clears the selection (point only).
- Out-of-order nearby answers: only the latest request's result is shown.
- Without a reachable API (plain `App` tests) the step shows a config error and does not crash.

## Serve check
```
cd frontend && npm run build && cd ..
METEOMAN_FAKE_SOURCES=1 uv run python -m meteoman serve &
curl -s http://127.0.0.1:8000/ | grep -c 'id="root"'
```
Expect `1` (the built `index.html`).

## Full suite
- `cd frontend && npm run lint && npm run typecheck && npm run check:types && npm test && npm run build && npm run check:licenses` → vitest: 8 files, 57 tests pass (before tester additions).
- `uv run pytest -n auto --dist loadfile` → 2650 passed, 11 skipped. (One run hit a pytest-xdist INTERNALERROR worker crash, unrelated to this change; the rerun was clean.)

## Round 1 (architect CHANGES, PR #40)
Changes: map clicks use `e.latlng.wrap()`; station and picked-point circles use `bubblingMouseEvents: false`; the picked point is a red `circleMarker` (no icon image, so no 404 under Vite); the search input has `maxLength={100}` and `searchError` clears when the query is emptied.

New vitest cases in `LocationStep.test.tsx` (mock records circleMarker options and click handlers; its latlng has a real-style `wrap()`):
1. "wraps map clicks into [-180, 180]": click lng -273 → Longitude field `87`, `nearbyStations(10, 87)`; lng 190 → `-170`. (Item 1)
2. "draws station circles that do not bubble clicks to the map": every radius-6 circle has `bubblingMouseEvents:false`; a picked-point circle (radius 9) exists; clicking a station circle leaves `onChange` last called with `{mode:"station", station}`. (Items 2, 3)
3. "keeps the newest nearby answer when answers arrive out of order": two map clicks, answers resolved newest first then oldest; only the newest list shows. (Reviewer gap)
4. "limits the search box to 100 characters and clears a search error when emptied": `maxlength="100"`; failing search shows the alert; emptying the box removes it. (Item 4)
`location.tester.test.tsx`: only the mocked click events gained a `wrap()` method so they still match the new code.

Built-app probe (items 1-3): `cd frontend && npm run build`, then `METEOMAN_FAKE_SOURCES=1 python -m meteoman serve`, Playwright Chromium from `~/scratch/<card-id>/` with OSM tiles stubbed (do not commit Playwright): pan across the date line and click → lon in ±180; click a station circle → that station selected; the red picked-point circle renders and the network log has no 404 (no `marker-icon*.png`).

Full suite: vitest 9 files, 72 tests pass; `uv run pytest -n auto --dist loadfile` result in the PR comment.
