use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::{HashMap, VecDeque},
    fs::{File, OpenOptions},
    io::{self, BufRead, Write},
    sync::mpsc,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use tungstenite::{connect, stream::MaybeTlsStream, Message};
// Zero-rate Black approximation using same-strike parity. Diagnostic only.
fn normal(x: f64) -> f64 {
    let t = 1. / (1. + 0.2316419 * x.abs());
    let tail = 0.3989422804014327
        * (-0.5 * x * x).exp()
        * t
        * (0.319381530
            + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
    if x < 0. {
        tail
    } else {
        1. - tail
    }
}
fn greeks(k: f64, call: f64, put: f64, years: f64, d: f64) -> Value {
    let f = k + call - put;
    if years <= 0. || f <= 0. || k <= 0. || call <= 0. || put <= 0. || call >= f {
        return Value::Null;
    }
    let root = years.sqrt();
    let ln = (f / k).ln();
    let price = |sigma: f64| {
        let v = sigma * root;
        let z = ln / v + 0.5 * v;
        f * normal(z) - k * normal(z - v)
    };
    let (mut lo, mut hi) = (0.00001, 5.);
    if price(lo) > call || price(hi) < call {
        return Value::Null;
    }
    for _ in 0..24 {
        let mid = (lo + hi) / 2.;
        if price(mid) > call {
            hi = mid
        } else {
            lo = mid
        }
    }
    let iv = (hi + lo) / 2.;
    let v = iv * root;
    let z = ln / v + 0.5 * v;
    let density = 0.3989422804014327 * (-0.5 * z * z).exp();
    json!({"iv":iv,"delta":d*normal(d*z),"gamma":density/(f*v),"vega":f*density*root/100.,"theta":-f*density*iv/(730.*root)})
}

fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
}
#[derive(Deserialize, Clone, Serialize, Default)]
struct Instrument {
    id: u32,
    name: String,
    side: i32,
    strike: f64,
    lot: u32,
    expiry: String,
    #[serde(default)]
    expiry_ms: i64,
    tick: f64,
}
#[derive(Deserialize)]
struct Config {
    #[serde(default)]
    live_scan: bool,
    url: String,
    spot: u32,
    future: u32,
    contracts: Vec<Instrument>,
    start: i64,
    end: i64,
    capital: f64,
    risk: f64,
    limit: f64,
    cap: u32,
    fees: f64,
    bps: f64,
    armed: bool,
    weights: Vec<f64>,
    version: String,
    day: String,
    symbol: String,
}
#[derive(Clone, Copy, Default, Serialize)]
struct Quote {
    at: i64,
    exchange: i64,
    price: f64,
    bid: f64,
    ask: f64,
    bq: u32,
    aq: u32,
    oi: i64,
    vol: i64,
    pressure: f64,
    delta_oi: i64,
    delta_volume: i64,
}
fn u(x: &[u8], i: usize) -> u32 {
    u32::from_be_bytes(x[i..i + 4].try_into().unwrap())
}
fn parse(buf: &[u8], at: i64) -> Option<Vec<(u32, Quote)>> {
    if buf.len() < 2 {
        return None;
    }
    let mut offset = 2;
    let mut result = vec![];
    for _ in 0..u16::from_be_bytes([buf[0], buf[1]]) {
        let n = u16::from_be_bytes(buf.get(offset..offset + 2)?.try_into().ok()?) as usize;
        offset += 2;
        let b = buf.get(offset..offset + n)?;
        offset += n;
        if !matches!(n, 32 | 184) {
            continue;
        }
        let mut q = Quote {
            at,
            price: u(b, 4) as f64 / 100.,
            exchange: u(b, if n == 32 { 28 } else { 60 }) as i64 * 1000,
            ..Default::default()
        };
        if n == 184 {
            q.oi = u(b, 48) as i64;
            q.vol = u(b, 16) as i64;
            q.bid = u(b, 68) as f64 / 100.;
            q.ask = u(b, 128) as f64 / 100.;
            q.bq = u(b, 64);
            q.aq = u(b, 124);
            let depth = |i: usize| (0usize..5).map(|j| u(b, i + j * 12) as f64).sum::<f64>();
            let (buy, sell) = (depth(64), depth(124));
            q.pressure = (buy - sell) / (buy + sell).max(1.);
        }
        if q.price > 0. && (q.exchange - at).abs() <= 3000 {
            result.push((u(b, 0), q))
        }
    }
    (offset == buf.len()).then_some(result)
}
#[derive(Serialize, Deserialize, Clone)]
struct Position {
    contract: Instrument,
    entry_ms: i64,
    entry: f64,
    quantity: u32,
    index: f64,
    best: f64,
    stop: f64,
    reason: Value,
    pending: bool,
    cost: f64,
    bps: f64,
}
#[derive(Default, Serialize, Deserialize, Clone)]
struct State {
    position: Option<Position>,
    count: u32,
    pnl: f64,
    last: i64,
    peak: f64,
    drawdown: f64,
}
struct Desk {
    cfg: Config,
    state: State,
    quotes: HashMap<u32, Quote>,
    history: VecDeque<(i64, f64)>,
    context: Value,
    journal: File,
    stream_start: i64,
}
fn fresh(q: &Quote, t: i64) -> bool {
    t >= q.at && t - q.at <= 2000 && (t - q.exchange).abs() <= 3500
}
fn valid(q: &Quote, t: i64) -> bool {
    fresh(q, t) && q.bid > 0. && q.ask >= q.bid && q.aq > 0 && q.bq > 0
}
fn prediction(x: &[f64], weights: &[f64]) -> Option<f64> {
    if weights.len() != x.len() + 1 {
        return None;
    }
    let z = x
        .iter()
        .zip(weights)
        .fold(weights[x.len()], |a, (v, w)| a + v * w);
    Some(1. / (1. + (-z).exp()))
}
fn quantity(c: &Config, i: &Instrument, q: &Quote) -> u32 {
    let unit = q.ask + i.tick;
    let risk = c.capital * c.risk / 100.;
    let budget = (risk - 2. * c.fees).max(0.) / (unit * (1. + c.bps / 10000.));
    (budget / i.lot as f64).floor() as u32 * i.lot
}
impl Desk {
    fn commit(&mut self, event: Value) {
        let row =
            json!({"event":event,"state":self.state,"symbol":self.cfg.symbol,"day":self.cfg.day});
        writeln!(self.journal, "{}", row).unwrap();
        self.journal.sync_data().unwrap();
        println!("{}", row);
    }
    fn tick(&mut self, t: i64, report: bool, flatten: bool) -> Value {
        let Some(&spot) = self.quotes.get(&self.cfg.spot).filter(|q| fresh(q, t)) else {
            return json!("Waiting for fresh index");
        };
        let s = spot.price;
        if let Some(mut p) = self.state.position.clone() {
            let d = p.contract.side as f64;
            let gain = (s - p.index) * d;
            if !p.pending && gain > p.best {
                p.best = gain;
                p.stop = avx_points::stop_level(p.index, s, p.contract.side, 10.);
                self.state.position = Some(p.clone());
                self.commit(json!({"kind":"trail","at":t}));
            }
            if !p.pending && (s - p.stop) * d <= 0. {
                p.pending = true;
                self.state.position = Some(p.clone());
                self.commit(json!({"kind":"stop triggered","at":t}));
            }
            let Some(q) = self
                .quotes
                .get(&p.contract.id)
                .filter(|q| valid(q, t) && q.bq >= p.quantity)
            else {
                return json!("Open · waiting for executable bid");
            };
            let price = (q.bid - p.contract.tick).max(0.);
            let gross = (price - p.entry) * p.quantity as f64;
            let charges = 2. * p.cost + (price + p.entry) * p.quantity as f64 * p.bps / 10000.;
            let net = gross - charges;
            let why = if flatten {
                "manual"
            } else if t >= self.cfg.end - 600000 {
                "session"
            } else if p.pending {
                if p.best >= 10. {
                    "trail"
                } else {
                    "stop"
                }
            } else if net + self.state.pnl <= -self.cfg.capital * self.cfg.limit / 100. {
                "daily limit"
            } else if t - p.entry_ms >= 600000 && p.best < 10. {
                "timeout"
            } else {
                return if report {
                    json!({"open":p,"bid":q.bid,"net":net})
                } else {
                    Value::Null
                };
            };
            self.state.position = None;
            self.state.last = t;
            self.state.pnl += net;
            self.state.peak = self.state.peak.max(self.state.pnl);
            self.state.drawdown = self.state.drawdown.max(self.state.peak - self.state.pnl);
            self.commit(json!({"kind":"exit","position":p,"exit_ms":t,"price":price,"index":s,"gross":gross,"net":net,"charges":charges,"why":why}));
            return json!(why);
        }
        self.scan(t, report, s, false)
    }

