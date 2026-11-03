"""Local, editable English title proposals. No dossier text leaves the machine."""
from collections import OrderedDict
from pathlib import Path
import json
import re
import threading
import unicodedata
from urllib.parse import urlparse


def title_key(value):
    return ' '.join(unicodedata.normalize('NFC', value).casefold().split())


class TitleSuggester:
    def __init__(self, root=None):
        self.root = Path(root or Path(__file__).resolve().parent / 'translation_runtime')
        self.lock = threading.Lock()
        self.cache = OrderedDict()
        self.translator = self.tokenizer = None
        self.glossary = {
            'quạt trần': 'CEILING FAN',
            'thiết bị bảo vệ giày dép': 'FOOTWEAR PROTECTION DEVICE',
            'thiết bị điều khiển': 'CONTROL DEVICE',
            'máy đóng gói tự động': 'AUTOMATIC PACKAGING MACHINE',
            'thiết bị phát hiện rò rỉ khí gas': 'GAS LEAK DETECTION DEVICE',
            'phương pháp sản xuất pin lithium-ion': 'METHOD FOR MANUFACTURING LITHIUM-ION BATTERIES',
            'bình đựng nước': 'WATER CONTAINER',
            'máy tạo mộng cho các tấm có hình dạng đặc biệt': 'TENONING MACHINE FOR SPECIAL-SHAPED PLATES',
        }
        self.field_glossary = {
            'là đồ dùng văn phòng, dùng để viết': 'Stationery, used for writing',
            'dùng để bảo vệ vùng đầu người sử dụng': 'Used to protect the user’s head',
            'dùng để cố định kính chắn gió trên mũ bảo hiểm': 'Used to secure the visor of a helmet',
            'dùng để chứa các chi tiết nhỏ': 'Used to hold small parts',
        }

    def suggest_field(self, field, refresh=False):
        if type(refresh) is not bool:
            raise ValueError('Yêu cầu tạo lại không hợp lệ.')
        return self.suggest(field, refresh=refresh, _field=True)

    def suggest(self, title, *, refresh=False, _field=False):
        if not isinstance(title, str) or not title.strip() or len(title) > 2000:
            raise ValueError(('Lĩnh vực sử dụng' if _field else 'Tên') + ' tiếng Việt phải có từ 1 đến 2.000 ký tự.')
        title = ' '.join(unicodedata.normalize('NFC', title).split())
        if any(ord(c) < 32 for c in title):
            raise ValueError('Tên có ký tự không hợp lệ.')
        normalized = title_key(title)
        key = ('field', normalized) if _field else normalized
        glossary = self.field_glossary if _field else self.glossary
        with self.lock:
            if key in self.cache and not refresh:
                self.cache.move_to_end(key)
                return dict(self.cache[key])
            if normalized in glossary:
                english, source = glossary[normalized], 'glossary'
            else:
                if self.translator is None:
                    import ctranslate2
                    import sentencepiece
                    models = list(self.root.glob('*/sentencepiece.model'))
                    if not models:
                        raise RuntimeError('Chưa tìm thấy bộ dịch cục bộ. Anh vẫn có thể nhập tên tiếng Anh.')
                    folder = models[0].parent
                    # SentencePiece's native Windows file loader cannot open every Unicode path.
                    tokenizer = sentencepiece.SentencePieceProcessor(model_proto=models[0].read_bytes())
                    translator = ctranslate2.Translator(str(folder / 'model'), device='cpu',
                                                       compute_type='int8', inter_threads=1, intra_threads=2)
                    self.tokenizer, self.translator = tokenizer, translator
                # The model is trained on sentence case; patent headings are often all capitals.
                sentence = title[0] + title[1:].lower() if title.isupper() else title
                protected = {}
                technical = re.compile(r'\b[A-Za-z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)+\b|\b(?:LED|OLED|DNA|RNA|HVAC|IoT|USB|CPU|GPU|PCR|lithium|silicon|polymer|laser)\b', re.I)
                def preserve(match):
                    marker = f'SOFTIPTERM{len(protected)+1:03d}'
                    protected[marker] = match.group(0)
                    return marker
                sentence = technical.sub(preserve, sentence)
                tokens = self.tokenizer.encode(sentence, out_type=str)
                if len(tokens) > 450:
                    raise ValueError('Tên quá dài để đề xuất tự động. Anh nhập tên tiếng Anh giúp em.')
                result = self.translator.translate_batch([tokens], beam_size=4,
                    max_decoding_length=512, disable_unk=True, no_repeat_ngram_size=4)
                # The Argos target vocabulary also includes English pieces not in
                # the source tokenizer. Match its documented detokenization.
                english = self.tokenizer.decode(result[0].hypotheses[0]).replace('▁', ' ').strip()
                for marker, original in protected.items():
                    if marker.casefold() not in english.casefold():
                        raise RuntimeError('Tên có thuật ngữ cần đối chiếu thủ công.')
                    english = re.sub(re.escape(marker), lambda _: original, english, flags=re.I)
                english = re.sub(r'\s+', ' ', english).rstrip('.')
                if not english:
                    raise RuntimeError('Chưa đề xuất được tên tiếng Anh. Anh có thể nhập trực tiếp.')
                english = english[:1].upper() + english[1:] if _field else english.upper()
                source = 'offline-model'
            value = {'field_en' if _field else 'title_en': english, 'source': source, 'suggested': True,
                     'message': 'Đề xuất tiếng Anh, anh kiểm tra thuật ngữ trước khi xuất.'}
            self.cache[key] = value
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
            return dict(value)


class TitleSuggestionMixin:
    def _title_send(self, body, status=200):
        sender = getattr(self, '_json', None) or self.send
        return sender(body, status)

    def do_POST(self):
        if urlparse(self.path).path != '/api/title-suggestion':
            return super().do_POST()
        try:
            host = self.headers.get('Host', '')
            allowed = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
            if host not in allowed or self.headers.get('Origin', 'http://' + host) != 'http://' + host:
                return self._title_send({'error': 'Yêu cầu phải được gửi từ cửa sổ module này.'}, 403)
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 16384:
                raise ValueError('Dữ liệu đề xuất tên trống hoặc quá dài.')
            body = json.loads(self.rfile.read(length).decode('utf-8'))
            if not isinstance(body, dict):
                raise ValueError('Dữ liệu đề xuất tên không hợp lệ.')
            return self._title_send(self.server.title_suggester.suggest(body.get('title_vn')))
        except (ValueError, UnicodeError) as exc:
            return self._title_send({'error': str(exc)}, 400)
        except Exception:
            # Do not send private paths or native-library diagnostics to the form.
            return self._title_send({'error': 'Bộ dịch cục bộ chưa sẵn sàng. Anh có thể nhập tên tiếng Anh trực tiếp.'}, 503)
