"""Switch the Harmony 900/1000/1100 to Windows' own WinUSB driver, and back.

On Windows 8 and later, selects the generic WinUSB entry from Windows' winusb.inf, as
Device Manager's "Let me pick from a list" does - no driver package or certificate of
ours. Windows 7 has no generic entry, so there Afterglow writes a small INF of its own
pointing the remote at the same WinUSB driver, and `afterglow-winusb.exe` installs it
(see packaging/windows/afterglow-winusb.c); the INF is unsigned, so Windows asks once. Windows treats each
USB port as a new device, so a remote on a new port may need switching again. Needs an
administrator: Afterglow restarts itself elevated with `--usb-driver install|restore`.
"""
from __future__ import annotations

import json
import os
import sys
import shutil
import tempfile
import time

from . import i18n
from .i18n import later, listed, tr, translated

REMOTE_IDS = ("VID_046D&PID_C11F",)       # Harmony 900, 1000 and 1100
WINUSB = "WINUSB"
INSTALL, RESTORE = "install", "restore"
CANCELLED = "cancelled"

_USB_DEVICE_CLASS = "{88BAE032-5A81-49F0-BC3D-A4FF138216D6}"
GENERIC_WINUSB_ID = "USB\\MS_COMP_WINUSB"


def applicable() -> bool:
    # Windows 7 and later. Vista has no build of Afterglow to run in.
    if sys.platform != "win32":
        return False
    return tuple(sys.getwindowsversion()[:2]) >= (6, 1)


def needs_own_inf() -> bool:
    """Windows 7: no generic WinUSB entry in winusb.inf, so Afterglow brings an INF."""
    return applicable() and tuple(sys.getwindowsversion()[:2]) < (6, 2)


# --- Windows 7: Afterglow's own INF -----------------------------------------------------

# The helper deletes only INF files carrying this line, so it must match the one in
# packaging/windows/afterglow-winusb.c exactly.
OWN_INF_MARKER = "; Afterglow WinUSB driver for Logitech Harmony remotes"
# Lets libusb and other WinUSB clients find the remote by interface as well as by device.
_INTERFACE_GUID = "{52BB9CEE-5061-4595-A3AF-DE6448C3046D}"


def own_inf_text() -> str:
    """An INF that binds the remotes to Windows' WinUSB driver, for Windows 7.

    Nothing of ours is installed but this text: the service, `winusb.sys`, comes from
    Windows (`Include`/`Needs` reach into its winusb.inf), and so does the framework
    (KMDF 1.9 is part of Windows 7). `ClassInstall32` creates the "USB devices" class,
    which Windows 8 introduced and Windows 7 does not have.
    """
    models = "\n".join(f"%Remote% = Remote_Install, USB\\{ident}" for ident in REMOTE_IDS)
    return f"""{OWN_INF_MARKER}
; Points the Harmony 900, 1000 and 1100 at Windows' own WinUSB driver. Written by
; Afterglow for Windows 7, which has no generic WinUSB entry to select.

[Version]
Signature = "$Windows NT$"
Class = USBDevice
ClassGuid = {_USB_DEVICE_CLASS}
Provider = %Provider%
DriverVer = 10/15/2026,1.0.0.0

[ClassInstall32]
AddReg = ClassInstall_AddReg

[ClassInstall_AddReg]
HKR,,,,%ClassName%
HKR,,NoInstallClass,,1
HKR,,IconPath,0x10000,"%%SystemRoot%%\\System32\\setupapi.dll,-20"
HKR,,LowerLogoVersion,,5.2

[Manufacturer]
%Provider% = Harmony, NTx86, NTamd64

[Harmony.NTx86]
{models}

[Harmony.NTamd64]
{models}

[Remote_Install]
Include = winusb.inf
Needs = WINUSB.NT

[Remote_Install.Services]
Include = winusb.inf
AddService = WinUSB, 0x00000002, WinUSB_ServiceInstall

[WinUSB_ServiceInstall]
DisplayName = %WinUsbService%
ServiceType = 1
StartType = 3
ErrorControl = 1
ServiceBinary = %12%\\WinUSB.sys

[Remote_Install.Wdf]
KmdfService = WINUSB, WinUSB_Install

[WinUSB_Install]
KmdfLibraryVersion = 1.9

[Remote_Install.HW]
AddReg = Remote_AddReg

[Remote_AddReg]
HKR,,DeviceInterfaceGUIDs,0x10000,"{_INTERFACE_GUID}"

[Strings]
Provider = "Afterglow"
Remote = "Logitech Harmony remote (direct access)"
ClassName = "Universal Serial Bus devices"
WinUsbService = "WinUSB"
"""


