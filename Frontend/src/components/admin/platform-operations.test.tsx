import "@testing-library/jest-dom/vitest";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { apiFetch } from "@/lib/api";
import { PlatformIntegrationHub } from "./platform-integration-hub";
import { PlatformSubscriptionChanges } from "./platform-subscription-changes";
import { PlatformUsage } from "./platform-usage";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
const identity = vi.hoisted(() => ({
  capabilities: [
    "integrations.read",
    "integrations.manage",
    "billing.read",
    "billing.manage",
    "usage.read",
    "usage.manage",
  ],
}));
vi.mock("./platform-context", () => ({ usePlatformIdentity: () => identity }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  identity.capabilities = [
    "integrations.read",
    "integrations.manage",
    "billing.read",
    "billing.manage",
    "usage.read",
    "usage.manage",
  ];
});
const provider = {
  provider: "erp.ERPNEXT",
  name: "ERPNext",
  revision: 3,
  available: true,
  requests_per_minute: 0,
  effective: { available: true, requests_per_minute: 0 },
  configuration_present: true,
  secret_fields: ["api_key", "api_secret"],
  connection_count: 1,
  limited_calls_24h: null,
};
const connection = {
  id: "connection-1",
  tenant_id: "organization-1",
  provider: "ERPNEXT",
  name: "ERP connection",
  organization: "Customer",
  enabled: true,
  updated_at: "2026-12-30T12:00:00Z",
  has_error: false,
  credentials_configured: true,
};
function integrations() {
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    Response.json(
      String(path).includes("integration-providers")
        ? { results: [provider], other_sources: [] }
        : String(path).includes("/integrations?")
          ? { count: 1, results: [connection] }
          : { count: 0, results: [] },
    ),
  );
}

it("requires new credentials and justification before rotating a connector", async () => {
  integrations();
  render(<PlatformIntegrationHub organization="organization-1" />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Rotate encrypted credentials" }),
  );
  expect(
    screen.getByRole("button", { name: "Confirm integration change" }),
  ).toBeDisabled();
  fireEvent.change(screen.getByLabelText("New api key"), {
    target: { value: "synthetic-new-key" },
  });
  fireEvent.change(screen.getByLabelText("New api secret"), {
    target: { value: "synthetic-new-secret" },
  });
  fireEvent.change(screen.getByLabelText("Integration change justification"), {
    target: { value: "Rotate approved connector credentials" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm integration change" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/organizations/organization-1/integrations/connection-1/rotate",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining(
          '"expected_updated_at":"2026-12-30T12:00:00Z"',
        ),
      }),
    ),
  );
  await waitFor(() =>
    expect(screen.queryByLabelText("New api secret")).not.toBeInTheDocument(),
  );
});

it("does not expose integration mutations to readers", async () => {
  integrations();
  identity.capabilities = ["integrations.read"];
  render(<PlatformIntegrationHub />);
  await screen.findByText("ERP connection · Customer");
  expect(
    screen.queryByRole("button", { name: "Rotate encrypted credentials" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Edit provider policy" }),
  ).not.toBeInTheDocument();
});

it("schedules a numeric published contract version without opening a payment gateway", async () => {
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    Response.json(
      String(path).includes("/plans?")
        ? { results: [{ id: "plan-1", name: "Target plan", active: true }] }
        : String(path).includes("/versions?")
          ? {
              results: [
                {
                  id: 2,
                  number: 2,
                  definition: {
                    name: "Target plan",
                    currency: "USD",
                    monthly_price: 5600,
                  },
                },
              ],
            }
          : { results: [] },
    ),
  );
  render(
    <PlatformSubscriptionChanges
      organization="organization-1"
      subscription={{
        id: "subscription-1",
        status: "ACTIVE",
        current_period_end: "2027-02-01T00:00:00Z",
      }}
      onChanged={vi.fn()}
    />,
  );
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Schedule versioned contract change",
    }),
  );
  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Target plan" }));
  fireEvent.click(await screen.findByRole("option", { name: "Target plan" }));
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      expect.stringContaining("/plans/plan-1/versions"),
      expect.any(Object),
    ),
  );
  fireEvent.mouseDown(
    screen.getByRole("combobox", { name: "Published contract version" }),
  );
  fireEvent.click(await screen.findByRole("option", { name: /Version 2/ }));
  expect(
    screen.getByRole("button", { name: "Confirm subscription action" }),
  ).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Subscription change justification"), {
    target: { value: "Review full-cycle renewal contract" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm subscription action" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/organizations/organization-1/subscription-transitions",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"target_version_id":2'),
      }),
    ),
  );
});

it("requires provider evidence before settling uncertain usage", async () => {
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    Response.json(
      String(path).includes("usage-reservations?")
        ? {
            count: 1,
            results: [
              {
                id: "reservation-1",
                tenant_id: "organization-1",
                capacity: 5000,
                actual_quantity: null,
                status: "UNCERTAIN",
                created_at: "2026-12-30T12:00:00Z",
                period_start: "2026-12-01",
              },
            ],
          }
        : { count: 0, results: [] },
    ),
  );
  render(<PlatformUsage />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Reconcile measured usage" }),
  );
  fireEvent.change(
    screen.getByLabelText("Usage reconciliation justification"),
    { target: { value: "Review provider token usage statement" } },
  );
  expect(
    screen.getByRole("button", { name: "Confirm measured usage" }),
  ).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Provider usage evidence reference"), {
    target: { value: "provider-statement-reference" },
  });
  fireEvent.change(screen.getByLabelText("Measured token quantity"), {
    target: { value: "30" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm measured usage" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/usage-reservations",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"actual_quantity":30'),
      }),
    ),
  );
});
