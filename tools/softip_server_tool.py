"""Windows interface for publishing signed SoftIP folder updates."""
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import onedir_publisher as publisher
from update_protocol import UpdateError, version_tuple

TOOL_VERSION = '1.1.0'
ASSETS = (Path(sys._MEIPASS) if getattr(sys, 'frozen', False)
          else Path(__file__).resolve().parents[1] / 'app') / 'assets'


class ServerTool:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title('SoftIP · Máy chủ')
        self.root.minsize(710, 600)
        self.root.configure(background='#f0f4f8', padx=24, pady=20)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.events = queue.Queue()
        self.busy = False
        self.checked = None
        self.source = tk.StringVar()
        self.share = tk.StringVar(value=str(Path.home() / 'Documents/SoftIP-Update'))
        self.current = tk.StringVar(value='—')
        self.bridge = tk.StringVar(value='—')
        self.selected = tk.StringVar(value='—')
        self.status = tk.StringVar(value='Đang đọc kênh cập nhật…')
        self._layout()
        self.source.trace_add('write', self.invalidate)
        self.share.trace_add('write', self.invalidate_channel)
        self.root.after(80, self.handle_events)
        self.root.after(0, self.check)

    def _layout(self):
        style = ttk.Style(self.root)
        style.configure('.', font=('Segoe UI', 10))
        style.configure('TButton', padding=(10, 6))
        style.configure('TEntry', padding=(7, 6))
        style.configure('Surface.TFrame', background='white')
        style.configure('Surface.TLabel', background='white', foreground='#172941')
        style.configure('Meta.TLabel', background='white', foreground='#4a617a')
        style.configure('Value.TLabel', background='white', foreground='#0959a4', font=('Segoe UI', 15, 'bold'))
        style.configure('Hint.TLabel', background='#f0f4f8', foreground='#445a73')
        header = ttk.Frame(self.root, style='Surface.TFrame', padding=12)
        header.pack(fill='x', pady=(0, 14))
        try:
            self.root.iconbitmap(str(ASSETS / 'softip-ribbon-s.ico'))
            icon = tk.PhotoImage(file=str(ASSETS / 'softip-brand.png'))
            divisor = max(1, icon.width() // 43)
            self.logo = icon.subsample(divisor, divisor)
            ttk.Label(header, image=self.logo, style='Surface.TLabel').pack(side='left', padx=(0, 14))
        except tk.TclError:
            pass
        heading = ttk.Frame(header, style='Surface.TFrame')
        heading.pack(side='left', fill='x')
        ttk.Label(heading, text='Phát hành cập nhật', style='Surface.TLabel',
                  font=('Segoe UI', 19, 'bold')).pack(anchor='w')
        ttk.Label(heading, text='Chọn bộ SoftIP hoàn chỉnh để phát hành qua mạng LAN.',
                  style='Meta.TLabel').pack(anchor='w', pady=(3, 0))

        versions = ttk.Frame(self.root, padding=14, style='Surface.TFrame')
        versions.pack(fill='x', pady=(0, 14))
        for column, (label, value) in enumerate([
            ('Đang phát hành (onedir)', self.current),
            ('Bản đã chọn', self.selected),
            ('Kênh chuyển tiếp', self.bridge),
        ]):
            versions.columnconfigure(column, weight=1)
            ttk.Label(versions, text=label, style='Meta.TLabel').grid(row=0, column=column, sticky='w')
            ttk.Label(versions, textvariable=value, style='Value.TLabel').grid(row=1, column=column, sticky='w')

        form = ttk.Frame(self.root, padding=14, style='Surface.TFrame')
        form.pack(fill='x')
        form.columnconfigure(0, weight=1)
        self.inputs = []
        for row, (label, variable) in enumerate([
            ('Bộ SoftIP mới (thư mục chứa SoftIP.exe và _internal)', self.source),
            ('Thư mục cập nhật trên máy chủ', self.share),
        ]):
            ttk.Label(form, text=label, style='Surface.TLabel').grid(row=2*row, column=0, sticky='w')
            entry = ttk.Entry(form, textvariable=variable)
            entry.grid(row=2*row+1, column=0, sticky='ew', pady=(4, 12))
            pick = ttk.Button(form, text='Chọn…', command=lambda item=variable: self.choose(item))
            pick.grid(row=2*row+1, column=1, padx=(8, 0), pady=(4, 12))
            self.inputs.extend((entry, pick))
        ttk.Label(form, text='Nội dung thay đổi (có thể để trống)',
                  style='Surface.TLabel').grid(row=4, column=0, sticky='w')
        self.notes = tk.Text(form, height=3, undo=True, wrap='word', font=('Segoe UI', 10),
                             relief='solid', borderwidth=1, padx=6, pady=5)
        self.notes.grid(row=5, column=0, columnspan=2, sticky='ew', pady=(4, 0))
        self.inputs.append(self.notes)

        actions = ttk.Frame(self.root)
        actions.pack(fill='x', pady=(12, 8))
        self.check_button = ttk.Button(actions, text='Kiểm tra', command=self.check)
        self.check_button.pack(side='left')
        self.open_button = ttk.Button(actions, text='Mở kênh onedir', command=self.open_channel)
        self.open_button.pack(side='left', padx=(8, 0))
        self.publish_button = ttk.Button(actions, text='Phát hành cập nhật', command=self.confirm_publish)
        self.publish_button.pack(side='right')
        self.publish_button.state(['disabled'])
        self.progress = ttk.Progressbar(self.root)
        self.progress.pack(fill='x', pady=(0, 8))
        ttk.Label(self.root, textvariable=self.status, style='Hint.TLabel', wraplength=654,
                  justify='left').pack(anchor='w', fill='x')
        ttk.Label(self.root, text=f'SoftIP Tools {TOOL_VERSION}', style='Hint.TLabel').pack(side='bottom', anchor='w')

    def close(self):
        if self.busy:
            self.root.bell()
            return
        self.root.destroy()

    def choose(self, variable):
        directory = filedialog.askdirectory(parent=self.root, mustexist=True)
        if directory:
            variable.set(directory)
            self.check()

    def invalidate(self, *_):
        self.checked = None
        self.selected.set('—')
        self.publish_button.state(['disabled'])
        self.status.set('Bấm Kiểm tra để xác minh đường dẫn và phiên bản.')

    def invalidate_channel(self, *_):
        self.current.set('—')
        self.bridge.set('—')
        self.invalidate()

    def open_channel(self):
        try:
            channel = publisher.safe_local_path(Path(self.share.get().strip()) / 'onedir')
            if not channel.is_dir():
                raise OSError()
            os.startfile(str(channel))
        except (UpdateError, OSError):
            messagebox.showerror('SoftIP · Máy chủ', 'Không mở được thư mục onedir đã chọn.', parent=self.root)

    def check(self):
        if self.busy:
            return
        share = Path(self.share.get().strip())
        source = self.source.get().strip()

        def inspect():
            current, bridge = publisher.current_versions(share)
            self.events.put(('channel', (current, bridge)))
            selected = publisher.candidate_version(Path(source)) if source else None
            return current, selected

        self.checked = None
        self.selected.set('—')
        self.current.set('—')
        self.bridge.set('—')
        self.start('check', 'Đang kiểm tra gói đã phát hành…', inspect)

    def confirm_publish(self):
        if self.busy or not self.checked:
            return
        current, selected = self.checked
        source, share = Path(self.source.get().strip()), Path(self.share.get().strip())
        notes = self.notes.get('1.0', 'end-1c').strip()
        if not messagebox.askyesno('Phát hành cập nhật',
            f'Đưa SoftIP {selected} lên kênh onedir?\n\nPhiên bản hiện tại {current}\nThư mục {share}',
            default='no', parent=self.root):
            return

        def publish_selected():
            return publisher.publish(
                source, share, notes, expected_current=current, expected_candidate=selected,
                report=lambda message: self.events.put(('status', message)),
            )

        self.start('publish', 'Đang chuẩn bị phát hành…', publish_selected)

    def start(self, action, status, job):
        if self.busy:
            return
        self.set_busy(True)
        self.status.set(status)

        def run():
            try:
                self.events.put((action, job()))
            except UpdateError as error:
                self.events.put(('error', (action, str(error))))
            except OSError:
                self.events.put(('error', (action, 'Không đọc hoặc ghi được tệp. Anh kiểm tra đường dẫn, quyền ghi và dung lượng trống.')))
            except Exception:
                self.events.put(('error', (action, 'Không hoàn tất được thao tác. Anh kiểm tra bộ SoftIP và thư mục cập nhật.')))

        threading.Thread(target=run, daemon=False).start()

    def set_busy(self, busy):
        self.busy = busy
        for widget in (*self.inputs, self.check_button, self.open_button, self.publish_button):
            widget.configure(state='disabled' if busy else 'normal')
        if not busy and not self.checked:
            self.publish_button.state(['disabled'])
        if busy:
            self.progress.configure(mode='indeterminate')
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(mode='determinate', value=0)

    def handle_events(self):
        while not self.events.empty():
            action, result = self.events.get_nowait()
            if action == 'status':
                self.status.set(result)
            elif action == 'channel':
                self.current.set(result[0])
                self.bridge.set(result[1] or '—')
            elif action == 'check':
                current, selected = result
                if selected and version_tuple(selected) > version_tuple(current):
                    self.checked = result
                    self.status.set('Bộ SoftIP hợp lệ. Anh có thể bấm Phát hành cập nhật.')
                elif selected:
                    self.status.set('Bản đã chọn phải mới hơn phiên bản đang phát hành.')
                else:
                    self.status.set('Kênh onedir hợp lệ. Chọn thư mục bộ SoftIP khi có bản mới.')
                self.selected.set(selected or '—')
                self.set_busy(False)
            elif action == 'publish':
                version, backup = result
                self.current.set(version)
                self.checked = None
                self.set_busy(False)
                self.status.set(f'Đã phát hành SoftIP {version}. Bản dự phòng nằm tại {backup}.')
            elif action == 'error':
                operation, message = result
                self.checked = None
                self.set_busy(False)
                self.status.set(message)
                if operation == 'publish':
                    messagebox.showerror('SoftIP · Máy chủ', message, parent=self.root)
        self.root.after(80, self.handle_events)


if __name__ == '__main__':
    ServerTool(tk.Tk()).root.mainloop()
