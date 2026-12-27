"use client";

import Link from "next/link";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Box, CalendarClock, CircleAlert,
  ClipboardList, FileBarChart2, HeartPulse, ReceiptText, Stethoscope, Wallet, Wrench,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { NavigationAccess } from "@/lib/navigation-access";
import { canOpenWorkspacePage } from "@/lib/navigation-access";
import styles from "./overview.module.css";

export type Overview = {
  revenue?: Record<string, string>;
  procurement?: Record<string, string>;
  inventory?: Record<string, string | number>;
  trend?: { month: string; billed: string }[];
  procurement_trend?: { month: string; invoiced: string }[];
  alerts?: { id: string; label: string; severity: string; status: string; department: string; difference: string }[];
  activity?: { exception_id: string; status: string; created_at: string }[];
};

const metrics = [
  { key: "billed", label: "Revenue billed", icon: ReceiptText, tone: "green" },
  { key: "collected", label: "Revenue collected", icon: ArrowDownRight, tone: "green" },
  { key: "receivables", label: "Outstanding receivables", icon: Wallet, tone: "blue" },
  { key: "potential", label: "Potential revenue leakage", icon: CircleAlert, tone: "amber" },
  { key: "invoiced", label: "Supplier invoices recorded", icon: ClipboardList, tone: "blue" },
  { key: "valuation", label: "Tracked inventory value", icon: Box, tone: "green" },
] as const;

const workspaces = [
  { href: "revenue", label: "Revenue assurance", icon: Wallet },
  { href: "insurance", label: "Insurance & claims", icon: Stethoscope },
  { href: "procurement", label: "Procurement", icon: ReceiptText },
  { href: "inventory", label: "Inventory", icon: Box },
  { href: "assets", label: "Medical assets", icon: Wrench },
  { href: "reports", label: "Reports", icon: FileBarChart2 },
  { href: "import", label: "Import service evidence", icon: ClipboardList },
  { href: "settings", label: "Department access", icon: Activity },
] as const;

const reviewMetrics = [
  ["confirmed", "Confirmed revenue leakage"], ["recovered", "Recovered revenue"],
  ["claim_potential", "Potential insurer shortfalls"], ["claim_confirmed", "Confirmed insurer shortfalls"],
  ["claim_recovered", "Recovered insurer payments"],
] as const;
const inventoryMetrics = [
  ["expiring_count", "Expiring lots"], ["expired_count", "Expired lots"], ["low_count", "Items below reorder level"],
] as const;

const readable = (value: string) => value.toLowerCase().replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());
const priority: Record<string, number> = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };

export function OverviewHeader({ access, section = "overview" }: {
  access: NavigationAccess; section?: "overview" | "assets" | "revenue" | "insurance" | "procurement" | "inventory" | "import" | "reports" | "settings" | "automation" | "contracts";
}) {
  const { title, description, icon: Icon } = {
    overview: { title: "Healthcare overview", description: "Review revenue, operational alerts, and the work that needs attention.", icon: HeartPulse },
    assets: { title: "Medical assets", description: "Track equipment, upcoming service, and maintenance work orders.", icon: Wrench },
    revenue: { title: "Revenue and exceptions", description: "Investigate discrepancies, review the evidence, and record recovery decisions.", icon: Wallet },
    insurance: { title: "Insurance Claims Intelligence", description: "Verify coverage, follow claims, and reconcile insurer receipts.", icon: Stethoscope },
    procurement: { title: "Healthcare procurement", description: "Review supplier invoices and resolve purchasing discrepancies.", icon: ReceiptText },
    inventory: { title: "Inventory intelligence", description: "Monitor expiry risks, plan replenishment, and pick stock by earliest expiry.", icon: Box },
    import: { title: "Import service evidence", description: "Bring source records into revenue assurance with a validated CSV or Excel file.", icon: ClipboardList },
    reports: { title: "Healthcare reports", description: "Explore financial and operational reports, exports, and scheduled snapshots.", icon: FileBarChart2 },
    settings: { title: "Department access", description: "Manage the branches and departments each workspace member can access.", icon: Activity },
    automation: { title: "Healthcare Automation Center", description: "Assign review work from revenue exceptions and equipment service deadlines.", icon: Activity },
    contracts: { title: "Healthcare contracts", description: "Approve supplier and insurer rates, manage private evidence, and monitor renewals.", icon: ReceiptText },
  }[section];
  return <header className={styles.hero}>
    <div className={styles.heroContent}>
      <div className={styles.heroIcon}><Icon aria-hidden="true" size={24} /></div>
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
    </div>
    {section !== "overview" ? <Link className={styles.heroAction} href="/healthcare">Healthcare overview <ArrowUpRight size={16} aria-hidden="true" /></Link>
      : canOpenWorkspacePage("/healthcare/reports", access) &&
      <Link className={styles.heroAction} href="/healthcare/reports">Open reports <ArrowUpRight size={16} aria-hidden="true" /></Link>}
  </header>;
}

