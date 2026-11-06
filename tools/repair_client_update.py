"""Repair the current Windows user's SoftIP LAN update connection."""
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import threading
import tkinter as tk
from tkinter import ttk

from update_client import UpdateManager, _connect_windows_share, _read_share_file
from update_protocol import MAX_MANIFEST_BYTES, UpdateError, check_pe, sha256_file, verify_manifest


DEFAULT_SHARE = r"\\192.168.1.85\SoftIP-Update"
READER_ACCOUNT = r"DESKTOP-649CHVL\SoftIP_Read"
AUTH_ERRORS = {5, 65, 86, 1244, 1326, 1327, 1330, 1331, 1385, 1907, 1909}
SHARE_PATTERN = re.compile(r"\\\\[A-Za-z0-9][A-Za-z0-9.-]{0,252}\\[A-Za-z0-9][A-Za-z0-9 _.-]{0,79}")


def _inspect_release(share: Path) -> str:
    manifest = verify_manifest(
        _read_share_file(share / "version.json", MAX_MANIFEST_BYTES + 1),
        _read_share_file(share / "version.json.sig", 129),
    )
    executable = share / manifest["filename"]
    if executable.stat().st_size != manifest["size"]:
        raise UpdateError("SIZE", "Tệp SoftIP.exe chưa đủ dung lượng theo gói đã ký. Kiểm tra lại bản phát hành trên máy chủ.")
    if sha256_file(executable) != manifest["sha256"]:
        raise UpdateError("HASH", "Nội dung SoftIP.exe không khớp gói đã ký. Kiểm tra lại bản phát hành trên máy chủ.")
    check_pe(executable)
    return manifest["version"]


def prepare_connection(value: str, owner: int, report) -> tuple[str, str]:
    share = value.strip().rstrip("\\")
    if not SHARE_PATTERN.fullmatch(share):
        raise UpdateError("PATH", r"Nhập đường dẫn thư mục chia sẻ dạng \\máy-chủ\thư-mục.")
    folder = Path(share)
    report("Đang mở thư mục mạng và xác minh gói cập nhật…")
    try:
        version = _inspect_release(folder)
    except OSError as error:
        code = getattr(error, "winerror", None)
        if code not in AUTH_ERRORS and not (code is None and isinstance(error, PermissionError)):
            raise
        report("Nếu Windows yêu cầu đăng nhập, anh nhập tài khoản được cấp quyền đọc thư mục.")
        _connect_windows_share(share, owner=owner)
        report("Đang xác minh chữ ký và tệp SoftIP.exe…")
        version = _inspect_release(folder)
    return share, version


def _explain(error: OSError | UpdateError) -> str:
    if isinstance(error, UpdateError):
        return str(error)
    code = getattr(error, "winerror", None)
    if code == 1219:
        message = "Windows đang kết nối máy chủ bằng tài khoản khác. Hãy đăng xuất Windows rồi kết nối lại."
    elif code == 1223:
        message = "Đã hủy đăng nhập Windows. Anh có thể bấm kết nối lại."
    elif code in AUTH_ERRORS or isinstance(error, PermissionError):
        message = "Windows từ chối truy cập. Kiểm tra tài khoản SoftIP_Read và mật khẩu trên máy chủ."
    elif code in (2, 3) or (code is None and isinstance(error, FileNotFoundError)):
        message = "Không tìm thấy thư mục hoặc tệp cập nhật. Kiểm tra đường dẫn và ba tệp phát hành trên máy chủ."
    else:
        message = "Không mở được thư mục mạng. Kiểm tra máy chủ đã bật, hai máy cùng mạng công ty và địa chỉ máy chủ còn đúng."
    return f"{message} (Mã Windows {code})" if code else message


def main():
    root = tk.Tk()
    root.title("SoftIP · Sửa cập nhật máy con")
    root.resizable(False, False)

    style = ttk.Style(root)
    style.configure("Title.TLabel", font=("Segoe UI", 17, "bold"))
    style.configure("Body.TLabel", font=("Segoe UI", 10))

    panel = ttk.Frame(root, padding=24)
    panel.grid(sticky="nsew")
    panel.columnconfigure(0, weight=1)
    ttk.Label(panel, text="Sửa kết nối cập nhật SoftIP", style="Title.TLabel").grid(sticky="w")
    ttk.Label(panel, text="Thư mục cập nhật trên máy chủ", style="Body.TLabel").grid(sticky="w", pady=(14, 4))
    address = tk.StringVar(value=DEFAULT_SHARE)
    field = ttk.Entry(panel, textvariable=address, width=67, font=("Segoe UI", 10))
    field.grid(sticky="ew")
    ttk.Label(panel, text=f"Tài khoản Windows của máy chủ: {READER_ACCOUNT}",
              style="Body.TLabel", wraplength=485).grid(sticky="w", pady=(8, 0))

    status = tk.StringVar(value="Chạy bằng tài khoản Windows anh dùng để mở SoftIP.")
    status_label = ttk.Label(panel, textvariable=status, style="Body.TLabel", wraplength=485, width=61)
    status_label.grid(sticky="ew", pady=(14, 9))
    progress = ttk.Progressbar(panel, mode="indeterminate")
    progress.grid(sticky="ew")

    events = SimpleQueue()
    buttons = ttk.Frame(panel)
    buttons.grid(sticky="e", pady=(14, 0))
    ttk.Button(buttons, text="Đóng", command=root.destroy).pack(side="right")

    def finish():
        progress.stop()
        field.state(["!disabled"])
        action.state(["!disabled"])

    def poll():
        while True:
            try:
                kind, value = events.get_nowait()
            except Empty:
                break
            if kind == "progress":
                status.set(value)
                continue
            finish()
            if kind == "error":
                status.set(value)
                return
            share, version = value
            try:
                UpdateManager(shutdown=lambda: None).configure({"share_path": share, "auto_check": True})
            except (OSError, UpdateError):
                status.set("Đã xác minh gói nhưng chưa lưu được cấu hình. Kiểm tra quyền ghi của tài khoản Windows rồi thử lại.")
                return
            status.set(f"Đã xác minh bản {version} và lưu đường dẫn. Mở lại SoftIP, rồi bấm Kiểm tra cập nhật.")
            return
        root.after(100, poll)

    def start():
        selected = address.get()
        owner = root.winfo_id()
        field.state(["disabled"])
        action.state(["disabled"])
        status.set("Đang kiểm tra kết nối…")
        progress.start(12)

        def worker():
            try:
                result = prepare_connection(selected, owner, lambda text: events.put(("progress", text)))
            except (OSError, UpdateError) as error:
                events.put(("error", _explain(error)))
            else:
                events.put(("success", result))

        threading.Thread(target=worker, daemon=True).start()
        root.after(100, poll)

    action = ttk.Button(buttons, text="Kết nối và lưu", command=start)
    action.pack(side="right", padx=(0, 8))
    root.mainloop()


if __name__ == "__main__":
    main()
