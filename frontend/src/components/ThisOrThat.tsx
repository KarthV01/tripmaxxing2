import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { planTrip } from "../api/plan";
import { getPreferences, savePreferences } from "../api/trips";
import { loadDraft, saveCurrent, saveDraft } from "../storage";
import type { Preferences } from "../types";

type PairKey = "food" | "pace" | "setting" | "crowd";
type PairValue = Preferences[PairKey];

const PAIRS: {
  key: PairKey;
  prompt: string;
  left: { value: PairValue; label: string };
  right: { value: PairValue; label: string };
}[] = [
  {
    key: "food",
    prompt: "What should meals lean toward?",
    left: { value: "local", label: "Neighborhood meals" },
    right: { value: "iconic", label: "Famous restaurants" },
  },
  {
    key: "pace",
    prompt: "How full should the days be?",
    left: { value: "relaxed", label: "Relaxed" },
    right: { value: "packed", label: "Packed" },
  },
  {
    key: "setting",
    prompt: "Where do you want to spend time?",
    left: { value: "indoors", label: "Mostly indoors" },
    right: { value: "outdoors", label: "Mostly outdoors" },
  },
  {
    key: "crowd",
    prompt: "What kind of places sound better?",
    left: { value: "popular", label: "Popular spots" },
    right: { value: "quiet", label: "Quieter places" },
  },
];

const TAG_FIELDS = [
  { key: "cuisines", label: "Preferred cuisines", placeholder: "Italian, Thai" },
  { key: "avoidedTags", label: "Places or activities to avoid", placeholder: "Nightlife, shopping" },
  { key: "requiredAccessibility", label: "Accessibility requirements", placeholder: "Step-free access" },
  { key: "preferredAmenities", label: "Preferred lodging amenities", placeholder: "Kitchen, pool" },
] as const;

export default function ThisOrThat() {
  const navigate = useNavigate();
  const draft = loadDraft();
  const [step, setStep] = useState(0);
  const [choices, setChoices] = useState<Partial<Preferences>>(draft.preferences ?? {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tags, setTags] = useState(() => TAG_FIELDS.map(({ key }) => draft.preferences?.[key]?.join(", ")));

  useEffect(() => {
    let active = true;
    void getPreferences().then((value) => {
      if (!active || !value) return;
      setChoices((current) => ({ ...value, ...current }));
      setTags((current) => TAG_FIELDS.map(({ key }, index) => current[index] ?? value[key]?.join(", ")));
    }).catch(() => {});
    return () => { active = false; };
  }, []);

  if (!draft.details) {
    return (
      <p className="lede">
        Add trip details first. <Link to="/plan">Go to the form</Link>
      </p>
    );
  }

  const pair = PAIRS[step];
  const selected = pair && choices[pair.key];

  function choose(value: PairValue) {
    setChoices({ ...choices, [pair.key]: value });
    setStep(step + 1);
  }

  async function submit() {
    const details = loadDraft().details;
    const { food, pace, setting, crowd } = choices;
    if (!details || !food || !pace || !setting || !crowd || busy) return;
    const preferences: Preferences = { ...choices, food, pace, setting, crowd };
    TAG_FIELDS.forEach(({ key }, index) => {
      const values = [...new Set((tags[index] ?? "").split(",").map((tag) => tag.trim().toLowerCase()).filter(Boolean))];
      preferences[key] = values.length ? values : undefined;
    });
    setBusy(true);
    setError("");
    try {
      saveDraft({ details, preferences });
      await savePreferences(preferences);
      const itinerary = await planTrip({ ...details, preferences });
      saveCurrent(itinerary);
      navigate("/itinerary");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not generate the itinerary.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="choices">
      <p className="step">
        {step + 1} of {PAIRS.length + 1} · {draft.details.destination}
      </p>
      <progress className="preference-progress" value={step + 1} max={PAIRS.length + 1} aria-label="Preference questions" />
      {pair ? <>
      <h2>{pair.prompt}</h2>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="pair">
        <button
          type="button"
          className={selected === pair.left.value ? "choice selected" : "choice"}
          disabled={busy}
          onClick={() => choose(pair.left.value)}
        >
          {pair.left.label}
        </button>
        <button
          type="button"
          className={selected === pair.right.value ? "choice selected" : "choice"}
          disabled={busy}
          onClick={() => choose(pair.right.value)}
        >
          {pair.right.label}
        </button>
      </div>
      </> : (
        <form className="form" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <h2>Anything else to account for?</h2>
          <p className="lede">Optional. Separate multiple entries with commas.</p>
          {TAG_FIELDS.map(({ key, label, placeholder }, index) => (
            <label className="field" key={key}>
              {label}
              <input
                value={tags[index] ?? ""}
                placeholder={placeholder}
                onChange={(event) => setTags(tags.map((tag, i) => i === index ? event.target.value : tag))}
              />
            </label>
          ))}
          <p className="lede">
            The sample planner has no verified accessibility data and will skip places when you require an accessibility feature.
            Lodging and transport preferences are saved for future recommendations.
          </p>
          <label className="field">
            Spending preference
            <select value={choices.costPreference ?? "balanced"} onChange={(event) => {
              const value = event.target.value;
              if (value === "cheapest" || value === "balanced" || value === "flexible") {
                setChoices({ ...choices, costPreference: value });
              }
            }}>
              <option value="balanced">Balance cost and preferences</option>
              <option value="cheapest">Prioritize lower prices</option>
              <option value="flexible">Flexible within budget</option>
            </select>
          </label>
          <label className="field">
            Preferred transport
            <select value={choices.preferredMode ?? ""} onChange={(event) => {
              const value = event.target.value;
              setChoices({ ...choices, preferredMode: value === "walk" || value === "transit" || value === "rideshare" ? value : undefined });
            }}>
              <option value="">Any mode</option>
              <option value="walk">Walking</option>
              <option value="transit">Public transit</option>
              <option value="rideshare">Rideshare</option>
            </select>
          </label>
          <label className="field">
            Ticketed activities
            <select value={choices.includeTicketed === false ? "exclude" : "include"} onChange={(event) => {
              setChoices({ ...choices, includeTicketed: event.target.value === "include" });
            }}>
              <option value="include">Include ticketed activities</option>
              <option value="exclude">Skip ticketed activities</option>
            </select>
          </label>
          {error && <p role="alert">{error}</p>}
          <button type="submit" className="button" disabled={busy}>
            {busy ? "Creating itinerary…" : "Create itinerary"}
          </button>
        </form>
      )}
      {step > 0 && (
        <button type="button" className="text-button" disabled={busy} onClick={() => setStep(step - 1)}>
          Back
        </button>
      )}
    </div>
  );
}
