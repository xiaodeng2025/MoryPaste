import tkinter as tk
from math import sqrt
from tkinter import ttk


BG = '#f5f5f7'
WHITE = '#ffffff'
INK = '#1d1d1f'
MUTED = '#8e8e93'
LINE = '#e5e5ea'
TRACK = '#ededf1'
BLUE = '#2563eb'
TINT = '#eaf2ff'
FONT = 'Microsoft YaHei UI'


def rounded(canvas, left, top, right, bottom, radius, **options):
    return canvas.create_polygon(
        left + radius, top, right - radius, top, right, top, right, top + radius,
        right, bottom - radius, right, bottom, right - radius, bottom, left + radius,
        bottom, left, bottom, left, bottom - radius, left, top + radius, left, top,
        smooth=True, **options,
    )


def pill_image(window, width, height, fill, border, radius, knob=None, trailing=0, matte=None):
    img = tk.PhotoImage(master=window, width=width + trailing, height=height)
    if matte:
        img.put(matte, (0, 0, width, height))
    for y in range(height):
        distance = max(radius - y - .5, y - height + radius + .5, 0)
        inset = round(radius - sqrt(max(0, radius ** 2 - distance ** 2)))
        img.put(border, (inset, y, width - inset, y + 1))
        if 0 < y < height - 1 and width - 2 * inset > 2:
            inner_radius = radius - 1
            inner_inset = 1 + round(inner_radius - sqrt(max(0, inner_radius ** 2 - distance ** 2)))
            img.put(fill, (inner_inset, y, width - inner_inset, y + 1))
    if knob is not None:
        for y in range(3, height - 3):
            dy = y + .5 - height / 2
            half = round(sqrt((height / 2 - 3) ** 2 - dy ** 2))
            if half:
                img.put(WHITE, (knob - half, y, knob + half, y + 1))
    return img


