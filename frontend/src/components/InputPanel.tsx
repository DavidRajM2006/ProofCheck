import { useState } from "react";
import type { AppConfig } from "../types";

type Mode = "text" | "file" | "url";

interface Props {
  config: AppConfig | null;
  busy: boolean;
  onText: (text: string) => void;
  onFile: (file: File) => void;
  onUrl: (url: string) => void;
  demoText: string;
}

export function InputPanel({ config, busy, onText, onFile, onUrl, demoText }: Props) {
  const [mode, setMode] = useState<Mode>("text");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const max = config?.max_text_chars ?? 50000;

  const tabs: { id: Mode; label: string }[] = [
    { id: "text", label: "Paste text" },
    { id: "file", label: "Upload file" },
    { id: "url", label: "Article URL" },
  ];

  return (
    <section aria-labelledby="input-heading" className="panel">
      <h2 id="input-heading">1. Text to analyse</h2>
      <div role="tablist" aria-label="Input method" className="tabs">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={mode === t.id}
            aria-controls={`panel-${t.id}`}
            className={mode === t.id ? "tab active" : "tab"}
            onClick={() => setMode(t.id)}
            type="button"
          >
            {t.label}
          </button>
        ))}
      </div>

      {mode === "text" && (
        <form
          id="panel-text"
          role="tabpanel"
          aria-labelledby="tab-text"
          onSubmit={(e) => {
            e.preventDefault();
            onText(text);
          }}
        >
          <label htmlFor="input-text">Paste an article or message</label>
          <textarea
            id="input-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={8}
            maxLength={max}
            aria-describedby="input-text-help"
          />
          <p id="input-text-help" className="help">
            {text.length.toLocaleString()} / {max.toLocaleString()} characters. Text is stored with the analysis.
          </p>
          <div className="row">
            <button type="submit" className="primary" disabled={busy || !text.trim()}>
              Extract claims
            </button>
            <button type="button" onClick={() => setText(demoText)} disabled={busy}>
              Load demo text
            </button>
          </div>
        </form>
      )}

      {mode === "file" && (
        <form
          id="panel-file"
          role="tabpanel"
          aria-labelledby="tab-file"
          onSubmit={(e) => {
            e.preventDefault();
            if (file) onFile(file);
          }}
        >
          <label htmlFor="input-file">Plain text, Markdown or HTML file</label>
          <input
            id="input-file"
            type="file"
            accept=".txt,.md,.html,.htm,text/plain,text/markdown,text/html"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <p className="help">
            Up to {Math.round((config?.max_upload_bytes ?? 1e6) / 1000)} KB. HTML is converted to plain text; scripts and markup are discarded.
          </p>
          <button type="submit" className="primary" disabled={busy || !file}>
            Extract claims
          </button>
        </form>
      )}

      {mode === "url" && (
        <form
          id="panel-url"
          role="tabpanel"
          aria-labelledby="tab-url"
          onSubmit={(e) => {
            e.preventDefault();
            onUrl(url);
          }}
        >
          {config && !config.url_fetch_enabled ? (
            <p className="notice">
              URL ingestion is turned off on this server (set <code>URL_FETCH_ENABLED=true</code> to enable). Paste the article text instead.
            </p>
          ) : (
            <>
              <label htmlFor="input-url">Public article URL (http or https)</label>
              <input id="input-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
              <p className="help">Only publicly reachable pages are fetched; private and local addresses are blocked. If a page cannot be read, paste its text instead.</p>
              <button type="submit" className="primary" disabled={busy || !url.trim()}>
                Fetch and extract claims
              </button>
            </>
          )}
        </form>
      )}
    </section>
  );
}
