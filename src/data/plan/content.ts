/**
 * The OpenEye business plan. Text is inline Markdown plus [[source-id]]
 * citations (src/data/plan/sources.ts). Figures from the financial model are
 * computed (src/data/plan/model.ts), never typed in.
 */
import { byYear, cashOutQuarter, runScenario, scenarios, shared, usd } from "./model";
import { actuals2026, bottomUp } from "./facts";

export const PLAN_DATE = "19 December 2026";

export type ChartId = "market" | "prices" | "arr" | "revenue" | "funds";

export type PlanBlock =
  | { type: "p"; text: string }
  | { type: "h3"; text: string }
  | { type: "list"; items: string[] }
  | { type: "table"; caption: string; columns: string[]; rows: string[][]; numeric?: boolean }
  | { type: "note"; text: string }
  | { type: "chart"; chart: ChartId };

export interface PlanSection {
  id: string;
  title: string;
  blocks: PlanBlock[];
}

const years = {
  downside: byYear(runScenario("downside")),
  base: byYear(runScenario("base")),
  upside: byYear(runScenario("upside")),
};
const cashOut = {
  downside: cashOutQuarter(runScenario("downside")),
  base: cashOutQuarter(runScenario("base")),
  upside: cashOutQuarter(runScenario("upside")),
};
const base29 = years.base[2];
const up29 = years.upside[2];
const down29 = years.downside[2];
const raise = usd(shared.raise);
const int = (n: number) => Math.round(n).toLocaleString("en-US");
const pct = (n: number) => `${Math.round(n * 100)}%`;
const runsOut = (q: string | null) => (q ? `runs out in ${q}` : "lasts past 2029");

