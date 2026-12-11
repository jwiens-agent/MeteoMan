import { useEffect, useMemo, useRef, useState } from "react";
import { api, type ConfigOut } from "../../api/client";
import AttributionFooter from "../../components/AttributionFooter";
import CompletenessBar from "../../components/CompletenessBar";
import MapView from "../../components/MapView";
import {
  locationApi,
  type LocationApi,
  type NearbyOut,
  type StationOut,
} from "./api";
import { parseLatLon, REANALYSIS_WARNING } from "./validate";

/** What this step hands to later steps (product, run). */
export type LocationSelection =
  | { mode: "station"; station: StationOut }
  | { mode: "reanalysis"; lat: number; lon: number }
  | null;

interface Props {
  /** Station calls; tests pass a mock. */
  stations?: LocationApi;
  /** The config call; tests pass a mock. */
  loadConfig?: () => Promise<ConfigOut>;
  debounceMs?: number;
  onChange?: (selection: LocationSelection) => void;
}

type Point = { lat: number; lon: number };

/** T32: shown for a station outside the US, where licensing decides which values may be used. */
export const LICENCE_NOTICE =
  "Data licensing: this station is outside the US. If any observation in the period you request comes from a source that is not open-access or CC BY, the whole run is switched to reanalysis mode (ERA5 and NASA POWER) and the report says why. Otherwise the station values are used and the CC BY providers are named in the report.";

/** v1 (owner, 2026-12-10): no non-US GHCNh data; a non-US station always runs on reanalysis. */
export const REANALYSIS_ONLY_NOTICE =
  "Data licensing: this station is outside the US. This version uses no observations from stations outside the US, so a run for this station is made in reanalysis mode (ERA5 and NASA POWER) at the station's coordinates, and the report says why.";

function porText(s: StationOut): string {
  if (s.por_start == null && s.por_end == null) return "period unknown";
  return `${s.por_start ?? "?"}–${s.por_end ?? "?"}`;
}