def _system_is_64bit() -> bool:
    # A 32-bit process on 64-bit Windows sees x86 in PROCESSOR_ARCHITECTURE; the real
    # one is in PROCESSOR_ARCHITEW6432.
    machine = (os.environ.get("PROCESSOR_ARCHITEW6432")
               or os.environ.get("PROCESSOR_ARCHITECTURE", ""))
    return machine.upper() in ("AMD64", "ARM64", "IA64")


def helper_path() -> str | None:
    """The `afterglow-winusb` build matching the system, or None when it is missing."""
    name = f"afterglow-winusb-{'x64' if _system_is_64bit() else 'x86'}.exe"
    places = [getattr(sys, "_MEIPASS", ""), os.path.dirname(sys.executable)]
    for place in places:
        candidate = os.path.join(place, name) if place else ""
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _run_helper(*arguments: str) -> str:
    import subprocess
    helper = helper_path()
    if helper is None:
        raise DriverError(tr("This copy of Afterglow has no Windows 7 driver installer in it; "
                             "the Windows 7 download has."))
    done = subprocess.run([helper, *arguments], capture_output=True, text=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    said = (done.stdout or done.stderr).strip()
    if done.returncode == 2:
        raise DriverError(tr("Windows was told not to install the driver. To turn direct "
                             "access on, choose \"Install this driver software anyway\" "
                             "when Windows asks."))
    if done.returncode:
        from .problems import say
        raise DriverError(say("driver.installer_failed"),
                          details=f"installer exit {done.returncode}: {said}")
    return said


def _switch_with_own_inf(action: str) -> bool:
    """Windows 7. True if something was changed."""
    found = remotes()
    if action == INSTALL:
        if not any(remote["service"].upper() != WINUSB for remote in found):
            return False
        # the helper copies the .inf into Windows' driver store and has finished with it
        # when it returns, so the folder goes then (one was left per install)
        folder = tempfile.mkdtemp(prefix="afterglow-winusb-")
        try:
            inf = os.path.join(folder, "afterglow-harmony.inf")
            with open(inf, "w", encoding="ascii", newline="\r\n") as stream:
                stream.write(own_inf_text())
            for ident in REMOTE_IDS:
                _run_helper("install", inf, f"USB\\{ident}")
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return True
    if not any(remote["service"].upper() == WINUSB for remote in found):
        return False
    for ident in REMOTE_IDS:
        _run_helper("remove", f"USB\\{ident}")
    return True


# --- SetupAPI ---------------------------------------------------------------------------

def _api():
    """SetupAPI structures and functions, bound on first use (Windows only)."""
    import ctypes
    from ctypes import wintypes

    # setupapi.h packs its structures to 1 byte on 32-bit Windows and 8 on 64-bit. With
    # natural alignment SP_DRVINFO_DATA_V2_W comes out 4 bytes too long on 32-bit, its
    # `cbSize` is refused, and no driver is ever listed.
    pack = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class DEVINFO(ctypes.Structure):
        _pack_ = pack                       # SP_DEVINFO_DATA
        _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", GUID),
                    ("DevInst", wintypes.DWORD), ("Reserved", ctypes.c_size_t)]

    class INSTALL_PARAMS(ctypes.Structure):
        _pack_ = pack                # SP_DEVINSTALL_PARAMS_W
        _fields_ = [("cbSize", wintypes.DWORD), ("Flags", wintypes.DWORD),
                    ("FlagsEx", wintypes.DWORD), ("hwndParent", wintypes.HWND),
                    ("InstallMsgHandler", ctypes.c_void_p),
                    ("InstallMsgHandlerContext", ctypes.c_void_p),
                    ("FileQueue", ctypes.c_void_p), ("ClassInstallReserved", ctypes.c_size_t),
                    ("Reserved", wintypes.DWORD), ("DriverPath", wintypes.WCHAR * 260)]

    class DRVINFO(ctypes.Structure):
        _pack_ = pack                       # SP_DRVINFO_DATA_V2_W
        _fields_ = [("cbSize", wintypes.DWORD), ("DriverType", wintypes.DWORD),
                    ("Reserved", ctypes.c_size_t), ("Description", wintypes.WCHAR * 256),
                    ("MfgName", wintypes.WCHAR * 256), ("ProviderName", wintypes.WCHAR * 256),
                    ("DriverDate", wintypes.FILETIME), ("DriverVersion", ctypes.c_ulonglong)]

    class DRVDETAIL(ctypes.Structure):                     # SP_DRVINFO_DETAIL_DATA_W
        _pack_ = pack
        _fields_ = [("cbSize", wintypes.DWORD), ("InfDate", wintypes.FILETIME),
                    ("CompatIDsOffset", wintypes.DWORD), ("CompatIDsLength", wintypes.DWORD),
                    ("Reserved", ctypes.c_size_t), ("SectionName", wintypes.WCHAR * 256),
                    ("InfFileName", wintypes.WCHAR * 260),
                    ("DrvDescription", wintypes.WCHAR * 256),
                    ("HardwareID", wintypes.WCHAR * 1)]

    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    newdev = ctypes.WinDLL("newdev", use_last_error=True)
    cfgmgr = ctypes.WinDLL("cfgmgr32")
    P = ctypes.POINTER
    HDEVINFO = ctypes.c_void_p
    for function, restype, argtypes in (
        (setupapi.SetupDiGetClassDevsW, HDEVINFO,
         [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]),
        (setupapi.SetupDiDestroyDeviceInfoList, wintypes.BOOL, [HDEVINFO]),
        (setupapi.SetupDiCreateDeviceInfoList, HDEVINFO, [P(GUID), wintypes.HWND]),
        (setupapi.SetupDiGetDriverInfoDetailW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), P(DRVINFO), ctypes.c_void_p, wintypes.DWORD,
          P(wintypes.DWORD)]),
        (setupapi.SetupDiEnumDeviceInfo, wintypes.BOOL,
         [HDEVINFO, wintypes.DWORD, P(DEVINFO)]),
        (setupapi.SetupDiGetDeviceInstanceIdW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), wintypes.LPWSTR, wintypes.DWORD, P(wintypes.DWORD)]),
        (setupapi.SetupDiGetDeviceRegistryPropertyW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), wintypes.DWORD, P(wintypes.DWORD), ctypes.c_void_p,
          wintypes.DWORD, P(wintypes.DWORD)]),
        (setupapi.SetupDiSetDeviceRegistryPropertyW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]),
        (setupapi.SetupDiGetDeviceInstallParamsW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), P(INSTALL_PARAMS)]),
        (setupapi.SetupDiSetDeviceInstallParamsW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), P(INSTALL_PARAMS)]),
        (setupapi.SetupDiBuildDriverInfoList, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), wintypes.DWORD]),
        (setupapi.SetupDiEnumDriverInfoW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), wintypes.DWORD, wintypes.DWORD, P(DRVINFO)]),
        (setupapi.SetupDiSetSelectedDriverW, wintypes.BOOL,
         [HDEVINFO, P(DEVINFO), P(DRVINFO)]),
        (setupapi.SetupDiCallClassInstaller, wintypes.BOOL,
         [wintypes.DWORD, HDEVINFO, P(DEVINFO)]),
        (newdev.DiInstallDevice, wintypes.BOOL,
         [wintypes.HWND, HDEVINFO, P(DEVINFO), P(DRVINFO), wintypes.DWORD,
          P(wintypes.BOOL)]),
        (cfgmgr.CM_Locate_DevNodeW, wintypes.DWORD,
         [P(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]),
        (cfgmgr.CM_Reenumerate_DevNode, wintypes.DWORD, [wintypes.DWORD, wintypes.ULONG]),
        (cfgmgr.CM_Get_DevNode_Status, wintypes.DWORD,
         [P(wintypes.ULONG), P(wintypes.ULONG), wintypes.DWORD, wintypes.ULONG]),
    ):
        function.restype = restype
        function.argtypes = argtypes

    class Api:
        pass
    api = Api()
    api.ctypes, api.wintypes = ctypes, wintypes
    api.GUID, api.DEVINFO, api.INSTALL_PARAMS, api.DRVINFO, api.DRVDETAIL = (
        GUID, DEVINFO, INSTALL_PARAMS, DRVINFO, DRVDETAIL)
    api.setupapi, api.newdev, api.cfgmgr = setupapi, newdev, cfgmgr
    return api


