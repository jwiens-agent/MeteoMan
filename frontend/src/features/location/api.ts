import { request } from "../../api/client";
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

export const locationApi: LocationApi = {
  searchStations: (q, limit = 20) =>
    request<StationOut[]>(`/api/stations?q=${encodeURIComponent(q)}&limit=${limit}`),
  nearbyStations: (lat, lon, radiusKm = 200, limit = 20) =>
    request<NearbyOut[]>(
      `/api/stations/nearby?lat=${lat}&lon=${lon}&radius_km=${radiusKm}&limit=${limit}`,
    ),
};
