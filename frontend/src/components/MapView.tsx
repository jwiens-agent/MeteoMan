import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

export interface MapMarker {
  id: string;
  lat: number;
  lon: number;
  label: string;
}

interface Props {
  tileUrl: string;
  attribution: string;
  /** The picked point (shown as a marker and centred on). */
  point: { lat: number; lon: number } | null;
  markers: MapMarker[];
  onMapClick: (lat: number, lon: number) => void;
  onMarkerClick: (id: string) => void;
}

/** A Leaflet map, used directly (no react-leaflet). Tiles come from the props. */
export default function MapView({
  tileUrl,
  attribution,
  point,
  markers,
  onMapClick,
  onMarkerClick,
}: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const handlers = useRef({ onMapClick, onMarkerClick });
  useEffect(() => {
    handlers.current = { onMapClick, onMarkerClick };
  });

  useEffect(() => {
    if (!el.current) return;
    // The attribution is shown in the page footer, so Leaflet's own control is off.
    const m = L.map(el.current, { attributionControl: false }).setView(
      [30, 0],
      2,
    );
    L.tileLayer(tileUrl, { attribution, maxZoom: 19 }).addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => {
      // Panning across the antimeridian gives lng outside [-180, 180]; wrap it back.
      const ll = e.latlng.wrap();
      handlers.current.onMapClick(ll.lat, ll.lng);
    });
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => {
      m.remove();
      map.current = null;
      layer.current = null;
    };
  }, [tileUrl, attribution]);

  useEffect(() => {
    const g = layer.current;
    const m = map.current;
    if (!g || !m) return;
    g.clearLayers();
    for (const s of markers) {
      // Paths bubble clicks to the map by default; a station click must not set a point.
      L.circleMarker([s.lat, s.lon], { radius: 6, bubblingMouseEvents: false })
        .bindTooltip(s.label)
        .on("click", () => handlers.current.onMarkerClick(s.id))
        .addTo(g);
    }
    if (point) {
      // A circleMarker needs no icon image files, which 404 under the Vite build.
      L.circleMarker([point.lat, point.lon], {
        radius: 9,
        color: "#b91c1c",
        fillColor: "#ef4444",
        fillOpacity: 0.9,
        weight: 3,
        bubblingMouseEvents: false,
      })
        .bindTooltip("Selected point")
        .addTo(g);
      m.setView([point.lat, point.lon], Math.max(m.getZoom(), 6));
    }
  }, [markers, point, tileUrl, attribution]);

  return (
    <div ref={el} className="map" style={{ height: 360 }} aria-label="Map" />
  );
}
