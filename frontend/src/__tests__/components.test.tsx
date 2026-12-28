import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ClaimEditor } from "../components/ClaimEditor";
import { ClaimResult } from "../components/ClaimResult";
import { ReportSummary } from "../components/ReportSummary";
import type { Assessment, Claim, Evidence, Report } from "../types";

const source = {
  id: "s1",
  origin: "local_corpus",
  title: "Lake Verdan survey (1998)",
  publisher: "Demo Survey Office A (synthetic)",
  domain: "demo-survey-a.proofcheck.local",
  url: null,
  published_date: "1998-06-01",
  retrieved_at: "2026-12-01T00:00:00Z",
  dataset_name: "proofcheck-demo-corpus",
  dataset_split: "demo",
  licence: "CC0-1.0",
  provenance_note: "synthetic",
  search_provider: null,
  is_synthetic: true,
};

const passage = "Lake Verdan is fictional. Lake Verdan has a maximum depth of 112 metres.";
const evidence = (over: Partial<Evidence> = {}): Evidence => ({
  passage_id: "p1",
  rank: 1,
  retrieval_method: "bm25_local",
  retrieval_score: 3.2,
  relevance: 0.9,
  passage_stance: "supports",
  quote: "Lake Verdan has a maximum depth of 112 metres.",
  quote_start: 26,
  quote_end: passage.length,
  passage_text: passage,
  why_relevant: "Covers the claim's key terms.",
  source,
  ...over,
});

const assessment = (over: Partial<Assessment> = {}): Assessment => ({
  id: "a1",
  claim_text_snapshot: "Lake Verdan has a maximum depth of 112 metres.",
  stance: "MIXED",
  is_abstention: true,
  coverage: "moderate",
  explanation: "Retrieved sources disagree.",
  explanation_provider: "local-rules",
  retrieval_methods: ["bm25_local"],
  limitations: ["Sources disagree; ProofCheck does not decide which source is right."],
  signals: {},
  created_at: "2026-12-01T00:00:00Z",
  evidence: [
    evidence(),
    evidence({
      passage_id: "p2",
      passage_stance: "refutes",
      quote: "Lake Verdan has a maximum depth of 87 metres.",
      passage_text: "Lake Verdan has a maximum depth of 87 metres.",
      quote_start: 0,
      quote_end: 45,
      source: { ...source, id: "s2", title: "Lake Verdan survey (2021)", url: "https://example.org/survey" },
    }),
  ],
  ...over,
});

const claim = (over: Partial<Claim> = {}): Claim => ({
  id: "c1",
  position: 0,
  text: "Lake Verdan has a maximum depth of 112 metres.",
  extracted_text: "Lake Verdan has a maximum depth of 112 metres.",
  origin: "extracted",
  doc_start: 0,
  doc_end: 46,
  latest_assessment: assessment(),
  ...over,
});

