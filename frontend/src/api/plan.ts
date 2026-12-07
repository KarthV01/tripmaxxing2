import type { CatalogPlace } from "../data/places";
import { send } from "./client";
import { calculateRoute } from "./trips";
import { getForecast } from "./weather";
import { rankTripOptions } from "../decisionEngine";
import { DIETARY } from "../types";
import type {
  Activity,
  ActivityKind,
  DayPlan,
  DailyForecast,
  ExtraSuggestion,
  Itinerary,
  SwapOption,
  TripRequest,
} from "../types";

const DAY_LIMIT = 5;
const DAY_START_MIN = 9 * 60 + 30;

export async function planTrip(request: TripRequest): Promise<Itinerary> {
  const { dates } = datesBetween(request.startDate, request.endDate);
  const [{ candidates }, forecasts, stopTravel] = await Promise.all([
    send<{ candidates: CatalogPlace[] }>("/trips/generate", "POST", request),
    getForecast(request.destination, dates),
    Promise.all(request.stops.slice(0, dates.length).map(async (stop) => {
      try {
        const route = await calculateRoute([request.destination, stop]);
        const seconds = Number(route.duration.replace(/s$/, ""));
        if (Number.isFinite(seconds) && seconds >= 0) return Math.ceil(seconds / 60);
      } catch {
        // Fall back to the sample travel time when routing is unavailable.
      }
      return undefined;
    })),
  ]);
  return buildItinerary(request, candidates, forecasts, stopTravel);
}

export function applyCheaperSwap(itinerary: Itinerary, dayIndex: number): Itinerary {
  const swap = itinerary.swaps.find((option) => option.dayIndex === dayIndex);
  if (!swap) return itinerary;

  const days = itinerary.days.map((day, index) => {
    if (index !== dayIndex) return day;
    const activities = retime(
      day.activities.map((activity) =>
        activity.id === swap.activityId
          ? {
              ...activity,
              ...swap.replacement,
              travelMinFromPrevious: activity.travelMinFromPrevious,
            }
          : activity,
      ),
    );
    return { ...day, activities, dayCostUsd: sumPrices(activities) };
  });

  return {
    ...itinerary,
    days,
    swaps: itinerary.swaps.filter((option) => option.dayIndex !== dayIndex),
    totalCostUsd: days.reduce((sum, day) => sum + day.dayCostUsd, 0),
    totalTravelMin: totalTravel(days),
  };
}

function buildItinerary(
  request: TripRequest,
  candidates: CatalogPlace[],
  forecasts: Map<string, DailyForecast>,
  stopTravel: (number | undefined)[],
): Itinerary {
  const { dates, truncated } = datesBetween(request.startDate, request.endDate);
  const used = new Set<string>();
  const purse = { remaining: request.budget };
  const days: DayPlan[] = dates.map((date, dayIndex) => {
    const forecast = forecasts.get(date);
    const activities = scheduleDay(request, candidates, dayIndex, purse, used, forecast, stopTravel[dayIndex]);
    return { date, forecast, activities, dayCostUsd: sumPrices(activities) };
  });

  const swaps = days.flatMap((day, dayIndex) => {
    const swap = findSwap(request, candidates, day.activities, dayIndex, used, day.forecast ?? undefined);
    return swap ? [swap] : [];
  });

  const extras = rank(request, available(candidates, used), purse.remaining)
    .slice(0, 2)
    .map((place) => toExtra(place, request.destination));

  const warnings: string[] = [];
  if (forecasts.size < dates.length) {
    warnings.push("Open-Meteo forecasts were unavailable for some trip dates.");
  }
  const daysWithoutLunch = days.filter((day) => !day.activities.some((activity) => activity.kind === "lunch"));
  if (daysWithoutLunch.length) {
    warnings.push(`No matching lunch was scheduled for ${daysWithoutLunch.map((day) => day.date).join(", ")} within the trip budget.`);
  }
  if (truncated) warnings.push("This sample plan covers the first 5 days.");
  const unscheduledStops = request.stops.slice(dates.length);
  if (unscheduledStops.length > 0) {
    warnings.push(`Not scheduled in this draft: ${unscheduledStops.join(", ")}.`);
  }

  return {
    id: itineraryId(request),
    destination: request.destination,
    stops: request.stops,
    startDate: request.startDate,
    endDate: request.endDate,
    budgetUsd: request.budget,
    totalCostUsd: days.reduce((sum, day) => sum + day.dayCostUsd, 0),
    totalTravelMin: totalTravel(days),
    days,
    swaps,
    extras,
    warnings,
    dataSource: "sample",
    dietary: request.dietary,
    createdAt: new Date().toISOString(),
  };
}

