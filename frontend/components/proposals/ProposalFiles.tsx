"use client";

import { useEffect, useState } from "react";
import SvgViewer from "@/components/geometry/SvgViewer";
import Icon from "@/components/ui/Icon";
import { ErrorState, Loading, Notice } from "@/components/ui/States";
import { ApiError, getSheetSvg, type PlanRequest, type SheetInfo } from "@/lib/api";

type Svg = { status: "loading" } | { status: "error"; error: string } | { status: "ready"; svg: string };

function downloadSvg(svg: string, filename: string) {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Cutting sheets for an accepted proposal. The server regenerates and revalidates the layout for every request. */
export default function ProposalFiles({ request, sheets }: { request: PlanRequest; sheets: SheetInfo[] }) {
  const [active, setActive] = useState(sheets[0]?.index ?? 0);
  const [svg, setSvg] = useState<Svg>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setSvg({ status: "loading" });
    getSheetSvg(request, active).then(
      (text) => alive && setSvg({ status: "ready", svg: text }),
      (e: unknown) => alive && setSvg({ status: "error", error: e instanceof ApiError ? e.message : "The cutting sheet could not be built." }),
    );
    return () => {
      alive = false;
    };
  }, [request, active, attempt]);

  if (sheets.length === 0) return <Notice tone="warn">No part was placed, so there is no cutting sheet.</Notice>;

  return (
    <div className="proposal-files">
      {sheets.length > 1 && (
        <div className="row" role="group" aria-label="Choose a sheet">
          {sheets.map((s) => (
            <button key={s.index} type="button" className={`btn btn--sm ${s.index === active ? "btn--primary" : "btn--secondary"}`}
              aria-pressed={s.index === active} onClick={() => setActive(s.index)}>
              Sheet {s.index + 1}: {s.material_name}
            </button>
          ))}
        </div>
      )}
      {svg.status === "loading" && <Loading label="Building the cutting sheet…" />}
      {svg.status === "error" && <ErrorState title="No cutting sheet" message={svg.error} onRetry={() => setAttempt((a) => a + 1)} />}
      {svg.status === "ready" && (
        <>
          <SvgViewer svg={svg.svg} label={`Cutting sheet ${active + 1}`} />
          <div className="downloads">
            {sheets.map((s) => (
              <button key={s.index} type="button" className="btn btn--secondary"
                onClick={() => {
                  void getSheetSvg(request, s.index).then(
                    (text) => downloadSvg(text, `offcut_proposal_sheet_${s.index + 1}.svg`),
                    () => undefined,
                  );
                }}>
                <Icon name="download" /> Cutting sheet {s.index + 1} (SVG, 1 unit = 1 mm)
              </button>
            ))}
          </div>
          <p className="hint">Generated only from the validated layout. Print at 100 % and check the 50 mm calibration line before cutting.</p>
        </>
      )}
    </div>
  );
}
