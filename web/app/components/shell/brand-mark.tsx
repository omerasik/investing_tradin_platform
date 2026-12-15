/** The product mark: three ascending bars on a ledger line, drawn in the accent colour. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" focusable="false">
      <rect x="1" y="1" width="22" height="22" rx="6" fill="var(--accent-soft)" stroke="var(--accent)" strokeOpacity="0.55" />
      <rect x="6" y="11" width="2.6" height="6" rx="0.8" fill="var(--accent)" />
      <rect x="10.7" y="8" width="2.6" height="9" rx="0.8" fill="var(--accent)" />
      <rect x="15.4" y="5.5" width="2.6" height="11.5" rx="0.8" fill="var(--accent)" />
      <path d="M5 19.2h14" stroke="var(--fg-subtle)" strokeWidth="1.1" strokeLinecap="round" />
    </svg>
  );
}
