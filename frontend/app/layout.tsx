import type { Metadata } from "next";
import AppShell from "@/components/shell/AppShell";
import { OffcutProvider } from "@/lib/data/OffcutProvider";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Offcut — Useful designs. Unexpected second lives.",
    template: "%s · Offcut",
  },
  description:
    "Material-first design and fabrication: start from the scraps you have, check what fits, and cut it. Experimental prototype.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <OffcutProvider>
          <AppShell>{children}</AppShell>
        </OffcutProvider>
      </body>
    </html>
  );
}
