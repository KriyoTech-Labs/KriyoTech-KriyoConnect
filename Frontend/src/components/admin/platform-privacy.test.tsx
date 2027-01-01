import "@testing-library/jest-dom/vitest";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { apiFetch } from "@/lib/api";
import { PlatformPrivacy } from "./platform-privacy";
import { PlatformTickets } from "./platform-tickets";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
const identity = vi.hoisted(() => ({
  capabilities: ["privacy.read", "privacy.manage"],
}));
vi.mock("./platform-context", () => ({ usePlatformIdentity: () => identity }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  identity.capabilities = ["privacy.read", "privacy.manage"];
});
const response = (data: unknown) =>
  Promise.resolve(new Response(JSON.stringify(data), { status: 200 }));
it("uses the reviewed case revision and requires a justification", async () => {
  const row = {
    id: "case-1",
    tenant_id: "tenant-1",
    request_type: "ACCESS",
    status: "PENDING",
    revision: 4,
    due_at: "2027-01-10",
    overdue: false,
    legal_hold: false,
    identity_verified: false,
  };
  vi.mocked(apiFetch).mockImplementation((_url, options) =>
    response(options?.method === "PATCH" ? row : { count: 1, results: [row] }),
  );
  render(<PlatformPrivacy organization="tenant-1" />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Review privacy case" }),
  );
  expect(
    screen.getByRole("button", { name: "Confirm reviewed privacy action" }),
  ).toBeDisabled();
  fireEvent.change(
    screen.getByLabelText("Reviewed identity evidence reference"),
    { target: { value: "secure-reviewed-identity" } },
  );
  fireEvent.change(screen.getByLabelText("Privacy decision justification"), {
    target: { value: "Review independent identity evidence" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Confirm reviewed privacy action" }),
  );
  await waitFor(() =>
    expect(
      vi
        .mocked(apiFetch)
        .mock.calls.some(
          ([url, options]) =>
            url === "/platform/privacy-requests/case-1" &&
            options?.method === "PATCH",
        ),
    ).toBe(true),
  );
  const options = vi
    .mocked(apiFetch)
    .mock.calls.find(([, options]) => options?.method === "PATCH")![1]!;
  expect(JSON.parse(String(options.body))).toMatchObject({
    revision: 4,
    status: "IN_PROGRESS",
    confirm: true,
    identity_reference: "secure-reviewed-identity",
  });
});
it("keeps privacy mutations unavailable to a reader", async () => {
  identity.capabilities = ["privacy.read"];
  vi.mocked(apiFetch).mockImplementation(() =>
    response({ count: 0, results: [] }),
  );
  render(<PlatformPrivacy />);
  await screen.findByText("No privacy cases found.");
  expect(
    screen.queryByRole("button", { name: "Register privacy request" }),
  ).not.toBeInTheDocument();
});
it("loads older customer messages without replacing the current page", async () => {
  const ticket = {
    id: "ticket-1",
    subject: "Support history",
    status: "OPEN",
    priority: "NORMAL",
    messages: [{ id: 2, body: "Recent reply", created_at: "2026-12-30" }],
    messages_next_cursor: "signed-cursor",
    events: [],
  };
  vi.mocked(apiFetch).mockImplementation((url) =>
    response(
      String(url).includes("messages_cursor=")
        ? {
            ...ticket,
            messages: [
              { id: 1, body: "Older reply", created_at: "2026-12-29" },
            ],
            messages_next_cursor: null,
          }
        : String(url).endsWith("/ticket-1")
          ? ticket
          : { count: 1, results: [ticket] },
    ),
  );
  render(<PlatformTickets customer />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Open conversation" }),
  );
  await screen.findByText("Recent reply");
  fireEvent.click(screen.getByRole("button", { name: "Load older messages" }));
  await screen.findByText("Older reply");
  expect(screen.getByText("Recent reply")).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Load older messages" }),
  ).not.toBeInTheDocument();
});
