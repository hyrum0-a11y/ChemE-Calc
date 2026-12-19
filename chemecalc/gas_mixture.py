"""Compressibility factor Z of a two-gas mixture (e.g. wet chlorine, Cl2 + H2O).

Two estimates:

* CoolProp's multi-fluid mixture model (GERG-type Helmholtz energy with fitted binary
  parameters). Used when CoolProp has parameters for the pair and the state is a gas.
* Otherwise the truncated virial equation Z = 1 + B_mix P / (R T), with each B_ij from the
  Pitzer correlation (Abbott's B0, B1) and the Prausnitz combining rules
  (Smith, Van Ness & Abbott, Ch. 3 and 10). Critical constants come from CoolProp.

Also warns when a component's partial pressure exceeds its vapour pressure, i.e. part of
it would condense (water in wet gas is the usual case).
"""

from __future__ import annotations

import math

from chemecalc.errors import CalcError

R = 8.314462618  # J/(mol K)
GAS_PHASES = {"gas", "supercritical_gas", "supercritical"}


def _crit(CP, name: str) -> dict[str, float]:
    tc = CP.PropsSI("Tcrit", name)
    pc = CP.PropsSI("pcrit", name)
    vc = 1.0 / CP.PropsSI("rhomolar_critical", name)
    return {"Tc": tc, "Pc": pc, "Vc": vc, "Zc": pc * vc / (R * tc), "w": CP.PropsSI("acentric", name)}


def _b_pitzer(T: float, tc: float, pc: float, w: float) -> float:
    """Second virial coefficient (m3/mol) from the Pitzer–Abbott correlation."""
    tr = T / tc
    b0 = 0.083 - 0.422 / tr ** 1.6
    b1 = 0.139 - 0.172 / tr ** 4.2
    return R * tc / pc * (b0 + w * b1)


def virial_z(c1: dict, c2: dict, y1: float, T: float, P: float) -> tuple[float, float]:
    """(Z, B_mix·P/(R·T)) from the virial estimate with Prausnitz combining rules (k_ij = 0)."""
    y = (y1, 1.0 - y1)
    cs = (c1, c2)
    b = 0.0
    for i in range(2):
        for j in range(2):
            a, c = cs[i], cs[j]
            tc = math.sqrt(a["Tc"] * c["Tc"])
            w = (a["w"] + c["w"]) / 2
            zc = (a["Zc"] + c["Zc"]) / 2
            vc = ((a["Vc"] ** (1 / 3) + c["Vc"] ** (1 / 3)) / 2) ** 3
            pc = zc * R * tc / vc
            b += y[i] * y[j] * _b_pitzer(T, tc, pc, w)
    term = b * P / (R * T)
    return 1.0 + term, term


def mixture_z(gas1: str, gas2: str, y1: float, T: float, P: float) -> dict:
    """Z of a gas1 + gas2 mixture with gas1 mole fraction y1 at T (K) and P (Pa, absolute).

    Returns {"z", "method", "warnings", "z_virial"}.
    """
    from chemecalc import properties  # lazy: CoolProp is heavy

    if not 0.0 <= y1 <= 1.0:
        raise CalcError("Mole fraction must be between 0 and 1 (0–100 %)")
    if T <= 0 or P <= 0:
        raise CalcError("Temperature and pressure must be greater than zero (absolute)")
    ids = {s["id"] for s in properties.substances()}
    for g in (gas1, gas2):
        if g not in ids:
            raise CalcError(f"Unknown substance '{g}'")
    warnings: list[str] = []
    with properties._LOCK:
        CP = properties._cp()
        try:
            c1, c2 = _crit(CP, gas1), _crit(CP, gas2)
        except ValueError as e:
            raise CalcError(f"No critical constants for this pair ({e})") from None
        # Condensation check: partial pressure vs vapour pressure, each component on its own (Raoult-like).
        for g, y in ((gas1, y1), (gas2, 1.0 - y1)):
            if y <= 0:
                continue
            tc = c1["Tc"] if g == gas1 else c2["Tc"]
            if T >= tc:
                continue
            try:
                psat = CP.PropsSI("P", "T", T, "Q", 1, g)
            except ValueError:
                continue
            if y * P > psat:
                warnings.append(f"{g}: partial pressure {y * P / 1000:.4g} kPa is above its vapour pressure "
                                f"{psat / 1000:.4g} kPa at this temperature, so some of it condenses. Z is for an "
                                f"all-gas mixture; the real gas holds at most {psat / P * 100:.3g} mol % {g}.")
        z_vir, term = virial_z(c1, c2, y1, T, P)
        z, method = None, None
        if 0 < y1 < 1:
            try:
                st = CP.AbstractState("HEOS", f"{gas1}&{gas2}")
                st.set_mole_fractions([y1, 1.0 - y1])
                st.update(CP.PT_INPUTS, P, T)
                if st.phase() in (CP.iphase_gas, CP.iphase_supercritical, CP.iphase_supercritical_gas):
                    z, method = st.compressibility_factor(), "CoolProp mixture model (fitted binary parameters)"
            except ValueError:
                pass
        else:  # a pure gas: its own equation of state
            g = gas1 if y1 == 1 else gas2
            try:
                if CP.PhaseSI("T", T, "P", P, g) in GAS_PHASES:
                    z, method = CP.PropsSI("Z", "T", T, "P", P, g), "CoolProp equation of state (pure gas)"
            except ValueError:
                pass
    if z is None:
        z, method = z_vir, "Virial estimate (Pitzer–Abbott B, Prausnitz combining rules, kᵢⱼ = 0)"
        if term < -0.15 or term > 0.15:
            warnings.append("Far from ideal (|Z − 1| > 0.15): the two-term virial estimate is less reliable here.")
    return {"z": z, "method": method, "warnings": warnings, "z_virial": z_vir}
