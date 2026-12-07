export type MapPoint = { lat: number; lng: number };

const lookups = new Map<string, Promise<MapPoint | undefined>>();

export function locatePlace(label: string) {
  const key = label.trim().toLowerCase();
  if (!key) return Promise.resolve(undefined);
  const cached = lookups.get(key);
  if (cached) return cached;
  const query = new URLSearchParams({ q: label, limit: "1" });
  const lookup = fetch(`https://photon.komoot.io/api/?${query}`, { signal: AbortSignal.timeout(5000) })
    .then(async (response) => {
      if (!response.ok) throw new Error("Place lookup failed.");
      const data = await response.json();
      const [lng, lat] = data.features?.[0]?.geometry?.coordinates ?? [];
      return Number.isFinite(lat) && Number.isFinite(lng) ? { lat: Number(lat), lng: Number(lng) } : undefined;
    })
    .catch(() => {
      lookups.delete(key);
      return undefined;
    });
  lookups.set(key, lookup);
  return lookup;
}
