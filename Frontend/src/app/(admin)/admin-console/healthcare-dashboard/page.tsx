import { StandaloneProductDashboard } from "@/components/admin/standalone-product-dashboard";

export default function HealthcareDashboardPage() {
  return (
    <StandaloneProductDashboard
      product="healthcare"
      label="KriyoHealth"
      description="Monitor standalone Healthcare subscriptions, revenue, trials and product plans."
    />
  );
}
