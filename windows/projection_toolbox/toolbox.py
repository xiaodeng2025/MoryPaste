import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import socket
import tkinter as tk
from contextlib import suppress
from pathlib import Path
from tkinter import ttk

from data_paths import resolve_data_dir
from .component import is_ready, runtime_path
from .projection_controls import ProjectionControls, activate, find_window
from .toolbox_ui import BG, LINE, Card, StatusBadge, ToolTile, install_styles
from .wireless import adb, devices_from_adb, discover, endpoint, pair, paired_services, reconnect, wireless_serial


RESOURCES = Path(__file__).resolve().parent.parent / 'desktop_resources'
DATA_DIR = resolve_data_dir()
TOOLS = runtime_path(DATA_DIR)
SETTINGS = DATA_DIR / 'toolbox' / 'projection.json'
WIRELESS_RECORDS = SETTINGS.with_name('wireless-devices.json')
KEYBOARD_MODES = {'实体键盘': 'uhid', '兼容模式': 'sdk'}


def load_projection_settings():
    try:
        settings = json.loads(SETTINGS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return True, True, False, 'uhid'
    if not isinstance(settings, dict):
        return True, True, False, 'uhid'
    return (settings.get('keyboard') is not False, settings.get('audio') is not False,
            settings.get('borderless') is True,
            'sdk' if settings.get('keyboard_mode') == 'sdk' else 'uhid')


class Toolbox:
    def __init__(self, window):
        self.window = window
        self.window.title('MoryPaste 工具箱')
        self.window.configure(background=BG)
        self.window.iconbitmap(default=str(RESOURCES / 'morypaste.ico'))
        install_styles(window)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.body = ttk.Frame(window, padding=(22, 16, 22, 19), style='Page.TFrame')
        self.body.pack(fill='both', expand=True)
        self.devices = {}
        self.preferred = None
        self.mirror = None
        self.controls = None
        self.network_dialog = None
        self.disconnected_addresses = set()
        keyboard, audio, borderless, keyboard_mode = load_projection_settings()
        self.keyboard = tk.BooleanVar(master=window, value=keyboard)
        self.keyboard_mode = tk.StringVar(master=window, value=next(
            label for label, mode in KEYBOARD_MODES.items() if mode == keyboard_mode))
        self.audio = tk.BooleanVar(master=window, value=audio)
        self.borderless = tk.BooleanVar(master=window, value=borderless)
        self.home()

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()

    def home(self):
        self.clear()
        self.window.minsize(535, 240)
        ttk.Label(self.body, text='工具箱', style='Heading.TLabel').pack(anchor='w')
        ttk.Label(self.body, text='按需启用的独立实用工具', style='Subtitle.TLabel').pack(anchor='w', pady=(3, 15))
        grid = ttk.Frame(self.body, style='Page.TFrame')
        grid.pack(fill='x')
        tools = [('手机投屏', '无线或 USB 投屏，支持键盘和声音回传', self.open_projection)]
        tiles = [ToolTile(grid, *entry) for entry in tools]
        columns = 0

        def layout(width):
            nonlocal columns
            new_columns = 2 if len(tiles) > 1 and width >= 850 else 1
            if new_columns == columns:
                return
            columns = new_columns
            for column in range(2):
                grid.columnconfigure(column, weight=int(column < columns), uniform='tools')
            for index, tile in enumerate(tiles):
                row, column = divmod(index, columns)
                tile.grid(row=row, column=column, sticky='ew', pady=(0, 8),
                          padx=(0, 10 if column < columns - 1 else 0))

        grid.bind('<Configure>', lambda event: layout(event.width))
        layout(0)

    def open_projection(self):
        self.clear()
        ttk.Button(self.body, text='‹ 工具箱', command=self.home, style='Link.TButton').pack(anchor='w')
        ttk.Label(self.body, text='手机投屏', style='Heading.TLabel').pack(anchor='w', pady=(0, 10))
        device_card = Card(self.body)
        device_card.pack(fill='x', pady=(0, 10))
        device = device_card.content
        ttk.Label(device, text='设备连接', style='CardHeading.TLabel').pack(anchor='w')
        device_grid = ttk.Frame(device, style='Card.TFrame')
        device_grid.pack(fill='x', pady=(7, 0))
        device_grid.columnconfigure(0, weight=1)
        self.device_list = ttk.Combobox(device_grid, state='readonly', style='Picker.TCombobox')
        self.device_list.grid(row=0, column=0, columnspan=2, sticky='nsew', padx=(0, 7), pady=(0, 6))
        self.device_list.bind('<<ComboboxSelected>>', self.show_status)
        ttk.Button(device_grid, text='刷新', command=self.refresh,
                   style='Secondary.TButton').grid(row=0, column=2, sticky='nsew', pady=(0, 6))
        self.badge = StatusBadge(device_grid)
        self.badge.grid(row=1, column=0, sticky='w')
        self.disconnect_button = ttk.Button(device_grid, text='断开无线', command=self.disconnect_wireless,
                                            style='Secondary.TButton')
        self.disconnect_button.grid(row=1, column=2, sticky='ew')
        ttk.Button(device_grid, text='无线连接', command=self.open_wireless,
                   style='Secondary.TButton').grid(row=1, column=1, sticky='e', padx=(5, 7))
        self.status = ttk.Label(device, wraplength=405, style='Hint.TLabel')
        settings_card = Card(self.body)
        settings_card.pack(fill='x')
        self.add_projection_options(settings_card.content)
        actions = ttk.Frame(self.body, style='Page.TFrame')
        actions.pack(fill='x', pady=(12, 0))
        self.start_button = ttk.Button(actions, text='开始投屏', command=self.start, style='Primary.TButton', width=12)
        self.start_button.pack(side='right')
        self.update_projection_minimum()
        self.refresh()

    def update_projection_minimum(self):
        self.body.update_idletasks()
        self.window.minsize(535, self.body.winfo_reqheight())

    def set_connection_status(self, text):
        self.status.configure(text=text)
        if text:
            self.status.pack(anchor='w', pady=(5, 0))
        else:
            self.status.pack_forget()

    def add_projection_options(self, options):
        ttk.Label(options, text='投屏选项', style='CardHeading.TLabel').pack(anchor='w', pady=(0, 4))
        keyboard_group = ttk.Frame(options, style='Card.TFrame')
        keyboard_group.pack(fill='x')
        self.add_setting_row(keyboard_group, '电脑键盘输入', self.keyboard, self.change_keyboard)
        self.mode_area = ttk.Frame(keyboard_group, style='Card.TFrame')
        segment = Card(self.mode_area, segment=True)
        segment.pack(anchor='w')
        mode_row = segment.content
        self.keyboard_modes = []
        for index, label in enumerate(KEYBOARD_MODES):
            button = ttk.Radiobutton(mode_row, text=label, value=label, variable=self.keyboard_mode,
                                     command=self.save_projection_settings, style='Mode.TRadiobutton')
            button.state(['!disabled'] if self.keyboard.get() else ['disabled'])
            mode_row.columnconfigure(index, weight=1, uniform='modes', minsize=104)
            button.grid(row=0, column=index, sticky='ew')
            self.keyboard_modes.append(button)
        ttk.Label(self.mode_area, text='实体键盘支持手机输入法，兼容模式支持英文和数字。',
                  style='Hint.TLabel', wraplength=405).pack(anchor='w', pady=(4, 0))
        if self.keyboard.get():
            self.mode_area.pack(fill='x', pady=(0, 8))
        tk.Frame(options, height=1, background=LINE).pack(fill='x')
        self.add_setting_row(options, '声音在电脑播放', self.audio, self.save_projection_settings)
        tk.Frame(options, height=1, background=LINE).pack(fill='x')
        frame_text = self.add_setting_row(options, '隐藏投屏窗口外框', self.borderless,
                                          self.save_projection_settings)
        self.settings_hint = ttk.Label(frame_text, wraplength=385, style='Hint.TLabel',
                                       text='投屏时可按住右侧工具栏空白处移动窗口。')
        self.settings_hint.pack(anchor='w', pady=(2, 0))

    @staticmethod
    def add_setting_row(parent, title, variable, command):
        row = ttk.Frame(parent, style='Card.TFrame')
        row.pack(fill='x', pady=7)
        ttk.Checkbutton(row, text=title, variable=variable, command=command,
                        style='Switch.TCheckbutton').pack(side='right')
        labels = ttk.Frame(row, style='Card.TFrame')
        labels.pack(side='left', fill='x', expand=True)
        ttk.Label(labels, text=title, style='Setting.TLabel').pack(anchor='w')
        return labels

    def open_wireless(self):
        if self.network_dialog is not None:
            self.network_dialog.lift()
            return
        dialog = tk.Toplevel(self.window)
        dialog.withdraw()
        self.network_dialog = dialog
        dialog.title('无线连接手机')
        dialog.transient(self.window)
        dialog.resizable(False, False)
        dialog.configure(background=BG)
        dialog.bind('<Destroy>', lambda event: self.clear_network_dialog(event, dialog))
        body = ttk.Frame(dialog, padding=18, style='Page.TFrame')
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='Android 11 或以上。先让手机和电脑连到同一个 Wi-Fi。',
                  wraplength=435, style='Subtitle.TLabel').pack(anchor='w')
        tabs = ttk.Notebook(body, style='Wireless.TNotebook')
        tabs.pack(fill='both', expand=True, pady=(10, 6))
        feedback = ttk.Label(body, wraplength=435, style='Subtitle.TLabel')
        feedback.pack(anchor='w')
        for pairing in (True, False):
            page = ttk.Frame(tabs, padding=14, style='Card.TFrame')
            tabs.add(page, text='首次配对' if pairing else '已配对，重新连接')
            if not pairing:
                reconnect_tab = page
            instructions = (
                '1. 在手机设置中搜索「无线调试」并开启。找不到时，先到「关于手机」，连续点按「版本号」7 次开启开发者选项。\n'
                '2. 在「无线调试」页点「使用配对码配对设备」。保持这个页面打开。\n'
                '3. 填写该弹窗上的地址和 6 位配对码。'
                if pairing else
                '先开启手机的「无线调试」，回设备列表点「刷新设备」。能看到手机就可以直接使用。\n\n'
                '如果还找不到，从手机「无线调试」主页抄录「IP 地址和端口」。这里用主页的地址，不用配对码弹窗里的地址。'
            )
            for step in filter(None, instructions.splitlines()):
                ttk.Label(page, text=step, wraplength=410, justify='left',
                          style='CardNote.TLabel').pack(anchor='w', pady=(0, 7))
            ttk.Label(page, text='手机显示的地址（例如 192.168.1.23:37157）',
                      style='CardNote.TLabel').pack(anchor='w')
            address = ttk.Entry(page, style='Wireless.TEntry')
            address.pack(fill='x', pady=(3, 9))
            code = None
            if pairing:
                ttk.Label(page, text='6 位配对码', style='CardNote.TLabel').pack(anchor='w')
                code = ttk.Entry(page, show='•', style='Wireless.TEntry')
                code.pack(fill='x', pady=(3, 9))
            ttk.Button(page, text='配对并连接' if pairing else '连接手机', style='Primary.TButton',
                       command=lambda a=address, c=code: self.submit_wireless(
                           dialog, tabs, reconnect_tab, feedback, a, c)).pack(anchor='e')
        dialog.update_idletasks()
        x = self.window.winfo_rootx() + (self.window.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.window.winfo_rooty() + (self.window.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f'+{x}+{y}')
        dialog.deiconify()
        dialog.grab_set()

    def clear_network_dialog(self, event, dialog):
        if event.widget is dialog:
            self.network_dialog = None

    def submit_wireless(self, dialog, tabs, reconnect_tab, feedback, address_field, code_field):
        try:
            address = endpoint(address_field.get())
            code = code_field.get().strip() if code_field else None
            if code_field and not re.fullmatch(r'[0-9]{6}', code):
                raise ValueError('请输入手机显示的 6 位配对码。')
        except ValueError as error:
            feedback.configure(text=str(error))
            return
        if code_field:
            code_field.delete(0, 'end')
        operation = (pair, address, code) if code_field else (reconnect, address)
        feedback.configure(text='正在配对并查找手机…' if code_field else '正在连接手机…')
        dialog.protocol('WM_DELETE_WINDOW', lambda: None)
        for index in range(tabs.index('end')):
            for child in tabs.nametowidget(tabs.tabs()[index]).winfo_children():
                if isinstance(child, (ttk.Entry, ttk.Button)):
                    child.state(['disabled'])
        results = queue.Queue()

        def work():
            action, *arguments = operation
            try:
                results.put((action(TOOLS / 'adb.exe', WIRELESS_RECORDS, *arguments), None))
            except ValueError as error:
                results.put((None, str(error)))
            except (OSError, subprocess.SubprocessError):
                results.put((None, '操作未完成。确认手机已解锁、无线调试已打开，再试一次。'))

        def check():
            try:
                serial, error = results.get_nowait()
            except queue.Empty:
                dialog.after(100, check)
                return
            dialog.protocol('WM_DELETE_WINDOW', dialog.destroy)
            for tab in tabs.tabs():
                for child in tabs.nametowidget(tab).winfo_children():
                    if isinstance(child, (ttk.Entry, ttk.Button)):
                        child.state(['!disabled'])
            if serial:
                self.disconnected_addresses.discard(serial)
                self.preferred = serial
                self.refresh()
                dialog.destroy()
            elif error:
                feedback.configure(text=error)
            else:
                tabs.select(reconnect_tab)
                feedback.configure(text='配对成功。手机还没有自动连上，请按这一页的步骤连接。')

        threading.Thread(target=work, daemon=True).start()
        dialog.after(100, check)

    def disconnect_wireless(self):
        serial = self.selected()
        if not serial or not wireless_serial(serial):
            return
        try:
            adb(TOOLS / 'adb.exe', 'disconnect', serial)
        except (OSError, subprocess.SubprocessError):
            self.set_connection_status('未能断开无线连接，请重试或在手机上关闭无线调试。')
            return
        self.disconnected_addresses.add(serial)
        self.refresh(discover_wireless=False)
        if serial in self.devices:
            self.set_connection_status('手机仍在连接。如需保持离线，请在手机上关闭无线调试。')

    def change_keyboard(self):
        for button in self.keyboard_modes:
            button.state(['!disabled'] if self.keyboard.get() else ['disabled'])
        if self.keyboard.get():
            self.mode_area.pack(fill='x', pady=(0, 8))
        else:
            self.mode_area.pack_forget()
        self.update_projection_minimum()
        self.save_projection_settings()

    def save_projection_settings(self, _event=None):
        temporary = None
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=SETTINGS.parent,
                                             delete=False) as output:
                temporary = Path(output.name)
                json.dump({'keyboard': self.keyboard.get(), 'audio': self.audio.get(),
                           'borderless': self.borderless.get(),
                           'keyboard_mode': KEYBOARD_MODES[self.keyboard_mode.get()]}, output)
            temporary.replace(SETTINGS)
        except OSError:
            self.settings_hint.configure(text='选项可在本次使用。保存失败，重新打开后可能需要再选。')
            if temporary:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)
        else:
            self.settings_hint.configure(text='投屏时可按住右侧工具栏空白处移动窗口。')

    def refresh(self, discover_wireless=True):
        previous = self.preferred
        try:
            result = subprocess.run(
                [str(TOOLS / 'adb.exe'), 'devices', '-l'], capture_output=True,
                text=True, encoding='utf-8', errors='replace', timeout=4,
                check=True, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            devices = devices_from_adb(result.stdout)
            if discover_wireless and not any(wireless_serial(serial) and info[1] == 'device'
                                             for serial, info in devices.items()):
                with suppress(OSError, subprocess.SubprocessError):
                    candidates = discover(TOOLS / 'adb.exe', paired_services(WIRELESS_RECORDS))
                    address = next((value for value in candidates.values()
                                    if value not in self.disconnected_addresses), None)
                    if address:
                        adb(TOOLS / 'adb.exe', 'connect', address, timeout=2)
                        devices = devices_from_adb(adb(TOOLS / 'adb.exe', 'devices', '-l').stdout)
        except (OSError, subprocess.SubprocessError):
            devices = {}
            error = '无法读取设备，请检查工具文件后重试。'
        else:
            error = ('无线手机已断开。请打开手机的无线调试，刷新设备或点「无线连接」。'
                     if previous and wireless_serial(previous) else
                     '未检测到手机。可插入 USB 数据线，或点「无线连接」按步骤操作。')
        self.devices = devices
        self.device_list['values'] = [f'{model} · {"无线" if wireless_serial(serial) else "USB"} · {index}'
                                      for index, (serial, (model, _)) in enumerate(devices.items(), 1)]
        self.device_list.set('')
        serials = list(devices)
        ready = [serial for serial, (_, state) in devices.items() if state == 'device']
        if previous in devices:
            self.device_list.current(serials.index(previous))
        elif len(ready) == 1:
            self.device_list.current(serials.index(ready[0]))
        elif len(devices) == 1:
            self.device_list.current(0)
        self.show_status()
        if not devices:
            self.set_connection_status(error)

    def selected(self):
        index = self.device_list.current()
        return list(self.devices)[index] if 0 <= index < len(self.devices) else None

    def show_status(self, _event=None):
        serial = self.selected()
        if serial:
            self.preferred = serial
        state = self.devices[serial][1] if serial else None
        self.badge.set_status(state)
        messages = {
            'device': '',
            'unauthorized': '等待授权。请解锁手机，点「允许 USB 调试」，然后刷新。',
            'offline': '手机已断开，请重新连接后刷新。',
        }
        if serial and wireless_serial(serial) and state != 'device':
            self.set_connection_status('无线手机未连接。请打开手机的无线调试，再刷新设备或点「无线连接」。')
        else:
            self.set_connection_status(messages.get(state, '请选择手机。'))
        if self.disconnect_button:
            self.disconnect_button.configure(state='normal' if serial and wireless_serial(serial) else 'disabled')
        if self.start_button:
            self.start_button.configure(text='投屏中…' if self.mirror else '开始投屏',
                                        state='normal' if state == 'device' and self.mirror is None else 'disabled')

    def start(self):
        if self.mirror is not None or self.devices.get(self.selected(), ('', ''))[1] != 'device':
            return
        keyboard = KEYBOARD_MODES[self.keyboard_mode.get()] if self.keyboard.get() else 'disabled'
        audio = '--audio-source=output' if self.audio.get() else '--no-audio'
        serial = self.selected()
        self.mirror_adb = (str(TOOLS / 'adb.exe'), '-s', serial)
        command = [str(TOOLS / 'scrcpy.exe'), '--serial', serial, f'--keyboard={keyboard}',
                   '--no-clipboard-autosync', audio]
        self.mirror_borderless = self.borderless.get()
        if self.mirror_borderless:
            command.append('--window-borderless')
        try:
            self.mirror = subprocess.Popen(
                command,
                cwd=TOOLS, creationflags=subprocess.CREATE_NO_WINDOW,
                env={**os.environ, 'ADB': str(TOOLS / 'adb.exe')},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.set_connection_status('无法打开投屏，请检查工具文件。')
            return
        self.show_status()
        self.window.after(100, self.check_mirror)

    def check_mirror(self):
        code = self.mirror.poll()
        if code is None:
            if self.controls is None:
                hwnd = find_window(self.mirror.pid)
                if hwnd:
                    self.controls = ProjectionControls(self.window, hwnd, self.mirror_borderless, self.mirror_adb)
                    activate(hwnd)
                    self.window.withdraw()
            if self.controls is not None:
                self.controls.update()
            self.window.after(100, self.check_mirror)
            return
        self.mirror = None
        if self.controls is not None:
            self.controls.destroy()
            self.controls = None
        if self.window.state() == 'withdrawn':
            self.window.deiconify()
        if not self.device_list.winfo_exists():
            return
        self.refresh()
        if code and self.selected() and self.devices[self.selected()][1] == 'device':
            self.set_connection_status('投屏已中断或未能打开，可以重新开始投屏。')

    def close(self):
        if self.mirror is not None and self.mirror.poll() is None:
            self.window.withdraw()
            return
        self.window.destroy()


def run() -> int:
    if not is_ready(TOOLS):
        return 2
    # Windows adb uses the system user's keys. A private server and an explicit
    # list of devices paired in this tool keep prototype sessions out of the UI.
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    for name in ('ADB_VENDOR_KEYS', 'ANDROID_SERIAL'):
        os.environ.pop(name, None)
    os.environ['ADB_MDNS_AUTO_CONNECT'] = '0'
    os.environ['ADB_SERVER_SOCKET'] = f'tcp:{port}'
    window = tk.Tk()
    toolbox = Toolbox(window)
    try:
        toolbox.open_projection()
        window.mainloop()
    finally:
        with suppress(OSError, subprocess.SubprocessError):
            adb(TOOLS / 'adb.exe', 'kill-server')
    return 0