DIGCF_PRESENT, DIGCF_ALLCLASSES = 0x2, 0x4
SPDRP_SERVICE, SPDRP_CLASSGUID = 0x4, 0x8
SPDIT_CLASSDRIVER = 1
DI_ENUMSINGLEINF = 0x10000
DI_FLAGSEX_ALLOWEXCLUDEDDRVS = 0x800
DIF_REMOVE = 0x5
INVALID_HANDLE = 2 ** (8 * __import__("struct").calcsize("P")) - 1


class DriverError(RuntimeError):
    """A change of the remote's driver that did not happen, said for the person;
    `details` is Windows' own code or text, for the log."""

    def __init__(self, message: str = "", details: str = ""):
        super().__init__(message)
        self.details = details


def _failed(step: str, ctypes) -> DriverError:
    """What went wrong, for the person: permission refused is theirs to give; any other
    code is most likely Afterglow's doing, and the code goes with the report."""
    code = ctypes.get_last_error()
    if code == 5:                                              # ERROR_ACCESS_DENIED
        return DriverError(tr("Windows refused permission. Try again and accept the "
                              "administrator prompt."))
    from .problems import say
    return DriverError(say("driver.windows_failed", step=translated(step)),
                       details=f"Windows error {code} trying to {step}")


def _each_remote(api):
    """Yield `(device_set, devinfo, instance_id)` for each remote plugged in."""
    ctypes = api.ctypes
    handle = api.setupapi.SetupDiGetClassDevsW(None, "USB", None,
                                               DIGCF_PRESENT | DIGCF_ALLCLASSES)
    if not handle or handle == INVALID_HANDLE:
        # tr: such a step is put into "Windows could not {step}, so the remote's connection
        # was not changed"
        raise _failed(later("list the USB devices"), ctypes)
    try:
        index = 0
        while True:
            dev = api.DEVINFO()
            dev.cbSize = ctypes.sizeof(dev)
            if not api.setupapi.SetupDiEnumDeviceInfo(handle, index, ctypes.byref(dev)):
                return
            index += 1
            buffer = ctypes.create_unicode_buffer(512)
            if not api.setupapi.SetupDiGetDeviceInstanceIdW(
                    handle, ctypes.byref(dev), buffer, 512, None):
                continue
            if any(ident in buffer.value.upper() for ident in REMOTE_IDS):
                yield handle, dev, buffer.value
    finally:
        api.setupapi.SetupDiDestroyDeviceInfoList(handle)


