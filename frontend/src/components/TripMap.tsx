import { useEffect, useRef, useState } from "react";
import { circleMarker, latLngBounds, map, polyline, tileLayer } from "leaflet";
import "leaflet/dist/leaflet.css";
import { locatePlace } from "../api/trips";
import type { Itinerary, Point } from "../types";

type MapStop = { label: string; point?: Point | null };

export default function TripMap({ trip }: { trip: Itinerary }) {
  const container = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState("");
  const visits = trip.days.flatMap((day) => day.activities);
  const markers: MapStop[] = [
    { label: trip.destination, point: trip.location },
    ...visits.filter((activity) => activity.location).map((activity) => ({ label: activity.name, point: activity.location })),
  ];
  const shown = new Set(markers.map(({ label }) => label));
  for (const stop of trip.stops) {
    if (!shown.has(stop)) markers.push({ label: stop });
  }
  const mapData = JSON.stringify({ markers, routes: visits.flatMap((activity) => activity.route?.length ? [activity.route] : []) });

  useEffect(() => {
    if (!container.current) return;
    const tripMap = map(container.current, { scrollWheelZoom: false }).setView([20, 0], 2);
    tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · <a href="https://www.geoapify.com/">Geoapify</a>',
    }).addTo(tripMap);
    const controller = new AbortController();
    const data: { markers: MapStop[]; routes: Point[][] } = JSON.parse(mapData);
    const bounds = latLngBounds([]);
    for (const route of data.routes) {
      polyline(route, { color: "#2e723d", weight: 4, opacity: 0.75 }).addTo(tripMap);
      route.forEach((point) => bounds.extend(point));
    }
    const missing: string[] = [];
    const addMarker = (label: string, point: Point | null) => {
      if (!point) {
        missing.push(label);
        return;
      }
      const popup = document.createElement("span");
      popup.textContent = label;
      circleMarker(point, { radius: 7, fillOpacity: 0.88 }).addTo(tripMap).bindPopup(popup);
      bounds.extend(point);
    };
    data.markers.forEach(({ label, point }) => { if (point) addMarker(label, point); });
    const unresolved = data.markers.filter(({ point }) => !point);
    if (bounds.isValid()) tripMap.fitBounds(bounds, { padding: [28, 28], maxZoom: 14 });
    setStatus(unresolved.length ? "Locating trip stops…" : "");
    void Promise.all(unresolved.map(async ({ label }) => {
      const point = await locatePlace(label, controller.signal).catch(() => null);
      if (!controller.signal.aborted) addMarker(label, point);
    })).then(() => {
      if (controller.signal.aborted) return;
      if (bounds.isValid()) tripMap.fitBounds(bounds, { padding: [28, 28], maxZoom: 14 });
      setStatus(missing.length ? `Map locations unavailable for ${missing.join(", ")}.` : "");
    });
    return () => {
      controller.abort();
      tripMap.remove();
    };
  }, [mapData]);

  return (
    <section className="trip-map">
      <h2>Map</h2>
      <div ref={container} className="trip-map-canvas" role="region" aria-label="Trip map" />
      {status && <p className="note" role="status">{status}</p>}
    </section>
  );
}