def install_styles(window):
    style = ttk.Style(window)
    style.theme_use('clam')
    style.configure('.', font=(FONT, 10))
    style.configure('Page.TFrame', background=BG)
    style.configure('Card.TFrame', background=WHITE)
    style.configure('Segment.TFrame', background=TRACK)
    style.configure('Heading.TLabel', background=BG, foreground=INK, font=(FONT, 21, 'bold'))
    style.configure('Subtitle.TLabel', background=BG, foreground=MUTED)
    style.configure('CardHeading.TLabel', background=WHITE, foreground=INK, font=(FONT, 11, 'bold'))
    style.configure('Setting.TLabel', background=WHITE, foreground=INK)
    style.configure('CardNote.TLabel', background=WHITE, foreground=MUTED, font=(FONT, 9))
    style.configure('Hint.TLabel', background=WHITE, foreground=MUTED, font=(FONT, 8))
    style.configure('Wireless.TNotebook', background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure('Wireless.TNotebook.Tab', padding=(12, 6), foreground=MUTED)
    style.layout('Wireless.TNotebook.Tab', [('Notebook.tab', {'sticky': 'nsew', 'children': [
        ('Notebook.padding', {'sticky': 'nsew', 'children': [('Notebook.label', {'sticky': 'nsew'})]})]})])
    style.map('Wireless.TNotebook.Tab', background=[('selected', WHITE), ('!selected', BG)],
              foreground=[('selected', BLUE), ('!selected', MUTED)])
    style.configure('Wireless.TEntry', padding=(8, 5), fieldbackground=WHITE, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, foreground=INK)
    field_fill = '#fafafa'
    style.configure('Picker.TCombobox', padding=(8, 2), fieldbackground=field_fill, foreground=INK)
    style.map('Picker.TCombobox', fieldbackground=[('disabled', BG), ('readonly', field_fill)],
              foreground=[('disabled', MUTED), ('readonly', INK)],
              selectbackground=[('readonly', field_fill)], selectforeground=[('readonly', INK)])
    images = []
    field, field_disabled, field_focus = [pill_image(window, 18, 18, fill, edge, 6, matte=WHITE)
                                          for fill, edge in ((field_fill, LINE), (BG, LINE), (field_fill, BLUE))]
    arrow = tk.PhotoImage(master=window, width=24, height=12)
    for i in range(4):
        arrow.put(MUTED, (8 + i, 4 + i, 10 + i, 5 + i))
        arrow.put(MUTED, (14 - i, 4 + i, 16 - i, 5 + i))
    images.extend((field, field_disabled, field_focus, arrow))
    style.element_create('Picker.field', 'image', field, ('disabled', field_disabled), ('focus', field_focus),
                         border=6, sticky='nsew')
    style.element_create('Picker.downarrow', 'image', arrow, sticky='')
    style.layout('Picker.TCombobox', [('Picker.field', {'sticky': 'nsew', 'children': [
        ('Picker.downarrow', {'side': 'right', 'sticky': ''}), ('Combobox.padding', {'sticky': 'nsew', 'children': [
            ('Combobox.textarea', {'sticky': 'nsew'})]})]})])
    for name, matte, palette in (
        ('Primary', BG, ((BLUE, BLUE), ('#1d4ed8', '#1d4ed8'), ('#dbe5f5', '#dbe5f5'), (BLUE, '#12398e'))),
        ('Secondary', WHITE, ((BG, LINE), (TINT, '#b8cffa'), (BG, BG), (BG, BLUE))),
        ('Link', BG, ((BG, BG), (TINT, TINT), (BG, BG), (BG, BLUE))),
    ):
        normal, hover, disabled, focused = [pill_image(window, 18, 18, *colors, 6, matte=matte) for colors in palette]
        images.extend((normal, hover, disabled, focused))
        style.element_create(f'{name}.rounded', 'image', normal, ('disabled', disabled),
                             ('focus', focused), ('active', hover), border=6, sticky='nsew')
        style.layout(f'{name}.TButton', [(f'{name}.rounded', {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nswe'})]})]})])
        padding = {'Primary': (13, 4), 'Secondary': (8, 2), 'Link': (4, 0)}[name]
        style.configure(f'{name}.TButton', padding=padding,
                        width=0, foreground=WHITE if name == 'Primary' else BLUE)
        style.map(f'{name}.TButton', foreground=[('disabled', '#63748a')])
    normal, hover, disabled, focused, selected, selected_focus = [
        pill_image(window, 18, 18, fill, border, 6, matte=TRACK) for fill, border in
        ((TRACK, TRACK), ('#e6e6eb', '#e6e6eb'), (TRACK, TRACK), (TRACK, BLUE), (WHITE, LINE), (WHITE, BLUE))
    ]
    images.extend((normal, hover, disabled, focused, selected, selected_focus))
    style.element_create('Mode.rounded', 'image', normal, ('disabled', disabled),
                         ('selected focus', selected_focus), ('selected', selected),
                         ('focus', focused), ('active', hover), border=6, sticky='nsew')
    style.layout('Mode.TRadiobutton', [('Mode.rounded', {'sticky': 'nsew', 'children': [
        ('Radiobutton.padding', {'sticky': 'nsew', 'children': [('Radiobutton.label', {'sticky': 'nswe'})]})]})])
    style.configure('Mode.TRadiobutton', padding=(6, 1), background=TRACK, foreground=INK,
                    font=(FONT, 9), anchor='center')
    style.map('Mode.TRadiobutton', foreground=[('disabled', '#6c6c70'), ('selected', INK)])
    off = pill_image(window, 36, 20, '#c7c7cc', '#c7c7cc', 10, 10)
    on = pill_image(window, 36, 20, BLUE, BLUE, 10, 26)
    off_focus = pill_image(window, 36, 20, '#c7c7cc', BLUE, 10, 10)
    on_focus = pill_image(window, 36, 20, BLUE, '#163b90', 10, 26)
    images.extend((off, on, off_focus, on_focus))
    style.element_create('Toolbox.switch', 'image', off, ('selected focus', on_focus),
                         ('focus', off_focus), ('selected', on), sticky='w')
    style.layout('Switch.TCheckbutton', [('Checkbutton.padding', {'sticky': 'nswe', 'children': [
        ('Toolbox.switch', {'side': 'left'})]})])
    style.configure('Switch.TCheckbutton', background=WHITE, foreground=INK, padding=(0, 3))
    window.toolbox_style_images = images


class Card(tk.Canvas):
    def __init__(self, parent, segment=False):
        super().__init__(parent, bg=WHITE if segment else BG, highlightthickness=0, height=1, width=1)
        self.segment = segment
        self.content = ttk.Frame(self, style='Segment.TFrame' if segment else 'Card.TFrame')
        self.content.pack(fill='both', expand=True, padx=3 if segment else 15, pady=3 if segment else 11)
        self.bind('<Configure>', self.redraw)

    def redraw(self, event):
        self.delete('card')
        rounded(self, 1, 1, event.width - 1, event.height - 1, 8 if self.segment else 11,
                fill=TRACK if self.segment else WHITE, outline='' if self.segment else LINE, tags='card')


class ToolTile(tk.Canvas):
    def __init__(self, parent, title, description, command, icon='▯'):
        super().__init__(parent, bg=BG, width=1, height=82, highlightthickness=0, cursor='hand2', takefocus=True)
        self.title, self.description, self.icon = title, description, icon
        self.command = command
        self.hovered = False
        self.bind('<Configure>', self.draw)
        self.bind('<FocusIn>', self.draw)
        self.bind('<FocusOut>', self.draw)
        self.bind('<Enter>', lambda event: self.set_hover(True))
        self.bind('<Leave>', lambda event: self.set_hover(False))
        for event in ('<ButtonRelease-1>', '<Return>', '<space>'):
            self.bind(event, lambda event: self.command())

    def set_hover(self, hovered):
        self.hovered = hovered
        self.draw()

    def draw(self, _event=None):
        self.delete('all')
        width = self.winfo_width()
        rounded(self, 1, 1, width - 1, 80, 11, fill='#f9fbff' if self.hovered else WHITE,
                outline=BLUE if self.focus_get() is self else LINE)
        rounded(self, 16, 19, 59, 62, 10, fill=TINT, outline='')
        self.create_text(37, 39, text=self.icon, font=('Segoe UI Symbol', 19), fill=BLUE)
        self.create_text(73, 31, anchor='w', text=self.title, font=(FONT, 12, 'bold'), fill=INK)
        self.create_text(73, 52, anchor='w', text=self.description, font=(FONT, 9), fill=MUTED,
                         width=max(1, width - 108))
        self.create_text(width - 22, 41, text='›', font=(FONT, 18), fill=MUTED)


class StatusBadge(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, width=86, height=23, bg=WHITE, highlightthickness=0)

    def set_status(self, state):
        label, color, fill = {
            'device': ('已连接', '#087856', '#e5f7ef'),
            'unauthorized': ('待授权', '#965600', '#fff3de'),
            'offline': ('已断开', '#59677c', '#edf1f6'),
        }.get(state, ('未连接', '#59677c', '#edf1f6'))
        self.delete('all')
        rounded(self, 0, 0, 84, 22, 11, fill=fill, outline='')
        self.create_oval(10, 8, 16, 14, fill=color, outline='')
        self.create_text(24, 11, anchor='w', text=label, fill=color, font=(FONT, 9))
