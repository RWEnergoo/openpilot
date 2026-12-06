# tesla-custom — personal test branch

Personal sunnypilot fork branch for a **Tesla Model 3 Highland (HW4, 2026) + comma 4**.
Based on sunnypilot `master` (2026-07-03). **Not tested on a real car until noted otherwise — use at your own risk.**

Install URL: `installer.comma.ai/RWEnergoo/tesla` (branch `tesla` is an alias of `tesla-custom`).

## Features (all behind default-OFF toggles, sunnylink app → Vehicle → Tesla)

### 1. Cruise Button Toggles Engagement (`TeslaButtonCancels`)
Stock behavior: with sunnypilot longitudinal (alpha) engaged, pressing the cruise/engage button does
nothing — the DI briefly reports `DI_cruiseState = PRE_CANCEL`, but both sunnypilot and the panda
count PRE_CANCEL as "engaged" and sunnypilot keeps commanding `ACC_ON` at 25 Hz, swallowing the press.

With this toggle the right scroll wheel button becomes an on/off switch. The trigger is
hardware-determined (no user setting): with the vehicle bus, a plain right-wheel click disengages
instantly; without it, hold either wheel pressed for 0.5 s
everything (openpilot longitudinal via `buttonCancel` → `USER_DISABLE`, and MADS lateral via the
`sunnypilot/mads/mads.py` cancel branch). Implemented in
`opendbc/sunnypilot/car/tesla/carstate_ext.py`:
- Trigger: `UI_warning.scrollWheelPressed` held for `CANCEL_HOLD_FRAMES` (1 s). Road testing showed
  this signal also fires on scroll ticks and on the left (volume) wheel click, so a short click or
  scroll does nothing — only a deliberate hold cancels. (`DI_cruiseState = PRE_CANCEL` kept as a
  complementary trigger.)
- Anti-bounce (causal, not timed): the car can treat the tail of the cancel click as an engage
  command, which would re-engage everything immediately (observed on the road — dangerous). After a
  cancel, `blockPcmEnable` stays set until the press is fully released (200 ms debounce) AND a
  fresh press begins. During that whole rearm window the carcontroller sends a standing
  `ACC_CANCEL_GENERIC_SILENT` instead of `ACC_ON`, so the DI never completes the click-tail engage
  and no engage/disengage chime sounds. Re-engaging is simply clicking again — no waiting period.
  (UI copy is deliberately end-user-simple; the vehicle-bus/fallback details live here instead.)

Side effect (intentional): enabling this lifts the "limited MADS" restriction for Tesla without the
vehicle bus (`sunnypilot/mads/helpers.py`), unlocking **Steering Mode on Brake Pedal**
(Remain Active / Pause / Disengage) — the button now provides a consistent lateral disengage path.

> History (road + protocol tests 2026-07-03):
> v1: PRE_CANCEL detection only — button press never reaches the DI (the AP computer that normally
> translates it is replaced by openpilot). No disengage.
> v2: cancel on scrollWheelPressed rising edge — worked, but that bit fires on BOTH wheels for
> clicks, scroll ticks and holds (labeled protocol test), so volume clicks and scrolling canceled
> too, and rapid re-clicks re-engaged (toggle ping-pong). Dangerous.
> v3: hold-to-cancel + causal re-engage block (press must be fully released and a fresh press
> started before PCM may re-engage).
> v4 (current): right-wheel-only trigger via VCLEFT_switchStatus.swcRightPressed on the VEHICLE
> bus (multiplexed; read index-1 frames only) — scroll ticks, volume clicks and the left
> chill-mode hold can never cancel, and Instant hold duration is safe. Cars without the vehicle
> bus fall back to the shared bit with Instant clamped to 0.5 s.

### 2. Steering Override Pauses Steering (`TeslaSteerOverridePauses` + `TeslaSteerOverrideResumeDelay`)
Stock behavior: a hard steering override (`EPAS3S_handsOnLevel >= 3`, common below the ~23 km/h EPS
limit of Cooperative Steering) disengages **everything**, including longitudinal.

With this toggle, mirroring stock Tesla (override kills Autosteer, TACC keeps driving):
- **Longitudinal keeps running** through the override. Firmware: the generic
  `controls_allowed = false` on `steering_disengage` in `opendbc/safety/safety.h` is gated behind a
  new alternative-experience bit `ALT_EXP_MADS_STEER_OVERRIDE_PAUSE_LATERAL` (8192). Userspace: the
  `steerDisengage` event is suppressed in `selfdrive/selfdrived/selfdrived.py`.
- **Lateral pauses and auto-resumes.** Firmware: MADS re-allows lateral on the override's falling
  edge (`opendbc/safety/sunnypilot/mads.h`, mirrors the pause-on-brake pattern). Userspace: MADS
  transitions to paused during the override (`sunnypilot/mads/mads.py`); the carcontroller delays the
  actual resume (`opendbc/sunnypilot/car/tesla/steer_override_pause.py`) until the driver has released
  the wheel for the configured delay (0.5/1/1.5/2 s) **and** the commanded angle is within 10° of the
  actual angle (no snap-back mid-corner).

### Unchanged on purpose
- **Brake always disengages longitudinal**, on every layer (hardcoded in safety firmware). The brake
  is the unconditional emergency escape. Combine with Steering Mode on Brake Pedal = *Remain Active*
  for "brake kills speed control only, steering stays, one button press to resume".
