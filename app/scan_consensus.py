"""Corroborate full-page OCR using text and geometry from independent renders."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from difflib import SequenceMatcher
import re
import unicodedata


def _normalize(text):
    return unicodedata.normalize('NFC', text)


def _overlap(left, right, start, end):
    width = max(left[end] - left[start], right[end] - right[start])
    return max(0, min(left[end], right[end]) - max(left[start], right[start])) / max(1, width)


def _center(box):
    return (box['top'] + box['bottom']) / 2


def _lines(words):
    by_line = defaultdict(list)
    for index, word in enumerate(words):
        by_line[word['line_id']].append((index, word))
    result = []
    for group in by_line.values():
        row = [word for _, word in group]
        result.append(dict(group=group, x0=min(word['x0'] for word in row),
                           x1=max(word['x1'] for word in row), top=min(word['top'] for word in row),
                           bottom=max(word['bottom'] for word in row)))
    return result


class _SpatialIndex:
    def __init__(self, boxes):
        self.boxes = sorted(boxes, key=_center)
        self.centers = [_center(box) for box in self.boxes]

    def match(self, box, horizontal):
        center = _center(box)
        margin = max(3, (box['bottom'] - box['top']) * .65)
        start = bisect_left(self.centers, center - margin)
        end = bisect_right(self.centers, center + margin)
        scored = []
        for candidate in self.boxes[start:end]:
            x = _overlap(box, candidate, 'x0', 'x1')
            y = _overlap(box, candidate, 'top', 'bottom')
            if x >= horizontal and y >= .4:
                scored.append((x + y, candidate))
        scored.sort(key=lambda item: item[0], reverse=True)
        if scored and (len(scored) == 1 or scored[0][0] - scored[1][0] >= .15):
            return scored[0][1]
        return None


def _scaled_words(payload, size, reference):
    sx, sy = (ref / actual for ref, actual in zip(reference, size))
    return [{**word, 'x0': word['x0'] * sx, 'x1': word['x1'] * sx,
             'top': word['top'] * sy, 'bottom': word['bottom'] * sy} for word in payload['words']]


def _fold(text):
    return ''.join(char for char in unicodedata.normalize('NFD', text)
                   if unicodedata.category(char) != 'Mn').translate(str.maketrans('Đđ', 'Dd'))


def _drops_accents(before, after):
    return _fold(before) == _fold(after) and after == _fold(after) and before != _fold(before)


def _confirms(first, second, baseline):
    if not first or not second or _normalize(first['text']) != _normalize(second['text']):
        return False
    old, new = _normalize(baseline['text']), _normalize(first['text'])
    if _drops_accents(old, new):
        return False
    sensitive = any(re.search(r'[\d☒☐✓×]|^[Xx]$', value) for value in (old, new))
    floor = 88 if sensitive else 76
    support = min(first['confidence'], second['confidence'])
    return support >= floor and support >= baseline['confidence'] - 4


def _line_replacement(row, left, right):
    if not left or not right:
        return None
    first = [word for _, word in left['group']]
    second = [word for _, word in right['group']]
    original = [word for _, word in row['group']]
    if len(first) <= len(original):
        return None
    if [_normalize(word['text']) for word in first] != [_normalize(word['text']) for word in second]:
        return None
    before = ' '.join(word['text'] for word in original)
    after = ' '.join(word['text'] for word in first)
    # Whole-line changes may restore dropped words. Keep numbers, symbols and
    # punctuation in place unless they can be corroborated at word level.
    if before == after or re.findall(r'[^\w\s]|\d+|\b[xX]\b', before) != re.findall(r'[^\w\s]|\d+|\b[xX]\b', after):
        return None
    if min(word['confidence'] for word in first + second) < 83:
        return None
    # Recover extra words only if the original words still occur in sequence.
    previous = iter(first)
    for word in original:
        if not any(_normalize(word['text']) == _normalize(candidate['text']) for candidate in previous):
            return None
    return [dict(word, line_id=original[0]['line_id']) for word in first]


def merge_scan_passes(baseline, reference_size, alternatives):
    """Use two agreeing zoomed passes and preserve baseline reading order."""
    aligned = [_scaled_words(payload, size, reference_size) for payload, size in alternatives
               if payload and abs(payload.get('rotation', 0)) < .01 and payload['words']]
    if len(aligned) != 2:
        return baseline
    line_indexes = [_SpatialIndex(_lines(words)) for words in aligned]
    word_indexes = [_SpatialIndex(words) for words in aligned]
    text = baseline['text']
    words = baseline['words']
    matches = list(re.finditer(r'\S+', text))
    raw_tokens = [_normalize(match[0]) for match in matches]
    word_tokens = [_normalize(word['text']) for word in words]
    # TSV and plain text normally share a token stream. Only edit spans we can
    # map back to the plain text when the engine serializes them differently.
    if word_tokens == raw_tokens:
        positions = dict(enumerate(matches))
    else:
        matching = SequenceMatcher(None, word_tokens, raw_tokens, autojunk=False)
        positions = {a + i: matches[b + i] for a, b, size in matching.get_matching_blocks() for i in range(size)}
    changes = {}
    for row in _lines(words):
        indexes = [index for index, _ in row['group']]
        first, last = indexes[0], indexes[-1]
        spans = [positions.get(index) for index in indexes]
        if indexes == list(range(first, last + 1)) and all(spans):
            start, end = spans[0].start(), spans[-1].end()
            if text[start:end].split() == [words[index]['text'] for index in indexes] and '\n' not in text[start:end]:
                left, right = [index.match(row, .8) for index in line_indexes]
                replacement = _line_replacement(row, left, right)
                if replacement:
                    changes[first] = (last, start, end, replacement)
                    continue
        for index, word in row['group']:
            span = positions.get(index)
            if span is None:
                continue
            left, right = [lookup.match(word, .65) for lookup in word_indexes]
            if _confirms(left, right, word) and _normalize(left['text']) != _normalize(word['text']):
                changes[index] = (index, span.start(), span.end(), [dict(word, text=left['text'])])

    merged_words, merged_text = [], []
    word_cursor = text_cursor = 0
    for index, (last, start, end, replacement) in sorted(changes.items()):
        if start < text_cursor:
            continue
        merged_words.extend(words[word_cursor:index])
        merged_words.extend(replacement)
        merged_text.extend((text[text_cursor:start], ' '.join(word['text'] for word in replacement)))
        word_cursor, text_cursor = last + 1, end
    return dict(baseline, text=''.join(merged_text) + text[text_cursor:],
                words=merged_words + words[word_cursor:])
