import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/lib/api";
import { PlatformOverview, PlatformWorkspace } from "./platform-workspace";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
const identity = vi.hoisted(() => ({
  capabilities: ["organizations.read", "applications.read", "support.request"],
}));
vi.mock("@/components/admin/platform-context", () => ({
  usePlatformIdentity: () => identity,
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("renders backend metrics and identifies metrics that are unavailable", async () => {
  vi.mocked(apiFetch).mockResolvedValue(
    Response.json({
      organizations: 7,
      registered_users: 29,
      active: 4,
      trial: 2,
      suspended: 1,
      as_of: "2026-12-29",
    }),
  );
  render(<PlatformOverview />);
  expect(await screen.findByText("29")).toBeInTheDocument();
  expect(
    screen.getByText(/unavailable counts are not zero/),
  ).toBeInTheDocument();
});

it("does not fetch a resource without its capability", () => {
  render(<PlatformWorkspace resource="access" />);
  expect(screen.getByText(/does not have the required/)).toBeInTheDocument();
  expect(apiFetch).not.toHaveBeenCalled();
});

it("searches organizations through the server and renders an empty state", async () => {
  vi.mocked(apiFetch).mockImplementation(async () =>
    Response.json({ count: 0, results: [] }),
  );
  render(<PlatformWorkspace resource="organizations" />);
  expect(await screen.findByText("No records found.")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Search"), {
    target: { value: "Customer A" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Search", exact: true }));
  await waitFor(() =>
    expect(apiFetch).toHaveBeenLastCalledWith(
      expect.stringContaining("q=Customer+A"),
      expect.any(Object),
    ),
  );
});

it("shows API errors without displaying stale records", async () => {
  vi.mocked(apiFetch).mockResolvedValue(
    Response.json({ detail: "Staff session expired" }, { status: 403 }),
  );
  render(<PlatformWorkspace resource="applications" />);
  expect(await screen.findByText("Staff session expired")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

it("requires confirmation before revoking a support session", async () => {
  vi.mocked(apiFetch).mockImplementation(async (_path, init) =>
    init?.method === "DELETE"
      ? new Response(null, { status: 204 })
      : Response.json({
          count: 1,
          results: [
            {
              id: "session-1",
              organization: "Customer",
              status: "APPROVED",
              expires_at: "2026-12-29",
              read_only: true,
            },
          ],
        }),
  );
  render(<PlatformWorkspace resource="support" />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Revoke", exact: true }),
  );
  expect(apiFetch).toHaveBeenCalledTimes(1);
  fireEvent.click(
    screen.getByRole("button", { name: "Revoke access", exact: true }),
  );
  await waitFor(() =>
    expect(apiFetch).toHaveBeenCalledWith(
      "/platform/support-sessions/session-1",
      expect.objectContaining({ method: "DELETE" }),
    ),
  );
});
