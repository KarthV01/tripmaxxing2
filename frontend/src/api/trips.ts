import type { Activity, Itinerary, Preferences } from "../types";
import { request, send } from "./client";

export const checkHealth = () => request<{ ok: boolean }>("/health");
export const searchDestinations = (query: string, signal: AbortSignal) =>
  request<string[]>(`/destinations/search?q=${encodeURIComponent(query)}`, { signal });
export const listTrips = () => request<Itinerary[]>("/trips");
export const getTrip = (id: string) => request<Itinerary>(`/trips/${id}`);
export const saveTrip = (trip: Itinerary) => send<Itinerary>("/trips", "POST", trip);
export const deleteTrip = (id: string) => request<void>(`/trips/${id}`, { method: "DELETE" });
export const getPreferences = () => request<Preferences | null>("/preferences");
export const savePreferences = (preferences: Preferences) => send<Preferences>("/preferences", "PUT", preferences);
export const calculateRoute = (places: string[]) =>
  send<{ distanceMeters: number; duration: string }>("/routes", "POST", { places });

export function getAlternatives(trip: Itinerary, dayIndex: number, activityId: string) {
  return send<Omit<Activity, "startTime" | "endTime" | "travelMinFromPrevious">[]>(
    `/trips/${trip.id}/alternatives`, "POST", { dayIndex, activityId, draft: trip },
  );
}
