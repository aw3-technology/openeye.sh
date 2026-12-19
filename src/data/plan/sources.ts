/**
 * Sources cited by the business plan and pitch deck. Every page was opened on
 * 19 December 2026. Cite one with [[id]] in plan text; numbers are assigned in
 * order of first appearance in the plan and reused by the deck.
 */
export interface Source {
  publisher: string;
  title: string;
  /** Publication or data date. */
  date: string;
  url: string;
  /** Shown after the entry when the reader should weigh the source differently. */
  caution?: string;
}

const VENDOR = "Company-reported or vendor-run figure.";
const SYNDICATED = "Syndicated market report; the method isn't public.";

export const sources = {
  // OpenEye's own public record
  "oe-github": { publisher: "GitHub", title: "aw3-technology/openeye.sh: source code, releases and license", date: "Dec 2026", url: "https://github.com/aw3-technology/openeye.sh" },
  "oe-pypi": { publisher: "PyPI Stats", title: "openeye-sh download stats", date: "19 Dec 2026", url: "https://pypistats.org/packages/openeye-sh", caution: "Counts installs, including automated ones, not users." },

  // Market
  "gvr-cv": { publisher: "Grand View Research", title: "Computer Vision Market", date: "Jul 2026", url: "https://www.grandviewresearch.com/industry-analysis/computer-vision-market", caution: SYNDICATED },
  "mordor-cv": { publisher: "Mordor Intelligence", title: "Computer Vision Market", date: "Sep 2026", url: "https://www.mordorintelligence.com/industry-reports/computer-vision-market", caution: SYNDICATED },
  "fbi-cv": { publisher: "Fortune Business Insights, listed by GII Research", title: "Computer Vision Market Size, Share, Growth and Global Industry Analysis", date: "Feb 2026", url: "https://www.giiresearch.com/report/fbs1980148-computer-vision-market-size-share-growth-global.html", caution: SYNDICATED },
  "mordor-edge": { publisher: "Mordor Intelligence", title: "Edge AI Software Market", date: "May 2026", url: "https://www.mordorintelligence.com/industry-reports/edge-ai-software-market", caution: SYNDICATED },
  "gmi-edge": { publisher: "Global Market Insights", title: "Edge AI Software Market", date: "Sep 2026", url: "https://www.gminsights.com/industry-analysis/edge-ai-software-market", caution: SYNDICATED },
  "mm-edge": { publisher: "MarketsandMarkets", title: "Edge AI Software Market", date: "Sep 2026", url: "https://www.marketsandmarkets.com/Market-Reports/edge-ai-software-market-70030817.html", caution: SYNDICATED },
  "slash-edge": { publisher: "SlashData", title: "11 million edge AI developers worldwide", date: "Feb 2026 (Q3 2025 data)", url: "https://www.slashdata.co/post/rapid-growth-in-edge-ai-developers-and-where-the-opportunity-lies" },
  "census-cbp": { publisher: "US Census Bureau", title: "County Business Patterns, US file (NAICS 31-33 and 493)", date: "2023 data", url: "https://www2.census.gov/programs-surveys/cbp/datasets/2023/cbp23us.zip" },
  "ifr-industrial": { publisher: "International Federation of Robotics", title: "World Robotics 2026: Industrial Robots, executive summary", date: "Sep 2026 (2025 data)", url: "https://ifr.org/img/worldrobotics/Executive_Summary_WR_2026_-_Industrial_Robots.pdf" },
  "ifr-service": { publisher: "International Federation of Robotics", title: "Global Sales of Professional Service Robots Surge 24%", date: "30 Sep 2026", url: "https://ifr.org/ifr-press-releases/news/global-sales-of-professional-service-robots-surge-24-percent" },
  "abi-cameras": { publisher: "ABI Research", title: "Video Analytics Camera Installed Base", date: "Q3 2025", url: "https://www.abiresearch.com/news-resources/chart-data/number-of-video-analytics-cameras-worldwide" },
  "cb-robotics": { publisher: "Crunchbase News", title: "Sector Snapshot: Robotics Startups On Fire As Venture Funding Surges To Record Numbers In 2026", date: "22 Jun 2026", url: "https://news.crunchbase.com/robotics/startup-venture-funding-surges-2026-data/" },

  // Agents and MCP
  "mcp-700m": { publisher: "Anthropic", title: "MCP servers can now ship skills, run tasks, and more with Claude", date: "24 Nov 2026", url: "https://claude.com/resources/articles/skills-over-mcp-tasks-and-more", caution: VENDOR },
  "npm-now": { publisher: "npm", title: "@modelcontextprotocol/sdk downloads, last 30 days", date: "19 Nov to 18 Dec 2026", url: "https://api.npmjs.org/downloads/point/last-month/@modelcontextprotocol/sdk", caution: "Live counter. Includes automated installs." },
  "npm-prior": { publisher: "npm", title: "@modelcontextprotocol/sdk downloads, same 30 days a year earlier", date: "19 Nov to 18 Dec 2025", url: "https://api.npmjs.org/downloads/point/2025-11-19:2025-12-18/@modelcontextprotocol/sdk" },
  "mcp-registry": { publisher: "MCP Registry", title: "Official registry API; our count of active servers", date: "19 Dec 2026", url: "https://registry.modelcontextprotocol.io/v0/servers?version=latest&limit=100", caution: "Our own count by keyword; servers with other wording are missed." },
  "aaif": { publisher: "Agentic AI Foundation", title: "AAIF Turns One: Building the Internet of Agents", date: "9 Dec 2026", url: "https://aaif.io/blog/aaif-turns-one-the-people-building-the-internet-of-agents" },
  "mcp-clients": { publisher: "Anthropic", title: "Donating MCP to the Agentic AI Foundation", date: "9 Dec 2025", url: "https://www.anthropic.com/news/donating-the-model-context-protocol-and-establishing-of-the-agentic-ai-foundation" },
  "so-agents": { publisher: "Stack Overflow", title: "Agents on a leash: Agentic AI remains mostly single-agent and monitored at work", date: "27 May 2026", url: "https://stackoverflow.blog/2026/05/27/agents-on-a-leash-agentic-ai-remains-mostly-monitored-at-work" },
  "register-trust": { publisher: "The Register", title: "Stack Overflow survey finds devs hooked on AI, but not totally sold on its judgment", date: "10 Oct 2026", url: "https://theregister.com/software/2026/10/10/stack-overflow-survey-finds-devs-hooked-on-ai-but-not-totally-sold-on-its-judgment/5301662" },
  "gartner-cancel": { publisher: "RCR Wireless, reporting Gartner", title: "Gartner: More than 40% of agentic AI projects will fail by 2027", date: "27 Jun 2025", url: "https://www.rcrwireless.com/20250627/business/agentic-ai" },
  "ollama-tc": { publisher: "TechCrunch", title: "Popular open source AI developer tool Ollama raises $65M, grows to nearly 9M users", date: "9 Jul 2026", url: "https://techcrunch.com/2026/07/09/popular-open-source-ai-developer-tool-ollama-raises-65m-grows-to-nearly-9m-users/", caution: "User count is the company's own." },

  // Vision models versus language models
  "rf-vlm": { publisher: "Roboflow", title: "Best VLMs for Object Detection and Grounding", date: "27 Nov 2026", url: "https://roboflow.com/blog/best-vlms-for-object-detection", caution: "Run by a vendor of trained detectors." },
  "rf-counting": { publisher: "Roboflow", title: "Best Models for Counting Objects in Images", date: "4 Nov 2026", url: "https://roboflow.com/blog/best-models-for-counting", caution: "Run by a vendor of trained detectors." },
  "spatialab": { publisher: "arXiv 2602.03916", title: "SpatiaLab: Can Vision-Language Models Perform Spatial Reasoning in the Wild?", date: "Feb 2026, revised May 2026", url: "https://arxiv.org/abs/2602.03916" },
  "vlm-3d": { publisher: "arXiv 2605.20448", title: "Do Vision-Language Models Understand 3D Scenes or Just Catalogue Objects?", date: "May 2026, revised Jun 2026", url: "https://arxiv.org/abs/2605.20448" },
  "groundcount": { publisher: "arXiv 2603.10978", title: "GroundCount: Grounding Vision-Language Models with Object Detection for Mitigating Counting Hallucinations", date: "Mar 2026", url: "https://arxiv.org/abs/2603.10978" },
  "voxel-survey": { publisher: "Voxel51 and Dimensional Research", title: "Physical AI Survey 2026: State of Visual and Physical AI", date: "27 May 2026", url: "https://voxel51.com/whitepapers/state-of-physical-ai-2026", caution: "Commissioned by a vision-data vendor." },
  "sensors-review": { publisher: "Sensors 26(3), 788", title: "Machine Learning-Powered Vision for Robotic Inspection in Manufacturing: A Review", date: "24 Jan 2026", url: "https://www.mdpi.com/1424-8220/26/3/788", caution: "Counts published academic systems, not commercial projects." },
  "cloudian": { publisher: "Cloudian", title: "Enterprise Survey Finds 93% Are Repatriating AI Workloads", date: "3 Mar 2026", url: "https://cloudian.com/press/enterprise-repatriating-ai-workloads/", caution: "Commissioned by a storage vendor; 203 respondents." },
  "rfdetr": { publisher: "Roboflow", title: "RF-DETR repository: benchmarks and licenses", date: "Dec 2026", url: "https://github.com/roboflow/rf-detr" },
  "yolov8-docs": { publisher: "Ultralytics", title: "YOLOv8 documentation", date: "Dec 2026", url: "https://docs.ultralytics.com/models/yolov8/" },

  // Competitors
  "rf-home": { publisher: "Roboflow", title: "About", date: "Dec 2026", url: "https://roboflow.com/about", caution: VENDOR },
  "rf-pricing": { publisher: "Roboflow", title: "Pricing", date: "Dec 2026", url: "https://roboflow.com/pricing" },
  "rf-b": { publisher: "Roboflow", title: "We Raised $40M to Invest In Enterprise and Open Source Vision AI", date: "19 Nov 2024", url: "https://roboflow.com/blog/series-b" },
  "rf-mcp": { publisher: "Roboflow", title: "MCP Server", date: "Dec 2026", url: "https://docs.roboflow.com/agents/mcp-server" },
  "ul-license": { publisher: "Ultralytics", title: "License", date: "Dec 2026", url: "https://www.ultralytics.com/license" },
  "ul-a": { publisher: "Ultralytics", title: "Ultralytics secures $30M to advance the future of computer vision", date: "2025", url: "https://www.ultralytics.com/news/ultralytics-raises-30m-series-a" },
  "ul-mcp": { publisher: "Ultralytics", title: "Connect AI Assistants to Ultralytics with MCP", date: "Dec 2026", url: "https://docs.ultralytics.com/platform/mcp" },
  "viam-home": { publisher: "Viam", title: "Product page", date: "Dec 2026", url: "https://www.viam.com", caution: VENDOR },
  "viam-c": { publisher: "Viam", title: "Viam announces a $30 Million Series C", date: "3 Mar 2025", url: "https://www.viam.com/press-releases/viam-announces-30-million-series-c" },
  "viam-mcp": { publisher: "Viam", title: "MCP server", date: "Dec 2026", url: "https://docs.viam.com/reference/mcp/" },
  "imagesorcery": { publisher: "GitHub", title: "sunriseapps/imagesorcery-mcp", date: "Dec 2026", url: "https://github.com/sunriseapps/imagesorcery-mcp" },
  "moondream": { publisher: "Moondream", title: "Moondream is joining Prime Intellect", date: "14 Oct 2026", url: "https://moondream.ai/blog/moondream-is-joining-prime-intellect" },
  "nvidia-hf": { publisher: "NVIDIA", title: "NVIDIA to Acquire Hugging Face", date: "3 Sep 2026", url: "https://blogs.nvidia.com/blog/2026/09/03/nvidia-to-acquire-hugging-face/" },
  "panorama": { publisher: "AWS, archived copy", title: "AWS Panorama end of support", date: "31 May 2026 end date", url: "https://web.archive.org/web/20260206134304/https://docs.aws.amazon.com/panorama/latest/dev/panorama-end-of-support.html" },
  "lookout": { publisher: "AWS", title: "Exploring alternatives and seamlessly migrating data from Amazon Lookout for Vision", date: "31 Oct 2025 end date", url: "https://aws.amazon.com/blogs/machine-learning/exploring-alternatives-and-seamlessly-migrating-data-from-amazon-lookout-for-vision/" },
  "azure-ia": { publisher: "Microsoft Learn", title: "Migrate from Azure Vision in Foundry Tools: Image Analysis", date: "25 Sep 2028 retirement", url: "https://learn.microsoft.com/en-us/azure/ai-services/computer-vision/migration-options" },
  "google-price": { publisher: "Google Cloud", title: "Cloud Vision pricing", date: "Dec 2026", url: "https://cloud.google.com/vision/pricing" },
  "aws-price": { publisher: "AWS", title: "Amazon Rekognition price list, US East", date: "11 Sep 2026", url: "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRekognition/current/us-east-1/index.csv" },
  "azure-price": { publisher: "Microsoft", title: "Azure Retail Prices API, Azure Vision", date: "Dec 2026", url: "https://prices.azure.com/api/retail/prices" },

  // Business model and funding
  "conversion": { publisher: "Lenny's Newsletter and Kyle Poyar", title: "What is good free-to-paid conversion", date: "1 Aug 2023", url: "https://www.lennysnewsletter.com/p/what-is-a-good-free-to-paid-conversion" },
  "chartmogul": { publisher: "ChartMogul", title: "Against the Odds: The 2025 SaaS Growth Report", date: "15 Oct 2025", url: "https://chartmogul.com/reports/saas-growth-the-odds-of-making-it/" },
  "iconiq": { publisher: "ICONIQ", title: "State of AI: The Builder's Economy", date: "2026", url: "https://www.iconiq.com/growth/reports/state-of-ai-2026" },
  "growth": { publisher: "High Alpha and Growth Unhinged", title: "The 2025 SaaS Benchmarks report: Five key takeaways", date: "2025", url: "https://kylepoyar.substack.com/p/2025-saas-benchmarks-report" },
  "crv-a": { publisher: "CRV", title: "Series A Metrics VCs Expect in 2026", date: "Read Dec 2026", url: "https://www.crv.com/content/series-a-metrics-vcs-expect" },
  "carta-saastr": { publisher: "SaaStr, reporting Carta", title: "5 Interesting Learnings from Carta's Q3 2026 Data", date: "22 Nov 2026", url: "https://www.saastr.com/5-interesting-learnings-from-cartas-q3-2026-data-100b-raised-in-six-months-21-fewer-deals-and-1-in-3-series-a-rounds-is-a-bridge/" },
  "pitchbook-saastr": { publisher: "SaaStr, reporting PitchBook", title: "A Record 8,625 Startups Raised Their First Venture Round This Year", date: "Data to Q3 2026", url: "https://www.saastr.com/a-record-8625-startups-raised-their-first-venture-round-this-year-smaller-vcs-now-have-to-find-founders-before-they-found-anything/" },
  "bls-dev": { publisher: "US Bureau of Labor Statistics", title: "Occupational Outlook Handbook: software developers", date: "May 2025 data", url: "https://www.bls.gov/ooh/computer-and-information-technology/software-developers.htm" },
  "vercel-price": { publisher: "Vercel", title: "Functions usage and pricing", date: "Dec 2026", url: "https://vercel.com/docs/functions/usage-and-pricing" },
  "openrouter": { publisher: "OpenRouter", title: "Qwen2.5 VL 72B Instruct", date: "Dec 2026", url: "https://openrouter.ai/qwen/qwen2.5-vl-72b-instruct" },
  "stripe": { publisher: "Stripe", title: "Pricing", date: "Dec 2026", url: "https://stripe.com/pricing" },
  "nsf": { publisher: "US National Science Foundation", title: "SBIR/STTR solicitation NSF 26-510", date: "22 May 2026", url: "https://www.nsf.gov/funding/opportunities/small-business-innovation-research-small-business-technology/nsf26-510/solicitation" },
  "hf-revenue": { publisher: "Analytics India Magazine", title: "Hugging Face Crosses $100 Million in Annual Run Rate", date: "25 Jun 2026", url: "https://analyticsindiamag.com/ai-news/hugging-face-crosses-100-million-in-annual-run-rate" },

  // Regulation and safety
  "ai-omnibus": { publisher: "Official Journal of the EU", title: "Regulation (EU) 2026/1744, Digital Omnibus on AI", date: "24 Jul 2026", url: "https://eur-lex.europa.eu/eli/reg/2026/1744/oj/eng/xhtml" },
  "ai-act": { publisher: "Official Journal of the EU", title: "Regulation (EU) 2024/1689, AI Act", date: "2024", url: "https://eur-lex.europa.eu/eli/reg/2024/1689/oj/eng/xhtml" },
  "ai-draft": { publisher: "European Commission draft, third-party copy", title: "Draft guidelines on high-risk classification, Annex I", date: "19 May 2026", url: "https://www.dirittobancario.it/wp-content/uploads/2026/05/Draft-Guidelines-on-the-classification-of-high-risk-AI-Annex-I.pdf", caution: "Draft; we found no final version." },
  "ai-draft-general": { publisher: "European Commission draft, third-party copy", title: "Draft guidelines on high-risk classification, general principles", date: "19 May 2026", url: "https://www.dirittobancario.it/wp-content/uploads/2026/05/Draft-Guidelines-on-the-classification-on-highrisk-AI-general-principles.pdf", caution: "Draft; we found no final version." },
  "machinery": { publisher: "European Commission", title: "Machinery: Regulation (EU) 2023/1230", date: "Applies 20 Jan 2027", url: "https://single-market-economy.ec.europa.eu/sectors/mechanical-engineering/machinery_en" },
  "machinery-text": { publisher: "Official Journal of the EU", title: "Regulation (EU) 2023/1230, Annex III", date: "2023", url: "https://eur-lex.europa.eu/eli/reg/2023/1230/oj/eng/xhtml" },
  "cra": { publisher: "Official Journal of the EU", title: "Regulation (EU) 2024/2847, Cyber Resilience Act", date: "2024", url: "https://eur-lex.europa.eu/eli/reg/2024/2847/oj/eng/xhtml" },
  "fraunhofer": { publisher: "Fraunhofer IKS", title: "Dependable person detection, white paper", date: "Undated", url: "https://www.iks.fraunhofer.de/content/dam/iks/documents/whitepaper-dependable-person-detection.pdf", caution: "The test set was deliberately hard." },
  "bls-injury": { publisher: "US Bureau of Labor Statistics", title: "Employer-Reported Workplace Injuries and Illnesses, 2025", date: "18 Nov 2026", url: "https://www.bls.gov/news.release/archives/osh_11182026.htm" },
  "mheda": { publisher: "MHEDA, citing NSC and BLS", title: "National Forklift Safety Day Statistics", date: "2026 (2024 data)", url: "https://www.mheda.org/journal/2026-national-forklift-safety-day-statistics/" },
  "bipa": { publisher: "Illinois General Assembly", title: "Public Act 103-0769, Biometric Information Privacy Act", date: "2 Aug 2024", url: "https://www.ilga.gov/Legislation/publicacts/view/103-0769" },
  "qwen-license": { publisher: "Alibaba Cloud", title: "Qwen License, Qwen2.5-VL-72B-Instruct", date: "19 Sep 2024", url: "https://huggingface.co/Qwen/Qwen2.5-VL-72B-Instruct/raw/main/LICENSE" },
  "depth-license": { publisher: "Depth Anything V2", title: "README: license by model size", date: "Dec 2026", url: "https://raw.githubusercontent.com/DepthAnything/Depth-Anything-V2/main/README.md" },
  "sam2-license": { publisher: "Meta", title: "SAM 2 README: license", date: "Dec 2026", url: "https://raw.githubusercontent.com/facebookresearch/sam2/main/README.md" },
} satisfies Record<string, Source>;

export type SourceId = keyof typeof sources;

export const CITE_RE = /\[\[([a-z0-9-]+)\]\]/g;

export function getSource(id: string): Source {
  const s = (sources as Record<string, Source>)[id];
  if (!s) throw new Error(`Unknown source: ${id}`);
  return s;
}
