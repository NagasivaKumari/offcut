"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import Icon, { type IconName } from "@/components/ui/Icon";
import { useOffcut } from "@/lib/data/OffcutProvider";
import { useBackendHealth } from "@/lib/hooks";

const NAV: { href: string; label: string; icon: IconName }[] = [
  { href: "/", label: "Overview", icon: "home" },
  { href: "/scraps", label: "My Scraps", icon: "layers" },
  { href: "/designs", label: "Discover Designs", icon: "grid" },
  { href: "/proposals", label: "Check Proposals", icon: "search" },
  { href: "/production", label: "Production Plan", icon: "box" },
  { href: "/workspace", label: "Workspace", icon: "ruler" },
  { href: "/projects", label: "Projects", icon: "folder" },
  { href: "/fabrication", label: "Fabrication Studio", icon: "scissors" },
  { href: "/settings", label: "Settings", icon: "settings" },
];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function Brand() {
  return (
    <Link href="/" className="brand">
      <span className="brand__mark" aria-hidden="true" />
      <span>
        Offcut
        <small>Useful designs. Unexpected second lives.</small>
      </span>
    </Link>
  );
}

function NavList({ pathname }: { pathname: string }) {
  return (
    <ul className="nav-list">
      {NAV.map((item) => {
        const active = isActive(pathname, item.href);
        return (
          <li key={item.href}>
            <Link href={item.href} className={`nav-item ${active ? "is-active" : ""}`} aria-current={active ? "page" : undefined}>
              <Icon name={item.icon} />
              {item.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function EngineStatus() {
  const up = useBackendHealth();
  const label = up === null ? "Checking engine…" : up ? "Engine online" : "Engine offline";
  return (
    <div className={`engine engine--${up === null ? "unknown" : up ? "up" : "down"}`} role="status" aria-live="polite">
      <span className="engine__dot" aria-hidden="true" />
      {label}
    </div>
  );
}

function StorageBanner() {
  const { state } = useOffcut();
  if (state.status !== "error") return null;
  return (
    <div className="banner banner--danger" role="alert">
      <Icon name="alert" size={16} /> {state.error} Your data cannot be loaded or saved until this is resolved.
    </div>
  );
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [drawer, setDrawer] = useState(false);

  useEffect(() => setDrawer(false), [pathname]);
  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);

  return (
    <div className="shell">
      <a href="#main" className="skip-link">Skip to content</a>

      <aside className="sidebar" aria-label="Sidebar">
        <Brand />
        <nav aria-label="Main"><NavList pathname={pathname} /></nav>
        <div className="sidebar__foot">
          <EngineStatus />
          <p>Experimental prototype. Physical performance unverified.</p>
        </div>
      </aside>

      <header className="topbar">
        <Brand />
        <button
          type="button"
          className="icon-btn"
          aria-label={drawer ? "Close navigation" : "Open navigation"}
          aria-expanded={drawer}
          aria-controls="mobile-nav"
          onClick={() => setDrawer((d) => !d)}
        >
          <Icon name={drawer ? "x" : "menu"} size={22} />
        </button>
      </header>

      {drawer && <div className="drawer-backdrop" onClick={() => setDrawer(false)} aria-hidden="true" />}
      <nav id="mobile-nav" aria-label="Mobile" className={`drawer ${drawer ? "is-open" : ""}`} hidden={!drawer}>
        <NavList pathname={pathname} />
        <div className="sidebar__foot"><EngineStatus /></div>
      </nav>

      <main id="main" className="main" tabIndex={-1}>
        <StorageBanner />
        {children}
      </main>
    </div>
  );
}
