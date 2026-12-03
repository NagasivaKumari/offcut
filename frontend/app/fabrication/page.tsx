import { Suspense } from "react";
import FabricationStudio from "@/components/fabrication/FabricationStudio";
import { Loading } from "@/components/ui/States";

export const metadata = { title: "Fabrication Studio" };

export default function FabricationPage() {
  return (
    <Suspense fallback={<div className="page"><Loading label="Opening Fabrication Studio…" /></div>}>
      <FabricationStudio />
    </Suspense>
  );
}
