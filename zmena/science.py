"""Published training-science models, as pure functions.

References
  Banister (1991)          TRIMP, impulse-response fitness/fatigue model
  Edwards (1993)           zone-weighted TRIMP
  Coggan / TrainingPeaks   TSS, CTL (42 d) / ATL (7 d) / TSB, NGP, IF
  Friel                    LTHR heart-rate zones, aerobic decoupling (Pa:HR)
  Daniels & Gilbert (1979) VDOT oxygen-cost and time-to-exhaustion curves; Daniels' training paces
  Riegel (1981)            race-time scaling T2 = T1 * (D2/D1)^1.06
  Minetti et al. (2002)    energy cost of running on gradients -> grade-adjusted pace
  Monod & Scherrer / Hill  critical speed & D' (distance-time linear model)
  Williams et al. (2017)   EWMA acute:chronic workload ratio
  Foster (1998)            training monotony and strain
  Uth et al. (2004)        VO2max ~ 15.3 * HRmax / HRrest
  Epley (1985), Brzycki (1993)  estimated one-rep max
  Plews et al. (2013)      ln(rMSSD) rolling average vs smallest worthwhile change
"""

import math
from bisect import bisect_right

# ---------------------------------------------------------------- heart rate load


def hr_reserve_fraction(hr, hr_rest, hr_max):
    return min(max((hr - hr_rest) / (hr_max - hr_rest), 0.0), 1.0)


def banister_trimp(hr, dt, hr_rest, hr_max, male=True):
    """sum(minutes * HRr * a * e^(b * HRr)); a,b = 0.64,1.92 (men) or 0.86,1.67 (women)."""
    a, b = (0.64, 1.92) if male else (0.86, 1.67)
    total = 0.0
    for h, d in zip(hr, dt):
        if h and d:
            x = hr_reserve_fraction(h, hr_rest, hr_max)
            total += (d / 60) * x * a * math.exp(b * x)
    return total


def trimp_per_hour_at(hr, hr_rest, hr_max, male=True):
    return banister_trimp([hr], [3600], hr_rest, hr_max, male)


def edwards_trimp(hr, dt, hr_max):
    """Minutes in 50-60/60-70/70-80/80-90/90-100 % HRmax weighted 1..5."""
    total = 0.0
    for h, d in zip(hr, dt):
        if h and d:
            pct = h / hr_max
            if pct >= 0.5:
                total += (d / 60) * min(int((pct - 0.5) * 10) + 1, 5)
    return total


def friel_run_zones(lthr):
    """Upper bounds (bpm) of Z1..Z4; Z5 is everything at/above LTHR.
    Z1 <85%  Z2 85-89%  Z3 90-94%  Z4 95-99%  Z5 >=100% of LTHR."""
    return [0.85 * lthr, 0.90 * lthr, 0.95 * lthr, 1.00 * lthr]


def time_in_zones(hr, dt, upper_bounds):
    secs = [0.0] * (len(upper_bounds) + 1)
    for h, d in zip(hr, dt):
        if h and d:
            secs[bisect_right(upper_bounds, h)] += d
    return secs


def karvonen_zones(hr_rest, hr_max, pcts=(0.5, 0.6, 0.7, 0.8, 0.9, 1.0)):
    return [round(hr_rest + p * (hr_max - hr_rest)) for p in pcts]


# ---------------------------------------------------------------- performance management


def ewma(values, tau_days):
    """Coggan-style exponentially weighted load: x_t = x_{t-1} + (load_t - x_{t-1}) / tau."""
    out, x = [], 0.0
    k = 1 - math.exp(-1 / tau_days)
    for v in values:
        x += (v - x) * k
        out.append(x)
    return out


def ewma_lambda(values, n):
    """Williams et al. EWMA with lambda = 2/(N+1), used for the ACWR."""
    lam = 2 / (n + 1)
    out, x = [], None
    for v in values:
        x = v if x is None else lam * v + (1 - lam) * x
        out.append(x)
    return out


def monotony_strain(last7):
    mean = sum(last7) / len(last7)
    sd = (sum((v - mean) ** 2 for v in last7) / len(last7)) ** 0.5
    monotony = mean / sd if sd > 0 else None
    return monotony, (sum(last7) * monotony if monotony else None)


# ---------------------------------------------------------------- running


def minetti_cost(grade):
    """Energy cost of running (J/kg/m) at a gradient (fraction), valid roughly -0.45..0.45."""
    i = max(min(grade, 0.45), -0.45)
    return 155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + 3.6


def grade_adjust(speed, grade):
    """Flat-ground equivalent speed for the same metabolic cost."""
    return speed * minetti_cost(grade) / 3.6


def normalized_speed(speeds, window=30):
    """30-sample rolling mean, raised to 4th power, averaged, 4th root (as in NGP / NP)."""
    if len(speeds) < window:
        return sum(speeds) / len(speeds) if speeds else None
    s = sum(speeds[:window])
    acc, n = (s / window) ** 4, 1
    for i in range(window, len(speeds)):
        s += speeds[i] - speeds[i - window]
        acc += (s / window) ** 4
        n += 1
    return (acc / n) ** 0.25


