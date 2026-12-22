"""The authoring GUI, on PyQt6 - or PyQt5 on older systems (see `afterglow.qt`).

Split by concern so no one file grows unmanageable again:

    constants.py        device/activity types, hard-key slots, the remote's button grid
    rf_routing.py       per-device IR output (front IR vs an RF blaster base + port)
    widgets.py          small shared widgets and helpers
    device_wizard.py    add a device; its pages are device_search.py, device_identity.py,
                        device_commands.py, device_inputs.py and device_timing.py
    device_editor.py    edit a device: the same pages, and device_screen.py
    activity_wizard.py  add/edit an activity
    tabs.py             the four main tabs
    app.py              the main window and entry point
"""
from .app import MainWindow, main

__all__ = ["MainWindow", "main"]
