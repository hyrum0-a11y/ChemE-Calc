"""Shared unit registry. Use this ``ureg`` everywhere so quantities mix."""

import pint

ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
Q_ = ureg.Quantity

# Common engineering aliases pint doesn't know by default.
ureg.define("lbm = pound")
ureg.define("cP = centipoise")
ureg.define("lbmol = 453.59237 * mol = lb_mol = pound_mole")
ureg.define("psia = psi")  # absolute; gauge units (psig, barg, kPag) are handled by the solver
# Specific impulse in seconds as a velocity: c = Isp * g0, so "311 s_Isp" = 3,050 m/s.
ureg.define("s_Isp = standard_gravity * second")
ureg.define("MMBtu = 1e6 * Btu")  # million Btu, as in MMBtu/hr heat duties
# Money, for the cost calculators: a base dimension of its own, so $/kWh × kW = $/h.
ureg.define("USD = [currency] = dollar")
ureg.define("cent = 0.01 * USD")
ureg.define("klb = 1000 * lb")  # thousand pounds, as in $/klb of steam