def _service(api, handle, dev) -> str:
    ctypes = api.ctypes
    buffer = ctypes.create_unicode_buffer(256)
    if api.setupapi.SetupDiGetDeviceRegistryPropertyW(
            handle, ctypes.byref(dev), SPDRP_SERVICE, None, buffer,
            ctypes.sizeof(buffer), None):
        return buffer.value
    return ""


def _started(api, dev) -> bool:
    status, problem = api.wintypes.ULONG(), api.wintypes.ULONG()
    if api.cfgmgr.CM_Get_DevNode_Status(api.ctypes.byref(status), api.ctypes.byref(problem),
                                        dev.DevInst, 0):
        return False
    return bool(status.value & 0x8) and not problem.value      # DN_STARTED, no problem


def remotes() -> list[dict]:
    """Each remote plugged in: `{"id", "service", "started"}`. No elevation needed."""
    if not applicable():
        return []
    api = _api()
    return [{"id": ident, "service": _service(api, handle, dev),
             "started": _started(api, dev)}
            for handle, dev, ident in _each_remote(api)]


def needs_switch(found=None) -> bool:
    """Whether a remote is plugged in that is not on WinUSB yet."""
    found = remotes() if found is None else found
    return any(remote["service"].upper() != WINUSB for remote in found)


LOGITECH = later("Logitech's driver")


