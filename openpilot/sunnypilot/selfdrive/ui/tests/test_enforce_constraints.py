"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

UIStateSP._enforce_constraints() wipes car-dependent params when it has no CarParams yet. It
used to take AlphaLongitudinalEnabled with it, which is not car-dependent in the same way: it
is a persistent toggle the driver has to confirm, and CarParams is simply absent on the first
boot after a factory reset or a fresh install. The toggle then disappeared silently, openpilot
came up with openpilotLongitudinalControl False, and with it went the speed limit pulse and the
driving-personality stepping - the symptoms seen on 2026-12-06.

card.py re-checks the toggle against the real car on every drive, so leaving it alone while the
car is unknown costs nothing. Once CarParams says the car cannot do alpha longitudinal, it is
still cleared.
"""
import tempfile
import unittest

from opendbc.car.structs import car
from openpilot.common.params import Params
from openpilot.selfdrive.ui.sunnypilot.ui_state import UIStateSP


class StubUIStateSP(UIStateSP):
  """_enforce_constraints() on its own, without the UI it normally lives in."""

  def __init__(self, params, CP, CP_SP=None, has_longitudinal_control=False):
    self.params = params
    self.CP = CP
    self.CP_SP = CP_SP
    self.has_longitudinal_control = has_longitudinal_control
    self.has_icbm = False


class TestEnforceConstraints(unittest.TestCase):

  def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.params = Params(self.tmp.name)

  @staticmethod
  def _CP(alpha_long_available: bool):
    CP = car.CarParams.new_message()
    CP.alphaLongitudinalAvailable = alpha_long_available
    CP.steerControlType = car.CarParams.SteerControlType.angle
    return CP

  def test_alpha_long_survives_an_unknown_car(self):
    # first boot after a reset: no CarParams yet. the driver's toggle must still be there.
    self.params.put_bool("AlphaLongitudinalEnabled", True, block=True)
    StubUIStateSP(self.params, None)._enforce_constraints()
    self.assertTrue(self.params.get_bool("AlphaLongitudinalEnabled"))

  def test_alpha_long_is_cleared_on_a_car_that_cannot_do_it(self):
    # CarParams known and the car does not support it: clearing it is right
    self.params.put_bool("AlphaLongitudinalEnabled", True, block=True)
    StubUIStateSP(self.params, self._CP(False))._enforce_constraints()
    self.assertIsNone(self.params.get("AlphaLongitudinalEnabled"))

  def test_alpha_long_is_kept_on_a_car_that_can_do_it(self):
    self.params.put_bool("AlphaLongitudinalEnabled", True, block=True)
    StubUIStateSP(self.params, self._CP(True))._enforce_constraints()
    self.assertTrue(self.params.get_bool("AlphaLongitudinalEnabled"))

  def test_the_other_unknown_car_defaults_still_clear(self):
    # the torque settings are derived from the car and cheap to rebuild, so they still go
    for key in ("EnforceTorqueControl", "NeuralNetworkLateralControl", "LateralJerkTorqueController"):
      self.params.put_bool(key, True, block=True)
    StubUIStateSP(self.params, None)._enforce_constraints()
    for key in ("EnforceTorqueControl", "NeuralNetworkLateralControl", "LateralJerkTorqueController"):
      self.assertIsNone(self.params.get(key), key)


if __name__ == "__main__":
  unittest.main()
