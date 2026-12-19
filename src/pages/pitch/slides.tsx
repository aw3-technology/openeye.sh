import type { CSSProperties, ReactNode } from "react";
import type { DeckSlide } from "@/components/deck/DeckPlayer";
import { Cite } from "@/components/plan/CitedText";
import { ArrChart, FundsChart, MarketChart } from "@/components/plan/charts";
import { citationNumber } from "@/data/plan/citations";
import { PLAN_DATE } from "@/data/plan/content";
import { actuals2026, bottomUp } from "@/data/plan/facts";
import { byYear, cashOutQuarter, runScenario, scenarios, shared, usd } from "@/data/plan/model";
import { getSource, type SourceId } from "@/data/plan/sources";
import logo from "@/assets/openeye-logo-horizontal-dark.png";
import warehouse from "@/assets/demo/scene-warehouse.jpg";
import kitchen from "@/assets/demo/scene-kitchen.jpg";
import workspace from "@/assets/demo/safety-workspace.jpg";

/** Absolute, so links also work from the PDF. */
const planSource = (id: string) => `https://openeye.sh/business-plan#source-${id}`;

/** Sources cited on the slides, listed on the last one. Checked by a test. */
export const deckSources: SourceId[] = [
  "oe-github", "oe-pypi", "mcp-registry", "ollama-tc", "rf-vlm", "rf-counting", "spatialab",
  "register-trust", "voxel-survey", "npm-prior", "npm-now", "rfdetr", "yolov8-docs", "so-agents", "panorama", "azure-ia",
  "gartner-cancel", "fbi-cv", "gvr-cv", "mordor-cv", "mordor-edge", "gmi-edge", "mm-edge",
  "slash-edge", "census-cbp", "rf-pricing", "google-price", "rf-mcp", "ul-mcp", "viam-mcp",
  "ul-license", "conversion", "chartmogul", "crv-a", "carta-saastr", "ai-draft",
];

const S = ({ id }: { id: SourceId }) => <Cite id={id} href={planSource(id)} />;

/** Unedited output of `openeye run rfdetr` (0.4.0) on the photos used here: x, y, w, h from 0 to 1. */
type Box = { label: string; score: number; box: [number, number, number, number]; tag?: "inside" | "below" | "left" };
const SEEN: Record<"warehouse" | "kitchen" | "workspace", Box[]> = {
  warehouse: [
    { label: "person", score: 0.9581, box: [0.6118, 0.0756, 0.2688, 0.9153], tag: "inside" },
  ],
  kitchen: [
    { label: "apple", score: 0.9439, box: [0.3039, 0.3692, 0.0844, 0.1419] },
    { label: "apple", score: 0.939, box: [0.4705, 0.4373, 0.0787, 0.1396] },
    { label: "cup", score: 0.9244, box: [0.689, 0.4832, 0.1528, 0.2695] },
    { label: "bottle", score: 0.8964, box: [0.8214, 0.2421, 0.1689, 0.3501], tag: "below" },
    { label: "person", score: 0.8284, box: [0.9458, 0.082, 0.0542, 0.224], tag: "left" },
    { label: "knife", score: 0.7967, box: [0.2433, 0.3619, 0.0501, 0.2699], tag: "below" },
  ],
  workspace: [
    { label: "cup", score: 0.5657, box: [0.6709, 0.7263, 0.0602, 0.1063] },
    { label: "cup", score: 0.5633, box: [0.4394, 0.703, 0.0591, 0.1023] },
  ],
};