function scheduleDay(
  request: TripRequest,
  candidates: CatalogPlace[],
  dayIndex: number,
  purse: { remaining: number },
  used: Set<string>,
  forecast?: DailyForecast,
  stopTravelMin?: number,
): Activity[] {
  const slots: ActivityKind[] =
    request.preferences.pace === "packed"
      ? ["activity", "lunch", "activity", "dinner"]
      : ["activity", "lunch", "activity"];
  const stopName = request.stops[dayIndex];
  if (stopName) slots[slots.length - 1] = "stop";

  const chosen: Activity[] = [];
  let hasMeal = false;

  slots.forEach((slot) => {
    const previous = chosen[chosen.length - 1];
    if (slot === "stop" && stopName) {
      chosen.push(
        blankActivity({
          id: `stop-${dayIndex}`,
          name: `Time in ${stopName}`,
          category: "Stop",
          summary: `Leave room to look around ${stopName}.`,
          kind: "stop",
          durationMin: 60,
          priceUsd: 0,
          rating: 4.5,
          travelMinFromPrevious: stopTravelMin ?? (previous ? 30 : 0),
        }),
      );
      return;
    }

    const kind = slot as CatalogPlace["kind"];
    const place = pickPlace(request, available(candidates, used), kind, purse.remaining, hasMeal, forecast, previous?.kind);
    if (!place) return;
    used.add(place.id);
    purse.remaining -= place.priceUsd;
    if (place.kind === "lunch" || place.kind === "dinner") hasMeal = true;
    const named = withCity(place, request.destination);
    chosen.push(
      blankActivity({
        id: place.id,
        name: named.name,
        category: place.category,
        summary: named.summary,
        kind: place.kind,
        durationMin: place.durationMin,
        priceUsd: place.priceUsd,
        rating: place.rating,
        travelMinFromPrevious: previous ? travelMinutes(previous.kind, place.kind) : 0,
      }),
    );
  });

  return retime(chosen);
}

function pickPlace(
  request: TripRequest,
  candidates: CatalogPlace[],
  kind: CatalogPlace["kind"],
  remainingBudget: number,
  hasMeal: boolean,
  forecast?: DailyForecast,
  previousKind?: ActivityKind,
): CatalogPlace | null {
  const pool = candidates.filter((place) => place.kind === kind);
  if (pool.length === 0) return null;
  const reserve = kind === "activity" ? mealReserve(request, candidates, hasMeal, forecast) : 0;
  return rank(request, pool, Math.max(0, remainingBudget - reserve), forecast, previousKind)[0] ?? null;
}

function mealReserve(request: TripRequest, candidates: CatalogPlace[], hasMeal: boolean, forecast?: DailyForecast) {
  if (hasMeal) return 0;
  const meals = rank(request, candidates.filter((place) => place.kind === "lunch"), undefined, forecast);
  if (meals.length === 0) return 0;
  return Math.min(...meals.map((place) => place.priceUsd));
}

function findSwap(
  request: TripRequest,
  candidates: CatalogPlace[],
  activities: Activity[],
  dayIndex: number,
  used: Set<string>,
  forecast?: DailyForecast,
): SwapOption | null {
  const target = [...activities]
    .filter((activity) => activity.kind !== "stop" && activity.priceUsd > 0)
    .sort((a, b) => b.priceUsd - a.priceUsd)[0];
  if (!target || target.kind === "stop") return null;

  const alternatives = rank(
    request,
    available(candidates, used).filter((place) => place.kind === target.kind && place.priceUsd < target.priceUsd),
    target.priceUsd,
    forecast,
  ).sort((a, b) => a.priceUsd - b.priceUsd);
  const replacement = alternatives[0];
  if (!replacement) return null;
  used.add(replacement.id);
  const named = withCity(replacement, request.destination);

  return {
    dayIndex,
    activityId: target.id,
    replacement: {
      id: replacement.id,
      name: named.name,
      category: replacement.category,
      summary: named.summary,
      kind: replacement.kind,
      durationMin: replacement.durationMin,
      priceUsd: replacement.priceUsd,
      rating: replacement.rating,
    },
  };
}

