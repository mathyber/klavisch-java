"""The class library (javac) and the VM for Windows (zig cc), for tests on the PC.

Run as python -m tools.build_jvm. Outputs: build/lib/ (library classes and the
MIDP bitmap fonts) and build/go1jvm.exe (32-bit x86, little-endian; the phone's
build is tools.build_java).
"""
import argparse
import shutil
import subprocess

from .paths import BUILD, HOST, JDK, LIBRARY, LIBRARY_SOURCES, ROOT, SOURCES, ZIG, zig_environment

VM_FILES = ('class.c', 'heap.c', 'interp.c', 'native.c', 'jar.c', 'midp.c', 'io.c', 'jit.c', 'jpeg.c')


def run(command, **options):
    result = subprocess.run([str(c) for c in command], capture_output=True, text=True, encoding='utf-8', **options)
    if result.returncode:
        raise ValueError(f'{" ".join(map(str, command))}\n{result.stdout}\n{result.stderr}')
    return result


def javac(sources, output, classpath=None):
    """Java 8 class files compiled against our own library, not the JDK's."""
    if not (JDK/'javac.exe').exists():
        raise ValueError(f'JDK not found at {JDK}: run python -m tools.fetch_inputs')
    output.mkdir(parents=True, exist_ok=True)
    boot = classpath or LIBRARY
    run([JDK/'javac.exe', '-source', '8', '-target', '8', '-bootclasspath', boot, '-Xlint:-options',
         '-encoding', 'UTF-8', '-nowarn', '-d', output, *sources])


def build_library():
    if LIBRARY.exists():
        shutil.rmtree(LIBRARY)
    LIBRARY.mkdir(parents=True)
    sources = sorted(LIBRARY_SOURCES.rglob('*.java'))
    javac(sources, LIBRARY, classpath=LIBRARY)
    from .fonts import build_fonts
    build_fonts(LIBRARY)
    return len(sources)


def build_host():
    if not ZIG.exists():
        raise ValueError(f'Zig not found at {ZIG}: run python -m tools.fetch_inputs')
    BUILD.mkdir(parents=True, exist_ok=True)
    run([ZIG, 'cc', '-target', 'x86-windows-gnu', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror',
         '-fno-strict-aliasing', *[SOURCES/f for f in VM_FILES], SOURCES/'host_main.c', '-o', HOST],
        env=zig_environment(), cwd=ROOT)
    return HOST


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        count = build_library()
        build_host()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f'library: {count} sources -> {LIBRARY}\nhost: {HOST}')


if __name__ == '__main__':
    main()
