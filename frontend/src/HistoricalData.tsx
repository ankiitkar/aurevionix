import { useState, useRef } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogTitle,
  DialogContent,
  IconButton,
  LinearProgress,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { ChartNoAxesCombined, X } from "lucide-react";
import { api } from "./api";
import { DataTable, date } from "./ui";

type Candle = [string, number, number, number, number, number];
interface Result {
  symbol: string;
  interval: string;
  instrument: number;
  elapsed: number;
  candles: Candle[];
}
const day = (back: number) =>
  new Date(Date.now() + 19800000 - back * 86400000).toISOString().slice(0, 10);
const price = (value: number) =>
  value.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
const intervals = {
  minute: "1 minute",
  "5minute": "5 minutes",
  "15minute": "15 minutes",
  "60minute": "1 hour",
  day: "Daily",
};
function Preview({ data }: { data: Result }) {
  const [page, setPage] = useState(0);
  const rows = data.candles;
  const last = rows[rows.length - 1];
  const closes = rows.map((r) => r[4]);
  const min = Math.min(...closes),
    max = Math.max(...closes);
  const line = closes
    .map((v, i) =>
      [
        (i * 900) / (rows.length - 1 || 1),
        max === min ? 65 : 122 - (114 * (v - min)) / (max - min),
      ].join(","),
    )
    .join(" ");
  const end = rows.length - page * 10;
  const visible = rows.slice(Math.max(0, end - 10), end).reverse();
  return (
    <Stack spacing={2}>
      <Stack direction="row" flexWrap="wrap" alignItems="center" gap={1}>
        <Chip label="Historical data received" color="success" size="small" />
        <Typography variant="body2">
          {data.symbol} · {rows.length.toLocaleString("en-IN")} candles ·{" "}
          {data.elapsed} ms
        </Typography>
      </Stack>
      <Box sx={{ border: 1, borderColor: "divider", borderRadius: 2, p: 2 }}>
        <Typography variant="overline">
          Latest close · {date(last[0])} IST
        </Typography>
        <Typography variant="h5" fontWeight={700}>
          {price(last[4])}
        </Typography>
        {rows.length > 1 && (
          <svg
            aria-label="Closing prices in chronological order"
            role="img"
            width="100%"
            height="130"
            viewBox="0 0 900 130"
            preserveAspectRatio="none"
          >
            {[10, 65, 120].map((y) => (
              <path
                key={y}
                d={"M0 " + y + " H900"}
                stroke="currentColor"
                opacity=".12"
              />
            ))}
            <polyline
              points={line}
              fill="none"
              stroke={last[4] >= rows[0][4] ? "#14b895" : "#ed705e"}
              strokeWidth="2"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        )}
        <Stack direction="row" justifyContent="space-between" gap={1}>
          <Typography variant="caption">{date(rows[0][0])}</Typography>
          <Typography variant="caption">{date(last[0])}</Typography>
        </Stack>
      </Box>
      <Box sx={{ overflowX: "auto", fontVariantNumeric: "tabular-nums" }}>
        <DataTable
          heads={["Time · IST", "Open", "High", "Low", "Close", "Volume"]}
          rows={visible.map(([t, o, h, l, c, v]) => [
            date(t),
            price(o),
            price(h),
            price(l),
            <strong>{price(c)}</strong>,
            v.toLocaleString("en-IN"),
          ])}
        />
      </Box>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Button disabled={!page} onClick={() => setPage(page - 1)}>
          Newer
        </Button>
        <Typography variant="caption">
          {page * 10 + 1}–{page * 10 + visible.length} of {rows.length}
        </Typography>
        <Button disabled={end <= 10} onClick={() => setPage(page + 1)}>
          Older
        </Button>
      </Stack>
      <Typography variant="caption" color="text.secondary">
        Index volume can be zero. The latest candle may still be forming during
        market hours.
      </Typography>
    </Stack>
  );
}
export function HistoricalData({ id, name }: { id: number; name: string }) {
  const sequence = useRef(0);
  const [open, show] = useState(false);
  const [form, setForm] = useState(() => ({
    symbol: "NSE:NIFTY 50",
    interval: "5minute",
    from: day(6),
    to: day(0),
  }));
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const change = (key: keyof typeof form, value: string) => {
    const next = { ...form, [key]: value };
    setForm(next);
    setResult(null);
    setError("");
    if (key === "symbol" || key === "interval") void fetchRows(next);
  };
  const close = () => {
    sequence.current++;
    setBusy(false);
    show(false);
    setResult(null);
    setError("");
  };
  async function fetchRows(query: typeof form) {
    const request = ++sequence.current;
    setBusy(true);
    setResult(null);
    setError("");
    try {
      const data = await api("broker/historical", { id, ...query });
      if (request === sequence.current) setResult(data);
    } catch (e) {
      if (request === sequence.current)
        setError(e instanceof Error ? e.message : "Could not fetch candles.");
    } finally {
      if (request === sequence.current) setBusy(false);
    }
  }
  return (
    <>
      <Button
        disabled={busy}
        startIcon={<ChartNoAxesCombined size={15} />}
        onClick={() => {
          const initial = { ...form, from: day(6), to: day(0) };
          setForm(initial);
          show(true);
          void fetchRows(initial);
        }}
      >
        Historical data
      </Button>
      <Dialog
        open={open}
        onClose={close}
        fullWidth
        maxWidth="md"
        aria-labelledby="hist-title"
      >
        <DialogTitle id="hist-title">
          Historical data
          <IconButton
            aria-label="Close"
            onClick={close}
            sx={{ float: "right" }}
          >
            <X size={19} />
          </IconButton>
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2}>
            <Typography color="text.secondary" variant="body2">
              {name} · Zerodha Kite · Read-only preview
            </Typography>
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: {
                  xs: "1fr",
                  sm: "repeat(2,1fr)",
                  md: "1.4fr 1fr 1.2fr 1.2fr",
                },
                gap: 2,
                pt: 1,
              }}
            >
              <TextField
                select
                disabled={busy}
                label="Index"
                value={form.symbol}
                onChange={(e) => change("symbol", e.target.value)}
              >
                <MenuItem value="NSE:NIFTY 50">NIFTY 50 · NSE</MenuItem>
                <MenuItem value="BSE:SENSEX">SENSEX · BSE</MenuItem>
              </TextField>
              <TextField
                select
                disabled={busy}
                label="Interval"
                value={form.interval}
                onChange={(e) => change("interval", e.target.value)}
              >
                {Object.entries(intervals).map(([value, label]) => (
                  <MenuItem key={value} value={value}>
                    {label}
                  </MenuItem>
                ))}
              </TextField>
              {(["from", "to"] as const).map((k) => (
                <TextField
                  key={k}
                  disabled={busy}
                  label={k === "from" ? "From · IST" : "To · IST"}
                  type="date"
                  value={form[k]}
                  slotProps={{
                    inputLabel: { shrink: true },
                    htmlInput: { max: day(0) },
                  }}
                  onChange={(e) => change(k, e.target.value)}
                />
              ))}
            </Box>
            <Stack
              direction="row"
              alignItems="center"
              justifyContent="space-between"
              flexWrap="wrap"
              gap={1}
            >
              <Typography variant="caption" color="text.secondary">
                Up to 31 calendar days. Candles are not saved.
              </Typography>
              <Button
                variant="contained"
                disabled={busy || !form.from || !form.to}
                onClick={() => void fetchRows(form)}
              >
                {busy ? "Fetching…" : "Refresh data"}
              </Button>
            </Stack>
            {busy && <LinearProgress />}
            {error && <Alert severity="error">{error}</Alert>}
            {result && <Preview data={result} />}
          </Stack>
        </DialogContent>
      </Dialog>
    </>
  );
}
