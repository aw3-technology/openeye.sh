import { Link, useParams } from "react-router-dom";
import { Navbar } from "@/components/Navbar";
import { Footer } from "@/components/Footer";
import { PageMeta } from "@/components/seo/PageMeta";
import { JsonLd } from "@/components/seo/JsonLd";
import {
  getCatalogModel,
  getRegistryModel,
  registryModels,
  taskLabels,
} from "@/data/modelRegistry";
import { modelPageContent } from "@/data/modelPageContent";
import NotFound from "./NotFound";

function Code({ children }: { children: string }) {
  return (
    <pre className="bg-card rounded-outer border p-4 overflow-x-auto font-mono text-sm leading-relaxed text-oe-green">
      <code>{children}</code>
    </pre>
  );
}

export default function ModelPage() {
  const { slug = "" } = useParams();
  const model = getRegistryModel(slug);
  if (!model) return <NotFound />;

  const catalog = getCatalogModel(model.name);
  const content = modelPageContent[model.slug];
  const url = `https://openeye.sh/models/${model.slug}`;
  const title = `Run ${model.name} Locally from the CLI | OpenEye`;
  const description = `Run ${model.name} (${model.keyword}) on your own machine with one command: openeye pull ${model.slug}. Open-source CLI, REST and WebSocket API, CPU or GPU.`;
  const hardware = [
    model.hardware.cpu && "CPU",
    model.hardware.cuda && "NVIDIA CUDA",
    model.hardware.mps && "Apple Silicon (MPS)",
  ].filter(Boolean).join(", ");
  const related = registryModels.filter((m) => m.task === model.task && m.slug !== model.slug);
  const others = related.length > 0 ? related : registryModels.filter((m) => m.slug !== model.slug).slice(0, 3);

  const specs: [string, string][] = [
    ["Task", taskLabels[model.task]],
    ["CLI id", model.slug],
    ...(catalog ? [["Creator", catalog.creator] as [string, string]] : []),
    ["Weights", `${model.hfRepo} (~${model.sizeMb} MB)`],
    ["Hardware", hardware],
    ["Install extra", `openeye-sh[${model.extra}]`],
  ];

  return (
    <div className="min-h-screen bg-background">
      <PageMeta title={title} description={description} path={`/models/${model.slug}`} type="article" />
      <JsonLd
        data={[
          {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            headline: `Run ${model.name} locally with OpenEye`,
            description,
            url,
            about: { "@type": "SoftwareApplication", name: model.name },
          },
          {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            itemListElement: [
              { "@type": "ListItem", position: 1, name: "Models", item: "https://openeye.sh/models" },
              { "@type": "ListItem", position: 2, name: model.name, item: url },
            ],
          },
          ...(content
            ? [
                {
                  "@context": "https://schema.org",
                  "@type": "FAQPage",
                  mainEntity: content.faq.map((f) => ({
                    "@type": "Question",
                    name: f.q,
                    acceptedAnswer: { "@type": "Answer", text: f.a },
                  })),
                },
              ]
            : []),
        ]}
      />
      <Navbar />
      <main>
        <article className="pt-28 pb-24 px-4">
          <div className="container max-w-3xl mx-auto">
            <nav aria-label="Breadcrumb" className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground mb-6">
              <Link to="/models" className="hover:text-foreground transition-colors">Models</Link>
              <span className="mx-2">/</span>
              <span>{taskLabels[model.task]}</span>
            </nav>

            <h1 className="text-3xl md:text-5xl font-light font-display mb-6">
              Run {model.name} locally with OpenEye
            </h1>
            <p className="text-lg text-muted-foreground leading-relaxed mb-10">
              {catalog?.description ?? model.summary}{" "}
              The OpenEye computer vision CLI downloads {model.name}, runs it on your CPU or
              GPU, and returns structured JSON you can pipe into scripts, agents, and robots.
            </p>

            <div className="overflow-x-auto rounded-outer border border-foreground/[0.06] mb-12">
              <table className="w-full text-sm">
                <tbody>
                  {specs.map(([label, value]) => (
                    <tr key={label} className="border-b border-foreground/[0.04] last:border-0">
                      <th scope="row" className="text-left px-4 py-2.5 font-mono text-xs text-muted-foreground font-medium w-40">
                        {label}
                      </th>
                      <td className="px-4 py-2.5 font-mono">{value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {content && (
              <>
                <h2 className="text-2xl font-light font-display mb-4">What {model.name} does</h2>
                <p className="text-muted-foreground leading-relaxed mb-10">{content.overview}</p>
              </>
            )}

            <h2 className="text-2xl font-light font-display mb-4">1. Install</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              OpenEye is a Python package (Python 3.12+). Install it with pipx and the{" "}
              <code className="font-mono text-sm">{model.extra}</code> extra, which adds {model.name}'s runtime
              dependencies. See <Link to="/docs/installation" className="text-primary hover:underline">installation</Link>{" "}
              for other extras.
            </p>
            <Code>{`pipx install "openeye-sh[${model.extra}]"`}</Code>

            <h2 className="text-2xl font-light font-display mt-10 mb-4">2. Pull {model.name}</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              Downloads the weights from Hugging Face ({model.hfRepo}, about {model.sizeMb} MB) to{" "}
              <code className="font-mono text-sm">~/.openeye/models/{model.slug}/</code>.{" "}
              <code className="font-mono text-sm">openeye list</code> shows what's downloaded.
            </p>
            <Code>{`openeye pull ${model.slug}`}</Code>

            <h2 className="text-2xl font-light font-display mt-10 mb-4">3. Run inference</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              Output is JSON on stdout, so it composes with <code className="font-mono text-sm">jq</code> and
              any other Unix tool.
            </p>
            <Code>{model.runExample}</Code>
            {content && (
              <>
                <p className="text-muted-foreground leading-relaxed mt-6 mb-4">
                  The JSON looks like this (every OpenEye model uses the same envelope; long base64 strings are
                  shortened here):
                </p>
                <Code>{content.outputExample}</Code>
                <p className="text-muted-foreground leading-relaxed mt-4">{content.outputNotes}</p>
                <p className="text-muted-foreground leading-relaxed mt-4">
                  Pass a folder instead of a file to get a JSON array with one result per image, or{" "}
                  <code className="font-mono text-sm">-</code> to read an image (or a previous result) from stdin.
                  Full options: <Link to="/docs/cli-run" className="text-primary hover:underline">openeye run</Link>.
                </p>
                {content.moreExamples.map((ex) => (
                  <div key={ex.label} className="mt-6">
                    <h3 className="text-base font-medium mb-2">{ex.label}</h3>
                    <Code>{ex.code}</Code>
                  </div>
                ))}
              </>
            )}

            <h2 className="text-2xl font-light font-display mt-10 mb-4">4. Serve it as an API</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              Start a local server with REST and WebSocket endpoints for apps, agents, and live
              camera streams.
            </p>
            <Code>{`openeye serve ${model.slug}\ncurl -X POST ${model.slug === "grounding-dino" ? '"http://localhost:8000/predict?prompt=red%20cup"' : "http://localhost:8000/predict"} -F "file=@photo.jpg"`}</Code>
            <p className="text-muted-foreground leading-relaxed mt-4">
              The server keeps {model.name} loaded and answers <code className="font-mono text-sm">POST /predict</code> with
              the same JSON as <code className="font-mono text-sm">openeye run</code>. It also streams results over the{" "}
              <code className="font-mono text-sm">/ws</code> WebSocket (send base64 frames, get one result per frame),
              exposes <code className="font-mono text-sm">/v1</code> routes compatible with the hosted API, and limits{" "}
              <code className="font-mono text-sm">/predict</code> to 30 requests per minute per client. The{" "}
              <Link to="/dashboard" className="text-primary hover:underline">openeye.sh dashboard</Link> can connect to it
              at http://localhost:8000 for a browser view.
            </p>
            <p className="text-muted-foreground leading-relaxed mt-4">
              See the <Link to="/docs/cli-serve" className="text-primary hover:underline">serve reference</Link>,{" "}
              <Link to="/docs/rest-endpoints" className="text-primary hover:underline">REST endpoints</Link>, and{" "}
              <Link to="/docs/sdk-python" className="text-primary hover:underline">Python SDK</Link>.
            </p>

            <h2 className="text-2xl font-light font-display mt-10 mb-4">5. Benchmark it on your hardware</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              Speed depends heavily on your CPU or GPU, so measure it rather than relying on published numbers.{" "}
              <code className="font-mono text-sm">openeye bench</code> runs {model.name} repeatedly and reports mean,
              median, standard deviation, min, max and P95 latency, frames per second, and the hardware it used. The{" "}
              <Link to="/models" className="text-primary hover:underline">model catalog</Link> lists published accuracy
              benchmarks for comparison.
            </p>
            <Code>{`openeye bench ${model.slug} --runs 50`}</Code>

            <h2 className="text-2xl font-light font-display mt-10 mb-4">6. Use it from an AI agent (MCP)</h2>
            <p className="text-muted-foreground leading-relaxed mb-4">
              The OpenEye MCP server lets Claude, Cursor and other MCP clients pull and run {model.name} on your
              machine. Install the <code className="font-mono text-sm">mcp</code> extra, register the server, then
              ask in plain language; the agent calls the <code className="font-mono text-sm">openeye_run</code> tool
              with <code className="font-mono text-sm">model="{model.slug}"</code>
              {model.slug === "grounding-dino" ? " and a prompt" : ""}.
            </p>
            <Code>{`pipx install "openeye-sh[mcp,${model.extra}]"\nclaude mcp add openeye -- openeye-mcp`}</Code>
            <p className="text-muted-foreground leading-relaxed mt-4">
              Setup for other clients: <Link to="/mcp-server-for-vision" className="text-primary hover:underline">OpenEye MCP server for vision</Link>.
            </p>

            {content && (
              <>
                <h2 className="text-2xl font-light font-display mt-16 mb-4">Hardware</h2>
                <p className="text-muted-foreground leading-relaxed">{content.hardwareNotes}</p>

                <h2 className="text-2xl font-light font-display mt-16 mb-4">When to use {model.name}</h2>
                <ul className="list-disc pl-5 space-y-2 text-muted-foreground leading-relaxed">
                  {content.useWhen.map((u) => (
                    <li key={u}>{u}</li>
                  ))}
                </ul>
                <div className="overflow-x-auto rounded-outer border border-foreground/[0.06] mt-6">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-foreground/[0.06] text-left">
                        <th scope="col" className="px-4 py-2.5 font-mono text-xs text-muted-foreground font-medium">Instead, use</th>
                        <th scope="col" className="px-4 py-2.5 font-mono text-xs text-muted-foreground font-medium">When you want</th>
                      </tr>
                    </thead>
                    <tbody>
                      {content.alternatives.map((alt) => {
                        const other = registryModels.find((m) => m.slug === alt.slug);
                        return (
                          <tr key={alt.slug} className="border-b border-foreground/[0.04] last:border-0">
                            <td className="px-4 py-2.5">
                              <Link to={`/models/${alt.slug}`} className="text-primary hover:underline">{other?.name ?? alt.slug}</Link>
                            </td>
                            <td className="px-4 py-2.5 text-muted-foreground">{alt.why}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <h2 className="text-2xl font-light font-display mt-16 mb-4">FAQ</h2>
                <dl className="space-y-6">
                  {content.faq.map((f) => (
                    <div key={f.q}>
                      <dt className="font-medium mb-1">{f.q}</dt>
                      <dd className="text-muted-foreground leading-relaxed">{f.a}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}

            <h2 className="text-2xl font-light font-display mt-16 mb-4">Other models</h2>
            <ul className="grid sm:grid-cols-2 gap-3">
              {others.map((m) => (
                <li key={m.slug}>
                  <Link
                    to={`/models/${m.slug}`}
                    className="block border border-foreground/[0.06] rounded-outer p-4 bg-foreground/[0.02] hover:bg-foreground/[0.04] transition-colors"
                  >
                    <div className="font-medium">{m.name}</div>
                    <div className="text-sm text-muted-foreground">{m.summary}</div>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </article>
      </main>
      <Footer />
    </div>
  );
}
