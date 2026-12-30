#[no_mangle]
pub extern "C" fn stop_level(entry: f64, best: f64, side: i32, loss: f64) -> f64 {
    if !matches!(side, 1 | -1) || ![entry, best, loss].iter().all(|x| x.is_finite()) || loss <= 0.0
    {
        return f64::NAN;
    }
    let d = side as f64;
    if (best - entry) * d >= 10.0 {
        best - d * 5.0
    } else {
        entry - d * loss
    }
}

/// # Safety
/// Inputs must point to n doubles and 24 rows of n+1 doubles respectively.
/// Output must be disjoint and writable for 24 doubles.
#[no_mangle]
pub unsafe extern "C" fn forecast(n: usize, x: *const f64, w: *const f64, out: *mut f64) {
    let features = std::slice::from_raw_parts(x, n);
    for i in 0..24 {
        let row = std::slice::from_raw_parts(w.add(i * (n + 1)), n + 1);
        let z = features.iter().zip(row).fold(row[n], |v, (a, b)| v + a * b);
        *out.add(i) = 1.0 / (1.0 + (-z).exp());
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn both_sides() {
        for side in [-1, 1] {
            let d = side as f64;
            for (pts, expected) in [
                (0., -10.),
                (9., -10.),
                (10., 5.),
                (12., 7.),
                (20., 15.),
                (30., 25.),
            ] {
                assert_eq!(
                    stop_level(25000., 25000. + d * pts, side, 10.),
                    25000. + d * expected
                );
            }
        }
    }
    #[test]
    fn reject_invalid() {
        assert!(stop_level(1., 1., 0, 10.).is_nan());
    }
}
