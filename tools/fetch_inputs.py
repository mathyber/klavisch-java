"""Download the build inputs into deps/ (not in git).

    python -m tools.fetch_inputs

- Zig 0.13.0 for Windows: C compiler and linker for the phone (ARM) and the PC.
- Temurin JDK 25: javac for the class library and test programs, java.exe as
  the reference the tests compare the VM with.

Both are pinned by SHA-256; an archive already in deps/ is checked, not downloaded again.
The MIDP bitmap fonts are made from Nokia Standard Multiscript when
deps/fonts/NokiaStandardMultiscript.ttf exists (it is not redistributed here),
otherwise from Tahoma or Arial of Windows.
"""
import hashlib
import urllib.request
import zipfile

from .paths import DEPS, FONTS, JDK, JDK_VERSION, ZIG, ZIG_VERSION

PACKAGES = (
    (f'zig-{ZIG_VERSION}.zip', f'https://ziglang.org/download/{ZIG_VERSION}/zig-windows-x86_64-{ZIG_VERSION}.zip',
     'd859994725ef9402381e557c60bb57497215682e355204d754ee3df75ee3c158', ZIG),
    ('OpenJDK25U-jdk_x64_windows_hotspot_25.0.5_8.zip',
     'https://github.com/adoptium/temurin25-binaries/releases/download/jdk-25.0.5%2B8/'
     'OpenJDK25U-jdk_x64_windows_hotspot_25.0.5_8.zip',
     '636bdc13dc649ddc7d5921c5c7d23cca6e44fd19d662b45cc9c02135a6c96c42', JDK/'javac.exe'),
)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(url, target, sha256):
    print(f'{url} -> {target}', flush=True)
    temporary = target.with_suffix(target.suffix+'.download')
    request = urllib.request.Request(url, headers={'User-Agent': 'klavisch-java build'})
    with urllib.request.urlopen(request, timeout=120) as response, temporary.open('wb') as stream:
        while data := response.read(1 << 20):
            stream.write(data)
    if digest(temporary) != sha256:
        temporary.unlink()
        raise ValueError(f'Checksum mismatch for {url}')
    temporary.replace(target)


def main():
    DEPS.mkdir(parents=True, exist_ok=True)
    FONTS.mkdir(parents=True, exist_ok=True)
    for name, url, sha256, executable in PACKAGES:
        if executable.exists():
            continue
        archive = DEPS/name
        if not archive.exists() or digest(archive) != sha256:
            download(url, archive, sha256)
        print(f'Extracting {name}...', flush=True)
        with zipfile.ZipFile(archive) as package:
            for entry in package.infolist():
                if not (DEPS/entry.filename).resolve().is_relative_to(DEPS.resolve()):
                    raise ValueError(f'Archive entry escapes its directory: {entry.filename}')
            package.extractall(DEPS)
        if not executable.exists():
            raise ValueError(f'Missing after extraction: {executable}')
    if not (FONTS/'NokiaStandardMultiscript.ttf').exists():
        print(f'No {FONTS/"NokiaStandardMultiscript.ttf"}: the MIDP fonts come from a Windows font')
    print('inputs ready', JDK_VERSION)


if __name__ == '__main__':
    main()
