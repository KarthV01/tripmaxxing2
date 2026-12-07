import type { Dietary, Interest } from "../types";

export type CatalogPlace = {
  id: string;
  title: string;
  category: string;
  summary: string;
  priceUsd: number;
  rating: number;
  durationMin: number;
  interests: Interest[];
  setting: "indoors" | "outdoors";
  crowd: "popular" | "quiet";
  kind: "activity" | "lunch" | "dinner";
  foodStyle?: "local" | "iconic";
  tags?: string[];
  cuisines?: string[];
  ticketed?: boolean;
  blockedBy: Dietary[];
};