function available(candidates: CatalogPlace[], used: Set<string>) {
  return candidates.filter((place) => !used.has(place.id));
}

function rank(
  request: TripRequest,
  places: CatalogPlace[],
  maxCostUsd?: number,
  forecast?: DailyForecast,
  previousKind?: ActivityKind,
) {
  const context = {
    ...request.preferences,
    foodStyle: request.preferences.food,
    interests: request.interests,
    dietary: request.dietary,
    maxCostUsd,
    forecast,
  };
  const options = places.map((place) => ({
    ...place,
    name: withCity(place, request.destination).name,
    tags: [place.category, ...(place.tags ?? [])],
    travelMin: previousKind ? travelMinutes(previousKind, place.kind) : undefined,
    dietary: DIETARY.filter((need) => !place.blockedBy.includes(need)),
  }));
  return [
    ...rankTripOptions("activity", options.filter((place) => place.kind === "activity"), context),
    ...rankTripOptions("food", options.filter((place) => place.kind !== "activity"), {
      ...context,
      includeTicketed: undefined,
    }),
  ]
    .sort((a, b) => b.score - a.score || a.option.priceUsd - b.option.priceUsd || a.option.id.localeCompare(b.option.id))
    .map(({ option }) => option);
}

function travelMinutes(from: ActivityKind, to: ActivityKind) {
  if (from === to) return 12;
  if (from === "stop" || to === "stop") return 30;
  return 18;
}

function retime(activities: Activity[]) {
  let cursor = DAY_START_MIN;
  return activities.map((activity) => {
    cursor += activity.travelMinFromPrevious;
    const start = cursor;
    const end = start + activity.durationMin;
    cursor = end;
    return {
      ...activity,
      startTime: formatMinutes(start),
      endTime: formatMinutes(end),
    };
  });
}

function blankActivity(activity: Omit<Activity, "startTime" | "endTime">): Activity {
  return { ...activity, startTime: "", endTime: "" };
}

function withCity(place: CatalogPlace, destination: string) {
  return {
    name: place.title.replaceAll("{city}", destination),
    summary: place.summary.replaceAll("{city}", destination),
  };
}

function toExtra(place: CatalogPlace, destination: string): ExtraSuggestion {
  const named = withCity(place, destination);
  return {
    id: place.id,
    name: named.name,
    category: place.category,
    summary: named.summary,
    priceUsd: place.priceUsd,
    durationMin: place.durationMin,
    rating: place.rating,
  };
}

function sumPrices(activities: Activity[]) {
  return activities.reduce((sum, activity) => sum + activity.priceUsd, 0);
}

function totalTravel(days: DayPlan[]) {
  return days.reduce(
    (sum, day) => sum + day.activities.reduce((inner, activity) => inner + activity.travelMinFromPrevious, 0),
    0,
  );
}

function datesBetween(start: string, end: string) {
  const dates: string[] = [];
  const cursor = new Date(`${start}T00:00:00`);
  const last = new Date(`${end}T00:00:00`);
  while (cursor <= last && dates.length < DAY_LIMIT) {
    dates.push(isoDate(cursor));
    cursor.setDate(cursor.getDate() + 1);
  }
  return { dates, truncated: cursor <= last };
}

function isoDate(date: Date) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function formatMinutes(total: number) {
  const minutes = ((total % (24 * 60)) + 24 * 60) % (24 * 60);
  const hour = Math.floor(minutes / 60);
  const minute = minutes % 60;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

function itineraryId(request: TripRequest) {
  const raw = JSON.stringify({
    destination: request.destination,
    stops: request.stops,
    startDate: request.startDate,
    endDate: request.endDate,
    budget: request.budget,
    interests: [...request.interests].sort(),
    dietary: [...request.dietary].sort(),
    preferences: request.preferences,
  });
  let hash = 0;
  for (const char of raw) hash = (Math.imul(hash, 31) + char.charCodeAt(0)) >>> 0;
  return `trip-${hash.toString(16)}`;
}
