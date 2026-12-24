# PyInstaller build spec.
#
#     pip install pyinstaller
#     pyinstaller packaging/afterglow.spec
#
# Two things about this project make a naive `pyinstaller afterglow.py` produce an
# executable that starts and can do nothing at all.
#
# ## The registries are deliberately dynamic
#
# `afterglow.backends` and `afterglow.payloads` discover their members with
# `pkgutil.iter_modules` and load them with `import_module`, so a remote or a container
# format can be deleted from the source tree and everything else keeps working - there is
# a test for exactly that (`tests/test_removability.py`). Nothing imports
# `backends.harmony_pk.backend` or `payloads.pk` by name.
#
# PyInstaller finds modules by reading `import` statements. It therefore bundles neither,
# and `iter_modules` has no directory to walk inside a one-file archive, so the frozen
# application ends up with **no backends and no payloads**: it cannot open an `.ezhex` and
# cannot build one. `hiddenimports` below is the whole fix, and it has to be extended when
# a backend or payload is added. Keeping the list here rather than importing the modules
# in `__init__` preserves the removability property in the source tree.
#
# ## The shipped data is found by looking, not by counting
#
# `paths.root()` walks up from the package looking for a directory that holds `library`,
# `scaffolds` and `icons`. In a frozen build it asks the bundler first (`sys._MEIPASS`),
# so those three have to arrive together and keep their names.
#
# Note what is *not* here: protocol definitions. The application ships none. Every
# protocol comes from the IrProto blocks of the configuration being imported, or is
# generated from an archive record.
import os
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT = Path(SPECPATH).parent          # noqa: F821 - PyInstaller injects SPECPATH
PACKAGE = PROJECT / "src" / "afterglow"

hiddenimports = [
    # Every backend and payload, because the registries load them by name at runtime.
    *collect_submodules("afterglow.backends"),
    *collect_submodules("afterglow.payloads"),
]
# Empty when `afterglow` resolves to something other than the package - the launcher
# script, if the checkout is first on sys.path - and the bundle then starts and can open
# nothing. Stop here rather than at the self-check.
if not any(name.startswith("afterglow.backends.") for name in hiddenimports) or not any(
        name.startswith("afterglow.payloads.") for name in hiddenimports):
    raise SystemExit("no backends or payloads found to bundle; is `afterglow` the package?")

datas = [
    (str(PACKAGE / "library"), "afterglow/library"),
    (str(PACKAGE / "scaffolds"), "afterglow/scaffolds"),
    (str(PACKAGE / "icons"), "afterglow/icons"),
    (str(PACKAGE / "branding"), "afterglow/branding"),
    (str(PACKAGE / "symbols"), "afterglow/symbols"),
    # The Linux USB-RNDIS helper, its udev rule and the rule installer. `paths` copies
    # the set out to the user's own folder on demand, because a script that needs `sudo`
    # cannot usefully live in a mode-700 extraction directory that vanishes on exit.
    (str(PACKAGE / "linux"), "afterglow/linux"),
]
# Each backend's translations, found rather than named, so removing a backend removes them.
datas += [(str(locale), f"afterglow/backends/{locale.parent.name}/locale")
          for locale in sorted((PACKAGE / "backends").glob("*/locale")) if locale.is_dir()]
datas += [(str(PACKAGE / "locale"), "afterglow/locale")]      # the window's own words
# A backend family's shared modules (backends/_gspm/shared/) are source its members run
# in their own packages (`share()`), never imported, so the analysis does not see them:
# they ship as files. Found rather than named, as the locales are.
datas += [(str(shared), f"afterglow/backends/{shared.parent.name}/shared")
          for shared in sorted((PACKAGE / "backends").glob("_*/shared")) if shared.is_dir()]

