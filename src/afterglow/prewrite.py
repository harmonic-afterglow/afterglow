"""What is checked before a configuration goes to the remote, in one place.

Four ways write a configuration - Flash (`Remote.write_config`, and `check_write` before
its backup), Settings > Flash a Configuration File (`Remote.flash_file`) and the
developer's first-write tool (`Remote._authorize_experimental_config`) - and each grew
its own copy of the checks. They now all come here, and differ only in their `Policy`:

- the envelope: a file whose declared checksum does not hold is damaged and is never
  written, forced or not (a file that declares none passes, as an MH zip whose own
  description checksum fails does);
- which remote the file is for (`remotes.identify`), whether a profile is needed, and
  which gate it must pass (writable, or buildable for the experimental tool);
- one comparator, `differences`, of the file's identity against the remote's; what a
  difference means - refused, or asked about - is the caller's policy;
- the remote's backend validator (`validate_payload`), and its size limit (`fits`);
- and whether a backup can be taken first (`backup_blocker`).

libconcord's own parse (that the file is a configuration at all, its "kind") stays in
`Remote._apply_config`, because that parse is what the write then sends.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr
from .problems import Problem

LOG = logging.getLogger(__name__)

# The identity a configuration file can state, in the order differences are listed.
FIELDS = ("arch", "skin", "flash", "board", "software_type")


@dataclass(frozen=True)
class Policy:
    """How one way of writing treats what the checks find."""

    name: str
    # no profile for the file: refused (True), or written on the file's word (False)
    require_profile: bool
    # the profile gate: "writable", "buildable" or None
    gate: str | None
    # a field the file states but leaves empty: a difference whatever the remote says
    # ("difference"), or compared like any other value ("compare")
    missing: str = "compare"
    # compare text values regardless of case
    fold_case: bool = False


WRITE = Policy("write", require_profile=True, gate="writable")
EXPERIMENTAL = Policy("experimental", require_profile=True, gate="buildable")
FLASH_FILE = Policy("flash_file", require_profile=False, gate=None,
                    missing="difference", fold_case=True)


@dataclass
class Difference:
    field: str
    file: object            # as the file states it (None: it does not say)
    remote: object          # as the remote reports it


@dataclass
class Plan:
    """What the checks found, for the caller's policy to act on."""

    path: Path
    header: bytes | None = None
    payload: bytes | None = None
    wanted: dict = field(default_factory=dict)       # the identity the file states
    stated: tuple = ()
    profile: object = None
    unknown: str | None = None                       # why no profile names the file
    unknown_error: Exception | None = None           # that, as raised (remotes.UnknownRemote)
    differences: list = field(default_factory=list)
    not_a_configuration: str | None = None           # why the file could not be read


class Refused(Problem):
    """A check every way of writing refuses on, said for the person (problems.Problem)."""


def read(path: Path) -> Plan:
    """The file's envelope, header and profile, without the remote."""
    from . import ezhex, remotes
    plan = Plan(Path(path))
    try:
        header, payload, declared, _outside = ezhex.read(plan.path.read_bytes())
    except Exception as exc:                                       # noqa: BLE001
        plan.not_a_configuration = str(exc)
        return plan
    plan.header, plan.payload = header, payload
    if declared is not None and ezhex.checksum(payload) != declared:
        raise Refused(tr("'{file}' is damaged - it fails its own checksum. Nothing was written. "
                         "Copy it again, or use another backup.", file=plan.path.name))
    plan.wanted, plan.stated = remotes.identity_of(header), ezhex.stated(header)
    try:
        plan.profile = remotes.identify(header)
    except remotes.UnknownRemote as exc:
        plan.unknown = str(exc)
        plan.unknown_error = exc
    return plan


def differences(plan: Plan, identity: dict, policy: Policy) -> list[Difference]:
    """How the file's identity and the remote's disagree, field by field.

    The rules every way of writing shares: a remote in Safe Mode (or a file read from
    one) is that remote; one remote sold under several skin numbers, or built on several
    board revisions of its profile, is one remote; the board's micro revision and the
    flash chip's spelling do not count (`remotes.comparable`)."""
    from . import remotes
    profile = plan.profile
    wanted = plan.wanted
    if profile is not None:
        wanted, identity = profile.normal_identity(wanted), profile.normal_identity(identity)
    skins = set(profile.skins) if profile is not None else set()
    found = []
    for name in FIELDS:
        if name not in plan.stated:
            continue                        # a file of its kind cannot say it
        theirs, ours = wanted.get(name), identity.get(name)
        if name == "skin" and {theirs, ours} <= skins:
            continue                        # one remote sold under several numbers
        if name == "board" and profile is not None and theirs and ours and \
                profile.same_board(theirs, ours):
            continue                        # another board revision of the same remote
        if theirs is None and policy.missing == "difference":
            found.append(Difference(name, None, ours))
            continue
        a, b = remotes.comparable(name, theirs), remotes.comparable(name, ours)
        if policy.fold_case and isinstance(a, str) and isinstance(b, str):
            a, b = a.lower(), b.lower()
        if a != b:
            found.append(Difference(name, theirs, ours))
    return found