function Boxes({ items }: { items: Box[] }) {
  return (
    <>
      {items.map(({ label, score, tag, box: [x, y, w, h] }) => (
        <div
          key={`${label}${x}`}
          className="pd-box"
          data-tag={tag}
          style={{ left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` }}
        >
          <i /><i /><i /><i />
          <span>{label} {score.toFixed(2)}</span>
        </div>
      ))}
    </>
  );
}

/** Full-bleed photo, pushed right so the headline sits on black. */
function Scene({ src, shift, boxes }: { src: string; shift: number; boxes: Box[] }) {
  const at = { transform: `translateX(${shift}px)` };
  return (
    <div className="pd-scene">
      <img src={src} alt="" style={at} />
      <div className="pd-shade" style={{ "--pd-edge": `${shift}px` } as CSSProperties} />
      <div className="pd-scene-boxes" style={at}><Boxes items={boxes} /></div>
    </div>
  );
}

function Frame() {
  return <div className="pd-frame" aria-hidden="true"><i /><i /><i /><i /></div>;
}

function Slide({ title, children, scene, className = "" }: { title?: ReactNode; children: ReactNode; scene?: ReactNode; className?: string }) {
  return (
    <div className={`pd ${className}`}>
      {scene}
      <Frame />
      {title && <h2 className="pd-title">{title}</h2>}
      <div className="pd-content">{children}</div>
    </div>
  );
}

const Panel = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <div className={`pd-panel ${className}`}>{children}</div>
);

function Point({ head, children }: { head: ReactNode; children: ReactNode }) {
  return (
    <div className="pd-point">
      <h3>{head}</h3>
      <p>{children}</p>
    </div>
  );
}

function Figure({ value, children, hot }: { value: ReactNode; children: ReactNode; hot?: boolean }) {
  return (
    <div className={hot ? "pd-figure pd-hot" : "pd-figure"}>
      <div>{value}</div>
      <p>{children}</p>
    </div>
  );
}

const base = byYear(runScenario("base"));
const up = byYear(runScenario("upside"));
const baseCashOut = cashOutQuarter(runScenario("base"));
const raise = usd(shared.raise).replace(".0M", "M");
const maxDownloads = Math.max(...actuals2026.downloadsByMonth.map((m) => m.value));

export const pitchSlides: DeckSlide[] = [
  {
    id: "title",
    content: (
      <Slide className="pd-cover" scene={<Scene src={warehouse} shift={110} boxes={SEEN.warehouse} />}>
        <img src={logo} alt="OpenEye" className="pd-logo" />
        <h1>Open-source eyes <em>for the agent era.</em></h1>
        <p>Pitch deck, {PLAN_DATE}</p>
      </Slide>
    ),
  },
  {
    id: "problem",
    content: (
      <Slide title={<>Agents can see. <em>They're slow at it.</em></>}>
        <div className="pd-race">
          <div>
            <p>General AI model finding pallets in one photo</p>
            <div className="pd-race-row"><span style={{ width: "100%" }} /><strong>23.8 s</strong></div>
          </div>
          <div className="pd-race-fast">
            <p>Small detector trained for the same job, drawn to the same scale</p>
            <div className="pd-race-row"><span style={{ width: `${(0.409 / 23.8) * 100}%` }} /><strong>0.41 s</strong></div>
          </div>
        </div>
        <div className="pd-cols-3">
          <Figure value="43×">the cost per image of the general model in the same test <S id="rf-vlm" /></Figure>
          <Figure value="55%">best model on a 2026 spatial reasoning test. People scored 88% <S id="spatialab" /></Figure>
          <Figure value="48%">of developers trust AI output only when they can easily verify it <S id="register-trust" /></Figure>
        </div>
        <p className="pd-foot">Counting is no longer the gap: the best general models now pass 90% <S id="rf-counting" />.</p>
      </Slide>
    ),
  },
  {
    id: "gap",
    content: (
      <Slide title={<>Good vision models exist. <em>Most aren't in use yet.</em></>}>
        <div className="pd-split-gap">
          <div className="pd-hundred" role="img" aria-label="34 of 100 squares lit">
            {Array.from({ length: 100 }, (_, i) => <i key={i} className={i < 34 ? "on" : undefined} />)}
          </div>
          <div>
            <div className="pd-giant">34%</div>
            <p className="pd-lead">of vision deployments had reached production in a 2026 survey of more than 700 practitioners <S id="voxel-survey" /></p>
            <div className="pd-stack">
              <Point head="Every model is its own project">Each brings its own runtime, weights, input size and output format.</Point>
              <Point head="Agents can't reach them">Without a tool interface, an agent falls back on guessing from pixels.</Point>
            </div>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "solution",
    content: (
      <Slide className="pd-solution" title={<>One command. <em>Answers you can check.</em></>}>
        <div className="pd-demo">
          <div className="pd-photo">
            <img src={kitchen} alt="Kitchen counter with two apples, a knife, a cup and a bottle" />
            <Boxes items={SEEN.kitchen} />
          </div>
          <Panel className="pd-terminal">
            <pre>
              <b>$ openeye run rfdetr kitchen.jpg -c 0.7</b>{`

"objects": [
  { "label": "apple",
    "confidence": 0.9439,
    "bbox": { "x": 0.3039, "y": 0.3692,
              "w": 0.0844, "h": 0.1419 } },
  `}<u>5 more</u>{`
]`}
            </pre>
          </Panel>
        </div>
        <div className="pd-cols-3">
          <Point head="13 models, one format">Swap the model without changing the code that reads it.</Point>
          <Point head="Built for agents">Claude, Cursor and other MCP clients call it directly.</Point>
          <Point head="Runs where the images are">Laptop, server or edge device, with a hosted API if you'd rather not.</Point>
        </div>
      </Slide>
    ),
  },
  {
    id: "product",
    content: (
      <Slide title={<>Built and public today. <em>Next, proof in production.</em></>}>
        <div className="pd-cols-4">
          {[
            ["Models", "13 models for detection, tracking, segmentation, depth, text and robot actions", "Training stays with partner tools"],
            ["Agent access", "Local MCP server with 18 tools, remote server with 5", "OAuth sign-in"],
            ["Hosted API", "Detection on RF-DETR Nano, scene description and text reading", "Depth and segmentation"],
            ["Deployment", "Fleet control plane, policy presets and an audit log", "A reference customer"],
          ].map(([name, now, next]) => (
            <Panel key={name}>
              <h3 className="pd-serif">{name}</h3>
              <p>{now}</p>
              <p className="pd-next"><strong>Not yet</strong>{next}</p>
            </Panel>
          ))}
        </div>
        <p className="pd-foot">MIT licensed, on GitHub and PyPI <S id="oe-github" /></p>
      </Slide>
    ),
  },
  {
    id: "why-now",
    content: (
      <Slide title={<>Agents got a standard socket. <em>Few of the tools can see.</em></>}>
        <div className="pd-why">
          <div className="pd-growth">
            <div><strong>40.8M</strong><span style={{ height: (40.8 / 415.9) * 360 }} /><p>Dec 2025 <S id="npm-prior" /></p></div>
            <div className="on"><strong>415.9M</strong><span style={{ height: 360 }} /><p>Dec 2026 <S id="npm-now" /></p></div>
            <p>Downloads of the main MCP package in 30 days</p>
          </div>
          <div>
            <div className="pd-giant pd-giant-sm">34 <small>of 97,522</small></div>
            <p className="pd-lead">servers in the official MCP registry match vision terms, by our own count in December 2026 <S id="mcp-registry" /></p>
            <div className="pd-stack">
              <Point head="59% of developers use agents at work">Up from 31% in 2025 <S id="so-agents" /></Point>
              <Point head="Small open models got good">RF-DETR Nano scores 48.4 on COCO <S id="rfdetr" />, YOLOv8n 37.3 <S id="yolov8-docs" /></Point>
              <Point head="Big clouds are stepping back">AWS Panorama ended in May 2026 <S id="panorama" />; Azure Image Analysis ends in 2028 <S id="azure-ia" /></Point>
            </div>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "market",
    content: (
      <Slide title={<>A market we counted, <em>buyer by buyer.</em></>}>
        <div className="pd-cols-2">
          <div>
            <div className="pd-giant">{usd(bottomUp.total)}</div>
            <p className="pd-lead">a year in our first regions</p>
            <div className="pd-splitbar">
              <span style={{ flexGrow: bottomUp.siteValue }}><b>{usd(bottomUp.siteValue)}</b>US factories and warehouses</span>
              <span style={{ flexGrow: bottomUp.developerValue }}><b>{usd(bottomUp.developerValue)}</b>Developers</span>
            </div>
            <p className="pd-foot">
              {bottomUp.sitesUs.toLocaleString("en-US")} sites with 20+ staff <S id="census-cbp" /> × {bottomUp.siteShare * 100}% × {usd(shared.contractValue)}.{" "}
              {(bottomUp.developersNorthAmerica / 1e6).toFixed(1)} million North American edge AI developers <S id="slash-edge" /> × {bottomUp.payingShare * 100}% × {usd(bottomUp.apiYear)}. Shares and prices are our assumptions.
            </p>
          </div>
          <Panel className="pd-chart">
            <h3>Analyst estimates for 2026</h3>
            <MarketChart citeHref={planSource} />
            <p>They differ by up to nine times, so nothing in this deck depends on them.</p>
          </Panel>
        </div>
      </Slide>
    ),
  },
  {
    id: "model",
    content: (
      <Slide title={<>Free to run. <em>Paid when we carry the load.</em></>}>
        <div className="pd-stairs">
          <div style={{ height: 300 }}><h3>Local</h3><strong>$0</strong><p>CLI, models and MCP server</p></div>
          <div style={{ height: 370 }}><h3>Hosted API</h3><strong>{usd(shared.apiSpendPerMonth)}<small>/month</small></strong><p>Assumed average account. Live, pre-revenue</p></div>
          <div style={{ height: 440 }}><h3>Team plan</h3><strong>{usd(shared.teamPricePerMonth)}<small>/month</small></strong><p>Shared devices, history and keys. Proposed</p></div>
          <div style={{ height: 510 }} className="on"><h3>Deployment</h3><strong>{usd(shared.contractValue)}<small>/year</small></strong><p>Per site. Proposed, and {Math.round((base[2].revenueContracts / base[2].revenue) * 100)}% of base-case revenue in 2029</p></div>
        </div>
        <p className="pd-foot">
          Plain detection is a commodity, from $0.49 <S id="rf-pricing" /> to $2.25 <S id="google-price" /> per 1,000 images at list price. The API is the way in, not the business.
        </p>
      </Slide>
    ),
  },
  {
    id: "competition",
    content: (
      <Slide title={<>Rivals start from a hosted account. <em>We start on your machine.</em></>}>
        <table className="pd-table">
          <thead><tr><th /><th>Local agent tools, no account</th><th>Several model families</th><th>Hosted inference</th><th>Device fleet</th></tr></thead>
          <tbody>
            <tr className="pd-own"><th>OpenEye</th><td>Yes</td><td>Yes</td><td>3 endpoints</td><td>Early</td></tr>
            <tr><th>Roboflow</th><td>Hosted MCP server <S id="rf-mcp" /></td><td>Yes</td><td>Yes</td><td>Enterprise add-on <S id="rf-pricing" /></td></tr>
            <tr><th>Ultralytics</th><td>Hosted MCP server <S id="ul-mcp" /></td><td>YOLO first</td><td>Yes</td><td>Not established</td></tr>
            <tr><th>Viam</th><td>Hosted MCP server <S id="viam-mcp" /></td><td>Through its platform</td><td>Yes</td><td>Yes</td></tr>
          </tbody>
        </table>
        <p className="pd-foot">
          What could last: being the tool agents reach for by default, staying neutral between model makers, and holding the deployment record. None is in place yet.
        </p>
      </Slide>
    ),
  },
  {
    id: "gtm",
    content: (
      <Slide title={<>Agent developers first. <em>Then teams. Then sites.</em></>}>
        <ol className="pd-path">
          <li>
            <span>First half of 2027</span>
            <h3 className="pd-serif">Agent developers</h3>
            <p>Publish a benchmark of agents with and without vision tools. Get setup under a minute in four major clients.</p>
          </li>
          <li>
            <span>Second half of 2027</span>
            <h3 className="pd-serif">Robotics and edge teams</h3>
            <p>The ROS 2 connector and camera streams proven with five design partners, then a Team plan.</p>
          </li>
          <li>
            <span>From late 2027</span>
            <h3 className="pd-serif">Warehouses and factories</h3>
            <p>Fixed-scope pilots on existing cameras, sold with robot integrators, converting to annual contracts.</p>
          </li>
        </ol>
        <p className="pd-foot">
          The base case assumes {scenarios.base.apiConversion * 100}% of sign-ups pay. The median for developer products was 5% in a 2023 survey <S id="conversion" />.
        </p>
      </Slide>
    ),
  },
  {
    id: "traction",
    content: (
      <Slide title={<>2026: the product shipped. <em>Adoption starts now.</em></>}>
        <div className="pd-split-traction">
          <div className="pd-cols-2 pd-figures">
            <Figure value={usd(actuals2026.revenue)} hot>revenue in 2026, with no paying customers or signed contracts</Figure>
            <Figure value={actuals2026.visitors}>website visitors since 10 November, with {actuals2026.pageViews.toLocaleString("en-US")} page views</Figure>
            <Figure value={actuals2026.downloadsSinceJune}>PyPI downloads since 21 June, some of them automated <S id="oe-pypi" /></Figure>
            <Figure value={actuals2026.accounts}>accounts on openeye.sh, not counting {actuals2026.accountsAll - actuals2026.accounts} made by automated testers</Figure>
          </div>
          <Panel className="pd-months">
            <h3>PyPI downloads by month, 2026</h3>
            <div>
              {actuals2026.downloadsByMonth.map((m) => (
                <span key={m.label}><b>{m.value}</b><i style={{ height: (m.value / maxDownloads) * 240 }} />{m.label}</span>
              ))}
            </div>
            <p>June from the 21st, December to the 18th. The hosted API launched in November.</p>
          </Panel>
        </div>
        <p className="pd-foot">
          {actuals2026.releases} releases since March <S id="oe-github" />. The remote MCP server has answered {Math.round(actuals2026.mcpRequests / 1000)}K requests since 23 November, mostly automated. No customer has completed a hosted image call yet. The precedent: Ollama does this for language models and reports over 8.9 million developers a month <S id="ollama-tc" />.
        </p>
      </Slide>
    ),
  },
  {
    id: "financials",
    content: (
      <Slide title={<>From {usd(actuals2026.revenue)} today <em>to {usd(base[2].arr)} in the base case.</em></>}>
        <div className="pd-split-chart">
          <Panel className="pd-chart"><h3>Projected annual recurring revenue (ARR)</h3><ArrChart /></Panel>
          <div className="pd-stack">
            <Point head="The base case is modest on purpose">Only 13.4% of software companies reach $1 million of ARR in under three years <S id="chartmogul" /></Point>
            <Point head="The upside is the venture case">{usd(up[2].arr)} nears the $2 million to $5 million where Series A talks generally start <S id="crv-a" /></Point>
            <Point head="What moves it">Sign-up growth and the number of deployment contracts</Point>
          </div>
        </div>
        <dl className="pd-years">
          <div><dt>2026 actual</dt><dd>{usd(actuals2026.revenue)}</dd></div>
          {base.map((y) => <div key={y.year}><dt>End of {y.year}, projected</dt><dd>{usd(y.arr)}</dd></div>)}
        </dl>
      </Slide>
    ),
  },
  {
    id: "risks",
    content: (
      <Slide title={<>What could stop us, <em>and our answer.</em></>}>
        <div className="pd-grid-2">
          <Panel>
            <h3 className="pd-serif">Agents may not need it</h3>
            <p>Gartner expects over 40% of agentic projects to be cancelled by the end of 2027 <S id="gartner-cancel" />.</p>
            <p className="pd-answer">We test demand with the benchmark and user interviews before hiring.</p>
          </Panel>
          <Panel>
            <h3 className="pd-serif">Rivals go local</h3>
            <p>Roboflow and Ultralytics could ship local, account-free agent tools.</p>
            <p className="pd-answer">We support their models, stay neutral and win on setup time.</p>
          </Panel>
          <Panel>
            <h3 className="pd-serif">Model licenses</h3>
            <p>YOLO models are AGPL-3.0 or need a paid license <S id="ul-license" />.</p>
            <p className="pd-answer">The hosted API runs RF-DETR Nano, which is Apache 2.0.</p>
          </Panel>
          <Panel>
            <h3 className="pd-serif">Safety rules</h3>
            <p>Draft EU guidance treats vision that stops a robot as a safety component <S id="ai-draft" />.</p>
            <p className="pd-answer">We only ever supplement certified protection, and say so everywhere.</p>
          </Panel>
        </div>
      </Slide>
    ),
  },
  {
    id: "team",
    content: (
      <Slide title={<>One founder today. <em>The first hire fixes that.</em></>}>
        <div className="pd-team">
          <Panel className="pd-founder">
            <div className="pd-box pd-box-static"><i /><i /><i /><i /><span>founder</span></div>
            <h3 className="pd-serif">William Schulz</h3>
            <p>Founder and lead. Previously worked in software engineering across ML infrastructure and robotics systems.</p>
          </Panel>
          <div className="pd-stack">
            <Panel><span>Q3 2027</span><h3 className="pd-serif">Founding engineer</h3><p>Owns the runtime and models, and removes the single point of failure.</p></Panel>
            <Panel><span>Q4 2028</span><h3 className="pd-serif">Solutions engineer</h3><p>Joins once pilots are repeatable enough to hand over.</p></Panel>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "funding",
    content: (
      <Slide title={<>Raising {raise} <em>to prove it.</em></>}>
        <div className="pd-cols-2">
          <Panel className="pd-chart">
            <h3>Planned spending, Q2 2027 to Q4 2028</h3>
            <FundsChart />
            <p>The rest of the round and gross profit carry the base case until {baseCashOut}.</p>
          </Panel>
          <div className="pd-stack pd-miles">
            <Point head="By the end of 2027">Published benchmark, Team plan and first paid deployment</Point>
            <Point head="By the end of 2028">{usd(base[1].arr)} of ARR and {Math.round(base[1].contracts)} active contracts</Point>
            <Point head="Room for delay">Companies that reached Series A took a median of 22 months after seed <S id="carta-saastr" /></Point>
          </div>
        </div>
        <p className="pd-foot">For information only. This isn't an offer to sell securities or a solicitation of an offer to buy them.</p>
      </Slide>
    ),
  },
  {
    id: "close",
    content: (
      <Slide className="pd-cover" scene={<Scene src={workspace} shift={380} boxes={SEEN.workspace} />}>
        <img src={logo} alt="OpenEye" className="pd-logo" />
        <h1>Give your agent <em>something to see with.</em></h1>
        <p className="pd-command">$ pipx install openeye-sh</p>
        <p>contact@aw3.tech<br />openeye.sh/business-plan</p>
      </Slide>
    ),
  },
  {
    id: "sources",
    content: (
      <Slide title="Sources" className="pd-sources-slide">
        <ol className="pd-sources">
          {[...deckSources]
            .sort((a, b) => citationNumber(a) - citationNumber(b))
            .map((id) => {
              const s = getSource(id);
              return (
                <li key={id}>
                  <span>{citationNumber(id)}</span>
                  <a href={s.url} target="_blank" rel="noopener noreferrer">{s.publisher}: {s.title}</a>
                </li>
              );
            })}
        </ol>
        <p className="pd-foot">Numbers match the business plan, which adds dates and notes. Account, revenue, traffic and release figures are OpenEye's own records on {PLAN_DATE}. Boxes on photos are real OpenEye output.</p>
      </Slide>
    ),
  },
];