- Cooperative Steering's ~23 km/h minimum is a Tesla EPS firmware limit (control type 2), not
  addressable in software.

### Hard rule: we never filter or block a car message
This branch only ever **adds** frames to the bus. No message the car itself sends is dropped,
delayed or rewritten on its way through, and no forwarding rule in `tesla_fwd_hook` is weakened
for a feature. The ISA chime mute is the test case for this rule: suppressing the chime by
blocking the stock `DAS_status` would work, but that message also carries blind spot, forward
collision and lane departure warnings - and this branch is public, so whoever installs it does
not know which of its features silently took a safety message away. Injecting alongside keeps
the failure mode harmless: if our copy stops, the car's own copy simply takes over.

If a feature can only be built by filtering, it does not get built.

## Changed files
Main repo (this branch) and `opendbc_repo` submodule → `RWEnergoo/opendbc@tesla-custom`
(see `.gitmodules`). Full list: `git log --stat master..tesla-custom` in both repos.

New params: `TeslaButtonCancels`, `TeslaSteerOverridePauses`, `TeslaSteerOverrideResumeDelay`
(`common/params_keys.h`, plumbed via `sunnypilot/selfdrive/car/interfaces.py` →
`opendbc/sunnypilot/car/interfaces.py` → `CarParamsSP.flags`).

## Testing

**The laptop's WSL is the test bench; the comma is the final check.** GitHub Actions on the
fork stopped delivering events after 2026-10-11 - no run of any workflow on any event since,
including a push straight to `master`, with Actions enabled and the workflow active - so the
safety suite runs locally. Since 2026-12-06 the full gate runs in WSL Ubuntu in about two
minutes, against ten on the device, and it is the only place the coverage gate still works:
AGNOS now ships clang as `cc` with no `gcov`, so `gcovr` on the comma finds no coverage data
and quietly reports 0%.

```bash
# once: everything the suite imports. The repo is not built, so this is pure python.
pip3 install --user --break-system-packages cffi numpy pycapnp gcovr     tree_sitter tree_sitter_c pytest parameterized hypothesis tqdm pycryptodome
cp -a "/mnt/c/code/Claude local/sunnypilot/opendbc_repo" ~/bench/opendbc_repo

cd ~/bench/opendbc_repo && export PYTHONPATH=$HOME/bench/opendbc_repo PATH="$HOME/.local/bin:$PATH"
SAFETY_COVERAGE=0 python3 -m unittest discover -s opendbc/safety/tests -t .   # UBSan round
rm -f opendbc/safety/tests/libsafety/*.gcda opendbc/safety/tests/libsafety/*.gcno
SAFETY_COVERAGE=1 python3 -m unittest discover -s opendbc/safety/tests -t .   # coverage round
cd opendbc/safety/tests && python3 -m gcovr -r "$HOME/bench/opendbc_repo/opendbc/safety/"     --gcov-executable gcov -d --fail-under-line=100 --fail-under-branch=100     --txt-metric branch -e '^libsafety'
cd ~/bench/opendbc_repo && python3 opendbc/safety/tests/mutation.py -j "$(nproc)"
python3 -m pytest opendbc/sunnypilot/car/tesla -q     # our own Tesla code
```

**The dependency wall is only two packages deep.** Every earlier attempt at a local bench died
here. The full list is above; the two that actually block are `numpy` and `pycapnp`, and
pycapnp now ships a wheel for python 3.14, which is most likely why this failed before and
works now. Nothing needs `sudo`, nothing needs scons, and the repo does not have to be built.

**Expect 17 pre-existing failures** from `pytest opendbc/sunnypilot` in this bench (honda,
hyundai, `test_car_list`, `test_has_bsm`). They are not yours: the repo is unbuilt, so the
capnp schemas are not compiled and a struct field arrives as `object`
(`TypeError: unsupported operand type(s) for |=: 'object' and 'int'`). Confirm by running the
same command against `git archive HEAD` in a second directory - the counts match exactly.
Our own `opendbc/sunnypilot/car/tesla` passes clean.

**The openpilot side still runs on the comma**, since the openpilot tree is not in the bench.
After a factory reset there is no pytest on the device:

```bash
/usr/local/venv/bin/python -m pip install --target /data/pylibs pytest
cd /data/openpilot && TMPDIR=/data/sptmp PYTHONPATH=/data/openpilot:/data/pylibs   /usr/local/venv/bin/python -m pytest openpilot/sunnypilot/selfdrive -q
```

Traps on the comma: **always set `TMPDIR` off `/tmp`** - it is a 150 MB tmpfs and
`_build_libsafety` leaks one `.so` per build into it, which is what bricked the device on
2026-12-05. **Not** `/data/tmp` either - manager wipes it on boot. Set `SAFETY_UBSAN_TRAP=1`,
because the device has no UBSan runtime and the link fails on
`__ubsan_handle_function_type_mismatch_abort` without it. The device's capnp and zstandard live
in `/usr/local/venv/bin/python`, not `/usr/bin/python3`, and there is no `python` on PATH at
all. `python -m venv` fails on the pip bootstrap but still writes the bin symlinks, so a
half-built venv runs and reports import errors that look like test failures - install with
`--target` instead.

**A dropped ssh connection kills whatever it started.** The coverage round died that way on
2026-12-06 and reported exit 255, which looks exactly like a test failure and is not one. Run
long jobs from the bench, or detach them.

