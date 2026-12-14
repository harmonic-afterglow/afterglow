"""Help > Save a Problem Report: one zip with the log, libconcord's part of it, what this
Afterglow and the remote last connected are, and the project only when ticked. Nothing
personal by default: no folder, no account name; plain ASCII."""
from __future__ import annotations

import getpass
import json
import zipfile

import projects
from afterglow import problem_report

HOME = "/home/someone/Documents/Afterglow"
LOG = (f"2026-12-11 10:00:00,000 INFO Afterglow 0.3.0b8 on linux, Python 3.13\n"
       f"2026-12-11 10:00:01,000 INFO Opened {HOME}/Projects/Living room.json\n"
       f"2026-12-11 10:00:02,000 INFO libconcord calls, session:\n"
       f"    init_concord() -> 0\n"
       f"    read_and_parse_file('tv.ezhex', 1) -> 0\n"
       f"2026-12-11 10:00:02,100 INFO libconcord, session:\n"
       f"    init_concord: connected\n"
       f"2026-12-11 10:00:03,000 WARNING C:\\Users\\someone\\Documents\\dump.ezhex: "
       f"caf\u00e9 not read\n")
IDENTITY = {"model": "Harmony 900", "skin": 61, "arch": 15, "firmware": "5.17",
            "board": "1.4.0", "mfg": "Logitech", "codename": "", "config_used": 1,
            "config_total": 2}


def _write(tmp_path, project=None):
    log = tmp_path / "afterglow.log"
    log.write_text(LOG, encoding="utf-8")
    target = problem_report.write(tmp_path / "report.zip", log_paths=[log],
                                  project=project, identity=IDENTITY)
    return zipfile.ZipFile(target)


def test_a_report_holds_the_log_libconcord_and_what_this_is(tmp_path):
    report = _write(tmp_path)
    assert sorted(report.namelist()) == ["about.txt", "afterglow.log", "libconcord.txt"]
    about = report.read("about.txt").decode("ascii")
    assert about.startswith("Afterglow ")
    assert "Remote last connected: model Harmony 900 - skin 61 - arch 15 - " \
           "firmware 5.17 - board 1.4.0" in about
    libconcord = report.read("libconcord.txt").decode("ascii")
    assert "libconcord calls, session:" in libconcord
    assert "    init_concord: connected" in libconcord
    assert "Opened" not in libconcord


def test_nothing_personal_by_default(tmp_path):
    report = _write(tmp_path)
    for name in report.namelist():
        text = report.read(name).decode("ascii")          # plain ASCII throughout
        assert "someone" not in text and "/home/" not in text and "Users" not in text
        assert getpass.getuser() not in text or len(getpass.getuser()) <= 2
    log = report.read("afterglow.log").decode("ascii")
    assert "Opened Living room.json" in log and "dump.ezhex: caf? not read" in log


def test_a_project_goes_with_it_only_when_ticked_and_without_its_owner(tmp_path):
    project = projects.project_for("harmony-900")
    project["settings"].update(first_name="Ann", last_name="Owner",
                               out_file=f"{HOME}/Generated/tv.ezhex",
                               rf={"receivers": [{"mac": "00:11:22:33:44:55",
                                                  "label": "1"}], "assign": {}})
    project["assets"] = [{"name": "logo.png", "source": f"{HOME}/Logos/logo.png"}]
    report = _write(tmp_path, project)
    carried = json.loads(report.read("project.json"))
    assert "first_name" not in carried["settings"] and "last_name" not in carried["settings"]
    assert carried["settings"]["out_file"] == "tv.ezhex"
    assert carried["assets"][0]["source"] == "logo.png"
    assert carried["settings"]["rf"]["receivers"][0]["mac"] == "xx:xx:xx:xx:xx:xx"
    assert [d["label"] for d in carried["devices"]] == \
        [d["label"] for d in project["devices"]]
    assert "Project: 3 devices - 3 activities" in report.read("about.txt").decode()


def test_the_window_asks_and_leaves_the_project_out_unless_ticked(qapp_or_skip, tmp_path,
                                                                 monkeypatch):
    from afterglow import applog
    from afterglow.gui import problem_report as dialog
    from afterglow.qt.QtWidgets import QFileDialog, QMessageBox
    log = applog.path()
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(LOG, encoding="utf-8")
    target = tmp_path / "saved"
    asked = {}

    def exec_(box):
        asked["ticked"] = box.include_project.isChecked()
        asked["text"] = box.include_project.text()
        return 1
    monkeypatch.setattr(dialog.ProblemReportDialog, "exec", exec_)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(target), "")))
    said = []
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda parent, title, text: said.append(text)))
    saved = dialog.save_problem_report(None, projects.project_for("harmony-900"))
    assert asked["ticked"] is False and asked["text"].isascii()
    assert saved == tmp_path / "saved.zip"
    assert "project.json" not in zipfile.ZipFile(saved).namelist()
    assert said == ["Saved saved.zip - attach it to your report."]
