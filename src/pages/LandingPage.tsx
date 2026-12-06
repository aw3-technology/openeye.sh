import { Link } from "react-router-dom";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";
import { PageHero } from "@/components/PageHero";
import { PageMeta } from "@/components/seo/PageMeta";
import { JsonLd } from "@/components/seo/JsonLd";
import { InlineMarkdown } from "@/components/docs/InlineMarkdown";
import { getLandingPage, type LandingBlock } from "@/data/landingPages";
import NotFound from "./NotFound";

function Block({ block }: { block: LandingBlock }) {
  switch (block.type) {
    case "p":
      return (
        <p className="text-muted-foreground leading-relaxed mb-4">
          <InlineMarkdown text={block.text} />
        </p>
      );
    case "code":
      return (
        <div className="mb-5">
          {block.label && <div className="font-mono text-xs text-muted-foreground mb-2">{block.label}</div>}
          <pre className="bg-card rounded-outer border p-4 overflow-x-auto font-mono text-sm leading-relaxed text-oe-green">
            <code>{block.code}</code>
          </pre>
        </div>
      );
    case "list":
      return (
        <ul className="list-disc pl-5 space-y-2 text-muted-foreground leading-relaxed mb-4">
          {block.items.map((item) => (
            <li key={item}>
              <InlineMarkdown text={item} />
            </li>
          ))}
        </ul>
      );
    case "table":
      return (
        <div className="overflow-x-auto rounded-outer border border-foreground/[0.06] mb-4">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-foreground/[0.06] text-left">
                {block.columns.map((c, i) => (
                  <th key={i} scope="col" className="px-4 py-2.5 font-mono text-xs text-muted-foreground font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r} className="border-b border-foreground/[0.04] last:border-0 align-top">
                  {row.map((cell, c) =>
                    c === 0 ? (
                      <th key={c} scope="row" className="px-4 py-2.5 text-left font-medium">
                        <InlineMarkdown text={cell} />
                      </th>
                    ) : (
                      <td key={c} className="px-4 py-2.5 text-muted-foreground">
                        <InlineMarkdown text={cell} />
                      </td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
  }
}

/** Search-intent landing page; content in src/data/landingPages.ts. */
export default function LandingPage({ slug }: { slug: string }) {
  const page = getLandingPage(slug);
  if (!page) return <NotFound />;
  const url = `https://openeye.sh/${page.slug}`;

  return (
    <div className="min-h-screen bg-background">
      <PageMeta title={page.title} description={page.description} path={`/${page.slug}`} type="article" />
      <JsonLd
        data={[
          {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            headline: page.h1,
            description: page.description,
            url,
            about: { "@type": "SoftwareApplication", name: "OpenEye CLI", url: "https://openeye.sh" },
          },
          {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            mainEntity: page.faq.map((f) => ({
              "@type": "Question",
              name: f.q,
              acceptedAnswer: { "@type": "Answer", text: f.a },
            })),
          },
        ]}
      />
      <Navbar />
      <main>
        <PageHero eyebrow={page.eyebrow} title={page.h1}>
          <InlineMarkdown text={page.answer} />
        </PageHero>

        <article className="py-16 px-4">
          <div className="container max-w-3xl mx-auto">
            {page.glamaBadge && (
              <p className="mb-10 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
                <a href="https://glama.ai/mcp/connectors/io.github.aw3-technology/openeye" rel="noopener">
                  <img
                    src="https://glama.ai/mcp/connectors/io.github.aw3-technology/openeye/badges/score.svg"
                    alt="OpenEye MCP connector on Glama"
                    height={20}
                    loading="lazy"
                  />
                </a>
                <span>
                  Listed on Glama as a{" "}
                  <a
                    href="https://glama.ai/mcp/connectors/io.github.aw3-technology/openeye"
                    rel="noopener"
                    className="text-primary hover:underline"
                  >
                    remote MCP connector
                  </a>{" "}
                  and an{" "}
                  <a
                    href="https://glama.ai/mcp/servers/aw3-technology/openeye.sh"
                    rel="noopener"
                    className="text-primary hover:underline"
                  >
                    MCP server
                  </a>
                  .
                </span>
              </p>
            )}

            {page.sections.map((section) => (
              <section key={section.heading} className="mb-12">
                <h2 className="text-2xl font-light font-display mb-4">{section.heading}</h2>
                {section.blocks.map((block, i) => (
                  <Block key={i} block={block} />
                ))}
              </section>
            ))}

            <section className="mb-12">
              <h2 className="text-2xl font-light font-display mb-4">FAQ</h2>
              <dl className="space-y-6">
                {page.faq.map((f) => (
                  <div key={f.q}>
                    <dt className="font-medium mb-1">{f.q}</dt>
                    <dd className="text-muted-foreground leading-relaxed">{f.a}</dd>
                  </div>
                ))}
              </dl>
            </section>

            <section>
              <h2 className="text-2xl font-light font-display mb-4">Related</h2>
              <ul className="grid sm:grid-cols-2 gap-3">
                {page.related.map((r) => (
                  <li key={r.to}>
                    <Link
                      to={r.to}
                      className="block border border-foreground/[0.06] rounded-outer p-4 bg-foreground/[0.02] hover:bg-foreground/[0.04] transition-colors"
                    >
                      {r.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </article>
      </main>
      <Footer />
    </div>
  );
}

