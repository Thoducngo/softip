"""Keep exported Word paths usable on Windows with long paths disabled."""
from pathlib import Path
import os
import uuid


def _units(value):
    # Win32 path limits count UTF-16 code units, including surrogate pairs.
    return len(str(value).encode('utf-16-le')) // 2


def check_output_paths(folder, filenames, reserve=0):
    folder = Path(folder).expanduser().resolve()
    if os.name == 'nt' and (
        _units(folder) > 247 or
        any(_units(folder / name) + reserve > 259 for name in filenames)
    ):
        raise ValueError('Đường dẫn thư mục xuất quá dài để mở file bằng Word trên Windows. '
                         'Anh chọn thư mục ngắn hơn, ví dụ Documents\\SoftIP.')
    return folder


def new_export_folder(root, preferred_name, filenames):
    """Shorten only the generated folder; retain the chosen root and filenames."""
    root = Path(root).expanduser().resolve()
    budget = 255
    if os.name == 'nt':
        budget = min(247 - _units(root) - 1,
                     259 - _units(root) - max(map(_units, filenames)) - 2)
        if budget < 10:
            raise ValueError('Đường dẫn thư mục xuất quá dài để mở file bằng Word trên Windows. '
                             'Anh chọn thư mục ngắn hơn, ví dụ Documents\\SoftIP.')
    root.mkdir(parents=True, exist_ok=True)
    for _ in range(10):
        suffix = '_' + uuid.uuid4().hex[:8]
        prefix = preferred_name
        while prefix and _units(prefix + suffix) > budget:
            prefix = prefix[:-1]
        folder = check_output_paths(root / (prefix + suffix), filenames)
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise OSError('Chưa tạo được thư mục kết quả riêng. Anh thử xuất lại.')
