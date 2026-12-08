import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { authErrorMessage } from "../auth";
import { formatDate, formatMoney } from "../format";
import { deleteTrip, listTrips, saveTrip } from "../api/trips";
import { loadSaved, removeSaved } from "../storage";
import type { Itinerary } from "../types";

export default function Home() {
  const [saved, setSaved] = useState<Itinerary[] | null>(null);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState(false);
  const [params] = useSearchParams();
  const authError = authErrorMessage(params.get("auth_error"));

  useEffect(() => {
    let active = true;
    async function load() {
      const existing = await listTrips();
      for (const trip of loadSaved()) {
        if (!active) return;
        if (!existing.some((item) => item.id === trip.id)) existing.push(await saveTrip(trip));
        removeSaved(trip.id);
      }
      if (active) setSaved(existing);
    }
    void load().catch((reason: Error) => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, []);

  async function remove(id: string) {
    setRemoving(true);
    setError("");
    try {
      await deleteTrip(id);
      setSaved((current) => current?.filter((trip) => trip.id !== id) ?? []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not remove this trip.");
    } finally {
      setRemoving(false);
    }
  }

  return (
    <>
      <section className="hero">
        <div className="hero-copy">
          <h1>Make a little time <em>for elsewhere.</em></h1>
          <p className="lede">
            Pick a destination, set your budget, and build a day-by-day itinerary around what you love.
          </p>
          {authError ? <p className="error" role="alert">{authError}</p> : null}
          <div className="hero-actions">
            <Link className="button" to="/plan">Start planning <span aria-hidden="true">↗</span></Link>
            <Link className="button secondary" to="/group">Plan with a group</Link>
          </div>
        </div>
        <figure className="hero-photo">
          <img
            src="https://images.unsplash.com/photo-1530476219733-88085e45aa2c?auto=format&fit=crop&w=1000&q=85"
            alt="Cliffside houses overlooking the Mediterranean in Positano"
            fetchPriority="high"
          />
          <figcaption>Positano, Italy</figcaption>
        </figure>
      </section>

      <section className="saved">
        <h2>Saved trips</h2>
        {error && <p className="error" role="alert">{error}</p>}
        {saved === null ? (
          !error && <p className="hint">Loading saved trips…</p>
        ) : saved.length === 0 ? (
          <p className="saved-empty">Your generated itineraries will appear here.</p>
        ) : (
          <ul className="saved-list">
            {saved.map((trip) => (
              <li key={trip.id} className="saved-card">
                <div>
                  <h3>{trip.destination}</h3>
                  <p>
                    {formatDate(trip.startDate)} – {formatDate(trip.endDate)} · {formatMoney(trip.totalCostUsd)}{" "}
                    estimated
                  </p>
                </div>
                <div className="row-actions">
                  <Link className="button secondary" to={`/itinerary/${trip.id}`}>
                    Open
                  </Link>
                  <button
                    type="button"
                    className="text-button"
                    disabled={removing}
                    onClick={() => void remove(trip.id)}
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
