import type { Trail } from "@/lib/production/story";

/**
 * The history of the material this plan cut: original scrap, earlier plans and the remnants they saved, this plan, and what it leaves.
 * Built from saved remnant records only. Plans are not stored, so only plans that saved a remnant can appear.
 */
export default function ReuseTrail({ trails }: { trails: readonly Trail[] }) {
  if (trails.length === 0) return null;
  return (
    <div className="stack" data-testid="reuse-trail">
      {trails.map((t) => (
        <div key={t.piece_id}>
          <ol className="trail" aria-label={`Material history of ${t.piece_id}`}>
            {t.stages.map((s) => (
              <li key={s.key} className={`trail__stage trail__stage--${s.kind}`}>
                <strong>{s.title}</strong>
                {s.id && <span className="mono trail__id">{s.id}</span>}
                <span className="trail__detail">{s.detail}</span>
              </li>
            ))}
          </ol>
          {t.broken && (
            <p className="small warn-text">An earlier saved record for this material could not be found, so its history is shown only as far as it can be followed.</p>
          )}
        </div>
      ))}
    </div>
  );
}
