/**
 * GANShield mark: a solid shield cut by a horizontal scan slot, with three
 * packets leaving through the slot. The shield uses the ink colour, the
 * packets use the signal colour.
 */
export const SHIELD_PATH =
  "M20 2.5 34.5 7.6V19c0 9.3-6.2 15.6-14.5 18.5C11.7 34.6 5.5 28.3 5.5 19V7.6L20 2.5Z";

export function LogoMark({ size = 28, className = "", title = "GANShield" }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 40"
      className={className}
      role="img"
      aria-label={title}
    >
      <defs>
        <mask id="gs-slot">
          <rect width="48" height="40" fill="white" />
          <rect x="0" y="17" width="48" height="4.2" fill="black" />
        </mask>
      </defs>
      <path d={SHIELD_PATH} fill="var(--ink)" mask="url(#gs-slot)" />
      <rect x="22" y="17.6" width="3" height="3" fill="var(--signal)" />
      <rect x="29" y="17.6" width="3" height="3" fill="var(--signal)" />
      <rect x="36.5" y="17.6" width="3" height="3" fill="var(--signal)" opacity="0.75" />
      <rect x="43.5" y="17.6" width="3" height="3" fill="var(--signal)" opacity="0.45" />
    </svg>
  );
}

export function Wordmark({ className = "" }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <LogoMark size={30} />
      <span className="text-[1.25rem] font-semibold tracking-[-0.02em]" style={{ fontVariationSettings: '"opsz" 72, "SOFT" 30' }}>
        GANShield
      </span>
    </span>
  );
}