# ## libconcord
#
# Reaching the remote needs libconcord, loaded by name through `ctypes` - which
# PyInstaller cannot see, so it is never bundled by accident. `concord._load()` looks in
# `sys._MEIPASS` first, so a copy placed here is found.
#
# **Whether to bundle it is a per-platform judgement, not a default.**
#
# On Linux it links against 35 shared libraries: libzip, libcurl - and through it OpenSSL,
# krb5, nghttp2/3, ngtcp2, brotli, libssh2, libidn2, libpsl - plus libhidapi, libusb and
# **libudev**. PyInstaller would follow and bundle that whole closure. Two of them make
# that a bad trade: libudev talks to the host's running udev and a mismatched copy breaks
# the USB enumeration this exists to do, and OpenSSL shipped inside an application is a
# security-update problem the distribution otherwise solves. Ask for the distribution or
# AUR package instead; `concord.NotAvailable` already explains how, and everything except
# reading and writing the remote works without it.
#
# On Windows there is no package manager to defer to, so bundling `libconcord-6.dll` and
# its MinGW dependencies is the only practical route. On macOS the same, and more: the
# remote is only reachable there with Afterglow's own libconcord (the USB link), which no
# package manager has. PyInstaller rewrites its libusb/hidapi/libzip references to the
# copies it bundles.
#
# Set `AFTERGLOW_BUNDLE_LIBCONCORD` to the library file to include it.
#
# `AFTERGLOW_BUNDLE_EXTRA` names more libraries, separated by the path separator, that
# PyInstaller leaves out of the closure as "the system's" when not every system has them.
# The Linux bundle's libcurl reaches Heimdal Kerberos, which needs `libcrypt.so.1`;
# PyInstaller counts libcrypt as part of glibc, but distributions that moved to libxcrypt
# ship only `libcrypt.so.2` (Arch without libxcrypt-compat), and libconcord then failed
# to load there (packaging/linux/build-bundle.sh).
binaries = []
_libconcord = os.environ.get("AFTERGLOW_BUNDLE_LIBCONCORD")
if _libconcord:
    source = Path(_libconcord).expanduser().resolve()
    if not source.is_file():
        raise SystemExit(f"AFTERGLOW_BUNDLE_LIBCONCORD is not a file: {source}")
    binaries.append((str(source), "."))
# Each is bundled under the name it is given, which has to be the SONAME its dependants
# ask for - the build copies `libcrypt.so.1` out of its symlink under that name.
for _extra in filter(None, os.environ.get("AFTERGLOW_BUNDLE_EXTRA", "").split(os.pathsep)):
    source = Path(_extra).expanduser()
    if not source.is_file():
        raise SystemExit(f"AFTERGLOW_BUNDLE_EXTRA names no file: {source}")
    binaries.append((str(source), "."))

# ## The Universal C runtime, for Windows 7
#
# Python 3.5+ and everything built with current Visual C++ need the Universal CRT, which
# Windows 10 and later carry and Windows 7 only has after update KB2999226. The legacy
# Windows build points `AFTERGLOW_BUNDLE_UCRT` at the redistributable DLLs in the
# Windows SDK; Microsoft supports shipping them beside the application this way, and on
# Windows 10 and later the system's own copy is used regardless.
_ucrt = os.environ.get("AFTERGLOW_BUNDLE_UCRT")
if _ucrt:
    found = sorted(Path(_ucrt).glob("*.dll"))
    if not any(dll.name.lower() == "ucrtbase.dll" for dll in found):
        raise SystemExit(f"AFTERGLOW_BUNDLE_UCRT holds no ucrtbase.dll: {_ucrt}")
    binaries += [(str(dll), ".") for dll in found]

# The Windows 7 direct-access installer, in both architectures (see
# packaging/windows/afterglow-winusb.c). The legacy Windows build sets
# `AFTERGLOW_BUNDLE_HELPERS` to the folder the cross-build left them in.
_helpers = os.environ.get("AFTERGLOW_BUNDLE_HELPERS")
if _helpers:
    found = sorted(Path(_helpers).glob("afterglow-winusb-*.exe"))
    if len(found) != 2:
        raise SystemExit(f"AFTERGLOW_BUNDLE_HELPERS should hold both helpers: {found}")
    binaries += [(str(helper), ".") for helper in found]

