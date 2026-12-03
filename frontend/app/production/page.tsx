"use client";

import ProductionPlanner from "@/components/production/ProductionPlanner";
import { FeatureStatus } from "@/components/ui/Badge";
import PageHeader from "@/components/ui/PageHeader";

export default function ProductionPage() {
  return (
    <div className="page">
      <PageHeader
        title="Production Plan"
        description="Plan several verified designs on the stock you have without using any material twice, see exactly what is left, and keep the leftovers as traceable stock for the next plan."
        actions={<FeatureStatus status="experimental" />}
      />
      <ProductionPlanner />
    </div>
  );
}
