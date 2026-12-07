import type { CostPreference, Crowd, DailyForecast, FoodStyle, Pace, Setting } from "./types";

type Coordinates = { lat: number; lng: number };
export type DecisionCategory = "food" | "activity" | "destination" | "lodging" | "transport";

export type TripOption = {
  id: string;
  name: string;
  priceUsd: number;
  rating?: number;
  location?: Coordinates;
  travelMin?: number;
  durationMin?: number;
  tags?: readonly string[];
  interests?: readonly string[];
  cuisines?: readonly string[];
  dietary?: readonly string[];
  accessibility?: readonly string[];
  amenities?: readonly string[];
  foodStyle?: FoodStyle;
  setting?: Setting;
  crowd?: Crowd;
  mode?: string;
  ticketed?: boolean;
  available?: boolean;
};

export type DecisionContext = {
  maxCostUsd?: number;
  maxMinutes?: number;
  currentLocation?: Coordinates;
  interests?: readonly string[];
  cuisines?: readonly string[];
  dietary?: readonly string[];
  avoidedTags?: readonly string[];
  requiredAccessibility?: readonly string[];
  preferredAmenities?: readonly string[];
  recentTags?: readonly string[];
  foodStyle?: FoodStyle;
  setting?: Setting;
  crowd?: Crowd;
  pace?: Pace;
  preferredMode?: string;
  costPreference?: CostPreference;
  includeTicketed?: boolean;
  forecast?: DailyForecast;
};

type Signal = "price" | "rating" | "proximity" | "interests" | "cuisine" | "foodStyle"
  | "setting" | "crowd" | "pace" | "variety" | "amenities" | "mode" | "journeyTime" | "weather";

const WEIGHTS: Record<DecisionCategory, Partial<Record<Signal, number>>> = {
  food: { price: 18, rating: 15, proximity: 17, cuisine: 24, foodStyle: 18, crowd: 8, weather: 30 },
  activity: { price: 12, rating: 10, proximity: 14, interests: 30, setting: 14, crowd: 6, pace: 8, variety: 6, weather: 50 },
  destination: { price: 19, rating: 10, proximity: 20, interests: 30, setting: 15, crowd: 6 },
  lodging: { price: 25, rating: 15, proximity: 27, amenities: 25, crowd: 8 },
  transport: { price: 22, rating: 8, proximity: 10, mode: 30, journeyTime: 30 },
};

const normalize = (value: string) => value.trim().toLowerCase();
const tagSet = (values: readonly string[] = []) => new Set(values.map(normalize).filter(Boolean));
const clamp = (value: number) => Math.min(1, Math.max(0, value));
const validAmount = (value: number | undefined): value is number =>
  value !== undefined && Number.isFinite(value) && value >= 0;

function coverage(requested: Set<string>, supplied: Set<string>) {
  if (!requested.size) return 0;
  return [...requested].filter((value) => supplied.has(value)).length / requested.size;
}

function distanceKm(from: Coordinates, to: Coordinates) {
  const radians = Math.PI / 180;
  const term = Math.sin((to.lat - from.lat) * radians / 2) ** 2
    + Math.cos(from.lat * radians) * Math.cos(to.lat * radians)
    * Math.sin((to.lng - from.lng) * radians / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(clamp(term)));
}

export function rankTripOptions<T extends TripOption>(
  category: DecisionCategory,
  options: readonly T[],
  context: DecisionContext = {},
) {
  const { maxCostUsd, maxMinutes, currentLocation } = context;
  if ((maxCostUsd !== undefined && !validAmount(maxCostUsd))
    || (maxMinutes !== undefined && !validAmount(maxMinutes))) return [];

  const avoided = tagSet(context.avoidedTags);
  const dietary = tagSet(context.dietary);
  const accessibility = tagSet(context.requiredAccessibility);
  const interests = tagSet(context.interests);
  const cuisines = tagSet(context.cuisines);
  const amenities = tagSet(context.preferredAmenities);
  const recent = tagSet(context.recentTags);
  const weights = Object.entries(WEIGHTS[category]) as [Signal, number][];
  const ranked = options.flatMap((option) => {
    const tags = tagSet(option.tags);
    const descriptors = tagSet([option.id, option.name, ...tags, ...(option.interests ?? []), ...(option.cuisines ?? [])]);
    if (!validAmount(option.priceUsd)
      || (maxCostUsd !== undefined && option.priceUsd > maxCostUsd)
      || (maxMinutes !== undefined && (!validAmount(option.durationMin)
        || option.durationMin + (validAmount(option.travelMin) ? option.travelMin : 0) > maxMinutes))
      || option.available === false
      || (context.includeTicketed === false && option.ticketed !== false)
      || coverage(avoided, descriptors) > 0
      || (accessibility.size > 0 && coverage(accessibility, tagSet(option.accessibility)) < 1)
      || (category === "food" && dietary.size > 0 && coverage(dietary, tagSet(option.dietary)) < 1)) return [];

    const distance = currentLocation && option.location ? distanceKm(currentLocation, option.location) : undefined;
    const intercity = category === "destination";
    const proximity = validAmount(option.travelMin)
      ? 1 / (1 + option.travelMin / (intercity ? 180 : 30))
      : validAmount(distance) ? 1 / (1 + distance / (intercity ? 300 : 3)) : 0;
    const costScale = context.costPreference === "cheapest" ? 0.5 : context.costPreference === "flexible" ? 2 : 1;
    const priceReference = (maxCostUsd || 100) * costScale;
    const duration = option.durationMin;
    const forecast = context.forecast;
    const adverseWeather = forecast && (
      forecast.precipitationPct >= 60 || forecast.highC <= 0 || forecast.highC >= 35 || forecast.gustKph >= 50
    );
    const values: Record<Signal, number> = {
      price: 1 / (1 + option.priceUsd / priceReference),
      rating: validAmount(option.rating) ? clamp(option.rating / 5) : 0,
      proximity,
      interests: coverage(interests, tagSet(option.interests)),
      cuisine: coverage(cuisines, tagSet(option.cuisines)),
      foodStyle: Number(context.foodStyle !== undefined && context.foodStyle === option.foodStyle),
      setting: Number(context.setting !== undefined && context.setting === option.setting),
      crowd: Number(context.crowd !== undefined && context.crowd === option.crowd),
      pace: Number(validAmount(duration) && (
        (context.pace === "packed" && duration <= 70) || (context.pace === "relaxed" && duration >= 80)
      )),
      variety: recent.size && tags.size ? 1 - coverage(tags, recent) : 0,
      amenities: coverage(amenities, tagSet(option.amenities)),
      mode: Number(Boolean(context.preferredMode && option.mode
        && normalize(context.preferredMode) === normalize(option.mode))),
      journeyTime: validAmount(duration) ? 1 / (1 + duration / 60) : 0,
      weather: adverseWeather && option.setting === "outdoors" ? -1 : 0,
    };
    const contributions = Object.fromEntries(weights.map(([signal, weight]) => [signal, values[signal] * weight]));
    const score = Object.values(contributions).reduce((sum, points) => sum + points, 0);
    return [{ option, score, contributions }];
  });
  return ranked.sort((a, b) => b.score - a.score || a.option.priceUsd - b.option.priceUsd
    || (a.option.id < b.option.id ? -1 : Number(a.option.id > b.option.id)));
}
