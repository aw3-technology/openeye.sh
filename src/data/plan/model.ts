/**
 * OpenEye's planning model: 12 quarters (2027–2029), three scenarios.
 *
 * Every input is an assumption, not a result. OpenEye is pre-revenue; the
 * benchmarks each input leans on are cited in the plan (src/data/plan/content.ts).
 * The business plan and pitch deck both read their figures from here, so a
 * changed input updates every table and chart.
 */

export type ScenarioId = "downside" | "base" | "upside";

export interface ScenarioInputs {
  label: string;
  summary: string;
  /** Hosted accounts created in Q1 2027. */
  firstQuarterSignups: number;
  /** Quarter-on-quarter sign-up growth, per year. */
  signupGrowth: [number, number, number];
  /** Share of sign-ups that become paying API accounts. */
  apiConversion: number;
  /** Share of sign-ups that start a Team subscription. */
  teamConversion: number;
  /** New annual deployment contracts signed, per quarter. */
  newContracts: number[];
  /** Quarter index (0 = Q1 2027) each hire starts; null = not hired. */
  engineerStart: number | null;
  solutionsStart: number | null;
  secondEngineerStart: number | null;
}

/** Inputs shared by all three scenarios. */
export const shared = {
  /** Average spend of a paying API account, USD per month. */
  apiSpendPerMonth: 60,
  /** Proposed Team plan, USD per month. */
  teamPricePerMonth: 149,
  /** Annual deployment contract, USD. */
  contractValue: 36_000,
  /** Share of self-serve accounts lost each quarter. */
  selfServeQuarterlyChurn: 0.1,
  /** Share of contracts lost each quarter (about 85% kept over a year). */
  contractQuarterlyChurn: 0.04,
  grossMargin: { api: 0.55, team: 0.75, contracts: 0.7 },
  /** Cash raised in the planning case, arriving in Q2 2027. */
  raise: 1_000_000,
  raiseQuarter: 1,
  /** Salary plus 25% for payroll tax and benefits. */
  burden: 1.25,
  salaries: { founder: 120_000, engineer: 160_000, solutions: 150_000 },
  founderStart: 1,
  /** Non-payroll spend per quarter, USD, from the quarter the raise lands. */
  overhead: { legalAndLicensing: 12_500, marketingAndEvents: 10_000, toolsAndAdmin: 7_500 },
  /** Non-payroll spend before the raise, USD per quarter. */
  preRaiseOverhead: 3_000,
} as const;

export const scenarios: Record<ScenarioId, ScenarioInputs> = {
  downside: {
    label: "Downside",
    summary: "Open-source adoption grows slowly and contracts start a year late.",
    firstQuarterSignups: 75,
    signupGrowth: [0.2, 0.15, 0.1],
    apiConversion: 0.02,
    teamConversion: 0.003,
    newContracts: [0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 1],
    engineerStart: 2,
    solutionsStart: null,
    secondEngineerStart: null,
  },
  base: {
    label: "Base",
    summary: "Sign-ups compound from the agent channel; a few deployments a quarter by 2029.",
    firstQuarterSignups: 150,
    signupGrowth: [0.35, 0.2, 0.12],
    apiConversion: 0.03,
    teamConversion: 0.007,
    newContracts: [0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3],
    engineerStart: 2,
    solutionsStart: 7,
    secondEngineerStart: null,
  },
  upside: {
    label: "Upside",
    summary: "OpenEye becomes a default vision tool for agents and contracts follow.",
    firstQuarterSignups: 250,
    signupGrowth: [0.5, 0.3, 0.2],
    apiConversion: 0.04,
    teamConversion: 0.01,
    newContracts: [0, 0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6],
    engineerStart: 2,
    solutionsStart: 5,
    secondEngineerStart: 8,
  },
};

export const QUARTERS = Array.from({ length: 12 }, (_, i) => `Q${(i % 4) + 1} ${2027 + Math.floor(i / 4)}`);

export interface Quarter {
  label: string;
  signups: number;
  apiAccounts: number;
  teamAccounts: number;
  contracts: number;
  revenue: { api: number; team: number; contracts: number; total: number };
  grossProfit: number;
  /** Annualised recurring revenue at quarter end. */
  arr: number;
  payroll: number;
  overhead: number;
  /** Cash generated (negative = spent) before any raise. */
  netCash: number;
  headcount: number;
  /** Cash at quarter end, including the planned raise. */
  cash: number;
}