/** Map clicks give long floats; 4 decimals is about 11 m. */
const round4 = (x: number): number => Math.round(x * 1e4) / 1e4;

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export default function LocationStep({
  stations = locationApi,
  loadConfig = api.config,
  debounceMs = 300,
  onChange,
}: Props) {
  const [config, setConfig] = useState<ConfigOut | null>(null);
  const providers = config?.cc_by_providers ?? [];
  const [configError, setConfigError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<StationOut[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [latText, setLatText] = useState("");
  const [lonText, setLonText] = useState("");
  const [entryError, setEntryError] = useState<string | null>(null);
  const [point, setPoint] = useState<Point | null>(null);
  const [nearby, setNearby] = useState<NearbyOut[]>([]);
  const [nearbyError, setNearbyError] = useState<string | null>(null);
  const [selection, setSelection] = useState<LocationSelection>(null);
  const nearbySeq = useRef(0);

  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  });
  const loadConfigRef = useRef(loadConfig);
  useEffect(() => {
    loadConfigRef.current = loadConfig;
  });

  useEffect(() => {
    let live = true;
    loadConfigRef
      .current()
      .then((c) => live && setConfig(c))
      .catch((e: unknown) => live && setConfigError(message(e)));
    return () => {
      live = false;
    };
  }, []);

  // Debounced search.
  useEffect(() => {
    const q = query.trim();
    if (!q) return;
    let live = true;
    const t = setTimeout(() => {
      stations
        .searchStations(q)
        .then((r) => {
          if (!live) return;
          setResults(r);
          setSearchError(null);
        })
        .catch((e: unknown) => {
          if (!live) return;
          setResults([]);
          setSearchError(message(e));
        });
    }, debounceMs);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [query, stations, debounceMs]);

  function choose(sel: LocationSelection) {
    setSelection(sel);
    onChangeRef.current?.(sel);
  }

  function loadNearby(p: Point) {
    const seq = ++nearbySeq.current;
    setNearbyError(null);
    stations
      .nearbyStations(p.lat, p.lon)
      .then((r) => {
        if (seq === nearbySeq.current) setNearby(r);
      })
      .catch((e: unknown) => {
        if (seq !== nearbySeq.current) return;
        setNearby([]);
        setNearbyError(message(e));
      });
  }

  function pickPoint(p: Point) {
    setPoint(p);
    setLatText(String(p.lat));
    setLonText(String(p.lon));
    setEntryError(null);
    choose(null);
    loadNearby(p);
  }

  function pickStation(s: StationOut) {
    const p = { lat: s.lat, lon: s.lon };
    setPoint(p);
    setLatText(String(p.lat));
    setLonText(String(p.lon));
    setEntryError(null);
    choose({ mode: "station", station: s });
    loadNearby(p);
  }

  function submitEntry(e: React.FormEvent) {
    e.preventDefault();
    const r = parseLatLon(latText, lonText);
    if (!r.ok) {
      setEntryError(r.error);
      return;
    }
    pickPoint({ lat: r.lat, lon: r.lon });
  }

  function useReanalysis() {
    if (point) choose({ mode: "reanalysis", lat: point.lat, lon: point.lon });
  }

  const markers = useMemo(
    () =>
      nearby.map((n) => ({
        id: n.station.id,
        lat: n.station.lat,
        lon: n.station.lon,
        label: n.station.name,
      })),
    [nearby],
  );

  function markerClick(id: string) {
    const hit = nearby.find((n) => n.station.id === id);
    if (hit) pickStation(hit.station);
  }

  return (
    <section aria-label="Location">
      <div>
        <label>
          Search stations (name, ID, country){" "}
          <input
            type="search"
            value={query}
            maxLength={100}
            onChange={(e) => {
              setQuery(e.target.value);
              if (!e.target.value.trim()) {
                setResults([]);
                setSearchError(null);
              }
            }}
          />
        </label>
        {searchError && <p role="alert">Search failed: {searchError}</p>}
        {results.length > 0 && (
          <ul aria-label="Search results">
            {results.map((s) => (
              <li key={s.id}>
                <button type="button" onClick={() => pickStation(s)}>
                  {s.name} ({s.id}, {s.country})
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <form onSubmit={submitEntry} aria-label="Latitude and longitude">
        <label>
          Latitude{" "}
          <input value={latText} onChange={(e) => setLatText(e.target.value)} />
        </label>{" "}
        <label>
          Longitude{" "}
          <input value={lonText} onChange={(e) => setLonText(e.target.value)} />
        </label>{" "}
        <button type="submit">Find nearby stations</button>
        {entryError && <p role="alert">{entryError}</p>}
      </form>

      {configError && (
        <p role="alert">Could not load the configuration: {configError}</p>
      )}
      {config && (
        <MapView
          tileUrl={config.tile_url}
          attribution={config.tile_attribution}
          point={point}
          markers={markers}
          onMapClick={(lat, lon) =>
            pickPoint({ lat: round4(lat), lon: round4(lon) })
          }
          onMarkerClick={markerClick}
        />
      )}

      {point && (
        <p>
          Point: {point.lat}, {point.lon}{" "}
          <button type="button" onClick={useReanalysis}>
            Use reanalysis at this point
          </button>
        </p>
      )}
      {selection?.mode === "reanalysis" && (
        <p role="status">{REANALYSIS_WARNING}</p>
      )}
      {selection?.mode === "station" && (
        <p role="status">
          Selected station: {selection.station.name} ({selection.station.id})
        </p>
      )}
      {selection?.mode === "station" &&
        selection.station.licence_hint === "reanalysis_only" && (
          <p role="note" aria-label="Data licensing notice">
            {REANALYSIS_ONLY_NOTICE}
          </p>
        )}
      {selection?.mode === "station" &&
        selection.station.licence_hint === "may_use_reanalysis" && (
          <p role="note" aria-label="Data licensing notice">
            {LICENCE_NOTICE}
            {providers.length > 0 && (
              <>
                {" "}
                CC BY providers: {providers.map((p) => `${p.name} (${p.code})`).join("; ")}.
              </>
            )}
          </p>
        )}

      {point && (
        <div>
          <h3>Nearby stations</h3>
          {nearbyError && (
            <p role="alert">Could not load stations: {nearbyError}</p>
          )}
          {!nearbyError && nearby.length === 0 && (
            <p>No stations found near this point.</p>
          )}
          <ul aria-label="Nearby stations">
            {nearby.map((n) => (
              <li key={n.station.id}>
                <strong>{n.station.name}</strong> ({n.station.id}),{" "}
                {n.distance_km.toFixed(1)} km, period {porText(n.station)}{" "}
                <CompletenessBar value={n.station.mean_completeness} />{" "}
                {n.station.licence_hint === "may_use_reanalysis" && (
                  <em>(may switch to reanalysis: licensing)</em>
                )}
                {n.station.licence_hint === "reanalysis_only" && (
                  <em>(runs on reanalysis: licensing)</em>
                )}{" "}
                <button type="button" onClick={() => pickStation(n.station)}>
                  Use this station
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <AttributionFooter attribution={config?.tile_attribution ?? null} />
    </section>
  );
}
