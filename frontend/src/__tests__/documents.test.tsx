import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { EvidenceDocuments } from "../components/EvidenceDocuments";
import type { AppConfig, EvidenceDocument } from "../types";

const doc = (id: string): EvidenceDocument => ({ id, title: `report-${id}.txt`, char_count: 1200, passage_count: 4 });
const config = { max_evidence_documents: 2, max_text_chars: 50000 } as AppConfig;

const setup = (documents: EvidenceDocument[] = [], added = true) => {
  const props = { documents, config, busy: false, onAdd: vi.fn().mockResolvedValue(added), onDelete: vi.fn().mockResolvedValue(undefined) };
  render(<EvidenceDocuments {...props} />);
  return props;
};

describe("EvidenceDocuments", () => {
  it("adds the chosen file and clears the field", async () => {
    const p = setup();
    const button = screen.getByRole("button", { name: "Add document" });
    expect(button).toBeDisabled();
    const file = new File(["Harbour Foods employs 420 people."], "report.txt", { type: "text/plain" });
    const input = screen.getByLabelText(/^Evidence document/) as HTMLInputElement;
    await userEvent.upload(input, file);
    await userEvent.click(button);
    expect(p.onAdd).toHaveBeenCalledWith(file);
    expect(button).toBeDisabled();
  });

  it("keeps the file when adding fails, so the user can retry", async () => {
    setup([], false);
    await userEvent.upload(screen.getByLabelText(/^Evidence document/), new File(["x"], "report.txt", { type: "text/plain" }));
    await userEvent.click(screen.getByRole("button", { name: "Add document" }));
    expect(screen.getByRole("button", { name: "Add document" })).toBeEnabled();
  });

  it("says that supported is not the same as true, and that only the document is used", () => {
    setup([doc("a")]);
    expect(screen.getByText(/not that it is true/)).toBeInTheDocument();
    expect(screen.getByText(/checked only against this document/)).toBeInTheDocument();
  });

  it("removes a document and stops at the limit", async () => {
    const p = setup([doc("a"), doc("b")]);
    expect(screen.queryByRole("button", { name: "Add document" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Remove document: report-a.txt" }));
    expect(p.onDelete).toHaveBeenCalledWith("a");
  });
});
