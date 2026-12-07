import { useEffect, useRef, useState } from "react";
import { circleMarker, latLngBounds, map, tileLayer } from "leaflet";
import "leaflet/dist/leaflet.css";
import { locatePlace } from "../api/map";

export default function TripMap({ places }: { places: string[] }) {
  const container = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState("");
  const placesKey = JSON.stringify(places);

  useEffect(() => {
    if (!container.current) return;
    const tripMap = map(container.current, { scrollWheelZoom: false }).setView([20, 0], 2);
    tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(tripMap);
    let active = true;
    setStatus("Locating trip stops…");
    const labels = [...new Set(JSON.parse(placesKey) as string[])];
    void Promise.all(labels.map(async (label) => ({ label, point: await locatePlace(label) }))).then((results) => {
      if (!active) return;
      const bounds = latLngBounds([]);
      const missing: string[] = [];
      for (const { label, point } of results) {
        if (!point) {
          missing.push(label);
          continue;
        }
        const popup = document.createElement("span");
        popup.textContent = label;
        circleMarker(point, { radius: 8, fillOpacity: 0.9 }).addTo(tripMap).bindPopup(popup);
        bounds.extend(point);
      }
      if (bounds.isValid()) tripMap.fitBounds(bounds, { padding: [32, 32], maxZoom: 12 });
      setStatus(missing.length ? `Map locations unavailable for ${missing.join(", ")}.` : "");
    });
    return () => {
      active = false;
      tripMap.remove();
    };
  }, [placesKey]);

  return (
    <section className="trip-map">
      <h2>Map</h2>
      <div ref={container} className="trip-map-canvas" role="region" aria-label="Trip map" />
      {status && <p className="note" role="status">{status}</p>}
    </section>
  );
}
