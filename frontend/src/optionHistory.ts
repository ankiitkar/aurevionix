import { api } from "./api";
type Contract = { side: "CE" | "PE"; strike: number; key: string };
export async function collectOptions(
  id: number,
  symbol: string,
  first: string,
  end: string,
  append: (b: Uint8Array) => Promise<void>,
  progress: (s: string) => void,
  cancelled: () => boolean,
) {
  const encoder = new TextEncoder();
  const day = 86400000;
  const date = (t: number) => new Date(t).toISOString().slice(0, 10);
  const load = async (data: object) => {
    if (cancelled()) throw Error("Cancelled");
    await new Promise((done) => setTimeout(done, 1050));
    return api("research/options", { id, symbol, ...data });
  };
  const expiries: string[] = await load({});
  const valid = expiries.filter((x) => x >= first);
  if (!valid.length || !(first < end))
    throw Error(
      "No matching archived expiries. Check dates and Upstox Plus access.",
    );
  await append(
    encoder.encode("timestamp,strike,expiry,side,premium,oi,volume\n"),
  );
  let cursor = Date.parse(first),
    total = 0;
  for (const expiry of valid) {
    if (cursor >= Date.parse(end)) break;
    const contracts: Contract[] = await load({ expiry });
    if (!contracts.length)
      throw Error("Missing archived contracts for " + expiry);
    const until = Math.min(Date.parse(expiry) + day, Date.parse(end));
    if (until - cursor > 28 * day)
      throw Error(
        "Missing or distant front expiry. Choose a shorter covered interval.",
      );
    const from = date(cursor),
      to = date(until - day);
    for (const [index, c] of contracts.entries()) {
      progress(
        expiry +
          " · " +
          c.strike +
          " " +
          c.side +
          " · " +
          (index + 1) +
          " / " +
          contracts.length +
          " contracts",
      );
      const data: [string, number, number, number][] = await load({
        expiry,
        from,
        to,
        contract: c.key,
      });
      for (let i = 0; i < data.length; i += 4000) {
        const lines = data
          .slice(i, i + 4000)
          .map(([t, premium, volume, oi]) =>
            [t, c.strike, expiry, c.side, premium, oi, volume].join(","),
          );
        await append(encoder.encode(lines.join("\n") + "\n"));
      }
      total += data.length;
    }
    cursor = until;
  }
  if (!total || cursor < Date.parse(end))
    throw Error(
      "Incomplete archived date range. Select dates ending after an available expiry, or import a licensed chain CSV.",
    );
}
