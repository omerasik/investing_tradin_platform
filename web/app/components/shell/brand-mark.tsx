/**
 * The product mark: an assay stamp. An eight-sided cartouche, as struck on metal that has been
 * tested, holding a peak whose crossbar makes it an A. One colour, legible at 16px.
 */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" focusable="false">
      <path d="M7.6 1.5h8.8l6.1 6.1v8.8l-6.1 6.1H7.6l-6.1-6.1V7.6z" fill="var(--accent-solid)" />
      <path d="M6 17.4 12 5.9l6 11.5" fill="none" stroke="#fff" strokeWidth="2.1" strokeLinejoin="miter" />
      <path d="M9.2 14.1h5.6" fill="none" stroke="#fff" strokeWidth="1.9" />
    </svg>
  );
}
