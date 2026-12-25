# Working on this fork

A personal sunnypilot fork for a **Tesla Model 3 Highland HW4 with a comma 4**. Everything we
add sits behind default-OFF toggles. Other people in the sunnypilot community follow the
branches here, so what lands on them has to work.

Read `TESLA_CUSTOM.md` before changing anything. It is the real documentation: every feature,
every bug we have fixed, why each fix is shaped the way it is, and the traps that cost us days.
This file is only how to work in the repo.

## The hard rule

**Nothing is pushed until two things are true:**

1. the full safety gate is green, and
2. the comma boots without crashing with the change installed.

That gate replaces CI. GitHub Actions on this fork stopped delivering events on 2026-10-11 - no
run of any workflow on any event since, including a push straight to `master`, with Actions
enabled and the workflow active. Do not wait on it and do not trust a green badge.

Two things follow from that, and they are not negotiable:

- **Test on the device without advancing git.** Copy files to the comma and build there. If
  something is wrong, it stays on one device instead of reaching everyone who follows these
  branches.
- **Never report a build or a test as passing without reading its exit status.** On
  2026-12-05 a build was called green because a `.so` existed; it was a gitignored leftover,
  scons had actually failed, and the device had to be factory reset. All recorded routes were
  lost. Check `$?`, and with a pipe check `${PIPESTATUS[0]}` - `cmd | tail` reports tail's
  status, not the command's.

## Layout

```
sunnypilot/              main repo        -> RWEnergoo/openpilot      (public)
  openpilot/             the python tree
  opendbc_repo/          submodule        -> RWEnergoo/opendbc        (public)
  panda/ msgq_repo/ ...  upstream submodules, we do not touch these
```

Our work lives in two places and almost always in both at once:

- `opendbc_repo/opendbc/safety/` - the panda safety firmware. C, compiled into the panda.
  A change here needs a rebuild **and** a reflash, which happens on the next boot.
- `openpilot/` and `opendbc_repo/opendbc/sunnypilot/` - the python side.

### Remotes

| name | points at | what it is |
|---|---|---|
| `fork` | `RWEnergoo/...` | ours, this is where we push |
| `origin` | `sunnypilot/...` | upstream, we only pull from it |

In `opendbc_repo` there is only `fork`. Its `origin` naming differs from the main repo - check
with `git remote -v` instead of assuming.

The main repo's `fork` URL still says `RWEnergoo/sunnypilot`. GitHub redirects to
`RWEnergoo/openpilot` and prints a notice on every push. Harmless, not yet fixed.

### Branches

- `tesla-custom` - where we work and commit.
- `tesla` - what others follow, and what the comma tracks. Same content; pushed with
  `git push fork tesla-custom:tesla`.
- `master` - upstream sync only.

`opendbc_repo` has only `tesla-custom`.

## Running the tests

On Linux this runs natively. **Bazzite is an immutable Fedora Atomic image**, so check what is
actually there before installing anything:

```bash
for c in gcc cc gcov python3 pip3 git; do printf '%-8s %s\n' "$c" "$(command -v "$c" || echo MISSING)"; done
```

`gcc` and `gcov` are what matter - `libsafety_py` compiles `safety.c` itself with `cc` and
`-Werror`, so scons is never needed for the safety suite, and the repo does not have to be
built. If the toolchain is missing, do **not** reach for `rpm-ostree install` (it layers onto
the base image and needs a reboot). Use the container that ships with the image:

```bash
distrobox create --name dev --image fedora:latest
distrobox enter dev
```

Then, in whichever environment has the toolchain:

```bash
# once. Fedora enforces PEP 668, hence the flag; a venv works just as well.
pip3 install --user --break-system-packages cffi numpy pycapnp gcovr \
    tree_sitter tree_sitter_c pytest parameterized hypothesis tqdm pycryptodome
```