- opendbc safety suite, full gate in WSL 2026-12-06 after the lateral-mismatch fix: **green**.
  11979 tests twice (UBSan round and coverage round, ~37 s each), `gcovr` 2240/2240 branches at
  100% line and branch, `sunnypilot/mads.h` 66/66. The same suite ran green on the comma the
  same day at 11969 tests in 538 s.
- opendbc safety suite + 100% line coverage, run on the comma 2026-10-31 after the upstream
  merge: **green**. 9010 tests twice (UBSan round and coverage round), `modes/tesla.h` 193/193,
  `sunnypilot/mads.h` 113/113, total 2715/2715.
- Safety mutation tests, WSL 2026-12-06: **green**. 2128 mutants, 2128 killed, 0 survived,
  0 infra errors, 30 s. Earlier on the device: 3075 mutants, 3075 killed, 591 s. They need `tree_sitter` and `tree_sitter_c` on top of the above,
  same `--target` install, then `python opendbc/safety/tests/mutation.py`.
- Our own tests live in `opendbc/safety/tests/test_tesla.py` and `opendbc/safety/tests/mads_common.py`.

Road test status (Model 3 Highland HW4, comma 4, WITH vehicle bus):

| Feature | Status |
|---|---|
| Button toggle, instant click (vehicle bus path) | ✅ **Stable** — "works perfectly, zero faults" over many rides |
| Button toggle 0.5 s hold fallback + runtime failover | ✅ validated via the (since removed) Simulate Vehicle Bus Loss dev toggle; the `TeslaSimVehicleBusLoss` param still exists for future regression tests, set it manually |
| Park = all-off pulse | ✅ validated |
| Steering Mode on Brake Pedal = Remain Active | ✅ in daily use |
| Steering override pause (v2 conditions + MADS-flap persistence + standstill block) | ✅ **Stable** — "can't make it fail" |
| Following distance / Experimental via right-wheel tilt | ✅ **Beta** — right = more aggressive / Experimental ON, left = more relaxed / OFF, both confirmed on the road |
| Upstream merge (423 + 135 commits, `openpilot/` package restructure, fork flags renumbered off upstream's MADS screen-button bits) | ✅ validated on the road |
| Soft gas threshold + proportional brake blend (20% window, 17.2% release) | ✅ **Stable** — two long drives actively trying to provoke it after the hysteresis fix; the on/off point is audible and feels right, no difference in driving behaviour, re-engages cleanly on release |
| Speed limit pulse (ceiling = scroll wheel, acts on a sign change, nothing above 100) | ✅ confirmed lowering on the road; the 2 s settling window stops it overriding the driver's set speed at engage |
| Speed limit margin | ✅ fixed +5 km/h confirmed on the road. No code needed: the resolver already adds the configured *Speed Limit Offset* into `speedLimitFinalLast`, which is what the pulse reads |
| Tesla tilt gesture, one meaning per direction | ✅ left = one step more relaxed, right = one step more aggressive, hold length no longer matters |
| Driver side override (auto / left / right) | ✅ set to left after the automatic decision kept flipping to RHD and knocking monitoring back to wheel touch |
| Upstream merge (157 commits, Experimental Mode removed upstream, FSD 14 steering control type swapped) | ✅ validated on the road after two crash fixes in the tilt handling |
| Tesla tilt gestures after that merge | ✅ short press still steps the following distance; the Experimental Mode hold is gone because the feature is gone upstream |
| Lateral handed back after a steering override (panda side) | ⏳ **Awaiting road test** — the flag now survives the safety-mode set, panda flashed 2026-12-06 18:55. Watch for `Controls Mismatch: Lateral` after a firm override |
| Alpha longitudinal surviving a boot with no CarParams | ⏳ **Awaiting road test** — check `carParamsSP.flags` is 6757, not 2657, after the next cold start |

## Tried and dropped: muting the EU ISA speed chime

Built, road tested twice, measured, and **removed** (2026-10-05). Written down so nobody
repeats it.

**What the community does.** Three codebases implement this
([lenfien/tesla-open-can-mod-release](https://github.com/lenfien/tesla-open-can-mod-release),
[hypery11/flipper-tesla-fsd](https://github.com/hypery11/flipper-tesla-fsd),
[ev-open-can-tools](https://github.com/ev-open-can-tools/ev-open-can-tools); the other repos
that show up in a search are mirrors or vendored copies of those). All three do the same
thing: on every `0x399` (921) frame, set byte 1 bit 5 (`ISA_speedLimitSoundActive`),
recompute the Tesla additive checksum over bytes 0..6 with id 921, and re-send. hypery11
calls `0x399` "the trap": on HW3/Legacy it is `DAS_status`, on HW4 it is the ISA message,
while `DAS_status` moves to `0x39B`.

**Why it cannot work on this car.** `0x399` does not exist here. Scanned a full drive on all
three buses: 481 distinct addresses, bus 1 alone carries 378 (so it is a complete vehicle CAN,
not a gateway-forwarded subset), and `0x399` shows up only on bus 1 as a 3-byte all-zero stub.
Not on the party bus, never 8 bytes. No Highland owner in those projects' issue trackers
reports the feature working either - the confirmations all come from pre-Highland HW4 and
Juniper.

**Why the obvious substitute is not the control.** `DAS_suppressSpeedWarning` (0x39B bit 13)
looks right and even correlates with speed-limit events, but across 18 drives the car sets it
**only** while `DAS_fusedSpeedLimit` is 0 - it means "no limit known, do not warn". Evidence:

- Route `00000215`: 872 frames with the bit set, every one of them at limit 0.
- Route `00000212`, the drive where the on-screen mute button was pressed repeatedly: the bit
  stayed 0 for all 13 segments.
- 18 drives with Tesla FSD engaged (`DAS_autopilotState` = 6): the bit is never set, and
  `DAS_fusedSpeedLimit` is 0 in **0.0%** of 10130 engaged frames - the car always knows the
  limit while FSD drives, which matches the speed limit sign staying on screen.
- In those same drives the car was up to **15 km/h over a known limit while FSD steered, with
  no chime**, and chimed in the same drives when the driver was over the limit manually.

So the suppression is real but is not carried on any bus the comma taps. The display already
receives `DAS_autopilotState` (it needs it to draw the FSD visualisation) and almost certainly
decides for itself. Spoofing that state would tell the car and the driver that Tesla's FSD is
steering when it is not, so it is out of scope.

**Also learned along the way.** Injecting a copy of a message the car already sends on a free
running timer does not work: two 2 Hz streams with a drifting phase alternate perfectly and the
stock frame is the most recently received one ~50% of the time (measured: delta 0-493 ms
uniform, 49.7%). Echo on arrival of each stock frame instead. That fix was correct and is worth
remembering, even though the feature it served is gone.

**If you have a pre-Highland HW4 or a Juniper**, `0x399` probably does exist on your car and the
community implementations should work - but this branch will not ship it, because it cannot be
validated here.

## Fixed: the car's cruise controller faulting mid-drive

Reported as "the comma crashes while driving": red alert, loud takeover alarm, openpilot dead
until the next drive. It was never a crash. The log says `Cruise Fault: Restart the Car`
(`accFaulted/immediateDisable`) - the car's own cruise controller faulted and openpilot
disengaged correctly, and it stays down because the car wants a restart.

**Cause.** The soft gas threshold had no hysteresis. With the pedal resting exactly on it,
oscillating between 20.0% and 20.4% - raw 50 and 51, one bit apart - `gasPressed` toggled at the
sample rate, so `longActive` flipped 13 times in 1.5 s and `DAS_accelMin` jumped between 0 and
-1.2 m/s2 with `DAS_setSpeed` moving along, until the DI gave up. Not specific to the 20% window:
the same cliff sat at 10% before, which is why it predated widening it. Evidence: routes
`0000024f` segment 12 and `0000024e` segment 1.

**Fix.** Press at 20% (raw 50), release only below 17.2% (raw 43). Both land exactly on a bit at
0.4 %/bit, so `carstate.py` and the safety firmware agree bit for bit - checked over all 256 raw
values rising, falling, both boundary oscillations and 2000 random values. The logged oscillation
now gives one transition instead of twenty. Hysteresis latches `gasPressed` longer, never
shorter, so openpilot stops actuating sooner - the conservative direction.

**Diagnosed entirely from public comma-connect routes**, with the device unreachable:
`api.comma.ai/v1/route/<dongle>%7C<route>/files` needs no auth for a public route and returns
rlogs plus qlogs (qlogs upload over cellular, so they cover the whole drive). Alert strings and
swaglog lines are plain text in those files, so grepping the decompressed bytes finds the segment
and the event without any capnp.

## Following the car's read speed limit (pulse-triggered)

Investigated 2026-10-17, built 2026-10-20. Option `TeslaSpeedLimitPulse`, flag
`SPEED_LIMIT_PULSE = 4096`. Tesla-style automatic set-speed changes when the car reads a new
sign, **without transmitting anything new**.

**The design, in the driver's words.** The scroll wheel sets the ceiling; we only ever lower
from it, never raise above it. Only a *change* of the read limit acts (a pulse) - holding a
limit does nothing, so one scroll up settles a stale sign and nothing fights you afterwards.
A change of the car's own set speed can only be the driver, so that value is adopted as the new
ceiling and followed: manual always wins. Above `MOTORWAY_CUTOFF_KPH = 100` the feature does
nothing at all, because Tesla ignores motorway signs and braking from 120 to a slip-road sign is
exactly what must not happen.

**How it takes the set speed without transmitting.** Enabling the option also sets
`CP_SP.pcmCruiseSpeed = False`, which hands ownership of the set speed to openpilot:
`cruise.py` then stops copying `CS.cruiseState.speed` every cycle and our hook writes
`v_cruise_kph` instead. The car keeps its own set speed on its own screen - we never tell it
anything - and openpilot simply plans to a lower number. `pcmCruise` itself stays `True`.

**The settling window, and why it exists.** The speed limit resolver *freezes* its value while
cruise is off and only refreshes roughly 0.8 s **after** engaging. Measured on route
`00000266`: engaged at 55 with the resolver still holding 30 from the previous zone, 0.8 s later
it corrected to 50 and the pulse fired on that correction. Proof of the freeze in the same
drive: between t=118 and t=138 the car drove out of a 50 zone into a 30 zone with cruise off and
the resolver stayed on 50 the whole time. That refresh is indistinguishable from a sign change,
so for `SETTLE_CALLS = 200` (~2 s at the 100 Hz card loop) after engaging we keep re-baselining
`limit_prev` instead of acting. Without it, every single engagement immediately overrode the
driver's set speed with the *previous* zone's limit.

**The set speed stays on screen while we hold a different one.** The comma 4 reports its device
type as `mici`, so `ui/mici/onroad/hud_renderer.py` draws the HUD, and it fades the set speed out
`SET_SPEED_PERSISTENCE = 2.5` s after it last changed. That hid exactly the number the driver
needs to see. It now also stays up whenever `vCruiseCluster` differs from the car's own
`cruiseState.speedCluster` by more than 0.5 km/h. Side effect worth knowing: the set speed box
and the DMoji share the top-left corner (`drawing_top_icons()` gates the DMoji), so the driver
monitoring face is hidden for as long as a lowered speed is being held.

**Why not injection.** The only way to move the car's *own* set speed would be injecting scroll
ticks on bus 1. `VCLEFT_swcRightScrollTicks` (0x3C2 mux 1, bit 24, 6 bits signed) carries the
detent count and the DI does its own arithmetic on it - measured: ticks of 3 and 5 within 0.2 s
of each step. But `0x3C2` is not the steering wheel message, it is the whole left switch pack,
carrying window switches, seat adjustment, mirror tilt and the buckle switch in mux 0.
Transmitting there for a convenience feature is a different risk class from
`DAS_steeringControl`, it needs a new TX permission on a bus we never transmit on, and our own
button and tilt features read the same message. Nothing else carries it either: scanning 10 real
set-speed steps against every address on all three buses found no message whose bytes track the
set speed, and the statistical front-runners were artifacts (scroll clicks come 0.3 s apart, so
one unrelated 1 Hz message lands in every window). `DAS_setSpeed`, which we already send in
`DAS_control` every cycle as `(v_ego + accel)`, is not adopted as the set speed.

**Trap worth remembering:** `cruiseState.speed` comes from `DI_state.DI_digitalSpeed`, which is a
display field - with cruise off it tracks the current speed, with cruise on it is the set speed.
Any analysis of "set speed steps" must filter on `cruiseState.enabled` or the mode switches look
like driver input.

**Reading the pulse back out of a drive.** The temporary `SPEEDLIMITPULSE` line in
`cruise_ext.py` goes to `cloudlog`, which ends up as `logMessage` events **inside the rlog**, not
in `/data/log/swaglog.*` - grepping swaglog for it finds nothing even while it is running. The
device's capnp and zstandard live in `/usr/local/venv/bin/python3`, not in `/usr/bin/python3`.

## Fixed: a press-only cancel killing the whole non-pcm branch

Found 2026-10-22, while the speed limit pulse worked on some drives and not at all on others -
all or nothing, for a whole drive at a time. Two defects, one symptom.

**A cancel event that is never released.** `carstate_ext` synthesizes
`ButtonEvent(pressed=True, type=cancel)` and no matching release. `CRUISE_BUTTON_TIMER` in
`cruise_ext.py` tracked `cancel`, and `update_manual_button_timers` only clears a timer on a
`pressed=False` event, so that one press left the timer running forever. `update_enabled_state`
then kept `enabled_prev` at `False` for the rest of the drive, `cruise.py` took the pcm branch,
and everything behind `not pcmCruiseSpeed` - the speed limit pulse included - was simply never
called again. Cancel is now out of that timer: it can never be the engaging button, which is the
only question those timers answer. The cancel's own disengage path is untouched, because
`car_events.py` and `mads.py` read `buttonEvents` directly and match on type regardless of
`pressed`.

**A stray cancel at every cold wake in Park.** The first CAN frames of a drive report
`gearShifter == unknown`, so the next frame read `unknown -> park` as a shift into Park and
fired the all-off cancel pulse at t=0.00. Guarded on `unknown` now.

**The measurement that settled it**, per route: first `carParamsSP`, every `cancel` event, and
the time span of the `SPEEDLIMITPULSE` lines.

```
00000267  flags=6757  cancel op 0s (park)        pulselog: geen
00000268  flags=6757  cancel op 798s, 944s       pulselog: 25s .. 793s
0000026a  flags=6757  cancel op 567s, 820s       pulselog: 172s .. 566s
0000026b  flags=6757  cancel op 0s (park)        pulselog: geen
```

The flags are identical on working and dead drives, and every log span ends at the first cancel.
That pair of facts is what rules out the parameters and points at the gate.

**Worth remembering:** a press-only button event is an abuse of the protocol and it breaks any
timer-based consumer silently and permanently. There are two of them in this tree
(`VCruiseHelperSP` and the ICBM controller) and they live in different processes, so the shared
module-level `CRUISE_BUTTON_TIMER` dict they both alias never actually collides at runtime.

## Driver side, and why it is a setting

Found 2026-10-31. Driver monitoring kept falling back to "touch the steering wheel", badly on
some drives and not at all on others, for a whole drive at a time. Not ours: the diff against
upstream master across `selfdrive/monitoring/`, `selfdrive/modeld/` and `ui/mici/` was nine
lines of HUD and nothing else.

**The loop.** `wheelOnRightProb` out of the DM model is not stable in this car - median 0.01 to
0.03 on good drives, 0.12 to 0.45 on bad ones. When the filtered mean crosses
`_WHEELPOS_THRESHOLD` (a bare 0.5, no hysteresis) the policy decides the driver sits on the
right, and `dmonitoringd` then writes that to `IsRhdDetected` every 5 minutes. That saved value
is what the **next** drive starts on, before its own calibration has run, so openpilot watches
the empty passenger seat, never finds a face, and falls back to wheel touch until 15 s of
driving above 11 m/s with a face detected completes the calibration.

Measured, `IsRhdDetected` read straight out of each route's `initData.params`:

```
00000292  b'0'   start goed, maar eindigt op RHD (57% van de rit)
00000294  b'1'   vergiftigd door 292 - hersteld na 59 s
00000296  b'1'   nog steeds - in dit fragment nooit hersteld
00000298  b'0'   weer goed
```

Recovery took 59 s, 199 s, and on three routes never.

**The setting.** `DriverSideOverride` (0 auto, 1 left, 2 right), on the device under the driver
monitoring toggles. Set to left or right, the policy stops guessing entirely and `dmonitoringd`
stops saving `IsRhdDetected`, so a borderline automatic decision can no longer poison the next
drive. Auto is the default and is exactly upstream's behaviour.

A hidden threshold guard was the other option. An explicit choice is better: it is honest to
anyone else running this branch, and the driver always knows the answer.

**Reading it back out of a drive:** `driverMonitoringState` carries `activePolicy`,
`visionPolicyState.faceDetected`, `wheeltouchFallbackPercent`, `rhdCalibration` and `isRHD`.
Note that `isRHD` before the first `run_step` is the constructor default, not the saved param -
reading the param from `initData.params` is the only reliable way to see what a drive started on.

## Fixed: the tilt gesture crashing on Experimental Mode

2026-11-03, found by the driver: "de crash lijkt te gebeuren wanneer ik van experimental mode
wissel". Straight from the device's own swaglog:

```
update_tesla_tilt_holds
    if new_mode != self.experimental_mode:
AttributeError: 'SelfdriveD' object has no attribute 'experimental_mode'
```

The 157-commit merge removed upstream's own Experimental Mode handling from `selfdrived`
(`exp_button.py` and `exp_mode_button.py` are gone with it), and `SelfdriveD.experimental_mode`
went with it. Our tilt gesture still read it, so completing a hold - the gesture that switches
Experimental Mode - killed selfdrived.

Reading the param instead was only half the story and crashed again, differently:

```
openpilot.common.params.UnknownKeyName: b'ExperimentalMode'
```

**Experimental Mode is gone as a concept**, not just as an attribute. The key is no longer in
`params_keys.h`, the longitudinal planner never mentions it, and after the fix the only two
references left in the whole tree were our own. So the 0.5 s tilt hold had nothing left to
control and it is removed: no invented replacement, because any remap would be a different
feature wearing the old gesture's name. **The short tilt press still steps the following
distance**, which is the half in daily use. One behaviour change falls out of this: a long hold
now simply steps the following distance on release, since nothing suppresses it any more.

A tree-wide check for reads of params that no longer exist found nothing else.

**Why nothing caught it, and what does now.** The whole opendbc gate was green (9010 safety
tests, 100% line coverage, 3075/3075 mutants) and says nothing about this: it only covers the
panda safety C. `ruff` does not look at attributes. `ty check` passes on the broken line - this
was tested, not assumed. The conflict itself was invisible, because git quietly took upstream's
side for the `class SelfdriveD:` line.

What does catch it is `openpilot/sunnypilot/selfdrive/selfdrived/tests/test_tesla_tilt_attrs.py`:
it parses `selfdrived.py` and fails if any `self.<attr>` read in the methods that carry our code
is never assigned in the class. Verified both ways, on the real bug and on a planted one. Add
any further method carrying our code to `OUR_METHODS`. It does **not** catch a missing *param*
key - that needs the tree-wide check against `params_keys.h`.

**The rule this leaves:** after an upstream merge, our code living inside an upstream file is the
risky part, not the conflicts git shows you. Walk every attribute it touches.

## Fixed: the wheel being yanked to centre after a gear change

2026-11-03. Shifting out of reverse sometimes slammed the wheel toward centre, harder than
openpilot ever actuates and regardless of where the wheel stood. Those three facts rule out our
angle request: openpilot steers to a *requested angle* and has no notion of "centre", and the
force it asks for is bounded. It is the EPS, reacting to us asking for steering at the wrong
moment.

Measured live on the car, at the shift:

```
73.0 reverse  latActive False  cmd -310.6  actual -310.4
73.0 drive    latActive False  cmd -310.6  actual -310.4
73.0 drive    latActive True   cmd -311.9  actual -310.2
```

Lateral comes back in the same tenth of a second as the shift, through no gate at all.
`SteerOverridePause` wipes its state after `RESET_AFTER_INACTIVE_FRAMES` (5 s) of lateral-off,
and a reverse manoeuvre is always longer than that, so whatever pause the parking manoeuvre
built up is gone by the time you select drive. **That is also why it is intermittent**: a
reverse short enough to stay under 5 s keeps the pause, and then there is no jolt.

`GearChangeSettle` holds lateral off for 1 s after *any* gear change, so the EPS settles before
we ask again. Deliberately not conditional on the gear being reverse: every shift hands the EPS
back and forth.

**Reading signals live beats digging through rlogs** when the driver is sitting in the car.
`/data/live.py` subscribes to `carState` and `carControl` and prints a line per change: gear,
vEgo, latActive, the angle we command, the actual angle, torque and steeringPressed. Run it with
`PYTHONPATH=/data/openpilot /usr/local/venv/bin/python3 /data/live.py <seconds>`.

**Trap:** a gear timeline is not what you expect. Parking logs `drive -> reverse -> park`, and
the reverse-to-drive happens at the *start* of a route where the log already opens in `drive`.
Scanning finished routes for an `R -> D` pair finds nothing.

## Fixed: a Tesla OTA silently switching off openpilot longitudinal

2026-11-14, reported as "sign recognition stopped working since a Tesla update". The car was
innocent - in the drive the driver pointed at, it read the signs perfectly:

```
 0.0  carStateSP.speedLimit 70  ->  resolver 70, final 75 (margin +5)
26.7  carStateSP.speedLimit 50  ->  resolver 50, final 55
```

What had changed was on our side: `carParamsSP.flags` was **2661** instead of 6757. That is
exactly 4096 short - `SPEED_LIMIT_PULSE` - because the flag is gated on
`CP.openpilotLongitudinalControl`, and that was `False`. The toggle itself was untouched
(`TeslaSpeedLimitPulse = 1`); what was gone was `AlphaLongitudinalEnabled`, the param behind
openpilot longitudinal.

**How it disappeared**, dated from the routes (same commit either side, so not a code change):

```
2d7  13-11 13:56  fingerprint TESLA_MODEL_3  alphaParam b'1'       opLong True
2d8  13-11 14:14  no carParams at all        alphaParam b'1'       opLong ?
2d9  13-11 14:23  fingerprint TESLA_MODEL_3  alphaParam ontbreekt  opLong False
```

Route `2d8` is the OTA: the ECUs do not answer, openpilot comes up without a fingerprint, and
`selfdrived`'s "cleanup old params" then fires on a CarParams that has no car in it:

```python
if not self.CP.alphaLongitudinalAvailable:
  self.params.remove("AlphaLongitudinalEnabled")
```

One unrecognised drive is enough to throw away a persistent setting for good, silently, with no
alert - and everything behind openpilot longitudinal goes with it. Guarded on `car_recognized`,
which is computed on the line above it anyway.

**Worth remembering:** after any Tesla OTA, check `carParamsSP.flags` before suspecting the
feature itself. The flag word tells you in one number which of our features actually came up.

## The 2026-12-05 merge, and what the tests caught

256 commits upstream, 165 in opendbc. Two things are worth keeping.

**Upstream moved the safety globals into structs** (`safety.gas_pressed`,
`safety_setup.tesla_fsd_14`) and added `disengage_on_press()`. Our three safety changes were
rebuilt in that idiom rather than forced through hunk by hunk: the soft gas threshold is a
`SafetySetup` field, its latch a `SafetyState` field, and the MADS steering-override carve-out
sits around upstream's helper while still updating `steering_disengage_prev`.

**git auto-merged one of our lines onto a global that no longer exists.** In `mads.h`:

```c
m_mads_state.pause_lateral_on_steering_override = ...   // no conflict, would not compile
```

No marker, no warning. After resolving the real conflicts, sweep the whole file for the old
spelling - `grep -n '(?<![\w.])m_mads_state'` found exactly one.

**Mutation testing found a real gap in our own line.** `safety.h:335`, the mask 8192 changed to
8193, survived all 11959 tests: our tests only ever ran that line with `alternative_experience`
at 0 or at exactly our bit, and both read the same through a wider mask. So nothing noticed the
carve-out reacting to a bit that is not ours - and a flag landing on bit 0 later would have
quietly stopped a steering override from dropping controls.
`test_steering_override_pause_keys_on_its_own_bit` closes it. Note `disengage_on_press` acts on
the rising edge: release the override between iterations or the second pass tests nothing.

**What ran on the comma, and what did not.** Safety suite 11964 tests twice, 100% line coverage
(2742/2742), mutation 2128/2128 killed, Tesla safety 480, and on the built device tree
`test_monitoring` (21), the selfdrived tests, the sunnypilot controls tests and our own - 132
plus 6. **Not run:** `test_custom_cruise` and `test_cruise_speed`, which import the MPC through
`longitudinal_mpc_lib.acados_ocp_solver_pyx`. That `.so` is built into the gitignored
`c_generated_code/`, so a plain `PYTHONPATH=/data/openpilot` cannot import it. That arrangement
predates this merge, so it is a test-bench limit, not a regression - but it is a gap.

## Fixed: the panda never handing lateral back after a steering override

2026-12-06, reported as "HARD CRASH LATERAL ASSIST - once the comma wants the wheel back, it
goes wrong". On screen it is not a crash but a safety alert, 1203 times in one segment:

```
[critical] TAKE CONTROL IMMEDIATELY | Controls Mismatch: Lateral | state=disabled
```

openpilot and the panda disagreed about lateral for 2 s, which is what
`mads.py` turns into `controlsMismatchLateral`. From route `00000004` segment 9:

```
548.4  CA=True  CAL=True    MADS enabled, lat=True
549.3  brake    CA=False CAL=True     <- lateral only, as designed
550.5  override CAL=False             <- panda pauses lateral
550.8  MADS enabled, lat=True         <- openpilot resumes
       ... panda CAL stays False ...
552.8  MADS disabled                  <- 2 s of disagreement, alert
557.7  cruise re-engaged -> CAL=True  <- only an engage brings it back
```

The raw EPS frame shows a clean release, so the falling edge was there:

```
550.46  handsOn=3  -> steering_disengage=True
550.76  handsOn=0  -> steering_disengage=False
```

**The cause is in `set_hooks_copy()`, and it came in with the December merge.** Upstream now
wipes the whole `SafetyState` struct in one go and rebuilds the MADS flags through
`mads_set_system_state(enabled, disengage_lateral_on_brake, pause_lateral_on_brake)`. That
function knows three flags. Ours is a fourth, `pause_lateral_on_steering_override`, so it was
dropped on every safety-mode set. Before the merge the same function reset globals one at a
time and never touched it, which is why this worked for months and broke silently.

With the flag false, the branch in `m_update_control_state()` that *takes* lateral away still runs
(it is not gated), but the branch that *gives it back* on release sits behind the flag and is
skipped. The panda pauses and never resumes; openpilot's own MADS does resume; mismatch.

Fix: carry the flag across the reset, exactly like the other three.

**Why it only crashed sometimes:** the panda keys on `handsOnLevel >= 3`. A light correction
never reaches that, so the panda never pauses, so there is nothing to hand back. The driver
noticed this before the log did - "after a small correction it takes over right away".

**A sharp edge left in place:** the release path only re-requests lateral when
`pending_reasons` holds *exactly* `STEERING_DISENGAGE`. Anything else that calls
`mads_exit_controls()` while lateral is already paused - a lagging rx check adds
`MADS_DISENGAGE_REASON_LAG` from `tick_copy()` at 1 Hz - leaves a second bit set, and then only
a fresh engage brings lateral back. That is upstream's design and `pause_lateral_on_brake` has
the same edge, so it is left alone; it was not what bit us here (`safetyRxChecksInvalid` was
false throughout the segment). Worth remembering if a mismatch ever shows up that this fix does
not explain.

Regression test: `test_steering_override_pause_survives_the_safety_mode_set` replays the real
order - alternative experience, then safety mode, then override, then release. It fails on the
flag itself without the fix, so it cannot pass for the wrong reason. Our older tests all set
the alternative experience *after* `set_safety_hooks`, which is why they stayed green while the
car did not.

## Fixed: the first boot after a reset throwing away the alpha longitudinal toggle

2026-12-06, same day, two symptoms: the following-distance / driving-behaviour tilt did
nothing, and sign following was gone again. Both come from one missing param, and the chain is
the same one as the OTA case above:

```
AlphaLongitudinalEnabled missing  ->  openpilotLongitudinalControl False
                                  ->  carParamsSP.flags 2657 instead of 6757 (no SPEED_LIMIT_PULSE)
                                  ->  the tilt's personality stepping sits behind
                                      `if self.CP.openpilotLongitudinalControl:` and does nothing
```

This time it was a **third** path, which the `car_recognized` guard in `selfdrived.py` does not
cover. `UIStateSP._enforce_constraints()`:

```python
else:
  # No CarParams: clear all car-dependent params as safety default
  ...
  self.params.remove("AlphaLongitudinalEnabled")
```

`self.CP` comes from `CarParamsPersistent`, which does not exist on the first boot after a
factory reset or a fresh install. "We do not know the car yet" is not "the car cannot do this",
and the setting is gone for good.

Fix: leave that one param alone in the unknown-car branch. The torque settings around it still
clear - they are derived and cheap to rebuild. `card.py` re-checks the toggle against the real
car every drive (`get_car(..., alpha_long_allowed, ...)`), and the branch above still clears it
once CarParams says the car does not support it.

**Where the toggle lives:** Settings -> **Developer** -> "alpha longitudinal". Not under
Vehicle -> Tesla, where every other switch in this document sits - this one is upstream's, not
ours. Turning it on walks through a confirmation page; turning it off is a single tap. Writing
the param straight into `Params` skips that confirmation, so do it only to restore a setting
the driver already had, and say so.

**The pattern to watch for:** three different files have now treated "no CarParams" as "car
does not support it", and each time it cost a persistent setting silently. If you find a fourth,
the question to ask is whether the code can tell those two apart at all.

## Updating from upstream sunnypilot
This branch does **not** track upstream automatically. To pull in new sunnypilot master:
merge `sunnypilot/sunnypilot@master` into `tesla-custom` (and rebase the opendbc fork onto the
newly pinned opendbc commit, re-applying the safety changes), re-run CI, then
`git push fork tesla-custom tesla-custom:tesla` — the device updater then picks it up.

**Pushing now needs `--no-verify`.** Upstream moved the models to git-lfs hosted on Hugging Face
(`.lfsconfig` pins both `url` and `pushurl` to `sunnypilot/sunnypilot-lfs`). The lfs pre-push
hook then tries to upload every object to a repo we cannot write to and the push fails. We never
add lfs objects of our own and every clone fetches them from that same pinned endpoint, so
`git push --no-verify fork tesla-custom` is correct, not a shortcut.

**A big merge is mostly Tesla conflicts, and upstream may have solved the same problem.** The
2026-10-31 merge (157 commits) conflicted in `selfdrived.py` and seven opendbc files. Upstream
had meanwhile fixed the FSD 14 steering control type properly (#3797), which superseded our own
EPS 92 workaround - worth checking for before re-applying anything. `safety/modes/tesla.h` was
restructured onto `msg_matches()`, so take upstream's file and re-apply our three changes (the
soft gas globals, the 0x118 hysteresis block, safety param SP bit 16) instead of resolving hunk
by hunk.
