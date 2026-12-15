"""HIL adapter — placeholder showing how the same tests move to a hardware rig.

Real-world mapping
  * time / run            -> real-time execution on the rig (ASAM XIL ``MAPort``)
  * program / command     -> Vector interface: ``can.Bus(interface="vector", channel=0)``
  * status / frames       -> same DBC (``pump.dbc``) decoded from the real bus
  * measure_delivered_ml  -> gravimetric scale via instrument driver
  * measure_pressure      -> reference transducer via DAQ
  * inject(fault)         -> failure insertion unit (pinch valve, air injector, sensor simulator)

Only this adapter changes; the test cases stay identical.
"""

from __future__ import annotations

from tests.adapters.base import BenchAdapter


class HilAdapter(BenchAdapter):  # pragma: no cover - requires hardware
    def __init__(self) -> None:
        raise NotImplementedError(
            "HIL target needs a rig: implement with ASAM XIL (dSPACE) and a Vector CAN interface"
        )
