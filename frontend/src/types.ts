export type Stance = "SUPPORTS" | "REFUTES" | "MIXED" | "INSUFFICIENT";
export type Coverage = "none" | "weak" | "limited" | "moderate" | "strong";

export interface Source {
  id: string;
  origin: string;
  title: string;
  publisher: string | null;
  domain: string | null;
  url: string | null;
  published_date: string | null;
  retrieved_at: string;
  dataset_name: string | null;
  dataset_split: string | null;
  licence: string | null;
  provenance_note: string | null;
  search_provider: string | null;
  is_synthetic: boolean;
}

export interface Evidence {
  passage_id: string;
  rank: number;
  retrieval_method: string;
  retrieval_score: number;
  relevance: number;
  passage_stance: "supports" | "refutes" | "neutral";
  quote: string;
  quote_start: number;
  quote_end: number;
  passage_text: string;
  why_relevant: string;
  source: Source;
}

export interface Assessment {
  id: string;
  claim_text_snapshot: string;
  stance: Stance;
  is_abstention: boolean;
  coverage: Coverage;
  explanation: string;
  explanation_provider: string;
  retrieval_methods: string[];
  limitations: string[];
  signals: Record<string, unknown>;
  created_at: string;
  evidence: Evidence[];
}

export interface Claim {
  id: string;
  position: number;
  text: string;
  extracted_text: string | null;
  origin: "extracted" | "user_added" | "user_edited";
  doc_start: number | null;
  doc_end: number | null;
  latest_assessment: Assessment | null;
}

export interface EvidenceDocument {
  id: string;
  title: string;
  char_count: number;
  passage_count: number;
}

export interface Analysis {
  id: string;
  title: string | null;
  status: string;
  extraction_provider: string;
  created_at: string;
  document: { input_type: string; source_url: string | null; final_url: string | null; filename: string | null; text: string; char_count: number };
  claims: Claim[];
  evidence_documents: EvidenceDocument[];
  notices: string[];
}

export interface Report {
  analysis_id: string;
  status: string;
  claim_count: number;
  assessed_count: number;
  stance_counts: Record<Stance, number>;
  coverage_counts: Record<Coverage, number>;
  abstention_count: number;
  sources_cited: number;
  summary: string;
  limitations: string[];
  claims: Claim[];
}

export interface AppConfig {
  llm_provider: string;
  llm_active: boolean;
  search_provider: string;
  search_is_mock: boolean;
  url_fetch_enabled: boolean;
  max_text_chars: number;
  max_upload_bytes: number;
  max_claims: number;
  max_claim_chars: number;
  max_evidence_documents: number;
  corpus_sources: number;
  corpus_passages: number;
}

export type FeedbackRating = "helpful" | "not_helpful" | "wrong_stance" | "bad_evidence" | "missed_claim" | "other";
