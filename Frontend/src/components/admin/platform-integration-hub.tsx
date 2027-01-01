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
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import { apiFetch } from "@/lib/api";
import { usePlatformIdentity } from "./platform-context";
import { PlatformIntegrationRecovery } from "./platform-integration-recovery";
type Provider = {
  provider: string;
  name: string;
  revision: number;
  available: boolean;
  requests_per_minute: number;
  effective: { available: boolean; requests_per_minute: number };
  configuration_present: boolean;
  secret_fields: string[];
  connection_count: number | null;
  limited_calls_24h: number | null;
};
type Connection = {
  id: string;
  tenant_id: string;
  provider: string;
  name: string;
  organization: string;
  enabled: boolean;
  updated_at: string;
  has_error: boolean;
  credentials_configured: boolean;
};
type Run = {
  id: string;
  tenant_id: string;
  organization: string;
  provider: string;
  status: string;
  resource: string;
  records: number;
  has_error: boolean;
  created_at: string;
};
type Delivery = {
  id: string;
  webhook: string;
  event_type: string;
  status: string;
  attempts: number;
  http_status: number | null;
  next_retry_at: string | null;
};
async function read(response: Response) {
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.detail || data.error || JSON.stringify(data));
  return data;
}
export function PlatformIntegrationHub({
  organization = "",
}: {
  organization?: string;
}) {
  const identity = usePlatformIdentity(),
    canRead = !!identity?.capabilities.includes("integrations.read"),
    canManage = !!identity?.capabilities.includes("integrations.manage");
  const [providers, setProviders] = useState<Provider[]>([]),
    [otherSources, setOtherSources] = useState<
      { provider: string; name: string; configuration_present: boolean }[]
    >([]),
    [connections, setConnections] = useState<Connection[]>([]),
    [runs, setRuns] = useState<Run[]>([]),
    [deliveries, setDeliveries] = useState<Delivery[]>([]);
  const [page, setPage] = useState(1),
    [count, setCount] = useState(0),
    [runPage, setRunPage] = useState(1),
    [runCount, setRunCount] = useState(0),
    [deliveryPage, setDeliveryPage] = useState(1),
    [deliveryCount, setDeliveryCount] = useState(0),
    [revision, setRevision] = useState(0),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [policy, setPolicy] = useState<Provider | null>(null),
    [connection, setConnection] = useState<Connection | null>(null),
    [available, setAvailable] = useState(true),
    [rate, setRate] = useState(0),
    [reason, setReason] = useState(""),
    [secrets, setSecrets] = useState<Record<string, string>>({}),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    const controller = new AbortController();
    setError("");
    const scope = organization
      ? `&tenant_id=${encodeURIComponent(organization)}`
      : "";
    const requests = [
      `/platform/integration-providers?${scope.slice(1)}`,
      `/platform/integrations?page=${page}${scope}`,
      `/platform/integration-sync-runs?page=${runPage}${scope}`,
      ...(!organization
        ? [`/platform/integration-webhook-deliveries?page=${deliveryPage}`]
        : []),
    ];
    Promise.all(
      requests.map((path) =>
        apiFetch(path, { signal: controller.signal, cache: "no-store" }).then(
          read,
        ),
      ),
    )
      .then(([registry, connectionData, syncs, webhooks]) => {
        if (controller.signal.aborted) return;
        setProviders(registry.results);
        setOtherSources(registry.other_sources || []);
        setConnections(connectionData.results);
        setCount(connectionData.count);
        setRuns(syncs.results);
        setRunCount(syncs.count);
        setDeliveries(webhooks?.results || []);
        setDeliveryCount(webhooks?.count || 0);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [canRead, organization, page, runPage, deliveryPage, revision]);
  function close() {
    setPolicy(null);
    setConnection(null);
    setSecrets({});
    setReason("");
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      if (policy)
        await read(
          await apiFetch("/platform/integration-providers", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              provider: policy.provider,
              tenant_id: organization || null,
              available,
              requests_per_minute: rate,
              revision: policy.revision,
              confirm: true,
              reason,
            }),
          }),
        );
      else if (connection) {
        await read(
          await apiFetch(
            `/platform/organizations/${connection.tenant_id}/integrations/${connection.id}/rotate`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                expected_updated_at: connection.updated_at,
                credentials: secrets,
                confirm: true,
                reason,
              }),
            },
          ),
        );
        setNotice(
          "Credentials replaced in encrypted storage. The connector is disabled until the organization successfully tests the new credentials.",
        );
      }
      close();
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
        Integration reading permission is required.
      </Alert>
    );
  const credentialFields = connection
    ? providers.find((row) => row.provider === `erp.${connection.provider}`)
        ?.secret_fields || []
    : [];
  return (
    <Stack spacing={3}>
      <Typography variant="h4">Integration management</Typography>
      <Alert severity="info">
        {organization
          ? "Organization policies can restrict global availability but cannot override a global denial."
          : "Global policies apply to all organizations."}{" "}
        Configured prerequisites do not prove a healthy connection. Limits apply
        before ERP and NVIDIA requests; zero means unlimited. Other provider
        settings remain with their existing services.
      </Alert>
      <Button onClick={() => setRevision((value) => value + 1)}>
        Refresh integration health
      </Button>
      {error && !policy && !connection && (
        <Alert severity="error">{error}</Alert>
      )}
      {notice && <Alert severity="info">{notice}</Alert>}
      {providers.map((provider) => (
        <Paper key={provider.provider} sx={{ p: 3 }}>
          <Typography variant="h6">{provider.name}</Typography>
          <Typography>
            Effective availability:{" "}
            {provider.effective.available ? "Available" : "Disabled"} · Rate
            limit: {provider.effective.requests_per_minute || "Unlimited"}{" "}
            requests per minute
          </Typography>
          <Typography>
            Prerequisite configured:{" "}
            {provider.configuration_present ? "Yes" : "No"} · Connections:{" "}
            {provider.connection_count ?? "Not applicable"}
          </Typography>
          <Typography>
            Rate-limited request samples in 24 hours:{" "}
            {provider.limited_calls_24h ?? "No samples"}. Unlimited calls are
            not counted here.
          </Typography>
          {canManage && (
            <Button
              onClick={() => {
                close();
                setPolicy(provider);
                setAvailable(provider.available);
                setRate(provider.requests_per_minute);
                setError("");
              }}
            >
              Edit provider policy
            </Button>
          )}
        </Paper>
      ))}
      {!organization &&
        otherSources.map((source) => (
          <Paper key={source.provider} sx={{ p: 2 }}>
            <Typography>
              {source.name}:{" "}
              {source.configuration_present
                ? "Configuration present"
                : "Not configured"}
              . Runtime controls remain in the existing provider service.
            </Typography>
          </Paper>
        ))}
      <Typography variant="h5">ERP connections</Typography>
      {connections.map((row) => (
        <Paper key={row.id} sx={{ p: 2 }}>
          <Typography variant="h6">
            {row.name} · {row.organization}
          </Typography>
          <Typography>
            {row.provider} · {row.enabled ? "Enabled" : "Disabled"} ·
            Credentials {row.credentials_configured ? "configured" : "missing"}{" "}
            · Error recorded: {row.has_error ? "Yes" : "No"}
          </Typography>
          {canManage &&
            providers.some(
              (provider) =>
                provider.provider === `erp.${row.provider}` &&
                provider.secret_fields.length,
            ) && (
              <Button
                onClick={() => {
                  close();
                  setConnection(row);
                  setError("");
                }}
              >
                Rotate encrypted credentials
              </Button>
            )}
        </Paper>
      ))}
      {!connections.length && (
        <Typography>No ERP connections in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={page === 1}
          onClick={() => setPage((value) => value - 1)}
        >
          Previous connections
        </Button>
        <Button
          disabled={page * 25 >= count}
          onClick={() => setPage((value) => value + 1)}
        >
          Next connections
        </Button>
      </Stack>
      <PlatformIntegrationRecovery
        organization={organization}
        runs={runs}
        onChanged={() => setRevision((value) => value + 1)}
      />
      <Typography variant="h5">Synchronization history</Typography>
      {runs.map((run) => (
        <Paper key={run.id} sx={{ p: 2 }}>
          <Typography>
            {run.organization} · {run.provider} · {run.resource}: {run.status}
          </Typography>
          <Typography>
            {run.records} records · {run.created_at} · Error recorded:{" "}
            {run.has_error ? "Yes" : "No"}
          </Typography>
        </Paper>
      ))}
      {!runs.length && (
        <Typography>No synchronization runs in this scope.</Typography>
      )}
      <Stack direction="row">
        <Button
          disabled={runPage === 1}
          onClick={() => setRunPage((value) => value - 1)}
        >
          Previous sync runs
        </Button>
        <Button
          disabled={runPage * 25 >= runCount}
          onClick={() => setRunPage((value) => value + 1)}
        >
          Next sync runs
        </Button>
      </Stack>
      {!organization && (
        <>
          <Typography variant="h5">Platform webhook delivery health</Typography>
          <Typography>
            Payloads, response bodies, URLs, headers and signing secrets are
            excluded.
          </Typography>
          {deliveries.map((row) => (
            <Paper key={row.id} sx={{ p: 2 }}>
              <Typography>
                {row.webhook} · {row.event_type}: {row.status}
              </Typography>
              <Typography>
                Attempts: {row.attempts} · HTTP status:{" "}
                {row.http_status ?? "No response"} · Next retry:{" "}
                {row.next_retry_at || "None"}
              </Typography>
            </Paper>
          ))}
          <Stack direction="row">
            <Button
              disabled={deliveryPage === 1}
              onClick={() => setDeliveryPage((value) => value - 1)}
            >
              Previous webhook deliveries
            </Button>
            <Button
              disabled={deliveryPage * 25 >= deliveryCount}
              onClick={() => setDeliveryPage((value) => value + 1)}
            >
              Next webhook deliveries
            </Button>
          </Stack>
        </>
      )}
      <Dialog
        open={!!policy || !!connection}
        onClose={() => {
          if (!busy) close();
        }}
        fullWidth
      >
        <DialogTitle>
          {policy
            ? "Review integration provider policy"
            : "Replace encrypted connector credentials"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            {policy ? (
              <>
                <Typography>
                  {policy.name} ·{" "}
                  {organization ? "Organization scope" : "All organizations"}
                </Typography>
                <FormControlLabel
                  label="Provider available"
                  control={
                    <Switch
                      checked={available}
                      onChange={(event) => setAvailable(event.target.checked)}
                    />
                  }
                />
                <TextField
                  label="Requests per minute (0 means unlimited)"
                  type="number"
                  value={rate}
                  slotProps={{ htmlInput: { min: 0, max: 100000 } }}
                  onChange={(event) => setRate(Number(event.target.value))}
                />
                <Alert severity="warning">
                  This policy is enforced before external requests. A tenant
                  cannot widen a global denial or rate limit.
                </Alert>
              </>
            ) : (
              <>
                <Typography>
                  {connection?.organization} · {connection?.name}
                </Typography>
                <Alert severity="warning">
                  Supply all new credentials. Existing values are never
                  returned. Rotation disables the connector and invalidates
                  in-flight import results; the organization must test the new
                  credentials before re-enabling it.
                </Alert>
                {credentialFields.map((key) => (
                  <TextField
                    key={key}
                    label={`New ${key.replaceAll("_", " ")}`}
                    type="password"
                    autoComplete="new-password"
                    value={secrets[key] || ""}
                    onChange={(event) =>
                      setSecrets((previous) => ({
                        ...previous,
                        [key]: event.target.value,
                      }))
                    }
                  />
                ))}
              </>
            )}
            <TextField
              label="Integration change justification"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={close}>
            Cancel
          </Button>
          <Button
            disabled={
              busy ||
              reason.trim().length < 8 ||
              (!!connection && credentialFields.some((key) => !secrets[key]))
            }
            onClick={() => void save()}
          >
            Confirm integration change
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
