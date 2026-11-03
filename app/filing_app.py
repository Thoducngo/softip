from __future__ import annotations
from app_version import APP_VERSION

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import threading
import traceback
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from filing_core import (
    FilingError,
    DesignFilingRequired,
    _report_subject_text,
    data_from_mapping,
    generate_documents,
    generate_english_application,
    parse_filing_pdf,
    verify_docx_basic,
)


APP_TITLE = "SoftIP - Filing Report"
VERSION = "2.3"
MAX_UPLOAD = 100 * 1024 * 1024
CASE_SAFE = re.compile(r'[<>:"/\\|?*]+')


def combined_mapping(data) -> dict:
    return data.to_dict()


def config_path() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home()))
    return base / "HAVIP" / "PatentFilingAssistant" / "settings.json"


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "HAVIP Patent Filing Assistant" / "Outputs"


def load_config() -> dict:
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(data: dict) -> None:
    try:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SoftIP - Filing Report</title>
<style>
:root{
  --ink:#12213a;--muted:#617089;--line:#d9e0ea;--paper:#fff;--bg:#edf2f7;
  --brand:#0b4f78;--brand2:#123f65;--accent:#e59b2f;--soft:#eef7fb;
  --warn:#fff6dc;--bad:#b42318;--good:#18794e;--shadow:0 16px 38px rgba(17,35,58,.12)
}
*{box-sizing:border-box}
body{margin:0;background:linear-gradient(145deg,#e8f0f6 0,#f5f7fa 45%,#e9eff5 100%);color:var(--ink);font:14px/1.45 "Segoe UI",Arial,sans-serif}
.shell{max-width:1240px;margin:0 auto;padding:28px 22px 48px}
.hero{display:flex;justify-content:space-between;gap:20px;align-items:center;background:linear-gradient(125deg,var(--brand2),var(--brand));color:#fff;border-radius:18px;padding:24px 28px;box-shadow:var(--shadow)}
.hero h1{font-size:27px;line-height:1.18;margin:0 0 7px;letter-spacing:.2px}.hero p{margin:0;color:#dceaf4}
.mark{min-width:130px;text-align:right}.mark strong{font-size:24px;letter-spacing:2px}.mark span{display:block;color:#f3c77d;font-size:11px;text-transform:uppercase;letter-spacing:1.5px}
.stepbar{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:18px 0}
.step{background:#fff;border:1px solid var(--line);border-radius:11px;padding:10px 12px;color:var(--muted);font-weight:600}
.step b{display:inline-grid;place-items:center;width:23px;height:23px;margin-right:7px;border-radius:50%;background:#dce8f0;color:var(--brand)}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:16px;margin-top:14px;box-shadow:0 7px 20px rgba(23,43,65,.06);overflow:hidden}
.panel-head{padding:15px 19px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;background:#fbfcfe}
.panel-head h2{font-size:16px;margin:0}.panel-body{padding:18px}
.drop{border:2px dashed #9cb4c6;border-radius:13px;padding:22px;text-align:center;background:var(--soft);transition:.2s}
.drop.drag{border-color:var(--accent);background:#fff8e9}.drop strong{font-size:16px}.drop small{display:block;color:var(--muted);margin:5px 0 13px}
button,.button{border:0;border-radius:9px;padding:10px 15px;font:600 14px "Segoe UI",Arial;cursor:pointer;transition:.15s}
button:hover,.button:hover{transform:translateY(-1px)}button:disabled{opacity:.5;cursor:wait;transform:none}
.primary{background:var(--brand);color:#fff}.secondary{background:#e7eef4;color:var(--brand2)}.accent{background:var(--accent);color:#1e2732}.danger{background:#fbe9e7;color:var(--bad)}
input[type=file]{display:none}.filename{margin-top:10px;color:var(--brand2);font-weight:600;word-break:break-word}
.grid{display:grid;grid-template-columns:repeat(12,1fr);gap:13px}.span-12{grid-column:span 12}.span-8{grid-column:span 8}.span-6{grid-column:span 6}.span-4{grid-column:span 4}.span-3{grid-column:span 3}.span-2{grid-column:span 2}
label{display:block;color:#52647a;font-size:12px;font-weight:700;margin-bottom:5px}label em{color:var(--bad);font-style:normal}
input,textarea,select{width:100%;border:1px solid #cbd5e1;border-radius:8px;padding:9px 10px;color:var(--ink);background:#fff;font:14px "Segoe UI",Arial,sans-serif}
textarea{min-height:66px;resize:vertical}input:focus,textarea:focus,select:focus{outline:2px solid #b8d7e7;border-color:var(--brand)}
.review input,.review textarea{background:var(--warn);border-color:#e5c975}
.section-title{grid-column:span 12;border-top:1px solid var(--line);padding-top:13px;margin-top:3px;font-weight:800;color:var(--brand2)}
.section-title.first{border-top:0;padding-top:0;margin-top:0}
.alerts{display:none;margin-top:13px;border-radius:10px;padding:11px 13px}.alerts.show{display:block}.alerts.warn{background:var(--warn);color:#704f00}.alerts.error{background:#fdecea;color:var(--bad)}.alerts.good{background:#eaf7f0;color:var(--good)}
.footer-actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.path{flex:1;min-width:330px}.results{margin-top:14px;display:grid;gap:8px}
.file-result{display:flex;align-items:center;justify-content:space-between;gap:14px;border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#f8fbfd}.file-result span{word-break:break-all}.file-result a{white-space:nowrap;color:var(--brand);font-weight:700;text-decoration:none}
.busy{display:none;margin-left:8px;color:var(--muted)}.busy.show{display:inline}
.privacy{font-size:12px;color:var(--muted);margin-top:10px}.privacy b{color:var(--good)}
.flags{grid-column:span 12;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px 14px}
.flag{display:flex;gap:8px;align-items:flex-start;margin:0;padding:8px 9px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font-size:12px;font-weight:600}
.flag input{width:auto;margin:2px 0 0;accent-color:var(--brand)}
.inventor-tools{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:10px}
.inventor-tools label{margin:0}.inventor-tools button{padding:7px 11px;font-size:12px}
.inventor-list{display:grid;gap:10px}.inventor-card{border:1px solid var(--line);border-radius:10px;padding:11px;background:#f8fbfd}
.inventor-card-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:9px;color:var(--brand2);font-weight:800}
.inventor-card-head button{padding:5px 9px;font-size:11px}
.recipient-picker{cursor:pointer;background:#fff}
@media(max-width:850px){.hero{align-items:flex-start}.mark{display:none}.stepbar{grid-template-columns:1fr 1fr}.span-8,.span-6,.span-4,.span-3,.span-2{grid-column:span 12}.flags{grid-template-columns:1fr}.shell{padding:14px}.path{min-width:100%}}
</style>
</head>
<body>
<main class="shell">
  <header class="hero">
    <div><h1>Filing Report</h1><p>Đọc một tờ khai tiếng Việt và tạo chung EN Application as filed cùng Report on filing đúng mẫu HAVIP.</p></div>
    <div class="mark"><strong>SoftIP</strong><span>Version 2.3</span></div>
  </header>
  <div class="stepbar">
    <div class="step"><b>1</b>Chọn PDF</div><div class="step"><b>2</b>Rà soát dữ liệu</div>
    <div class="step"><b>3</b>Xuất 02 file Word</div>
  </div>

  <section class="panel">
    <div class="panel-head"><h2>1. Tờ khai nguồn</h2></div>
    <div class="panel-body">
      <div id="drop" class="drop">
        <strong>Thả file PDF vào đây</strong><small>hoặc chọn tờ khai “[VIE] Application as filed.pdf” trên máy</small>
        <label class="button primary" for="pdfInput">Chọn PDF...</label><input id="pdfInput" type="file" accept=".pdf,application/pdf">
        <div id="filename" class="filename"></div>
      </div>
      <div class="privacy"><b>Xử lý nội bộ:</b> dữ liệu chỉ chạy trên máy này, không tải lên Internet.</div>
      <div id="alerts" class="alerts"></div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head"><h2>2. Dữ liệu đơn và bản tiếng Anh</h2><span id="parseBusy" class="busy">Đang đọc PDF...</span></div>
    <div class="panel-body review">
      <div class="grid">
        <div class="section-title first">Thông tin nhận đơn</div>
        <div class="span-3"><label>Loại đơn</label><select id="application_type"><option value="Patent">Sáng chế</option><option value="Utility Solution">Giải pháp hữu ích</option></select></div>
        <div class="span-3"><label>Số đơn <em>*</em></label><input id="application_no"></div>
        <div class="span-3"><label>Ngày nộp đơn <em>*</em></label><input id="filing_date"></div>
        <div class="span-3"><label>O/R</label><input id="or_ref"></div>
        <div class="span-4"><label>Số đơn PCT</label><input id="pct_application_no"></div>
        <div class="span-4"><label>Ngày nộp đơn quốc tế</label><input id="pct_filing_date"></div>
        <div class="span-2"><label>Số công bố PCT</label><input id="pct_publication_no"></div>
        <div class="span-2"><label>Ngày công bố PCT</label><input id="pct_publication_date"></div>
        <div class="flags">
          <label class="flag"><input id="hard_copy_requested" type="checkbox">Yêu cầu bản giấy</label>
          <label class="flag"><input id="is_pct_application" type="checkbox">Đơn nộp trên cơ sở PCT</label>
          <label class="flag"><input id="has_filing_amendments" type="checkbox">Có sửa đổi/bổ sung khi nộp</label>
          <label class="flag"><input id="is_divisional_application" type="checkbox">Đơn tách</label>
          <label class="flag"><input id="is_converted_application" type="checkbox">Đơn chuyển đổi</label>
          <label class="flag"><input id="is_state_budget_invention" type="checkbox">Nhiệm vụ dùng ngân sách nhà nước</label>
        </div>

        <div class="section-title">Nội dung đơn</div>
        <div class="span-6"><label>Tên sáng chế tiếng Việt</label><textarea id="title_vn"></textarea></div>
        <div class="span-6"><label>Tên sáng chế tiếng Anh <em>*</em></label><textarea id="title_en"></textarea></div>
        <div class="span-12"><label>Phân loại IPC</label><textarea id="ipc"></textarea></div>
        <div class="span-4"><label>Người nộp đơn <em>*</em></label><input id="applicant_name"></div>
        <div class="span-8"><label>Địa chỉ người nộp đơn</label><textarea id="applicant_address"></textarea></div>
        <div class="span-12">
          <div class="inventor-tools">
            <label>Chủ đơn khác và địa chỉ tương ứng</label>
            <button id="addApplicant" class="secondary" type="button">+ Thêm chủ đơn</button>
          </div>
          <div id="additionalApplicants" class="inventor-list"></div>
        </div>
        <div class="span-4"><label>Tác giả <em>*</em></label><input id="inventor_name"></div>
        <div class="span-2"><label>Quốc tịch</label><input id="inventor_nationality"></div>
        <div class="span-6"><label>Địa chỉ tác giả</label><textarea id="inventor_address"></textarea></div>
        <div class="span-4"><label>Tác giả thứ hai</label><input id="inventor_2_name"></div>
        <div class="span-2"><label>Quốc tịch</label><input id="inventor_2_nationality"></div>
        <div class="span-6"><label>Địa chỉ tác giả thứ hai</label><textarea id="inventor_2_address"></textarea></div>
        <div class="span-4"><label>Tác giả thứ ba</label><input id="inventor_3_name"></div>
        <div class="span-2"><label>Quốc tịch</label><input id="inventor_3_nationality"></div>
        <div class="span-6"><label>Địa chỉ tác giả thứ ba</label><textarea id="inventor_3_address"></textarea></div>
        <div class="span-12">
          <div class="inventor-tools">
            <label>Các tác giả bổ sung (app sẽ tự chèn thêm dòng trong Word)</label>
            <button id="addInventor" class="secondary" type="button">+ Thêm tác giả</button>
          </div>
          <div id="additionalInventors" class="inventor-list"></div>
        </div>

        <div class="section-title">Đại diện của người nộp đơn</div>
        <div class="span-3"><label>Mã đại diện</label><input id="representative_code"></div>
        <div class="span-9"><label>Tên đại diện tiếng Anh</label><input id="representative_name_en"></div>
        <div class="span-12"><label>Địa chỉ đại diện tiếng Anh</label><textarea id="representative_address_en"></textarea></div>
        <div class="span-6"><label>Điện thoại đại diện</label><input id="representative_phone"></div>
        <div class="span-6"><label>Email đại diện</label><input id="representative_email"></div>

        <div class="section-title">Quyền ưu tiên và số liệu hồ sơ</div>
        <div class="span-4"><label>Số đơn ưu tiên</label><input id="priority_no"></div>
        <div class="span-4"><label>Ngày ưu tiên</label><input id="priority_date"></div>
        <div class="span-4"><label>Nước ưu tiên</label><input id="priority_country"></div>
        <div class="span-4"><label>Số đơn ưu tiên 2</label><input id="priority_2_no"></div>
        <div class="span-4"><label>Ngày ưu tiên 2</label><input id="priority_2_date"></div>
        <div class="span-4"><label>Nước ưu tiên 2</label><input id="priority_2_country"></div>
        <div class="span-4"><label>Số đơn ưu tiên 3</label><input id="priority_3_no"></div>
        <div class="span-4"><label>Ngày ưu tiên 3</label><input id="priority_3_date"></div>
        <div class="span-4"><label>Nước ưu tiên 3</label><input id="priority_3_country"></div>
        <div class="flags">
          <label class="flag"><input id="priority_basis_vietnam" type="checkbox">Căn cứ đơn đầu tiên tại Việt Nam</label>
          <label class="flag"><input id="priority_basis_paris" type="checkbox">Căn cứ Công ước Paris</label>
          <label class="flag"><input id="priority_basis_other" type="checkbox">Căn cứ thỏa thuận khác</label>
          <label class="flag"><input id="substantive_exam_requested" type="checkbox">Yêu cầu thẩm định nội dung</label>
          <label class="flag"><input id="representative_is_ip_agent" type="checkbox">Đại diện là tổ chức dịch vụ SHCN</label>
          <label class="flag"><input id="has_further_inventors" type="checkbox">Có tác giả khác</label>
        </div>
        <div class="span-2"><label>Số YCBH độc lập</label><input id="independent_claims"></div>
        <div class="span-2"><label>Trang tờ khai</label><input id="request_form_pages"></div>
        <div class="span-2"><label>Trang bản mô tả</label><input id="specification_pages"></div>
        <div class="span-2"><label>Trang tóm tắt</label><input id="abstract_pages"></div>
        <div class="span-2"><label>Trang vượt quá 6</label><input id="extra_spec_pages"></div>
        <div class="span-2"><label>Cán bộ nhận đơn</label><input id="receiving_officer"></div>
        <div class="span-2"><label>Lệ phí nộp đơn</label><input id="filing_fee"></div>
        <div class="span-2"><label>Phí thẩm định hình thức</label><input id="formality_fee"></div>
        <div class="span-2"><label>Phí trang vượt quá 6</label><input id="extra_pages_fee"></div>
        <div class="span-2"><label>Số phân nhóm IPC</label><input id="classification_subclasses"></div>
        <div class="span-2"><label>Phí phân loại IPC</label><input id="classification_fee"></div>
        <div class="span-2"><label>Số yêu cầu ưu tiên</label><input id="priority_request_count"></div>
        <div class="span-2"><label>Phí ưu tiên</label><input id="priority_fee"></div>
        <div class="span-2"><label>Số nội dung sửa đổi</label><input id="amendment_request_count"></div>
        <div class="span-2"><label>Phí sửa đổi</label><input id="amendment_fee"></div>
        <div class="span-2"><label>Số YCBH tra cứu</label><input id="search_claims"></div>
        <div class="span-2"><label>Phí tra cứu</label><input id="search_fee"></div>
        <div class="span-2"><label>Phí công bố</label><input id="publication_fee"></div>
        <div class="span-2"><label>Số YCBH thẩm định ND</label><input id="substantive_claims"></div>
        <div class="span-2"><label>Phí thẩm định nội dung</label><input id="substantive_fee"></div>
        <div class="span-2"><label>Trang vượt quá 6 (TĐND)</label><input id="substantive_extra_pages"></div>
        <div class="span-2"><label>Phí trang vượt quá 6 (TĐND)</label><input id="substantive_extra_fee"></div>
        <div class="span-2"><label>Tổng phí</label><input id="total_fee"></div>
        <div class="span-2"><label>Số trang bổ sung</label><input id="additional_pages"></div>
        <div class="span-2"><label>Trang bản dịch tiếng Việt</label><input id="vietnamese_translation_pages"></div>
        <div class="section-title">Các ô X về phí và tài liệu</div>
        <div class="flags">
          <label class="flag"><input id="filing_fee_selected" type="checkbox">Lệ phí nộp đơn</label>
          <label class="flag"><input id="formality_fee_selected" type="checkbox">Phí thẩm định hình thức</label>
          <label class="flag"><input id="extra_pages_fee_selected" type="checkbox">Phí trang bản mô tả vượt quá 6</label>
          <label class="flag"><input id="classification_fee_selected" type="checkbox">Phí phân loại IPC</label>
          <label class="flag"><input id="priority_fee_selected" type="checkbox">Phí yêu cầu ưu tiên</label>
          <label class="flag"><input id="amendment_fee_selected" type="checkbox">Phí sửa đổi</label>
          <label class="flag"><input id="search_fee_selected" type="checkbox">Phí tra cứu</label>
          <label class="flag"><input id="publication_fee_selected" type="checkbox">Phí công bố</label>
          <label class="flag"><input id="substantive_fee_selected" type="checkbox">Phí thẩm định nội dung</label>
          <label class="flag"><input id="substantive_extra_fee_selected" type="checkbox">Phí trang TĐND vượt quá 6</label>
          <label class="flag"><input id="has_request_form" type="checkbox">Tờ khai</label>
          <label class="flag"><input id="has_specification" type="checkbox">Bản mô tả tiếng Việt</label>
          <label class="flag"><input id="has_fee_receipt" type="checkbox">Chứng từ nộp phí</label>
          <label class="flag"><input id="has_abstract" type="checkbox">Bản tóm tắt</label>
          <label class="flag"><input id="has_vietnamese_translation" type="checkbox">Bản dịch tiếng Việt</label>
          <label class="flag"><input id="has_power_of_attorney" type="checkbox">Giấy ủy quyền</label>
          <label class="flag"><input id="has_poa_original" type="checkbox">Bản gốc giấy ủy quyền</label>
          <label class="flag"><input id="has_poa_copy" type="checkbox">Bản sao giấy ủy quyền</label>
          <label class="flag"><input id="poa_original_will_follow" type="checkbox">Bản gốc giấy ủy quyền sẽ nộp sau</label>
          <label class="flag"><input id="has_priority_documents" type="checkbox">Tài liệu chứng minh ưu tiên</label>
          <label class="flag"><input id="has_first_application_copy" type="checkbox">Bản sao đơn đầu tiên</label>
          <label class="flag"><input id="has_priority_assignment" type="checkbox">Giấy chuyển nhượng ưu tiên</label>
          <label class="flag"><input id="has_application_assignment" type="checkbox">Tài liệu xác nhận quyền đăng ký</label>
          <label class="flag"><input id="has_additional_documents" type="checkbox">Tài liệu bổ trợ ở trang bổ sung</label>
        </div>
        <div class="span-12"><label>Thuyết minh sửa đổi bằng tiếng Anh</label><textarea id="amendment_text_en"></textarea></div>
        <div class="span-4"><label>Tài liệu khác 1</label><input id="other_doc_1_name"></div>
        <div class="span-2"><label>Số trang</label><input id="other_doc_1_pages"></div>
        <div class="span-4"><label>Tài liệu khác 2</label><input id="other_doc_2_name"></div>
        <div class="span-2"><label>Số trang</label><input id="other_doc_2_pages"></div>
        <div class="span-4"><label>Tài liệu khác 3</label><input id="other_doc_3_name"></div>
        <div class="span-2"><label>Số trang</label><input id="other_doc_3_pages"></div>
        <div class="span-4"><label>Tài liệu khác 4</label><input id="other_doc_4_name"></div>
        <div class="span-2"><label>Số trang</label><input id="other_doc_4_pages"></div>
      </div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head"><h2>3. Thông tin Report on filing</h2></div>
    <div class="panel-body review">
      <div class="grid">
        <div class="section-title first">Người nhận thư</div>
        <div class="span-12"><label>Chọn người nhận thư</label>
          <select id="recipient_profile" class="recipient-picker">
            <option value="custom">Tự nhập</option>
            <option value="fukami">FUKAMI PATENT OFFICE, P.C.</option>
            <option value="fujimoto">FUJIMOTO &amp; PARTNERS</option>
            <option value="global_ip">Global IP Southeast Asia Pte Ltd.</option>
            <option value="ip_march">IP MARCH</option>
            <option value="pintas">PINTAS CONSULTING GROUP SDN. BHD.</option>
            <option value="taiwan">TAIWAN INTELLECTUAL PROPERTY AGENT CO., LTD</option>
            <option value="simat">SIMAT IP FIRM</option>
            <option value="panasonic">PANASONIC APPLIANCES VIETNAM CO., LTD.</option>
            <option value="be_ip">BE-IP CONSULTANCY LTD.</option>
          </select>
        </div>
        <div class="span-12"><label>Tên người nhận/công ty</label><input id="recipient_name"></div>
        <div class="span-4"><label>Địa chỉ dòng 1</label><input id="recipient_address_line1"></div>
        <div class="span-4"><label>Địa chỉ dòng 2</label><input id="recipient_address_line2"></div>
        <div class="span-4"><label>Địa chỉ dòng 3</label><input id="recipient_address_line3"></div>
        <div class="span-2"><label>Nhãn liên hệ 1</label><input id="recipient_telephone_label"></div>
        <div class="span-4"><label>Nội dung liên hệ 1</label><input id="recipient_telephone"></div>
        <div class="span-2"><label>Nhãn liên hệ 2</label><input id="recipient_facsimile_label"></div>
        <div class="span-4"><label>Nội dung liên hệ 2</label><input id="recipient_facsimile"></div>
        <div class="span-2"><label>Nhãn email</label><input id="recipient_email_label"></div>
        <div class="span-4"><label>Email</label><input id="recipient_email"></div>
        <div class="span-6"><label>Attention</label><input id="recipient_attention"></div>

        <div class="section-title">Thông tin thư</div>
        <div class="span-3"><label>Y/R</label><input id="yr_ref"></div>
        <div class="span-3"><label>Ngày báo cáo</label><input id="report_date"></div>
        <div class="span-3"><label>Lời chào</label><input id="salutation"></div>
        <div class="span-3"><label>Debit Note No.</label><input id="debit_note_no"></div>
        <div class="span-6"><label>Người ký</label><input id="signer_name"></div>
        <div class="span-6"><label>Chức danh người ký</label><input id="signer_role"></div>
      </div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head"><h2>4. Tạo 02 file Word</h2></div>
    <div class="panel-body">
      <div class="footer-actions">
        <input id="output_dir" class="path" placeholder="Thư mục lưu kết quả">
        <button id="generate" class="accent">Tạo Application as filed + Report</button>
        <button id="openFolder" class="secondary">Mở thư mục</button>
        <button id="shutdown" class="danger">Thoát app</button>
        <span id="generateBusy" class="busy">Đang tạo 02 file Word...</span>
      </div>
      <div class="privacy"><b>Kết quả:</b> `[EN] Application as filed.docx` và `Report on filing.doc` được lưu chung vào thư mục đã chọn. Máy cần cài Microsoft Word để tạo Report.</div>
      <div id="results" class="results"></div>
    </div>
  </section>
</main>
<script>
const fieldIds = [
  "application_type","application_no","filing_date","or_ref","pct_application_no","pct_filing_date",
  "pct_publication_no","pct_publication_date","title_vn","title_en","ipc",
  "applicant_name","applicant_address","representative_code","representative_name_en",
  "representative_address_en","representative_phone","representative_email","inventor_name","inventor_nationality",
  "inventor_address","inventor_2_name","inventor_2_nationality","inventor_2_address",
  "inventor_3_name","inventor_3_nationality","inventor_3_address",
  "priority_no","priority_date","priority_country","priority_2_no","priority_2_date","priority_2_country",
  "priority_3_no","priority_3_date","priority_3_country",
  "independent_claims","request_form_pages","specification_pages","abstract_pages",
  "extra_spec_pages","receiving_officer","filing_fee","formality_fee","extra_pages_fee",
  "classification_subclasses","classification_fee","vietnamese_translation_pages",
  "priority_request_count","priority_fee","amendment_request_count","amendment_fee",
  "search_claims","search_fee","publication_fee","substantive_claims","substantive_fee",
  "substantive_extra_pages","substantive_extra_fee","total_fee","additional_pages",
  "amendment_text_en","other_doc_1_name","other_doc_1_pages","other_doc_2_name",
  "other_doc_2_pages","other_doc_3_name","other_doc_3_pages","other_doc_4_name",
  "other_doc_4_pages","recipient_name","recipient_address_line1",
  "recipient_address_line2","recipient_address_line3","recipient_telephone_label",
  "recipient_telephone","recipient_facsimile_label","recipient_facsimile",
  "recipient_email_label","recipient_email","recipient_attention","yr_ref","report_date",
  "salutation","debit_note_no","signer_name","signer_role"
];
const booleanFieldIds = [
  "hard_copy_requested","is_pct_application","has_filing_amendments",
  "is_divisional_application","is_converted_application","is_state_budget_invention",
  "priority_basis_vietnam","priority_basis_paris","priority_basis_other",
  "substantive_exam_requested","representative_is_ip_agent","has_further_inventors",
  "filing_fee_selected","formality_fee_selected","extra_pages_fee_selected",
  "classification_fee_selected","priority_fee_selected","amendment_fee_selected",
  "search_fee_selected","publication_fee_selected","substantive_fee_selected",
  "substantive_extra_fee_selected","has_request_form","has_specification",
  "has_fee_receipt","has_abstract","has_vietnamese_translation","has_power_of_attorney",
  "has_poa_original","has_poa_copy","poa_original_will_follow","has_priority_documents",
  "has_first_application_copy","has_priority_assignment","has_application_assignment",
  "has_additional_documents"
];
const recipientProfiles = {
  ip_march: {
    recipient_name:"IP MARCH",
    recipient_address_line1:"1506 Satellite Building, 63 Zhichun Road",
    recipient_address_line2:"Haidian District, Beijing, 100190, China",recipient_address_line3:"",
    recipient_telephone_label:"Tel",recipient_telephone:"86-10-62966619",
    recipient_facsimile_label:"Fax",recipient_facsimile:"86-10-62983448",
    recipient_email_label:"Email",recipient_email:"mail@ipmarch.cn; clchai@ipmarch.cn",recipient_attention:""
  },
  global_ip: {
    recipient_name:"Global IP Southeast Asia Pte Ltd.",
    recipient_address_line1:"Suite 2B-1, Level 21, Block 2B, Plaza Sentral, Jalan",
    recipient_address_line2:"Stesen Sentral 5, KL Sentral, 50470 Kuala Lumpur.",
    recipient_address_line3:"",recipient_telephone_label:"Tel",recipient_telephone:"+603-78765050",
    recipient_facsimile_label:"Fax",recipient_facsimile:"",recipient_email_label:"Email",recipient_email:"postoffice@gip-asean.com",
    recipient_attention:"Ms. Wong"
  },
  pintas: {
    recipient_name:"PINTAS CONSULTING GROUP SDN. BHD.",
    recipient_address_line1:"No.19, Jalan SS 1/36, 47300 Petaling Jaya,",
    recipient_address_line2:"Selangor, Malaysia.",recipient_address_line3:"",
    recipient_telephone_label:"Tel",recipient_telephone:"+603- 7876 5050",recipient_facsimile_label:"Fax",recipient_facsimile:"+603- 7876 2678",
    recipient_email_label:"Email",recipient_email:"patent23@pintas-ip.com",recipient_attention:""
  },
  fukami: {
    recipient_name:"FUKAMI PATENT OFFICE, P.C.",
    recipient_address_line1:"Nakanoshima Festival Tower West 26F.",
    recipient_address_line2:"3-2-4 Nakanoshima, Kita-ku, Osaka 530-0005 Japan",
    recipient_address_line3:"",recipient_telephone_label:"Tel",recipient_telephone:"81-6-4707-2021",
    recipient_facsimile_label:"Fax",recipient_facsimile:"81-6-4707-1731",recipient_email_label:"Email",recipient_email:"",
    recipient_attention:""
  },
  taiwan: {
    recipient_name:"TAIWAN INTELLECTUAL PROPERTY AGENT CO., LTD",
    recipient_address_line1:"12F-3, No.343, Junghe Road, Yunghe,",
    recipient_address_line2:"Taipei 234, Taiwan",recipient_address_line3:"",
    recipient_telephone_label:"Tel",recipient_telephone:"886-2-3233-9068",recipient_facsimile_label:"Fax",recipient_facsimile:"",
    recipient_email_label:"Email",recipient_email:"",recipient_attention:""
  },
  fujimoto: {
    recipient_name:"FUJIMOTO & PARTNERS",
    recipient_address_line1:"Sakaisuji-Inabata Bldg. 2F, 15-14, Minamisenba1-",
    recipient_address_line2:"chome, Chuo-ku, Osaka 542-0081, Japan.",
    recipient_address_line3:"",recipient_telephone_label:"Tel",recipient_telephone:"+81 6 6271 7908",
    recipient_facsimile_label:"Fax",recipient_facsimile:"+81 6 6271 7910/7916",
    recipient_email_label:"Email",recipient_email:"j.harada@sun-group.co.jp",recipient_attention:"Mr. Junji Harada"
  },
  simat: {
    recipient_name:"SIMAT IP FIRM",
    recipient_address_line1:"A: 918-03, 9/F, (Minsheng Banking Financial Building) Bldg.,",
    recipient_address_line2:"23, Harmony Times Square, Wangdun Road, Suzhou Industrial",
    recipient_address_line3:"Park, Jiangsu Province, China",
    recipient_telephone_label:"T",recipient_telephone:"(+86) 0512-89160501",
    recipient_facsimile_label:"M",recipient_facsimile:"(+86) 13771767491",
    recipient_email_label:"Email",recipient_email:"",recipient_attention:""
  },
  panasonic: {
    recipient_name:"PANASONIC APPLIANCES VIETNAM CO., LTD.",
    recipient_address_line1:"Lot B6, Thang Long Industrial Park, Thien Loc Commune,",
    recipient_address_line2:"Hanoi City, Vietnam.",recipient_address_line3:"",
    recipient_telephone_label:"Tel",recipient_telephone:"(+84) 221 625 1700",
    recipient_facsimile_label:"Fax",recipient_facsimile:"+603- 7876 2678",
    recipient_email_label:"Email",recipient_email:"",recipient_attention:""
  },
  be_ip: {
    recipient_name:"BE-IP CONSULTANCY LTD.",
    recipient_address_line1:"A: Room 2510, Building 5, Wanda Plaza, Jindong District,",
    recipient_address_line2:"Jinhua City, Zhejiang Province, China.",recipient_address_line3:"",
    recipient_telephone_label:"T",recipient_telephone:"+86 579 8267 1929",
    recipient_facsimile_label:"M",recipient_facsimile:"+86 173 6450 9342",
    recipient_email_label:"Email",recipient_email:"",recipient_attention:""
  }
};
const recipientFieldIds = [
  "recipient_name","recipient_address_line1","recipient_address_line2",
  "recipient_address_line3","recipient_telephone_label","recipient_telephone",
  "recipient_facsimile_label","recipient_facsimile","recipient_email_label",
  "recipient_email","recipient_attention"
];
let currentData = {};
const byId = id => document.getElementById(id);
function showAlert(message, kind="warn") {
  const box=byId("alerts"); box.className="alerts show "+kind;
  box.innerHTML=Array.isArray(message)?message.map(x=>"• "+escapeHtml(x)).join("<br>"):escapeHtml(message);
}
function clearAlert(){byId("alerts").className="alerts";byId("alerts").textContent=""}
function escapeHtml(value){const d=document.createElement("div");d.textContent=value??"";return d.innerHTML}
function applyRecipientProfile(id){
  const profile=recipientProfiles[id];
  if(!profile)return;
  for(const field of recipientFieldIds)byId(field).value=profile[field]||"";
}
function detectRecipientProfile(data){
  const name=String(data?.recipient_name??"").trim().toUpperCase();
  for(const [id,profile] of Object.entries(recipientProfiles)){
    if(name&&name===profile.recipient_name.toUpperCase())return id;
  }
  if(name)return "custom";
  return data?.application_type==="Utility Solution"?"pintas":"global_ip";
}
function inventorRecord(value){
  return {
    name:String(value?.name??"").trim(),
    nationality:String(value?.nationality??"").trim(),
    address:String(value?.address??"").trim()
  };
}
function applicantRecord(value){
  return {name:String(value?.name??"").trim(),address:String(value?.address??"").trim()};
}
function applicantsFromData(data){
  if(Array.isArray(data?.applicants)&&data.applicants.length){
    return data.applicants.map(applicantRecord).filter(item=>item.name||item.address);
  }
  return [{name:data?.applicant_name,address:data?.applicant_address}].map(applicantRecord).filter(item=>item.name||item.address);
}
function renumberAdditionalApplicants(){
  for(const [index,card] of [...byId("additionalApplicants").children].entries()){
    card.querySelector(".applicant-number").textContent=`Chủ đơn thứ ${index+2}`;
  }
}
function appendAdditionalApplicant(value={}){
  const record=applicantRecord(value);
  const card=document.createElement("div");
  card.className="inventor-card";
  card.innerHTML=`
    <div class="inventor-card-head"><span class="applicant-number"></span><button type="button" class="danger remove-applicant">Xóa</button></div>
    <div class="grid">
      <div class="span-4"><label>Tên chủ đơn</label><input data-applicant-field="name"></div>
      <div class="span-8"><label>Địa chỉ</label><textarea data-applicant-field="address"></textarea></div>
    </div>`;
  for(const field of ["name","address"]){
    card.querySelector(`[data-applicant-field="${field}"]`).value=record[field];
  }
  card.querySelector(".remove-applicant").addEventListener("click",()=>{card.remove();renumberAdditionalApplicants();});
  byId("additionalApplicants").appendChild(card);
  renumberAdditionalApplicants();
}
function renderApplicants(data){
  const records=applicantsFromData(data);
  if(records.length){byId("applicant_name").value=records[0].name;byId("applicant_address").value=records[0].address;}
  byId("additionalApplicants").innerHTML="";
  for(const record of records.slice(1))appendAdditionalApplicant(record);
}
function collectApplicants(data){
  const records=[applicantRecord({name:data.applicant_name,address:data.applicant_address})];
  for(const card of byId("additionalApplicants").children){
    records.push(applicantRecord({name:card.querySelector('[data-applicant-field="name"]').value,address:card.querySelector('[data-applicant-field="address"]').value}));
  }
  return records.filter(item=>item.name||item.address);
}
function inventorsFromData(data){
  if(Array.isArray(data?.inventors)&&data.inventors.length){
    return data.inventors.map(inventorRecord).filter(item=>item.name||item.nationality||item.address);
  }
  return [
    {name:data?.inventor_name,nationality:data?.inventor_nationality,address:data?.inventor_address},
    {name:data?.inventor_2_name,nationality:data?.inventor_2_nationality,address:data?.inventor_2_address},
    {name:data?.inventor_3_name,nationality:data?.inventor_3_nationality,address:data?.inventor_3_address}
  ].map(inventorRecord).filter(item=>item.name||item.nationality||item.address);
}
function renumberAdditionalInventors(){
  for(const [index,card] of [...byId("additionalInventors").children].entries()){
    card.querySelector(".inventor-number").textContent=`Tác giả thứ ${index+4}`;
  }
}
function appendAdditionalInventor(value={}){
  const record=inventorRecord(value);
  const card=document.createElement("div");
  card.className="inventor-card";
  card.innerHTML=`
    <div class="inventor-card-head"><span class="inventor-number"></span><button type="button" class="danger remove-inventor">Xóa</button></div>
    <div class="grid">
      <div class="span-4"><label>Họ tên</label><input data-inventor-field="name"></div>
      <div class="span-2"><label>Quốc tịch</label><input data-inventor-field="nationality"></div>
      <div class="span-6"><label>Địa chỉ</label><textarea data-inventor-field="address"></textarea></div>
    </div>`;
  for(const field of ["name","nationality","address"]){
    card.querySelector(`[data-inventor-field="${field}"]`).value=record[field];
  }
  card.querySelector(".remove-inventor").addEventListener("click",()=>{
    card.remove();renumberAdditionalInventors();
  });
  byId("additionalInventors").appendChild(card);
  renumberAdditionalInventors();
}
function renderAdditionalInventors(data){
  byId("additionalInventors").innerHTML="";
  for(const inventor of inventorsFromData(data).slice(3))appendAdditionalInventor(inventor);
}
function collectInventors(data){
  const records=[
    {name:data.inventor_name,nationality:data.inventor_nationality,address:data.inventor_address},
    {name:data.inventor_2_name,nationality:data.inventor_2_nationality,address:data.inventor_2_address},
    {name:data.inventor_3_name,nationality:data.inventor_3_nationality,address:data.inventor_3_address}
  ].map(inventorRecord);
  for(const card of byId("additionalInventors").children){
    const value={};
    for(const field of ["name","nationality","address"]){
      value[field]=card.querySelector(`[data-inventor-field="${field}"]`).value;
    }
    records.push(inventorRecord(value));
  }
  return records.filter(item=>item.name||item.nationality||item.address);
}
function fillForm(data){
  currentData=data||{};
  for(const id of fieldIds){if(byId(id))byId(id).value=currentData[id]??""}
  for(const id of booleanFieldIds){if(byId(id))byId(id).checked=Boolean(currentData[id])}
  const profileId=detectRecipientProfile(currentData);
  byId("recipient_profile").value=profileId;
  if(!String(currentData.recipient_name??"").trim())applyRecipientProfile(profileId);
  renderAdditionalInventors(currentData);
  renderApplicants(currentData);
  if(String(currentData.pct_application_no??"").trim())byId("is_pct_application").checked=true;
  if(inventorsFromData(currentData).length>1)byId("has_further_inventors").checked=true;
  if(currentData.warnings?.length)showAlert(currentData.warnings,"warn");else showAlert("Đã đọc PDF. Anh kiểm tra các ô màu vàng trước khi xuất.","good");
}
function collectData(){
  const data={...currentData};
  for(const id of fieldIds){if(byId(id))data[id]=byId(id).value.trim()}
  for(const id of booleanFieldIds){if(byId(id))data[id]=byId(id).checked}
  data.inventors=collectInventors(data);
  data.applicants=collectApplicants(data);
  data.has_further_applicants=data.applicants.length>1;
  if(data.pct_application_no)data.is_pct_application=true;
  if(data.inventors.length>1)data.has_further_inventors=true;
  return data;
}
async function post(path,body){
  const response=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const data=await response.json().catch(()=>({error:"Phản hồi của app không hợp lệ."}));
  if(!response.ok){const error=new Error(data.error||"Có lỗi xảy ra.");error.data=data;throw error}
  return data;
}
let filingParseSerial=0;
async function parseFile(file){
  if(!file)return;
  const serial=++filingParseSerial;byId("parseBusy").classList.remove("show");
  currentData.source_pdf="";byId("generate").disabled=true;byId("results").innerHTML="";
  if(!file.name.toLowerCase().endsWith(".pdf")){showAlert("Vui lòng chọn đúng file PDF.","error");return}
  byId("filename").textContent=file.name;byId("parseBusy").classList.add("show");clearAlert();
  try{
    const dataUrl=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file)});
    const result=await post("/api/parse",{filename:file.name,data_url:dataUrl});
    if(serial!==filingParseSerial)return;
    const detectedKind=result.route_kind;
    const currentKind=new URLSearchParams(location.search).get('softip_kind');
    if(window.parent!==window&&['patent','utility_solution','industrial_design'].includes(detectedKind)&&detectedKind!==currentKind){
      window.parent.postMessage({type:'softip-filing-route',kind:detectedKind,file},'*');
      showAlert('Đã nhận diện loại hồ sơ. Đang chuyển sang đúng màn hình Filing…','good');
      return;
    }
    if(detectedKind==='industrial_design'){
      showAlert(result.message,'warn');
      return;
    }
    fillForm(result.data);
  }catch(error){if(serial===filingParseSerial)showAlert(error.message,"error")}
  finally{if(serial===filingParseSerial){byId("parseBusy").classList.remove("show");byId("generate").disabled=!currentData.source_pdf}}
}
byId("pdfInput").addEventListener("change",event=>parseFile(event.target.files[0]));
byId("addInventor").addEventListener("click",()=>appendAdditionalInventor());
byId("addApplicant").addEventListener("click",()=>appendAdditionalApplicant());
byId("recipient_profile").addEventListener("change",event=>{
  if(event.target.value!=="custom")applyRecipientProfile(event.target.value);
});
byId("pct_application_no").addEventListener("input",event=>{
  if(event.target.value.trim())byId("is_pct_application").checked=true;
});
const drop=byId("drop");
for(const name of ["dragenter","dragover"]){drop.addEventListener(name,event=>{event.preventDefault();drop.classList.add("drag")})}
for(const name of ["dragleave","drop"]){drop.addEventListener(name,event=>{event.preventDefault();drop.classList.remove("drag")})}
drop.addEventListener("drop",event=>parseFile(event.dataTransfer.files[0]));
async function generate(overwrite=false){
  if(!currentData.source_pdf){showAlert("Anh chọn và đọc PDF trước khi tạo file.","error");return}
  byId("generate").disabled=true;byId("generateBusy").classList.add("show");byId("results").innerHTML="";
  try{
    const result=await post("/api/generate",{data:collectData(),output_dir:byId("output_dir").value,overwrite});
    byId("results").innerHTML=result.files.map(file=>`<div class="file-result"><span>${escapeHtml(file.path)}</span><a href="${file.download}">Tải file</a></div>`).join("");
    showAlert("Đã tạo EN Application as filed và Report on filing. Anh mở hai file Word và kiểm tra lần cuối trước khi gửi.","good");
  }catch(error){
    if(error.data?.existing && !overwrite && confirm("File đã tồn tại:\\n"+error.data.existing.join("\\n")+"\\n\\nGhi đè?"))return generate(true);
    showAlert(error.message,"error");
  }finally{byId("generate").disabled=false;byId("generateBusy").classList.remove("show")}
}
byId("generate").addEventListener("click",()=>generate(false));
byId("generate").disabled=true;
byId("openFolder").addEventListener("click",async()=>{try{await post("/api/open-folder",{output_dir:byId("output_dir").value})}catch(e){showAlert(e.message,"error")}});
byId("shutdown").addEventListener("click",async()=>{try{await post("/api/shutdown",{});document.body.innerHTML="<main class='shell'><section class='panel'><div class='panel-body'><h2>App đã đóng.</h2><p>Anh có thể đóng thẻ trình duyệt này.</p></div></section></main>"}catch(e){}});
fetch("/api/config").then(r=>r.json()).then(config=>{byId("output_dir").value=config.output_dir||""}).catch(()=>{});
</script>
</body>
</html>"""


class AppState:
    def __init__(self) -> None:
        config = load_config()
        self.session_dir = Path(tempfile.mkdtemp(prefix="havip_filing_"))
        self.output_dir = Path(config.get("output_dir") or default_output_dir())
        self.generated: dict[str, Path] = {}

    def cleanup(self) -> None:
        shutil.rmtree(self.session_dir, ignore_errors=True)


class SafeThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        stream = sys.stderr
        if stream is None:
            return
        try:
            stream.write(f"Request error from {client_address!r}\n")
            traceback.print_exc(file=stream)
        except Exception:
            pass


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "SoftIP/" + APP_VERSION

    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, format, *args):
        if getattr(self.server, "quiet", False) or sys.stderr is None:
            return
        try:
            super().log_message(format, *args)
        except (OSError, ValueError):
            pass

    def _send(self, payload: bytes, content_type: str, status=HTTPStatus.OK, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, data, status=HTTPStatus.OK):
        self._send(
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise FilingError("Yêu cầu không hợp lệ.") from exc
        if length > MAX_UPLOAD * 2:
            raise FilingError("Dữ liệu gửi lên app quá lớn.")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            raise FilingError("Dữ liệu gửi lên app không hợp lệ.") from exc

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._send(HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/config":
            self._json({"output_dir": str(self.state.output_dir)})
            return
        if parsed.path == "/api/download":
            name = urllib.parse.parse_qs(parsed.query).get("name", [""])[0]
            path = self.state.generated.get(name)
            if not path or not path.exists():
                self._json({"error": "File không còn tồn tại."}, HTTPStatus.NOT_FOUND)
                return
            disposition = f"attachment; filename*=UTF-8''{urllib.parse.quote(path.name)}"
            self._send(
                path.read_bytes(),
                mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                extra_headers={"Content-Disposition": disposition},
            )
            return
        self._json({"error": "Không tìm thấy địa chỉ này."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        try:
            body = self._read_json()
            if self.path == "/api/parse":
                self._handle_parse(body)
            elif self.path == "/api/generate":
                self._handle_generate(body)
            elif self.path == "/api/open-folder":
                self._handle_open_folder(body)
            elif self.path == "/api/shutdown":
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self._json({"error": "Không tìm thấy địa chỉ này."}, HTTPStatus.NOT_FOUND)
        except FilingError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._json({"error": f"Lỗi không mong muốn: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_parse(self, body: dict):
        filename = Path(str(body.get("filename") or "application.pdf")).name
        if not filename.lower().endswith(".pdf"):
            raise FilingError("Vui lòng chọn đúng file PDF.")
        data_url = str(body.get("data_url") or "")
        if "," not in data_url:
            raise FilingError("Không nhận được nội dung PDF.")
        try:
            payload = base64.b64decode(data_url.split(",", 1)[1], validate=True)
        except Exception as exc:
            raise FilingError("Nội dung PDF không hợp lệ.") from exc
        if len(payload) > MAX_UPLOAD:
            raise FilingError("PDF lớn hơn giới hạn 100 MB.")
        if not payload.startswith(b"%PDF"):
            raise FilingError("File được chọn không phải PDF hợp lệ.")
        upload_dir = self.state.session_dir / uuid.uuid4().hex
        upload_dir.mkdir()
        pdf_path = upload_dir / filename
        pdf_path.write_bytes(payload)
        try:
            data = parse_filing_pdf(pdf_path)
        except DesignFilingRequired as exc:
            self._json({"route_kind": "industrial_design", "message": str(exc)})
            return
        data.source_pdf = str(pdf_path)
        kind = 'utility_solution' if data.application_type == 'Utility Solution' else 'patent'
        self._json({"data": combined_mapping(data), "route_kind": kind})

    def _handle_generate(self, body: dict):
        data = data_from_mapping(body.get("data") or {})
        output_dir = Path(str(body.get("output_dir") or self.state.output_dir)).expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        case = CASE_SAFE.sub("_", data.application_no.strip()) or "Patent_Filing"
        expected = [
            output_dir / f"{case} [EN] Application as filed.docx",
            output_dir / f"{case} Report on filing.doc",
        ]
        existing = [path.name for path in expected if path.exists()]
        if existing and not body.get("overwrite"):
            self._json({"error": "File đã tồn tại.", "existing": existing}, HTTPStatus.CONFLICT)
            return
        outputs = generate_documents(data, output_dir)
        verify_docx_basic(outputs)
        self.state.generated.update({path.name: path for path in outputs})
        self.state.output_dir = output_dir
        save_config({"output_dir": str(output_dir)})
        self._json(
            {
                "files": [
                    {
                        "name": path.name,
                        "path": str(path),
                        "download": "/api/download?name=" + urllib.parse.quote(path.name),
                    }
                    for path in outputs
                ]
            }
        )

    def _handle_open_folder(self, body: dict):
        path = Path(str(body.get("output_dir") or self.state.output_dir)).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)
        self._json({"ok": True})


def run_server(port=0, no_browser=False, quiet=False):
    state = AppState()
    server = SafeThreadingHTTPServer(("127.0.0.1", port), RequestHandler)
    server.state = state  # type: ignore[attr-defined]
    server.quiet = quiet  # type: ignore[attr-defined]
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if sys.stdout is not None:
        print(url, flush=True)
    if not no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url, new=1)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
        state.cleanup()


def run_hidden_server_self_test(result_path: str):
    state = AppState()
    server = SafeThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
    server.state = state  # type: ignore[attr-defined]
    server.quiet = False  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    old_stdout, old_stderr = sys.stdout, sys.stderr
    result: dict[str, object] = {}
    failure: Exception | None = None
    try:
        sys.stdout = None
        sys.stderr = None
        with urllib.request.urlopen(url + "/", timeout=10) as response:
            html = response.read()
            result["root_status"] = response.status
            result["html_bytes"] = len(html)
            result["has_title"] = (
                b"SoftIP - Filing Report"
                in html
            )
            result["has_version_2_3"] = b"Version 2.3" in html
            result["combined_ui"] = all(
                marker in html
                for marker in (
                    b"Patent &amp; Utility Solution Filing Assistant",
                    b"Application as filed + Report",
                    b"[EN] Application as filed.docx",
                    b"Report on filing.doc",
                )
            )
            result["has_multiple_inventor_ui"] = (
                b"additionalInventors" in html and b"addInventor" in html
            )
            result["recipient_dropdown"] = (
                b'id="recipient_profile" class="recipient-picker"' in html
                and b'id="recipient_profile" class="recipient-picker" size=' not in html
                and b"FUKAMI PATENT OFFICE, P.C." in html
                and b"FUJIMOTO &amp; PARTNERS" in html
                and b"Global IP Southeast Asia Pte Ltd." in html
                and b"PINTAS CONSULTING GROUP SDN. BHD." in html
                and b"TAIWAN INTELLECTUAL PROPERTY AGENT CO., LTD" in html
                and b"SIMAT IP FIRM" in html
                and b"PANASONIC APPLIANCES VIETNAM CO., LTD." in html
                and b"BE-IP CONSULTANCY LTD." in html
            )
            if not all(
                (
                    result["has_title"],
                    result["has_version_2_3"],
                    result["combined_ui"],
                    result["has_multiple_inventor_ui"],
                    result["recipient_dropdown"],
                )
            ):
                raise FilingError("Giao diện tích hợp v2.3 không hợp lệ.")
        with urllib.request.urlopen(url + "/api/config", timeout=10) as response:
            config = json.loads(response.read().decode("utf-8"))
            result["config_status"] = response.status
            result["has_output_dir"] = bool(config.get("output_dir"))
    except Exception as exc:
        failure = exc
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr
        server.shutdown()
        server.server_close()
        state.cleanup()
    path = Path(result_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if failure:
        raise FilingError(f"Hidden server self-test failed: {failure}")



def run_self_test(
    pdf_path: str,
    output_dir: str,
    template_dir: str | None,
    multiple_inventors: bool = False,
    classification_fee: bool = False,
    result_path: str | None = None,
):
    data = parse_filing_pdf(pdf_path)
    expected_inventors: list[str] = []
    if multiple_inventors:
        expected_inventors = [
            "WANG, Qijun",
            "ZENG, Zhi",
            "ZENG, Yu",
            "ZHEN, Hongliang",
            "DONG, Yuanyuan",
            "WANG, Hongxian",
            "ZHAO, Da",
            "JIA, Zhaodi",
        ]
        inventor_address = (
            "No. 99, the Pearl River East Road, Jingyang District Deyang, "
            "Sichuan 618099, China"
        )
        data.application_no = "1-2026-09999"
        data.pct_application_no = "PCT/CN2024/138912"
        data.pct_filing_date = "12 December 2024"
        data.pct_publication_no = "WO2026/113066"
        data.pct_publication_date = "04 June 2026"
        # Deliberately leave this False: generation must infer the PCT checkbox
        # from the non-empty PCT application number.
        data.is_pct_application = False
        data.inventors = [
            {"name": name, "nationality": "Chinese", "address": inventor_address}
            for name in expected_inventors
        ]
        data.inventor_name = expected_inventors[0]
        data.inventor_nationality = "Chinese"
        data.inventor_address = inventor_address
        data.inventor_2_name = expected_inventors[1]
        data.inventor_2_nationality = "Chinese"
        data.inventor_2_address = inventor_address
        data.inventor_3_name = expected_inventors[2]
        data.inventor_3_nationality = "Chinese"
        data.inventor_3_address = inventor_address
    if classification_fee:
        data.classification_fee_selected = True
        data.classification_subclasses = "1"
        data.classification_fee = "100.000"
        if data.application_type == "Patent":
            data.total_fee = "4.535.000"
    outputs = [
        generate_english_application(data, output_dir, template_dir=template_dir)
    ]
    checks = verify_docx_basic(outputs)
    if multiple_inventors:
        application_path = outputs[0]
        with zipfile.ZipFile(application_path) as package:
            document_xml = package.read("word/document.xml").decode("utf-8")
        inventor_occurrences = {
            name: document_xml.count(name) for name in expected_inventors
        }
        pct_checkbox_marked = (
            'w:font="Wingdings" w:char="F0FD"' in document_xml
        )
        checks.append(
            {
                "multiple_inventors": inventor_occurrences,
                "pct_checkbox_marked": pct_checkbox_marked,
            }
        )
        if not all(count == 1 for count in inventor_occurrences.values()):
            raise FilingError("Self-test failed: not every inventor was inserted exactly once.")
        if not pct_checkbox_marked:
            raise FilingError("Self-test failed: PCT checkbox was not marked.")
    if classification_fee:
        application_path = outputs[0]
        with zipfile.ZipFile(application_path) as package:
            document_xml = package.read("word/document.xml").decode("utf-8")
        fee_rows = [
            row
            for row in re.findall(r"<w:tr(?: [^>]*)?>.*?</w:tr>", document_xml, re.S)
            if "Fees for International Classification" in row
        ]
        classification_fee_row_ok = (
            len(fee_rows) == 1
            and 'w:char="F0FD"' in fee_rows[0]
            and "01 subclass" in fee_rows[0]
            and "100,000" in fee_rows[0]
        )
        checks.append({"classification_fee_row": classification_fee_row_ok})
        if not classification_fee_row_ok:
            raise FilingError(
                "Self-test failed: classification fee row was not filled correctly."
            )
    result = json.dumps(
        {
            "data": combined_mapping(data),
            "outputs": [str(path) for path in outputs],
            "checks": checks,
        },
        ensure_ascii=False,
        indent=2,
    )
    if result_path:
        target = Path(result_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result, encoding="utf-8")
    elif sys.stdout is not None:
        print(result)


def run_report_subject_self_test(result_path: str) -> None:
    non_pct = data_from_mapping(
        {
            "application_type": "Patent",
            "application_no": "1-2026-03056",
            "pct_application_no": "",
            "priority_no": "US18/765432",
        }
    )
    pct = data_from_mapping(
        {
            "application_type": "Patent",
            "application_no": "1-2026-05840",
            "pct_application_no": "PCT/JP2024/046184",
            "priority_no": "2024-004726",
        }
    )
    non_pct_subject = _report_subject_text(non_pct, non_pct.priority_no)
    pct_subject = _report_subject_text(pct, pct.priority_no)
    expected_non_pct = (
        "Vietnam –New Patent Application No. 1-2026-03056 "
        "claiming priority from US18/765432"
    )
    expected_pct = (
        "Vietnam – Entry into the national phase of the PCT application No. "
        "PCT/JP2024/046184 under Patent Application No. 1-2026-05840"
    )
    checks = {
        "non_pct_exact": non_pct_subject == expected_non_pct,
        "non_pct_priority_inserted": non_pct.priority_no in non_pct_subject,
        "pct_exact": pct_subject == expected_pct,
        "pct_number_inserted": pct.pct_application_no in pct_subject,
        "pct_priority_not_used": pct.priority_no not in pct_subject,
        "re_prefix_preserved_non_pct": "Re.: " + non_pct_subject
        == "Re.: " + expected_non_pct,
        "re_prefix_preserved_pct": "Re.: " + pct_subject
        == "Re.: " + expected_pct,
    }
    result = {
        "passed": all(checks.values()),
        "checks": checks,
        "non_pct_subject": "Re.: " + non_pct_subject,
        "pct_subject": "Re.: " + pct_subject,
    }
    target = Path(result_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if not result["passed"]:
        raise FilingError("Report subject self-test failed.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", metavar="PDF")
    parser.add_argument("--self-test-multiple-inventors", action="store_true")
    parser.add_argument("--self-test-classification-fee", action="store_true")
    parser.add_argument("--self-test-result")
    parser.add_argument("--output-dir")
    parser.add_argument("--template-dir")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--hidden-server-self-test-result")
    parser.add_argument("--report-subject-self-test-result")
    args = parser.parse_args()
    if args.self_test:
        if not args.output_dir:
            parser.error("--output-dir is required with --self-test")
        run_self_test(
            args.self_test,
            args.output_dir,
            args.template_dir,
            multiple_inventors=args.self_test_multiple_inventors,
            classification_fee=args.self_test_classification_fee,
            result_path=args.self_test_result,
        )
        return
    if args.hidden_server_self_test_result:
        run_hidden_server_self_test(args.hidden_server_self_test_result)
        return
    if args.report_subject_self_test_result:
        run_report_subject_self_test(args.report_subject_self_test_result)
        return
    run_server(port=args.port, no_browser=args.no_browser, quiet=args.quiet)


if __name__ == "__main__":
    main()
