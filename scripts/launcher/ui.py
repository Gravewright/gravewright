"""Small native desktop UI. No browser server or third-party GUI framework."""
import queue
import tkinter as tk
from tkinter import ttk

from scripts.launcher.core import Controller, read_settings, save_settings
from scripts.launcher import update_notice
from scripts.launcher.languages import LANGUAGES, LAUNCHER, UPDATE_NOTICE


class Window:
    def __init__(self, root, project):
        self.root = root
        self.controller = Controller(project)
        self.settings = read_settings(project)
        self.state = 'idle'
        self.closing = False
        self.notice, self.notice_checked = update_notice.read(project), 0
        self.check_failed = False
        self.root.title('Gravewright Launcher')
        self.root.geometry('760x620')
        self.root.minsize(620, 560)
        self.root.configure(bg='#10171b')
        self.root.option_add('*Font', ('Helvetica', -14))
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', background='#10171b', foreground='#ddd8cc', font=('Helvetica', -14))
        style.configure('TButton', padding=(14, 10), background='#242e34')
        style.map('TButton', background=[('active', '#35424b')], foreground=[('disabled', '#7e878a')])
        style.configure('Primary.TButton', background='#bd9c59', foreground='#10171b')
        style.map('Primary.TButton', background=[('active', '#d3b575')])
        style.configure('TEntry', fieldbackground='#20292e', foreground='#eee8db')
        style.configure('TCombobox', fieldbackground='#20292e', foreground='#eee8db')
        style.configure('TProgressbar', background='#bd9c59', troughcolor='#242e34')
        self.root.protocol('WM_DELETE_WINDOW', self.request_close)
        self.root.bind('<Escape>', lambda event: self.dismiss())
        self.frame = ttk.Frame(root, padding=24)
        self.frame.pack(fill='both', expand=True)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(8, weight=1)
        ttk.Label(self.frame, text='Gravewright', font=('Georgia', -32)).grid(row=0, sticky='w')
        self.subtitle = ttk.Label(self.frame)
        self.subtitle.grid(row=1, sticky='w', pady=(4, 22))
        self.status = ttk.Label(self.frame, wraplength=650, font=('Helvetica', -16))
        self.status.grid(row=2, sticky='w', pady=(0, 12))
        self.progress = ttk.Progressbar(self.frame, maximum=7)
        self.progress.grid(row=3, sticky='ew', pady=(0, 20))
        actions = ttk.Frame(self.frame)
        actions.grid(row=4, sticky='ew')
        self.primary = ttk.Button(actions, style='Primary.TButton', command=self.primary_action)
        self.primary.pack(side='left')
        self.open = ttk.Button(actions, command=lambda: self.open_url())
        self.open.pack(side='left', padx=8)
        self.options = ttk.Button(actions, command=self.show_settings)
        self.options.pack(side='right')
        maintenance = ttk.Frame(self.frame)
        maintenance.grid(row=5, sticky='ew', pady=(16, 10))
        self.check = ttk.Button(maintenance, command=lambda: self.begin('check'))
        self.check.pack(side='left')
        self.repair = ttk.Button(maintenance, command=lambda: self.begin('repair'))
        self.repair.pack(side='left', padx=8)
        self.logs = ttk.Button(maintenance, command=lambda: self.controller.open_external(self.controller.directory))
        self.logs.pack(side='right')
        updates = ttk.Frame(self.frame)
        updates.grid(row=6, sticky='ew', pady=(0, 12))
        self.updates = ttk.Button(updates, command=self.open_updates)
        self.updates.pack(side='left')
        self.update_hint = ttk.Label(updates, wraplength=380)
        self.update_hint.pack(side='left', padx=12)
        self.update_view = ttk.Button(updates, command=self.show_update)
        self.details_label = ttk.Label(self.frame)
        self.details_label.grid(row=7, sticky='w', pady=(0, 6))
        details = ttk.Frame(self.frame)
        details.grid(row=8, sticky='nsew')
        self.details = tk.Text(details, height=8, wrap='word', bg='#182126', fg='#c9c7bc',
                               insertbackground='#ddd8cc', relief='flat', padx=10, pady=10, state='disabled')
        scroll = ttk.Scrollbar(details, command=self.details.yview)
        self.details.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.details.pack(fill='both', expand=True)
        ttk.Label(self.frame, text=str(project), wraplength=650).grid(row=9, sticky='w', pady=(12, 0))
        self.panel = None
        self.refresh()
        try:
            self.controller.acquire()
        except OSError:
            self.status.configure(text=self.t(29))
            for button in (self.primary, self.check, self.repair, self.options):
                button.configure(state='disabled')
            self.root.protocol('WM_DELETE_WINDOW', self.root.destroy)
            return
        self.check_updates()
        self.root.after(150, self.poll)

    def t(self, index):
        return LAUNCHER[self.settings['language']][index]

    def refresh(self):
        self.subtitle.configure(text=self.t(0))
        self.primary.configure(text=self.t(3 if self.controller.url else 1 if self.controller.prepared else 2))
        for button, index in ((self.open, 4), (self.options, 8), (self.check, 5), (self.repair, 6), (self.logs, 7), (self.updates, 31)):
            button.configure(text=self.t(index))
        self.details_label.configure(text=self.t(27))
        texts = UPDATE_NOTICE[self.settings['language']]
        if self.controller.checking:
            self.update_hint.configure(text=texts['checking'])
        elif self.check_failed:
            self.update_hint.configure(text=texts['failed'])
        elif self.notice:
            self.update_hint.configure(text=update_notice.headline(self.notice, self.settings['language']))
        else:
            self.update_hint.configure(text=self.t(32))
        if not self.check_failed and self.notice and self.notice['status'] == 'available' and (
                update_notice.describe(self.notice, self.settings['language'])[1]):
            self.update_view.configure(text=texts['view'])
            self.update_view.pack(side='right')
        else:
            self.update_view.pack_forget()
        busy = self.controller.busy
        for button in (self.options, self.check, self.repair):
            button.configure(state='disabled' if busy else 'normal')
        self.primary.configure(state='disabled' if busy and (not self.controller.url or self.state == 'stopping') else 'normal')
        self.open.configure(state='normal' if self.controller.url and self.state != 'stopping' else 'disabled')
        self.updates.configure(state='disabled' if self.controller.checking or (busy and not self.controller.url) else 'normal')
        states = {'idle': 14, 'preparing': 15, 'starting': 16, 'checking': 17, 'ready': 18,
                  'stopping': 19, 'error': 20, 'checked': 21}
        self.status.configure(text=self.t(states.get(self.state, 14)))

    def append(self, text):
        self.details.configure(state='normal')
        self.details.insert('end', text + '\n')
        if int(self.details.index('end-1c').split('.')[0]) > 500:
            self.details.delete('1.0', '100.0')
        self.details.see('end')
        self.details.configure(state='disabled')

    def begin(self, action):
        self.state = 'starting'
        self.progress.configure(mode='indeterminate')
        self.progress.start(12)
        self.controller.begin(action, self.settings)
        self.refresh()

    def primary_action(self):
        if self.controller.url:
            self.controller.stop()
        else:
            self.begin('start')

    def open_url(self):
        if self.controller.url:
            self.controller.open_external(self.controller.url)

    def open_updates(self):
        if self.controller.url:
            self.controller.open_external(self.controller.url + '/inside?section=administration&tab=updates')
        if not self.check_updates() and not self.controller.busy:
            # The analysis needs the prepared installation and its database.
            self.begin('check')

    def check_updates(self):
        started = self.controller.check_updates()
        if started:
            self.check_failed = False
            self.refresh()
        return started

    def poll(self):
        self.controller.heartbeat()
        for _ in range(100):
            try:
                kind, value = self.controller.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'log':
                self.append(value)
            elif kind == 'state':
                self.state = value
                if value in ('starting', 'checking', 'stopping'):
                    self.progress.configure(mode='indeterminate')
                    self.progress.start(12)
            elif kind == 'progress':
                self.progress.stop()
                self.progress.configure(mode='determinate', value=value)
            elif kind == 'ready':
                self.state = 'ready'
                self.progress.stop()
                self.progress.configure(mode='determinate', value=7)
                if self.settings['browser']:
                    self.open_url()
                self.check_updates()
            elif kind == 'error':
                self.state = 'error'
                self.append(value)
            elif kind == 'updates':
                self.check_failed = bool(value)
                if value:
                    self.append(value)
                self.notice = update_notice.read(self.controller.root)
            elif kind == 'done':
                self.progress.stop()
                self.state = 'error' if self.controller.failure else 'idle' if value == 'start' else 'checked'
                if self.closing:
                    self.controller.close()
                    self.root.destroy()
                    return
                if value != 'start' and not self.controller.failure:
                    self.check_updates()
            self.refresh()
        self.notice_checked += 1
        if self.notice_checked >= 25:  # Every five seconds: the VTT writes it while running.
            self.notice_checked = 0
            notice = update_notice.read(self.controller.root)
            if notice != self.notice:
                self.notice = notice
                self.refresh()
        self.root.after(200, self.poll)

    def dismiss(self):
        if self.panel:
            self.panel.grab_release()
            self.panel.destroy()
            self.panel = None
            self.primary.focus_set()

    def overlay(self):
        self.dismiss()
        self.panel = ttk.Frame(self.frame, padding=24, relief='ridge', borderwidth=2)
        self.panel.place(relx=.5, rely=.5, anchor='center', relwidth=1)
        # A panel that is not on screen yet refuses the grab and would not open.
        self.panel.update_idletasks()
        self.panel.grab_set()
        panel = self.panel

        def focus_controls():
            if self.panel is not panel:
                return
            controls = [child for child in panel.winfo_children()
                        if isinstance(child, (ttk.Button, ttk.Entry, ttk.Combobox, ttk.Checkbutton))]
            def move(event, offset):
                index = controls.index(event.widget) if event.widget in controls else 0
                controls[(index + offset) % len(controls)].focus_set()
                return 'break'
            for child in controls:
                child.bind('<Tab>', lambda event: move(event, 1))
                child.bind('<Shift-Tab>', lambda event: move(event, -1))
                child.bind('<ISO_Left_Tab>', lambda event: move(event, -1))
            if controls:
                controls[0].focus_set()
        self.root.after_idle(focus_controls)
        return self.panel

    def show_update(self):
        texts = UPDATE_NOTICE[self.settings['language']]
        summary, groups = update_notice.describe(self.notice, self.settings['language'])
        panel = self.overlay()
        ttk.Label(panel, text=texts['available'].format(version=self.notice['availableVersion']),
                  font=('Helvetica', -20)).pack(anchor='w', pady=(0, 6))
        ttk.Label(panel, text=summary, wraplength=640).pack(anchor='w', pady=(0, 12))
        ttk.Button(panel, text=self.t(30), command=self.dismiss).pack(side='bottom', anchor='e', pady=(12, 0))
        body = ttk.Frame(panel)
        body.pack(fill='both', expand=True)
        view = tk.Text(body, height=15, wrap='word', bg='#182126', fg='#ddd8cc', relief='flat', padx=12, pady=10)
        view.tag_configure('title', font=('Helvetica', -15, 'bold'), foreground='#d3b575', spacing1=8, spacing3=4)
        view.tag_configure('note', foreground='#9aa3a5', lmargin1=14, lmargin2=14)
        view.tag_configure('item', lmargin2=14, spacing1=4)
        for title, rows in groups:
            view.insert('end', f'{title}\n', 'title')
            for text, note in rows:
                view.insert('end', f'• {text}\n', 'item')
                if note:
                    view.insert('end', f'{note}\n', 'note')
        view.configure(state='disabled')
        scroll = ttk.Scrollbar(body, command=view.yview)
        view.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        view.pack(side='left', fill='both', expand=True)

    def show_settings(self):
        panel = self.overlay()
        ttk.Label(panel, text=self.t(8), font=('Helvetica', -20)).pack(anchor='w', pady=(0, 16))
        ttk.Label(panel, text=self.t(9)).pack(anchor='w')
        language = ttk.Combobox(panel, values=LANGUAGES, state='readonly')
        language.set(self.settings['language'])
        language.pack(fill='x', pady=(4, 10))
        ttk.Label(panel, text=self.t(33), wraplength=560).pack(anchor='w', pady=(0, 12))
        ttk.Label(panel, text=self.t(10)).pack(anchor='w')
        port = ttk.Entry(panel)
        port.insert(0, str(self.settings['port']))
        port.pack(fill='x', pady=(4, 12))
        browser = tk.BooleanVar(value=self.settings['browser'])
        ttk.Checkbutton(panel, text=self.t(11), variable=browser).pack(anchor='w')
        error = ttk.Label(panel, wraplength=560)
        error.pack(anchor='w', pady=10)

        def save():
            try:
                self.settings = save_settings(self.controller.root, {
                    'language': language.get(), 'port': port.get(), 'browser': browser.get()})
            except ValueError:
                error.configure(text=self.t(26))
                return
            except OSError as failure:
                error.configure(text=str(failure))
                return
            self.dismiss()
            self.refresh()

        ttk.Button(panel, text=self.t(12), command=save, style='Primary.TButton').pack(side='left')
        ttk.Button(panel, text=self.t(13), command=self.dismiss).pack(side='right')
        language.focus_set()

    def request_close(self):
        if not self.controller.busy:
            self.controller.close()
            self.root.destroy()
        elif self.controller.session:
            panel = self.overlay()
            ttk.Label(panel, text=self.t(22), wraplength=560).pack(pady=(0, 16))

            def stop():
                self.closing = True
                self.dismiss()
                self.controller.stop()

            ttk.Button(panel, text=self.t(23), command=stop).pack(side='left')
            ttk.Button(panel, text=self.t(24), command=self.dismiss).pack(side='right')
        else:
            self.append(self.t(25))
