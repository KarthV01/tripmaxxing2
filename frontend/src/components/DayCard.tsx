import type { DayPlan, SwapOption } from "../types";
import { formatDate, formatMoney } from "../format";

function weatherDescription(code?: number | null) {
  if (code == null) return "";
  if (code === 0) return "Clear";
  if (code <= 3) return "Cloudy";
  if (code <= 48) return "Fog";
  if (code <= 57) return "Drizzle";
  if (code <= 67) return "Rain";
  if (code <= 77) return "Snow";
  if (code <= 82) return "Rain showers";
  if (code <= 86) return "Snow showers";
  return "Thunderstorms";
}

type DayCardProps = {
  day: DayPlan;
  swap?: SwapOption;
  busy: boolean;
  onCompare: (activityId: string) => void;
};

export default function DayCard({ day, swap, busy, onCompare }: DayCardProps) {
  const conditions = weatherDescription(day.forecast?.weatherCode);
  return (
    <article className="day">
      <header className="day-header">
        <h2>{formatDate(day.date)}</h2>
        <p>{formatMoney(day.dayCostUsd)}</p>
      </header>
      {day.forecast && (
        <p className="note">
          Open-Meteo{conditions && ` · ${conditions}`} · High {Math.round(day.forecast.highC)}°C
          {day.forecast.lowC != null && ` · Low ${Math.round(day.forecast.lowC)}°C`}
          {` · ${Math.round(day.forecast.precipitationPct)}% chance of precipitation`}
          {` · Gusts up to ${Math.round(day.forecast.gustKph)} km/h`}
        </p>
      )}
      {day.outfit && <p className="note">{day.outfit}</p>}
      {!day.activities.length && <p className="note">No activities scheduled.</p>}
      <ol className="activities">
        {day.activities.map((activity) => (
          <li key={activity.id}>
            {activity.travelMinFromPrevious > 0 && (
              <p className="travel">{activity.travelMinFromPrevious} min travel{activity.travelIsEstimated && " (approx.)"}</p>
            )}
            <div className="activity">
              <div>
                <p className="time">{activity.startTime}–{activity.endTime}<span>{activity.category}</span></p>
                <h3>{activity.name}</h3>
                <p className="summary">{activity.summary}</p>
                {activity.source !== "sample" && activity.source !== "user" && (
                  <p className="note">
                    {activity.eventStart ? "Listed event start shown above" : activity.opensAt && activity.closesAt
                      ? `Listed hours ${activity.opensAt.slice(0, 5)}–${activity.closesAt.slice(0, 5)}` : "Hours unverified"}
                    {activity.dietaryStatus === "unverified" && " · Dietary fit unverified"}
                  </p>
                )}
                {activity.sourceUrl && <a className="text-button" href={activity.sourceUrl} target="_blank" rel="noreferrer">
                  {activity.eventStart ? "Event listing and tickets" : "Venue website"}
                </a>}
                {activity.kind !== "stop" && activity.priceUsd > 0 && (
                  <button type="button" className="text-button" disabled={busy} onClick={() => onCompare(activity.id)}>
                    {swap?.activityId === activity.id ? `Compare with ${swap.replacement.name}` : "Compare cheaper alternatives"}
                  </button>
                )}
              </div>
              <p className="price">
                {formatMoney(activity.priceUsd)}
                <span>{activity.priceSourceUrl ? <a href={activity.priceSourceUrl} target="_blank" rel="noreferrer">Price source</a>
                  : activity.priceIsEstimated !== false && activity.kind !== "stop" ? "Estimated" : null}</span>
                {activity.rating != null && <span>{activity.rating.toFixed(1)} / 5</span>}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </article>
  );
}
