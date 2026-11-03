"""Read-only PDF page previews for the local Focus Split workspace."""
from collections import OrderedDict
from http import HTTPStatus
import io
import json
import math
import threading
import time
import urllib.parse
import uuid

import pdfplumber
import pypdfium2 as pdfium

MAX_PDF = 100 * 1024 * 1024
_PDFIUM_LOCK = threading.RLock()


class PreviewStore:
    def __init__(self):
        self.items = OrderedDict()
        self.images = OrderedDict()
        self.lock = threading.RLock()

    def add(self, raw):
        if not raw or len(raw) > MAX_PDF or b'%PDF-' not in raw[:1024]:
            raise ValueError('Vui lòng chọn file PDF hợp lệ, không quá 100 MB.')
        try:
            with pdfplumber.open(io.BytesIO(raw)) as doc:
                pages = len(doc.pages)
        except Exception as exc:
            raise ValueError('Không mở được PDF để xem trước. Anh kiểm tra file gốc nhé.') from exc
        if not 1 <= pages <= 3000:
            raise ValueError('PDF không có trang hoặc có quá nhiều trang để xem trước.')
        with self.lock:
            token = uuid.uuid4().hex
            self.items[token] = (raw, pages, time.monotonic())
            while len(self.items) > 6 or sum(len(item[0]) for item in self.items.values()) > 160 * 1024 * 1024:
                self.items.popitem(last=False)
            self.images.clear()
        return {'token': token, 'pages': pages}

    def page(self, token, number, width):
        with self.lock:
            entry = self.items.get(token)
            if not entry or time.monotonic() - entry[2] > 24 * 3600:
                raise LookupError('Bản xem PDF đã hết phiên. Anh chọn lại file nhé.')
            raw, pages, _ = entry
            if not 1 <= number <= pages:
                raise ValueError('Số trang PDF không hợp lệ.')
            width = max(96, min(1800, width))
            key = (token, number, width)
            if key in self.images:
                self.images.move_to_end(key)
                return self.images[key]
        with _PDFIUM_LOCK:
            with pdfium.PdfDocument(raw) as doc:
                page = doc[number - 1]
                page_width, page_height = page.get_size()
                scale = min(width / max(page_width, 1), math.sqrt(10_000_000 / max(page_width * page_height, 1)))
                bitmap = page.render(scale=scale)
                picture = bitmap.to_pil()
                buffer = io.BytesIO()
                picture.save(buffer, format='PNG')
                picture.close()
                bitmap.close()
                page.close()
                image = buffer.getvalue()
        with self.lock:
            self.images[key] = image
            while len(self.images) > 60 or sum(map(len, self.images.values())) > 48 * 1024 * 1024:
                self.images.popitem(last=False)
        return image


class FocusPreviewMixin:

    @property
    def _focus_store(self):
        return self.server.focus_preview

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != '/api/focus-preview':
            # PDFium is not thread-safe. Existing parsing/export paths can also
            # render PDFs, so they must not overlap new thumbnail requests.
            if parsed.path in ('/api/parse', '/api/generate'):
                with _PDFIUM_LOCK:
                    return super().do_POST()
            return super().do_POST()
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length < 1 or length > MAX_PDF:
                raise ValueError('PDF trống hoặc vượt quá 100 MB.')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('Chưa nhận đủ nội dung PDF.')
            self._json(self._focus_store.add(raw))
        except (ValueError, OSError) as exc:
            self._json({'error': str(exc)}, HTTPStatus.BAD_REQUEST)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != '/api/focus-page':
            return super().do_GET()
        try:
            args = urllib.parse.parse_qs(parsed.query)
            token = args.get('token', [''])[0]
            number = int(args.get('page', ['1'])[0])
            width = int(args.get('width', ['1200'])[0])
            image = self._focus_store.page(token, number, width)
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(image)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(image)
        except LookupError as exc:
            self._json({'error': str(exc)}, HTTPStatus.NOT_FOUND)
        except (ValueError, OSError, pdfium.PdfiumError) as exc:
            self._json({'error': str(exc)}, HTTPStatus.BAD_REQUEST)
