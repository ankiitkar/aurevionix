import { useState, useEffect, useMemo } from "react";
import { Autocomplete, TextField } from "@mui/material";
import { api } from "./api";
type Instrument = { symbol: string; label: string };
export function InstrumentSearch({
  id,
  value,
  select,
  disabled = false,
}: {
  id: number;
  value: string;
  select: (s: string) => void;
  disabled?: boolean;
}) {
  const chosen = useMemo(
    () => (value ? { symbol: value, label: value } : null),
    [value],
  );
  const [rows, results] = useState<Instrument[]>([]),
    [query, search] = useState(""),
    [message, note] = useState(""),
    [loading, wait] = useState(false);
  useEffect(() => {
    let active = true;
    results([]);
    note("");
    wait(false);
    if (query.trim().length < 2) return;
    wait(true);
    const timer = setTimeout(
      () =>
        api("research/instruments", { id, query: query.trim() })
          .then((r) => {
            if (active) results(r);
          })
          .catch((e) => {
            if (active) note(e.message);
          })
          .finally(() => {
            if (active) wait(false);
          }),
      450,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id, query]);
  return (
    <Autocomplete
      disabled={disabled}
      loading={loading}
      options={rows}
      value={chosen}
      getOptionLabel={(r) => r.label}
      isOptionEqualToValue={(a, b) => a.symbol === b.symbol}
      filterOptions={(o) => o}
      noOptionsText={
        message ||
        (query.length < 2
          ? "Type at least two characters"
          : "No instruments returned")
      }
      onInputChange={(_, v, r) => {
        if (r === "input" || r === "clear") search(v);
      }}
      onChange={(_, v) => {
        if (v) select(v.symbol);
      }}
      disableClearable={!!value}
      renderInput={(params) => (
        <TextField
          {...params}
          error={!!message}
          helperText={
            message || "Search by name or symbol, then select a result"
          }
          label="Instrument"
          size="small"
        />
      )}
    />
  );
}
