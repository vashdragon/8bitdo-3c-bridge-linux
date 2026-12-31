"""Removes what the app never loads from the bundled Python and Qt."""
import glob, os, shutil, subprocess, sys
root = sys.argv[1]
lib = glob.glob(f"{root}/lib/python3.*")[0]
qt = f"{lib}/site-packages/PyQt6"


def drop(path):
    shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)


# Python: tests, Tk, IDLE, pip, headers
for name in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3"):
    if os.path.exists(f"{lib}/{name}"):
        drop(f"{lib}/{name}")
for pattern in ("include", "share", "lib/pkgconfig", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*",
                "lib/libtk*", "lib/python3.*/lib-dynload/_tkinter*", "lib/python3.*/config-3*",
                "lib/python3.*/site-packages/pip*", "bin/pip*", "bin/idle*", "bin/pydoc*", "bin/2to3*", "bin/pyuic6",
                "bin/pylupdate6", "bin/python3*-config"):
    for path in glob.glob(f"{root}/{pattern}"):
        drop(path)
# PyQt: only the modules the app imports (QtTest is for test_bridge.py)
modules = {"QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtDBus", "QtTest", "sip"}
for path in glob.glob(f"{qt}/*"):
    name = os.path.basename(path)
    if name in ("Qt6", "__init__.py", "py.typed"):
        continue
    if name.split(".")[0] not in modules or name.endswith(".pyi"):
        drop(path)
for path in glob.glob(f"{qt}/Qt6/*"):
    if os.path.basename(path) not in ("lib", "plugins"):
        drop(path)
keep = {"platforms", "platforminputcontexts", "platformthemes", "xcbglintegrations", "imageformats", "iconengines",
        "wayland-decoration-client", "wayland-graphics-integration-client", "wayland-shell-integration", "tls",
        "networkinformation", "styles", "generic"}
for path in glob.glob(f"{qt}/Qt6/plugins/*"):
    if os.path.basename(path) not in keep:
        drop(path)
for path in glob.glob(f"{qt}/Qt6/plugins/platforms/*"):
    if not any(k in path for k in ("wayland", "xcb", "offscreen")):
        drop(path)
for path in glob.glob(f"{qt}/Qt6/plugins/platformthemes/*gtk*"):
    drop(path)               # needs GTK from the system
# Qt libraries: only those something above still needs
libs, todo = set(), glob.glob(f"{qt}/*.so") + glob.glob(f"{qt}/Qt6/plugins/**/*.so", recursive=True)
while todo:
    out = subprocess.run(["readelf", "-d", todo.pop()], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "(NEEDED)" in line:
            path = f"{qt}/Qt6/lib/{line.split('[')[1].split(']')[0]}"
            if os.path.exists(path) and path not in libs:
                libs.add(path)
                todo.append(path)
for path in glob.glob(f"{qt}/Qt6/lib/*"):
    if path not in libs:
        drop(path)
