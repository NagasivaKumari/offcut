"use client";

import ProposalChecker from "@/components/proposals/ProposalChecker";
import { FeatureStatus } from "@/components/ui/Badge";
import PageHeader from "@/components/ui/PageHeader";

export default function ProposalsPage() {
  return (
    <div className="page">
      <PageHeader
        title="Check Proposals"
        description="Bring a design proposal from anywhere. Offcut compiles it, checks it against your material and shows exactly why it passes or fails."
        actions={<FeatureStatus status="experimental" />}
      />
      <ProposalChecker />
    </div>
  );
}
