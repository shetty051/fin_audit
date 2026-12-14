/**
 * FinAudit Design Tokens: calm, dark-first institutional compliance console scale.
 * Covers surface hierarchy, verdict semantics, typography, spacing, radii, and motion.
 */
export const tokens = {
  colors: {
    canvas: "#090d14",
    surface: "#101622",
    surfaceElevated: "#161f30",
    surfaceMuted: "#0d131d",
    border: "#222c3f",
    borderStrong: "#32415c",
    textPrimary: "#eef2f8",
    textSecondary: "#9aa8bf",
    textMuted: "#68768f",
    accent: "#38bdf8",
    accentMuted: "rgba(56, 189, 248, 0.14)",
    verdict: {
      APPROVED: {
        fg: "#34d399",
        bg: "rgba(16, 185, 129, 0.14)",
        border: "rgba(16, 185, 129, 0.35)",
      },
      NEEDS_REVIEW: {
        fg: "#fbbf24",
        bg: "rgba(245, 158, 11, 0.14)",
        border: "rgba(245, 158, 11, 0.35)",
      },
      REJECTED: {
        fg: "#f87171",
        bg: "rgba(239, 68, 68, 0.14)",
        border: "rgba(239, 68, 68, 0.35)",
      },
    },
    tier: {
      TIER_0: {
        fg: "#7dd3fc",
        bg: "rgba(56, 189, 248, 0.12)",
        border: "rgba(56, 189, 248, 0.32)",
      },
      TIER_1: {
        fg: "#c4b5fd",
        bg: "rgba(167, 139, 250, 0.14)",
        border: "rgba(167, 139, 250, 0.35)",
      },
    },
  },
  typeScale: {
    pageTitle: { size: "1.25rem", lineHeight: "1.75rem", weight: 600 },
    sectionTitle: { size: "0.9375rem", lineHeight: "1.35rem", weight: 600 },
    body: { size: "0.875rem", lineHeight: "1.35rem", weight: 400 },
    denseRow: { size: "0.8125rem", lineHeight: "1.2rem", weight: 400 },
    caption: { size: "0.75rem", lineHeight: "1.05rem", weight: 500 },
    mono: { size: "0.75rem", lineHeight: "1.1rem", weight: 500 },
  },
  spacing: {
    xs: "0.25rem",
    sm: "0.5rem",
    md: "0.75rem",
    lg: "1rem",
    xl: "1.5rem",
  },
  radii: {
    sm: "0.375rem",
    md: "0.5rem",
    lg: "0.75rem",
    pill: "9999px",
  },
  motion: {
    fastMs: 140,
    normalMs: 220,
    stepDelayMs: 90,
    easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
  },
} as const;
