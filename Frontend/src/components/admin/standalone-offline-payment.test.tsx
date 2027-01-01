import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/lib/api";
import { StandaloneOfflinePayment } from "./standalone-offline-payment";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
const assignment = {
  id: "assignment-1",
  amount_paise: 49950,
  recorded_paise: 0,
  remaining_paise: 49950,
  currency: "INR",
  today: "2026-12-29",
};

function fill() {
  fireEvent.change(screen.getByLabelText("Payment amount"), {
    target: { value: "199.50" },
  });
  fireEvent.change(screen.getByLabelText("Payment date"), {
    target: { value: "2026-12-01" },
  });
  fireEvent.change(screen.getByLabelText("Payment reference"), {
    target: { value: "BANK-REF-001" },
  });
  fireEvent.change(screen.getByLabelText("Payment recording reason"), {
    target: { value: "Verified bank payment received" },
  });
  fireEvent.change(screen.getByLabelText("Payment receipt"), {
    target: {
      files: [
        new File(["%PDF-1.4\n"], "bank-proof.pdf", { type: "application/pdf" }),
      ],
    },
  });
}

it.each(["kriyocrm", "healthcare"] as const)(
  "records a %s payment with date, reference, private receipt and an idempotency key",
  async (product) => {
    vi.mocked(apiFetch).mockResolvedValue(
      Response.json({ payment: { id: "payment-1" } }, { status: 201 }),
    );
    const onRecorded = vi.fn().mockResolvedValue(undefined);
    render(
      <StandaloneOfflinePayment
        product={product}
        label={product}
        subscriptionId="subscription-1"
        assignment={assignment}
        onRecorded={onRecorded}
      />,
    );
    fill();
    fireEvent.submit(
      screen
        .getByRole("button", { name: "Record offline payment" })
        .closest("form")!,
    );
    await waitFor(() => expect(onRecorded).toHaveBeenCalledOnce());
    const [path, options] = vi.mocked(apiFetch).mock.calls[0];
    expect(path).toBe(
      `/admin/products/${product}/subscriptions/subscription-1/offline-payments`,
    );
    const data = options?.body as FormData;
    expect(data).toBeInstanceOf(FormData);
    expect(data.get("amount_paise")).toBe("19950");
    expect(data.get("payment_date")).toBe("2026-12-01");
    expect(data.get("reference")).toBe("BANK-REF-001");
    expect(data.get("assignment_id")).toBe(assignment.id);
    expect(String(data.get("request_key"))).toMatch(/^[a-f0-9-]{36}$/);
    expect((data.get("receipt") as File).name).toBe("bank-proof.pdf");
  },
);

it("keeps the same request key on retry after a scanner error", async () => {
  vi.mocked(apiFetch)
    .mockResolvedValueOnce(
      Response.json(
        { detail: "Receipt scanning is unavailable." },
        { status: 503 },
      ),
    )
    .mockResolvedValueOnce(
      Response.json({ payment: { id: "payment-1" } }, { status: 201 }),
    );
  const onRecorded = vi.fn().mockResolvedValue(undefined);
  render(
    <StandaloneOfflinePayment
      product="kriyocrm"
      label="KriyoCRM"
      subscriptionId="sub"
      assignment={assignment}
      onRecorded={onRecorded}
    />,
  );
  fill();
  fireEvent.submit(
    screen
      .getByRole("button", { name: "Record offline payment" })
      .closest("form")!,
  );
  await screen.findByRole("alert");
  expect(onRecorded).not.toHaveBeenCalled();
  fireEvent.submit(
    screen
      .getByRole("button", { name: "Record offline payment" })
      .closest("form")!,
  );
  await waitFor(() => expect(onRecorded).toHaveBeenCalledOnce());
  const first = vi.mocked(apiFetch).mock.calls[0][1]?.body as FormData;
  const retry = vi.mocked(apiFetch).mock.calls[1][1]?.body as FormData;
  expect(first.get("request_key")).toBe(retry.get("request_key"));
});

it("does not allow another payment when the assignment is fully paid", () => {
  render(
    <StandaloneOfflinePayment
      product="healthcare"
      label="KriyoHealth"
      subscriptionId="sub"
      assignment={{ ...assignment, remaining_paise: 0, recorded_paise: 49950 }}
      onRecorded={vi.fn()}
    />,
  );
  expect(screen.getByText("This assignment is fully paid.")).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: "Record offline payment" }),
  ).toBeNull();
});
