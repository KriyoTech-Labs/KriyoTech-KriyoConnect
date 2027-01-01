import { cleanup, fireEvent, render, screen, waitFor } from "@/test/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/lib/api";
import { StandaloneProductDashboard } from "./standalone-product-dashboard";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  window.history.replaceState({}, "", "/");
});
it.each([
  { product: "kriyocrm", mode: "trial" },
  { product: "healthcare", mode: "trial" },
  { product: "kriyocrm", mode: "paid" },
  { product: "healthcare", mode: "paid" },
] as const)(
  "assigns a $mode $product plan to the client selected from company access",
  async ({ product, mode }) => {
    window.history.replaceState({}, "", "/?tenant=client-1");
    vi.mocked(apiFetch).mockImplementation(async (path, options) => {
      if (options?.method === "POST")
        return Response.json({
          trial_ends_at: "2027-01-15",
          subscription: { current_period_end: "2027-01-31" },
        });
      if (String(path).includes("/pricing"))
        return Response.json({
          active: true,
          revision: 1,
          features: [],
          plans: [
            {
              code: "starter",
              name: "Starter",
              active: true,
              included_features: [],
              monthly_price: 10000,
              quarterly_price: 0,
              semi_annual_price: 0,
              annual_price: 0,
            },
          ],
        });
      if (String(path) === "/admin/companies/client-1")
        return Response.json({
          company: { id: "client-1", name: "Acme", workspace_key: "acme" },
        });
      if (String(path).startsWith("/admin/companies?"))
        return Response.json({ results: [] });
      return Response.json({
        results: [],
        summary: {},
        page: 1,
        pages: 1,
        total: 0,
      });
    });
    render(
      <StandaloneProductDashboard
        product={product}
        label={product === "kriyocrm" ? "KriyoCRM" : "KriyoHealth"}
        description="Product clients"
      />,
    );
    await waitFor(() =>
      expect(
        (
          screen.getByRole("combobox", {
            name: /Client company/,
          }) as HTMLInputElement
        ).value,
      ).toBe("Acme · acme"),
    );
    fireEvent.change(screen.getByLabelText("Assignment type"), {
      target: { value: mode },
    });
    fireEvent.change(
      screen.getByLabelText(
        mode === "paid" ? "Assignment reason" : "Grant reason",
      ),
      {
        target: { value: "Approved client pilot" },
      },
    );
    fireEvent.click(
      screen.getByRole("button", {
        name:
          mode === "paid" ? "Assign paid plan" : "Grant audited product trial",
      }),
    );
    await waitFor(() =>
      expect(apiFetch).toHaveBeenCalledWith(
        `/admin/companies/client-1/products/${product}/${mode === "paid" ? "assign" : "trial"}`,
        {
          method: "POST",
          body: JSON.stringify(
            mode === "paid"
              ? {
                  plan_code: "starter",
                  billing_cycle: "MONTHLY",
                  replace_existing: false,
                  reason: "Approved client pilot",
                }
              : {
                  plan_code: "starter",
                  trial_days: 14,
                  reason: "Approved client pilot",
                },
          ),
        },
      ),
    );
  },
);
