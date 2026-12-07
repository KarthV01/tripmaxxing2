import type { DailyForecast } from "../types";
import { locatePlace } from "./map";

export async function getForecast(destination: string, dates: string[]) {
  const forecasts = new Map<string, DailyForecast>();
  // The destination may still be on yesterday's UTC calendar date.
  const earliest = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
  const horizon = new Date(Date.now() + 16 * 86400000).toISOString().slice(0, 10);
  if (!dates.some((date) => date >= earliest && date <= horizon)) return forecasts;
  try {
    const point = await locatePlace(destination);
    if (!point) return forecasts;
    const query = new URLSearchParams({
      latitude: String(point.lat),
      longitude: String(point.lng),
      timezone: "auto",
      forecast_days: "16",
      daily: "temperature_2m_max,precipitation_probability_max,wind_gusts_10m_max",
    });
    const response = await fetch(`https://api.open-meteo.com/v1/forecast?${query}`, {
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) return forecasts;
    const { daily } = await response.json();
    for (const date of dates) {
      const index = daily.time.indexOf(date);
      const highC = daily.temperature_2m_max[index];
      const precipitationPct = daily.precipitation_probability_max[index];
      const gustKph = daily.wind_gusts_10m_max[index];
      if ([highC, precipitationPct, gustKph].every(Number.isFinite)) {
        forecasts.set(date, { highC, precipitationPct, gustKph });
      }
    }
  } catch {
    // The sample planner also works when the forecast service is unavailable.
  }
  return forecasts;
}
