import { describe, expect, it } from "vitest";
import { canOpenWorkspacePage, type NavigationAccess } from "./navigation-access";
import { publicIdentityPath } from "@/features/auth/identity";

const access: NavigationAccess = {
  role: "FINANCE",
  branch_scope_enabled: true,
  entitlements: { features: { healthcare: { enabled: true }, po_grn_matching: { enabled: true } } },
};

describe("Healthcare workspace access", () => {
  it("separates public patient sign-in from the entitled staff front desk", () => {
    expect(publicIdentityPath("/portal/healthcare")).toBe(true);
    expect(publicIdentityPath("/healthcare/frontdesk")).toBe(false);
    expect(publicIdentityPath("/portal/healthcare/queue-display")).toBe(true);
    expect(publicIdentityPath("/healthcare/flow")).toBe(false);
    expect(publicIdentityPath("/healthcare/discharge")).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/discharge", { ...access, role: "EMPLOYEE" })).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/discharge", { ...access, entitlements: { features: {} } })).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/flow", { ...access, role: "EMPLOYEE" })).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/flow", { ...access, entitlements: { features: {} } })).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/frontdesk", { ...access, role: "EMPLOYEE" })).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/frontdesk", { ...access, entitlements: { features: {} } })).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/frontdesk", { ...access, role: "DRIVER" })).toBe(false);
  });
  it("requires the Healthcare feature even when procurement matching is enabled", () => {
    const disabled = { ...access, entitlements: { features: { po_grn_matching: { enabled: true } } } };
    expect(canOpenWorkspacePage("/healthcare", disabled)).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/procurement", disabled)).toBe(false);
  });

  it("permits branch-scoped finance access and restricts the review queue to financial roles", () => {
    expect(canOpenWorkspacePage("/healthcare/revenue", access)).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/revenue", { ...access, role: "STORE" })).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/inventory", { ...access, role: "STORE" })).toBe(true);
    expect(canOpenWorkspacePage("/healthcare", { ...access, role: "DRIVER" })).toBe(false);
  });

  it("requires procurement matching independently of Healthcare", () => {
    const disabled = { ...access, entitlements: { features: { healthcare: { enabled: true } } } };
    expect(canOpenWorkspacePage("/healthcare", disabled)).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/procurement", disabled)).toBe(false);
  });

  it("shows claims only with both Healthcare features and a finance-facing role", () => {
    expect(canOpenWorkspacePage("/healthcare/insurance", access)).toBe(false);
    const enabled = { ...access, entitlements: { features: { healthcare: { enabled: true }, healthcare_claims: { enabled: true } } } };
    expect(canOpenWorkspacePage("/healthcare/insurance", enabled)).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/cashless", enabled)).toBe(true);
    expect(canOpenWorkspacePage("/healthcare/cashless", access)).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/cashless", { ...enabled, role: "EMPLOYEE" })).toBe(false);
    expect(canOpenWorkspacePage("/healthcare/insurance", { ...enabled, role: "STORE" })).toBe(false);
  });

  it("allows hospital staff workspaces without exposing financial revenue pages", () => {
    for (const role of ["HR", "EMPLOYEE"]) {
      const staff = { ...access, role };
      expect(canOpenWorkspacePage("/healthcare/hospital", staff)).toBe(true);
      expect(canOpenWorkspacePage("/healthcare/portal", staff)).toBe(true);
      expect(canOpenWorkspacePage("/healthcare/revenue", staff)).toBe(false);
      expect(canOpenWorkspacePage("/healthcare/hospital", { ...staff, entitlements: { features: {} } })).toBe(false);
    }
  });
});
