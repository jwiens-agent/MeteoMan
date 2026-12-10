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
    const m = L.map(el.current, { attributionControl: false }).setView([30, 0], 2);
    L.tileLayer(tileUrl, { attribution, maxZoom: 19 }).addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => handlers.current.onMapClick(e.latlng.lat, e.latlng.lng));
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
      L.circleMarker([s.lat, s.lon], { radius: 6 })
        .bindTooltip(s.label)
        .on("click", () => handlers.current.onMarkerClick(s.id))
        .addTo(g);
    }
    if (point) {
      L.marker([point.lat, point.lon]).addTo(g);
      m.setView([point.lat, point.lon], Math.max(m.getZoom(), 6));
    }
  }, [markers, point, tileUrl, attribution]);

  return <div ref={el} className="map" style={{ height: 360 }} aria-label="Map" />;
}
