# T28 owner guide — Front end: location and stations

## What changed
Steps 1–2 of the web tool now work. You can search stations, click a map or type lat/lon, see nearby stations with their period of record and a data-completeness bar, pick a station, or choose reanalysis at the point (which shows the "smooths local extremes" warning). Map tiles and the attribution footer come from `/api/config`. No new npm dependencies; Leaflet is used directly.

## Try it
Option A (built app served by the API):
```
cd frontend && npm ci && npm run build && cd ..
METEOMAN_FAKE_SOURCES=1 uv run python -m meteoman serve
```
Open http://127.0.0.1:8000/.
Option B (hot reload): run the serve command above in one terminal, then `cd frontend && npm run dev` and open the URL it prints.

## Manual checks
1. Type "chi" in the search box. After a short pause results appear. Expect names with ID and country.
2. Click a result. Expect lat/lon filled, a "Selected station" line and a nearby list with period (e.g. 1973–2025) and a bar.
3. Click the map. Expect the lat/lon fields to change and the nearby list to reload; circles mark stations.
4. Enter latitude 95 and press Find nearby stations. Expect "Latitude must be between -90 and 90." Try longitude -181 and "abc" too.
5. With a point set, press "Use reanalysis at this point". Expect "Reanalysis (ERA5) smooths local extremes, which matters for design days."
6. The footer under the map shows the tile attribution text. (Map tiles need internet.)
7. Click a station circle on the map. Expect that station to become the selected station (a "Selected station" line), and the lat/lon fields and the point to move to that station's own coordinates (not to the click position). The picked-point circle is not clickable and is drawn under the stations, so a station at the picked point can be clicked too.
8. Zoom out, pan the world map far east or west (past the date line), and click. Expect the Longitude field to show a value between -180 and 180 (never 190 or -273).
9. The picked point is drawn as a red circle (no broken image). Type 101 characters into the search box; it stops at 100. Cause a search error, then empty the box: the error message disappears.

## Files worth reading, in order
1. `frontend/src/features/location/LocationStep.tsx` — the step: search, entry, nearby list, reanalysis.
2. `frontend/src/features/location/api.ts` — station calls and types derived from the generated OpenAPI.
3. `frontend/src/features/location/validate.ts` — lat/lon rules and the F3 warning text.
4. `frontend/src/components/MapView.tsx` — Leaflet wrapper.
5. `frontend/src/components/CompletenessBar.tsx`, `AttributionFooter.tsx` — small pieces.
6. `frontend/src/App.tsx` — minimal mount for the Location and Stations steps.
7. `frontend/src/features/location/LocationStep.test.tsx` — tests.

## Known limits
- Station calls are in `features/location/api.ts` because `api/client.ts` is outside this card's files.
- The selection is exposed via `onChange`, but the app shell does not store it yet (T29 will).
- Nearby search uses a fixed 200 km radius and 20 results; search uses limit 20.
- No styling beyond Leaflet's own CSS. Real map tiles were not exercised in a browser (jsdom tests only).