export function runScenario(id: ScenarioId): Quarter[] {
  const s = scenarios[id];
  let signups = s.firstQuarterSignups;
  let api = 0;
  let team = 0;
  let contracts = 0;
  let cash = 0;

  return QUARTERS.map((label, q) => {
    if (q > 0) signups *= 1 + s.signupGrowth[Math.floor(q / 4)];
    const start = { api, team, contracts };
    api = api * (1 - shared.selfServeQuarterlyChurn) + signups * s.apiConversion;
    team = team * (1 - shared.selfServeQuarterlyChurn) + signups * s.teamConversion;
    contracts = contracts * (1 - shared.contractQuarterlyChurn) + s.newContracts[q];

    // Customers join through the quarter, so revenue uses the average balance.
    const avg = (a: number, b: number) => (a + b) / 2;
    const revApi = avg(start.api, api) * shared.apiSpendPerMonth * 3;
    const revTeam = avg(start.team, team) * shared.teamPricePerMonth * 3;
    const revContracts = avg(start.contracts, contracts) * (shared.contractValue / 4);
    const total = revApi + revTeam + revContracts;
    const gm = shared.grossMargin;
    const grossProfit = revApi * gm.api + revTeam * gm.team + revContracts * gm.contracts;

    const on = (from: number | null) => (from !== null && q >= from ? 1 : 0);
    const founder = on(shared.founderStart);
    const engineers = on(s.engineerStart) + on(s.secondEngineerStart);
    const solutions = on(s.solutionsStart);
    const { salaries, burden, overhead: o } = shared;
    const payroll =
      ((founder * salaries.founder + engineers * salaries.engineer + solutions * salaries.solutions) * burden) / 4;
    const overhead =
      q < shared.raiseQuarter ? shared.preRaiseOverhead : o.legalAndLicensing + o.marketingAndEvents + o.toolsAndAdmin;

    const netCash = grossProfit - payroll - overhead;
    cash += netCash + (q === shared.raiseQuarter ? shared.raise : 0);

    return {
      label,
      signups,
      apiAccounts: api,
      teamAccounts: team,
      contracts,
      revenue: { api: revApi, team: revTeam, contracts: revContracts, total },
      grossProfit,
      arr: api * shared.apiSpendPerMonth * 12 + team * shared.teamPricePerMonth * 12 + contracts * shared.contractValue,
      payroll,
      overhead,
      netCash,
      headcount: 1 + engineers + solutions,
      cash,
    };
  });
}

export interface Year {
  year: number;
  signups: number;
  revenue: number;
  revenueApi: number;
  revenueTeam: number;
  revenueContracts: number;
  grossProfit: number;
  grossMargin: number;
  operatingCost: number;
  netCash: number;
  arr: number;
  payingAccounts: number;
  contracts: number;
  headcount: number;
  cash: number;
}

export function byYear(quarters: Quarter[]): Year[] {
  return [0, 1, 2].map((y) => {
    const qs = quarters.slice(y * 4, y * 4 + 4);
    const last = qs[3];
    const sum = (f: (q: Quarter) => number) => qs.reduce((t, q) => t + f(q), 0);
    const revenue = sum((q) => q.revenue.total);
    const grossProfit = sum((q) => q.grossProfit);
    return {
      year: 2027 + y,
      signups: sum((q) => q.signups),
      revenue,
      revenueApi: sum((q) => q.revenue.api),
      revenueTeam: sum((q) => q.revenue.team),
      revenueContracts: sum((q) => q.revenue.contracts),
      grossProfit,
      grossMargin: revenue ? grossProfit / revenue : 0,
      operatingCost: sum((q) => q.payroll + q.overhead),
      netCash: sum((q) => q.netCash),
      arr: last.arr,
      payingAccounts: last.apiAccounts + last.teamAccounts,
      contracts: last.contracts,
      headcount: last.headcount,
      cash: last.cash,
    };
  });
}

/** First quarter that ends with no cash left, or null if cash never runs out. */
export function cashOutQuarter(quarters: Quarter[]): string | null {
  const i = quarters.findIndex((q, n) => n >= shared.raiseQuarter && q.cash < 0);
  return i === -1 ? null : quarters[i].label;
}

/** Spend from the quarter of the raise through the given quarter, by use. */
export function spendByUse(id: ScenarioId, lastQuarter: number) {
  const s = scenarios[id];
  const quarters = runScenario(id).slice(shared.raiseQuarter, lastQuarter + 1);
  const n = quarters.length;
  const payrollFor = (salary: number, start: number | null) =>
    start === null ? 0 : Math.max(0, lastQuarter - Math.max(start, shared.raiseQuarter) + 1) * ((salary * shared.burden) / 4);
  const { salaries, overhead } = shared;
  return [
    {
      label: "Engineering",
      amount: payrollFor(salaries.engineer, s.engineerStart) + payrollFor(salaries.engineer, s.secondEngineerStart),
    },
    { label: "Founder", amount: payrollFor(salaries.founder, shared.founderStart) },
    { label: "Solutions engineering", amount: payrollFor(salaries.solutions, s.solutionsStart) },
    { label: "Licensing, legal and compliance", amount: overhead.legalAndLicensing * n },
    { label: "Community and marketing", amount: overhead.marketingAndEvents * n },
    { label: "Tools and admin", amount: overhead.toolsAndAdmin * n },
  ].filter((u) => u.amount > 0);
}

export const usd = (n: number) => {
  const a = Math.abs(n);
  const s = n < 0 ? "−" : "";
  if (a >= 999_500) return `${s}$${(a / 1e6).toFixed(a >= 1e7 ? 0 : 2).replace(/(\.\d)0$/, "$1")}M`;
  if (a >= 1_000) return `${s}$${Math.round(a / 1e3)}K`;
  return `${s}$${Math.round(a)}`;
};
