import { useEffect, useRef, useState } from "react";
import { api } from "./api/client";
import { ClaimEditor } from "./components/ClaimEditor";
import { ClaimResult } from "./components/ClaimResult";
import { EvidenceDocuments } from "./components/EvidenceDocuments";
import { InputPanel } from "./components/InputPanel";
import { ReportSummary } from "./components/ReportSummary";
import { DEMO_TEXT } from "./demo";
import type { Analysis, AppConfig, Claim, EvidenceDocument, FeedbackRating, Report } from "./types";

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const reportRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.config().then(setConfig).catch(() => setError("Cannot reach the ProofCheck API. Is the backend running on port 8000?"));
  }, []);

  async function run<T>(label: string, fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setError(null);
    setStatus(label);
    try {
      return await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      return undefined;
    } finally {
      setBusy(false);
      setStatus("");
    }
  }

  const start = (fn: () => Promise<Analysis>) =>
    run("Extracting claims…", async () => {
      const a = await fn();
      setAnalysis(a);
      setReport(null);
    });

  const updateClaims = (fn: (claims: Claim[]) => Claim[]) => {
    setAnalysis((a) => (a ? { ...a, claims: fn(a.claims) } : a));
    setReport(null);
  };

  // The evidence changed, so earlier results no longer apply (the API clears them too).
  const updateDocuments = (fn: (docs: EvidenceDocument[]) => EvidenceDocument[]) => {
    setAnalysis((a) =>
      a ? { ...a, evidence_documents: fn(a.evidence_documents), claims: a.claims.map((c) => ({ ...c, latest_assessment: null })) } : a,
    );
    setReport(null);
  };

  const claims = analysis?.claims ?? [];

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="site-header">
        <h1>ProofCheck</h1>
        <p className="tagline">
          Checks individual factual claims against retrieved evidence and shows the passages. It is an evidence assessment, not a definitive fact-check, and it says
          so when evidence is missing or conflicting.
        </p>
        {config && (
          <ul className="status-list" aria-label="System configuration">
            <li>Claim extraction: {config.llm_active ? config.llm_provider : "local rules (no language model configured)"}</li>
            <li>Evidence: local corpus, {config.corpus_sources} sources / {config.corpus_passages} passages</li>
            <li>
              External search:{" "}
              {config.search_provider === "none" ? "not configured" : config.search_is_mock ? "MOCK fixtures (not live)" : config.search_provider}
            </li>
          </ul>
        )}
      </header>

      <main id="main">
        <div aria-live="polite" className="live">
          {status && <p className="status">{status}</p>}
        </div>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}

        <InputPanel
          config={config}
          busy={busy}
          demoText={DEMO_TEXT}
          onText={(t) => start(() => api.createFromText(t))}
          onFile={(f) => start(() => api.createFromFile(f))}
          onUrl={(u) => start(() => api.createFromUrl(u))}
        />

        {analysis && (
          <>
            {analysis.notices.length > 0 && (
              <ul className="notice-list" aria-label="Notices">
                {analysis.notices.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            )}
            <EvidenceDocuments
              documents={analysis.evidence_documents}
              config={config}
              busy={busy}
              onAdd={async (file) => {
                const d = await run("Reading the document…", () => api.addDocument(analysis.id, file));
                if (d) updateDocuments((ds) => [...ds, d]);
                return Boolean(d);
              }}
              onDelete={async (id) => {
                const ok = await run("Removing the document…", async () => {
                  await api.deleteDocument(analysis.id, id);
                  return true;
                });
                if (ok) updateDocuments((ds) => ds.filter((x) => x.id !== id));
              }}
            />
            <ClaimEditor
              claims={claims}
              documentText={analysis.document.text}
              busy={busy}
              maxClaimChars={config?.max_claim_chars ?? 500}
              onUpdate={async (id, text) => {
                const c = await run("Saving claim…", () => api.updateClaim(id, text));
                if (c) updateClaims((cs) => cs.map((x) => (x.id === id ? c : x)));
              }}
              onDelete={async (id) => {
                const ok = await run("Deleting claim…", async () => {
                  await api.deleteClaim(id);
                  return true;
                });
                if (ok) updateClaims((cs) => cs.filter((x) => x.id !== id));
              }}
              onAdd={async (text) => {
                const c = await run("Adding claim…", () => api.addClaim(analysis.id, text));
                if (c) updateClaims((cs) => [...cs, c]);
              }}
              onCheck={async () => {
                const r = await run("Retrieving evidence and assessing claims…", () => api.check(analysis.id));
                if (r) {
                  setReport(r);
                  setAnalysis((a) => (a ? { ...a, claims: r.claims } : a));
                  setTimeout(() => reportRef.current?.focus(), 0);
                }
              }}
            />
          </>
        )}

        {report && analysis && (
          <div ref={reportRef} tabIndex={-1} className="report">
            <ReportSummary report={report} />
            <section aria-label="Results for each claim">
              {report.claims.map((c, i) => (
                <ClaimResult
                  key={c.id}
                  claim={c}
                  index={i}
                  onFeedback={async (claim: Claim, rating: FeedbackRating) => {
                    await run("Sending feedback…", () =>
                      api.feedback({ analysis_id: analysis.id, claim_id: claim.id, assessment_id: claim.latest_assessment?.id, rating }),
                    );
                  }}
                />
              ))}
            </section>
          </div>
        )}
      </main>
      <footer className="site-footer">
        <p>
          ProofCheck does not detect all misinformation. Results depend on the sources it can search; "insufficient evidence" means unverified here, not false.
        </p>
      </footer>
    </>
  );
}