export const plan: PlanSection[] = [
  {
    id: "summary",
    title: "Executive summary",
    blocks: [
      { type: "p", text: "OpenEye gives AI agents and robots measurable sight. It is an open-source tool that pulls, runs and serves computer vision models on the user's own machine, and returns boxes, masks, depth and labels as structured data. Agents reach it through the Model Context Protocol (MCP), software through a REST API, and people through a command line. A hosted API covers anyone who doesn't want to run models." },
      { type: "p", text: "The timing comes from agents. MCP, the standard that connects agents to tools, passed 700 million SDK downloads a month in November 2026 [[mcp-700m]]. We counted 97,522 active servers in its official registry, and only 34 matched basic vision terms [[mcp-registry]]. Developers have also shown they will adopt simple local runners: Ollama, which does this for language models, reports over 8.9 million developers a month [[ollama-tc]]." },
      { type: "p", text: "The opening is narrower than \"AI can't see\". The best general models now find and count everyday objects well. They still take seconds and cents per image, need the image sent to a third party, and fall well short of people on depth and occlusion. Specialised models answer in milliseconds, on hardware the customer owns." },
      { type: "list", items: [
        "**Product today:** 13 models behind one command, a local and a remote MCP server, a hosted API for detection, description and text reading, and early fleet and governance tools. All of it is public under the MIT license [[oe-github]].",
        `**Stage:** pre-revenue, with one founder and very early adoption: $0 revenue, ${int(actuals2026.accounts)} accounts and ${int(actuals2026.downloadsSinceJune)} package downloads since June 2026 [[oe-pypi]].`,
        "**Business model:** free local software, pay-per-call hosted API, a proposed Team plan, and annual contracts for sites that run cameras and robots.",
        `**Plan:** a ${raise} round funds about two and a half years in the base case and takes OpenEye to ${usd(base29.arr)} of annual recurring revenue (ARR) by the end of 2029. The upside case reaches ${usd(up29.arr)}.`,
        "**Biggest risks:** adoption is unproven, well-funded rivals already ship vision MCP servers, and two of the local models carry an AGPL license that customers may need to buy out of.",
      ] },
    ],
  },
  {
    id: "company",
    title: "Company and current status",
    blocks: [
      { type: "p", text: "OpenEye is built by AW3 Technology, Inc. It was first shown at the Nebius.Build hackathon in San Francisco in March 2026 and open-sourced the same month. Version 0.3.0 added the hosted API in November, 0.3.1 added the remote MCP server, a listing in the official MCP registry and Windows support in December, and 0.4.0 added video tracking, six more models and multi-model serving on 19 December [[oe-github]]." },
      { type: "table", caption: "What exists and what doesn't, December 2026", columns: ["Area", "Available now", "Not yet"], rows: [
        ["Models", "Detection (RF-DETR, YOLOv8, YOLO26), prompted detection (Grounding DINO), segmentation (SAM 2, Grounded SAM 2), depth (Depth Anything V2 Small), pose, classification, text (RapidOCR), faces (YuNet), embeddings (CLIP) and robot actions (SmolVLA)", "Training and labelling, which stay with partner tools"],
        ["Agent access", "Local MCP server with 18 tools; remote server with 5", "OAuth sign-in for the remote server"],
        ["Hosted API", "Detection, scene description and text reading (OCR)", "Depth, segmentation and embeddings: built, not switched on"],
        ["Deployment", "Local server, camera streams, fleet control plane, policy presets, audit log", "A reference customer running them in production"],
        ["Business", "Accounts, API keys, credits and referrals", "Revenue, Team plan, signed contracts"],
      ] },
      { type: "table", numeric: true, caption: "2026 actuals, to 19 December", columns: ["", "2026"], rows: [
        ["Revenue", usd(actuals2026.revenue)],
        ["Paying customers", int(actuals2026.payingCustomers)],
        ["Signed contracts", int(actuals2026.contracts)],
        ["Accounts on openeye.sh, automated testers excluded", `${int(actuals2026.accounts)} (${int(actuals2026.accountsAll)} in all)`],
        ["PyPI downloads, 21 June to 18 December [[oe-pypi]]", int(actuals2026.downloadsSinceJune)],
        ["of which in November and December", int(actuals2026.downloadsByMonth[5].value + actuals2026.downloadsByMonth[6].value)],
        ["Website visitors, since 10 November", int(actuals2026.visitors)],
        ["Page views, since 10 November", int(actuals2026.pageViews)],
        ["Remote MCP server requests, since 23 November", int(actuals2026.mcpRequests)],
        ["Hosted image calls completed by customers", int(actuals2026.hostedCalls)],
        ["Releases [[oe-github]]", int(actuals2026.releases)],
        ["GitHub stars and forks [[oe-github]]", "2 and 1"],
      ] },
      { type: "p", text: "Figures without a source are OpenEye's own database and analytics; 2026 costs haven't been compiled. Public adoption is small. MCP requests run at about 1,200 a day at every hour, which points to automated monitors rather than people, and some downloads and visits are automated too. We treat these as a starting line. The plan's first job is to find out whether agents and their developers want this, before spending on sales." },
    ],
  },
  {
    id: "problem",
    title: "The problem",
    blocks: [
      { type: "p", text: "An agent that needs to know how many pallets are in a bay, or how far a person is from a robot, has two options today. Both have a cost." },
      { type: "h3", text: "Ask a general model" },
      { type: "p", text: "This works far better than it did a year ago. In Roboflow's December 2026 tests the best general model scored 72 mAP@50 on object detection with no training [[rf-vlm]], and the top models passed 90% on a counting benchmark that Roboflow has since retired [[rf-counting]]. What remains is speed, cost and control. On the same 100 pallet images, a general model took 23.8 seconds per request and a small detector trained for the job took 409 milliseconds, at about one forty-third of the cost [[rf-vlm]]." },
      { type: "p", text: "Spatial judgement is still weak. On one 2026 benchmark covering depth and layout, the best model scored 55% against 88% for people [[spatialab]]. On another, models that planned well fell to between 6% and 45% on questions about hidden objects [[vlm-3d]]. And only 7% of developers say they trust AI output for important decisions, against 48% who trust it when they can easily check it [[register-trust]]. A box on an image is easy to check. A sentence about it isn't." },
      { type: "h3", text: "Build a vision stack" },
      { type: "p", text: "The specialised models are excellent and mostly free, but each has its own runtime, weights, input size, output format and license. In a 2026 survey of more than 700 practitioners, only 34% of vision deployments had reached production [[voxel-survey]]. A review of published manufacturing systems found 77% still at prototype or pilot scale, even though reported accuracy often passed 95% [[sensors-review]]. Accuracy isn't the bottleneck. Getting models into a working system is." },
      { type: "note", text: "OpenEye addresses integration and serving. It doesn't fix poor data or domain shift, which the same survey names as leading causes of model failure." },
    ],
  },
  {
    id: "product",
    title: "Product",
    blocks: [
      { type: "p", text: "OpenEye makes a vision model as easy to use as a package. One command pulls it, one runs it, one serves it, and every model answers in the same JSON shape. Swapping a detector doesn't change the code that reads its output." },
      { type: "list", items: [
        "**For agents:** `openeye-mcp` runs on the user's machine, reads local files and needs no account. The remote server at openeye.sh/mcp needs nothing installed.",
        "**For developers:** a command line that pipes JSON, plus REST and WebSocket servers with the same `/v1` contract as the hosted API, so code can move between the two.",
        "**For operators:** a fleet control plane for devices and staged deployments, policy presets for robots and desktops, and an audit log of what was seen and decided.",
      ] },
      { type: "p", text: "There is early evidence that the combination works. A March 2026 study fed detector output to small open language models and raised counting accuracy by 6.6 points to 81.3% on the best one, while cutting inference time by 22% [[groundcount]]. The result covers small models, not frontier ones, and one of five models got worse. We found no published test of frontier agents with and without vision tools, so OpenEye will run one and publish it." },
      { type: "h3", text: "Safety is a supplement, not a certified function" },
      { type: "p", text: "OpenEye can flag people near a robot and ask it to stop. It isn't a certified safety system and must not be the only thing protecting a person. In one Fraunhofer test on a deliberately hard set, a machine-learning detector missed about 25% of people [[fraunhofer]]. OpenEye's stop signal should only ever add a stop on top of certified scanners, interlocks and emergency stops." },
    ],
  },
  {
    id: "why-now",
    title: "Why now",
    blocks: [
      { type: "list", items: [
        "**Agents have a standard socket.** Downloads of the main MCP package grew about tenfold in a year, from 40.8 million [[npm-prior]] to 415.9 million [[npm-now]] in comparable 30-day windows. ChatGPT, Cursor, Gemini, Microsoft Copilot and VS Code all support it [[mcp-clients]], and its foundation has 310 member organizations [[aaif]].",
        "**Agents are in daily work.** 59% of respondents to a 2026 Stack Overflow survey use agents at work, up from 31% a year earlier [[so-agents]].",
        "**Good detectors are now small and permissively licensed.** RF-DETR Nano scores 48.4 on COCO under Apache 2.0 [[rfdetr]], against 37.3 for YOLOv8n [[yolov8-docs]].",
        "**Hosted vision is being reshuffled.** AWS ended Panorama in May 2026 [[panorama]] and Lookout for Vision in October 2025 [[lookout]]. Microsoft retires Azure Image Analysis in September 2028 [[azure-ia]]. Moondream was acquired and announced the closure of its cloud [[moondream]].",
        "**Robots are arriving in volume.** Factories installed 603,307 industrial robots in 2025 [[ifr-industrial]], and professional service robot sales rose 24% to almost 250,000 [[ifr-service]]. Robotics startups raised $18.8 billion by 22 June 2026, more than in all of 2025 [[cb-robotics]].",
      ] },
      { type: "p", text: "The case against also deserves space. Gartner expects more than 40% of agentic AI projects to be cancelled by the end of 2027 [[gartner-cancel]]. The small number of vision servers in the MCP registry could mean an open field, or it could mean little demand. The first two milestones in this plan are designed to tell which." },
    ],
  },
  {
    id: "market",
    title: "Market",
    blocks: [
      { type: "p", text: "Published market sizes disagree widely, so we show the range and don't build on any single figure." },
      { type: "chart", chart: "market" },
      { type: "p", text: "Most computer vision spending is hardware: 71.5% by one estimate [[gvr-cv]] and 65.2% by another [[mordor-cv]]. OpenEye sells no cameras or chips. Taking hardware out leaves roughly $7 billion to $10 billion of software in 2025, by our arithmetic. Edge AI software is the closest category to what OpenEye does, and its 2026 estimates differ ninefold." },
      { type: "h3", text: "Bottom-up" },
      { type: "p", text: "We prefer to count buyers. SlashData puts professional developers building AI for edge devices at 11 million, 3.1 million of them in North America [[slash-edge]]. US Census data gives 97,890 manufacturing and warehousing sites with 20 or more employees [[census-cbp]]. The shares and prices below are our assumptions." },
      { type: "table", numeric: true, caption: "Serviceable market, first regions", columns: ["Segment", "Count", "Assumed share", "Assumed value a year", "Total"], rows: [
        ["Edge AI developers, North America", int(bottomUp.developersNorthAmerica), pct(bottomUp.payingShare), usd(bottomUp.apiYear), usd(bottomUp.developerValue)],
        ["US manufacturing and warehouse sites, 20+ staff", int(bottomUp.sitesUs), pct(bottomUp.siteShare), usd(shared.contractValue), usd(bottomUp.siteValue)],
        ["Total", "", "", "", usd(bottomUp.total)],
      ] },
      { type: "p", text: `The base case needs about ${((base29.arr / bottomUp.total) * 100).toFixed(2)}% of that by the end of 2029. One sign of room on existing hardware: ABI Research estimates that only 33% of installed surveillance cameras had video analytics in 2025 [[abi-cameras]].` },
    ],
  },
  {
    id: "customers",
    title: "Customers",
    blocks: [
      { type: "table", caption: "Who buys, and in what order", columns: ["Customer", "Job to be done", "Starts with", "Pays for"], rows: [
        ["Agent developers (first)", "Let an agent measure what is in an image or on a screen", "Free local MCP server", "Hosted calls when the agent runs in the cloud"],
        ["Robotics and edge teams (second)", "Run several vision models on devices without writing glue code", "Free CLI and local server", "Team plan for shared fleets, history and keys"],
        ["Warehouse and factory operators (third)", "Know what cameras see, on site, with a record of it", "A paid pilot on existing cameras", "Annual deployment contract"],
      ] },
      { type: "p", text: "The third group has a real problem. US warehousing recorded 4.5 injuries and illnesses per 100 full-time workers in 2025, about twice the private-industry rate of 2.3 [[bls-injury]], and 84 workers died in incidents involving forklifts and similar trucks in 2024 [[mheda]]. We won't claim OpenEye prevents injuries until a deployment shows it. Pilots will be sold on visibility and records." },
      { type: "p", text: "On-site processing is part of the appeal. In a February 2026 survey of 203 enterprise IT leaders, 91% said they would choose on-premises, private cloud or hybrid infrastructure over public cloud for AI on sensitive data [[cloudian]]. A storage vendor paid for that survey, so we read it as direction, not size." },
    ],
  },
  {
    id: "competition",
    title: "Competition",
    blocks: [
      { type: "p", text: "Roboflow and Ultralytics are the closest and strongest rivals. Both combine open source, a hosted API and an MCP server that can run inference. OpenEye isn't the first vision MCP server and doesn't claim to be." },
      { type: "table", caption: "Main alternatives", columns: ["Company", "Strength", "Funding", "MCP server", "Where OpenEye differs"], rows: [
        ["Roboflow", "Full platform from labelling to deployment; over 2 million developers, self-reported [[rf-home]]", "$40M Series B, 2024 [[rf-b]]", "Hosted, runs inference [[rf-mcp]]", "Local agent access with no account"],
        ["Ultralytics", "Makes YOLO, the default detector", "$30M Series A, 2025 [[ul-a]]", "Hosted, runs inference [[ul-mcp]]", "Several model families, with permissive options"],
        ["Viam", "Robot fleets and motion safety limits [[viam-home]]", "$117M in total [[viam-c]]", "Hosted, fleet and machine APIs [[viam-mcp]]", "Starts with one command, not a robotics platform"],
        ["ImageSorcery", "Local image editing, OCR and detection; 340 stars [[imagesorcery]]", "Community project", "Local", "More model types, hosted option, fleet tools"],
        ["Cloud vision APIs", "Scale and procurement", "Not applicable", "Not established", "Runs on the customer's hardware"],
        ["General AI models", "Already in the agent; improving fast", "Not applicable", "Not needed", "Speed, cost, local control, checkable output"],
      ] },
      { type: "h3", text: "What can be defended" },
      { type: "p", text: "The code is open and the models belong to others, so neither is a moat. Three things could become one. The first is being the tool agents and their developers reach for by default, earned through reliability and registry presence. The second is neutrality: rivals favour their own models or platforms, and the largest model hub has agreed to be bought by NVIDIA [[nvidia-hf]]. The third is the deployment record, meaning device, policy and audit data that a customer wouldn't want to rebuild. None is in place today." },
    ],
  },
  {
    id: "business-model",
    title: "Business model and pricing",
    blocks: [
      { type: "p", text: "Local use stays free. OpenEye charges when it runs the models, coordinates a team or takes responsibility for a deployment. Documented precedents exist for each: Ollama sells hosted plans beside a free local tool [[ollama-tc]], Roboflow sells credits and enterprise features [[rf-pricing]], and Hugging Face passed a $100 million annual run rate driven mainly by enterprise customers [[hf-revenue]]." },
      { type: "table", caption: "Revenue streams", columns: ["Stream", "Price in this plan", "Status", "Gross margin assumed"], rows: [
        ["Hosted API", `Pay per call; ${usd(shared.apiSpendPerMonth)} a month for an average paying account`, "Live, pre-revenue", pct(shared.grossMargin.api)],
        ["Team plan", `${usd(shared.teamPricePerMonth)} a month`, "Proposed", pct(shared.grossMargin.team)],
        ["Deployment contract", `${usd(shared.contractValue)} a year`, "Proposed", pct(shared.grossMargin.contracts)],
      ] },
      { type: "h3", text: "Detection is a commodity" },
      { type: "chart", chart: "prices" },
      { type: "p", text: "These list prices cap what OpenEye can charge for plain detection [[rf-pricing]] [[aws-price]] [[azure-price]] [[google-price]]. The hosted API's role is convenience and a path to the paid plans. It shouldn't be the main profit source." },
      { type: "h3", text: "Cost to serve" },
      { type: "list", items: [
        "**Detection:** about $0.09 per 1,000 calls, assuming two seconds of CPU and 2 GB of memory for 2.5 seconds at Vercel's list prices [[vercel-price]]. This is an estimate, not a measurement.",
        "**Description:** about $2 per 1,000 calls, assuming 2,000 input and 400 output tokens at OpenRouter's price for Qwen2.5-VL 72B [[openrouter]].",
        "**Payments:** Stripe takes 2.9% plus $0.30 [[stripe]]. That is 8.9% of a $5 purchase and 4.4% of a $20 one, so credit packs should start at $20.",
      ] },
      { type: "p", text: "Raw margins look much higher than the margins we assume. Support, free usage and hosting close the gap: companies building AI products averaged 45% gross margin in 2025 and projected 53% for 2026 [[iconiq]]." },
    ],
  },
  {
    id: "go-to-market",
    title: "Go to market",
    blocks: [
      { type: "h3", text: "Stage 1: become a default agent tool (first half of 2027)" },
      { type: "list", items: [
        "Publish a benchmark of frontier agents with and without OpenEye's tools, covering accuracy, time and cost, with the code and the cases where tools don't help.",
        "Make first use take under a minute in Claude, Cursor, VS Code and ChatGPT, and keep registry and directory listings current.",
        "Write for the questions developers already search for, such as counting objects, finding items by description and checking screenshots.",
        "Offer a migration guide for Azure Image Analysis users, who have until September 2028 [[azure-ia]].",
      ] },
      { type: "h3", text: "Stage 2: teams with devices (second half of 2027)" },
      { type: "list", items: [
        "Prove the new ROS 2 connector and camera streams with real robots, then launch the Team plan.",
        "Recruit five design partners among robotics and edge teams. They get direct support and OpenEye gets permission to publish results.",
      ] },
      { type: "h3", text: "Stage 3: site deployments (from late 2027)" },
      { type: "list", items: [
        "Sell fixed-scope pilots on cameras the customer already owns, converting to an annual contract.",
        "Work through robot integrators, who already hold the customer relationship and the safety responsibility.",
      ] },
      { type: "p", text: `The funnel assumes ${pct(scenarios.base.apiConversion)} of sign-ups pay for the API and ${(scenarios.base.teamConversion * 100).toFixed(1)}% take a Team plan. A 2023 survey put the median for developer products at 5% and called 3% to 5% good for self-serve freemium [[conversion]]. We found no reliable benchmark for turning open-source installs into sign-ups, so that step is measured from month one.` },
    ],
  },
  {
    id: "roadmap",
    title: "Roadmap and milestones",
    blocks: [
      { type: "table", caption: "Milestones and the decision each one informs", columns: ["When", "Deliver", "Measure", "If it misses"], rows: [
        ["Q1 2027", "Publish the agent benchmark; show license notices at install", `${int(scenarios.base.firstQuarterSignups)} sign-ups in the quarter`, "Interview users before building more"],
        ["Q2 2027", "One-minute setup in four major clients; close the round", "Weekly active MCP users, tracked with consent", "Cut spend to the founder only"],
        ["Q3 2027", "First engineer; ROS 2 connector proven on robots; Team plan", "Five design partners", "Drop the Team plan and focus on the API"],
        ["Q4 2027", "First paid deployment; Cyber Resilience Act readiness", `${usd(years.base[0].arr)} ARR`, "Delay the solutions hire"],
        ["2028", "Multi-camera sites; repeatable pilot package", `${usd(years.base[1].arr)} ARR and ${int(years.base[1].contracts)} active contracts`, "Choose between the developer and site businesses"],
        ["2029", "Partner-led deployments", `${usd(base29.arr)} ARR and ${int(base29.contracts)} active contracts`, "Run for break-even on existing customers"],
      ] },
    ],
  },
  {
    id: "team",
    title: "Team and operations",
    blocks: [
      { type: "p", text: "**William Schulz, founder and lead.** Previously worked in software engineering across ML infrastructure and robotics systems. OpenEye has one founder and no employees, which is a real dependency. The first hires address it." },
      { type: "table", caption: "Hiring plan, base case", columns: ["Role", "Start", "Salary", "Why this order"], rows: [
        ["Founding engineer", "Q3 2027", usd(shared.salaries.engineer), "Removes the single point of failure and owns the runtime and models"],
        ["Solutions engineer", "Q4 2028", usd(shared.salaries.solutions), "Added once pilots are repeatable enough to hand over"],
      ] },
      { type: "p", text: "Salaries sit above the US median of $135,980 for software developers [[bls-dev]]. The model adds 25% for payroll tax and benefits. Infrastructure is serverless and scales with use, so there is little fixed cost." },
    ],
  },
  {
    id: "regulation",
    title: "Regulation and licensing",
    blocks: [
      { type: "p", text: "Two areas could stop the business if handled badly: model licenses, and how the safety features are described. This section is our reading and needs a lawyer's review." },
      { type: "h3", text: "Model licenses" },
      { type: "p", text: "OpenEye's MIT license covers its own code, not the models it runs. Ultralytics states that its YOLO models are AGPL-3.0 by default and that commercial use behind an API needs either open-sourcing the whole project or an Enterprise License [[ul-license]]. The hosted detection endpoint therefore runs RF-DETR Nano, which is Apache 2.0 [[rfdetr]]. YOLO stays available for local use with its license shown." },
      { type: "table", caption: "Licenses of the models OpenEye uses", columns: ["Model", "License", "Action"], rows: [
        ["YOLOv8, YOLO26", "AGPL-3.0 or paid [[ul-license]]", "Not used in the hosted API; show a notice at install"],
        ["RF-DETR Nano to Large", "Apache 2.0; some other sizes need a paid plan [[rfdetr]]", "Use Nano to Large only"],
        ["SAM 2", "Apache 2.0 [[sam2-license]]", "None"],
        ["Depth Anything V2 Small", "Apache 2.0; larger sizes are non-commercial [[depth-license]]", "Keep to Small"],
        ["Qwen2.5-VL 72B", "Qwen License, with conditions [[qwen-license]]", "Confirm terms; compare newer models"],
      ] },
      { type: "h3", text: "Rules that apply" },
      { type: "table", caption: "Status on 19 December 2026", columns: ["Rule", "What it means here", "Date"], rows: [
        ["EU AI Act", "High-risk duties were delayed. Biometric identification and worker monitoring come first [[ai-omnibus]]", "2 Dec 2027; products 2 Aug 2028"],
        ["EU AI Act, emotion inference at work", "Already banned, with medical and safety exceptions [[ai-act]]. OpenEye will exclude it by contract", "In force"],
        ["EU Machinery Regulation", "Applies to new machinery [[machinery]]. It adds logging duties for some autonomous systems, which the audit log can support [[machinery-text]]", "20 Jan 2027"],
        ["EU Cyber Resilience Act", "Selling services around open source points to manufacturer duties. Incident reporting already applies to products in scope [[cra]]", "Main duties 11 Dec 2027"],
        ["Illinois BIPA", "$1,000 to $5,000 per person for biometric violations [[bipa]]. OpenEye can detect and blur faces but doesn't recognise whose they are", "In force"],
      ] },
      { type: "p", text: "The Commission's draft guidance names a vision system that detects people in a robot cell and triggers a stop as an example of a safety component [[ai-draft]]. It adds that a disclaimer isn't enough if marketing promotes the excluded use [[ai-draft-general]]. The website, demos and documentation will be reviewed so they don't describe OpenEye as injury prevention." },
    ],
  },
  {
    id: "financials",
    title: "Financial plan",
    blocks: [
      { type: "note", text: "OpenEye has no revenue history. Every figure from 2027 on is a projection built from stated assumptions. Read it as a test of what has to be true." },
      { type: "chart", chart: "arr" },
      { type: "table", numeric: true, caption: "Three scenarios", columns: ["", "2027", "2028", "2029"], rows: (["downside", "base", "upside"] as const).flatMap((id) => [
        [`**${scenarios[id].label}:** revenue`, ...years[id].map((y) => usd(y.revenue))],
        [`${scenarios[id].label}: ARR at year end`, ...years[id].map((y) => usd(y.arr))],
        [`${scenarios[id].label}: cash at year end`, ...years[id].map((y) => usd(y.cash))],
      ]) },
      { type: "list", items: (["downside", "base", "upside"] as const).map((id) => `**${scenarios[id].label}.** ${scenarios[id].summary} Cash ${runsOut(cashOut[id])}.`) },
      { type: "h3", text: "Base case in detail" },
      { type: "chart", chart: "revenue" },
      { type: "table", numeric: true, caption: "Base case, USD. 2026 is actual, later years are projected", columns: ["", "2026", "2027", "2028", "2029"], rows: [
        ["Sign-ups", int(actuals2026.accounts), ...years.base.map((y) => int(y.signups))],
        ["Paying self-serve accounts, year end", int(actuals2026.payingCustomers), ...years.base.map((y) => int(y.payingAccounts))],
        ["Active contracts, year end", int(actuals2026.contracts), ...years.base.map((y) => int(y.contracts))],
        ["Hosted API revenue", usd(0), ...years.base.map((y) => usd(y.revenueApi))],
        ["Team plan revenue", usd(0), ...years.base.map((y) => usd(y.revenueTeam))],
        ["Contract revenue", usd(0), ...years.base.map((y) => usd(y.revenueContracts))],
        ["**Total revenue**", usd(actuals2026.revenue), ...years.base.map((y) => usd(y.revenue))],
        ["Gross profit", usd(0), ...years.base.map((y) => usd(y.grossProfit))],
        ["Gross margin", "n/a", ...years.base.map((y) => pct(y.grossMargin))],
        ["Operating costs", "Not compiled", ...years.base.map((y) => usd(y.operatingCost))],
        ["Net cash before funding", "Not compiled", ...years.base.map((y) => usd(y.netCash))],
        ["People", "1", ...years.base.map((y) => int(y.headcount))],
      ] },
      { type: "h3", text: "Assumptions" },
      { type: "table", numeric: true, caption: "Inputs that differ by scenario", columns: ["Input", "Downside", "Base", "Upside"], rows: [
        ["Sign-ups in Q1 2027", ...(["downside", "base", "upside"] as const).map((id) => int(scenarios[id].firstQuarterSignups))],
        ["Quarterly sign-up growth, 2027 / 2028 / 2029", ...(["downside", "base", "upside"] as const).map((id) => scenarios[id].signupGrowth.map(pct).join(" / "))],
        ["Sign-ups that pay for the API", ...(["downside", "base", "upside"] as const).map((id) => pct(scenarios[id].apiConversion))],
        ["Sign-ups that take a Team plan", ...(["downside", "base", "upside"] as const).map((id) => `${(scenarios[id].teamConversion * 100).toFixed(1)}%`)],
        ["Contracts signed over three years", ...(["downside", "base", "upside"] as const).map((id) => int(scenarios[id].newContracts.reduce((a, b) => a + b, 0)))],
      ] },
      { type: "p", text: `All scenarios assume ${pct(shared.selfServeQuarterlyChurn)} of self-serve accounts and ${pct(shared.contractQuarterlyChurn)} of contracts are lost each quarter. Income tax, interest and grants are left out.` },
      { type: "p", text: `The base case stays under $1 million of ARR on purpose. Across 6,525 software companies, 13.4% reached $1 million in under three years [[chartmogul]]. Median annual growth for AI-native companies below that mark was 100% [[growth]]; the base case grows ${pct(base29.arr / years.base[1].arr - 1)} in 2029, so it already asks for better than typical. The upside is the venture case: ${usd(up29.arr)} approaches the $2 million to $5 million of ARR where Series A conversations generally start [[crv-a]].` },
    ],
  },
  {
    id: "funding",
    title: "Funding and use of funds",
    blocks: [
      { type: "p", text: `The plan is built around ${raise} arriving in Q2 2027. In the base case that cash ${runsOut(cashOut.base)}. The median gap between seed and Series A was 664 days, about 22 months, for companies that made it [[carta-saastr]], so the round leaves room for slippage.` },
      { type: "chart", chart: "funds" },
      { type: "p", text: `${raise} is well below the $3.0 million median US seed round, which came at an $18.3 million pre-money valuation [[pitchbook-saastr]]. Those medians cover only companies that closed. OpenEye is pre-revenue with one founder, so this plan doesn't assume it would match them, and it sets no valuation.` },
      { type: "h3", text: "Other sources" },
      { type: "list", items: [
        "**NSF SBIR/STTR Phase I:** up to $305,000, with a 4 March 2027 deadline after an invited pitch [[nsf]]. The agent benchmark and verified perception are the likeliest research topics. Not included in the model.",
        "**Cloud and hardware credits:** useful for GPU testing, but not counted.",
      ] },
      { type: "p", text: `If the downside plays out, cash ${runsOut(cashOut.downside)} with ${usd(down29.arr)} of ARR. The response would be to cut costs before then and concentrate on whichever customer group is paying.` },
      { type: "note", text: "This document is for information. It isn't an offer to sell securities or a solicitation of an offer to buy them. Any offer would be made only through definitive documents and under applicable law." },
    ],
  },
  {
    id: "risks",
    title: "Risks",
    blocks: [
      { type: "table", caption: "Main risks, most serious first", columns: ["Risk", "Why it matters", "Response", "Early sign"], rows: [
        ["Nobody needs it", "Adoption is tiny, and few vision servers exist in the registry", "Benchmark and user interviews before hiring", "Sign-ups below half of plan for two quarters"],
        ["General models get cheap and fast", "They already count and detect well", "Focus on local, real-time and checkable uses", "A general model under one second at a tenth of a cent"],
        ["Larger rivals add local, account-free agents", "Roboflow and Ultralytics have the models, users and money", "Stay neutral, support their models, win on setup time", "A local MCP release from either"],
        ["License dispute", "The local YOLO models are AGPL, and the hosted API used one until December 2026", "Hosted detection now runs RF-DETR Nano; legal review", "Any notice from a rights holder"],
        ["A person is hurt near a deployment", "Harm, liability and loss of trust", "Never the only safeguard; contract terms; insurance before the first site", "A customer removing certified protection"],
        ["One founder", "Work stops if the founder does", "Engineer as first hire; public code and docs", "Releases slipping"],
        ["Supplier change", "Description runs on one model through one gateway", "Test a second model and provider each quarter", "Price or availability notices"],
        ["Name confusion", "Other companies use the OpenEye name, including a security-camera maker", "Always say OpenEye CLI; trademark search before marketing spend", "Support requests meant for others"],
      ] },
    ],
  },
  {
    id: "method",
    title: "How this plan was made",
    blocks: [
      { type: "p", text: `Research was done on ${PLAN_DATE}. Official statistics and first-party documents were used where they exist. Vendor claims are named as such, and syndicated market reports appear only as ranges. Every source below was opened that day; figures found only in search results were left out.` },
      { type: "p", text: "Three things we looked for and didn't find: an independent count of computer vision developers, a reliable conversion rate from open-source installs to paid accounts, and a test of frontier agents with and without dedicated vision tools." },
    ],
  },
];
