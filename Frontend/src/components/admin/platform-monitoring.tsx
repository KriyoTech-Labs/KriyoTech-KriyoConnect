"use client";
import { useEffect, useState } from "react";
import { Alert, Button, Paper, Stack, Typography } from "@mui/material";
import { apiFetch } from "@/lib/api";
type Observation = {
  status: string;
  metrics: Record<string, number | null>;
  module_requests: { module: string; requests_24h: number }[];
};
export function PlatformMonitoring() {
  const [data, setData] = useState<Observation | null>(null),
    [error, setError] = useState(""),
    [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    apiFetch("/platform/monitoring", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        const result = await response.json();
        if (!response.ok && !result.status)
          throw new Error(result.detail || "Monitoring could not be loaded.");
        if (!controller.signal.aborted) setData(result);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => controller.abort();
  }, [revision]);
  return (
    <Stack spacing={2}>
      <Typography variant="h5">Service monitoring</Typography>
      <Button onClick={() => setRevision((value) => value + 1)}>
        Refresh monitoring
      </Button>
      {error && <Alert severity="error">{error}</Alert>}
      {data && (
        <>
          <Alert severity={data.status === "OBSERVED" ? "info" : "warning"}>
            Prometheus: {data.status}. Module counts cover instrumented,
            successful authorized API requests.
          </Alert>
          {Object.entries(data.metrics || {}).map(([key, value]) => (
            <Paper key={key} sx={{ p: 2 }}>
              <Typography>
                {key.replaceAll("_", " ")}:{" "}
                {value === null
                  ? "No observations"
                  : value.toLocaleString(undefined, {
                      maximumFractionDigits: 2,
                    })}
              </Typography>
            </Paper>
          ))}
          {data.module_requests?.map((row) => (
            <Typography key={row.module}>
              {row.module.replaceAll("_", " ")}:{" "}
              {row.requests_24h.toLocaleString(undefined, {
                maximumFractionDigits: 0,
              })}{" "}
              requests in 24 hours
            </Typography>
          ))}
        </>
      )}
    </Stack>
  );
}
