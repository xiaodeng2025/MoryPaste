import ctypes as ct
import subprocess
import time
import tkinter as tk
from ctypes import wintypes as wt


user32 = ct.WinDLL('user32', use_last_error=True)


def win_api(name, result, *args):
    function = getattr(user32, name)
    function.restype = result
    function.argtypes = args
    return function


window_callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
enum_windows = win_api('EnumWindows', wt.BOOL, window_callback, wt.LPARAM)
window_pid = win_api('GetWindowThreadProcessId', wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
window_rect = win_api('GetWindowRect', wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
visible = win_api('IsWindowVisible', wt.BOOL, wt.HWND)
minimized = win_api('IsIconic', wt.BOOL, wt.HWND)
show_window = win_api('ShowWindowAsync', wt.BOOL, wt.HWND, ct.c_int)
ancestor = win_api('GetAncestor', wt.HWND, wt.HWND, wt.UINT)
foreground = win_api('GetForegroundWindow', wt.HWND)
activate = win_api('SetForegroundWindow', wt.BOOL, wt.HWND)
place = win_api('SetWindowPos', wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
                ct.c_int, ct.c_int, wt.UINT)
post = win_api('PostMessageW', wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
key_event = win_api('keybd_event', None, wt.BYTE, wt.BYTE, wt.DWORD, wt.WPARAM)
monitor_from_window = win_api('MonitorFromWindow', wt.HANDLE, wt.HWND, wt.DWORD)
style = win_api('GetWindowLongW', wt.LONG, wt.HWND, ct.c_int)
set_style = win_api('SetWindowLongW', wt.LONG, wt.HWND, ct.c_int, wt.LONG)
cursor_pos = win_api('GetCursorPos', wt.BOOL, ct.POINTER(wt.POINT))
get_window = win_api('GetWindow', wt.HWND, wt.HWND, wt.UINT)
set_window_owner = win_api('SetWindowLongPtrW' if ct.sizeof(ct.c_void_p) == 8 else 'SetWindowLongW',
                           ct.c_ssize_t, wt.HWND, ct.c_int, ct.c_ssize_t)

EDGE = 7
RAIL_TAB = 12
SURFACE = '#171b22'
TEXT = '#e8edf5'
HOVER = '#283241'
SELECTED = '#253a4d'
ACCENT = '#9ed8fa'
RAIL_BUTTON_HEIGHT = 35
RAIL_BUTTON_MIN_HEIGHT = 23
RAIL_FIXED_HEIGHT = 52
RESIZE_CURSORS = {
    'nw': 'size_nw_se', 'se': 'size_nw_se', 'ne': 'size_ne_sw', 'sw': 'size_ne_sw',
}


class MonitorInfo(ct.Structure):
    _fields_ = [('size', wt.DWORD), ('screen', wt.RECT), ('work', wt.RECT), ('flags', wt.DWORD)]


monitor_info = win_api('GetMonitorInfoW', wt.BOOL, wt.HANDLE, ct.POINTER(MonitorInfo))


def find_window(pid):
    result = None

    @window_callback
    def visit(hwnd, _):
        owner_pid = wt.DWORD()
        window_pid(hwnd, ct.byref(owner_pid))
        if owner_pid.value == pid and visible(hwnd):
            nonlocal result
            result = hwnd
            return False
        return True

    enum_windows(visit, 0)
    return result


class RailButton(tk.Canvas):
    def __init__(self, parent, icon, label, action, *, close=False, indicator=ACCENT):
        super().__init__(parent, width=48, height=RAIL_BUTTON_HEIGHT if icon else 30, bg=SURFACE,
                         highlightthickness=0, cursor='hand2')
        self.icon, self.label, self.action = icon, label, action
        self.close_button = close
        self.indicator = indicator
        self.selected = self.hovered = False
        self.bind('<Configure>', lambda event: self.draw())
        self.bind('<Enter>', lambda event: self.hover(True))
        self.bind('<Leave>', lambda event: self.hover(False))
        self.bind('<Button-1>', self.press)
        self.bind('<ButtonRelease-1>', self.release)

    def press(self, _event):
        return 'break'

    def release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()
        return 'break'

    def invoke(self):
        self.action()

    def hover(self, hovered):
        self.hovered = hovered
        self.draw()

    def set_state(self, label, selected):
        if (label, selected) != (self.label, self.selected):
            self.label, self.selected = label, selected
            self.draw()

    def draw(self):
        self.delete('all')
        w, h, r = self.winfo_width() - 1, self.winfo_height() - 1, 8
        if w < 2 * r or h < 2 * r:
            return
        bg = ('#412832' if self.close_button else HOVER) if self.hovered else SELECTED if self.selected else SURFACE
        fg = '#ffb3b9' if self.close_button else ACCENT if self.selected else TEXT
        self.create_polygon(r, 0, w-r, 0, w, 0, w, r, w, h-r, w, h, w-r, h,
                            r, h, 0, h, 0, h-r, 0, r, 0, 0, smooth=True, fill=bg)
        show_icon = self.icon and h >= 31
        if show_icon:
            self.create_text(w / 2, h * .30, text=self.icon, font=('Segoe UI Symbol', 11), fill=fg)
        self.create_text(w / 2, h * .73 if show_icon else h / 2, text=self.label,
                         font=('Microsoft YaHei UI', 8), fill=fg)
        if self.selected:
            self.create_oval(w-7, 4, w-3, 8, fill=self.indicator, outline='')


def internal_screen_power(output):
    internal = False
    for line in output.splitlines():
        name, _, value = line.strip().partition('=')
        if name == 'connectionType':
            internal = value.casefold() == 'internal'
        elif name == 'powerMode' and internal:
            mode = value.casefold()
            if mode == 'off':
                return False
            if mode in {'on', 'doze', 'dozesuspend', 'doze_suspend'}:
                return True
    return None


class ProjectionControls:
    def __init__(self, root, hwnd, borderless=False, adb_command=None):
        self.hwnd = hwnd
        self.borderless = borderless
        self.drag_origin = None
        self.resize_origin = None
        self.last_layout = None
        self.auto_hide_rail = False
        self.rail_expanded = True
        self.wait_for_rail_exit = False
        self.adb_command = adb_command
        self.power_probe = None
        self.next_probe = self.probe_deadline = 0
        self.screen_on = True
        self.screen_state_known = False
        self.requested_screen_on = None
        self.screen_change_deadline = 0
        self.side = self.panel(root)
        self.rail_tab = self.panel(root)
        self.rail_tab.configure(bg='#293746', cursor='hand2')
        tk.Frame(self.rail_tab, bg='#7792a8', width=2, height=24, cursor='hand2').place(
            relx=.5, rely=.5, anchor='center')
        self.rail_tab.bind('<ButtonRelease-1>', lambda event: self.toggle_rail())
        self.bottom = self.panel(root)
        self.edge_panels = {}
        if borderless:
            for edge in ('n', 's', 'w', 'e', *RESIZE_CURSORS):
                panel = self.panel(root, 0.02)
                panel.configure(cursor=RESIZE_CURSORS.get(edge, 'fleur'))
                if edge in RESIZE_CURSORS:
                    panel.bind('<ButtonPress-1>', lambda event, direction=edge: self.begin_resize(direction))
                    panel.bind('<B1-Motion>', self.resize)
                    panel.bind('<ButtonRelease-1>', self.end_resize)
                else:
                    panel.bind('<ButtonPress-1>', self.begin_drag)
                    panel.bind('<B1-Motion>', self.move)
                    panel.bind('<ButtonRelease-1>', self.end_drag)
                self.edge_panels[edge] = panel

        self.side.bind('<ButtonPress-1>', self.begin_drag)
        self.side.bind('<B1-Motion>', self.move)
        self.side.bind('<ButtonRelease-1>', self.end_drag)
        grip = tk.Frame(self.side, bg=SURFACE, height=20, cursor='fleur')
        grip.pack(fill='x')
        tk.Frame(grip, bg='#596678', height=3, width=18, cursor='fleur').place(relx=.5, rely=.43, anchor='center')
        utility = tk.Frame(self.side, bg=SURFACE)
        utility.pack(fill='x', pady=(0, 5))
        main = tk.Frame(self.side, bg=SURFACE)
        main.pack(fill='x')
        footer = tk.Frame(self.side, bg=SURFACE)
        footer.pack(side='bottom', fill='x', padx=6, pady=(6, 4))
        tk.Frame(footer, bg='#303946', height=1).pack(fill='x', pady=(0, 4))
        self.close_button = RailButton(footer, '×', '結束', self.request_close, close=True)
        self.close_button.pack(fill='x')
        self.rail_buttons = [self.close_button]
        for index, (attr, icon, label, action) in enumerate((
            ('minimize_button', '−', '最小化', self.minimize),
            ('rail_button', '›', '收合', self.toggle_rail),
            ('power_button', '⏻', '熄屏', self.toggle_screen_power),
            ('topmost_button', '↑', '置頂', self.toggle_topmost),
            ('fullscreen_button', '⛶', '全螢幕', self.toggle_fullscreen),
            ('navigation_button', '☰', '三鍵', self.toggle_navigation),
        )):
            button = RailButton(utility if index < 2 else main, icon, label, action,
                                indicator='#ffc789' if attr == 'power_button' else ACCENT)
            button.pack(fill='x', padx=6, pady=(0, 2))
            setattr(self, attr, button)
            self.rail_buttons.append(button)
        tk.Frame(self.side, bg=SURFACE, cursor='fleur').pack(fill='both', expand=True)

        for column, (label, key) in enumerate((('返回', 'B'), ('桌面', 'H'), ('切換', 'S'))):
            self.bottom.columnconfigure(column, weight=1, uniform='navigation')
            button = RailButton(self.bottom, '', label, lambda letter=key: self.shortcut(ord(letter), 0xA4))
            button.grid(row=0, column=column, sticky='ew', padx=3, pady=4)
        self.navigation = False
        self.side.update_idletasks()
        self.bottom.update_idletasks()
        self.side_width = self.side.winfo_reqwidth()
        self.side_min_height = RAIL_FIXED_HEIGHT + len(self.rail_buttons) * RAIL_BUTTON_MIN_HEIGHT
        self.rail_button_height = RAIL_BUTTON_HEIGHT
        self.navigation_height = self.bottom.winfo_reqheight()

    @staticmethod
    def panel(root, opacity=1):
        panel = tk.Toplevel(root, bg=SURFACE)
        panel.withdraw()
        panel.overrideredirect(True)
        if opacity < 1:
            panel.attributes('-alpha', opacity)
        return panel

    def toggle_navigation(self):
        self.navigation = not self.navigation
        self.navigation_button.set_state('三鍵', self.navigation)
        self.update()

    def toggle_screen_power(self):
        if self.requested_screen_on is not None:
            return
        modifiers = (0xA4,) if self.screen_on else (0xA4, 0xA0)
        if self.shortcut(ord('O'), *modifiers):
            self.stop_power_probe()
            now = time.monotonic()
            self.requested_screen_on = not self.screen_on
            self.screen_change_deadline = now + 2
            self.next_probe = now + 0.2
            self.power_button.set_state('切換中', not self.screen_on)

    def set_screen_power(self, on):
        self.screen_on = on
        self.power_button.set_state('亮屏' if not on else '熄屏', not on)

    def stop_power_probe(self):
        if self.power_probe is not None:
            self.power_probe.kill()
            self.power_probe.communicate()
            self.power_probe = None

    def refresh_power_state(self):
        now = time.monotonic()
        if self.requested_screen_on is not None and now >= self.screen_change_deadline:
            power = self.screen_on if self.screen_state_known else self.requested_screen_on
            self.requested_screen_on = None
            self.set_screen_power(power)
        if self.power_probe is not None:
            if self.power_probe.poll() is not None:
                output, _ = self.power_probe.communicate()
                power = internal_screen_power(output) if self.power_probe.returncode == 0 else None
                self.power_probe = None
                if power is not None:
                    self.screen_state_known = True
                    if self.requested_screen_on is None or power == self.requested_screen_on:
                        self.requested_screen_on = None
                        self.set_screen_power(power)
                if self.requested_screen_on is not None:
                    self.next_probe = now + 0.2
            elif now >= self.probe_deadline:
                self.stop_power_probe()
        elif self.adb_command and now >= self.next_probe:
            self.next_probe = now + (0.2 if self.requested_screen_on is not None else 2.5)
            try:
                self.power_probe = subprocess.Popen(
                    [*self.adb_command, 'shell', "dumpsys SurfaceFlinger --displays | grep -E 'connectionType=|powerMode='"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                    encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW,
                )
                self.probe_deadline = now + 1.5
            except OSError:
                pass

    def shortcut(self, key, *modifiers):
        # SDL reads the real modifier state. Transfer focus before sending the shortcut.
        activate(self.hwnd)
        if foreground() != self.hwnd:
            return False
        for code in (*modifiers, key):
            key_event(code, 0, 0, 0)
        for code in reversed((*modifiers, key)):
            key_event(code, 0, 2, 0)
        return True

    def request_close(self):
        post(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE

    def minimize(self):
        show_window(self.hwnd, 6)  # SW_MINIMIZE

    def toggle_rail(self):
        self.auto_hide_rail = not self.auto_hide_rail
        self.wait_for_rail_exit = self.auto_hide_rail
        self.rail_button.set_state('固定' if self.auto_hide_rail else '收合', self.auto_hide_rail)
        self.update()

    def update_rail(self, right, top, bottom):
        if self.drag_origin or self.resize_origin:
            return
        if not self.auto_hide_rail:
            self.rail_expanded = True
            return
        point = wt.POINT()
        if not cursor_pos(ct.byref(point)):
            return
        rail_width = self.side_width if self.rail_expanded or self.wait_for_rail_exit else RAIL_TAB
        inside = right <= point.x < right + rail_width and top <= point.y < bottom
        if self.wait_for_rail_exit and not inside:
            self.wait_for_rail_exit = False
        self.rail_expanded = inside and not self.wait_for_rail_exit

    def toggle_fullscreen(self):
        activate(self.hwnd)
        scan_f11 = 0x00570001
        post(self.hwnd, 0x0100, 0x7A, scan_f11)  # WM_KEYDOWN, F11
        post(self.hwnd, 0x0101, 0x7A, scan_f11 | 0xC0000000)  # WM_KEYUP

    def toggle_topmost(self):
        topmost = bool(style(self.hwnd, -20) & 8)  # WS_EX_TOPMOST
        place(self.hwnd, -2 if topmost else -1, 0, 0, 0, 0, 0x13)
        self.topmost_button.set_state('置頂', bool(style(self.hwnd, -20) & 8))
        activate(self.hwnd)

    def begin_drag(self, event):
        if (event.widget is not self.side and event.widget not in self.edge_panels.values()
                and not isinstance(event.widget, tk.Frame)):
            return
        rect = wt.RECT()
        point = wt.POINT()
        if window_rect(self.hwnd, ct.byref(rect)) and cursor_pos(ct.byref(point)):
            self.drag_origin = (point.x - rect.left, point.y - rect.top)

    def move(self, event):
        point = wt.POINT()
        if self.drag_origin and cursor_pos(ct.byref(point)):
            x, y = self.drag_origin
            place(self.hwnd, None, point.x - x, point.y - y, 0, 0, 0x15)
            self.update()

    def end_drag(self, _event):
        self.drag_origin = None

    def begin_resize(self, edge):
        point = wt.POINT()
        rect = wt.RECT()
        if cursor_pos(ct.byref(point)) and window_rect(self.hwnd, ct.byref(rect)):
            self.resize_origin = (edge, point, rect)

    def resize(self, _event):
        point = wt.POINT()
        if self.resize_origin is None or not cursor_pos(ct.byref(point)):
            return
        edge, start, rect = self.resize_origin
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if min(width, height) <= 0:
            return
        dx, dy = point.x - start.x, point.y - start.y
        horizontal = (dx if 'e' in edge else -dx) if 'e' in edge or 'w' in edge else 0
        vertical = (dy if 's' in edge else -dy) if 's' in edge or 'n' in edge else 0
        change = horizontal / width if abs(horizontal / width) >= abs(vertical / height) else vertical / height
        nav = self.navigation_height if self.navigation else 0
        scale = max(1 + change, 180 / width, max(140, self.side_min_height - nav) / height)
        display = self.display()
        if display:
            scale = min(scale, (display.work.right - display.work.left - self.side_width - 2 * EDGE) / width,
                        (display.work.bottom - display.work.top - nav - 2 * EDGE) / height)
        new_width, new_height = round(width * scale), round(height * scale)
        x = rect.right - new_width if 'w' in edge else rect.left
        y = rect.bottom - new_height if 'n' in edge else rect.top
        place(self.hwnd, None, x, y, new_width, new_height, 0x14)
        self.update()

    def end_resize(self, _event):
        self.resize_origin = None
        self.last_layout = None
        self.update()

    def display(self):
        display = MonitorInfo(size=ct.sizeof(MonitorInfo))
        return display if monitor_info(monitor_from_window(self.hwnd, 2), ct.byref(display)) else None

    def fit_to_work_area(self, rect, work, nav):
        width, height = rect.right - rect.left, rect.bottom - rect.top
        available_width = work.right - work.left - self.side_width - 2 * EDGE
        available_height = work.bottom - work.top - nav - 2 * EDGE
        if min(width, height, available_width, available_height) <= 0:
            return
        needed_scale = max(1, (self.side_min_height - nav) / height)
        scale = min(needed_scale, available_width / width, available_height / height) if self.borderless else 1
        new_width, new_height = round(width * scale), round(height * scale)
        x = max(work.left + EDGE, min(rect.left, work.right - EDGE - self.side_width - new_width))
        y = max(work.top + EDGE, min(rect.top, work.bottom - EDGE - nav - new_height))
        if (x, y, new_width, new_height) != (rect.left, rect.top, width, height):
            place(self.hwnd, None, x, y, new_width, new_height, 0x14)
            window_rect(self.hwnd, ct.byref(rect))

    def update(self):
        self.refresh_power_state()
        rect = wt.RECT()
        display = self.display()
        if display is None or not window_rect(self.hwnd, ct.byref(rect)):
            return
        fullscreen = (rect.left <= display.screen.left and rect.right >= display.screen.right
                      and rect.top <= display.screen.top and rect.bottom >= display.screen.bottom)
        if minimized(self.hwnd) or fullscreen:
            self.side.withdraw()
            self.rail_tab.withdraw()
            self.bottom.withdraw()
            for panel in self.edge_panels.values():
                panel.withdraw()
            return

        nav = self.navigation_height if self.navigation else 0
        layout = (rect.right - rect.left, rect.bottom - rect.top, nav, display.work.left,
                  display.work.top, display.work.right, display.work.bottom)
        if layout != self.last_layout and not (self.drag_origin or self.resize_origin):
            self.fit_to_work_area(rect, display.work, nav)
            self.last_layout = (rect.right - rect.left, rect.bottom - rect.top, *layout[2:])

        left, top, video_right, video_bottom = rect.left, rect.top, rect.right, rect.bottom
        bottom = video_bottom + nav
        self.update_rail(video_right, top, bottom)
        rail_width = self.side_width if self.rail_expanded else RAIL_TAB
        right = video_right + rail_width
        width, height = right - left, bottom - top
        e = EDGE
        zones = {
            'n': (left, top - e, width, e), 's': (left, bottom, width, e),
            'w': (left - e, top, e, height), 'e': (right, top, e, height),
            'nw': (left - e, top - e, e, e), 'ne': (right, top - e, e, e),
            'sw': (left - e, bottom, e, e), 'se': (right, bottom, e, e),
        }
        for direction, panel in self.edge_panels.items():
            self.show_panel(panel, *zones[direction])
        if self.rail_expanded:
            self.rail_tab.withdraw()
            card_height = max(RAIL_BUTTON_MIN_HEIGHT, min(RAIL_BUTTON_HEIGHT,
                              (height - RAIL_FIXED_HEIGHT) // len(self.rail_buttons)))
            if card_height != self.rail_button_height:
                self.rail_button_height = card_height
                for button in self.rail_buttons:
                    button.configure(height=card_height)
            self.show_panel(self.side, video_right, top, rail_width, height)
        else:
            self.side.withdraw()
            self.show_panel(self.rail_tab, video_right, top, rail_width, height)
        if nav:
            self.show_panel(self.bottom, left, video_bottom, video_right - left, nav)
        else:
            self.bottom.withdraw()

    def show_panel(self, panel, x, y, width, height):
        if panel.state() == 'withdrawn':
            panel.geometry(f'{width}x{height}')
            hwnd = ancestor(panel.winfo_id(), 2)
            set_style(hwnd, -20, style(hwnd, -20) | 0x08000000)
            set_window_owner(hwnd, -8, self.hwnd)  # GWLP_HWNDPARENT on a top-level sets its owner.
            panel.deiconify()
        hwnd = ancestor(panel.winfo_id(), 2)
        if get_window(hwnd, 4) != self.hwnd:  # Tk can create the wrapper while mapping.
            set_window_owner(hwnd, -8, self.hwnd)
        place(hwnd, None, x, y, width, height, 0x14)

    def destroy(self):
        self.stop_power_probe()
        self.side.destroy()
        self.rail_tab.destroy()
        self.bottom.destroy()
        for panel in self.edge_panels.values():
            panel.destroy()
