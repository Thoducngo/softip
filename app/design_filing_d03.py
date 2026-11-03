"""Fill the approved D03 form without modifying the retained report template."""
from copy import deepcopy
import json


def fill(doc, data, values, template_dir, core):
    W, NS = core.W, core.NS
    paragraphs = list(doc.iter('{'+W+'}p'))
    if not any('FOR INDUSTRIAL DESIGN REGISTRATION' in core.p_text(p) for p in paragraphs):
        raise core.DesignFilingError('Mẫu D03 không đúng cấu trúc đã duyệt.')
    checks = json.loads((template_dir/'d03_checks.json').read_text('utf8'))
    grouped = {}
    for slot in checks:
        grouped.setdefault(slot['p'], []).append(slot)
    for index, slots in grouped.items():
        p = paragraphs[index]
        nodes = core.p_nodes(p)
        positions = [(node, i) for node in nodes for i, char in enumerate(node.text or '') if char in '☐☒']
        for slot in slots:
            if slot['sym'] >= len(positions):
                raise core.DesignFilingError('Ô tích của mẫu D03 không khớp; dừng xuất để tránh sai dữ liệu.')
            node, pos = positions[slot['sym']]
            text = node.text
            node.text = text[:pos] + ('☒' if values.get(slot['key']) else '☐') + text[pos+1:]

    body = doc.find('w:body', NS)
    appendix = next(t for t in body.findall('w:tbl', NS) if any('OTHER AUTHOR' in core.p_text(p) for p in t.iter('{'+W+'}p')))
    receiving = [p for p in paragraphs if core.p_text(p).strip() in ('☐','☒')]
    if len(receiving) != 15:
        raise core.DesignFilingError('Cột kiểm tra của cán bộ nhận đơn không khớp mẫu D03.')
    source_checks = data.get('receiving_checks')
    if source_checks is not None:
        if not isinstance(source_checks,list) or len(source_checks)!=15 or any(type(v) is not bool for v in source_checks):
            raise core.DesignFilingError('Dữ liệu ô kiểm tra của cán bộ nhận đơn không hợp lệ.')
        for p, checked in zip(receiving,source_checks):
            core.set_text(p,'☒' if checked else '☐')

    def record_row(marker):
        return next(r for r in appendix.findall('w:tr', NS) if any(marker in core.p_text(p) for p in r.iter('{'+W+'}p')))

    for group, prefix, last_index in [('applicants','applicant',1), ('authors','author',2)]:
        records = data[group]
        prototype = record_row('{{'+prefix+str(last_index)+'_name}}')
        previous = prototype
        for index in range(last_index+1, len(records)):
            added = deepcopy(prototype)
            for node in added.iter('{'+W+'}t'):
                if node.text:
                    node.text = node.text.replace('{{'+prefix+str(last_index)+'_', '{{'+prefix+str(index)+'_')
            previous.addnext(added)
            previous = added
        # Retain the approved blank continuation rows when there is no extra
        # person; template page 3 must remain available for manual additions.

    # The translated layout can paginate differently from the source. Do not
    # infer a supplementary-page count from the source PDF's total pages.
    values['supplementary_pages'] = str(data.get('supplementary_pages', ''))

    for key in ['fee_filing','fee_examination','fee_priority','fee_search','fee_publication','fee_extra_images','total_fee_formatted']:
        if values.get(key):
            values[key] += ' VND'
    for key, field in [('priority_numbers','number'), ('priority_dates','date'), ('priority_countries','country')]:
        values[key] = '\n'.join(core.numeric(item[field]) if field == 'date' else core.compact(item[field]) for item in data.get('priorities', []))
    # Retain the existing source-led hard-copy choice, absent from the new base.
    if data.get('hard_copy_requested'):
        p = next(p for p in paragraphs if core.p_text(p).startswith('The applicant requests examination'))
        core.set_text(p, core.p_text(p) + ' (☒ Hard copy)')
    core.replace_tokens(doc, values)
    # OOXML text newlines are not a reliable layout instruction in Word.
    # Explicit line breaks align multiple priority numbers, dates and countries.
    from lxml import etree as E
    for node in list(doc.iter('{'+W+'}t')):
        if '\n' not in (node.text or ''):
            continue
        chunks = node.text.split('\n')
        node.text = chunks[0]
        previous = node
        for chunk in chunks[1:]:
            br = E.Element('{'+W+'}br'); previous.addnext(br)
            text = E.Element('{'+W+'}t'); text.text = chunk
            text.set(core.XMLSPACE, 'preserve'); br.addnext(text); previous = text
    return doc
