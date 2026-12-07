import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { authErrorMessage } from "../auth";
import { formatDate, formatMoney } from "../format";
import { loadSaved, removeSaved, saveCurrent } from "../storage";
import type { Itinerary } from "../types";

export default function Home() {
  const [saved, setSaved] = useState<Itinerary[]>(() => loadSaved());
  const [params] = useSearchParams();
  const authError = authErrorMessage(params.get("auth_error"));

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
        {saved.length === 0 ? (
          <p className="saved-empty">Save an itinerary to keep it handy in this browser.</p>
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
                  <Link className="button secondary" to="/itinerary" onClick={() => saveCurrent(trip)}>
                    Open
                  </Link>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      removeSaved(trip.id);
                      setSaved(loadSaved());
                    }}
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
