import { useRef, useState } from "react";
import type { AppConfig, EvidenceDocument } from "../types";

interface Props {
  documents: EvidenceDocument[];
  config: AppConfig | null;
  busy: boolean;
  onAdd: (file: File) => Promise<boolean>;
  onDelete: (documentId: string) => Promise<void>;
}

export function EvidenceDocuments({ documents, config, busy, onAdd, onDelete }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const max = config?.max_evidence_documents ?? 5;
  const full = documents.length >= max;

  return (
    <section aria-labelledby="documents-heading" className="panel">
      <h2 id="documents-heading">Add a document as evidence (optional)</h2>
      <p className="help">
        Check the claims against your own document, such as a report or an article. ProofCheck searches it and quotes the matching passages.
        “Supported” then means that your document says so, not that it is true.
      </p>
      {documents.length > 0 && (
        <>
          <ul className="document-list" aria-label="Documents used as evidence">
            {documents.map((d) => (
              <li key={d.id}>
                <span>
                  <strong>{d.title}</strong>{" "}
                  <span className="meta">
                    {d.char_count.toLocaleString()} characters, {d.passage_count} passage{d.passage_count === 1 ? "" : "s"}
                  </span>
                </span>
                <button type="button" onClick={() => onDelete(d.id)} disabled={busy} aria-label={`Remove document: ${d.title}`}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <p className="notice">
            Claims will be checked only against {documents.length === 1 ? "this document" : "these documents"}. The built-in sources are not used.
          </p>
        </>
      )}
      {full ? (
        <p className="help">You can add up to {max} documents. Remove one to add another.</p>
      ) : (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (file && (await onAdd(file))) {
              setFile(null);
              if (input.current) input.current.value = "";
            }
          }}
        >
          <label htmlFor="evidence-file">Evidence document (plain text, Markdown or HTML)</label>
          <input
            id="evidence-file"
            ref={input}
            type="file"
            accept=".txt,.md,.html,.htm,text/plain,text/markdown,text/html"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <p className="help">
            Up to {(config?.max_text_chars ?? 50000).toLocaleString()} characters. It is stored with this analysis and not used for any other.
          </p>
          <button type="submit" disabled={busy || !file}>
            Add document
          </button>
        </form>
      )}
    </section>
  );
}
