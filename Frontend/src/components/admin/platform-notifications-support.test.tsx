import "@testing-library/jest-dom/vitest";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { apiFetch } from "@/lib/api";
import { PlatformNotificationTemplates } from "./platform-notification-templates";
import { PlatformSupportAttachments } from "./platform-support-attachments";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
vi.mock("./platform-context", () => ({
  usePlatformIdentity: () => ({
    capabilities: ["notifications.read", "notifications.manage"],
  }),
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
const response = (data: unknown) =>
  Promise.resolve(new Response(JSON.stringify(data), { status: 200 }));
it("confirms a reviewed template with its original revision timestamp", async () => {
  const template = {
    key: "trial-ending",
    title: "Trial ending",
    body: "Ends on ${deadline}",
    enabled: false,
    updated_at: "2026-12-30T00:00:00Z",
    channel: "IN_APP",
  };
  vi.mocked(apiFetch).mockImplementation((url) =>
    response(
      String(url).includes("notification-deliveries")
        ? { count: 0, results: [] }
        : [template],
    ),
  );
  render(<PlatformNotificationTemplates />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Review trial-ending template" }),
  );
  const confirm = screen.getByRole("button", {
    name: "Confirm reviewed notification template",
  });
  expect(confirm).toBeDisabled();
  fireEvent.click(screen.getByLabelText("Enable scheduled lifecycle notice"));
  fireEvent.change(screen.getByLabelText("Template review justification"), {
    target: { value: "Review customer-facing expiry notice" },
  });
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(
      vi
        .mocked(apiFetch)
        .mock.calls.some(([, options]) => options?.method === "PUT"),
    ).toBe(true),
  );
  const options = vi
    .mocked(apiFetch)
    .mock.calls.find(([, options]) => options?.method === "PUT")![1]!;
  expect(JSON.parse(String(options.body))).toMatchObject({
    enabled: true,
    confirm: true,
    expected_updated_at: template.updated_at,
  });
});
it("uploads customer evidence as multipart and cannot mark it internal", async () => {
  vi.mocked(apiFetch).mockImplementation((_url, options) =>
    response(
      options?.method === "POST"
        ? { id: "attachment-1" }
        : { count: 0, results: [] },
    ),
  );
  render(
    <PlatformSupportAttachments
      base="/support/tickets"
      ticket="ticket-1"
      customer
      canManage
      closed={false}
    />,
  );
  await screen.findByText("No attachments.");
  expect(
    screen.queryByLabelText("Internal staff attachment"),
  ).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Support attachment file"), {
    target: {
      files: [
        new File(["%PDF-1.7"], "evidence.pdf", { type: "application/pdf" }),
      ],
    },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Scan and upload attachment" }),
  );
  await waitFor(() =>
    expect(
      vi
        .mocked(apiFetch)
        .mock.calls.some(([, options]) => options?.method === "POST"),
    ).toBe(true),
  );
  const options = vi
    .mocked(apiFetch)
    .mock.calls.find(([, options]) => options?.method === "POST")![1]!;
  expect(options.body).toBeInstanceOf(FormData);
  expect((options.body as FormData).get("internal")).toBe("false");
});