def best_effort(dist, times, target):
    """Fastest time to cover `target` metres anywhere in the stream (two pointers, interpolated)."""
    best, best_start = None, None
    j = 0
    n = len(dist)
    for i in range(n):
        while j < n and dist[j] - dist[i] < target:
            j += 1
        if j >= n:
            break
        # interpolate the exact point where target distance is reached between j-1 and j
        d0, d1 = dist[j - 1] - dist[i], dist[j] - dist[i]
        frac = (target - d0) / (d1 - d0) if d1 > d0 else 1.0
        t = times[j - 1] + frac * (times[j] - times[j - 1]) - times[i]
        if t > 0 and (best is None or t < best):
            best, best_start = t, times[i] - times[0]
    return best, best_start


def vo2_cost(v_m_per_min):
    return -4.60 + 0.182258 * v_m_per_min + 0.000104 * v_m_per_min**2


def pct_vo2max_sustainable(t_min):
    return 0.8 + 0.1894393 * math.exp(-0.012778 * t_min) + 0.2989558 * math.exp(-0.1932605 * t_min)


def vdot(distance_m, time_s):
    t = time_s / 60
    return vo2_cost(distance_m / t) / pct_vo2max_sustainable(t)


def speed_for_vo2(vo2):
    """Invert the oxygen-cost curve: m/min at a given VO2."""
    a, b, c = 0.000104, 0.182258, -4.60 - vo2
    return (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)


def race_time(vdot_value, distance_m):
    """Time (s) at which the VDOT curves predict `distance_m` (bisection)."""
    lo, hi = distance_m / 1000 * 120, distance_m / 1000 * 900  # 2:00/km .. 15:00/km
    for _ in range(60):
        mid = (lo + hi) / 2
        if vdot(distance_m, mid) > vdot_value:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def daniels_paces(vdot_value):
    """Seconds per km for Daniels' training intensities."""
    def pace(frac):
        return 60000 / speed_for_vo2(vdot_value * frac)
    marathon = race_time(vdot_value, 42195) / 42.195
    return {
        "easy": (pace(0.74), pace(0.59)),       # 59-74 % VO2max
        "marathon": marathon,
        "threshold": pace(0.88),                # ~ 1 h race pace, 83-88 %
        "interval": pace(0.975),                # 95-100 %, 3-5 min reps
        "repetition": pace(1.05),               # faster than VO2max, short reps
    }


def riegel(time_s, d1, d2, k=1.06):
    return time_s * (d2 / d1) ** k


def critical_speed(points):
    """Least-squares fit of distance = CS * t + D' over (distance_m, time_s) best efforts."""
    if len(points) < 3:
        return None, None
    ts = [t for _, t in points]
    ds = [d for d, _ in points]
    n = len(points)
    mt, md = sum(ts) / n, sum(ds) / n
    var = sum((t - mt) ** 2 for t in ts)
    if var == 0:
        return None, None
    cs = sum((t - mt) * (d - md) for t, d in zip(ts, ds)) / var
    return cs, md - cs * mt


def uth_vo2max(hr_max, hr_rest):
    return 15.3 * hr_max / hr_rest


# ---------------------------------------------------------------- strength


def epley_1rm(weight, reps):
    return weight * (1 + reps / 30) if reps > 1 else weight


def brzycki_1rm(weight, reps):
    return weight * 36 / (37 - reps) if 1 < reps < 37 else weight


def e1rm(weight, reps):
    """Average of Epley and Brzycki; both are only reliable up to ~10-12 reps."""
    if not weight or not reps:
        return None
    return (epley_1rm(weight, reps) + brzycki_1rm(weight, reps)) / 2


SRPE_DEFAULT = 7  # "hard" on the CR-10 scale: a typical working session of heavy lifting


def srpe_load(minutes, rpe=SRPE_DEFAULT):
    """Session-RPE training load (Foster et al. 2001), rescaled to the hrTSS scale.

    Heart-rate load badly underestimates resistance training (HR stays low between sets while the
    muscles work hard); session-RPE is the validated alternative for lifting (Day et al. 2004,
    Sweet et al. 2004). RPE x minutes is divided by 7.5 so 60 min at RPE 7 ~ 56, close to the
    40-60/h commonly used for hard strength sessions in TSS-based tools.
    """
    return rpe * minutes / 7.5


def load_for_reps(one_rm, reps, rir=2):
    """Working weight for `reps` with `rir` reps in reserve: the inverse of e1rm at reps + rir
    (RIR-based autoregulation, Zourdos et al. 2016). Rounded to 2.5 kg plates."""
    r = reps + rir
    w = (one_rm / (1 + r / 30) + one_rm * (37 - r) / 36) / 2
    return round(w / 2.5) * 2.5


def theil_sen(points):
    """Robust slope (median of pairwise slopes) and intercept through (x, y) points."""
    import statistics
    slopes = [(y1 - y0) / (x1 - x0) for i, (x0, y0) in enumerate(points)
              for x1, y1 in points[i + 1:] if x1 != x0]
    if not slopes:
        return None, None
    m = statistics.median(slopes)
    b = statistics.median(y - m * x for x, y in points)
    return m, b