**The dependency wall is only two packages deep.** Several earlier attempts at a local bench
died here. Of that list the two that actually block are `numpy` and `pycapnp`; the rest are for
the mutation tests and the pytest-style tests. pycapnp now ships wheels for current pythons,
which is most likely why this used to fail and now works. Nothing needs root.

### The gate

Run all four. The first two are correctness, the third is the coverage floor, the fourth tests
the tests.

```bash
cd opendbc_repo
ROOT="$PWD"; export PYTHONPATH="$ROOT" PATH="$HOME/.local/bin:$PATH"

SAFETY_COVERAGE=0 python3 -m unittest discover -s opendbc/safety/tests -t .   # UBSan round
rm -f opendbc/safety/tests/libsafety/*.gcda opendbc/safety/tests/libsafety/*.gcno
SAFETY_COVERAGE=1 python3 -m unittest discover -s opendbc/safety/tests -t .   # coverage round

( cd "$ROOT/opendbc/safety/tests" && python3 -m gcovr -r "$ROOT/opendbc/safety/" \
    --gcov-executable gcov -d --fail-under-line=100 --fail-under-branch=100 \
    --txt-metric branch -e '^libsafety' )

python3 opendbc/safety/tests/mutation.py -j "$(nproc)"
python3 -m pytest opendbc/sunnypilot/car/tesla -q    # our own Tesla code
```

`gcovr` has to run from the tests directory, because that is where `libsafety` drops its
`.gcda` files - hence the subshell, so the rest of the script keeps its working directory.

Reference figures from 2026-12-06, on a laptop, about two minutes end to end: 11979 tests per
round, `gcovr` 2240/2240 at 100% line and branch, 2128 mutants with 0 survivors. One round
alone takes about nine minutes on the comma.

**100% is the floor, not a target to argue with.** When a change drops coverage, the uncovered
branch is the point - that is exactly where the December lateral bug had been hiding. Write a
test that reaches it through something a driver can actually do, not a state poke.

### Expect 17 pre-existing failures

`pytest opendbc/sunnypilot` fails 17 of 47 in an unbuilt checkout (honda, hyundai,
`test_car_list`, `test_has_bsm`). They are not yours. The capnp schemas are not compiled, so a
struct field arrives as `object`:

```
TypeError: unsupported operand type(s) for |=: 'object' and 'int'
```

Prove it rather than assume it: extract `git archive HEAD` into a second directory and run the
same command there. The counts match exactly. `opendbc/sunnypilot/car/tesla` passes clean.

### The openpilot side

Those tests need the openpilot tree and currently run on the comma. Ours:

```
openpilot/sunnypilot/selfdrive/selfdrived/tests/
openpilot/sunnypilot/selfdrive/ui/tests/
```

Mixed styles - some `unittest.TestCase`, some bare pytest classes. A bare `class TestFoo:`
collects under pytest and is silently skipped by `unittest`, which reports "NO TESTS RAN"
rather than an error. Use pytest when in doubt.

## The comma

Device specifics - address, keys, dongle id - stay out of this repo, which is public. Keep them
in an untracked local note. The ssh key is not in git either; copy it across by hand.

Find the device on the LAN and connect as the `comma` user. Then:

| | |
|---|---|
| repo | `/data/openpilot`, with `/data/openpilot/opendbc_repo` inside it |
| python | `/usr/local/venv/bin/python` - capnp, zstandard and cffi live here, **not** in `/usr/bin/python3`, and there is no `python` on PATH at all |
| build | `cd /data/openpilot && PATH=/usr/local/venv/bin:$PATH scons -j4` - without that PATH it fails on `capnp` with error 127 |
| extra packages | `pip install --target /data/pylibs <pkg>`, then put `/data/pylibs` on `PYTHONPATH` |

Traps, each of which has already cost us real time:

- **Always set `TMPDIR` off `/tmp`.** It is a 150 MB tmpfs, and `_build_libsafety` leaks one
  `.so` per build into it with no cleanup. Filling it is half of why the device was bricked on
  2026-12-05. `/data/tmp` is not a safe alternative either - manager wipes it on boot.
