import { useState } from "react";
import { api } from "../api/client";
import { PASSAGE_STANCE_LABEL } from "../labels";
import type { Evidence } from "../types";

function safeHttpUrl(url: string | null): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

function originLabel(e: Evidence): string {
  const s = e.source;
  if (s.origin === "mock_search") return "Mock search fixture — not a live web result";
  if (s.origin === "dataset") return `Dataset: ${s.dataset_name ?? "?"}${s.dataset_split ? ` (${s.dataset_split})` : ""}`;
  if (s.origin === "user_document") return "Document you added";
  if (s.origin === "local_corpus") return "Local evidence corpus";
  return s.origin;
}

export function EvidenceItem({ evidence }: { evidence: Evidence }) {
  const { source: s } = evidence;
  const [fullText, setFullText] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const href = safeHttpUrl(s.url);
  const before = evidence.passage_text.slice(0, evidence.quote_start);
  const after = evidence.passage_text.slice(evidence.quote_end);

  return (
    <li className={`evidence evidence-${evidence.passage_stance}`}>
      <p className="evidence-stance">
        <span className="tag">{PASSAGE_STANCE_LABEL[evidence.passage_stance]}</span>
      </p>
      <blockquote cite={href ?? undefined}>
        {before && <span className="context">{before}</span>}
        <mark>{evidence.quote}</mark>
        {after && <span className="context">{after}</span>}
      </blockquote>
      <p className="why">{evidence.why_relevant}</p>
      <dl className="source-meta">
        <dt>Source</dt>
        <dd>{s.title}</dd>
        <dt>Publisher / domain</dt>
        <dd>
          {s.publisher ?? "Unknown publisher"}
          {s.domain ? ` · ${s.domain}` : ""}
        </dd>
        <dt>Published</dt>
        <dd>{s.published_date ?? "Date unknown"}</dd>
        <dt>Link</dt>
        <dd>
          {href ? (
            <a href={href} target="_blank" rel="noopener noreferrer nofollow">
              {href}
            </a>
          ) : s.origin === "user_document" ? (
            "Uploaded file"
          ) : s.is_synthetic ? (
            "No public URL (synthetic demo document)"
          ) : (
            "No URL recorded"
          )}
        </dd>
        <dt>Provenance</dt>
        <dd>
          {originLabel(evidence)}
          {s.licence ? ` · Licence: ${s.licence}` : ""}
          {s.is_synthetic ? " · Synthetic" : ""}
        </dd>
        <dt>Retrieved by</dt>
        <dd>{evidence.retrieval_method}</dd>
      </dl>
      <button
        type="button"
        className="link-button"
        onClick={async () => {
          try {
            setFullText((await api.sourceText(s.id)).text);
          } catch (err) {
            setLoadError(err instanceof Error ? err.message : "Could not load source text");
          }
        }}
      >
        View the stored source text
      </button>
      {loadError && <p role="alert">{loadError}</p>}
      {fullText && (
        <pre className="source-text" tabIndex={0} aria-label={`Stored text of ${s.title}`}>
          {fullText}
        </pre>
      )}
    </li>
  );
}