analysis = Analysis(                      # noqa: F821
    # NOT `afterglow.py`: PyInstaller puts the entry script in the extraction
    # directory and on `sys.path`, where a script named after the package shadows it -
    # `from afterglow import backends` then fails with "cannot import name".
    [str(PROJECT / "packaging" / "main.py")],
    pathex=[str(PROJECT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # The archive converter and the probe analyser are developer tools, not part of the
    # application, and pulling their dependencies in would grow the bundle for nothing.
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)                  # noqa: F821

# Every native file going into the bundle, one source path per line, for the checks
# that read them before release: a one-file executable cannot be inspected afterwards.
if os.environ.get("AFTERGLOW_BINARIES_LIST"):
    Path(os.environ["AFTERGLOW_BINARIES_LIST"]).write_text(
        "".join(f"{entry[1]}\n" for entry in analysis.binaries))

if sys.platform.startswith("linux"):
    # ## Linux: a folder, wrapped as an AppImage
    #
    # A one-folder build, which packaging/linux/build-appimage.sh puts in an AppDir and
    # packs. The AppImage is mounted where it is, not unpacked on every start as a
    # one-file executable was, and it carries a menu entry and an icon.
    exe = EXE(                            # noqa: F821
        pyz,
        analysis.scripts,
        [],
        exclude_binaries=True,
        name="afterglow",
        debug=False,
        strip=False,
        upx=False,
        console=False,
    )
    collected = COLLECT(                  # noqa: F821
        exe,
        analysis.binaries,
        analysis.datas,
        strip=False,
        upx=False,
        name="afterglow",
    )
elif sys.platform != "darwin":
    exe = EXE(                            # noqa: F821
        pyz,
        analysis.scripts,
        analysis.binaries,
        analysis.datas,
        [],
        name="afterglow",
        debug=False,
        strip=False,
        upx=False,
        console=False,
        # The executable's own icon, as Explorer and the taskbar show it. Separate from
        # the window icon the application sets at runtime: this one is read from the file
        # on disk, before any of our code runs. PyInstaller ignores it off Windows.
        icon=str(PACKAGE / "branding" / "afterglow.ico"),
    )
else:
    # ## macOS: an application bundle
    #
    # A one-file executable inside an .app is deprecated for windowed apps - it
    # re-extracts itself on every launch, which Gatekeeper treats as new code each time -
    # so this is a one-folder build wrapped as `Afterglow.app`. The data and libconcord
    # land in Contents/Frameworks (sys._MEIPASS), where `paths.root()` and
    # `concord._bundled_candidates()` already look.
    #
    # The icon is the macOS design from Icon Composer (packaging/macos/afterglow.icon),
    # when packaging/macos/app-icon.sh has compiled it into AFTERGLOW_MACOS_APP_ICON:
    # Assets.car for macOS 26 and later, named by CFBundleIconName, and afterglow.icns
    # for older systems. Assets.car rides in as data, which PyInstaller places in
    # Contents/Resources before it signs, so nothing is signed twice. Without that
    # folder (a build on a Mac without Xcode 26) PyInstaller converts the .ico (Pillow,
    # from the `gui` extra), and macOS 26 shows it in a grey frame.
    icon = str(PACKAGE / "branding" / "afterglow.ico")
    icon_plist = {}
    app_datas = analysis.datas
    compiled_icon = os.environ.get("AFTERGLOW_MACOS_APP_ICON")
    if compiled_icon:
        compiled_icon = Path(compiled_icon)
        icon = str(compiled_icon / "afterglow.icns")
        app_datas = analysis.datas + [("Assets.car", str(compiled_icon / "Assets.car"), "DATA")]
        icon_plist = {"CFBundleIconName": "afterglow"}
    version = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]["version"]
    exe = EXE(                            # noqa: F821
        pyz,
        analysis.scripts,
        [],
        exclude_binaries=True,
        name="afterglow",
        debug=False,
        strip=False,
        upx=False,
        console=False,
        argv_emulation=False,
    )
    collected = COLLECT(                  # noqa: F821
        exe,
        analysis.binaries,
        app_datas,
        strip=False,
        upx=False,
        name="afterglow",
    )
    app = BUNDLE(                         # noqa: F821
        collected,
        name="Afterglow.app",
        icon=icon,
        bundle_identifier="io.github.harmonic-afterglow.afterglow",
        version=os.environ.get("AFTERGLOW_VERSION", version).removeprefix("v"),
        info_plist={
            "CFBundleDisplayName": "Afterglow",
            "NSHighResolutionCapable": True,
            # What the build was made for: 13.0 for the regular (Qt 6) builds, 10.13
            # for the legacy Intel one. `minos.py` checks every binary in the app
            # against it.
            "LSMinimumSystemVersion": os.environ.get("AFTERGLOW_MACOS_MIN", "13.0"),
            **icon_plist,
        },
    )
