"""Where things are: the repository, downloaded inputs (deps/, not in git) and build output (build/)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT/'deps'
BUILD = ROOT/'build'

SOURCES = ROOT/'src'                     # the VM in C
LIBRARY_SOURCES = ROOT/'lib'             # the class library in Java (CLDC 1.1, MIDP 2.0, extras)
LIBRARY = BUILD/'lib'                    # compiled library classes and fonts
HOST = BUILD/'go1jvm.exe'                # the VM for Windows, for tests

ZIG_VERSION = '0.13.0'
ZIG = DEPS/f'zig-windows-x86_64-{ZIG_VERSION}'/'zig.exe'
JDK_VERSION = '25.0.5+8'
JDK = DEPS/f'jdk-{JDK_VERSION}'/'bin'
FONTS = DEPS/'fonts'                     # NokiaStandardMultiscript.ttf (not redistributed)


def zig_environment():
    import os
    environment = os.environ.copy()
    environment['ZIG_GLOBAL_CACHE_DIR'] = str(DEPS/'zig-cache')
    environment['ZIG_LOCAL_CACHE_DIR'] = str(DEPS/'zig-local-cache')
    return environment
