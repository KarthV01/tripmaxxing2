import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { applyCheaperSwap } from "../api/plan";
import DayCard from "../components/DayCard";
import TripMap from "../components/TripMap";
import { formatMoney } from "../format";
import { loadCurrent, saveCurrent } from "../storage";
import { calculateRoute, getAlternatives, getTrip, saveTrip } from "../api/trips";
import type { Itinerary as Trip } from "../types";

export default function Itinerary() {
  const { tripId } = useParams();
  return <TripPage key={tripId ?? "draft"} tripId={tripId} />;
}

function TripPage({ tripId }: { tripId?: string }) {
  const [trip, setTrip] = useState<Trip | null>(() => tripId ? null : loadCurrent());
  const [saved, setSaved] = useState(Boolean(tripId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
        <h1>No draft yet</h1>
        <p className="lede">
          Build one from your trip details. <Link to="/plan">Start planning</Link>
        </p>
      </section>
    );
  }

  const overBy = trip.totalCostUsd - trip.budgetUsd;

  function update(next: typeof trip) {
    if (!next) return;
    saveCurrent(next);
    setTrip(next);
    setSaved(false);
  }

  async function swapActivity(current: Trip, dayIndex: number) {
    const swap = current.swaps.find((option) => option.dayIndex === dayIndex);
    if (!swap || busy) return;
    setBusy(true);
    setError("");
    try {
      const alternatives = await getAlternatives(current, dayIndex, swap.activityId);
      const replacement = alternatives.find((option) => option.id === swap.replacement.id) ?? alternatives[0];
      if (!replacement) throw new Error("No lower-cost replacement is available.");
      update(applyCheaperSwap({
        ...current,
        swaps: current.swaps.map((option) => option === swap ? { ...swap, replacement } : option),
      }, dayIndex));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not find alternatives.");
    } finally {
      setBusy(false);
    }
  }

  async function persist(current: Trip) {
    setBusy(true);
    setError("");
    try {
      await saveTrip(current);
      setSaved(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save this trip.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <p className="eyebrow">Itinerary · sample estimates</p>
      <h1>{trip.destination}</h1>
      <p className="lede">
        {trip.days.length} {trip.days.length === 1 ? "day" : "days"} · {trip.totalTravelMin} min of travel between
        stops
        {trip.stops.length > 0 ? ` · Also passing through ${trip.stops.join(", ")}` : ""}
      </p>
      <p className={overBy > 0 ? "banner over" : "banner"}>
        {overBy > 0
          ? `This draft is ${formatMoney(overBy)} over your ${formatMoney(trip.budgetUsd)} budget.`
          : `${formatMoney(trip.totalCostUsd)} estimated of your ${formatMoney(trip.budgetUsd)} budget. ${formatMoney(trip.budgetUsd - trip.totalCostUsd)} left.`}
      </p>
      {trip.warnings.map((warning) => (
        <p key={warning} className="warning">
          {warning}
        </p>
      ))}
      <p className="note">Costs, ratings, and travel times are sample estimates, not live data.</p>
      <TripMap places={[trip.destination, ...trip.stops]} />
      {trip.stops.length > 0 && <RouteEstimate key={JSON.stringify([trip.destination, ...trip.stops])}
        places={[trip.destination, ...trip.stops]} />}

      <div className="days">
        {trip.days.map((day, index) => (
          <DayCard
            key={day.date}
            day={day}
            swap={trip.swaps.find((option) => option.dayIndex === index)}
            onSwap={() => void swapActivity(trip, index)}
          />
        ))}
      </div>

      {trip.extras.length > 0 && (
        <section className="extras">
          <h2>If you have extra time</h2>
          <ul>
            {trip.extras.map((extra) => (
              <li key={extra.id}>
                <strong>{extra.name}</strong>
                <span>
                  {extra.category} · {extra.durationMin} min · {formatMoney(extra.priceUsd)}
                </span>
                <p>{extra.summary}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="row-actions">
        {error && <p className="error" role="alert">{error}</p>}
        <button
          type="button"
          className="button"
          disabled={busy || saved}
          onClick={() => void persist(trip)}
        >
          {saved ? "Saved" : "Save trip"}
        </button>
        <Link className="button secondary" to="/plan">
          Edit details
        </Link>
      </div>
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
