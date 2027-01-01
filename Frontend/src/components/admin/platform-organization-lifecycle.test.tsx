import "@testing-library/jest-dom/vitest";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { apiFetch } from "@/lib/api";
import {
  PlatformOrganizationLifecycle,
  CustomerOffboardingApprovals,
} from "./platform-organization-lifecycle";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
const identity = vi.hoisted(() => ({
  capabilities: [
    "organizations.read",
    "organizations.manage",
    "organizations.verify",
    "organizations.offboard",
  ],
}));
vi.mock("./platform-context", () => ({ usePlatformIdentity: () => identity }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  identity.capabilities = [
    "organizations.read",
    "organizations.manage",
    "organizations.verify",
    "organizations.offboard",
  ];
});
const profile = {
  id: "org-1",
  name: "Customer",
  workspace_key: "customer",
  archived: false,
  revision: 7,
  profile: { currency: "INR", timezone: "Asia/Kolkata", language: "en" },
  verification_status: "PENDING",
  verification_reference: "",
  retention_days: 365,
  legal_hold: false,
};
function fixture() {
  vi.mocked(apiFetch).mockImplementation(async (path) =>
    Response.json(
      String(path).includes("/profile")
        ? profile
        : String(path).includes("/offboarding")
          ? { results: [] }
          : {},
    ),
  );
}
it("submits a profile with the observed revision and an explicit reason", async () => {
  fixture();
  render(
    <PlatformOrganizationLifecycle
      organization="org-1"
      subscription={null}
      onChanged={vi.fn()}
    />,
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "Edit organization profile" }),
  );
  const confirm = screen.getByRole("button", {
    name: "Confirm lifecycle change",
  });
  expect(confirm).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Organization name"), {
    target: { value: "Reviewed customer" },
  });
  fireEvent.change(screen.getByLabelText("Lifecycle change justification"), {
    target: { value: "Review verified customer identity" },
  });
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/organizations/org-1/profile",
      expect.objectContaining({
        method: "PUT",
        body: expect.stringContaining('"revision":7'),
      }),
    ),
  );
});
it("keeps verification and retention actions out of read-only views", async () => {
  fixture();
  identity.capabilities = ["organizations.read"];
  render(
    <PlatformOrganizationLifecycle
      organization="org-1"
      subscription={null}
      onChanged={vi.fn()}
    />,
  );
  await screen.findByText("Onboarding and lifecycle");
  expect(
    screen.queryByRole("button", { name: "Review organization verification" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Archive organization" }),
  ).not.toBeInTheDocument();
});
it("requires an explicit customer authorization decision", async () => {
  vi.mocked(apiFetch).mockResolvedValue(
    Response.json({
      results: [
        {
          id: "request-1",
          status: "REQUESTED",
          created_at: "2026-12-30",
          reason: "Customer requested closure",
        },
      ],
    }),
  );
  render(<CustomerOffboardingApprovals />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Review offboarding request" }),
  );
  expect(apiFetch).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Authorize archival" }));
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/support/offboarding",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ workflow_id: "request-1", approve: true }),
      }),
    ),
  );
});
