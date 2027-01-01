import "@testing-library/jest-dom/vitest";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { apiFetch } from "@/lib/api";
import { PlatformApplications } from "./platform-applications";
import { PlatformSettings } from "./platform-settings";
import { PlatformOperationalControls } from "./platform-operational-controls";
import { PlatformExports } from "./platform-data";
import { PlatformTickets } from "./platform-tickets";
import { PlatformOrganization } from "./platform-organization";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
const identity = vi.hoisted(() => ({
  email: "operator@example.test",
  capabilities: [
    "applications.read",
    "applications.manage",
    "settings.read",
    "settings.manage",
    "users.manage",
    "data.export",
  ],
}));
vi.mock("@/components/admin/platform-context", () => ({
  usePlatformIdentity: () => identity,
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  identity.capabilities = [
    "applications.read",
    "applications.manage",
    "settings.read",
    "settings.manage",
    "users.manage",
    "data.export",
  ];
});
const application = {
  key: "crm",
  name: "CRM",
  version: "2.0",
  release_status: "STABLE",
  dependencies: [],
  required_permissions: [],
  configuration_schema: {},
};

it("scopes organization drill-downs and confirms operational holds", async () => {
  identity.capabilities = [
    "organizations.read",
    "organizations.manage",
    "usage.read",
  ];
  const summary = {
    id: "organization-1",
    name: "Scoped organization",
    workspace_key: "scoped",
    users: 2,
    branches: 1,
    subscription: {
      id: "subscription-1",
      status: "TRIAL",
      plan: null,
      trial_ends_at: null,
      current_period_end: null,
    },
  };
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    Response.json(
      String(path).includes("/usage?") ||
        String(path).includes("/usage-reservations?")
        ? { count: 0, results: [] }
        : String(path).includes("/resource-budgets")
          ? { actual: {}, limits: {}, scope: {} }
          : summary,
    ),
  );
  render(<PlatformOrganization organization="organization-1" />);
  expect(await screen.findByText("Scoped organization")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "Usage", exact: true }));
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      expect.stringContaining("tenant_id=organization-1"),
      expect.any(Object),
    ),
  );
  fireEvent.click(screen.getByRole("tab", { name: "Overview", exact: true }));
  fireEvent.click(
    screen.getByRole("button", { name: "Review organization suspension" }),
  );
  expect(
    screen.getByRole("button", { name: "Confirm organization change" }),
  ).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Organization action justification"), {
    target: { value: "Investigate operational access incident" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm organization change" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/organizations/organization-1/lifecycle",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"expected_status":"TRIAL"'),
      }),
    ),
  );
});

it("allows catalog inspection without exposing a write action to read-only staff", async () => {
  identity.capabilities = ["applications.read"];
  vi.mocked(apiFetch).mockResolvedValue(
    Response.json({ count: 1, results: [application] }),
  );
  render(<PlatformApplications />);
  fireEvent.click(
    await screen.findByRole("button", { name: "View definition" }),
  );
  expect(screen.getByLabelText("Application definition JSON")).toBeDisabled();
  expect(
    screen.queryByRole("button", { name: "Confirm application change" }),
  ).toBeNull();
});

it("requires a justification before publishing application metadata changes", async () => {
  vi.mocked(apiFetch).mockImplementation(async (_path, init) =>
    init?.method === "PUT"
      ? Response.json(application)
      : Response.json({ count: 1, results: [application] }),
  );
  render(<PlatformApplications />);
  fireEvent.click(await screen.findByRole("button", { name: "Configure" }));
  expect(
    screen.getByRole("button", { name: "Confirm application change" }),
  ).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Change justification"), {
    target: { value: "Publish reviewed catalog metadata" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm application change" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/applications/crm",
      expect.objectContaining({ method: "PUT" }),
    ),
  );
});

it("sends a boolean setting only after confirmation and justification", async () => {
  vi.mocked(apiFetch).mockImplementation(async (_path, init) =>
    init?.method === "PATCH"
      ? Response.json({ key: "registration_enabled", value: false })
      : Response.json({ registration_enabled: true }),
  );
  render(<PlatformSettings />);
  await waitFor(() => expect(apiFetch).toHaveBeenCalled());
  fireEvent.mouseDown(screen.getByLabelText("Setting"));
  fireEvent.click(
    await screen.findByRole("option", { name: "registration enabled" }),
  );
  fireEvent.click(screen.getByRole("switch", { name: "registration enabled" }));
  fireEvent.click(
    screen.getByRole("button", { name: "Review setting change" }),
  );
  fireEvent.change(screen.getByLabelText("Setting change justification"), {
    target: { value: "Close registration for planned maintenance" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm setting change" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/settings",
      expect.objectContaining({
        method: "PATCH",
        body: expect.stringContaining('"value":false'),
      }),
    ),
  );
});

it("requires confirmation before globally revoking a customer account's sessions", async () => {
  vi.mocked(apiFetch).mockResolvedValue(
    Response.json({ id: "user-1", active: true }),
  );
  render(
    <PlatformOperationalControls
      resource="users"
      row={{
        id: "user-1",
        email: "customer@example.test",
        active: true,
        platform_staff: false,
      }}
      onChanged={() => {}}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Manage account" }));
  expect(apiFetch).not.toHaveBeenCalled();
  expect(
    screen.getByText(/Changes affect all organization memberships/),
  ).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Operational change justification"), {
    target: { value: "Revoke reported compromised sessions" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Confirm policy" }));
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/users",
      expect.objectContaining({
        body: expect.stringContaining('"action":"revoke_sessions"'),
      }),
    ),
  );
});

it("requires explicit metadata-export confirmation", async () => {
  vi.stubGlobal("crypto", {
    randomUUID: () => "00000000-0000-4000-8000-000000000001",
  });
  vi.mocked(apiFetch).mockImplementation(async (_path, init) =>
    init?.method === "POST"
      ? Response.json({ id: "export-1" }, { status: 201 })
      : Response.json({ count: 0, results: [] }),
  );
  render(<PlatformExports />);
  fireEvent.change(
    screen.getByLabelText("Organization ID for metadata export"),
    { target: { value: "organization-1" } },
  );
  fireEvent.change(screen.getByLabelText("Export justification"), {
    target: { value: "Approved metadata portability review" },
  });
  expect(
    screen.getByRole("button", { name: "Create metadata export" }),
  ).toBeDisabled();
  fireEvent.click(screen.getByRole("switch"));
  fireEvent.click(
    screen.getByRole("button", { name: "Create metadata export" }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/exports",
      expect.objectContaining({
        body: expect.stringContaining('"confirm":true'),
      }),
    ),
  );
});

it("never renders internal staff notes in the customer support conversation", async () => {
  const ticket = {
    id: "ticket-1",
    subject: "Setup assistance",
    status: "OPEN",
    priority: "NORMAL",
    tenant_id: "organization-1",
    resolution_due_at: null,
  };
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    String(path).endsWith("/ticket-1")
      ? Response.json({
          ...ticket,
          messages: [
            { id: 1, body: "Public guidance", internal: false },
            { id: 2, body: "Internal escalation evidence", internal: true },
          ],
        })
      : Response.json({ count: 1, results: [ticket] }),
  );
  render(<PlatformTickets customer />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Open conversation" }),
  );
  expect(await screen.findByText("Public guidance")).toBeInTheDocument();
  expect(screen.queryByText("Internal escalation evidence")).toBeNull();
});
