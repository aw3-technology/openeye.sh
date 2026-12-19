import type { ReactNode } from "react";
import type { DeckSlide } from "@/components/deck/DeckPlayer";
import { Cite } from "@/components/plan/CitedText";
import { ArrChart, BottomUpChart, FundsChart, MarketChart, PriceChart } from "@/components/plan/charts";
import { citationNumber } from "@/data/plan/citations";
import { PLAN_DATE } from "@/data/plan/content";
import { bottomUp } from "@/data/plan/facts";
import { byYear, cashOutQuarter, runScenario, scenarios, shared, usd } from "@/data/plan/model";
import { getSource, type SourceId } from "@/data/plan/sources";
import logo from "@/assets/openeye-logo-horizontal-dark.png";
import logoLight from "@/assets/openeye-logo-horizontal.png";

/** Absolute, so links also work from the PDF. */
const planSource = (id: string) => `https://openeye.sh/business-plan#source-${id}`;

/** Sources cited on the slides, listed on the last one. Checked by a test. */
export const deckSources: SourceId[] = [
  "oe-github", "oe-pypi", "mcp-registry", "ollama-tc", "rf-vlm", "rf-counting", "spatialab",
  "register-trust", "voxel-survey", "npm-prior", "npm-now", "rfdetr", "yolov8-docs", "so-agents", "panorama", "azure-ia",
  "gartner-cancel", "fbi-cv", "gvr-cv", "mordor-cv", "mordor-edge", "gmi-edge", "mm-edge",
  "slash-edge", "census-cbp", "rf-pricing", "aws-price", "azure-price", "google-price", "rf-mcp", "ul-mcp", "viam-mcp",
  "ul-license", "conversion", "chartmogul", "crv-a", "carta-saastr", "ai-draft",
];

const S = ({ id }: { id: SourceId }) => <Cite id={id} href={planSource(id)} />;

function Slide({ title, children, className = "" }: { title?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={`pitch-slide ${className}`}>
      {title && <h2 className="pitch-title">{title}</h2>}
      <div className="pitch-content">{children}</div>
    </div>
  );
}

/** A figure held in a detection box; the tab names where it came from. */
function Lock({ value, tag, children }: { value: ReactNode; tag: ReactNode; children: ReactNode }) {
  return (
    <div className="pitch-lock">
      <span className="pitch-lock-tag">{tag}</span>
      <i /><i /><i /><i />
      <div className="pitch-lock-value">{value}</div>
      <p>{children}</p>
    </div>
  );
}

function Point({ head, children }: { head: ReactNode; children: ReactNode }) {
  return (
    <div className="pitch-point">
      <h3>{head}</h3>
      <p>{children}</p>
    </div>
  );
}

const base = byYear(runScenario("base"));
const up = byYear(runScenario("upside"));
const baseCashOut = cashOutQuarter(runScenario("base"));
const raise = usd(shared.raise);

