import { redirect } from "next/navigation";
import { canonicalAdminPath } from "@/lib/admin-tool-routes";

export default async function RedirectLegacyTool({
  params,
  searchParams,
}: {
  params: Promise<{ section: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ section }, values] = await Promise.all([params, searchParams]);
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    for (const item of Array.isArray(value) ? value : value ? [value] : []) {
      query.append(key, item);
    }
  }
  redirect(
    canonicalAdminPath(
      `/super-admin/${encodeURIComponent(section)}${query.size ? `?${query}` : ""}`,
    ),
  );
}
