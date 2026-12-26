"use client";

import { useEffect, useState } from "react";
import { Autocomplete, TextField } from "@mui/material";
import { companiesApi, type Company } from "@/lib/crm-api";

export type CompanyOption = Pick<Company, "id" | "name">;

export function CompanyPicker({ id, value, onChange, required, placeholder }: {
  id: string;
  value: CompanyOption | null;
  onChange: (company: CompanyOption | null) => void;
  required?: boolean;
  placeholder?: string;
}) {
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<CompanyOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const search = query.trim();

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(false);
    setMatches([]);
    const timer = window.setTimeout(() => {
      companiesApi.list({ search, page_size: 20 }).then(
        ({ results }) => { if (active) setMatches(results); },
        () => { if (active) setError(true); },
      ).finally(() => { if (active) setLoading(false); });
    }, search ? 220 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search]);

  return (
    <Autocomplete id={id} size="small" options={matches} value={value} onChange={(_, next) => onChange(next)}
      loading={loading} filterOptions={(options) => options}
      isOptionEqualToValue={(option, selected) => option.id === selected.id} getOptionLabel={(option) => option.name}
      onInputChange={(_, next, reason) => { if (reason === "input" || reason === "clear") setQuery(next); }}
      noOptionsText={error ? "Could not load companies" : "No matching companies"}
      renderInput={(params) => <TextField {...params} required={required} placeholder={placeholder || "Search companies"} />} />
  );
}
