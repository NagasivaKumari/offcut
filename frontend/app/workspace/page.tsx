import { Suspense } from "react";
import { Loading } from "@/components/ui/States";
import Workspace from "@/components/workspace/Workspace";

export const metadata = { title: "Workspace" };

export default function WorkspacePage() {
  return (
    <Suspense fallback={<div className="page"><Loading label="Opening workspace…" /></div>}>
      <Workspace />
    </Suspense>
  );
}
