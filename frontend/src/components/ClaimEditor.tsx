import { useState } from "react";
import type { Claim } from "../types";

interface Props {
  claims: Claim[];
  documentText: string;
  busy: boolean;
  maxClaimChars: number;
  onUpdate: (claimId: string, text: string) => Promise<void>;
  onDelete: (claimId: string) => Promise<void>;
  onAdd: (text: string) => Promise<void>;
  onCheck: () => void;
}

const ORIGIN_LABEL: Record<Claim["origin"], string> = {
  extracted: "Extracted",
  user_edited: "Edited by you",
  user_added: "Added by you",
};

function ClaimRow({ claim, documentText, busy, maxClaimChars, onUpdate, onDelete }: Omit<Props, "claims" | "onAdd" | "onCheck"> & { claim: Claim }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(claim.text);
  const span =
    claim.doc_start !== null && claim.doc_end !== null ? documentText.slice(claim.doc_start, claim.doc_end) : null;
  const inputId = `claim-edit-${claim.id}`;

  return (
    <li className="claim-row">
      {editing ? (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await onUpdate(claim.id, draft);
            setEditing(false);
          }}
        >
          <label htmlFor={inputId} className="visually-hidden">
            Edit claim {claim.position + 1}
          </label>
          <textarea id={inputId} value={draft} onChange={(e) => setDraft(e.target.value)} rows={2} maxLength={maxClaimChars} />
          <div className="row">
            <button type="submit" className="primary" disabled={busy || draft.trim().length < 10}>
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                setDraft(claim.text);
                setEditing(false);
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <p className="claim-text">{claim.text}</p>
          <p className="meta">
            <span className="tag">{ORIGIN_LABEL[claim.origin]}</span>
            {span && (
              <span>
                {" "}
                From the text: <q>{span}</q>
              </span>
            )}
          </p>
          <div className="row">
            <button type="button" onClick={() => setEditing(true)} disabled={busy} aria-label={`Edit claim: ${claim.text}`}>
              Edit
            </button>
            <button type="button" onClick={() => onDelete(claim.id)} disabled={busy} aria-label={`Delete claim: ${claim.text}`}>
              Delete
            </button>
          </div>
        </>
      )}
    </li>
  );
}

export function ClaimEditor(props: Props) {
  const { claims, busy, onAdd, onCheck, maxClaimChars } = props;
  const [newClaim, setNewClaim] = useState("");

  return (
    <section aria-labelledby="claims-heading" className="panel">
      <h2 id="claims-heading">2. Review the claims</h2>
      <p className="help">
        Each claim should state one checkable fact. Edit, delete or add claims before checking. Opinions and questions are skipped automatically.
      </p>
      {claims.length === 0 ? (
        <p className="notice">No checkable claims yet. Add one below.</p>
      ) : (
        <ol className="claim-list">
          {claims.map((c) => (
            <ClaimRow key={c.id} claim={c} {...props} />
          ))}
        </ol>
      )}
      <form
        className="add-claim"
        onSubmit={async (e) => {
          e.preventDefault();
          await onAdd(newClaim);
          setNewClaim("");
        }}
      >
        <label htmlFor="new-claim">Add a claim</label>
        <textarea id="new-claim" rows={2} value={newClaim} maxLength={maxClaimChars} onChange={(e) => setNewClaim(e.target.value)} />
        <button type="submit" disabled={busy || newClaim.trim().length < 10}>
          Add claim
        </button>
      </form>
      <div className="row">
        <button type="button" className="primary" onClick={onCheck} disabled={busy || claims.length === 0}>
          Check {claims.length} claim{claims.length === 1 ? "" : "s"} against evidence
        </button>
      </div>
    </section>
  );
}
