"use client";
import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
type Profile = {
  id: string;
  name: string;
  workspace_key: string;
  archived: boolean;
  revision: number;
  profile: Record<string, string>;
  verification_status: string;
  verification_reference: string;
  retention_days: number;
  legal_hold: boolean;
};
type Member = {
  id: string;
  email: string;
  role: string;
  active: boolean;
  branch_scope_enabled: boolean;
};
type Invitation = {
  id: string;
  email: string;
  role: string;
  expires_at: string;
};
type Workflow = {
  id: string;
  status: string;
  created_at: string;
  retain_until: string | null;
  reason?: string;
};
type Subscription = {
  id: string;
  status: string;
  trial_ends_at: string | null;
} | null;
type Value = string | number | boolean;
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.detail || data.error || JSON.stringify(data));
  return data;
}
const roles = [
  "OWNER",
  "FINANCE",
  "APPROVER",
  "PURCHASE",
  "STORE",
  "AUDITOR",
  "FLEET",
  "DRIVER",
  "HR",
  "EMPLOYEE",
  "SALES_MANAGER",
  "SALES_REP",
];
const profileFields = [
  "industry",
  "currency",
  "timezone",
  "language",
  "contact_email",
  "phone",
  "city",
  "state",
  "gstin",
];
const brandFields = [
  "company_name",
  "primary_color",
  "secondary_color",
  "email_from_name",
  "email_reply_to",
  "terms_url",
  "privacy_url",
  "support_email",
  "support_phone",
];
export function PlatformOrganizationLifecycle({
  organization,
  subscription,
  onChanged,
}: {
  organization: string;
  subscription: Subscription;
  onChanged: () => void;
}) {
  const identity = usePlatformIdentity(),
    can = (capability: string) => !!identity?.capabilities.includes(capability);
  const [profile, setProfile] = useState<Profile | null>(null),
    [branding, setBranding] = useState<Record<string, string | boolean | null>>(
      {},
    ),
    [domain, setDomain] = useState<Record<string, unknown>>({});
  const [members, setMembers] = useState<Member[]>([]),
    [invitations, setInvitations] = useState<Invitation[]>([]),
    [workflows, setWorkflows] = useState<Workflow[]>([]),
    [memberPage, setMemberPage] = useState(1),
    [memberCount, setMemberCount] = useState(0);
  const [revision, setRevision] = useState(0),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [action, setAction] = useState("");
  const [fields, setFields] = useState<Record<string, Value>>({}),
    [reason, setReason] = useState(""),
    [file, setFile] = useState<File | null>(null);
  const requestKey = useRef({ fingerprint: "", key: "" });
  const base = `/platform/organizations/${encodeURIComponent(organization)}`;
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const endpoints = [
      "profile",
      "branding",
      "domain",
      "offboarding",
      ...(identity?.capabilities.includes("users.read")
        ? [`administrators?page=${memberPage}`]
        : []),
    ];
    Promise.all(
      endpoints.map((endpoint) =>
        apiFetch(`${base}/${endpoint}`, {
          signal: controller.signal,
          cache: "no-store",
        }).then(read),
      ),
    )
      .then(([current, brand, dns, offboardings, directory]) => {
        if (controller.signal.aborted) return;
        setProfile(current);
        setBranding(brand);
        setDomain(dns);
        setWorkflows(offboardings.results);
        setMembers(directory?.results || []);
        setInvitations(directory?.invitations || []);
        setMemberCount(directory?.count || 0);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, revision, memberPage, identity]);
  function open(name: string, values: Record<string, Value> = {}) {
    setAction(name);
    setFields(values);
    setReason("");
    setError("");
    setFile(null);
    requestKey.current = { fingerprint: "", key: "" };
  }
  function field(
    key: string,
    label = key.replaceAll("_", " "),
    options?: string[],
  ) {
    return (
      <TextField
        key={key}
        label={label}
        value={fields[key] ?? ""}
        disabled={busy}
        select={!!options}
        type={typeof fields[key] === "number" ? "number" : "text"}
        onChange={(event) =>
          setFields((previous) => ({
            ...previous,
            [key]:
              typeof previous[key] === "number"
                ? Number(event.target.value)
                : event.target.value,
          }))
        }
      >
        {options?.map((option) => (
          <MenuItem key={option} value={option}>
            {option.replaceAll("_", " ")}
          </MenuItem>
        ))}
      </TextField>
    );
  }
  async function save() {
    if (!profile) return;
    setBusy(true);
    setError("");
    try {
      let path = action,
        method = "POST",
        payload: Record<string, unknown> = {
          revision: profile.revision,
          reason,
          ...fields,
        };
      if (
        action === "profile" ||
        action === "branding" ||
        action === "retention"
      )
        method = "PUT";
      if (action === "member") {
        path = "administrators";
        method = "PATCH";
      }
      if (action === "invite") path = "administrators";
      if (action === "invitation") {
        path = `invitations/${fields.invitation_id}`;
        delete payload.invitation_id;
      }
      if (action === "offboarding-request") {
        path = "offboarding";
        const fingerprint = JSON.stringify(payload);
        if (requestKey.current.fingerprint !== fingerprint)
          requestKey.current = { fingerprint, key: crypto.randomUUID() };
        payload.request_key = requestKey.current.key;
      }
      if (action === "offboarding-update") {
        path = "offboarding";
        method = "PATCH";
        payload.confirm = true;
      }
      if (action === "archive") payload.confirm = true;
      if (action === "trial")
        payload = {
          ...payload,
          subscription_id: subscription?.id,
          expected_trial_end: subscription?.trial_ends_at,
        };
      if (action === "brand-assets") {
        if (!file) throw new Error("Choose a brand image.");
        const body = new FormData();
        body.set("revision", String(profile.revision));
        body.set("reason", reason);
        body.set("field", String(fields.field));
        body.set("file", file);
        await read(await apiFetch(`${base}/${path}`, { method, body }));
      } else
        await read(
          await apiFetch(`${base}/${path}`, {
            method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          }),
        );
      setAction("");
      setRevision((value) => value + 1);
      onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (loading && !profile)
    return <Typography>Loading organization lifecycle…</Typography>;
  if (!profile)
    return (
      <Alert severity="error">
        {error || "Organization configuration is unavailable."}
      </Alert>
    );
  return (
    <Stack spacing={3}>
      <Stack direction="row" sx={{ justifyContent: "space-between", gap: 2 }}>
        <Typography variant="h5">Onboarding and lifecycle</Typography>
        <Button
          disabled={loading}
          onClick={() => setRevision((value) => value + 1)}
        >
          Refresh lifecycle
        </Button>
      </Stack>
      {error && !action && <Alert severity="error">{error}</Alert>}
      {profile.archived && (
        <Alert severity="warning">
          This organization is archived. Restore it before editing its
          configuration. Restoration preserves billing terms; invitations and
          domain verification must be renewed.
        </Alert>
      )}
      <Paper sx={{ p: 3 }}>
        <Typography variant="h6">Organization profile</Typography>
        <Typography>
          {profile.name} · {profile.workspace_key}
        </Typography>
        {profileFields.map((key) => (
          <Typography key={key}>
            {key.replaceAll("_", " ")}: {profile.profile[key] || "Not set"}
          </Typography>
        ))}
        {can("organizations.manage") && (
          <Button
            disabled={profile.archived}
            onClick={() =>
              open("profile", {
                name: profile.name,
                ...Object.fromEntries(
                  profileFields.map((key) => [
                    key,
                    profile.profile[key] ||
                      (key === "currency"
                        ? "INR"
                        : key === "timezone"
                          ? "Asia/Kolkata"
                          : key === "language"
                            ? "en"
                            : ""),
                  ]),
                ),
              })
            }
          >
            Edit organization profile
          </Button>
        )}
      </Paper>
      <Paper sx={{ p: 3 }}>
        <Typography variant="h6">Verification</Typography>
        <Typography>{profile.verification_status}</Typography>
        <Typography>
          Evidence reference: {profile.verification_reference || "None"}
        </Typography>
        {can("organizations.verify") && (
          <Button
            disabled={profile.archived}
            onClick={() =>
              open("verification", {
                status: profile.verification_status,
                evidence_reference: profile.verification_reference,
              })
            }
          >
            Review organization verification
          </Button>
        )}
        {subscription?.status === "TRIAL" && can("organizations.manage") && (
          <Button
            disabled={profile.archived}
            onClick={() => open("trial", { days: 14 })}
          >
            Extend trial
          </Button>
        )}
      </Paper>
      {can("users.read") && (
        <Paper sx={{ p: 3 }}>
          <Typography variant="h6">Administrators and members</Typography>
          {can("users.manage") && can("organizations.manage") && (
            <Button
              disabled={profile.archived}
              onClick={() => open("invite", { email: "", role: "OWNER" })}
            >
              Invite organization administrator
            </Button>
          )}
          {members.map((member) => (
            <Stack
              key={member.id}
              direction={{ xs: "column", sm: "row" }}
              sx={{ justifyContent: "space-between", gap: 1, py: 1 }}
            >
              <Typography>
                {member.email} · {member.role} ·{" "}
                {member.active ? "Active" : "Inactive"}
                {member.branch_scope_enabled ? " · Branch restricted" : ""}
              </Typography>
              {can("users.manage") && can("organizations.manage") && (
                <Button
                  disabled={profile.archived}
                  onClick={() =>
                    open("member", {
                      membership_id: member.id,
                      role: member.role,
                      active: member.active,
                    })
                  }
                >
                  Edit member access
                </Button>
              )}
            </Stack>
          ))}
          <Button
            disabled={memberPage === 1}
            onClick={() => setMemberPage((value) => value - 1)}
          >
            Previous members
          </Button>
          <Button
            disabled={memberPage * 25 >= memberCount}
            onClick={() => setMemberPage((value) => value + 1)}
          >
            Next members
          </Button>
          {invitations.map((invitation) => (
            <Box key={invitation.id} sx={{ py: 1 }}>
              <Typography>
                Invitation: {invitation.email} · {invitation.role} · expires{" "}
                {invitation.expires_at}
              </Typography>
              {can("users.manage") && can("organizations.manage") && (
                <>
                  <Button
                    disabled={profile.archived}
                    onClick={() =>
                      open("invitation", {
                        invitation_id: invitation.id,
                        action: "resend",
                      })
                    }
                  >
                    Resend invitation
                  </Button>
                  <Button
                    disabled={profile.archived}
                    onClick={() =>
                      open("invitation", {
                        invitation_id: invitation.id,
                        action: "revoke",
                      })
                    }
                  >
                    Revoke invitation
                  </Button>
                </>
              )}
            </Box>
          ))}
        </Paper>
      )}
      <Paper sx={{ p: 3 }}>
        <Typography variant="h6">Branding and domain</Typography>
        <Typography>
          Brand: {String(branding.company_name || "Default")}
        </Typography>
        <Typography>
          Custom domain: {String(domain.domain || "Not configured")} ·{" "}
          {domain.verified ? "Ownership verified" : "Unverified"}
        </Typography>
        {!!domain.record_name && (
          <>
            <Typography>TXT record: {String(domain.record_name)}</Typography>
            <Typography sx={{ overflowWrap: "anywhere" }}>
              Value: {String(domain.record_value || "Verified")} · Expires{" "}
              {String(domain.expires_at)}
            </Typography>
          </>
        )}
        <Alert severity="info">
          DNS checks prove domain ownership. Routing and TLS must also be
          configured at the trusted ingress. SMTP credentials and sender
          authorization are managed separately.
        </Alert>
        {can("organizations.manage") && (
          <>
            <Button
              disabled={profile.archived}
              onClick={() =>
                open(
                  "branding",
                  Object.fromEntries(
                    brandFields.map((key) => [
                      key,
                      String(
                        branding[key] ||
                          (key === "primary_color"
                            ? "#1F3D2B"
                            : key === "secondary_color"
                              ? "#4A6B3D"
                              : key === "company_name"
                                ? profile.name
                                : key === "email_from_name"
                                  ? profile.name
                                  : ""),
                      ),
                    ]),
                  ),
                )
              }
            >
              Edit organization branding
            </Button>
            <Button
              disabled={profile.archived}
              onClick={() => open("brand-assets", { field: "logo_light" })}
            >
              Upload brand image
            </Button>
            <Button
              disabled={profile.archived}
              onClick={() =>
                open("domain", {
                  action: "request",
                  domain: String(domain.domain || ""),
                })
              }
            >
              Register custom domain
            </Button>
            {!!domain.domain && (
              <>
                <Button
                  disabled={profile.archived}
                  onClick={() => open("domain", { action: "check" })}
                >
                  Check DNS ownership
                </Button>
                <Button
                  disabled={profile.archived}
                  onClick={() => open("domain", { action: "remove" })}
                >
                  Remove custom domain
                </Button>
              </>
            )}
          </>
        )}
      </Paper>
      <Paper sx={{ p: 3 }}>
        <Typography variant="h6">
          Archival, retention and offboarding
        </Typography>
        <Typography>
          Retention policy: {profile.retention_days} days · Legal hold:{" "}
          {profile.legal_hold ? "Enabled" : "Disabled"}
        </Typography>
        <Alert severity="warning">
          Archival blocks customer access and preserves records. Offboarding
          needs owner authorization. Existing retention promises cannot be
          shortened. Expiry produces a review checkpoint; automatic
          business-data deletion is unavailable.
        </Alert>
        {can("organizations.offboard") && (
          <>
            <Button
              onClick={() =>
                open("archive", {
                  action: profile.archived ? "restore" : "archive",
                })
              }
            >
              {profile.archived
                ? "Restore archived organization"
                : "Archive organization"}
            </Button>
            <Button
              onClick={() =>
                open("retention", {
                  retention_days: profile.retention_days,
                  legal_hold: profile.legal_hold,
                })
              }
            >
              Edit retention and legal hold
            </Button>
            {!workflows.some((row) => row.status !== "CANCELLED") && (
              <Button onClick={() => open("offboarding-request")}>
                Request owner-authorized offboarding
              </Button>
            )}
          </>
        )}
        {workflows.map((workflow) => (
          <Box key={workflow.id} sx={{ py: 2 }}>
            {["REQUESTED", "AUTHORIZED"].includes(workflow.status) && (
              <Typography>
                <a
                  href={`/organization-approvals?organization=${encodeURIComponent(organization)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Customer owner approval link
                </a>{" "}
                · Works even when the workspace is archived; the owner must sign
                in with a dedicated customer account.
              </Typography>
            )}
            <Typography>
              Offboarding: {workflow.status} · Retain until{" "}
              {workflow.retain_until || "Not archived"}
            </Typography>
            {can("organizations.offboard") &&
              ["REQUESTED", "AUTHORIZED"].includes(workflow.status) && (
                <>
                  <Button
                    onClick={() =>
                      open("offboarding-update", {
                        workflow_id: workflow.id,
                        action: "cancel",
                      })
                    }
                  >
                    Cancel offboarding request
                  </Button>
                  {workflow.status === "AUTHORIZED" && (
                    <Button
                      onClick={() =>
                        open("offboarding-update", {
                          workflow_id: workflow.id,
                          action: "archive",
                        })
                      }
                    >
                      Finalize authorized archival
                    </Button>
                  )}
                </>
              )}
          </Box>
        ))}
      </Paper>
      <Dialog
        open={!!action}
        onClose={() => {
          if (!busy) setAction("");
        }}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle>Review {action.replaceAll("-", " ")}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {action === "profile" && (
              <>
                {field("name", "Organization name")}
                {profileFields.map((key) => field(key))}
              </>
            )}
            {action === "verification" && (
              <>
                <Alert severity="info">
                  Record the reference to reviewed evidence, not confidential
                  documents. Changing organization identity details resets
                  verification.
                </Alert>
                {field("status", "Verification status", [
                  "PENDING",
                  "VERIFIED",
                  "REJECTED",
                ])}
                {field("evidence_reference", "Verification evidence reference")}
              </>
            )}
            {action === "trial" && (
              <>
                <Alert severity="info">
                  Extension is limited to 30 days per action and 90 days into
                  the future. Existing plan and payment terms are preserved.
                </Alert>
                {field("days", "Trial extension days")}
              </>
            )}
            {action === "invite" && (
              <>
                {field("email", "Administrator email")}
                {field("role", "Organization role", roles)}
              </>
            )}
            {action === "member" && (
              <>
                {field("role", "Organization role", roles)}
                <FormControlLabel
                  label="Member active"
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
                <Alert severity="warning">
                  This changes access within this organization. Another
                  unrestricted active owner must remain.
                </Alert>
              </>
            )}
            {action === "invitation" && (
              <Typography>
                Confirm invitation {String(fields.action)}. Resending replaces
                the prior invitation token.
              </Typography>
            )}
            {action === "branding" && brandFields.map((key) => field(key))}
            {action === "brand-assets" && (
              <>
                {field("field", "Brand asset", [
                  "logo_light",
                  "logo_dark",
                  "favicon",
                  "login_background",
                ])}
                <TextField
                  label="Brand image"
                  type="file"
                  slotProps={{
                    inputLabel: { shrink: true },
                    htmlInput: { accept: "image/png,image/jpeg,image/webp" },
                  }}
                  onChange={(event) =>
                    setFile(
                      (event.target as HTMLInputElement).files?.[0] || null,
                    )
                  }
                />
                <Typography>
                  Static PNG, JPEG or WebP, up to 2 MiB and 4096 pixels per
                  dimension.
                </Typography>
              </>
            )}
            {action === "domain" && (
              <>
                {fields.action === "request" &&
                  field("domain", "Custom domain hostname")}
                <Typography>
                  Action: {String(fields.action)}. DNS ownership challenges
                  expire after 24 hours.
                </Typography>
              </>
            )}
            {action === "archive" && (
              <Alert severity="warning">
                Confirm {String(fields.action)} for {profile.name}. All
                workspace users are affected. Restoration preserves subscription
                terms and does not renew domain proof or invitations.
              </Alert>
            )}
            {action === "retention" && (
              <>
                {field("retention_days", "Retention days")}
                <FormControlLabel
                  label="Legal hold enabled"
                  control={
                    <Switch
                      checked={!!fields.legal_hold}
                      onChange={(event) =>
                        setFields((previous) => ({
                          ...previous,
                          legal_hold: event.target.checked,
                        }))
                      }
                    />
                  }
                />
              </>
            )}
            {action.startsWith("offboarding-") && (
              <Alert severity="warning">
                {action === "offboarding-request"
                  ? "An organization owner must authorize this request in the customer support center before final archival."
                  : `Confirm offboarding ${String(fields.action)}. Business records are retained.`}
              </Alert>
            )}
            <TextField
              label="Lifecycle change justification"
              value={reason}
              disabled={busy}
              onChange={(event) => setReason(event.target.value)}
              helperText="At least eight characters. This operation is audited."
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setAction("")}>
            Cancel
          </Button>
          <Button
            disabled={
              busy ||
              reason.trim().length < 8 ||
              (action === "brand-assets" && !file)
            }
            onClick={() => void save()}
          >
            Confirm lifecycle change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

export function CustomerOffboardingApprovals({
  organization = "",
  standalone = false,
}: {
  organization?: string;
  standalone?: boolean;
}) {
  const endpoint = organization
    ? `/support/offboarding?organization_id=${encodeURIComponent(organization)}`
    : "/support/offboarding";
  const [rows, setRows] = useState<Workflow[]>([]),
    [revision, setRevision] = useState(0),
    [selected, setSelected] = useState<Workflow | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(endpoint, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!standalone && (response.status === 404 || response.status === 403))
          return { results: [] };
        return read(response);
      })
      .then((data) => {
        if (!controller.signal.aborted) setRows(data.results);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [revision, endpoint, standalone]);
  async function decide(approve: boolean) {
    if (!selected) return;
    setBusy(true);
    setError("");
    try {
      await read(
        await apiFetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ workflow_id: selected.id, approve }),
        }),
      );
      setSelected(null);
      setRevision((value) => value + 1);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!standalone && !rows.length && !error) return null;
  return (
    <Stack spacing={2}>
      {standalone && (
        <Button onClick={() => window.location.reload()}>
          Reload customer approvals
        </Button>
      )}
      <Typography variant="h5">
        Organization offboarding authorization
      </Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {standalone && !rows.length && !error && (
        <Alert severity="info">
          No pending offboarding requests are available for this customer owner
          account and organization.
        </Alert>
      )}
      {rows.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Typography>
            Requested {row.created_at} · {row.status}
          </Typography>
          <Typography>
            {row.reason || "Review this request with your platform operator."}
          </Typography>
          <Button onClick={() => setSelected(row)}>
            Review offboarding request
          </Button>
        </Paper>
      ))}
      <Dialog
        open={!!selected}
        onClose={() => {
          if (!busy) setSelected(null);
        }}
      >
        <DialogTitle>Authorize organization offboarding?</DialogTitle>
        <DialogContent>
          <Alert severity="warning">
            Authorizing allows the platform operator to archive this
            organization and block workspace access. Business records remain
            subject to retention and legal holds. This does not authorize data
            deletion.
          </Alert>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setSelected(null)}>
            Close
          </Button>
          <Button disabled={busy} onClick={() => void decide(false)}>
            Reject offboarding
          </Button>
          <Button disabled={busy} onClick={() => void decide(true)}>
            Authorize archival
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