def describe(remote: dict) -> str:
    """How the remote is connected, in words for the user."""
    return translated(connection(remote))


def connection(remote: dict) -> str:
    """How the remote is connected, in words for the user."""
    service = remote["service"].upper()
    if service == WINUSB:
        return later("direct access")
    if "USBLAN" in service:
        return LOGITECH
    return later("another driver") if service else later("no driver")


def _bind(api, handle, dev, ident) -> None:
    ctypes = api.ctypes
    # Device Manager's list is per class, and a remote with no driver has no class.
    klass = (_USB_DEVICE_CLASS + "\0").encode("utf-16-le")
    if not api.setupapi.SetupDiSetDeviceRegistryPropertyW(
            handle, ctypes.byref(dev), SPDRP_CLASSGUID, klass, len(klass)):
        raise _failed(later("prepare the remote"), ctypes)
    import uuid
    guid = uuid.UUID(_USB_DEVICE_CLASS)
    dev.ClassGuid = api.GUID.from_buffer_copy(guid.bytes_le)

    driver = _generic_winusb(api, handle, dev)
    if not api.setupapi.SetupDiSetSelectedDriverW(handle, ctypes.byref(dev),
                                                  ctypes.byref(driver)):
        raise _failed(later("switch the remote"), ctypes)
    reboot = api.wintypes.BOOL()
    if not api.newdev.DiInstallDevice(None, handle, ctypes.byref(dev), ctypes.byref(driver),
                                      0, ctypes.byref(reboot)):
        raise _failed(later("switch the remote"), ctypes)


def _hardware_ids(api, handle, dev, driver) -> list[str]:
    """The hardware and compatible IDs a driver entry installs on."""
    ctypes = api.ctypes
    size = 8192
    buffer = ctypes.create_string_buffer(size)
    detail = api.DRVDETAIL.from_buffer(buffer)
    detail.cbSize = ctypes.sizeof(api.DRVDETAIL)
    if not api.setupapi.SetupDiGetDriverInfoDetailW(
            handle, dev, ctypes.byref(driver), buffer, size, None):
        return []
    start = api.DRVDETAIL.HardwareID.offset
    text = buffer.raw[start:].decode("utf-16-le", "replace")
    return [part for part in text.split("\0\0", 1)[0].split("\0") if part]


def _generic_winusb(api, handle, dev):
    """Windows' generic WinUSB entry from winusb.inf, as `SP_DRVINFO_DATA`.

    Found by its hardware ID, `USB\\MS_COMP_WINUSB`. Its name is no use: it was matched
    as "WinUsb Device", which Windows translates, and which Windows 11 does not use, so
    direct access said "not found" on every Windows 11 and every non-English Windows.
    `dev` may be None, for the class list of a device set with no device in it.
    """
    ctypes = api.ctypes
    target = ctypes.byref(dev) if dev is not None else None
    params = api.INSTALL_PARAMS()
    params.cbSize = ctypes.sizeof(params)
    if not api.setupapi.SetupDiGetDeviceInstallParamsW(handle, target,
                                                       ctypes.byref(params)):
        raise _failed(later("prepare the remote"), ctypes)
    params.Flags |= DI_ENUMSINGLEINF
    params.FlagsEx |= DI_FLAGSEX_ALLOWEXCLUDEDDRVS
    params.DriverPath = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "INF",
                                     "winusb.inf")
    if not api.setupapi.SetupDiSetDeviceInstallParamsW(handle, target,
                                                       ctypes.byref(params)):
        raise _failed(later("prepare the remote"), ctypes)
    if not api.setupapi.SetupDiBuildDriverInfoList(handle, target, SPDIT_CLASSDRIVER):
        raise _failed(later("find its own USB driver"), ctypes)

    seen = []
    index = 0
    while True:
        driver = api.DRVINFO()
        driver.cbSize = ctypes.sizeof(driver)
        if not api.setupapi.SetupDiEnumDriverInfoW(handle, target, SPDIT_CLASSDRIVER,
                                                   index, ctypes.byref(driver)):
            break
        index += 1
        ids = _hardware_ids(api, handle, target, driver)
        if any(ident.upper() == GENERIC_WINUSB_ID for ident in ids):
            return driver
        seen.append(f"{driver.Description} ({', '.join(ids) or 'no IDs'})")
    # Said in full, so a report from a Windows nobody here has can be acted on.
    listed = "; ".join(seen) if seen else f"nothing (error {ctypes.get_last_error()})"
    import logging
    logging.getLogger(__name__).warning("winusb.inf offered: %s", listed)
    from .problems import REPORT
    raise DriverError(tr("Windows' own USB driver (WinUSB) could not be found on this PC, so "
                         "direct access cannot be turned on. Use Logitech's driver instead "
                         "(Help > Connecting a Remote).") + f" {translated(REPORT)}")