- **Set `SAFETY_UBSAN_TRAP=1`** for the UBSan round. The device has no UBSan runtime and the
  link fails on `__ubsan_handle_function_type_mismatch_abort` without it.
- **A dropped ssh connection kills whatever it started**, and reports exit 255, which looks
  exactly like a test failure. Run long jobs detached, or run them on the laptop.
- `python -m venv` fails on the pip bootstrap but still writes the bin symlinks, so a
  half-built venv runs and reports import errors that read like test failures.
- AGNOS now ships clang as `cc` and has **no `gcov`**, so `gcovr` there finds no coverage data
  and quietly reports 0%. Run the coverage round on the laptop.

### Reading a drive

The fastest way to settle an argument about what the car did. Logs are at
`/data/media/0/realdata/<route>--<n>/rlog.zst`. The `tools.lib.logreader` path wants a route
identifier and refuses a file path, so read the capnp stream directly:

```python
import zstandard
from openpilot.cereal import log as capnp_log          # on the device: not `cereal`, not `car`
raw = zstandard.ZstdDecompressor().stream_reader(open(path, "rb")).read()
for m in capnp_log.Event.read_multiple_bytes(raw):
    ...
```

Print only on change, with a timestamp relative to the segment start - a full dump is
unreadable. Wrap per message in `try/except` and **count** the exceptions rather than
swallowing them; an empty `except` once truncated a crash trace to eight lines and sent us the
wrong way for an hour.

`carParamsSP.flags` is the single most useful number in a log: it says in one word which of our
features actually came up. **6757** is everything on. 2657 means alpha longitudinal is off and
the speed limit pulse never got enabled.

## Committing and pushing

Order matters - the submodule first, or the pointer the main repo commits will not resolve on
the remote:

```bash
cd opendbc_repo && git add -u && git commit && git push fork tesla-custom
cd ..            && git add opendbc_repo <other files> && git commit
git push fork tesla-custom
git push fork tesla-custom:tesla
```

After pushing, if the comma's tree holds the same change uncommitted, reconcile it so the
updater cannot revert the fix later. Verify the content is identical first - `sha1sum` the
changed files on both sides - then reset; the submodule needs its own reset because
`git submodule update` refuses to overwrite local modifications.

If a submodule shows as modified and you did not touch it, check before committing the pointer:

```bash
cd panda && git log --oneline -1 HEAD && git merge-base --is-ancestor HEAD <recorded> && echo BEHIND
```

`panda` and `tinygrad_repo` have drifted *behind* their pointers on a working copy before. That
is a stale checkout, not a change - `git submodule update` fixes it and nothing gets committed.

Commit messages: say what broke, how it was found, and why the fix is shaped that way. The
message is where the next person learns the trap. End with:

```
Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>
```

## Conventions

- **Never filter or block a car message.** This is absolute and predates everything else. See
  the rule in `TESLA_CUSTOM.md`.
- Every feature sits behind a default-OFF param, plumbed
  `openpilot/sunnypilot/selfdrive/car/interfaces.py` -> `opendbc/sunnypilot/car/interfaces.py`
  -> `CarParamsSP.flags`.
- Code and documentation are in English. The repo owner speaks Dutch; conversation is in Dutch.
- Comments in our code explain *why*, with the date and the symptom when it came from a real
  failure. "Fixed bug" tells nobody anything.
- Upstream merges are the main source of breakage here, because git merges our code cleanly
  while the meaning changes underneath it. After any merge, read the section at the end of
  `TESLA_CUSTOM.md` and re-check each fix listed there rather than trusting a green suite - the
  tests kept passing through two separate merge regressions because they set things up in an
  order the car never uses.

### A pattern worth naming

Three separate files have now treated "no CarParams" as "the car does not support this", and
each time a persistent setting was silently thrown away. If you find a fourth, the question to
ask is whether the code can tell those two states apart at all.
