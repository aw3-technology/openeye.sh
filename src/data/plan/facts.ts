/** Figures shown in charts and reused by the plan and the deck. */
import type { SourceId } from "./sources";
import { shared } from "./model";

export interface Estimate {
  label: string;
  value: number;
  source: SourceId;
}

/** 2026 market size, USD billions. */
export const visionMarket2026: Estimate[] = [
  { label: "Fortune Business Insights", value: 24.14, source: "fbi-cv" },
  { label: "Grand View Research", value: 28.2, source: "gvr-cv" },
  { label: "Mordor Intelligence", value: 32.88, source: "mordor-cv" },
];
export const edgeSoftware2026: Estimate[] = [
  { label: "Mordor Intelligence", value: 2.25, source: "mordor-edge" },
  { label: "Global Market Insights", value: 4.5, source: "gmi-edge" },
  { label: "MarketsandMarkets", value: 20.73, source: "mm-edge" },
];

/** US list price per 1,000 images, lowest paid tier. Roboflow: 0.000125 credits × $3.90. */
export const detectionPrices: Estimate[] = [
  { label: "Roboflow, nano detector", value: 0.49, source: "rf-pricing" },
  { label: "Amazon Rekognition, labels", value: 1.0, source: "aws-price" },
  { label: "Azure Vision, objects", value: 1.0, source: "azure-price" },
  { label: "Google Vision, labels", value: 1.5, source: "google-price" },
  { label: "Google Vision, object localization", value: 2.25, source: "google-price" },
];

/** Bottom-up market: sourced counts × our assumptions. */
const apiYear = shared.apiSpendPerMonth * 12;
export const bottomUp = {
  developersNorthAmerica: 3_100_000,
  developersWorld: 11_000_000,
  sitesUs: 97_890,
  payingShare: 0.03,
  siteShare: 0.1,
  apiYear,
  get developerValue() {
    return this.developersNorthAmerica * this.payingShare * apiYear;
  },
  get siteValue() {
    return this.sitesUs * this.siteShare * shared.contractValue;
  },
  get total() {
    return this.developerValue + this.siteValue;
  },
};

/**
 * What actually happened in 2026, as of 19 December. Accounts are counted in the
 * production database; downloads are PyPI's, mirrors excluded, which only go
 * back to 21 June. Visitors, page views and MCP requests come from Viziera, the
 * site's analytics. Neither database holds an order or a payment, but the
 * payment processor itself wasn't checked.
 */
export const actuals2026 = {
  revenue: 0,
  payingCustomers: 0,
  contracts: 0,
  /** Excludes the 12 sign-ups made by automated testers. */
  accounts: 12,
  accountsAll: 24,
  releases: 4,
  /** Unique browsers since 10 November, known bots excluded. */
  visitors: 776,
  pageViews: 1019,
  /** Successful requests since 23 November. Flat at about 1,200 a day, at all hours, so mostly monitors. */
  mcpRequests: 24953,
  /** Hosted calls completed by customers. Our own test succeeded on 19 December; 36 earlier calls failed. */
  hostedCalls: 0,
  downloadsSinceJune: 481,
  downloadsByMonth: [
    { label: "Jun", value: 14 },
    { label: "Jul", value: 23 },
    { label: "Aug", value: 11 },
    { label: "Sep", value: 6 },
    { label: "Oct", value: 10 },
    { label: "Nov", value: 226 },
    { label: "Dec", value: 191 },
  ],
};
