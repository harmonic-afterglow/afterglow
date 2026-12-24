"""Adapter for the original five-operation Harmony PK backend contract."""

from __future__ import annotations

import copy
import dataclasses
from pathlib import Path
import shutil
import tempfile

from ..i18n import tr, trn
from .. import backend_notes
from .contracts import BuildResult, ImportResult
from ..problems import Problem, say


REQUIRED = (
    "build_tree",
    "capability",
    "import_project",
    "lower_devices",
    "migrate_legacy_device",
)


def default_out_file(stem: str) -> str:
    """Reimporting a generated configuration keeps a single trailing _mod."""
    while stem.endswith("_mod"):
        stem = stem[:-4]
    return f"{stem}_mod.ezhex"


class Backend:
    """Present a v2 two-operation boundary around an unchanged v1 implementation."""

    def __init__(self, module):
        self.module = module

    def __getattr__(self, name):
        # Optional capabilities remain available during migration. Shared build/import
        # orchestration no longer depends on them individually.
        return getattr(self.module, name)

    def import_project(self, source, profile, context) -> ImportResult:
        # the built file is named after the configuration, not the folder it was read from
        name = context.get("name")
        out_file = context.get("out_file") or (default_out_file(name) if name else None)
        # A v1 module may also say what its import left out (optional)
        with_notes = getattr(self.module, "import_with_notes", None)
        if with_notes is not None:
            project, notes = with_notes(source, out_file=out_file)
            return ImportResult(project=project, warnings=tuple(notes))
        project = self.module.import_project(source, out_file=out_file)
        return ImportResult(project=project)

    @staticmethod
    def _as_sold(profile, settings: dict):
        """The profile under the model number and board the project's remote carries:
        the Harmony 1100 is sold as skin 62 and 63 on boards 0.3 and 0.5, and a header
        names one of each."""
        skin, board = settings.get("skin"), settings.get("board")
        if skin is not None and skin != profile.skin:
            if skin not in profile.skins:
                raise ValueError(f"{profile.model} is not sold as skin {skin}; it is "
                                 f"{', '.join(str(s) for s in profile.skins)}")
            profile = dataclasses.replace(profile, skin=skin)
        if board is not None and board != profile.board:
            if not profile.same_board(board, profile.board):
                raise Problem(say("build.wrong_board", model=profile.model, board=board),
                              f"{profile.model} is not made on board {board}")
            profile = dataclasses.replace(profile, board=board)
        return profile

    def build_project(self, project: dict, profile, context) -> BuildResult:
        """Run the old lowering/tree-builder sequence entirely inside the adapter."""
        from .. import ezhex, ir_protocol, paths, project_devices

        settings = project["settings"]
        context.log(tr("Building for {model} (payload: {payload})", model=profile.model,
                       payload=profile.payload))
        # a relative file name is the build folder's (context.root); the working folder
        # is left alone - a build runs in the space bar's thread while the window runs
        output = str(Path(context.root) / settings.get("out_file", "home.ezhex"))
        if not project.get("devices"):
            raise ValueError(tr("No devices configured."))

        from .. import cancel
        portable_devices = []
        for device in project["devices"]:
            cancel.checkpoint()          # a stopped build stops here (cancel.py)
            source = copy.deepcopy(device)
            if project_devices.is_portable(source):
                portable_devices.append(project_devices.clean(source))
            else:
                portable_devices.append(self.module.migrate_legacy_device(source))

        context.log(
            tr("Building {devices}, {activities}...",
               devices=trn("{n} device", "{n} devices", len(portable_devices)),
               activities=trn("{n} activity", "{n} activities",
                              len(project.get("activities", [])))))
        work = tempfile.mkdtemp(prefix="harmony_build_")
        try:
            scaffold = context.find_scaffold(profile.id, context.root)
            if scaffold is None:
                from ..problems import Fault, say
                raise Fault(say("build.missing_part", model=profile.model),
                            details=f"no scaffold for {profile.id}")
            portable_protocols = ir_protocol.catalog()
            for spec in portable_devices:
                for protocol_id, definition in (
                        spec.get("portable_protocol_definitions") or {}).items():
                    existing = portable_protocols.get(protocol_id)
                    if existing is not None and existing != definition:
                        raise ValueError(
                            f"External portable protocol {protocol_id!r} conflicts with "
                            "the built-in definition")
                    portable_protocols[protocol_id] = definition
            for spec in portable_devices:
                if getattr(self.module, "cycle_without_values", lambda _s: False)(spec):
                    context.log(
                        backend_notes.warning(tr(
                        "{device} can only cycle its inputs, but its input names were lost "
                        "when it was added, so input switching is left out for it. Delete it "
                        "and add it again from the catalogue to get input switching back.",
                        device=spec.get("label"))))
            specs = self.module.lower_devices(
                portable_devices, profile, library=portable_protocols)
            self.module.build_tree(
                specs, work, activities=project.get("activities") or None,
                settings=settings, base_dir=str(scaffold),
                protocol_meta_by_id=project.get("protocol_meta"),
                power_off_all=project.get("power_off_all"),
                power_off_label=project.get("power_off_label"),
                power_off_order=project.get("power_off_order"))

            for asset in project.get("assets", []):
                source = context.root / asset["source"]
                name = paths.plain_file_name(asset["name"])
                if name != asset["name"]:
                    raise ValueError(tr("The picture name {name} is not a plain file name, "
                                        "so the configuration was not built.",
                                        name=repr(asset["name"])))
                target = Path(work) / "userconfig" / "image" / name
                if not source.is_file():
                    raise FileNotFoundError(tr("Project image asset missing: {file}",
                                               file=source))
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            if (Path(work) / "userconfig" / "IrProto.bin").is_file():   # not on the 1100
                context.log(tr("Re-hashing IrProto.bin..."))
            ezhex.rehash(work)
            context.log(tr("Packing -> {file}...", file=output))
            ezhex.pack_standalone(work, output, profile=self._as_sold(profile, settings))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        # the file as the remote's own checks see it, before anyone can write it: the
        # write runs them too, but an exported file was never checked
        artifact = Path(output)
        validate = getattr(self.module, "validate_payload", None)
        if validate is not None and artifact.is_file():
            try:
                validate(ezhex.read(artifact.read_bytes()).payload, profile)
            except ValueError as exc:
                artifact.unlink()
                from ..problems import Fault, say
                raise Fault(say("build.failed_check"),
                            details=f"failed its own check: {exc}") from exc
        return BuildResult(
            artifact=artifact,
            metadata={"contract": "v1-adapter", "backend": profile.backend},
        )
