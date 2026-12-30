use std::io::{self, BufRead};

// All distances are index points. A stop raised at a close applies from the next open.
fn exit(side: f64, risk: f64, fee: f64, bars: &[f64]) -> (usize, f64, &'static str) {
    let entry = bars[0];
    let mut stop = -risk;
    for (i, b) in bars.chunks_exact(4).enumerate() {
        let open = side * (b[0] - entry);
        let low = side * (b[2] - entry);
        let high = side * (b[1] - entry);
        if low.min(high) <= stop {
            return (
                i,
                entry + side * stop.min(open),
                if stop < 0.0 { "stop" } else { "trailing" },
            );
        }
        if low.max(high) >= 3.0 * risk {
            return (i, entry + side * 3.0 * risk, "target");
        }
        let close = side * (b[3] - entry);
        if close >= risk + fee {
            stop = stop.max(close - risk);
        }
    }
    (bars.len() / 4 - 1, *bars.last().unwrap(), "horizon")
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let limit: usize = args[1].parse().unwrap();
    let loss: f64 = args[2].parse().unwrap();
    let cost: f64 = args[3].parse().unwrap();
    assert!(limit > 0 && loss > 0.0 && cost >= 0.0);
    let mut session = -1;
    let mut count = 0;
    let mut pnl = 0.0;
    let mut locked = false;
    let mut next = 0;
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let a: Vec<f64> = line
            .split_whitespace()
            .map(|v| v.parse().unwrap())
            .collect();
        assert!(a.len() == 63 && a.iter().all(|x| x.is_finite()));
        let minute = a[0] as i64;
        let day = (minute + 330) / 1440;
        assert!(minute >= next && (minute + 330) % 1440 >= 555 && (minute + 330) % 1440 <= 915);
        next = minute + 15;
        if day != session {
            session = day;
            count = 0;
            pnl = 0.0;
            locked = false;
        }
        if count >= limit || pnl <= -loss || pnl >= 5.0 || (locked && pnl <= 2.0) {
            continue;
        }
        let side = a[1];
        let entry = a[3];
        assert!(side.abs() == 1.0 && entry > 0.0 && a[2] > 0.0);
        let fee = entry * cost / 10000.0;
        let risk = a[2];
        let room = if locked { pnl - 2.0 } else { pnl + loss };
        let weight = (room * entry / 100.0 / (risk + fee)).min(1.0);
        let (i, price, reason) = exit(side, risk, fee, &a[3..]);
        let net = weight * 100.0 * (side * (price - entry) - fee) / entry;
        count += 1;
        pnl += net;
        locked |= pnl >= 2.0;
        println!(
            "{} {} {} {} {} {} {} {} {}",
            minute,
            minute + i as i64,
            side,
            entry,
            price,
            reason,
            weight,
            net,
            pnl
        );
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn adverse_first() {
        assert_eq!(exit(1., 1., 0., &[100., 104., 98., 102.]), (0, 99., "stop"));
    }
    #[test]
    fn trail_next_bar() {
        assert_eq!(
            exit(
                1.,
                1.,
                0.1,
                &[100., 102., 100., 102., 102., 102., 100., 101.]
            ),
            (1, 101., "trailing")
        );
    }
    #[test]
    fn gap_short() {
        assert_eq!(
            exit(-1., 1., 0., &[100., 100., 98., 98., 103., 104., 102., 103.]),
            (1, 103., "trailing")
        );
    }
}
