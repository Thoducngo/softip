"""Identify the current local application; do not classify referenced matters."""
import re
from pdf_reader import clean_text, fold_text

NUMBER = r'\b[123]\s*-\s*\d{4}\s*-\s*\d{5,6}\b'
KINDS = {'1': 'patent', '2': 'utility_solution', '3': 'industrial_design'}


def current_application_number(page_text):
    text = clean_text(fold_text(page_text)).upper()
    # The receiving stamp precedes the sections containing old/PCT/POA cases.
    header = re.split(
        r'\b(?:NGUON GOC DON|TEN SANG CHE|TEN KIEU DANG CONG NGHIEP|'
        r'QUYEN UU TIEN|YEU CAU HUONG QUYEN UU TIEN|GIAY UY QUYEN|'
        r'POWER OF ATTORNEY|DON GOC|DON TACH|DON CHUYEN DOI|'
        r'ORIGINAL APPLICATION|PRIORITY CLAIM)\b', text, maxsplit=1)[0]
    numbers = list(dict.fromkeys(re.sub(r'\s+', '', value)
                                for value in re.findall(NUMBER, header)))
    if len(numbers) != 1:
        return ''
    form_or_stamp = re.search(r'DANG KY|DAU NHAN DON|RECEI(?:VING|PT) STAMP', header)
    own_label = re.search(r'(?:\bSO DON|\bAPPLICATION (?:NO\.?|NUMBER)|\(21\))\s*[:.]?\s*' + NUMBER, header)
    return numbers[0] if form_or_stamp or own_label else ''


def application_kind(number):
    return KINDS.get(str(number).split('-', 1)[0], '')
