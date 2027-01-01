/** Brand mark + golden dotted globe. The asterisk is VoiceOps' geometric
 *  mark (three bars), in the InferAI system: white square, black mark. */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg
      viewBox="0 0 32 32"
      width={size}
      height={size}
      role="img"
      aria-label="VoiceOps logo"
      className="shrink-0"
    >
      <rect width="32" height="32" rx="9" fill="#ffffff" />
      <g stroke="#0a0a0a" strokeWidth="3" strokeLinecap="round" fill="none">
        <path d="M16 6v20M10 10l12 12M22 10L10 22" />
      </g>
    </svg>
  );
}

/** Golden dotted globe: the InferAI dotted-arc visual, rebuilt as
 *  lightweight SVG dots in gold over the near-black hero — denser and
 *  brighter at the crown, fading out toward the edges and bottom. */
export function HalftoneGlobe({ className = "" }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 800 260"
      aria-hidden="true"
      focusable="false"
      preserveAspectRatio="xMidYMax slice"
    >
      <defs>
        <pattern
          id="vo-dots-gold"
          width="15"
          height="15"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="3" cy="3" r="2.5" fill="#e8b93c" />
        </pattern>
        <pattern
          id="vo-dots-gold-deep"
          width="15"
          height="15"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="3" cy="3" r="2.5" fill="#d4a017" />
        </pattern>
        <pattern
          id="vo-dots-gold-dim"
          width="15"
          height="15"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="3" cy="3" r="2.5" fill="#8a6d1a" />
        </pattern>
        <linearGradient id="vo-fade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0.95" />
          <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
        </linearGradient>
        <mask id="vo-mask">
          <rect width="800" height="260" fill="url(#vo-fade)" />
        </mask>
      </defs>
      <g mask="url(#vo-mask)">
        <ellipse
          cx="400"
          cy="340"
          rx="440"
          ry="220"
          fill="url(#vo-dots-gold-dim)"
          opacity="0.55"
        />
        <ellipse
          cx="400"
          cy="345"
          rx="320"
          ry="160"
          fill="url(#vo-dots-gold-deep)"
          opacity="0.7"
        />
        <ellipse
          cx="400"
          cy="350"
          rx="180"
          ry="90"
          fill="url(#vo-dots-gold)"
          opacity="1"
        />
      </g>
    </svg>
  );
}
