import type { Coverage, Stance } from "./types";

/** Wording avoids verdict language ("true", "fake", "lie"): these are evidence assessments. */
export const STANCE_LABEL: Record<Stance, string> = {
  SUPPORTS: "Supported by retrieved evidence",
  REFUTES: "Contradicted by retrieved evidence",
  MIXED: "Conflicting evidence — no conclusion",
  INSUFFICIENT: "Insufficient evidence — unverified",
};

export const STANCE_SHORT: Record<Stance, string> = {
  SUPPORTS: "Supported",
  REFUTES: "Contradicted",
  MIXED: "Conflicting",
  INSUFFICIENT: "Insufficient evidence",
};

export const STANCE_ICON: Record<Stance, string> = {
  SUPPORTS: "✓",
  REFUTES: "✕",
  MIXED: "⇄",
  INSUFFICIENT: "?",
};

export const COVERAGE_LABEL: Record<Coverage, string> = {
  none: "No relevant evidence found",
  weak: "Weak: related passages, none conclusive",
  limited: "Limited: one source addresses the claim",
  moderate: "Moderate: two independent sources",
  strong: "Strong: three or more independent sources",
};

export const PASSAGE_STANCE_LABEL = {
  supports: "Agrees with claim",
  refutes: "Contradicts claim",
  neutral: "Related, not conclusive",
} as const;
