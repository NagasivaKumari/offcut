import Link from "next/link";
import Icon, { type IconName } from "./Icon";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="state" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({ title = "Something went wrong", message, onRetry }: { title?: string; message: string; onRetry?: () => void }) {
  return (
    <div className="state state--error" role="alert">
      <Icon name="alert" size={22} />
      <div>
        <strong>{title}</strong>
        <p>{message}</p>
        {onRetry && (
          <button type="button" className="btn btn--secondary btn--sm" onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}

interface EmptyProps {
  icon: IconName;
  title: string;
  message: string;
  action?: { label: string; href?: string; onClick?: () => void };
}

export function EmptyState({ icon, title, message, action }: EmptyProps) {
  return (
    <div className="empty">
      <span className="empty__icon"><Icon name={icon} size={24} /></span>
      <h3>{title}</h3>
      <p>{message}</p>
      {action && (action.href ? (
        <Link href={action.href} className="btn btn--primary">{action.label}</Link>
      ) : (
        <button type="button" className="btn btn--primary" onClick={action.onClick}>{action.label}</button>
      ))}
    </div>
  );
}

export function Notice({ tone = "neutral", title, children }: { tone?: "neutral" | "warn" | "danger" | "ok"; title?: string; children: React.ReactNode }) {
  const icon: IconName = tone === "ok" ? "check" : tone === "neutral" ? "info" : "alert";
  return (
    <div className={`notice notice--${tone}`} role="note">
      <Icon name={icon} size={16} />
      <div>
        {title && <strong>{title} </strong>}
        {children}
      </div>
    </div>
  );
}
