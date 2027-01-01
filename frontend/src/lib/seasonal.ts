/**
 * Seasonal spice — Hack-mas 2026.
 *
 * One small festive touch: gold snow drifting over the hero globe, plus a
 * one-line greeting in the empty state. Everything is behind this single
 * flag so the season can be removed in one commit after 2027-01-02:
 *   1. Set SEASONAL_SPICE_ENABLED to false (or delete this file), and
 *   2. Delete frontend/src/components/seasonal.tsx and its usage in
 *      frontend/src/components/ask-view.tsx, the greeting line in the
 *      same file, and the .seasonal-snow rules in
 *      frontend/src/index.css.
 *
 * No emojis, no red/green palette, no sound. The snow respects
 * prefers-reduced-motion (hidden entirely) and is aria-hidden.
 */
export const SEASONAL_SPICE_ENABLED = true;