describe("ClaimResult", () => {
  it("shows stance in words, coverage, exact quotes and source metadata", () => {
    render(<ClaimResult claim={claim()} index={0} onFeedback={vi.fn()} />);
    expect(screen.getByText("Conflicting evidence — no conclusion")).toBeInTheDocument();
    expect(screen.getByText(/Moderate: two independent sources/)).toBeInTheDocument();
    const marks = document.querySelectorAll("mark");
    expect(marks[0].textContent).toBe("Lake Verdan has a maximum depth of 112 metres.");
    expect(marks[1].textContent).toBe("Lake Verdan has a maximum depth of 87 metres.");
    expect(screen.getByText("Agrees with claim")).toBeInTheDocument();
    expect(screen.getByText("Contradicts claim")).toBeInTheDocument();
    expect(screen.getAllByText("1998-06-01").length).toBeGreaterThan(0);
    expect(screen.getByText("No public URL (synthetic demo document)")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "https://example.org/survey" });
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("never renders a numeric probability", () => {
    const { container } = render(<ClaimResult claim={claim()} index={0} onFeedback={vi.fn()} />);
    expect(container.textContent).not.toMatch(/\d+\s?%/);
    expect(container.textContent?.toLowerCase()).not.toContain("confidence");
  });

  it("explains abstention without implying falsehood", () => {
    const c = claim({ latest_assessment: assessment({ stance: "INSUFFICIENT", coverage: "none", evidence: [] }) });
    render(<ClaimResult claim={c} index={0} onFeedback={vi.fn()} />);
    expect(screen.getByText("Insufficient evidence — unverified")).toBeInTheDocument();
    expect(screen.getByText(/not the same as false/)).toBeInTheDocument();
  });

  it("refuses to render non-http links", () => {
    const bad = assessment({ evidence: [evidence({ source: { ...source, url: "javascript:alert(1)", is_synthetic: false } })] });
    render(<ClaimResult claim={claim({ latest_assessment: bad })} index={0} onFeedback={vi.fn()} />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("No URL recorded")).toBeInTheDocument();
  });

  it("sends feedback", async () => {
    const onFeedback = vi.fn().mockResolvedValue(undefined);
    render(<ClaimResult claim={claim()} index={0} onFeedback={onFeedback} />);
    await userEvent.click(screen.getByRole("button", { name: "Helpful" }));
    expect(onFeedback).toHaveBeenCalledWith(expect.objectContaining({ id: "c1" }), "helpful");
    expect(await screen.findByRole("status")).toHaveTextContent("feedback recorded");
  });
});

describe("ClaimEditor", () => {
  const setup = () => {
    const props = {
      claims: [claim({ latest_assessment: null })],
      documentText: "Lake Verdan has a maximum depth of 112 metres. Other text.",
      busy: false,
      maxClaimChars: 500,
      onUpdate: vi.fn().mockResolvedValue(undefined),
      onDelete: vi.fn().mockResolvedValue(undefined),
      onAdd: vi.fn().mockResolvedValue(undefined),
      onCheck: vi.fn(),
    };
    render(<ClaimEditor {...props} />);
    return props;
  };

  it("shows where each claim came from in the text", () => {
    setup();
    expect(document.querySelector("q")?.textContent).toBe("Lake Verdan has a maximum depth of 112 metres.");
  });

  it("edits, deletes and adds claims", async () => {
    const p = setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /^Edit claim/ }));
    const box = screen.getByLabelText("Edit claim 1");
    await user.clear(box);
    await user.type(box, "Lake Verdan has a maximum depth of 87 metres.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(p.onUpdate).toHaveBeenCalledWith("c1", "Lake Verdan has a maximum depth of 87 metres.");

    await user.click(screen.getByRole("button", { name: /^Delete claim/ }));
    expect(p.onDelete).toHaveBeenCalledWith("c1");

    await user.type(screen.getByLabelText("Add a claim"), "Mars has two small moons.");
    await user.click(screen.getByRole("button", { name: "Add claim" }));
    expect(p.onAdd).toHaveBeenCalledWith("Mars has two small moons.");

    await user.click(screen.getByRole("button", { name: /Check 1 claim against evidence/ }));
    expect(p.onCheck).toHaveBeenCalled();
  });
});

describe("ReportSummary", () => {
  it("summarises per claim without an overall true/false label", () => {
    const report: Report = {
      analysis_id: "x",
      status: "checked",
      claim_count: 4,
      assessed_count: 4,
      stance_counts: { SUPPORTS: 2, REFUTES: 1, MIXED: 0, INSUFFICIENT: 1 },
      coverage_counts: { none: 1, weak: 0, limited: 1, moderate: 2, strong: 0 },
      abstention_count: 1,
      sources_cited: 3,
      summary: "4 of 4 claim(s) were checked. This is a claim-by-claim evidence assessment, not a verdict on the whole text.",
      limitations: ["Evidence is limited to the indexed local corpus."],
      claims: [],
    };
    render(<ReportSummary report={report} />);
    const table = screen.getByRole("table");
    expect(within(table).getByRole("row", { name: /Supported 2/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Insufficient evidence 1/ })).toBeInTheDocument();
    const text = document.body.textContent!.toLowerCase();
    expect(text).not.toMatch(/\bfake\b|\bthis article is (true|false)\b/);
    expect(text).toContain("not a verdict on the whole text");
  });
});
