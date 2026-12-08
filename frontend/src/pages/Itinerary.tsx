import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { applySwap, calculateRoute, findNearby, getAlternatives, getTrip, regenerateTrip, saveTrip } from "../api/trips";
import DayCard from "../components/DayCard";
import TripMap from "../components/TripMap";
import { rankTripOptions } from "../decisionEngine";
import { formatMoney } from "../format";
import { loadCurrent, saveCurrent, saveDraft } from "../storage";
import type { ExtraSuggestion, Itinerary as Trip, Replacement } from "../types";

type Comparison = { dayIndex: number; activityId: string; currentPrice: number; options: Replacement[] };

export default function Itinerary() {
  const { tripId } = useParams();
  return <TripPage key={tripId ?? "draft"} tripId={tripId} />;
}

function TripPage({ tripId }: { tripId?: string }) {
  const [trip, setTrip] = useState<Trip | null>(() => tripId ? null : loadCurrent());
  const [saved, setSaved] = useState(() => Boolean(tripId || loadCurrent()?.planningRequest));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [budget, setBudget] = useState<string | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);

  useEffect(() => {
    if (!tripId) return;
    let active = true;
    void getTrip(tripId).then((value) => { if (active) setTrip(value); })
      .catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [tripId]);

  if (!trip) {
    if (tripId) return <p className={error ? "error" : "hint"}>{error || "Loading itinerary…"}</p>;
    return (
      <section className="panel">
        <p className="eyebrow">Itinerary</p>
        <h1>No itinerary yet</h1>
        <p className="lede"><Link to="/plan">Start planning</Link></p>
      </section>
    );
  }

  const current = trip;
  const remaining = current.budgetUsd - current.totalCostUsd;
  const travelerCount = current.travelers ?? 1;

  function update(value: Trip) {
    saveCurrent(value);
    setTrip(value);
    setComparison(null);
  }

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update this trip.");
    } finally {
      setBusy(false);
    }
  }

  function compare(dayIndex: number, activityId: string) {
    void run(async () => {
      setComparison(null);
      const day = current.days[dayIndex];
      const activity = day.activities.find((item) => item.id === activityId);
      if (!activity) return;
      const choices = await getAlternatives(current, dayIndex, activityId, saved);
      const options = rankTripOptions(activity.kind === "activity" ? "activity" : "food", choices.map((option) => ({
        ...option, rating: option.rating ?? undefined, location: option.location ?? undefined,
      })), {
        maxCostUsd: activity.priceUsd,
        costPreference: current.planningRequest?.preferences.costPreference,
        currentLocation: activity.location ?? undefined,
        forecast: day.forecast ?? undefined,
      }).map(({ option }) => option);
      setComparison({ dayIndex, activityId, currentPrice: activity.priceUsd, options });
    });
  }

  function replan(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      update(await regenerateTrip(current.id, Number(budget ?? current.budgetUsd)));
      setBudget(null);
    });
  }

  function editDetails() {
    if (!current.planningRequest) return;
    const { preferences, ...details } = current.planningRequest;
    saveDraft({ details: { ...details, dayStart: details.dayStart?.slice(0, 5), dayEnd: details.dayEnd?.slice(0, 5) }, preferences });
  }

  return (
    <section className="panel">
      <p className="eyebrow">Itinerary{current.dataSource === "sample" ? " · Sample data" : current.dataSource === "mixed" ? " · Live and sample data" : ""}</p>
      <h1>{current.destination}</h1>
      <p className="lede">
        {current.groupName && `${current.groupName} · `}
        {current.days.length} {current.days.length === 1 ? "day" : "days"} · {travelerCount} {travelerCount === 1 ? "traveler" : "travelers"}
        {` · ${current.totalTravelMin} min between scheduled stops`}
      </p>
      {current.summary && <p className="lede">{current.summary}</p>}
      <p className={remaining < 0 ? "banner over" : "banner"}>
        {formatMoney(current.totalCostUsd)} estimated of {formatMoney(current.budgetUsd)}
        {remaining >= 0 ? ` · ${formatMoney(remaining)} left` : ` · ${formatMoney(-remaining)} over budget`}
      </p>
      <p className="note">Activity prices are per traveler. Daily and trip totals cover the whole group. Estimates cover activities and meals.</p>
      {current.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
      <TripMap trip={current} />
      {current.stops.length > 0 && <RouteEstimate key={JSON.stringify([current.destination, ...current.stops])}
        places={[current.destination, ...current.stops]} />}
      {error && <p className="error" role="alert">{error}</p>}
      {busy && <p className="note" role="status">Updating itinerary…</p>}

      <div className="days">
        {current.days.map((day, index) => (
          <div key={day.date}>
            <DayCard day={day} busy={busy} swap={current.swaps.find((option) => option.dayIndex === index)}
              onCompare={(activityId) => compare(index, activityId)} />
            {comparison?.dayIndex === index && (
              <section className="extras" aria-label="Cheaper alternatives">
                <h3>Cheaper alternatives</h3>
                {comparison.options.length ? (
                  <ul>
                    {comparison.options.map((option) => (
                      <li key={option.id}>
                        <strong>{option.name}</strong>
                        <p>{formatMoney(option.priceUsd)} per traveler · Save {formatMoney((comparison.currentPrice - option.priceUsd) * travelerCount)}</p>
                        <button type="button" className="button secondary" disabled={busy}
                          onClick={() => void run(async () => update(await applySwap(current, index, comparison.activityId, option.id, saved)))}>
                          Swap to {option.name}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="note">No cheaper option fits this day's schedule and preferences.</p>}
                <button type="button" className="text-button" onClick={() => setComparison(null)}>Close alternatives</button>
              </section>
            )}
          </div>
        ))}
      </div>

      {current.extras.length > 0 && <Suggestions title="If you have extra time" items={current.extras} />}
      {current.planningRequest && current.planningRequest.preferences.openToSpontaneous !== false &&
        <NearbySuggestions key={current.id} trip={current} saved={saved} />}

      {saved && current.planningRequest && (
        <form className="form extras" onSubmit={replan}>
          <label>Total activity and meal budget (USD)
            <input type="number" min={1} max={1200000} step={1} required value={budget ?? current.budgetUsd}
              onChange={(event) => setBudget(event.target.value)} />
          </label>
          <button type="submit" className="button" disabled={busy}>Regenerate itinerary</button>
        </form>
      )}
      <div className="row-actions">
        {!saved && <button type="button" className="button" disabled={busy}
          onClick={() => void run(async () => { await saveTrip(current); setSaved(true); })}>Save trip</button>}
        <Link className="button secondary" to="/plan" onClick={editDetails}>Edit details</Link>
      </div>
    </section>
  );
}

function Suggestions({ title, items }: { title: string; items: ExtraSuggestion[] }) {
  return (
    <section className="extras">
      <h2>{title}</h2>
      <ul>
        {items.map((item) => (
          <li key={item.id}>
            <strong>{item.name}</strong>
            <span>{item.category} · {item.durationMin} min · {formatMoney(item.priceUsd)} per traveler</span>
            <p>{item.summary}</p>
            {item.dietaryStatus === "unverified" && <p className="note">Dietary fit unverified</p>}
            {item.sourceUrl && <a href={item.sourceUrl} target="_blank" rel="noreferrer">Venue website</a>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function NearbySuggestions({ trip, saved }: { trip: Trip; saved: boolean }) {
  const [location, setLocation] = useState("");
  const [results, setResults] = useState<ExtraSuggestion[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function search(event: FormEvent) {
    event.preventDefault();
    if (busy || !location.trim()) return;
    setBusy(true);
    setError("");
    setResults(null);
    try {
      setResults(await findNearby(trip, location.trim(), saved));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not find nearby places.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="extras">
      <h2>Find something nearby</h2>
      <form className="form" onSubmit={(event) => void search(event)}>
        <label>Neighborhood or landmark
          <input value={location} onChange={(event) => setLocation(event.target.value)} required maxLength={160} />
        </label>
        <button type="submit" className="button secondary" disabled={busy}>{busy ? "Searching…" : "Search nearby"}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {results && (results.length ? <Suggestions title="Nearby results" items={results} /> :
        <p className="note" role="status">No nearby options fit the remaining budget and preferences.</p>)}
    </section>
  );
}

function RouteEstimate({ places }: { places: string[] }) {
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function calculate() {
    setBusy(true);
    setFailed(false);
    setResult("");
    try {
      const route = await calculateRoute(places);
      const distance = (route.distanceMeters / 1000).toFixed(1);
      const minutes = Math.round(Number.parseFloat(route.duration) / 60);
      setResult(`${distance} km · ${minutes} min driving between trip stops`);
    } catch (reason) {
      setFailed(true);
      setResult(reason instanceof Error ? reason.message : "Could not calculate the route.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="row-actions">
      <button type="button" className="button secondary" disabled={busy} onClick={() => void calculate()}>
        {busy ? "Calculating route…" : "Calculate driving route"}
      </button>
      {result && <p role={failed ? "alert" : "status"} className={failed ? "error" : "note"}>{result}</p>}
    </div>
  );
}
