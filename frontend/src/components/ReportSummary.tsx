import { STANCE_ICON, STANCE_SHORT } from "../labels";
import type { Report, Stance } from "../types";

const ORDER: Stance[] = ["SUPPORTS", "REFUTES", "MIXED", "INSUFFICIENT"];

export function ReportSummary({ report }: { report: Report }) {
  return (
    <section aria-labelledby="report-heading" className="panel">
      <h2 id="report-heading">3. Claim-by-claim report</h2>
      <p>{report.summary}</p>
      <table className="summary-table">
        <caption className="visually-hidden">Number of claims per evidence assessment</caption>
        <thead>
          <tr>
            <th scope="col">Assessment</th>
            <th scope="col">Claims</th>
          </tr>
        </thead>
        <tbody>
          {ORDER.map((s) => (
            <tr key={s}>
              <th scope="row">
                <span aria-hidden="true">{STANCE_ICON[s]} </span>
                {STANCE_SHORT[s]}
              </th>
              <td>{report.stance_counts[s] ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="meta">
        {report.sources_cited} distinct source(s) cited · {report.abstention_count} claim(s) where ProofCheck abstained
      </p>
      <details>
        <summary>What this report does not tell you</summary>
        <ul>
          {report.limitations.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
