import { useState } from "react";
import { COVERAGE_LABEL, STANCE_ICON, STANCE_LABEL } from "../labels";
import type { Claim, FeedbackRating } from "../types";
import { EvidenceItem } from "./EvidenceItem";

interface Props {
  claim: Claim;
  index: number;
  onFeedback: (claim: Claim, rating: FeedbackRating, comment?: string) => Promise<void>;
}

const FEEDBACK: { rating: FeedbackRating; label: string }[] = [
  { rating: "helpful", label: "Helpful" },
  { rating: "wrong_stance", label: "Assessment looks wrong" },
  { rating: "bad_evidence", label: "Evidence not relevant" },
];

export function ClaimResult({ claim, index, onFeedback }: Props) {
  const a = claim.latest_assessment;
  const [sent, setSent] = useState<string | null>(null);
  const headingId = `claim-result-${claim.id}`;

  if (!a) {
    return (
      <article className="result" aria-labelledby={headingId}>
        <h3 id={headingId}>
          Claim {index + 1}: {claim.text}
        </h3>
        <p className="notice">Not checked yet (or edited since the last check).</p>
      </article>
    );
  }

  return (
    <article className={`result stance-${a.stance.toLowerCase()}`} aria-labelledby={headingId}>
      <h3 id={headingId}>
        Claim {index + 1}: {claim.text}
      </h3>
      <p className="stance">
        <span className="stance-icon" aria-hidden="true">
          {STANCE_ICON[a.stance]}
        </span>
        <strong>{STANCE_LABEL[a.stance]}</strong>
      </p>
      <p className="coverage">
        <span className="label">Evidence coverage:</span> {COVERAGE_LABEL[a.coverage]}
      </p>
      <p className="explanation">{a.explanation}</p>

      {a.evidence.length > 0 ? (
        <>
          <h4>Evidence passages ({a.evidence.length})</h4>
          <ol className="evidence-list">
            {a.evidence.map((e) => (
              <EvidenceItem key={e.passage_id} evidence={e} />
            ))}
          </ol>
        </>
      ) : (
        <p className="notice">No passage was relevant enough to show. This claim is unverified here; that is not the same as false.</p>
      )}

      <details>
        <summary>Limitations of this assessment</summary>
        <ul>
          {a.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
        <p className="meta">
          Explanation written by: {a.explanation_provider}. Retrieval: {a.retrieval_methods.join(", ")}.
        </p>
      </details>

      <div className="feedback" role="group" aria-label={`Feedback on claim ${index + 1}`}>
        {sent ? (
          <p role="status">Thanks — feedback recorded ({sent}).</p>
        ) : (
          FEEDBACK.map((f) => (
            <button
              key={f.rating}
              type="button"
              onClick={async () => {
                await onFeedback(claim, f.rating);
                setSent(f.label);
              }}
            >
              {f.label}
            </button>
          ))
        )}
      </div>
    </article>
  );
}