def generic_driver_check() -> int:
    """`--driver-check`: find the generic WinUSB entry with no remote plugged in.

    Runs the same lookup direct access does, on a device set with nothing in it, so a
    build can be checked on a machine with no remote - CI's Windows runners are Windows
    Server 2025, which is Windows 11 underneath.
    """
    if sys.platform != "win32":
        print("driver-check: not Windows")
        return 0
    import uuid
    api = _api()
    ctypes = api.ctypes
    klass = api.GUID.from_buffer_copy(uuid.UUID(_USB_DEVICE_CLASS).bytes_le)
    handle = api.setupapi.SetupDiCreateDeviceInfoList(ctypes.byref(klass), None)
    if not handle or handle == INVALID_HANDLE:
        print(f"driver-check: no device set (error {ctypes.get_last_error()})")
        return 1
    try:
        driver = _generic_winusb(api, handle, None)
    except DriverError as exc:
        print(f"driver-check FAILED: {exc}")
        return 1
    finally:
        api.setupapi.SetupDiDestroyDeviceInfoList(handle)
    print(f"driver-check OK: {driver.Description!r} from {driver.ProviderName!r}")
    return 0


def _remove(api, handle, dev, ident) -> None:
    if not api.setupapi.SetupDiCallClassInstaller(DIF_REMOVE, handle, api.ctypes.byref(dev)):
        raise _failed(later("switch the remote back"), api.ctypes)


def _rescan(api) -> None:
    root = api.wintypes.DWORD()
    if not api.cfgmgr.CM_Locate_DevNodeW(api.ctypes.byref(root), None, 0):
        api.cfgmgr.CM_Reenumerate_DevNode(root.value, 0)


def _settle(want_winusb: bool, seconds: float = 15.0) -> list[dict]:
    """Wait for the remotes to restart on the driver asked for."""
    deadline = time.monotonic() + seconds
    while True:
        found = remotes()
        ready = found and all(
            remote["started"] and (remote["service"].upper() == WINUSB) == want_winusb
            for remote in found)
        if ready or time.monotonic() > deadline:
            return found
        time.sleep(0.5)


def switch(action: str) -> str:
    """`install` or `restore` for each remote plugged in. Needs an administrator."""
    if not applicable():
        raise DriverError(tr("Only Windows has a driver to switch."))
    if needs_own_inf():
        if not _switch_with_own_inf(action):
            return _nothing_changed()
        return _changed(action)
    api = _api()
    done = []
    for handle, dev, ident in _each_remote(api):
        on_winusb = _service(api, handle, dev).upper() == WINUSB
        if action == INSTALL and not on_winusb:
            _bind(api, handle, dev, ident)
            done.append(ident)
        elif action == RESTORE and on_winusb:
            _remove(api, handle, dev, ident)
            done.append(ident)
    if action == RESTORE and done:
        _rescan(api)
    if not done:
        return _nothing_changed()
    return _changed(action)


def _nothing_changed() -> str:
    return tr("Nothing needed changing.") if remotes() else \
        tr("No Harmony 900, 1000 or 1100 is plugged in.")


