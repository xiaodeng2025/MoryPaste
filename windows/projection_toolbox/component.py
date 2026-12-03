"""Install the pinned, upstream scrcpy runtime on request."""
import hashlib
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path


VERSION = '4.1'
DIRECTORY = f'scrcpy-win64-v{VERSION}'
URL = f'https://github.com/Genymobile/scrcpy/releases/download/v{VERSION}/{DIRECTORY}.zip'
SIZE = 11_305_298
SHA256 = '5b12172b3264b2889f4583ee64752ce832e29bc8b1089dca81093459697165db'
FILES = (
    'adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'avcodec-62.dll', 'avformat-62.dll',
    'avutil-60.dll', 'disconnected.png', 'libusb-1.0.dll', 'LICENSE.txt', 'scrcpy-server',
    'scrcpy.exe', 'scrcpy.png', 'SDL3.dll', 'swresample-6.dll',
)


def runtime_path(data_dir: Path) -> Path:
    return data_dir / 'toolbox' / 'components' / DIRECTORY


def is_ready(destination: Path) -> bool:
    try:
        if (destination / 'verified.sha256').read_text(encoding='ascii') != SHA256:
            return False
        return all((destination / name).stat().st_size > 0 and (destination / name).is_file() for name in FILES)
    except (OSError, ValueError):
        return False


def install(destination: Path, progress) -> None:
    if is_ready(destination):
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='projection-', dir=destination.parent) as temporary:
        staging = Path(temporary)
        archive = staging / 'download.zip'
        digest = hashlib.sha256()
        count = 0
        deadline = time.monotonic() + 120
        request = urllib.request.Request(URL, headers={'User-Agent': 'MoryPaste-Projection'})
        with urllib.request.urlopen(request, timeout=15) as response, archive.open('wb') as output:
            while chunk := response.read(128 * 1024):
                if time.monotonic() >= deadline:
                    raise TimeoutError('Projection component download timed out')
                count += len(chunk)
                if count > SIZE:
                    raise ValueError('组件大小不符，请重试。')
                output.write(chunk)
                digest.update(chunk)
                progress('download', count)
        progress('verify', count)
        if count != SIZE or digest.hexdigest() != SHA256:
            raise ValueError('组件校验失败，请重试。')
        ready = staging / DIRECTORY
        ready.mkdir()
        with zipfile.ZipFile(archive) as source:
            for name in FILES:
                with source.open(f'{DIRECTORY}/{name}') as entry, (ready / name).open('wb') as output:
                    shutil.copyfileobj(entry, output)
        (ready / 'verified.sha256').write_text(SHA256, encoding='ascii')
        previous = staging / 'previous'
        if destination.exists():
            destination.rename(previous)
        try:
            ready.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