export const pitchSlides: DeckSlide[] = [
  {
    id: "title",
    content: (
      <Slide className="pitch-cover">
        <img src={logo} alt="OpenEye" className="logo-dark" />
        <img src={logoLight} alt="OpenEye" className="logo-light" />
        <h1>Measurable sight for AI agents and robots</h1>
        <p>Pitch deck, {PLAN_DATE}. AW3 Technology, Inc.</p>
      </Slide>
    ),
  },
  {
    id: "problem",
    content: (
      <Slide title="Agents can describe an image. Measuring one is slow, costly and off-site.">
        <div className="pitch-cols-2">
          <Lock value="23.8 s" tag="General model, per image">
            to find pallets in a photo, against 409 ms for a small detector trained for the job, at about 43 times the cost <S id="rf-vlm" />
          </Lock>
          <Lock value="55%" tag="Best model, spatial reasoning">
            on a 2026 benchmark that covers depth and layout. People scored 88% <S id="spatialab" />
          </Lock>
        </div>
        <p className="pitch-foot">
          General models have closed much of the gap on counting, where the best now pass 90% <S id="rf-counting" />. Speed, cost, local
          control and checkable answers are what's left, and 48% of developers trust AI output only when they can easily verify it <S id="register-trust" />.
        </p>
      </Slide>
    ),
  },
  {
    id: "gap",
    content: (
      <Slide title="The right models exist. Getting them into a working system is the hard part.">
        <div className="pitch-split">
          <Lock value="34%" tag="Vision deployments in production">
            in a 2026 survey of more than 700 practitioners. The rest were still in testing or research <S id="voxel-survey" />
          </Lock>
          <div className="pitch-stack">
            <Point head="Every model is its own project">Detection, depth and segmentation each bring a runtime, weights, input size and output format.</Point>
            <Point head="Agents can't reach them">Without a tool interface, an agent falls back on guessing from pixels.</Point>
            <Point head="Licenses differ by model and by size">Teams often find out after they ship.</Point>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "solution",
    content: (
      <Slide title="OpenEye makes a vision model as easy to use as a package">
        <div className="pitch-split pitch-split-code">
          <pre>
            <code>{`$ openeye pull rfdetr
$ openeye run rfdetr dock.jpg

{
  "model": "rfdetr",
  "objects": [
    {
      "label": "person",
      "confidence": 0.94,
      "bbox": { "x": 0.41, "y": 0.22,
                "w": 0.08, "h": 0.31 }
    }
  ]
}`}</code>
            <span className="pitch-caption">Illustrative output</span>
          </pre>
          <div className="pitch-stack">
            <Point head="One command, one format">Seven models answer in the same JSON, so swapping one doesn't break your code.</Point>
            <Point head="Built for agents">Claude, Cursor and other MCP clients can pull, run and serve models themselves.</Point>
            <Point head="Runs where the images are">On a laptop, a server or an edge device. A hosted API covers everyone else.</Point>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "product",
    content: (
      <Slide title="The product is built and public. Production use isn't proven yet.">
        <table className="pitch-table">
          <thead><tr><th>Area</th><th>Available now</th><th>Not yet</th></tr></thead>
          <tbody>
            <tr><th>Models</th><td>Detection, open-vocabulary detection, segmentation, depth, robot actions</td><td>Training and labelling</td></tr>
            <tr><th>Agent access</th><td>Local MCP server with 12 tools, remote server with 4</td><td>OAuth sign-in</td></tr>
            <tr><th>Hosted API</th><td>Detection and scene description</td><td>Depth, segmentation, streaming</td></tr>
            <tr><th>Deployment</th><td>Fleet control plane, policy presets, audit log</td><td>A reference customer</td></tr>
          </tbody>
        </table>
        <p className="pitch-foot">MIT licensed, on GitHub and PyPI <S id="oe-github" /></p>
      </Slide>
    ),
  },
  {
    id: "why-now",
    content: (
      <Slide title="Agents now have a standard socket for tools, and few of those tools can see">
        <div className="pitch-cols-2">
          <Lock value="10×" tag="MCP package downloads, one year">
            from 40.8 million <S id="npm-prior" /> to 415.9 million <S id="npm-now" /> in comparable 30-day windows
          </Lock>
          <Lock value="34 of 97,522" tag="Registry servers matching vision terms">
            by our keyword count of the official registry on 19 December 2026 <S id="mcp-registry" />
          </Lock>
        </div>
        <div className="pitch-cols-3">
          <Point head="Agents are at work">59% of surveyed developers use them, up from 31% <S id="so-agents" /></Point>
          <Point head="Small models got good">RF-DETR Nano scores 48.4 on COCO under Apache 2.0 <S id="rfdetr" />; YOLOv8n scores 37.3 <S id="yolov8-docs" /></Point>
          <Point head="Cloud vision is being retired">AWS Panorama ended in May 2026 <S id="panorama" />; Azure Image Analysis ends in 2028 <S id="azure-ia" /></Point>
        </div>
      </Slide>
    ),
  },
  {
    id: "market",
    content: (
      <Slide title={`We count buyers: about ${usd(bottomUp.total)} a year in our first regions`}>
        <div className="pitch-cols-2 pitch-top">
          <div className="pitch-chart">
            <h3>Bottom-up</h3>
            <BottomUpChart />
            <p>
              {bottomUp.sitesUs.toLocaleString("en-US")} sites with 20+ staff <S id="census-cbp" /> × {bottomUp.siteShare * 100}% × {usd(shared.contractValue)}.{" "}
              {(bottomUp.developersNorthAmerica / 1e6).toFixed(1)} million developers <S id="slash-edge" /> × {bottomUp.payingShare * 100}% × {usd(bottomUp.apiYear)}. Shares and prices are our assumptions.
            </p>
          </div>
          <div className="pitch-chart">
            <h3>Analyst estimates for 2026</h3>
            <MarketChart citeHref={planSource} />
            <p>They disagree up to ninefold, so nothing in this deck depends on them.</p>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "model",
    content: (
      <Slide title="Local use is free. Customers pay for hosting, teams and deployments.">
        <div className="pitch-cols-2 pitch-top">
          <table className="pitch-table">
            <thead><tr><th>Stream</th><th>Price assumed</th><th>Status</th></tr></thead>
            <tbody>
              <tr><th>Hosted API</th><td>{usd(shared.apiSpendPerMonth)} a month, average account</td><td>Live, pre-revenue</td></tr>
              <tr><th>Team plan</th><td>{usd(shared.teamPricePerMonth)} a month</td><td>Proposed</td></tr>
              <tr><th>Deployment</th><td>{usd(shared.contractValue)} a year</td><td>Proposed</td></tr>
            </tbody>
          </table>
          <div className="pitch-chart">
            <h3>Detection is a commodity: list price per 1,000 images</h3>
            <PriceChart citeHref={planSource} />
            <p>The API is the way in. Contracts carry {Math.round((base[2].revenueContracts / base[2].revenue) * 100)}% of base-case revenue in 2029.</p>
          </div>
        </div>
      </Slide>
    ),
  },
  {
    id: "competition",
    content: (
      <Slide title="Strong rivals already ship vision tools for agents. They start from a hosted account.">
        <table className="pitch-table">
          <thead><tr><th /><th>Local agent tools, no account</th><th>Several model families</th><th>Hosted inference</th><th>Device fleet</th></tr></thead>
          <tbody>
            <tr className="pitch-own"><th>OpenEye</th><td>Yes</td><td>Yes</td><td>Two endpoints</td><td>Early</td></tr>
            <tr><th>Roboflow</th><td>Hosted MCP server <S id="rf-mcp" /></td><td>Yes</td><td>Yes</td><td>Enterprise add-on <S id="rf-pricing" /></td></tr>
            <tr><th>Ultralytics</th><td>Hosted MCP server <S id="ul-mcp" /></td><td>YOLO first</td><td>Yes</td><td>Not established</td></tr>
            <tr><th>Viam</th><td>Hosted MCP server <S id="viam-mcp" /></td><td>Through its platform</td><td>Yes</td><td>Yes</td></tr>
          </tbody>
        </table>
        <p className="pitch-foot">
          What could last: being the tool agents reach for by default, staying neutral between model makers, and holding the deployment record.
          None of these is in place yet.
        </p>
      </Slide>
    ),
  },
  {
    id: "gtm",
    content: (
      <Slide title="Win agent developers first, then teams with devices, then sites">
        <ol className="pitch-steps">
          <li>
            <span>First half of 2027</span>
            <h3>Agent developers</h3>
            <p>Publish a benchmark of agents with and without vision tools. Get setup under a minute in four major clients.</p>
          </li>
          <li>
            <span>Second half of 2027</span>
            <h3>Robotics and edge teams</h3>
            <p>ROS 2 adapter, multi-camera support and a Team plan, built with five design partners.</p>
          </li>
          <li>
            <span>From late 2027</span>
            <h3>Warehouses and factories</h3>
            <p>Fixed-scope pilots on existing cameras, sold with robot integrators, converting to annual contracts.</p>
          </li>
        </ol>
        <p className="pitch-foot">
          The base case assumes {scenarios.base.apiConversion * 100}% of sign-ups pay. The median for developer products was 5% in a 2023 survey <S id="conversion" />.
        </p>
      </Slide>
    ),
  },
  {
    id: "traction",
    content: (
      <Slide title="It's early: the code has shipped, and adoption is the thing to prove">
        <div className="pitch-cols-3 pitch-locks">
          <Lock value="247" tag="Package downloads, last month">from PyPI, including automated installs <S id="oe-pypi" /></Lock>
          <Lock value="3" tag="Published releases">since March 2026, plus a hosted API, a remote MCP server and a registry listing <S id="oe-github" /></Lock>
          <Lock value="$0" tag="Revenue">OpenEye is pre-revenue, with no signed contracts</Lock>
        </div>
        <p className="pitch-foot">
          The category has a precedent. Ollama does for language models what OpenEye does for vision models, and reports over 8.9 million developers a month <S id="ollama-tc" />.
        </p>
      </Slide>
    ),
  },
  {
    id: "financials",
    content: (
      <Slide title={`Base case: ${usd(base[2].arr)} of recurring revenue by the end of 2029`}>
        <div className="pitch-split pitch-split-chart">
          <div className="pitch-chart"><ArrChart /></div>
          <div className="pitch-stack">
            <Point head="Base is deliberately modest">Only 13.4% of software companies reach $1 million of recurring revenue in under three years <S id="chartmogul" /></Point>
            <Point head="Upside is the venture case">{usd(up[2].arr)} approaches the $2 million to $5 million where Series A talks generally start <S id="crv-a" /></Point>
            <Point head="What moves it">Sign-up growth and the number of deployment contracts</Point>
          </div>
        </div>
        <p className="pitch-foot">Projections from stated assumptions. OpenEye has no revenue history.</p>
      </Slide>
    ),
  },
  {
    id: "risks",
    content: (
      <Slide title="What could stop us, and what we do about it">
        <table className="pitch-table">
          <thead><tr><th>Risk</th><th>Response</th></tr></thead>
          <tbody>
            <tr><th>Agents don't need it. Gartner expects over 40% of agentic projects to be cancelled by the end of 2027 <S id="gartner-cancel" /></th><td>Test demand with the benchmark and user interviews before hiring</td></tr>
            <tr><th>The hosted detector runs a YOLO model that is AGPL or paid <S id="ul-license" /></th><td>Move to RF-DETR Nano, which is Apache 2.0, as the first milestone</td></tr>
            <tr><th>Draft EU guidance treats vision that stops a robot as a safety component <S id="ai-draft" /></th><td>Only ever supplement certified protection, and say so everywhere</td></tr>
            <tr><th>Rivals add local, account-free agent tools</th><td>Support their models, stay neutral, win on setup time</td></tr>
          </tbody>
        </table>
      </Slide>
    ),
  },
  {
    id: "team",
    content: (
      <Slide title="One founder today, with the first hire already planned around that risk">
        <div className="pitch-cols-3 pitch-team">
          <Point head="William Schulz, founder and lead">Previously worked in software engineering across ML infrastructure and robotics systems.</Point>
          <Point head="Founding engineer, Q3 2027">Owns the runtime and models, and removes the single point of failure.</Point>
          <Point head="Solutions engineer, Q4 2028">Joins once pilots are repeatable enough to hand over.</Point>
        </div>
      </Slide>
    ),
  },
  {
    id: "funding",
    content: (
      <Slide title={`${raise} funds the base case until ${baseCashOut}`}>
        <div className="pitch-cols-2 pitch-top">
          <div className="pitch-chart">
            <h3>Planned spending, Q2 2027 to Q4 2028</h3>
            <FundsChart />
            <p>The rest of the round and gross profit carry the company into 2029.</p>
          </div>
          <div className="pitch-stack">
            <Point head="By the end of 2027">Permissive hosted detector, published benchmark, Team plan, first paid deployment</Point>
            <Point head="By the end of 2028">{usd(base[1].arr)} of recurring revenue and {Math.round(base[1].contracts)} active contracts</Point>
            <Point head="Room for delay">Companies that reached Series A took a median of 22 months after seed <S id="carta-saastr" /></Point>
          </div>
        </div>
        <p className="pitch-foot">
          For information only. This isn't an offer to sell securities or a solicitation of an offer to buy them.
        </p>
      </Slide>
    ),
  },
  {
    id: "close",
    content: (
      <Slide className="pitch-cover">
        <img src={logo} alt="OpenEye" className="logo-dark" />
        <img src={logoLight} alt="OpenEye" className="logo-light" />
        <h1>Try it, then tell us what your agent couldn't see</h1>
        <p className="pitch-command">pipx install openeye-sh</p>
        <p>contact@aw3.tech. The full plan is at openeye.sh/business-plan.</p>
      </Slide>
    ),
  },
  {
    id: "sources",
    content: (
      <Slide title="Sources">
        <ol className="pitch-sources">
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
        <p className="pitch-foot">Numbers match the business plan, which adds dates and notes on each source.</p>
      </Slide>
    ),
  },
];
