import { X, Layers, CheckCircle2, TriangleAlert } from "lucide-react";
import { flags, Job, Tools } from "./types";
export default function Results({
  job,
  tools,
  poses,
  show,
  close,
}: {
  job: Job;
  tools: Tools;
  poses: string[];
  show: (poses: string[], marks: string[]) => void;
  close: () => void;
}) {
  return (
    <div className="results">
      <div className="row">
        <strong>Pose comparison</strong>
        <span className="spacer" />
        <button title="Close comparison" onClick={close}>
          <X />
        </button>
      </div>
      {job.campaign && (
        <div className="matrix ranking">
          <p>
            <strong>Vina ranking</strong> · {job.campaign.rankings.length}{" "}
            scored of {job.campaign.size}
          </p>
          {job.campaign.counts && (
            <small>
              {job.campaign.counts.tranches} tranches ·{" "}
              {job.campaign.counts.filtered} filtered ·{" "}
              {job.campaign.counts.duplicate} duplicate ·{" "}
              {job.campaign.counts.invalid} invalid
            </small>
          )}
          <div>
            <span>Rank</span>
            <span>Candidate</span>
            <span>kcal/mol</span>
            <span>Flags</span>
          </div>
          {job.campaign.rankings.map((r, i) => (
            <button
              key={r.ligand}
              className={poses.includes(r.sha) ? "active" : ""}
              onClick={() => show([r.sha], [])}
            >
              <span>{i + 1}</span>
              <span title={r.name}>{r.name}</span>
              <span>{r.score.toFixed(3)}</span>
              <span>{r.flags}</span>
            </button>
          ))}
          <small>
            Top poses only. Lower Vina scores rank first. Unscreened rows have
            no prediction.
          </small>
        </div>
      )}
      {job.comparisons.map((c) => {
        const pair = job.results.filter(
          (r) => r.ligand === c.ligand && [c.a, c.b].includes(r.engine),
        );
        return (
          <button
            className="compare"
            key={c.ligand + c.a + c.b}
            onClick={() =>
              show(
                pair.map((r) => r.poses[0].sha),
                [],
              )
            }
          >
            <Layers />
            {pair[0].name} · {c.a} + {c.b} · {c.rmsd.toFixed(2)} Å RMSD
          </button>
        );
      })}
      {job.results.map((r) => (
        <section key={r.engine + r.ligand}>
          <div className="row">
            <b>
              {r.name} / {tools[r.engine]?.name}
            </b>
            <span className="spacer" />
            <small>
              {r.seconds.toFixed(2)} s{" "}
              {r.peakMiB ? "· " + r.peakMiB + " MiB" : ""}
            </small>
          </div>
          {r.error ? (
            <p>{r.error}</p>
          ) : (
            <div className="matrix">
              <div>
                <span>Pose</span>
                <span>{r.unit}</span>
                <span>Crystal RMSD</span>
                <span>Flags</span>
              </div>
              {r.poses.map((p, i) => (
                <button
                  className={poses.includes(p.sha) ? "active" : ""}
                  key={i}
                  onClick={() => show([p.sha], Object.keys(p.contacts))}
                >
                  <span>#{i + 1}</span>
                  <span>{p.score.toFixed(3)}</span>
                  <span>{p.rmsd == null ? "—" : p.rmsd.toFixed(2) + " Å"}</span>
                  <span>
                    {flags(p) ? <TriangleAlert /> : <CheckCircle2 />} {flags(p)}
                  </span>
                </button>
              ))}
              {r.poses
                .filter((p) => poses.includes(p.sha))
                .map((p) => (
                  <section key={p.sha}>
                    <p>
                      {p.clashes} clashes · {p.bonds} bond flags · {p.overlaps}{" "}
                      internal overlaps. Nearest contact {p.nearest.toFixed(2)}{" "}
                      Å.
                      <br />
                      {Object.entries(p.contacts)
                        .map(([k, v]) => k + " " + v + " Å")
                        .join(" · ")}
                    </p>
                    {p.validation && (
                      <details>
                        <summary>
                          PoseBusters ·{" "}
                          {
                            Object.values(p.validation).filter(
                              (v) => v === false,
                            ).length
                          }{" "}
                          failed checks
                        </summary>
                        {Object.entries(p.validation).map(([k, v]) => (
                          <small key={k}>
                            {v === null ? "N/A" : v ? "Pass" : "Flag"} ·{" "}
                            {k.replaceAll("_", " ")}
                          </small>
                        ))}
                      </details>
                    )}
                  </section>
                ))}
            </div>
          )}
        </section>
      ))}
      <small>
        Top-pose overlays share the receptor frame. Scores use different scales.
        Geometry checks are partial and cannot establish binding.
      </small>
    </div>
  );
}