def _changed(action: str) -> str:
    """What the remotes use once they have restarted."""
    found = _settle(want_winusb=action == INSTALL)
    if not found:
        return tr("The remote is not plugged in, so Afterglow could not see which driver it uses.")
    # tr: {how} is "direct access", "Logitech's driver" and the like
    return tr("The remote now uses {how}.", how=listed(
        sorted({describe(remote) for remote in found})))


# --- elevation --------------------------------------------------------------------------

def _relaunch_command() -> tuple[str, str]:
    """This program as `(executable, parameters)` for ShellExecute."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    source = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # An elevated process does not inherit PYTHONPATH.
    code = (f"import sys; sys.path.insert(0, {source!r}); "
            f"from afterglow.windows_driver import main; raise SystemExit(main())")
    return sys.executable, f'-c "{code}"'


def _log_details(details: str) -> None:
    """Windows' own words for a driver change that failed: the log, not the message."""
    import logging
    logging.getLogger("afterglow").warning("remote driver: %s", details)


def run_elevated(action: str) -> tuple[bool, str]:
    """Do `action` elevated. `(ok, message)`; `(False, CANCELLED)` if declined."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
                    ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFO)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    fd, result_path = tempfile.mkstemp(prefix="afterglow-usb-driver-", suffix=".json")
    os.close(fd)
    executable, parameters = _relaunch_command()
    parameters = f'{parameters} --usb-driver {action} --result "{result_path}"'.strip()
    language = i18n.source()
    if language is not None:                     # it answers in the window's language
        parameters += f' --language "{language}"'
    info = SHELLEXECUTEINFO()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40 | 0x400                    # NOCLOSEPROCESS | FLAG_NO_UI
    info.lpVerb = "runas"
    info.lpFile = executable
    info.lpParameters = parameters
    info.nShow = 0                               # SW_HIDE
    try:
        if not shell32.ShellExecuteExW(ctypes.byref(info)):
            error = ctypes.get_last_error()
            if error == 1223:                    # ERROR_CANCELLED: the prompt said no
                return False, CANCELLED
            _log_details(f"ShellExecuteEx error {error}")
            from .problems import say
            return False, say("driver.not_started")
        kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        kernel32.CloseHandle(info.hProcess)
        try:
            with open(result_path, encoding="utf-8") as stream:
                result = json.load(stream)
        except (OSError, ValueError):
            from .problems import say
            result = {"ok": False, "message": say("driver.no_result"),
                      "details": f"the elevated helper left no result (exit {code.value})"}
        if result.get("details"):
            _log_details(str(result["details"]))
        return bool(result.get("ok")), str(result.get("message", ""))
    finally:
        try:
            os.remove(result_path)
        except OSError:
            pass


def main(argv=None) -> int:
    """The elevated half: `--usb-driver install|restore|keep-awake|allow-sleep
    [--result FILE] [--language CATALOGUE]`."""
    argv = sys.argv[1:] if argv is None else argv
    action = argv[argv.index("--usb-driver") + 1] if "--usb-driver" in argv else ""
    result_path = argv[argv.index("--result") + 1] if "--result" in argv else None
    if "--language" in argv:
        i18n.use(i18n.read(argv[argv.index("--language") + 1]))
    from . import windows_awake
    if action in windows_awake.ACTIONS:
        # The other change that needs an administrator, through the same door.
        try:
            result = {"ok": True, "message": windows_awake.apply(action)}
        except windows_awake.AwakeError as exc:
            result = {"ok": False, "message": str(exc)}
        except Exception as exc:                                   # noqa: BLE001
            result = {"ok": False, "message": f"{type(exc).__name__}: {exc}"}
    elif action not in (INSTALL, RESTORE):
        result = {"ok": False, "message": f"unknown action {action!r}"}
    else:
        try:
            result = {"ok": True, "message": switch(action)}
        except DriverError as exc:
            result = {"ok": False, "message": str(exc), "details": exc.details}
        except Exception as exc:                                   # noqa: BLE001
            from .problems import say
            result = {"ok": False, "message": say("driver.helper_fault"),
                      "details": f"{type(exc).__name__}: {exc}"}
    if result_path:
        with open(result_path, "w", encoding="utf-8") as stream:
            json.dump(result, stream)
    else:
        print(result["message"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
