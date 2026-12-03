import ipaddress
import json
import re
import subprocess
import time


def endpoint(value):
    host, separator, port = value.strip().rpartition(':')
    if not separator or not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
        raise ValueError('请输入手机显示的完整地址，包含冒号和端口。')
    try:
        address = ipaddress.ip_address(host.removeprefix('[').removesuffix(']'))
    except ValueError:
        raise ValueError('地址格式不正确，请照抄手机上显示的 IP 地址和端口。') from None
    return f'[{address}]:{int(port)}' if address.version == 6 else f'{address}:{int(port)}'


def wireless_serial(serial):
    return ':' in serial or '._adb-' in serial


def devices_from_adb(output):
    devices = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] not in {'device', 'unauthorized', 'offline'}:
            continue
        serial, state = fields[:2]
        if serial.startswith('emulator-'):
            continue
        details = dict(field.split(':', 1) for field in fields[2:] if ':' in field)
        devices[serial] = (details.get('model', 'Android 手机').replace('_', ' '), state)
    return devices


def adb(adb_exe, *args, secret=None, timeout=4):
    return subprocess.run([str(adb_exe), *args], input=secret, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout,
                          creationflags=subprocess.CREATE_NO_WINDOW)


def connect(adb_exe, address):
    adb(adb_exe, 'connect', address, timeout=8)
    devices = devices_from_adb(adb(adb_exe, 'devices', '-l').stdout)
    if devices.get(address, ('', ''))[1] == 'device':
        return address
    raise ValueError('连接失败。请确认手机和电脑在同一 Wi-Fi，手机已开启无线调试，并从无线调试主页重新抄录地址。')


def paired_services(path):
    try:
        records = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return set()
    return {record for record in records if isinstance(record, str)} if isinstance(records, list) else set()


def discover(adb_exe, services):
    if not services:
        return {}
    found = {}
    for line in adb(adb_exe, 'mdns', 'services', timeout=2).stdout.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] in services and fields[1].rstrip('.') == '_adb-tls-connect._tcp':
            found[fields[0]] = fields[2]
    return found


def reconnect(adb_exe, records, address):
    if not paired_services(records):
        raise ValueError('请先在「首次配对」中使用手机显示的配对码完成配对。')
    return connect(adb_exe, address)


def pair(adb_exe, records, address, code):
    result = adb(adb_exe, 'pair', address, secret=code + '\n', timeout=10)
    if result.returncode or 'Successfully paired' not in result.stdout:
        raise ValueError('配对失败。请保持手机配对码页面打开，核对地址和 6 位配对码；过期请重新打开该页面。')
    guid = re.search(r'\[guid=([^\]]+)\]', result.stdout)
    if not guid:
        raise ValueError('手机已接受配对，但无法读取设备标识。请更新工具箱后重试。')
    name = guid[1]
    records.parent.mkdir(parents=True, exist_ok=True)
    pending = records.with_suffix('.tmp')
    pending.write_text(json.dumps(sorted(paired_services(records) | {name})), encoding='utf-8')
    pending.replace(records)
    for _ in range(5):
        try:
            discovered = discover(adb_exe, {name}).get(name)
            if discovered:
                return connect(adb_exe, discovered)
        except (ValueError, subprocess.SubprocessError):
            break
        time.sleep(0.65)
    return None