function MonthlyTrend({ data, currency }: { data: Overview; currency: string }) {
  const months = new Map<string, { month: string; billed?: number; invoiced?: number }>();
  for (const row of data.trend ?? []) {
    const month = row.month.slice(0, 7);
    months.set(month, { ...months.get(month), month, billed: Number(row.billed) });
  }
  for (const row of data.procurement_trend ?? []) {
    const month = row.month.slice(0, 7);
    months.set(month, { ...months.get(month), month, invoiced: Number(row.invoiced) });
  }
  const rows = [...months.values()].sort((a, b) => a.month.localeCompare(b.month));
  const hasBilled = rows.some((row) => row.billed !== undefined);
  const hasInvoiced = rows.some((row) => row.invoiced !== undefined);
  const formatMoney = new Intl.NumberFormat(undefined, { style: "currency", currency });
  const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
  const monthName = new Intl.DateTimeFormat(undefined, { month: "short", year: "2-digit", timeZone: "UTC" });
  const formatMonth = (key: string) => monthName.format(new Date(`${key}-01T00:00:00Z`));
  return <section className={styles.panel} aria-labelledby="healthcare-monthly">
    <div className={styles.panelHead}>
      <h2 id="healthcare-monthly">Monthly financial activity</h2>
      {rows.length > 0 && <span className={styles.period}><CalendarClock size={14} aria-hidden="true" />{formatMonth(rows[0].month)} – {formatMonth(rows[rows.length - 1].month)}</span>}
    </div>
    {rows.length ? <>
      <div className={styles.legend}>
        {hasBilled && <span><i className={styles.billed} />Billed revenue</span>}
        {hasInvoiced && <span><i className={styles.invoiced} />Supplier invoices</span>}
      </div>
      <div className={styles.chart} role="img" aria-label="Monthly billed revenue and supplier invoice totals">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={rows} margin={{ top: 10, right: 4, left: 0, bottom: 0 }} barGap={5}>
            <CartesianGrid vertical={false} stroke="#dce7e2" strokeDasharray="3 4" />
            <XAxis dataKey="month" tickFormatter={formatMonth} axisLine={false} tickLine={false}
              tick={{ fontSize: 11, fill: "#536762" }} minTickGap={20} tickMargin={10} />
            <YAxis tickFormatter={(value: number) => compact.format(value)} width={42} axisLine={false}
              tickLine={false} tick={{ fontSize: 11, fill: "#536762" }} />
            <Tooltip labelFormatter={(month) => formatMonth(String(month))}
              formatter={(value) => formatMoney.format(Number(value))} cursor={{ fill: "#edf5f2" }} />
            {hasBilled && <Bar dataKey="billed" name="Billed revenue" fill="#147762" maxBarSize={30} radius={[4, 4, 0, 0]} />}
            {hasInvoiced && <Bar dataKey="invoiced" name="Supplier invoices" fill="#5270aa" maxBarSize={30} radius={[4, 4, 0, 0]} />}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className={styles.chartTable}>
        <summary>View monthly amounts</summary>
        <div><table><thead><tr><th scope="col">Month</th>{hasBilled && <th scope="col">Billed revenue</th>}
          {hasInvoiced && <th scope="col">Supplier invoices</th>}</tr></thead>
          <tbody>{rows.map((row) => <tr key={row.month}><th scope="row">{formatMonth(row.month)}</th>
            {hasBilled && <td>{row.billed === undefined ? "—" : formatMoney.format(row.billed)}</td>}
            {hasInvoiced && <td>{row.invoiced === undefined ? "—" : formatMoney.format(row.invoiced)}</td>}
          </tr>)}</tbody></table></div>
      </details>
    </> : <p className={styles.empty}>No monthly amounts match the current filters.</p>}
  </section>;
}