    fn scan(&mut self, t: i64, report: bool, s: f64, live: bool) -> Value {
        if self.history.back().is_none_or(|v| t - v.0 >= 100) {
            self.history.push_back((t, s))
        }
        while self.history.front().is_some_and(|v| t - v.0 > 30000) {
            self.history.pop_front();
        }
        let Some(&(_, base)) = self.history.front().filter(|v| t - v.0 >= 20000) else {
            return json!("Building 20–30 second context");
        };

        let Some(fut) = self.quotes.get(&self.cfg.future).filter(|q| valid(q, t)) else {
            return json!("Waiting for futures depth");
        };
        let ctx = &self.context;
        if !(0..=100000).contains(&(t - ctx["at"].as_i64().unwrap_or(0))) {
            return json!("Waiting for completed candles");
        }
        let mut walls = [(0i64, 0.); 2];
        let mut flow = [0.; 2];
        let mut size = [0.; 2];
        let mut counts = [0; 2];
        let mut picks: [Option<(f64, Instrument, Quote)>; 2] = [None, None];
        for i in &self.cfg.contracts {
            let Some(&q) = self
                .quotes
                .get(&i.id)
                .filter(|q| valid(q, t) && q.oi > 0 && q.vol > 0)
            else {
                continue;
            };
            if (i.strike - s).abs() > s * 0.012 {
                continue;
            }
            let k = (i.side < 0) as usize;
            counts[k] += 1;
            if (i.strike - s) * i.side as f64 >= 0. && q.oi > walls[k].0 {
                walls[k] = (q.oi, i.strike)
            }
            let w = (q.delta_volume.max(0) as f64 + 1.).sqrt();
            flow[k] += w
                * (q.pressure
                    + 0.25
                        * ((q.price - q.bid) / (q.ask - q.bid).max(i.tick) * 2. - 1.)
                            .clamp(-1., 1.));
            size[k] += w;
            let spread = (q.ask - q.bid) / q.ask;
            if spread > 0.012
                || q.bq < i.lot
                || q.aq < i.lot
                || q.delta_volume <= 0
                || (!live && quantity(&self.cfg, i, &q) == 0)
            {
                continue;
            }
            let score = spread * 100. + (i.strike - s).abs() / s * 200.
                - 0.12 * q.pressure
                - 0.01 * (q.vol as f64).ln();
            if picks[k].as_ref().is_none_or(|v| score < v.0) {
                picks[k] = Some((score, i.clone(), q))
            }
        }
        if counts.iter().any(|n| *n < 3) || walls.iter().any(|w| w.0 == 0) {
            return json!("Waiting for both sides of chain");
        }
        let imbalance = flow[0] / size[0] - flow[1] / size[1];
        let mut reports = vec![];
        for (_, i, q) in picks.into_iter().flatten() {
            let d = i.side as f64;
            let room = (walls[(i.side < 0) as usize].1 - s) * d;
            let value = |key: &str| ctx[key].as_f64().unwrap_or(0.);
            let x = [
                (s - base) * d / 10.,
                imbalance * d,
                fut.pressure * d,
                q.pressure,
                (q.ask - q.bid) / q.ask * 100.,
                (q.delta_oi as f64 / q.oi as f64).clamp(-1., 1.),
                room.min(100.) / 100.,
                value("trend") * d,
                value("votes") * d,
                value("candles") * d,
                value("vol") / 10.,
                value("momentum") * d,
                value("prior") * d,
            ];
            let prob = prediction(&x, &self.cfg.weights);
            let setup = x[0] >= 0.3
                && x[1] > 0.1
                && x[2] > 0.
                && x[3] > 0.
                && room >= 10.
                && x[7] >= 0.
                && x[8] + x[9] > 0.
                && x[11] > 0.
                && x[12] >= -0.1;
            let available = (self.cfg.capital + self.state.pnl).min(self.cfg.capital);
            let lots = ((available - 2. * self.cfg.fees).max(0.)
                / ((q.ask + i.tick) * (1. + self.cfg.bps / 10000.) * i.lot as f64))
                .floor() as u32;
            let qty = quantity(&self.cfg, &i, &q).min(lots.min(q.aq.min(q.bq) / i.lot) * i.lot);
            let can = !live
                && setup
                && qty > 0
                && self.cfg.armed
                && t >= self.cfg.start + 300000
                && t < self.cfg.end - 1200000
                && t - self.state.last > 300000
                && self.state.count < self.cfg.cap
                && self.state.pnl > -self.cfg.capital * self.cfg.limit / 100.
                && prob.is_none_or(|p| p >= 0.7);
            if live && (!setup || prob.is_some_and(|v| !v.is_finite() || v < 0.70)) {
                continue;
            }
            if !report && !can {
                continue;
            }
            let sensitivities = self
                .cfg
                .contracts
                .iter()
                .find(|other| other.strike == i.strike && other.side == -i.side)
                .and_then(|other| self.quotes.get(&other.id))
                .filter(|oq| valid(oq, t))
                .map(|oq| {
                    let (call, put) = if i.side == 1 { (q, *oq) } else { (*oq, q) };
                    greeks(
                        i.strike,
                        (call.bid + call.ask) / 2.,
                        (put.bid + put.ask) / 2.,
                        (i.expiry_ms - t) as f64 / 31536000000.,
                        d,
                    )
                });
            let row = json!({"greeks":sensitivities,"at":t,"index":s,"contract":i,"quote":q,"quantity":qty,"x":x,"setup":setup,"model":self.cfg.version,"prob":prob,"support":walls[1].1,"resistance":walls[0].1,"feed_since":self.stream_start});
            if can {
                let p = Position {
                    entry_ms: t,
                    entry: q.ask + i.tick,
                    contract: i,
                    index: s,
                    quantity: qty,
                    best: 0.,
                    stop: s - d * 10.,
                    pending: false,
                    reason: json!({"snapshot":row,"context":ctx}),
                    cost: self.cfg.fees,
                    bps: self.cfg.bps,
                };
                self.state.position = Some(p);
                self.state.count += 1;
                self.commit(json!({"kind":"entry","at":t}));
                return json!("Paper entry");
            }
            reports.push(row)
        }
        json!(reports)
    }
}
fn main() {
    let mut lines = io::stdin().lock().lines();
    let cfg: Config = serde_json::from_str(&lines.next().unwrap().unwrap()).unwrap();
    drop(lines);
    let state = std::fs::read_to_string("ledger.jsonl")
        .unwrap_or_default()
        .lines()
        .last()
        .map(|line| {
            let row: Value = serde_json::from_str(line).unwrap();
            assert_eq!(row["symbol"], cfg.symbol);
            serde_json::from_value(row["state"].clone()).unwrap()
        })
        .unwrap_or_default();
    let journal = OpenOptions::new()
        .create(true)
        .append(true)
        .open("ledger.jsonl")
        .unwrap();
    let mut desk = Desk {
        cfg,
        state,
        journal,
        quotes: HashMap::new(),
        history: VecDeque::new(),
        context: Value::Null,
        stream_start: now(),
    };
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            if let Ok(v) = serde_json::from_str::<Value>(&line) {
                if tx.send(v).is_err() {
                    return;
                }
            }
        }
        std::process::exit(0);
    });
    let (send, recv) = mpsc::sync_channel::<(i64, Vec<u8>)>(2048);
    let writer = thread::spawn(move || {
        let mut f = OpenOptions::new()
            .create(true)
            .append(true)
            .open("wire.bin")
            .unwrap();
        for (ts, b) in recv {
            f.write_all(&ts.to_le_bytes()).unwrap();
            f.write_all(&(b.len() as u32).to_le_bytes()).unwrap();
            f.write_all(&b).unwrap();
        }
        f.sync_data().unwrap()
    });
    let mut ids = vec![desk.cfg.spot, desk.cfg.future];
    ids.extend(desk.cfg.contracts.iter().map(|x| x.id));
    let mut watch_id = 0u32;
    let mut live_history = VecDeque::new();
    let mut flatten = false;
    let mut stop = false;
    'outer: while now() < desk.cfg.end {
        let connection = connect(desk.cfg.url.as_str());
        if let Err(error) = &connection {
            let reason = match error {
                tungstenite::Error::Http(r) => format!("HTTP {}", r.status()),
                tungstenite::Error::Io(e) => format!("Network {:?}", e.kind()),
                tungstenite::Error::Tls(_) => "TLS".to_owned(),
                _ => "Handshake or protocol error".to_owned(),
            };
            eprintln!("Kite WebSocket connection failed: {}", reason);
            println!(
                "{}",
                json!({"status":format!("Kite connection failed: {}",reason)})
            );
            thread::sleep(Duration::from_secs(4));
            for msg in rx.try_iter() {
                if let Some(id) = msg["watch"].as_u64() {
                    watch_id = id as u32;
                }
                if msg["paper_off"] == true {
                    desk.cfg.armed = false;
                }
                if msg["stop"] == true {
                    stop = true;
                    desk.cfg.armed = false;
                }
                if msg["flatten"] == true {
                    flatten = true;
                    desk.cfg.armed = false;
                }
                if msg["at"].is_number() {
                    desk.context = msg;
                }
            }
            if stop && desk.state.position.is_none() {
                break;
            }
            continue;
        };
        let Ok((mut ws, _)) = connection else {
            continue;
        };
        if let MaybeTlsStream::NativeTls(tls) = ws.get_mut() {
            let tcp = tls.get_mut();
            tcp.set_read_timeout(Some(Duration::from_millis(500)))
                .unwrap();
            tcp.set_nodelay(true).unwrap();
        }
        for msg in [
            json!({"a":"subscribe","v":ids}),
            json!({"a":"mode","v":["full",ids]}),
        ] {
            if ws.send(Message::Text(msg.to_string().into())).is_err() {
                continue 'outer;
            }
        }
        desk.quotes.clear();
        desk.history.clear();
        live_history.clear();
        desk.stream_start = now();
        let mut anchors = HashMap::new();
        let mut last = 0;
        let mut alive = now();
        let mut samples = vec![];
        loop {
            for msg in rx.try_iter() {
                if let Some(id) = msg["watch"].as_u64() {
                    watch_id = id as u32;
                }
                if msg["paper_off"] == true {
                    desk.cfg.armed = false;
                }
                if msg["stop"] == true {
                    stop = true;
                    desk.cfg.armed = false;
                }
                if msg["flatten"] == true {
                    flatten = true;
                    desk.cfg.armed = false
                }
                if msg["at"].is_number() {
                    desk.context = msg
                }
            }
            if now() >= desk.cfg.end || stop && desk.state.position.is_none() {
                break 'outer;
            }
            if now() - alive > 10000 {
                break;
            }
            let packet = match ws.read() {
                Ok(v) => {
                    alive = now();
                    v
                }
                Err(tungstenite::Error::Io(e))
                    if matches!(
                        e.kind(),
                        io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                    ) =>
                {
                    continue
                }
                Err(_) => break,
            };
            let Message::Binary(b) = packet else {
                if packet.is_close() {
                    break;
                }
                continue;
            };
            if b.len() < 2 {
                continue;
            }
            let t = now();
            let start = Instant::now();
            if send.try_send((t, b.to_vec())).is_err() {
                println!("{}", json!({"status":"Recorder unavailable. Halted."}));
                break 'outer;
            }
            let Some(rows) = parse(&b, t) else { continue };
            for (id, mut q) in rows {
                let anchor = anchors.entry(id).or_insert(q);
                q.delta_volume = q.vol - anchor.vol;
                q.delta_oi = q.oi - anchor.oi;
                if t - anchor.at >= 15000 {
                    *anchor = q
                }
                desk.quotes.insert(id, q);
            }
            let report = t - last >= 1000;
            if desk.cfg.live_scan {
                if let Some(spot) = desk
                    .quotes
                    .get(&desk.cfg.spot)
                    .copied()
                    .filter(|q| fresh(q, t))
                {
                    let candidates = if watch_id == 0 {
                        std::mem::swap(&mut desk.history, &mut live_history);
                        let result = desk.scan(t, true, spot.price, true);
                        std::mem::swap(&mut desk.history, &mut live_history);
                        result
                    } else {
                        Value::Null
                    };
                    let quote = desk.quotes.get(&watch_id).filter(|q| valid(q, t));
                    println!(
                        "{}",
                        json!({"live_tick":t,"spot":spot,"candidates":candidates,
                                        "watch":watch_id,"quote":quote})
                    );
                }
            }
            let result = desk.tick(t, report, flatten);
            samples.push(start.elapsed().as_micros() as u64);
            if report {
                samples.sort_unstable();
                println!(
                    "{}",
                    json!({"status":"Streaming","armed":desk.cfg.armed,"at":t,"us":samples[samples.len()*99/100],"feed_age_ms":desk.quotes.get(&desk.cfg.spot).map(|q|t-q.exchange),"decision":result,"state":desk.state,"context":desk.context})
                );
                samples.clear();
                last = t;
            }
        }
        println!("{}", json!({"status":"Reconnecting"}));
        thread::sleep(Duration::from_secs(2));
    }
    drop(send);
    writer.join().unwrap();
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn packets() {
        let mut b = vec![0; 188];
        b[1] = 1;
        b[3] = 184;
        for (i, v) in [
            (0, 123u32),
            (4, 1090),
            (60, 50),
            (64, 100),
            (68, 1080),
            (124, 50),
            (128, 1100),
        ] {
            b[4 + i..8 + i].copy_from_slice(&v.to_be_bytes())
        }
        let (id, q) = parse(&b, 50000).unwrap()[0];
        assert_eq!(id, 123);
        assert_eq!(q.bid, 10.8);
        assert_eq!(q.ask, 11.);
        assert!(q.pressure > 0.);
        assert!(parse(&b[0..187], 50000).is_none());
        assert!(parse(&b, 60000).unwrap().is_empty())
    }
    #[test]
    fn parity() {
        let ce = greeks(100., 7.965567, 7.965567, 1., 1.);
        let pe = greeks(100., 7.965567, 7.965567, 1., -1.);
        assert!((ce["iv"].as_f64().unwrap() - 0.2).abs() < 0.0001);
        assert!((ce["delta"].as_f64().unwrap() - pe["delta"].as_f64().unwrap() - 1.).abs() < 1e-6);
        assert!(greeks(100., 2., 1., 0., 1.).is_null());
    }
    #[test]
    fn probability() {
        assert_eq!(prediction(&[1.], &[1., -1.]), Some(0.5));
        assert!(prediction(&[], &[]).is_none())
    }
}