def gate(plan: Plan, policy: Policy) -> None:
    """The profile's own gate: raises remotes.NotWritable / NotBuildable."""
    if plan.profile is None or policy.gate is None:
        return
    if policy.gate == "buildable":
        plan.profile.require_buildable()
    else:
        plan.profile.require_writable()


def _not_written(plan: Plan, why) -> str:
    return tr("'{file}' was not written.", file=plan.path.name) + f" {why}"


def validate(plan: Plan) -> None:
    """The backend's validator, where the file's remote has one: raises Refused."""
    from . import backends
    if plan.profile is None or plan.payload is None:
        return
    try:
        validator = getattr(backends.for_profile(plan.profile), "validate_payload", None)
    except (ValueError, LookupError):
        return
    if not callable(validator):
        return
    try:
        validator(plan.payload, plan.profile)
    except (TypeError, ValueError) as exc:
        LOG.warning("%s refused by the %s's check: %s", plan.path.name,
                    plan.profile.model, exc)
        if isinstance(exc, Problem):            # already said for the person
            raise Refused(_not_written(plan, exc),
                          details=exc.details) from exc
        raise Refused(tr(
            "'{file}' is not a configuration a {model} can take, so nothing was written. If it is "
            "a backup of this remote, please send us a problem report: Help > Save a Problem "
            "Report, then send that file on Discord or GitHub.", file=plan.path.name,
            model=plan.profile.model), details=str(exc)) from exc
    fits(plan)


def fits(plan: Plan) -> None:
    """Past the remote's true limit (its profile's "space", space.py) nothing is written,
    whichever way it is written. Between the safe and the true limit the app has asked
    already, after the build; a file flashed as it is (Settings > Flash a Configuration
    File) is asked about before this too."""
    from . import space
    try:
        report = space.judge(plan.profile, plan.payload)
    except (LookupError, ValueError, KeyError) as exc:
        LOG.warning("%s could not be measured against the %s's limits: %s",
                    plan.path.name, plan.profile.model, exc)
        raise Refused(tr(
            "'{file}' was not written: Afterglow could not check it against the {model}'s limits. "
            "Please send us a problem report: Help > Save a Problem Report, then send that file "
            "on Discord or GitHub.", file=plan.path.name, model=plan.profile.model),
                      details=str(exc)) from exc
    if report is not None and report.zone == space.OVER_TRUE:
        raise Refused(_not_written(plan, space.refusal_line(report, plan.profile.model)))


def file_checks(path) -> Plan:
    """What needs no remote: the envelope, a profile that turns writing off (its
    `write_off`) and the backend's validator. Run on every write, just before libconcord
    parses the file."""
    from . import remotes
    plan = read(path)
    if plan.profile is not None and plan.profile.write_off:
        try:
            plan.profile.require_writable()
        except remotes.NotWritable as exc:
            raise Refused(str(exc)) from exc
    validate(plan)
    return plan


def check(path, identity: dict, policy: Policy) -> Plan:
    """The checks before a write that need the remote, for `policy`: raises Refused (a
    damaged file), remotes.UnknownRemote (a profile is required and none names the
    file), remotes.NotWritable/NotBuildable; otherwise the plan, its `differences` left
    to the caller's policy. `validate` runs with the envelope again just before the
    write (`file_checks`, from Remote._apply_config), after the differences have been
    acted on, so a file for another remote is reported as that first."""
    from . import remotes
    plan = read(path)
    if plan.not_a_configuration is None and plan.profile is None and policy.require_profile:
        raise plan.unknown_error or remotes.UnknownRemote(
            plan.unknown or "no profile")
    gate(plan, policy)
    if plan.not_a_configuration is None:
        plan.differences = differences(plan, identity, policy)
    return plan


def backup_blocker(identity: dict) -> str | None:
    """Why no backup can be taken before a write, or None: "damaged" (no whole
    configuration on the remote - the write is what repairs it) or "unreadable" (the
    remote does not hand its configuration over)."""
    if identity.get("config_valid") is False:
        return "damaged"
    if identity.get("can_read") is False:
        return "unreadable"
    return None
