"""The Java machine for the phone: build/JAVA.GO1 and build/JAVALIB.JAR.

Run as python -m tools.build_java [--log] [--no-jit].
JAVA.GO1 is a GO1N program for the SD Apps loader of the explay-b220 firmware;
JAVALIB.JAR is the class library it loads from E:\\JAVALIB.JAR. On the card:
JAVA.GO1 into E:\\APPS\\, JAVALIB.JAR into the root, games into E:\\JAVA\\.
--log adds build/JAVALOG.GO1 ("Java журнал": writes E:\\JAVA.LOG on the phone).
"""
import argparse
import tempfile
import zipfile
from pathlib import Path

from .build_jvm import VM_FILES, build_library, javac
from .native_app import compile_native
from .paths import BUILD, LIBRARY, SOURCES

# The interpreter and the drawing code run in ARM state: in Thumb the interpreter
# spilled pc/sp/locals to the stack on almost every bytecode (23 instructions for
# simple bytecodes, 17 in ARM).
ARM_FILES = ('interp.c', 'midp.c', 'jar.c', 'heap.c', 'jit.c', 'jpeg.c')  # drawing loops; inflate; IDCT; heap.c: saves r4-r11 for compaction


def build_vm(defines=(), title=None):
    """defines: extra -D flags (JVM_NO_JIT, JVM_PHONE_LOG, JVM_NO_STATIC, RESERVE=..., YIELD_MS=...)."""
    return compile_native(SOURCES/'phone_main.c', [SOURCES/f for f in VM_FILES if f not in ARM_FILES],
                          includes=[SOURCES], arm_sources=[SOURCES/f for f in ARM_FILES],
                          defines=defines, title=title)


def zip_directory(directory, path, manifest=None):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
        if manifest:
            archive.writestr('META-INF/MANIFEST.MF', manifest)
        for item in sorted(directory.rglob('*')):
            if item.is_file():
                archive.write(item, item.relative_to(directory).as_posix())


def library_jar():
    """JAVALIB.JAR from build/lib (build_library first)."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'JAVALIB.JAR'
        zip_directory(LIBRARY, path)
        return path.read_bytes()


def build_app(sources, main, midlet=False):
    """A JAR of our own sources: a Main-Class program, or a MIDlet (MIDlet-1 in the manifest)."""
    with tempfile.TemporaryDirectory() as folder:
        classes = Path(folder)/'classes'
        javac(sources, classes)
        path = Path(folder)/'APP.JAR'
        if midlet:
            manifest = (f'Manifest-Version: 1.0\r\nMIDlet-1: {main}, , {main}\r\nMIDlet-Name: {main}\r\n'
                        'MIDlet-Vendor: GO1\r\nMIDlet-Version: 1.0\r\nMicroEdition-Profile: MIDP-2.0\r\n'
                        'MicroEdition-Configuration: CLDC-1.1\r\n')
        else:
            manifest = f'Manifest-Version: 1.0\r\nMain-Class: {main}\r\n'
        zip_directory(classes, path, manifest)
        return path.read_bytes()


def build(log=False, jit=True):
    build_library()
    defines = [] if jit else ['JVM_NO_JIT']
    files = {'JAVA.GO1': build_vm(defines), 'JAVALIB.JAR': library_jar()}
    if log:
        files['JAVALOG.GO1'] = build_vm([*defines, 'JVM_PHONE_LOG'], title='Java журнал')
    BUILD.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (BUILD/name).write_bytes(data)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--log', action='store_true', help='also JAVALOG.GO1 with the phone log')
    parser.add_argument('--no-jit', action='store_true', help='interpreter only')
    args = parser.parse_args()
    try:
        files = build(args.log, not args.no_jit)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for name, data in files.items():
        print(f'{BUILD/name}: {len(data)} bytes')


if __name__ == '__main__':
    main()
