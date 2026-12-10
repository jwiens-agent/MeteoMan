import { ApiError } from "../../api/client";
import type { operations } from "../../api/types";

/** Types derived from the generated OpenAPI `operations`. */
export type StationOut =
  operations["stations_api_stations_get"]["responses"]["200"]["content"]["application/json"][number];
export type NearbyOut =
  operations["stations_nearby_api_stations_nearby_get"]["responses"]["200"]["content"]["application/json"][number];

/** The station calls the location step needs. Tests pass a mock of this. */
export interface LocationApi {
  searchStations: (q: string, limit?: number) => Promise<StationOut[]>;
  nearbyStations: (
    lat: number,
    lon: number,
    radiusKm?: number,
    limit?: number,
  ) => Promise<NearbyOut[]>;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path);
  const text = await res.text();
  let body: unknown = undefined;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!res.ok) {
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? (body as { detail: unknown }).detail
        : body;
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

export const locationApi: LocationApi = {
  searchStations: (q, limit = 20) =>
    getJson<StationOut[]>(`/api/stations?q=${encodeURIComponent(q)}&limit=${limit}`),
  nearbyStations: (lat, lon, radiusKm = 200, limit = 20) =>
    getJson<NearbyOut[]>(
      `/api/stations/nearby?lat=${lat}&lon=${lon}&radius_km=${radiusKm}&limit=${limit}`,
    ),
};
