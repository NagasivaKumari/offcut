"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ProjectStatusBadge, VerdictBadge } from "@/components/ui/Badge";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading } from "@/components/ui/States";
import { relative } from "@/lib/format";
import { useDesignById, useDesigns, useProjects } from "@/lib/hooks";
import { deriveStatus, type ProjectRecord } from "@/lib/storage/projectTypes";
import ProjectFabrication from "./ProjectFabrication";

function ProjectWithDesign({ project, designsError }: { project: ProjectRecord; designsError: string | null }) {
  const design = useDesignById(project.design_id);
  return <ProjectFabrication project={project} design={design} designsError={designsError} />;
}

export default function FabricationStudio() {
  const params = useSearchParams();
  const projects = useProjects();
  const designs = useDesigns();
  const id = params.get("project");

  if (projects.status === "loading") return <div className="page"><Loading /></div>;
  if (projects.status === "error") return <div className="page"><ErrorState message={projects.error} /></div>;

  const project = id ? projects.data.projects.find((p) => p.id === id) : undefined;
  if (project) {
    return <ProjectWithDesign project={project} designsError={designs.status === "error" ? designs.error : null} />;
  }

  const candidates = projects.data.projects.filter((p) => p.check?.result.placement);
  return (
    <div className="page">
      <PageHeader title="Fabrication Studio" description="Inspect cutting files at full scale, download them, and record what you have built." />
      {id && <p className="warn-text" role="alert">That project was not found. Choose another below.</p>}
      {candidates.length === 0 ? (
        <EmptyState icon="scissors" title="No project is ready for fabrication"
          message="Check a design against your scraps in the Workspace and save it as a project. It will appear here."
          action={{ label: "Open the Workspace", href: "/workspace" }} />
      ) : (
        <section className="panel">
          <h2 className="panel__title">Choose a project</h2>
          <ul className="choose-list">
            {candidates.map((p) => (
              <li key={p.id}>
                <Link href={`/fabrication?project=${p.id}`} className="choose">
                  <strong>{p.name}</strong>
                  <span className="row">
                    {p.check && <VerdictBadge verdict={p.check.result.verdict} />}
                    <ProjectStatusBadge status={deriveStatus(p)} />
                    <span className="muted small">updated {relative(p.updated_at)}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
