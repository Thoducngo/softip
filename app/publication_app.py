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
import urllib.parse
import urllib.request
import uuid
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from publication_core import (
    PublicationError,
    data_from_mapping,
    generate_documents,
    parse_publication_pdf,
    verify_docx_basic,
)


APP_TITLE = "SoftIP - Publication"
MAX_UPLOAD = 100 * 1024 * 1024
CASE_SAFE = re.compile(r'[<>:"/\\|?*]+')


def config_path() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home()))
    return base / "HAVIP" / "PublicationAssistant" / "settings.json"


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "HAVIP Publication Assistant" / "Outputs"


def load_config() -> dict:
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(data: dict):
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
<title>SoftIP - Publication</title>
<style>
:root{--navy:#101c55;--blue:#1f4e8c;--gold:#f5b942;--paper:#f5f7fb;--text:#182033;--muted:#667085;--line:#d9e0ea;--warn:#fff4d6;--ok:#18794e}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--text);font-family:"Segoe UI",Arial,sans-serif}
header{background:linear-gradient(120deg,#0d1749,#172b72);color:white;padding:24px max(24px,calc((100vw - 1180px)/2));display:flex;align-items:center;justify-content:space-between;gap:22px;box-shadow:0 3px 14px #0d174930}
.brand small{display:block;color:#cad6ff;font-weight:700;letter-spacing:.14em;margin-bottom:6px}.brand h1{font-size:27px;line-height:1.1;margin:0}.brand p{color:#dce5ff;margin:7px 0 0}
.privacy{font-size:13px;color:#e9eeff;border:1px solid #ffffff35;border-radius:999px;padding:8px 12px;white-space:nowrap}
main{max-width:1180px;margin:20px auto 50px;padding:0 20px}
.source-card,.panel,.actionbar{background:white;border:1px solid #e1e6ee;border-radius:14px;box-shadow:0 6px 24px #26344f0b}
.source-card{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:14px;padding:17px 18px}
.step{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;background:var(--gold);color:var(--navy);font-weight:800}
.source-text b{display:block;color:var(--navy);margin-bottom:4px}.source-text span{font-size:13px;color:var(--muted)}
.source-controls{display:flex;align-items:end;gap:10px}.type-control{min-width:210px}.type-control span{display:block;color:var(--muted);font-size:11px;font-weight:700;margin:0 0 5px 2px}
button,.file-button{border:0;border-radius:9px;padding:10px 16px;font:600 14px "Segoe UI",Arial;cursor:pointer;transition:.15s}
button:hover,.file-button:hover{transform:translateY(-1px)}button:disabled{opacity:.55;cursor:wait;transform:none}
.primary{background:var(--blue);color:white}.secondary,.file-button{background:#edf2f8;color:var(--blue)}.ghost{background:transparent;color:var(--muted);border:1px solid var(--line)}
input[type=file]{display:none}.file-name{font-size:13px;color:var(--muted);margin-top:6px;word-break:break-all}
.tabs{display:flex;gap:5px;margin:16px 0 0;padding-left:8px}.tab{background:#e9edf4;color:#5c6575;border-radius:9px 9px 0 0;padding:10px 18px}.tab.active{background:white;color:var(--navy);box-shadow:0 -3px 10px #2331510c}
.panel{border-radius:0 14px 14px 14px;padding:22px;min-height:440px}.page{display:none}.page.active{display:block}
.section-title{margin:3px 0 13px;color:var(--navy);font-size:17px}.section-title span{display:block;color:var(--muted);font-size:13px;font-weight:400;margin-top:4px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 18px}.field{min-width:0}.field.full{grid-column:1/-1}
label{display:flex;align-items:center;gap:7px;font-size:13px;font-weight:650;margin-bottom:6px}.manual{font-size:10px;background:#ffe39b;color:#785200;border-radius:999px;padding:2px 7px;text-transform:uppercase;letter-spacing:.04em}
input[type=text],textarea,select{width:100%;border:1px solid var(--line);border-radius:8px;padding:10px 11px;font:14px "Segoe UI",Arial;color:var(--text);background:white;outline:none}
input[type=text]:focus,textarea:focus,select:focus{border-color:#7397c4;box-shadow:0 0 0 3px #1f4e8c14}.need-check{background:var(--warn)!important}textarea{resize:vertical;min-height:72px;line-height:1.45}
.patent-only{display:none!important}body.patent-mode .patent-only{display:block!important}body.patent-mode .grid.patent-only{display:grid!important}body.patent-mode .design-only{display:none!important}.upload-inline{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.upload-inline .file-name{margin:0;flex:1}.mode-badge{display:inline-block;margin-left:7px;border-radius:999px;padding:3px 8px;background:#dce9ff;color:#224f86;font-size:10px;font-weight:800;vertical-align:2px}
.design-image-list{list-style:none;padding:0;margin:12px 0;display:grid;gap:8px}.design-image-list li{display:flex;align-items:center;gap:10px;border:1px solid var(--line);border-radius:10px;padding:8px;min-width:0}.design-image-list img{width:64px;height:64px;object-fit:contain;background:white;border-radius:6px}.design-image-list .design-image-name{flex:1;min-width:0;overflow-wrap:anywhere}.design-image-actions{display:flex;gap:4px;flex-wrap:wrap}.design-image-actions button{padding:6px 9px;font-size:12px}.design-image-hint{color:var(--muted);font-size:12px;line-height:1.5}
.triple{display:grid;grid-template-columns:2fr 1fr 1fr;gap:14px}.note{background:#edf5ff;color:#28527f;border-radius:10px;padding:12px 14px;font-size:13px;line-height:1.5;margin-top:18px}
.output-row{display:grid;grid-template-columns:1fr auto;gap:9px}.preview{margin-top:18px;background:#f0f3f7;border-radius:11px;padding:14px 16px}.preview small{color:var(--muted);font-weight:700}.preview pre{white-space:pre-wrap;margin:8px 0 0;font:14px Consolas,monospace}
.warning{margin-top:15px;color:#906200;font-size:13px;white-space:pre-line}.results{display:none;margin-top:18px;border:1px solid #b7dec9;background:#effaf4;border-radius:11px;padding:15px}.results.show{display:block}.results b{color:var(--ok)}.result-links{display:flex;flex-wrap:wrap;gap:8px;margin-top:11px}
.actionbar{position:sticky;bottom:10px;margin-top:16px;padding:13px 16px;display:flex;align-items:center;justify-content:space-between;gap:14px;z-index:3}.status{font-size:13px;color:var(--muted)}.status.busy:before{content:"";display:inline-block;width:13px;height:13px;border:2px solid #b9c4d3;border-top-color:var(--blue);border-radius:50%;margin-right:8px;vertical-align:-2px;animation:spin .7s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}
.actions{display:flex;gap:8px}.toast{position:fixed;right:22px;top:20px;max-width:420px;background:#17213b;color:white;border-radius:10px;padding:13px 16px;box-shadow:0 12px 32px #10182842;opacity:0;transform:translateY(-10px);pointer-events:none;transition:.2s;z-index:10}.toast.show{opacity:1;transform:none}.toast.error{background:#8f2634}
.header-meta{display:flex;align-items:center;gap:9px;flex-wrap:wrap;justify-content:flex-end}.license-pill{font-size:12px;border-radius:999px;padding:8px 11px;background:#ffffff18;border:1px solid #ffffff35;color:#f0f4ff}.license-pill.valid{background:#dff7e9;color:#12663f;border-color:#b5e5ca}.license-pill.invalid{background:#ffe6e9;color:#922737;border-color:#f2bfc6}
.license-gate{display:none;position:fixed;inset:0;background:#091132c7;backdrop-filter:blur(4px);z-index:20;padding:22px;align-items:center;justify-content:center}.license-gate.show{display:flex}.license-card{width:min(540px,100%);background:#fff;border-radius:16px;padding:26px;box-shadow:0 24px 70px #05091c66}.license-card h2{margin:0 0 8px;color:var(--navy)}.license-card p{color:var(--muted);line-height:1.55;margin:0 0 17px}.license-card input{width:100%;border:1px solid var(--line);border-radius:9px;padding:12px;font:600 15px Consolas,monospace;letter-spacing:.03em;text-transform:uppercase}.license-card .license-actions{display:flex;gap:9px;margin-top:12px}.license-card .license-actions button{flex:1}.license-note{margin-top:14px!important;font-size:12px}.license-error{min-height:20px;color:#982c3b!important;font-size:13px;margin-top:10px!important}
@media(max-width:760px){header{align-items:flex-start;flex-direction:column}.header-meta{justify-content:flex-start}.privacy{white-space:normal}.source-card{grid-template-columns:auto 1fr}.source-controls{grid-column:1/-1;align-items:stretch;flex-direction:column}.source-controls .file-button{text-align:center}.grid{grid-template-columns:1fr}.field.full{grid-column:auto}.triple{grid-template-columns:1fr}.tabs{overflow:auto}.tab{white-space:nowrap}.panel{border-radius:0 0 14px 14px}.actionbar{align-items:stretch;flex-direction:column}.actions button{flex:1}.license-card .license-actions{flex-direction:column}}
</style>
</head>
<body>
<div id="toast" class="toast"></div>

<header>
  <div class="brand"><small>SoftIP · PUBLICATION</small><h1>Tạo hồ sơ công bố sở hữu công nghiệp</h1><p>Kiểu dáng công nghiệp, sáng chế và giải pháp hữu ích · PDF Việt Nam → 02 file Word</p></div>
  <div class="header-meta"><div class="privacy">🔒 PDF xử lý nội bộ · Không tải nội dung hồ sơ lên Internet</div></div>
</header>
<main>
  <section class="source-card">
    <div class="step">1</div>
    <div class="source-text"><b>Chọn PDF Công báo tiếng Việt</b><span>App tự nhận dạng đơn kiểu dáng, sáng chế hoặc giải pháp hữu ích và lấy dữ liệu INID.</span><div id="fileName" class="file-name">Chưa chọn file</div></div>
    <div class="source-controls">
      <div class="type-control"><span>LOẠI HỒ SƠ</span><select id="publication_type"><option value="industrial_design">Kiểu dáng công nghiệp</option><option value="patent">Sáng chế</option><option value="utility_solution">Giải pháp hữu ích</option></select></div>
      <label class="file-button">Chọn PDF…<input id="pdfFile" type="file" accept=".pdf,application/pdf"></label>
    </div>
  </section>

  <nav class="tabs">
    <button class="tab active" data-page="publication">2 · Thông tin công bố</button>
    <button class="tab" data-page="report">3 · Thông tin báo cáo</button>
    <button class="tab" data-page="output">4 · Nơi lưu kết quả</button>
  </nav>
  <section class="panel">
    <div id="publication" class="page active">
      <h2 class="section-title">Dữ liệu nhận dạng từ PDF<span>Anh có thể chỉnh lại bất kỳ ô nào trước khi tạo Word.</span></h2>
      <div class="grid">
        <div class="field"><label>Số đơn (21)</label><input id="application_no" type="text"></div>
        <div class="field"><label>Số công bố (11)</label><input id="publication_no" type="text"></div>
        <div class="field design-only"><label>Số phương án (28)</label><input id="design_count" type="text"></div>
        <div class="field design-only"><label>Phân loại Locarno (51)</label><input id="locarno_class" type="text"></div>
        <div class="field"><label>Ngày nộp đơn (22)</label><input id="filing_date" type="text" placeholder="24 February 2026"></div>
        <div class="field"><label>Ngày công bố (43)</label><input id="publication_date" type="text"></div>
        <div class="field"><label>Tên tiếng Việt (54)</label><input id="title_vn" type="text"></div>
        <div class="field"><label>Tên tiếng Anh <span class="manual">cần kiểm tra</span></label><input id="title_en" class="need-check" type="text"></div>
        <div class="field full design-only"><label>Quyền ưu tiên (30)</label><textarea id="priority"></textarea></div>
        <div class="field full design-only"><label>Tên chủ đơn (73 / 71)</label><input id="applicant_name" type="text"></div>
        <div class="field full design-only"><label>Địa chỉ chủ đơn</label><textarea id="applicant_address"></textarea></div>
        <div class="field full"><label id="authorsLabel">Tác giả (72) · mỗi người một dòng</label><textarea id="authors" style="min-height:96px"></textarea></div>
        <div class="field full"><label>Đại diện (74)</label><input id="representative" type="text"></div>
        <div class="field full triple">
          <div><label>Số Công báo</label><input id="gazette_no" type="text"></div>
          <div><label>Phần</label><input id="gazette_part" type="text"></div>
          <div><label>Quyển</label><input id="gazette_volume" type="text"></div>
        </div>
      </div>

      <section class="publication-design-images design-only" style="margin-top:24px">
        <h2 class="section-title">Ảnh kiểu dáng được công bố</h2>
        <div class="field full">
          <div class="upload-inline">
            <label class="file-button" for="designImageFiles">Chọn 1 hoặc nhiều ảnh PNG/JPG<input id="designImageFiles" type="file" multiple accept=".png,.jpg,.jpeg,image/png,image/jpeg" disabled></label>
            <button id="clearDesignImages" class="ghost" type="button" disabled>Dùng hình trong PDF</button>
          </div>
          <p class="design-image-hint">Các ảnh được chèn theo thứ tự bên dưới vào mục hình (55) của bản công bố tiếng Anh. Có thể chọn thêm ảnh, đổi thứ tự hoặc bỏ từng ảnh. Tối đa 30 ảnh, 15 MB/ảnh, tổng 60 MB.</p>
          <div id="designImageStatus" class="file-name" role="status">Chưa chọn ảnh riêng. App dùng hình trong PDF.</div>
          <ol id="designImageList" class="design-image-list" aria-label="Danh sách ảnh kiểu dáng được công bố"></ol>
        </div>
      </section>

      <h2 class="section-title patent-only" style="margin-top:28px">Thông tin PCT và phân loại IPC<span>Các ô này được lấy từ mã (51), (85), (86), (87) và (30).</span></h2>
      <div class="grid patent-only">
        <div class="field full"><label>Phân loại IPC (51)</label><textarea id="ipc_class"></textarea></div>
        <div class="field"><label>Ngày vào pha quốc gia (85)</label><input id="national_phase_date" type="text"></div>
        <div class="field"><label>Ngày yêu cầu thẩm định nội dung</label><input id="substantive_examination_request_date" type="text"></div>
        <div class="field"><label>Số đơn PCT (86)</label><input id="pct_application_no" type="text"></div>
        <div class="field"><label>Ngày đơn PCT (86)</label><input id="pct_application_date" type="text"></div>
        <div class="field"><label>Số công bố quốc tế (87)</label><input id="international_publication_no" type="text"></div>
        <div class="field"><label>Ngày công bố quốc tế (87)</label><input id="international_publication_date" type="text"></div>
        <div class="field"><label>Số đơn ưu tiên (30)</label><input id="priority_number" type="text"></div>
        <div class="field"><label>Ngày ưu tiên (30)</label><input id="priority_date" type="text"></div>
        <div class="field"><label>Nước ưu tiên (30)</label><input id="priority_country" type="text"></div>
      </div>

      <h2 class="section-title patent-only" style="margin-top:28px">Chủ đơn<span>Hỗ trợ hai chủ đơn theo bố cục của bản Publication English.</span></h2>
      <div class="grid patent-only">
        <div class="field full"><label>Chủ đơn 1 (71)</label><input id="patent_applicant_1_name" type="text"></div>
        <div class="field"><label>Nước chủ đơn 1</label><input id="patent_applicant_1_country" type="text"></div>
        <div class="field"><label>Địa chỉ chủ đơn 1 - dòng 1</label><input id="patent_applicant_1_address_line1" type="text"></div>
        <div class="field full"><label>Địa chỉ chủ đơn 1 - dòng 2</label><input id="patent_applicant_1_address_line2" type="text"></div>
        <div class="field full"><label>Chủ đơn 2 (nếu có)</label><input id="patent_applicant_2_name" type="text"></div>
        <div class="field"><label>Nước chủ đơn 2</label><input id="patent_applicant_2_country" type="text"></div>
        <div class="field"><label>Địa chỉ chủ đơn 2 - dòng 1</label><input id="patent_applicant_2_address_line1" type="text"></div>
        <div class="field full"><label>Địa chỉ chủ đơn 2 - dòng 2</label><input id="patent_applicant_2_address_line2" type="text"></div>
      </div>

      <h2 class="section-title patent-only" style="margin-top:28px">Tóm tắt và hình minh họa<span>Phần tiếng Anh cần được kiểm tra trước khi xuất Word.</span></h2>
      <div class="grid patent-only">
        <div class="field full"><label>Tóm tắt tiếng Việt (57)</label><textarea id="abstract_vn" style="min-height:132px"></textarea></div>
        <div class="field full"><label>Tóm tắt tiếng Anh (57) <span class="manual">cần kiểm tra</span></label><textarea id="abstract_en" class="need-check" style="min-height:150px"></textarea></div>
        <div class="field"><label>Chú thích hình</label><input id="figure_caption" type="text"></div>
        <div class="field full"><label>Ảnh minh họa tiếng Anh <span class="manual">không bắt buộc</span></label>
          <div class="upload-inline">
            <label class="file-button">Chọn PNG/JPG…<input id="patentFigureFile" type="file" accept=".png,.jpg,.jpeg,image/png,image/jpeg"></label>
            <button id="clearPatentFigure" class="ghost" type="button">Dùng hình trong PDF</button>
            <span id="patentFigureName" class="file-name">Chưa chọn ảnh riêng</span>
          </div>
        </div>
      </div>
    </div>

    <div id="report" class="page">
      <h2 class="section-title">Thông tin người nhận thư<span>Các nội dung dưới đây sẽ thay trực tiếp khối người nhận ở đầu file báo cáo.</span></h2>
      <div class="grid">
        <div class="field full"><label>Chọn khách hàng <span class="manual">chọn nhanh</span></label>
          <select id="recipient_preset" class="need-check">
            <option value="fujimoto">FUJIMOTO &amp; PARTNERS</option>
            <option value="global_ip">Global IP Southeast Asia Pte Ltd.</option>
            <option value="pintas">PINTAS IP GROUP SDN. BHD.</option>
            <option value="simat">SIMAT IP FIRM</option>
            <option value="panasonic">PANASONIC APPLIANCES VIETNAM CO., LTD.</option>
            <option value="be_ip">BE-IP CONSULTANCY LTD.</option>
            <option value="custom">Tự nhập / khách hàng khác</option>
          </select>
        </div>
        <div class="field full"><label>Tên đơn vị/người nhận <span class="manual">có thể sửa</span></label><input id="recipient_name" type="text"></div>
        <div class="field full"><label>Địa chỉ - dòng 1</label><input id="recipient_address_line1" type="text"></div>
        <div class="field full"><label>Địa chỉ - dòng 2</label><input id="recipient_address_line2" type="text"></div>
        <div class="field full"><label>Địa chỉ - dòng 3</label><input id="recipient_address_line3" type="text"></div>
        <div class="field"><label>Nhãn liên hệ 1</label><input id="recipient_contact_label1" type="text"></div>
        <div class="field"><label>Nội dung liên hệ 1</label><input id="recipient_contact_value1" type="text"></div>
        <div class="field"><label>Nhãn liên hệ 2</label><input id="recipient_contact_label2" type="text"></div>
        <div class="field"><label>Nội dung liên hệ 2</label><input id="recipient_contact_value2" type="text"></div>
      </div>
      <h2 class="section-title" style="margin-top:28px">Các ô bổ sung cho báo cáo<span>Những thông tin này không có trong PDF Công báo.</span></h2>
      <div class="grid">
        <div class="field"><label>Y/R <span class="manual">nhập tay</span></label><input id="yr_ref" class="need-check" type="text" placeholder="FD-7010-VN"></div>
        <div class="field"><label>O/R <span class="manual">nhập tay</span></label><input id="or_ref" class="need-check" type="text" placeholder="3855/JP008/VN"></div>
        <div class="field"><label>Ngày chấp nhận đơn hợp lệ <span class="manual">nhập tay</span></label><input id="acceptance_date" class="need-check" type="text" placeholder="01 June 2026"></div>
        <div class="field"><label>Ngày lập báo cáo</label><input id="report_date" class="need-check" type="text"></div>
        <div class="field full"><label>Người/đơn vị chuẩn bị bản dịch</label><input id="prepared_by" type="text" value="HAVIP Co., Ltd"></div>
      </div>
      <div class="note">Logo, chữ ký, nội dung thư và định dạng HAVIP vẫn được giữ nguyên từ file mẫu.</div>
    </div>

    <div id="output" class="page">
      <h2 class="section-title">Nơi lưu 02 file Word<span>Mặc định app lưu trong Documents. Có thể dán đường dẫn khác vào ô bên dưới.</span></h2>
      <div class="field">
        <label>Thư mục kết quả</label>
        <div class="output-row"><input id="output_dir" type="text"><button id="openFolder" class="secondary">Mở thư mục</button></div>
      </div>
      <div class="preview"><small>02 FILE SẼ ĐƯỢC TẠO</small><pre id="preview">[Số đơn] EN_Publication_Extract.docx
[Số đơn] Report_Publication.docx</pre></div>
      <div id="warnings" class="warning"></div>
      <div id="results" class="results"><b>Đã tạo và kiểm tra xong 02 file Word.</b><div id="resultLinks" class="result-links"></div></div>
    </div>
  </section>

  <div class="actionbar">
    <div id="status" class="status">Sẵn sàng. Chọn PDF để bắt đầu.</div>
    <div class="actions"><button id="shutdown" class="ghost">Thoát app</button><button id="generate" class="primary">Tạo 02 file Word</button></div>
  </div>
</main>
<script>
const fieldIds=["publication_type","application_no","publication_no","design_count","title_vn","title_en","locarno_class","filing_date","publication_date","priority","applicant_name","applicant_address","authors","representative","gazette_no","gazette_part","gazette_volume","national_phase_date","substantive_examination_request_date","pct_application_no","pct_application_date","priority_number","priority_date","priority_country","international_publication_no","international_publication_date","ipc_class","patent_applicant_1_name","patent_applicant_1_country","patent_applicant_1_address_line1","patent_applicant_1_address_line2","patent_applicant_2_name","patent_applicant_2_country","patent_applicant_2_address_line1","patent_applicant_2_address_line2","abstract_vn","abstract_en","figure_caption","acceptance_date","yr_ref","or_ref","recipient_name","recipient_address_line1","recipient_address_line2","recipient_address_line3","recipient_contact_label1","recipient_contact_value1","recipient_contact_label2","recipient_contact_value2","report_date","prepared_by"];
const recipientFieldIds=["recipient_name","recipient_address_line1","recipient_address_line2","recipient_address_line3","recipient_contact_label1","recipient_contact_value1","recipient_contact_label2","recipient_contact_value2"];
const recipientPresets={
  fujimoto:{
    recipient_name:"FUJIMOTO & PARTNERS",
    recipient_address_line1:"Sakaisuji-Inabata Bldg. 2F,",
    recipient_address_line2:"15-14, Minamisemba 1-chome,",
    recipient_address_line3:"Chuo-ku, Osaka 542-0081 JAPAN",
    recipient_contact_label1:"Telephone",
    recipient_contact_value1:"(+81) 6 6271 7908",
    recipient_contact_label2:"Facsimile",
    recipient_contact_value2:"(+81) 6 6271 7916/7910"
  },
  global_ip:{
    recipient_name:"Global IP Southeast Asia Pte Ltd.",
    recipient_address_line1:"Suite 2B-1, Level 21, Block 2B, Plaza Sentral, Jalan",
    recipient_address_line2:"Stesen Sentral 5, KL Sentral, 50470 Kuala Lumpur.",
    recipient_address_line3:"Telephone: +603-78765050",
    recipient_contact_label1:"Email",
    recipient_contact_value1:"postoffice@gip-asean.com",
    recipient_contact_label2:"Attn.",
    recipient_contact_value2:"Ms. Wong"
  },
  pintas:{
    recipient_name:"PINTAS IP GROUP SDN. BHD.",
    recipient_address_line1:"No.19, Jalan SS 1/36, 47300 Petaling Jaya,",
    recipient_address_line2:"Selangor, Malaysia",
    recipient_address_line3:"Email: patent23@pintas-ip.com",
    recipient_contact_label1:"Tel",
    recipient_contact_value1:"(603) 2148 5050",
    recipient_contact_label2:"Fax",
    recipient_contact_value2:"(603) 2143 3386"
  },
  simat:{
    recipient_name:"SIMAT IP FIRM",
    recipient_address_line1:"A: 918-03, 9/F, (Minsheng Banking Financial Building) Bldg.,",
    recipient_address_line2:"23, Harmony Times Square, Wangdun Road, Suzhou Industrial",
    recipient_address_line3:"Park, Jiangsu Province, China",
    recipient_contact_label1:"T",
    recipient_contact_value1:"(+86) 0512-89160501",
    recipient_contact_label2:"M",
    recipient_contact_value2:"(+86) 13771767491"
  },
  panasonic:{
    recipient_name:"PANASONIC APPLIANCES VIETNAM CO., LTD.",
    recipient_address_line1:"Lot B6, Thang Long Industrial Park, Thien Loc Commune,",
    recipient_address_line2:"Hanoi City, Vietnam.",
    recipient_address_line3:"",
    recipient_contact_label1:"Tel",
    recipient_contact_value1:"(+84) 221 625 1700",
    recipient_contact_label2:"Fax",
    recipient_contact_value2:"+603- 7876 2678"
  },
  be_ip:{
    recipient_name:"BE-IP CONSULTANCY LTD.",
    recipient_address_line1:"A: Room 2510, Building 5, Wanda Plaza, Jindong District,",
    recipient_address_line2:"Jinhua City, Zhejiang Province, China.",
    recipient_address_line3:"",
    recipient_contact_label1:"T",
    recipient_contact_value1:"+86 579 8267 1929",
    recipient_contact_label2:"M",
    recipient_contact_value2:"+86 173 6450 9342"
  }
};
let sourcePdf="",busy=false,patentFigureDataUrl="",publicationParseSerial=0,designImages=[],designImagesBusy=false,patentFigureBusy=false,patentFigureSerial=0;
const $=id=>document.getElementById(id);
function toast(message,error=false){const t=$("toast");t.textContent=message;t.className="toast show"+(error?" error":"");clearTimeout(t._timer);t._timer=setTimeout(()=>t.className="toast",4200)}
function setBusy(value,text){busy=value;$("status").textContent=text;$("status").className="status"+(value?" busy":"");updateDesignImageControls()}
function updateDesignImageControls(){
  const locked=busy||designImagesBusy||patentFigureBusy;
  $("generate").disabled=locked||!sourcePdf;$("pdfFile").disabled=locked;$("publication_type").disabled=locked;
  $("designImageFiles").disabled=locked||!sourcePdf;$("clearDesignImages").disabled=locked||!designImages.length;
  $("patentFigureFile").disabled=locked||!sourcePdf;
  $("clearPatentFigure").disabled=busy||designImagesBusy||(!patentFigureDataUrl&&!patentFigureBusy);
  $("designImageList").querySelectorAll('button').forEach(button=>{const i=Number(button.dataset.index),action=button.dataset.action;button.disabled=locked||(action==='up'&&i===0)||(action==='down'&&i===designImages.length-1)});
}
function renderDesignImages(){
  const list=$("designImageList");list.replaceChildren();
  designImages.forEach((entry,i)=>{
    const row=document.createElement('li'),picture=document.createElement('img'),name=document.createElement('span'),actions=document.createElement('div');
    picture.src=entry.url;picture.alt='Ảnh kiểu dáng '+(i+1);name.className='design-image-name';name.textContent=(i+1)+'. '+entry.name;actions.className='design-image-actions';
    for(const [action,label,title] of [['up','↑','Chuyển ảnh lên'],['down','↓','Chuyển ảnh xuống'],['remove','Bỏ ảnh','Bỏ ảnh']]){
      const button=document.createElement('button');button.type='button';button.className='ghost';button.textContent=label;button.title=title;button.setAttribute('aria-label',title+' '+(i+1));button.dataset.index=i;button.dataset.action=action;
      button.onclick=()=>{if(busy||designImagesBusy)return;if(action==='remove')designImages.splice(i,1);else{const to=i+(action==='up'?-1:1);if(to<0||to>=designImages.length)return;[designImages[i],designImages[to]]=[designImages[to],designImages[i]]}renderDesignImages()};actions.appendChild(button);
    }
    row.append(picture,name,actions);list.appendChild(row);
  });
  $("designImageStatus").textContent=designImages.length?'Đã chọn '+designImages.length+' ảnh. Thứ tự xuất giống danh sách bên dưới.':'Chưa chọn ảnh riêng. App dùng hình trong PDF.';
  updateDesignImageControls();
}
function resetDesignImages(){designImages=[];$("designImageFiles").value='';renderDesignImages()}
function resetPatentFigure(){patentFigureSerial++;patentFigureBusy=false;patentFigureDataUrl="";$("patentFigureFile").value="";$("patentFigureName").textContent="Chưa chọn ảnh riêng";}
function showPage(id){document.querySelectorAll(".page").forEach(x=>x.classList.toggle("active",x.id===id));document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("active",x.dataset.page===id))}
document.querySelectorAll(".tab").forEach(tab=>tab.onclick=()=>showPage(tab.dataset.page));
async function api(path,body){
  const res=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});
  let data={};try{data=await res.json()}catch(_){}
  if(!res.ok){const e=new Error(data.error||("Lỗi "+res.status));e.status=res.status;e.data=data;throw e}return data
}
function fill(data){
  fieldIds.forEach(id=>{if(data[id]!==undefined)$(id).value=Array.isArray(data[id])?data[id].join("\n"):data[id]||""});
  $("title_vn").dataset.ocrTitleReview = data.title_ocr_review ? "true" : "";
  resetPatentFigure();
  resetDesignImages();
  const matched=Object.keys(recipientPresets).find(key=>recipientFieldIds.every(id=>$(id).value===(recipientPresets[key][id]||"")));
  $("recipient_preset").value=matched||"custom";
  sourcePdf=data.source_pdf||"";$("warnings").textContent=(data.warnings||[]).map(x=>"• "+x).join("\n");
  updatePublicationMode();
}
function applyRecipientPreset(key){
  const preset=recipientPresets[key];if(!preset)return;
  recipientFieldIds.forEach(id=>$(id).value=preset[id]||"");
}
recipientFieldIds.forEach(id=>$(id).addEventListener("input",()=>{$("recipient_preset").value="custom"}));
$("recipient_preset").addEventListener("change",event=>applyRecipientPreset(event.target.value));
function collect(){
  const data={source_pdf:sourcePdf};fieldIds.forEach(id=>data[id]=$(id).value.trim());
  data.authors=data.authors.split("\n").map(x=>x.trim()).filter(Boolean);
  if(isPatentPublication(data.publication_type))data.figure_image_data_url=patentFigureDataUrl;
  else data.design_image_data_urls=designImages.map(image=>image.url);
  return data
}
function isPatentPublication(kind){return kind==="patent"||kind==="utility_solution"}
function updatePublicationMode(){
  const isPatent=isPatentPublication($("publication_type").value);
  document.body.classList.toggle("patent-mode",isPatent);
  $("authorsLabel").textContent="Tác giả (72) · mỗi người một dòng";
  updatePreview();
}
function updatePreview(){
  const app=$("application_no").value.trim()||"[Số đơn]";
  $("preview").textContent=isPatentPublication($("publication_type").value)
    ?app+" [EN] Publication extract.docx\n"+app+" Report on Publication.docx"
    :app+" EN_Publication_Extract.docx\n"+app+" Report_Publication.docx"
}
$("application_no").addEventListener("input",updatePreview);
$("publication_type").addEventListener("change",updatePublicationMode);
$("clearDesignImages").addEventListener("click",()=>{if(busy||designImagesBusy)return;resetDesignImages();toast("App sẽ dùng hình trong PDF.")});
$("designImageFiles").addEventListener("change",async event=>{
  const files=Array.from(event.target.files||[]);event.target.value='';if(!files.length||busy||designImagesBusy||!sourcePdf)return;
  if(designImages.length+files.length>30){toast("Anh chọn tối đa 30 ảnh mỗi lần xuất.",true);return}
  if(files.some(file=>! /\.(png|jpe?g)$/i.test(file.name)||file.size>15*1024*1024||!file.size)){toast("Anh chọn ảnh PNG/JPG không trống, tối đa 15 MB/ảnh.",true);return}
  if(designImages.reduce((sum,image)=>sum+image.size,0)+files.reduce((sum,file)=>sum+file.size,0)>60*1024*1024){toast("Tổng dung lượng ảnh không quá 60 MB.",true);return}
  const serial=publicationParseSerial;designImagesBusy=true;updateDesignImageControls();$("designImageStatus").textContent='Đang đọc ảnh kiểu dáng…';
  try{
    const additions=[];
    for(const file of files){
      const raw=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Không đọc được ảnh '+file.name));reader.readAsDataURL(file)});
      const mime=/\.png$/i.test(file.name)?'image/png':'image/jpeg',url=raw.replace(/^data:[^;]*;/,'data:'+mime+';');
      await new Promise((resolve,reject)=>{const image=new Image();image.onload=()=>image.naturalWidth*image.naturalHeight<=50000000?resolve():reject(new Error('Ảnh '+file.name+' quá lớn. Anh giảm kích thước ảnh rồi chọn lại.'));image.onerror=()=>reject(new Error('Ảnh '+file.name+' bị lỗi hoặc không đúng định dạng PNG/JPG.'));image.src=url});
      additions.push({name:file.name,size:file.size,url});
    }
    if(serial===publicationParseSerial){designImages.push(...additions);toast('Đã thêm '+additions.length+' ảnh kiểu dáng.')}
  }catch(error){toast(error.message,true)}
  finally{designImagesBusy=false;renderDesignImages()}
});
$("patentFigureFile").addEventListener("change",async event=>{
  const file=event.target.files[0];event.target.value="";if(!file||busy||designImagesBusy||patentFigureBusy||!sourcePdf)return;
  if(file.size>15*1024*1024){toast("Ảnh lớn hơn 15 MB.",true);event.target.value="";return}
  const serial=++patentFigureSerial,generation=publicationParseSerial,source=sourcePdf,previousName=$("patentFigureName").textContent;
  patentFigureBusy=true;updateDesignImageControls();$("patentFigureName").textContent="Đang đọc ảnh minh họa…";
  try{
    const result=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(new Error("Không đọc được ảnh "+file.name));r.readAsDataURL(file)});
    if(serial!==patentFigureSerial||generation!==publicationParseSerial||source!==sourcePdf)return;
    patentFigureDataUrl=result;$("patentFigureName").textContent=file.name;toast("Đã chọn ảnh minh họa tiếng Anh.")
  }catch(error){if(serial===patentFigureSerial&&generation===publicationParseSerial&&source===sourcePdf){$("patentFigureName").textContent=previousName;toast(error.message,true)}}
  finally{if(serial===patentFigureSerial&&generation===publicationParseSerial&&source===sourcePdf){patentFigureBusy=false;updateDesignImageControls()}}
});
$("clearPatentFigure").addEventListener("click",()=>{
  if(busy||designImagesBusy)return;resetPatentFigure();updateDesignImageControls();toast("App sẽ dùng hình trong PDF.")
});
$("pdfFile").addEventListener("change",async event=>{
  const file=event.target.files[0];if(!file)return;const serial=++publicationParseSerial;sourcePdf="";resetPatentFigure();resetDesignImages();$("generate").disabled=true;$("results").classList.remove("show");$("fileName").textContent=file.name;
  if(file.size>100*1024*1024){setBusy(false,"PDF lớn hơn 100 MB.");toast("PDF lớn hơn 100 MB.",true);return}
  setBusy(true,"Đang đọc dữ liệu INID và nhận dạng loại hồ sơ…");
  try{
    const dataUrl=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)});
    const result=await api("/api/parse",{filename:file.name,data_url:dataUrl});if(serial!==publicationParseSerial)return;fill(result.data);showPage("publication");setBusy(false,"Đã đọc PDF: "+(result.data.application_no||file.name));toast("Đã nhận dạng dữ liệu từ PDF.")
  }catch(e){if(serial===publicationParseSerial){setBusy(false,"Không đọc được PDF.");toast(e.message,true)}}
});
async function generate(overwrite=false){
  if(busy||designImagesBusy||patentFigureBusy)return;if(!sourcePdf){toast("Anh chọn PDF trước nhé.",true);return}
  const data=collect();if(!data.title_en){showPage("publication");$("title_en").focus();toast("Cần nhập tên tiếng Anh.",true);return}
  if(isPatentPublication(data.publication_type)&&!data.abstract_en){showPage("publication");$("abstract_en").focus();toast("Cần nhập tóm tắt tiếng Anh.",true);return}
  const missing=[["Y/R",data.yr_ref],["O/R",data.or_ref],["ngày chấp nhận đơn hợp lệ",data.acceptance_date]].filter(x=>!x[1]).map(x=>x[0]);
  if(missing.length&&!confirm("Các ô sau đang để trống:\\n\\n- "+missing.join("\\n- ")+"\\n\\nVẫn tạo file Word?")){showPage("report");return}
  setBusy(true,"Đang tạo 02 file Word và kiểm tra cấu trúc…");$("results").classList.remove("show");
  try{
    const result=await api("/api/generate",{data,output_dir:$("output_dir").value.trim(),overwrite});
    const links=$("resultLinks");links.innerHTML="";
    result.files.forEach(f=>{const a=document.createElement("a");a.className="file-button";a.textContent="Tải "+f.name;a.href=f.download;links.appendChild(a)});
    $("results").classList.add("show");showPage("output");setBusy(false,"Hoàn tất: đã tạo và kiểm tra 02 file Word.");toast("Đã tạo xong 02 file Word.")
  }catch(e){
    if(e.status===409&&confirm("File đã tồn tại:\\n\\n"+(e.data.existing||[]).join("\\n")+"\\n\\nThay thế các file này?")){setBusy(false,"Đang chờ xác nhận…");return generate(true)}
    setBusy(false,"Có lỗi; dữ liệu đang nhập vẫn được giữ nguyên.");toast(e.message,true)
  }
}
$("generate").onclick=()=>generate(false);
$("openFolder").onclick=async()=>{try{await api("/api/open-folder",{output_dir:$("output_dir").value.trim()});toast("Đã mở thư mục kết quả.")}catch(e){toast(e.message,true)}};
$("shutdown").onclick=async()=>{if(!confirm("Thoát SoftIP?"))return;try{await api("/api/shutdown",{});document.body.innerHTML='<main style="max-width:720px;margin:80px auto;font-family:Segoe UI;text-align:center"><h2>Đã tắt SoftIP</h2><p>Có thể đóng thẻ trình duyệt này.</p></main>'}catch(_){}};
window.addEventListener("keydown",e=>{if(e.ctrlKey&&e.key==="Enter")generate(false)});
(async()=>{updatePublicationMode();renderDesignImages();try{const res=await fetch("/api/config");const cfg=await res.json();$("output_dir").value=cfg.output_dir;$("prepared_by").value=cfg.prepared_by||"HAVIP Co., Ltd"}catch(e){toast("Không đọc được cấu hình app.",true)}})();
</script>
</body>
</html>"""


class AppState:
    def __init__(self):
        self.session_dir = Path(tempfile.mkdtemp(prefix="havip_publication_"))
        self.generated: dict[str, Path] = {}
        self.config = load_config()
        self.output_dir = Path(self.config.get("output_dir") or default_output_dir())
        self.prepared_by = self.config.get("prepared_by") or "HAVIP Co., Ltd"

    def cleanup(self):
        shutil.rmtree(self.session_dir, ignore_errors=True)


def error_log_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
    return base / "HAVIP" / "PublicationAssistant" / "error.log"


class SafeThreadingHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        try:
            path = error_log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            error_type = sys.exc_info()[0]
            with path.open("a", encoding="utf-8") as stream:
                stream.write(f"{uuid.uuid4().hex[:8]} HTTP handler: {error_type.__name__ if error_type else 'UnknownError'}\n")
        except Exception:
            # The app must never lose its local HTTP response merely because
            # a hidden/windowed process has no stderr or cannot write a log.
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
        except ValueError:
            raise PublicationError("Yêu cầu không hợp lệ.")
        if length > MAX_UPLOAD * 2:
            raise PublicationError("Dữ liệu gửi lên app quá lớn.")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise PublicationError("Dữ liệu gửi lên app không hợp lệ.") from exc

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self._send(HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/config":
            self._json(
                {
                    "output_dir": str(self.state.output_dir),
                    "prepared_by": self.state.prepared_by,
                }
            )
            return
        if parsed.path == "/api/download":
            name = urllib.parse.parse_qs(parsed.query).get("name", [""])[0]
            path = self.state.generated.get(name)
            if not path or not path.exists():
                self._json({"error": "File không còn tồn tại."}, HTTPStatus.NOT_FOUND)
                return
            payload = path.read_bytes()
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            disposition = f"attachment; filename*=UTF-8''{urllib.parse.quote(path.name)}"
            self._send(payload, content_type, extra_headers={"Content-Disposition": disposition})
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
        except PublicationError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._json({"error": f"Lỗi không mong muốn: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)



    def _handle_parse(self, body: dict):
        filename = Path(str(body.get("filename") or "publication.pdf")).name
        if not filename.lower().endswith(".pdf"):
            raise PublicationError("Vui lòng chọn đúng file PDF.")
        data_url = str(body.get("data_url") or "")
        if "," not in data_url:
            raise PublicationError("Không nhận được nội dung PDF.")
        try:
            payload = base64.b64decode(data_url.split(",", 1)[1], validate=True)
        except Exception as exc:
            raise PublicationError("Nội dung PDF không hợp lệ.") from exc
        if len(payload) > MAX_UPLOAD:
            raise PublicationError("PDF lớn hơn giới hạn 100 MB.")
        if not payload.startswith(b"%PDF"):
            raise PublicationError("File được chọn không phải PDF hợp lệ.")
        upload_dir = self.state.session_dir / uuid.uuid4().hex
        upload_dir.mkdir()
        pdf_path = upload_dir / filename
        pdf_path.write_bytes(payload)
        data = parse_publication_pdf(pdf_path)
        data.source_pdf = str(pdf_path)
        self._json({"data": asdict(data)})

    def _handle_generate(self, body: dict):
        data = data_from_mapping(body.get("data") or {})
        output_dir = Path(str(body.get("output_dir") or self.state.output_dir)).expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        case = CASE_SAFE.sub("_", data.application_no.strip()) or "Publication"
        expected = (
            [
                output_dir / f"{case} [EN] Publication extract.docx",
                output_dir / f"{case} Report on Publication.docx",
            ]
            if data.publication_type in {"patent", "utility_solution"}
            else [
                output_dir / f"{case} EN_Publication_Extract.docx",
                output_dir / f"{case} Report_Publication.docx",
            ]
        )
        existing = [path.name for path in expected if path.exists()]
        if existing and not body.get("overwrite"):
            self._json({"error": "File đã tồn tại.", "existing": existing}, HTTPStatus.CONFLICT)
            return
        outputs = generate_documents(data, output_dir)
        verify_docx_basic(outputs)
        self.state.generated.update({path.name: path for path in outputs})
        self.state.output_dir = output_dir
        self.state.prepared_by = data.prepared_by
        save_config({"output_dir": str(output_dir), "prepared_by": data.prepared_by})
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
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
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
    """Exercise the exact failure mode of a PyInstaller --windowed launch."""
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
            result["has_title"] = b"SoftIP - Publication" in html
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
        raise PublicationError(f"Hidden server self-test failed: {failure}")


def run_self_test(pdf_path: str, output_dir: str, template_dir: str | None):
    data = parse_publication_pdf(pdf_path)
    data.yr_ref = "FD-7010-VN"
    data.or_ref = "3855/JP008/VN"
    data.acceptance_date = "01 June 2026"
    data.report_date = "23 July 2026"
    if not data.title_en:
        data.title_en = "WRITING INSTRUMENT"
    outputs = generate_documents(data, output_dir, template_dir=template_dir)
    checks = verify_docx_basic(outputs)
    print(
        json.dumps(
            {"outputs": [str(path) for path in outputs], "checks": checks},
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", metavar="PDF")
    parser.add_argument("--output-dir")
    parser.add_argument("--template-dir")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--hidden-server-self-test-result")
    args = parser.parse_args()
    if args.self_test:
        if not args.output_dir:
            parser.error("--output-dir is required with --self-test")
        run_self_test(args.self_test, args.output_dir, args.template_dir)
        return
    if args.hidden_server_self_test_result:
        run_hidden_server_self_test(args.hidden_server_self_test_result)
        return
    run_server(port=args.port, no_browser=args.no_browser, quiet=args.quiet)


if __name__ == "__main__":
    main()
