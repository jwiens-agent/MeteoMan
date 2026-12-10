/** A bar for a data completeness fraction (0..1); `null` means unknown. */
export default function CompletenessBar({ value }: { value: number | null | undefined }) {
  if (value == null) return <span>completeness unknown</span>;
  const pct = Math.round(Math.min(1, Math.max(0, value)) * 100);
  return (
    <span className="completeness">
      <progress max={100} value={pct} aria-label="Data completeness" />
      <span> {pct}%</span>
    </span>
  );
}
