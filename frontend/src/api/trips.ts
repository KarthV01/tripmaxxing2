import type { ExtraSuggestion, Itinerary, Point, Preferences, Replacement, TripRequest } from "../types";
import { request, send } from "./client";

export const checkHealth = () => request<{ ok: boolean }>("/health");
export const searchDestinations = (query: string, signal: AbortSignal) =>
  request<string[]>(`/destinations/search?q=${encodeURIComponent(query)}`, { signal });
export const locatePlace = (query: string, signal: AbortSignal) =>
  request<Point | null>(`/destinations/locate?q=${encodeURIComponent(query)}`, { signal });
export const listTrips = () => request<Itinerary[]>("/trips");
export const getTrip = (id: string) => request<Itinerary>(`/trips/${id}`);
export const saveTrip = (trip: Itinerary) => send<Itinerary>("/trips", "POST", trip);
export const deleteTrip = (id: string) => request<void>(`/trips/${id}`, { method: "DELETE" });
export const getPreferences = () => request<Preferences | null>("/preferences");
export const savePreferences = (preferences: Preferences) => send<Preferences>("/preferences", "PUT", preferences);
export const planTrip = (trip: TripRequest) => send<Itinerary>("/trips/generate", "POST", trip);
export const planGroupTrip = (id: string) => send<Itinerary>(`/groups/${id}/generate`, "POST", {});
export const regenerateTrip = (id: string, budget: number) => send<Itinerary>(`/trips/${id}/regenerate`, "POST", { budget });
export const calculateRoute = (places: string[]) =>
  send<{ distanceMeters: number; duration: string }>("/routes", "POST", { places });

export function getAlternatives(trip: Itinerary, dayIndex: number, activityId: string, saved: boolean) {
  return send<Replacement[]>(`/trips/${trip.id}/alternatives`, "POST", { dayIndex, activityId, draft: saved ? undefined : trip });
}

export function applySwap(trip: Itinerary, dayIndex: number, activityId: string, replacementId: string, saved: boolean) {
  return send<Itinerary>(`/trips/${trip.id}/swap`, "POST", { dayIndex, activityId, replacementId, draft: saved ? undefined : trip });
}

export function findNearby(trip: Itinerary, location: string, saved: boolean) {
  return send<ExtraSuggestion[]>(`/trips/${trip.id}/nearby`, "POST", { location, draft: saved ? undefined : trip });
}
