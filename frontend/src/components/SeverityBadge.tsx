const SEVERITY_LABELS: Record<string, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  info: "Info",
};

interface Props {
  severity: string;
}

/** Presentational only — always paired with a text label (never a bare
 * color swatch), per STD's UI Accessibility Testing note that severity
 * indicators must not be the only signal for color-blind users. */
export function SeverityBadge({ severity }: Props) {
  return (
    <span className={`badge badge-severity-${severity}`}>
      {SEVERITY_LABELS[severity] ?? severity}
    </span>
  );
}