import type { Analysis, AppConfig, Claim, EvidenceDocument, FeedbackRating, Report } from "../types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { msg?: string }) => d.msg).join("; ");
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  config: () => request<AppConfig>("/config"),
  createFromText: (text: string) => request<Analysis>("/analyses", json("POST", { text })),
  createFromUrl: (url: string) => request<Analysis>("/analyses", json("POST", { url })),
  createFromFile: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Analysis>("/analyses/upload", { method: "POST", body: fd });
  },
  addDocument: (analysisId: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<EvidenceDocument>(`/analyses/${analysisId}/documents`, { method: "POST", body: fd });
  },
  deleteDocument: (analysisId: string, documentId: string) =>
    request<void>(`/analyses/${analysisId}/documents/${documentId}`, { method: "DELETE" }),
  addClaim: (analysisId: string, text: string) => request<Claim>(`/analyses/${analysisId}/claims`, json("POST", { text })),
  updateClaim: (claimId: string, text: string) => request<Claim>(`/claims/${claimId}`, json("PATCH", { text })),
  deleteClaim: (claimId: string) => request<void>(`/claims/${claimId}`, { method: "DELETE" }),
  check: (analysisId: string) => request<Report>(`/analyses/${analysisId}/check`, { method: "POST" }),
  sourceText: (sourceId: string) =>
    request<{ id: string; title: string; text: string }>(`/sources/${sourceId}/text`),
  feedback: (body: { analysis_id: string; claim_id?: string; assessment_id?: string; rating: FeedbackRating; comment?: string }) =>
    request<{ id: string }>("/feedback", json("POST", body)),
};
