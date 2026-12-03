import type { Severity, Verdict } from "@/lib/api";
import { STATUS_LABEL, type ProjectStatus } from "@/lib/storage/projectTypes";
import Icon, { type IconName } from "./Icon";

export type Tone = "neutral" | "accent" | "ok" | "warn" | "danger";

export function Badge({ tone = "neutral", icon, children }: { tone?: Tone; icon?: IconName; children: React.ReactNode }) {
  return (
    <span className={`badge badge--${tone}`}>
      {icon && <Icon name={icon} size={13} />}
      {children}
    </span>
  );
}

/** Feature maturity label. Accepts the backend's lower-case status too. */
export function FeatureStatus({ status }: { status: string }) {
  const s = status.charAt(0).toUpperCase() + status.slice(1).toLowerCase();
  const tone: Tone = s === "Implemented" ? "ok" : s === "Experimental" ? "warn" : "neutral";
  return <Badge tone={tone}>{s}</Badge>;
}

const PROJECT_TONE: Record<ProjectStatus, Tone> = {
  draft: "neutral",
  material_selected: "neutral",
  checked: "warn",
  ready: "accent",
  in_progress: "accent",
  completed: "ok",
};

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  return <Badge tone={PROJECT_TONE[status]}>{STATUS_LABEL[status]}</Badge>;
}

export const VERDICT_META: Record<Verdict, { label: string; tone: Tone; icon: IconName }> = {
  compatible: { label: "Compatible", tone: "ok", icon: "check" },
  compatible_with_warnings: { label: "Compatible, with warnings", tone: "ok", icon: "check" },
  partially_compatible: { label: "Partially compatible", tone: "warn", icon: "alert" },
  incompatible: { label: "Not compatible", tone: "danger", icon: "x" },
  needs_information: { label: "More information needed", tone: "neutral", icon: "info" },
};

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const m = VERDICT_META[verdict];
  return <Badge tone={m.tone} icon={m.icon}>{m.label}</Badge>;
}

export const SEVERITY_META: Record<Severity, { label: string; icon: IconName }> = {
  info: { label: "Note", icon: "info" },
  warning: { label: "Warning", icon: "alert" },
  error: { label: "Problem", icon: "x" },
};
