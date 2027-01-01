"use client";
import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Paper,
  Skeleton,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Company = {
  id: string;
  name: string;
  code: string;
  currency: string;
  timezone: string;
  language: string;
  active: boolean;
  etag: string;
};
type Branch = {
  id: string;
  name: string;
  code: string;
  company_id: string | null;
  active: boolean;
  is_default: boolean;
  etag: string;
};
type Fields = Record<string, string | boolean>;
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
  return data;
}
export function PlatformStructure({
  organization = "",
}: {
  organization?: string;
}) {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("organizations.read"),
    canManage = !!identity?.capabilities.includes("organizations.manage");
  const [scope, setScope] = useState(organization),
    [tenant, setTenant] = useState(organization),
    [companies, setCompanies] = useState<Company[]>([]),
    [branches, setBranches] = useState<Branch[]>([]),
    [companyPage, setCompanyPage] = useState(1),
    [branchPage, setBranchPage] = useState(1),
    [companyCount, setCompanyCount] = useState(0),
    [branchCount, setBranchCount] = useState(0),
    [archived, setArchived] = useState(false);
  const [revision, setRevision] = useState(0),
    [loading, setLoading] = useState(false),
    [busy, setBusy] = useState(false),
    [action, setAction] = useState(""),
    [fields, setFields] = useState<Fields>({}),
    [reason, setReason] = useState(""),
    [error, setError] = useState("");
  useEffect(() => {
    if (!scope || !canRead) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    Promise.all([
      apiFetch(
        `/platform/organizations/${scope}/legal-companies?page=${companyPage}`,
        { signal: controller.signal, cache: "no-store" },
      ).then(read),
      apiFetch(
        `/platform/organizations/${scope}/structure?page=${branchPage}`,
        { signal: controller.signal, cache: "no-store" },
      ).then(read),
    ])
      .then(([entities, locations]) => {
        if (controller.signal.aborted) return;
        setCompanies(entities.results);
        setCompanyCount(entities.count);
        setBranches(locations.results);
        setBranchCount(locations.count);
        setArchived(!!entities.organization_archived);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [scope, canRead, companyPage, branchPage, revision]);
  function open(name: string, values: Fields) {
    setAction(name);
    setFields(values);
    setReason("");
    setError("");
  }
  function text(key: string, label: string) {
    return (
      <TextField
        key={key}
        label={label}
        value={String(fields[key] || "")}
        disabled={busy}
        onChange={(event) =>
          setFields((previous) => ({ ...previous, [key]: event.target.value }))
        }
      />
    );
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const company = action.startsWith("company"),
        editing = action.endsWith("edit"),
        payload: Record<string, unknown> = { ...fields, reason };
      if (company) {
        if (!payload.currency) delete payload.currency;
        if (!payload.timezone) delete payload.timezone;
      } else payload.company_id = payload.company_id || null;
      await read(
        await apiFetch(
          `/platform/organizations/${scope}/${company ? "legal-companies" : "structure"}`,
          {
            method: editing ? (company ? "PATCH" : "PUT") : "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          },
        ),
      );
      setAction("");
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!canRead)
    return (
      <Alert severity="warning">
        Organization read permission is required.
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Legal companies and branches</Typography>
      <Alert severity="info">
        Legal companies belong to one organization. Assign branches before
        creating accounting records. Branch codes and legal-company assignment
        become fixed once accounting records exist; historical books require a
        reviewed migration.
      </Alert>
      <Stack
        component="form"
        direction="row"
        spacing={2}
        onSubmit={(event) => {
          event.preventDefault();
          setScope(tenant.trim());
          setCompanyPage(1);
          setBranchPage(1);
        }}
      >
        <TextField
          label="Organization ID"
          value={tenant}
          onChange={(event) => setTenant(event.target.value)}
          fullWidth
        />
        <Button type="submit" disabled={!tenant.trim() || loading}>
          Load structure
        </Button>
      </Stack>
      {error && !action && <Alert severity="error">{error}</Alert>}
      {archived && (
        <Alert severity="warning">
          This organization is archived. Its structure is retained for review;
          restore the organization before editing.
        </Alert>
      )}
      {loading && <Skeleton height={80} />}
      <Typography variant="h5">Legal companies</Typography>
      {scope && canManage && (
        <Button
          disabled={archived || loading}
          onClick={() =>
            open("company-create", {
              name: "",
              code: "",
              currency: "",
              timezone: "",
              language: "en",
            })
          }
        >
          Register legal company
        </Button>
      )}
      {companies.map((company) => (
        <Paper key={company.id} sx={{ p: 2 }}>
          <Typography variant="h6">{company.name}</Typography>
          <Typography>
            {company.code} � {company.currency} � {company.timezone} �{" "}
            {company.active ? "Active" : "Inactive"}
          </Typography>
          {canManage && (
            <Button
              disabled={archived || loading}
              onClick={() =>
                open("company-edit", {
                  company_id: company.id,
                  etag: company.etag,
                  name: company.name,
                  code: company.code,
                  currency: company.currency,
                  timezone: company.timezone,
                  language: company.language,
                  active: company.active,
                })
              }
            >
              Edit legal company
            </Button>
          )}
        </Paper>
      ))}
      {scope && !companies.length && !loading && (
        <Typography>No legal companies in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={companyPage === 1}
          onClick={() => setCompanyPage((value) => value - 1)}
        >
          Previous companies
        </Button>
        <Button
          disabled={companyPage * 25 >= companyCount}
          onClick={() => setCompanyPage((value) => value + 1)}
        >
          Next companies
        </Button>
      </Stack>
      <Typography variant="h5">Branches</Typography>
      {scope && canManage && (
        <Button
          disabled={archived || loading}
          onClick={() =>
            open("branch-create", {
              name: "",
              code: "",
              company_id: "",
              active: true,
              is_default: false,
            })
          }
        >
          Create organization branch
        </Button>
      )}
      {branches.map((branch) => (
        <Paper key={branch.id} sx={{ p: 2 }}>
          <Typography variant="h6">{branch.name}</Typography>
          <Typography>
            {branch.code} � {branch.active ? "Active" : "Inactive"}
            {branch.is_default ? " � Default branch" : ""} �{" "}
            {branch.company_id
              ? companies.find((company) => company.id === branch.company_id)
                  ?.name || "Company outside the current page"
              : "No legal company assigned"}
          </Typography>
          {canManage && (
            <Button
              disabled={archived || loading}
              onClick={() =>
                open("branch-edit", {
                  branch_id: branch.id,
                  etag: branch.etag,
                  name: branch.name,
                  code: branch.code,
                  company_id: branch.company_id || "",
                  active: branch.active,
                  is_default: branch.is_default,
                })
              }
            >
              Edit organization branch
            </Button>
          )}
        </Paper>
      ))}
      {scope && !branches.length && !loading && (
        <Typography>No branches in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={branchPage === 1}
          onClick={() => setBranchPage((value) => value - 1)}
        >
          Previous branches
        </Button>
        <Button
          disabled={branchPage * 25 >= branchCount}
          onClick={() => setBranchPage((value) => value + 1)}
        >
          Next branches
        </Button>
      </Stack>
      <Dialog
        open={!!action}
        onClose={() => {
          if (!busy) setAction("");
        }}
        fullWidth
      >
        <DialogTitle>Review {action.replaceAll("-", " ")}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {text(
              "name",
              action.startsWith("company")
                ? "Legal company name"
                : "Branch name",
            )}
            {text(
              "code",
              action.startsWith("company") ? "Company code" : "Branch code",
            )}
            {action.startsWith("company") ? (
              <>
                {text("currency", "Currency")}
                {text("timezone", "Timezone")}
                {text("language", "Language")}
                <Typography variant="caption">
                  Empty currency or timezone uses platform defaults for new
                  companies. Accounting history prevents later currency
                  reinterpretation.
                </Typography>
              </>
            ) : (
              <>
                <TextField
                  select
                  label="Legal company"
                  value={String(fields.company_id || "")}
                  onChange={(event) =>
                    setFields((previous) => ({
                      ...previous,
                      company_id: event.target.value,
                    }))
                  }
                >
                  <MenuItem value="">Unassigned</MenuItem>
                  {!!fields.company_id &&
                    !companies.some(
                      (company) => company.id === fields.company_id,
                    ) && (
                      <MenuItem value={String(fields.company_id)}>
                        Existing company outside this page
                      </MenuItem>
                    )}
                  {companies
                    .filter(
                      (company) =>
                        company.active || company.id === fields.company_id,
                    )
                    .map((company) => (
                      <MenuItem key={company.id} value={company.id}>
                        {company.name}
                      </MenuItem>
                    ))}
                </TextField>
                <FormControlLabel
                  label="Default branch"
                  control={
                    <Switch
                      checked={!!fields.is_default}
                      onChange={(event) =>
                        setFields((previous) => ({
                          ...previous,
                          is_default: event.target.checked,
                        }))
                      }
                    />
                  }
                />
                <Alert severity="info">
                  The first branch becomes the default. To change defaults, make
                  another active branch the default first.
                </Alert>
              </>
            )}
            {(action.startsWith("branch") || action === "company-edit") && (
              <FormControlLabel
                label="Active"
                control={
                  <Switch
                    checked={!!fields.active}
                    onChange={(event) =>
                      setFields((previous) => ({
                        ...previous,
                        active: event.target.checked,
                      }))
                    }
                  />
                }
              />
            )}
            <TextField
              label="Structure change justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setAction("")}>
            Cancel
          </Button>
          <Button
            disabled={
              busy || reason.trim().length < 8 || !fields.name || !fields.code
            }
            onClick={() => void save()}
          >
            Confirm structure change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
