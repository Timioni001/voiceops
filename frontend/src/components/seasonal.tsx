/** Seasonal spice — gold snow drifting over the hero globe.
 *  See frontend/src/lib/seasonal.ts for the removal flag. Decorative only:
 *  aria-hidden, pointer-events none, hidden under prefers-reduced-motion.
 *  Dots are a fixed set (no random layout on render, so screenshots and
 *  tests are deterministic). */
import { SEASONAL_SPICE_ENABLED } from "@/lib/seasonal";

// left %, size px, fall duration s, delay s, opacity — hand-placed so the
// snow reads as sparse gold dust over the globe, not a snowstorm.
const FLAKES: Array<{
  left: number;
  size: number;
  duration: number;
  delay: number;
  opacity: number;
}> = [
  { left: 6, size: 3, duration: 11, delay: 0, opacity: 0.9 },
  { left: 14, size: 2, duration: 14, delay: 3, opacity: 0.6 },
  { left: 22, size: 4, duration: 12, delay: 6, opacity: 0.8 },
  { left: 31, size: 2, duration: 16, delay: 1.5, opacity: 0.5 },
  { left: 38, size: 3, duration: 13, delay: 8, opacity: 0.9 },
  { left: 47, size: 2, duration: 15, delay: 4.5, opacity: 0.6 },
  { left: 55, size: 3, duration: 11.5, delay: 2, opacity: 0.8 },
  { left: 63, size: 2, duration: 14.5, delay: 7, opacity: 0.55 },
  { left: 71, size: 4, duration: 12.5, delay: 0.8, opacity: 0.85 },
  { left: 79, size: 2, duration: 15.5, delay: 5.5, opacity: 0.6 },
  { left: 86, size: 3, duration: 13.5, delay: 9, opacity: 0.9 },
  { left: 93, size: 2, duration: 12, delay: 3.5, opacity: 0.5 },
];

export function SeasonalSnow() {
  if (!SEASONAL_SPICE_ENABLED) return null;
  return (
    <div
      className="seasonal-snow pointer-events-none absolute inset-0 overflow-hidden"
      aria-hidden="true"
    >
      {FLAKES.map((f, i) => (
        <span
          key={i}
          className="seasonal-snow-dot"
          style={{
            left: `${f.left}%`,
            width: f.size,
            height: f.size,
            opacity: f.opacity,
            animationDuration: `${f.duration}s`,
            animationDelay: `${f.delay}s`,
          }}
        />
      ))}
    </div>
  );
}
