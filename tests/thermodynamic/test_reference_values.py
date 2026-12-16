"""Reference-value tests for the background lines, from first principles.

Unlike the self-consistency tests in test_parcel.py, these do NOT use
earthkit-meteo: the expected values come from closed-form formulas (or a small
RK4 integration) written here with numpy only, so a units or convention error in
earthkit-plots cannot cancel out.
"""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from earthkit.plots.thermodynamic import SkewT, Tephigram  # noqa: E402

K = 273.15


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _at(line, p_target):
    """Interpolate the drawn line (x=T in degC, y=p in hPa) at p_target, in log p."""
    p = np.asarray(line.get_ydata(), dtype=float)
    t = np.asarray(line.get_xdata(), dtype=float)
    order = np.argsort(p)
    return np.interp(np.log(p_target), np.log(p[order]), t[order])


def _es_bolton(t_c):
    """Saturation vapour pressure in hPa, Bolton (1980) eq. 10."""
    return 6.112 * np.exp(17.67 * t_c / (t_c + 243.5))


def test_dry_adiabat_poisson():
    # Poisson: T = theta * (p/1000)^(Rd/cp), Rd/cp = 0.2857 (Bolton 1980 / AMS Glossary).
    kappa = 0.2857
    line = Tephigram().dry_adiabat(30)
    for p in (850.0, 700.0, 500.0):
        expected = (30.0 + K) * (p / 1000.0) ** kappa - K
        assert _at(line, p) == pytest.approx(expected, abs=0.05)


def test_mixing_ratio_line_bolton():
    # w = 10 g/kg: e = w p / (eps + w) (w in kg/kg, eps = 0.622), and Td from
    # inverting Bolton (1980) eq. 10: Td = 243.5 ln(e/6.112) / (17.67 - ln(e/6.112)).
    eps, w = 0.622, 0.010
    line = SkewT().mixing_ratio_line(10)
    for p in (1000.0, 850.0, 700.0):
        e = w * p / (eps + w)
        x = np.log(e / 6.112)
        expected = 243.5 * x / (17.67 - x)
        if p == 1000.0:
            assert expected == pytest.approx(13.9, abs=0.1)  # hand check
        assert _at(line, p) == pytest.approx(expected, abs=0.1)


def _moist_dTdp(p, t_k):
    """Saturated (pseudo)adiabatic lapse rate in pressure coordinates (K/hPa).

    dT/dp = (Rd T + Lv rs) / (p (cp + Lv^2 rs eps / (Rd T^2))), see the AMS
    Glossary "pseudoadiabatic lapse rate"; rs from Bolton (1980) es.
    """
    rd, cp, lv, eps = 287.04, 1005.7, 2.501e6, 0.622
    es = _es_bolton(t_k - K)
    rs = eps * es / (p - es)
    return (rd * t_k + lv * rs) / (p * (cp + lv**2 * rs * eps / (rd * t_k**2)))


def _integrate_pseudoadiabat(t0_c, p0, p1, n=2000):
    """RK4 integration of the pseudoadiabat from (p0, t0_c) to p1 (hPa); returns degC."""
    h = (p1 - p0) / n
    p, t = p0, t0_c + K
    for _ in range(n):
        k1 = _moist_dTdp(p, t)
        k2 = _moist_dTdp(p + h / 2, t + h / 2 * k1)
        k3 = _moist_dTdp(p + h / 2, t + h / 2 * k2)
        k4 = _moist_dTdp(p + h, t + h * k3)
        t += h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
        p += h
    return t - K


def test_saturated_adiabat_rk4():
    # The drawn line is built from earthkit-meteo's default "ifs" equivalent
    # potential temperature, theta*exp(Lv q/(cp T)), which is cruder than a true
    # pseudoadiabat: measured difference to this RK4 reference is ~1.1 K at
    # 500 hPa and ~2.0 K at 300 hPa (Bolton's eq. 39 would agree to ~0.1-0.3 K).
    # The tolerances catch gross unit/convention errors, not that formulation gap.
    line = SkewT().saturated_adiabat(20)
    for p, tol in ((500.0, 1.5), (300.0, 2.5)):
        ref = _integrate_pseudoadiabat(20.0, 1000.0, p)
        assert _at(line, p) == pytest.approx(ref, abs=tol)