export function OverviewContent({ data, currency, branchQuery, access }: {
  data: Overview; currency: string; branchQuery: string; access: NavigationAccess;
}) {
  const amounts = { ...data.revenue, ...data.procurement, ...data.inventory };
  const money = new Intl.NumberFormat(undefined, { style: "currency", currency: /^[A-Z]{3}$/.test(currency) ? currency : "INR" });
  const count = new Intl.NumberFormat();
  const allowed = (href: string) => canOpenWorkspacePage(`/healthcare/${href}`, access);
  const hasRevenue = allowed("revenue");
  const alerts = [...(data.alerts ?? [])].sort((a, b) => (priority[b.severity] ?? 0) - (priority[a.severity] ?? 0));
  const activity = data.activity ?? [];
  const summaries = [
    { heading: "Revenue recovery", rows: reviewMetrics, format: (value: number) => money.format(value) },
    { heading: "Inventory watch", rows: inventoryMetrics, format: (value: number) => count.format(value) },
  ];
  const exceptionLink = (id: string) => `/healthcare/revenue?exception=${encodeURIComponent(id)}&${branchQuery}`;
  return <div className={styles.content}>
    <div className={styles.metrics}>
      {metrics.filter(({ key }) => amounts[key] !== undefined).map(({ key, label, icon: Icon, tone }) =>
        <div className={styles.metric} key={key}>
          <div className={styles.metricIcon} data-tone={tone}><Icon size={18} aria-hidden="true" /></div>
          <dl><dt>{label}</dt><dd>{money.format(Number(amounts[key]))}</dd></dl>
        </div>)}
    </div>
    <div className={styles.mainGrid} data-single={!hasRevenue}>
      {hasRevenue && <div className={styles.reviewColumn}><section className={styles.panel} aria-labelledby="healthcare-attention">
        <div className={styles.panelHead}>
          <h2 id="healthcare-attention">Needs attention</h2>
          <Link className={styles.textLink} href="/healthcare/revenue">Revenue and exceptions <ArrowRight size={15} aria-hidden="true" /></Link>
        </div>
        {alerts.length ? <ul className={styles.list}>{alerts.map((row) => <li key={row.id}>
          <Link className={styles.alertRow} href={exceptionLink(row.id)}>
            <span className={styles.alertIcon} data-severity={row.severity}><CircleAlert size={18} aria-hidden="true" /></span>
            <span className={styles.rowText}><strong>{row.label}</strong><small>{row.department} · {readable(row.status)}</small></span>
            <span className={styles.alertValue}><strong>{money.format(Number(row.difference))}</strong><small>{readable(row.severity)}</small></span>
            <ArrowUpRight size={15} aria-hidden="true" className={styles.rowArrow} />
          </Link>
        </li>)}</ul> : <p className={styles.empty}>No revenue exceptions need attention in this view.</p>}
      </section>
      <section className={styles.panel}>
        <div className={styles.panelHead}><h2>Recent review activity</h2></div>
        {activity.length ? <ul className={styles.list}>{activity.map((row, index) => <li key={`${row.exception_id}-${row.created_at}-${index}`}>
          <Link className={styles.activityRow} href={exceptionLink(row.exception_id)}>
            <Activity size={16} aria-hidden="true" />
            <span>{readable(row.status)}</span>
            <time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString()}</time>
          </Link>
        </li>)}</ul> : <p className={styles.empty}>No reviews recorded in this view.</p>}
      </section></div>}
      {(data.trend || data.procurement_trend) && <MonthlyTrend data={data} currency={money.resolvedOptions().currency ?? "INR"} />}
    </div>
    <div className={styles.secondaryGrid}>
      {summaries.map(({ heading, rows, format }) => {
        const shown = rows.filter(([key]) => amounts[key] !== undefined);
        return shown.length > 0 && <section key={heading} className={styles.panel}>
          <div className={styles.panelHead}><h2>{heading}</h2>
            {heading === "Inventory watch" && allowed("inventory") &&
              <Link href="/healthcare/inventory" className={styles.textLink}>View inventory <ArrowRight size={15} aria-hidden="true" /></Link>}
          </div>
          <dl className={styles.summary}>{shown.map(([key, title]) =>
            <div key={key}><dt>{title}</dt><dd>{format(Number(amounts[key]))}</dd></div>)}</dl>
        </section>;
      })}
    </div>
    <nav className={styles.shortcuts} aria-label="Healthcare workspaces">
      {workspaces.filter(({ href }) => allowed(href)).map(({ href, label, icon: Icon }) =>
        <Link key={href} href={`/healthcare/${href}`}><Icon size={16} aria-hidden="true" />{label}<ArrowUpRight size={14} aria-hidden="true" /></Link>)}
    </nav>
  </div>;
}

