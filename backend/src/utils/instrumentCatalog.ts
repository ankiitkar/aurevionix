export type Asset = { symbol: string; label: string };
export const normalize = (s: string) =>
  s.toUpperCase().replace(/[^A-Z0-9]/g, "");
export function parseMaster(csv: string) {
  const rows: Asset[] = [];
  for (const line of csv.split(/\r?\n/).slice(1)) {
    const fields = line
      .split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)
      .map((v) => v.replace(/^"|"$/g, ""));
    const [, , ticker, name, , expiry, , , , type, , exchange] = fields;
    if (
      !ticker ||
      !["NSE", "BSE", "NFO", "BFO", "CDS", "MCX"].includes(exchange)
    )
      continue;
    const symbol = exchange + ":" + ticker;
    rows.push({
      symbol,
      label: [symbol, name, type, expiry].filter(Boolean).join(" · "),
    });
  }
  return rows;
}
export const upKey = (s: string) =>
  s === "NSE:NIFTY 50"
    ? "NSE_INDEX|Nifty 50"
    : s === "BSE:SENSEX"
      ? "BSE_INDEX|SENSEX"
      : s;
