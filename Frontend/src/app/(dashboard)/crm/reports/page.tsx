"use client";

import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
} from "@mui/material";
import {
  BarChart3,
  BriefcaseBusiness,
  CalendarDays,
  Clock3,
  Filter,
  LineChart,
  Target,
  TrendingUp,
  Trophy,
  Users,
} from "lucide-react";
import { UiTab, UiTabList, UiTabPanel, UiTabs } from "@/components/product-ui";
import { dashboardApi, type DashboardMetrics } from "@/lib/crm-api";
import { FunnelChart } from "../components/FunnelChart";
import { LeadsChart } from "../components/LeadsChart";
import { PerformanceChart } from "../components/PerformanceChart";
import { PipelineChart } from "../components/PipelineChart";
import { SourcesChart } from "../components/SourcesChart";
import styles from "./reports.module.css";

const numbers = new Intl.NumberFormat("en-IN");
const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});
const currency = (value: string | null) =>
  value === null ? "—" : money.format(Number(value));

export default function CrmReportsPage() {
  const [metrics, setMetrics] = useState<DashboardMetrics>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [days, setDays] = useState(30);

  useEffect(() => {
    let active = true;
    setError(false);
    void dashboardApi.metrics().then(
      (result) => {
        if (active) setMetrics(result);
      },
      () => {
        if (active) setError(true);
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  const stats = [
    {
      title: "Total leads",
      value: metrics?.total_leads,
      icon: Users,
      tone: "green",
      detail: metrics && `${numbers.format(metrics.new_leads)} new leads`,
    },
    {
      title: "Qualified leads",
      value: metrics?.qualified_leads,
      icon: Target,
      tone: "teal",
      detail:
        metrics && metrics.total_leads > 0
          ? `${Math.round((metrics.qualified_leads / metrics.total_leads) * 100)}% of all leads`
          : undefined,
    },
    {
      title: "Conversion rate",
      value: metrics && `${metrics.conversion_rate}%`,
      icon: TrendingUp,
      tone: "blue",
    },
    {
      title: "Won deals",
      value: metrics?.won_deals,
      icon: Trophy,
      tone: "amber",
      detail:
        metrics?.avg_deal_size != null
          ? `${currency(metrics.avg_deal_size)} average deal`
          : undefined,
    },
    {
      title: "Open tasks",
      value: metrics?.upcoming_tasks,
      icon: Clock3,
      tone: "green",
      detail:
        metrics?.overdue_tasks != null
          ? `${numbers.format(metrics.overdue_tasks)} overdue`
          : undefined,
    },
  ];

  return (
    <main className={styles.page}>
      <header className={styles.hero}>
        <div className={styles.heading}>
          <span className={styles.heroIcon}>
            <BarChart3 size={24} aria-hidden="true" />
          </span>
          <div>
            <h1>Reports &amp; analytics</h1>
            <p>Track lead conversion, pipeline value and team performance.</p>
          </div>
        </div>
        <dl className={styles.pipeline} aria-busy={!metrics && !error}>
          <dt>
            <BriefcaseBusiness size={16} aria-hidden="true" /> Open pipeline
          </dt>
          <dd>{metrics ? currency(metrics.pipeline_value) : "—"}</dd>
          {metrics && (
            <dd className={styles.pipelineDetail}>
              {numbers.format(metrics.active_opportunities)} open{" "}
              {metrics.active_opportunities === 1
                ? "opportunity"
                : "opportunities"}
            </dd>
          )}
        </dl>
      </header>

      <section
        className={styles.overview}
        aria-labelledby="crm-report-overview"
        aria-busy={!metrics && !error}
      >
        <h2 id="crm-report-overview">Workspace overview</h2>
        {error && (
          <Alert
            severity="error"
            action={
              <Button
                color="inherit"
                onClick={() => setAttempt((value) => value + 1)}
              >
                Retry
              </Button>
            }
          >
            Could not load the workspace overview.
          </Alert>
        )}
        <dl className={styles.metrics}>
          {stats.map(({ title, value, icon: Icon, tone, detail }) => (
            <div key={title} className={styles.metric}>
              <dt>
                {title}
                <Icon
                  className={styles.metricIcon}
                  data-tone={tone}
                  size={34}
                  aria-hidden="true"
                />
              </dt>
              <dd className={styles.metricValue}>
                {typeof value === "number"
                  ? numbers.format(value)
                  : (value ?? "—")}
              </dd>
              {detail && <dd className={styles.metricDetail}>{detail}</dd>}
            </div>
          ))}
        </dl>
      </section>

      <UiTabs defaultValue="trends" className={styles.reports}>
        <UiTabList className={styles.navigation} aria-label="Report views">
          <UiTab value="trends">
            <LineChart size={17} aria-hidden="true" /> Sales trends
          </UiTab>
          <UiTab value="leads">
            <Filter size={17} aria-hidden="true" /> Funnel &amp; sources
          </UiTab>
          <UiTab value="team">
            <Users size={17} aria-hidden="true" /> Team performance
          </UiTab>
        </UiTabList>

        <UiTabPanel value="trends" className={styles.reportPanel}>
          <header className={styles.panelHeader}>
            <div>
              <h2>Lead and revenue trends</h2>
              <p>The period applies to lead activity and won revenue.</p>
            </div>
            <div className={styles.period}>
              <CalendarDays size={18} aria-hidden="true" />
              <FormControl size="small" sx={{ minWidth: 148 }}>
                <InputLabel id="crm-report-period-label">
                  Trend period
                </InputLabel>
                <Select
                  labelId="crm-report-period-label"
                  label="Trend period"
                  value={days}
                  onChange={(event) => setDays(Number(event.target.value))}
                >
                  {[7, 30, 90].map((period) => (
                    <MenuItem key={period} value={period}>
                      Last {period} days
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
            </div>
          </header>
          <div className={styles.chartGrid}>
            <LeadsChart dateRange={days} showDetails />
            <PipelineChart dateRange={days} showDetails />
          </div>
        </UiTabPanel>

        <UiTabPanel value="leads" className={styles.reportPanel}>
          <div className={styles.chartGrid}>
            <FunnelChart />
            <SourcesChart />
          </div>
        </UiTabPanel>

        <UiTabPanel value="team" className={styles.reportPanel}>
          <div className={styles.chartGrid} data-single="true">
            <PerformanceChart />
          </div>
        </UiTabPanel>
      </UiTabs>
    </main>
  );
}
