import { bottomUp, detectionPrices, edgeSoftware2026, visionMarket2026, type Estimate } from "@/data/plan/facts";
import { byYear, QUARTERS, runScenario, scenarios, shared, usd, spendByUse, type ScenarioId } from "@/data/plan/model";
import { Cite } from "./CitedText";

/** Charts size their type in em, so the deck can scale them up with font-size. */
interface ChartProps {
  citeHref?: (id: string) => string;
}

function Bars({
  rows,
  format,
  max,
  citeHref,
}: {
  rows: { label: string; value: number; source?: string }[];
  format: (n: number) => string;
  max?: number;
} & ChartProps) {
  const top = max ?? Math.max(...rows.map((r) => r.value));
  return (
    <dl className="plan-bars">
      {rows.map((r) => (
        <div key={r.label} className="plan-bar-row">
          <dt>
            {r.label}
            {r.source && <Cite id={r.source} href={citeHref?.(r.source)} />}
          </dt>
          <dd>
            <span className="plan-bar" style={{ width: `${Math.max(0.5, (r.value / top) * 78)}%` }} />
            <span className="plan-bar-value">{format(r.value)}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

const billions = (n: number) => `$${n.toFixed(1)}B`;
const toRows = (e: Estimate[]) => e.map(({ label, value, source }) => ({ label, value, source }));

export function MarketChart({ citeHref }: ChartProps) {
  return (
    <div className="plan-pair">
      <div>
        <p className="plan-chart-label">Computer vision, hardware included</p>
        <Bars rows={toRows(visionMarket2026)} format={billions} max={33} citeHref={citeHref} />
      </div>
      <div>
        <p className="plan-chart-label">Edge AI software</p>
        <Bars rows={toRows(edgeSoftware2026)} format={billions} max={33} citeHref={citeHref} />
      </div>
    </div>
  );
}

export function PriceChart({ citeHref }: ChartProps) {
  return <Bars rows={toRows(detectionPrices)} format={(n) => `$${n.toFixed(2)}`} citeHref={citeHref} />;
}

export function FundsChart() {
  return <Bars rows={spendByUse("base", 7).map((u) => ({ label: u.label, value: u.amount }))} format={usd} />;
}

export function BottomUpChart() {
  return (
    <Bars
      rows={[
        { label: "US factory and warehouse sites", value: bottomUp.siteValue },
        { label: "North American edge AI developers", value: bottomUp.developerValue },
      ]}
      format={usd}
    />
  );
}

const ORDER: ScenarioId[] = ["upside", "base", "downside"];

/** ARR by quarter, one line per scenario, named at the line ends. */
export function ArrChart() {
  const W = 720;
  const H = 300;
  const pad = { l: 46, r: 138, t: 12, b: 28 };
  const series = ORDER.map((id) => ({ id, values: runScenario(id).map((q) => q.arr) }));
  const max = Math.ceil(Math.max(...series.flatMap((s) => s.values)) / 500_000) * 500_000;
  const x = (i: number) => pad.l + (i / 11) * (W - pad.l - pad.r);
  const y = (v: number) => H - pad.b - (v / max) * (H - pad.t - pad.b);
  const ticks = Array.from({ length: max / 500_000 + 1 }, (_, i) => i * 500_000);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="plan-line" role="img" aria-label={`Annual recurring revenue at the end of 2029: ${series.map((s) => `${scenarios[s.id].label} ${usd(s.values[11])}`).join(", ")}`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="plan-grid" />
          <text x={pad.l - 8} y={y(t) + 4} textAnchor="end">{t ? usd(t) : "$0"}</text>
        </g>
      ))}
      {[0, 4, 8].map((i) => (
        <text key={i} x={x(i)} y={H - 8}>{2027 + i / 4}</text>
      ))}
      {series.map((s) => (
        <g key={s.id} className={s.id === "base" ? "plan-series-main" : "plan-series"}>
          <polyline points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />
          {s.values.map((v, i) => (
            <circle key={i} cx={x(i)} cy={y(v)} r={i === 11 ? 4 : 9} className={i === 11 ? undefined : "plan-hit"}>
              <title>{`${scenarios[s.id].label}, ${QUARTERS[i]}: ${usd(v)} ARR`}</title>
            </circle>
          ))}
          <text x={x(11) + 12} y={y(s.values[11]) + 4} className="plan-end">
            {scenarios[s.id].label} {usd(s.values[11])}
          </text>
        </g>
      ))}
    </svg>
  );
}

/** Base-case revenue by year, stacked by stream. */
export function RevenueChart() {
  const data = byYear(runScenario("base"));
  const max = Math.max(...data.map((y) => y.revenue));
  const streams = [
    { key: "revenueContracts", label: "Deployment contracts", cls: "plan-c1" },
    { key: "revenueApi", label: "Hosted API", cls: "plan-c2" },
    { key: "revenueTeam", label: "Team plan", cls: "plan-c3" },
  ] as const;
  return (
    <div>
      <ul className="plan-legend">
        {streams.map((s) => (
          <li key={s.key}>
            <i className={s.cls} />
            {s.label}
          </li>
        ))}
      </ul>
      <dl className="plan-bars plan-bars-narrow">
        {data.map((y) => (
          <div key={y.year} className="plan-bar-row">
            <dt>{y.year}</dt>
            <dd>
              <span className="plan-stack" style={{ width: `${(y.revenue / max) * 82}%` }}>
                {streams.map((s) => (
                  <span key={s.key} className={s.cls} style={{ flexGrow: y[s.key] }} title={`${s.label}, ${y.year}: ${usd(y[s.key])}`} />
                ))}
              </span>
              <span className="plan-bar-value">{usd(y.revenue)}</span>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

const fundsTotal = spendByUse("base", 7).reduce((t, u) => t + u.amount, 0);

export const chartMeta = {
  market: { title: "2026 market estimates, by analyst firm", note: "Same scale for both. Differences come mostly from what each firm counts.", Chart: MarketChart },
  prices: { title: "List price per 1,000 images, lowest paid tier", note: "US prices. Roboflow is calculated from its credit price.", Chart: PriceChart },
  arr: { title: "Projected annual recurring revenue by quarter", note: "Projection. Inputs are listed under Assumptions.", Chart: ArrChart },
  revenue: { title: "Projected revenue by stream, base case", note: "Projection. Figures are in the table below.", Chart: RevenueChart },
  funds: {
    title: `Planned spending from Q2 2027 to Q4 2028, base case: ${usd(fundsTotal)}`,
    note: `Payroll includes ${Math.round((shared.burden - 1) * 100)}% for tax and benefits. The rest of the round and gross profit carry the company into 2029.`,
    Chart: FundsChart,
  },
};
