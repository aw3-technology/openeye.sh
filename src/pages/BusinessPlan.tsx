import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";
import { PageMeta } from "@/components/seo/PageMeta";
import { CitedText } from "@/components/plan/CitedText";
import { chartMeta } from "@/components/plan/charts";
import { plan, PLAN_DATE, type PlanBlock } from "@/data/plan/content";
import { citedSources } from "@/data/plan/citations";
import { getSource } from "@/data/plan/sources";
import "@/components/plan/plan.css";

export const PLAN_PDF = "/downloads/openeye-business-plan.pdf";

function Block({ block }: { block: PlanBlock }) {
  switch (block.type) {
    case "p":
      return <p><CitedText text={block.text} /></p>;
    case "h3":
      return <h3>{block.text}</h3>;
    case "note":
      return <p className="plan-note"><CitedText text={block.text} /></p>;
    case "list":
      return (
        <ul>
          {block.items.map((item) => (
            <li key={item}><CitedText text={item} /></li>
          ))}
        </ul>
      );
    case "table":
      return (
        <div className="plan-table" tabIndex={0} role="region" aria-label={block.caption}>
          <table className={block.numeric ? "plan-numeric" : undefined}>
            <caption>{block.caption}</caption>
            <thead>
              <tr>{block.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, c) =>
                    c === 0 ? (
                      <th key={c} scope="row"><CitedText text={cell} /></th>
                    ) : (
                      <td key={c}><CitedText text={cell} /></td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "chart": {
      const { title, note, Chart } = chartMeta[block.chart];
      return (
        <figure className="plan-figure">
          <figcaption>{title}</figcaption>
          <Chart />
          <p className="plan-figure-note">{note}</p>
        </figure>
      );
    }
  }
}

export default function BusinessPlan() {
  return (
    <div className="min-h-screen bg-background text-foreground plan-page">
      <PageMeta
        title="OpenEye Business Plan"
        description="OpenEye's business plan: problem, product, market, competition, business model, roadmap, financial projections and risks, with cited sources."
        path="/business-plan"
        noindex
      />
      <div className="print:hidden"><Navbar /></div>
      <main className="plan-main">
        <header className="plan-header">
          <h1>OpenEye business plan</h1>
          <p>
            Measurable sight for AI agents and robots. Prepared by AW3 Technology, Inc. on {PLAN_DATE}.
          </p>
          <div className="plan-actions print:hidden">
            <a href={PLAN_PDF} download className="plan-button">
              <Download className="w-4 h-4" aria-hidden="true" />
              Download PDF
            </a>
            <Link to="/pitch-deck" className="plan-link">View the pitch deck</Link>
          </div>
        </header>
        <div className="plan-columns">
          <nav className="plan-toc" aria-label="Contents">
            <p className="plan-toc-title">Contents</p>
            <ol>
              {plan.map((s) => <li key={s.id}><a href={`#${s.id}`}>{s.title}</a></li>)}
              <li><a href="#sources">Sources</a></li>
            </ol>
          </nav>
          <article className="plan-body">
            {plan.map((s) => (
              <section key={s.id} id={s.id}>
                <h2>{s.title}</h2>
                {s.blocks.map((b, i) => <Block key={i} block={b} />)}
              </section>
            ))}
            <section id="sources">
              <h2>Sources</h2>
              <ol className="plan-sources">
                {citedSources.map((id) => {
                  const s = getSource(id);
                  return (
                    <li key={id} id={`source-${id}`}>
                      {s.publisher}, <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a>, {s.date}.
                      {s.caution && <em> {s.caution}</em>}
                    </li>
                  );
                })}
              </ol>
            </section>
          </article>
        </div>
      </main>
      <div className="print:hidden"><Footer /></div>
    </div>
  );
}
