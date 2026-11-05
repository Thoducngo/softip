from __future__ import annotations
from output_paths import check_output_paths, new_export_folder
from app_version import APP_VERSION

import argparse
import cgi
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
import traceback
import urllib.parse
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def configure_runtime_temp() -> Path:
    """Use an app-owned upload folder without changing other modules' temp paths."""
    local_app_data = Path(
        os.environ.get("LOCALAPPDATA")
        or (Path.home() / "AppData" / "Local")
    )
    runtime_temp = local_app_data / "HAVIP" / "GrantingAssistant" / "Temp"
    runtime_temp.mkdir(parents=True, exist_ok=True)
    return runtime_temp


RUNTIME_TEMP = configure_runtime_temp()

from granting_core import (
    GrantingError,
    DesignGrantDetected,
    InvitationDetected,
    data_as_dict,
    data_from_mapping,
    generate_documents,
    parse_grant_pdf,
    verify_docx_basic,
)


APP_TITLE = "SoftIP - Granting"
MAX_UPLOAD = 100 * 1024 * 1024
SAFE_NAME = re.compile(r'[^A-Za-z0-9._\- ]+')
UPLOADS: dict[str, Path] = {}
DOWNLOADS: dict[str, Path] = {}
ANNEX_FILES: dict[str, dict] = {}


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "HAVIP Granting Assistant" / "Outputs"


HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SoftIP - Granting</title>
<style>
:root{--navy:#101c55;--blue:#1f4e8c;--gold:#f5b942;--paper:#f5f7fb;--text:#182033;--muted:#667085;--line:#d9e0ea;--ok:#18794e;--warn:#fff4d6}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--text);font-family:"Segoe UI",Arial,sans-serif}
header{background:linear-gradient(120deg,#0d1749,#172b72);color:white;padding:24px max(24px,calc((100vw - 1160px)/2));display:flex;align-items:center;justify-content:space-between;gap:22px;box-shadow:0 3px 14px #0d174930}
.brand small{display:block;color:#cad6ff;font-weight:700;letter-spacing:.14em;margin-bottom:6px}.brand h1{font-size:27px;line-height:1.1;margin:0}.brand p{color:#dce5ff;margin:7px 0 0}.privacy{font-size:13px;color:#e9eeff;border:1px solid #ffffff35;border-radius:999px;padding:8px 12px;white-space:nowrap}
main{max-width:1160px;margin:20px auto 50px;padding:0 20px}.source,.panel,.actionbar{background:white;border:1px solid #e1e6ee;border-radius:14px;box-shadow:0 6px 24px #26344f0b}
.source{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:14px;padding:17px 18px}.step{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;background:var(--gold);color:var(--navy);font-weight:800}.source b{display:block;color:var(--navy);margin-bottom:4px}.source span,.file-name{font-size:13px;color:var(--muted)}.file-name{margin-top:5px;word-break:break-all}
button,.file-button{border:0;border-radius:9px;padding:10px 16px;font:600 14px "Segoe UI",Arial;cursor:pointer;transition:.15s}button:hover,.file-button:hover{transform:translateY(-1px)}button:disabled{opacity:.55;cursor:wait;transform:none}.primary{background:var(--blue);color:white}.secondary,.file-button{background:#edf2f8;color:var(--blue)}.ghost{background:transparent;color:var(--muted);border:1px solid var(--line)}input[type=file]{display:none}
.tabs{display:flex;gap:5px;margin:16px 0 0;padding-left:8px}.tab{background:#e9edf4;color:#5c6575;border-radius:9px 9px 0 0;padding:10px 18px}.tab.active{background:white;color:var(--navy);box-shadow:0 -3px 10px #2331510c}.panel{border-radius:0 14px 14px 14px;padding:22px;min-height:450px}.page{display:none}.page.active{display:block}.section-title{margin:3px 0 13px;color:var(--navy);font-size:17px}.section-title span{display:block;color:var(--muted);font-size:13px;font-weight:400;margin-top:4px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 18px}.field{min-width:0}.field.full{grid-column:1/-1}.triple{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}label{display:block;font-size:13px;font-weight:650;margin-bottom:6px}.manual{display:inline-block;font-size:10px;background:#ffe39b;color:#785200;border-radius:999px;padding:2px 7px;text-transform:uppercase;letter-spacing:.04em;margin-left:5px}
input[type=text],textarea,select{width:100%;border:1px solid var(--line);border-radius:8px;padding:10px 11px;font:14px "Segoe UI",Arial;color:var(--text);background:white;outline:none}input:focus,textarea:focus,select:focus{border-color:#7397c4;box-shadow:0 0 0 3px #1f4e8c14}.need-check{background:var(--warn)!important}textarea{resize:vertical;min-height:76px;line-height:1.45}.note{background:#edf5ff;color:#28527f;border-radius:10px;padding:12px 14px;font-size:13px;line-height:1.5;margin:16px 0}.warning{color:#906200;font-size:13px;white-space:pre-line;margin-top:10px}
.actionbar{position:sticky;bottom:10px;margin-top:16px;padding:13px 16px;display:flex;align-items:center;justify-content:space-between;gap:14px;z-index:3}.status{font-size:13px;color:var(--muted)}.status.busy:before{content:"";display:inline-block;width:13px;height:13px;border:2px solid #b9c4d3;border-top-color:var(--blue);border-radius:50%;margin-right:8px;vertical-align:-2px;animation:spin .7s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}.actions{display:flex;gap:8px}.results{display:none;margin-top:18px;border:1px solid #b7dec9;background:#effaf4;border-radius:11px;padding:15px}.results.show{display:block}.results b{color:var(--ok)}.result-links{display:flex;flex-wrap:wrap;gap:8px;margin-top:11px}.toast{position:fixed;right:22px;top:20px;max-width:420px;background:#17213b;color:white;border-radius:10px;padding:13px 16px;box-shadow:0 12px 32px #10182842;opacity:0;transform:translateY(-10px);pointer-events:none;transition:.2s;z-index:10}.toast.show{opacity:1;transform:none}.toast.error{background:#8f2634}
@media(max-width:760px){header{align-items:flex-start;flex-direction:column}.privacy{white-space:normal}.source{grid-template-columns:auto 1fr}.source .file-button{grid-column:1/-1;text-align:center}.grid{grid-template-columns:1fr}.field.full{grid-column:auto}.triple{grid-template-columns:1fr}.tabs{overflow:auto}.tab{white-space:nowrap}.panel{border-radius:0 0 14px 14px}.actionbar{align-items:stretch;flex-direction:column}.actions button{flex:1}}
</style>
</head>
<body>
<div id="toast" class="toast"></div>
<header><div class="brand"><small>SoftIP · GRANTING</small><h1>Tạo hồ sơ cấp Bằng độc quyền sáng chế / Giải pháp hữu ích</h1><p>PDF cấp bằng Việt Nam → Report on grant + Patent Registration English</p></div><div class="privacy">🔒 OCR và xử lý tài liệu ngay trên máy</div></header>
<main>
  <section class="source"><div class="step">1</div><div><b>Chọn PDF cấp Bằng độc quyền sáng chế hoặc Giải pháp hữu ích</b><span>App OCR trang 1–2 và tự nhận dạng loại văn bằng; nội dung PDF không được tải lên Internet.</span><div id="fileName" class="file-name">Chưa chọn file</div></div><label class="file-button">Chọn PDF…<input id="pdfFile" type="file" accept=".pdf,application/pdf"></label></section>
  <nav class="tabs"><button class="tab active" data-page="patent">2 · Dữ liệu bằng</button><button class="tab" data-page="report">3 · Thông tin báo cáo</button><button class="tab" data-page="output">4 · Nơi lưu</button></nav>
  <section class="panel">
    <div id="patent" class="page active">
      <h2 class="section-title">Thông tin nhận dạng từ trang 1–2<span>Anh có thể sửa bất kỳ ô nào trước khi xuất Word.</span></h2>
      <div class="grid">
        <div class="field full"><label>Loại văn bằng</label><select id="grant_type"><option value="invention">Bằng độc quyền sáng chế</option><option value="utility_solution">Bằng độc quyền giải pháp hữu ích</option></select></div>
        <div class="field"><label>Số bằng (11)</label><input id="patent_no" type="text"></div><div class="field"><label>Số đơn (21)</label><input id="application_no" type="text"></div>
        <div class="field"><label>Số quyết định</label><input id="decision_no" type="text"></div><div class="field"><label>Ngày cấp</label><input id="grant_date_numeric" type="text" placeholder="03/06/2026"></div>
        <div class="field"><label>Ngày nộp đơn</label><input id="filing_date_numeric" type="text"></div><div class="field"><label>Ngày cấp bằng bằng chữ</label><input id="grant_date_long" type="text"></div>
        <div class="field"><label>Tên sáng chế / giải pháp hữu ích tiếng Việt</label><input id="title_vn" type="text"></div><div class="field"><label>Tên tiếng Anh <span class="manual">cần kiểm tra</span></label><input id="title_en" class="need-check" type="text"></div>
        <div class="field full"><label>Chủ bằng</label><input id="owner_name" type="text"></div><div class="field full"><label>Địa chỉ chủ bằng</label><textarea id="owner_address"></textarea></div>
        <div class="field"><label>Số đơn gốc của đơn tách (62)</label><input id="divisional_application_no" type="text"></div><div class="field"><label>Số đơn gốc của đơn chuyển đổi (67)</label><input id="converted_application_no" type="text"></div>
        <div class="field"><label>Ngày vào pha quốc gia (85)</label><input id="national_phase_date" type="text"></div><div class="field"><label>Số đơn PCT (86)</label><input id="pct_application_no" type="text"></div>
        <div class="field"><label>Ngày nộp đơn PCT</label><input id="pct_filing_date" type="text"></div><div class="field"><label>Số công bố PCT (87)</label><input id="pct_publication_no" type="text"></div>
        <div class="field"><label>Ngày công bố PCT</label><input id="pct_publication_date" type="text"></div>
        <div class="field"><label>Số đơn ưu tiên</label><input id="priority_no" type="text"></div><div class="field"><label>Ngày / nước ưu tiên</label><div class="triple" style="grid-template-columns:2fr 1fr"><input id="priority_date_numeric" type="text"><input id="priority_country" type="text"></div></div>
        <div class="field"><label>Ngày công bố đơn / Công báo A</label><div class="triple" style="grid-template-columns:2fr 1fr"><input id="application_publication_date" type="text"><input id="gazette_a" type="text"></div></div><div class="field"><label>Ngày công bố bằng / Công báo B</label><div class="triple" style="grid-template-columns:2fr 1fr"><input id="patent_publication_date" type="text"><input id="gazette_b" type="text"></div></div>
        <div class="field full"><label>Tác giả (mỗi người một dòng)</label><textarea id="inventors" style="min-height:110px"></textarea></div>
        <div class="field full"><label>Địa chỉ tác giả (mỗi dòng ứng với một tác giả, cùng thứ tự; để dòng trống nếu chưa rõ)</label><textarea id="inventor_addresses" style="min-height:110px"></textarea></div><div class="field full"><label>Đại diện</label><input id="representative" type="text"></div>
        <div class="field"><label>IPC / phiên bản</label><div class="triple" style="grid-template-columns:1fr 2fr"><input id="ipc_edition" type="text"><input id="ipc_class" type="text"></div></div><div class="field"><label>Số yêu cầu / độc lập / trang mô tả</label><div class="triple"><input id="claims_count" type="text"><input id="independent_claims" type="text"><input id="spec_pages" type="text"></div></div>
      </div>
      <section id="grantAnnex" class="grant-annex" style="margin-top:18px">
        <h2 class="section-title">Tóm tắt, hình công bố và bản mô tả</h2>
        <div class="note">Trang 3: tóm tắt và hình công bố. Bản mô tả đính kèm bắt đầu từ trang 4. Anh dùng nội dung tiếng Anh; app giữ nội dung tệp, không tự dịch phần đính kèm.</div>
        <div class="grid">
          <div class="field full"><label for="abstract_text">Nội dung tóm tắt tiếng Anh</label><textarea id="abstract_text" rows="6" placeholder="Nhập nội dung tóm tắt hoặc chọn tệp tóm tắt bên dưới"></textarea>
          <label class="file-button" for="abstractAttachment">Chọn tệp tóm tắt một trang</label><input id="abstractAttachment" type="file" accept=".doc,.docx,.pdf,.png,.jpg,.jpeg" disabled><small id="abstractAttachmentStatus">Word, PDF hoặc ảnh</small> <button id="clearAbstractAttachment" type="button" class="secondary">Bỏ tệp</button></div>
          <div class="field full"><label class="file-button" for="figureAttachment">Chọn hình vẽ công bố cho trang 3</label><input id="figureAttachment" type="file" accept=".png,.jpg,.jpeg,.pdf" disabled><small id="figureAttachmentStatus">Ảnh hoặc PDF một trang</small> <button id="clearFigureAttachment" type="button" class="secondary">Bỏ tệp</button>
          <label for="figure_caption">Chú thích hình</label><input id="figure_caption" type="text" placeholder="Ví dụ: FIG. 2"><label for="figure_max_cm">Chiều cao tối đa của hình (cm)</label><input id="figure_max_cm" type="number" min="1" max="20" step="0.5" value="9.5"></div>
          <div class="field full"><label class="file-button" for="specificationAttachment">Chọn bản mô tả từ trang 4</label><input id="specificationAttachment" type="file" accept=".doc,.docx,.pdf" disabled><small id="specificationAttachmentStatus">Word hoặc PDF; nội dung Word có thể chỉnh sửa sau khi ghép</small> <button id="clearSpecificationAttachment" type="button" class="secondary">Bỏ tệp</button></div>
        </div>
      </section>
      <div id="parseWarning" class="warning"></div>
    </div>
    <div id="report" class="page">
      <h2 class="section-title">Thông tin thư báo cáo<span>Danh sách người nhận thư đã lưu trong SoftIP.</span></h2>
      <div class="grid">
        <div class="field full"><label>Chọn người nhận từ HAVIP Assistant 3.1</label><select id="recipient_profile"><option value="global_ip">Global IP Southeast Asia Pte Ltd.</option><option value="ip_march">IP MARCH</option><option value="pintas">PINTAS Consulting Group Sdn. Bhd.</option><option value="fukami">Fukami Patent Office, P.C.</option><option value="taiwan">Taiwan Intellectual Property Agent Co., Ltd.</option><option value="fujimoto">Fujimoto &amp; Partners</option><option value="simat">SIMAT IP Firm</option><option value="panasonic">Panasonic Appliances Vietnam Co., Ltd.</option><option value="be_ip">BE-IP Consultancy Ltd.</option><option value="custom">Tự nhập / đã chỉnh sửa</option></select></div>
        <div class="field full"><label>Tên người nhận/công ty</label><input id="recipient_name" type="text"></div><div class="field full"><label>Địa chỉ dòng 1</label><input id="recipient_address_line1" type="text"></div><div class="field full"><label>Địa chỉ dòng 2</label><input id="recipient_address_line2" type="text"></div><div class="field full"><label>Địa chỉ dòng 3</label><input id="recipient_address_line3" type="text"></div>
        <div class="field"><label>Nhãn điện thoại</label><input id="recipient_telephone_label" type="text"></div><div class="field"><label>Điện thoại</label><input id="recipient_telephone" type="text"></div>
        <div class="field"><label>Nhãn fax/liên hệ 2</label><input id="recipient_facsimile_label" type="text"></div><div class="field"><label>Fax/liên hệ 2</label><input id="recipient_facsimile" type="text"></div>
        <div class="field"><label>Nhãn email</label><input id="recipient_email_label" type="text"></div><div class="field"><label>Email</label><input id="recipient_email" type="text"></div>
        <div class="field"><label>Nhãn website</label><input id="recipient_website_label" type="text"></div><div class="field"><label>Website</label><input id="recipient_website" type="text"></div><div class="field full"><label>Attention</label><input id="recipient_attention" type="text"></div>
        <div class="field"><label>Y/R</label><input id="yr_ref" type="text"></div><div class="field"><label>O/R</label><input id="or_ref" type="text"></div><div class="field"><label>Ngày báo cáo</label><input id="report_date" type="text"></div><div class="field"><label>Prepared by</label><input id="prepared_by" type="text"></div>
        <div class="field"><label>Người ký</label><input id="signatory_name" type="text"></div><div class="field"><label>Chức danh</label><input id="signatory_title" type="text"></div>
      </div>
    </div>
    <div id="output" class="page">
      <h2 class="section-title">Nơi lưu kết quả<span>App tạo đồng thời hai file Word có thể chỉnh sửa.</span></h2>
      <div class="field full"><label>Thư mục đầu ra</label><input id="output_dir" type="text" value="__DEFAULT_OUTPUT__"></div>
      <div class="note">Tên file dự kiến: <b>&lt;số bằng&gt; Report on grant.docx</b> và <b>&lt;số bằng&gt; [EN] Patent Registration.docx</b>.</div>
      <div id="results" class="results"><b>Đã tạo xong 02 file Word.</b><div id="resultLinks" class="result-links"></div></div>
    </div>
  </section>
  <div class="actionbar"><div id="status" class="status">Sẵn sàng.</div><div class="actions"><button id="reset" class="ghost">Đặt lại</button><button id="generate" class="primary" disabled>Tạo 02 file Word</button></div></div>
</main>
<script>
const fields = ['grant_type','patent_no','decision_no','grant_date_numeric','grant_date_long','application_no','filing_date_numeric','title_vn','title_en','owner_name','owner_address','priority_no','priority_date_numeric','priority_country','application_publication_date','gazette_a','patent_publication_date','gazette_b','inventors','representative','ipc_edition','ipc_class','claims_count','independent_claims','spec_pages','recipient_name','recipient_address_line1','recipient_address_line2','recipient_address_line3','recipient_telephone_label','recipient_telephone','recipient_facsimile_label','recipient_facsimile','recipient_email_label','recipient_email','recipient_website_label','recipient_website','recipient_attention','yr_ref','or_ref','report_date','prepared_by','signatory_name','signatory_title'];
let uploadId = '';
fields.push('inventor_addresses','abstract_text','figure_caption','figure_max_cm');
let attachmentIds={}; let annexBusy=false;
function updateAnnex(){const enabled=!!uploadId&&!annexBusy&&$('grant_type').value==='invention';$('grantAnnex').hidden=$('grant_type').value!=='invention';for(const role of ['abstract','figure','specification']){$(role+'Attachment').disabled=!enabled;$('clear'+role[0].toUpperCase()+role.slice(1)+'Attachment').disabled=annexBusy;} $('abstract_text').disabled=!!attachmentIds.abstract;}
function clearAnnex(){attachmentIds={};for(const role of ['abstract','figure','specification']){$(role+'Attachment').value='';$(role+'AttachmentStatus').textContent='Chưa đính kèm tệp';} updateAnnex();}
fields.push('divisional_application_no','converted_application_no','national_phase_date','pct_application_no','pct_filing_date','pct_publication_no','pct_publication_date');
const $ = id => document.getElementById(id);
const recipientFieldIds=['recipient_name','recipient_address_line1','recipient_address_line2','recipient_address_line3','recipient_telephone_label','recipient_telephone','recipient_facsimile_label','recipient_facsimile','recipient_email_label','recipient_email','recipient_website_label','recipient_website','recipient_attention'];
const recipientProfiles={
  global_ip:{recipient_name:'Global IP Southeast Asia Pte Ltd.',recipient_address_line1:'Suite 2B-1, Level 21, Block 2B, Plaza Sentral, Jalan',recipient_address_line2:'Stesen Sentral 5, KL Sentral, 50470 Kuala Lumpur.',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'+603-78765050',recipient_facsimile_label:'Fax',recipient_facsimile:'',recipient_email_label:'Email',recipient_email:'postoffice@gip-asean.com',recipient_website_label:'Website',recipient_website:'',recipient_attention:'Ms. Wong'},
  ip_march:{recipient_name:'IP MARCH',recipient_address_line1:'1506 Satellite Building, 63 Zhichun Road',recipient_address_line2:'Haidian District, Beijing, 100190, China',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'86-10-62966619',recipient_facsimile_label:'Fax',recipient_facsimile:'86-10-62983448',recipient_email_label:'Email',recipient_email:'mail@ipmarch.cn; clchai@ipmarch.cn',recipient_website_label:'Website',recipient_website:'www.ipmarch.cn',recipient_attention:''},
  pintas:{recipient_name:'PINTAS CONSULTING GROUP SDN. BHD.',recipient_address_line1:'No.19, Jalan SS 1/36, 47300 Petaling Jaya,',recipient_address_line2:'Selangor, Malaysia.',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'+603- 7876 5050',recipient_facsimile_label:'Fax',recipient_facsimile:'+603- 7876 2678',recipient_email_label:'Email',recipient_email:'patent23@pintas-ip.com',recipient_attention:''},
  fukami:{recipient_name:'FUKAMI PATENT OFFICE, P.C.',recipient_address_line1:'Nakanoshima Festival Tower West 26F.',recipient_address_line2:'3-2-4 Nakanoshima, Kita-ku, Osaka 530-0005 Japan',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'81-6-4707-2021',recipient_facsimile_label:'Fax',recipient_facsimile:'81-6-4707-1731',recipient_email_label:'Email',recipient_email:'',recipient_attention:''},
  taiwan:{recipient_name:'TAIWAN INTELLECTUAL PROPERTY AGENT CO., LTD',recipient_address_line1:'12F-3, No.343, Junghe Road, Yunghe,',recipient_address_line2:'Taipei 234, Taiwan',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'886-2-3233-9068',recipient_facsimile_label:'Fax',recipient_facsimile:'',recipient_email_label:'Email',recipient_email:'',recipient_attention:''},
  fujimoto:{recipient_name:'FUJIMOTO & PARTNERS',recipient_address_line1:'Sakaisuji-Inabata Bldg. 2F, 15-14, Minamisenba1-',recipient_address_line2:'chome, Chuo-ku, Osaka 542-0081, Japan.',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'+81 6 6271 7908',recipient_facsimile_label:'Fax',recipient_facsimile:'+81 6 6271 7910/7916',recipient_email_label:'Email',recipient_email:'j.harada@sun-group.co.jp',recipient_attention:'Mr. Junji Harada'},
  simat:{recipient_name:'SIMAT IP FIRM',recipient_address_line1:'A: 918-03, 9/F, (Minsheng Banking Financial Building) Bldg.,',recipient_address_line2:'23, Harmony Times Square, Wangdun Road, Suzhou Industrial',recipient_address_line3:'Park, Jiangsu Province, China',recipient_telephone_label:'T',recipient_telephone:'(+86) 0512-89160501',recipient_facsimile_label:'M',recipient_facsimile:'(+86) 13771767491',recipient_email_label:'Email',recipient_email:'',recipient_attention:''},
  panasonic:{recipient_name:'PANASONIC APPLIANCES VIETNAM CO., LTD.',recipient_address_line1:'Lot B6, Thang Long Industrial Park, Thien Loc Commune,',recipient_address_line2:'Hanoi City, Vietnam.',recipient_address_line3:'',recipient_telephone_label:'Tel',recipient_telephone:'(+84) 221 625 1700',recipient_facsimile_label:'Fax',recipient_facsimile:'+603- 7876 2678',recipient_email_label:'Email',recipient_email:'',recipient_attention:''},
  be_ip:{recipient_name:'BE-IP CONSULTANCY LTD.',recipient_address_line1:'A: Room 2510, Building 5, Wanda Plaza, Jindong District,',recipient_address_line2:'Jinhua City, Zhejiang Province, China.',recipient_address_line3:'',recipient_telephone_label:'T',recipient_telephone:'+86 579 8267 1929',recipient_facsimile_label:'M',recipient_facsimile:'+86 173 6450 9342',recipient_email_label:'Email',recipient_email:'',recipient_attention:''}
};
function applyRecipientProfile(key){const profile=recipientProfiles[key];if(!profile)return;recipientFieldIds.forEach(id=>$(id).value=profile[id]||'')}
function detectRecipientProfile(){const name=$('recipient_name').value.trim().toUpperCase();const found=Object.entries(recipientProfiles).find(([,profile])=>name&&profile.recipient_name.toUpperCase()===name);$('recipient_profile').value=found?found[0]:'custom'}
function toast(message,error=false){const el=$('toast');el.textContent=message;el.className='toast show'+(error?' error':'');setTimeout(()=>el.className='toast',3500)}
function setBusy(busy,text){$('status').textContent=text;$('status').className='status'+(busy?' busy':'');$('generate').disabled=busy||!uploadId;$('pdfFile').disabled=busy;annexBusy=busy;updateAnnex()}
function fill(data){clearAnnex();fields.forEach(id=>{if($(id)){let v=data[id]??'';if(Array.isArray(v))v=v.join('\n');$(id).value=v;$(id).classList.toggle('need-check',(data.review_fields||[]).includes(id)||!String(v).trim())}});$('title_vn').dataset.ocrTitleReview = !data.title_en && data.review_fields?.includes('title_vn') ? 'true' : '';detectRecipientProfile();$('parseWarning').textContent=(data.warnings?.length?data.warnings:['Đã đọc theo mã mục trên văn bằng. Anh kiểm tra lại với PDF gốc trước khi xuất.']).join('\n')}
function collect(){const data={};fields.forEach(id=>{data[id]=$(id)?.value??''});data.inventors=data.inventors.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);data.inventor_addresses=data.inventor_addresses.split(/\r?\n/).map(x=>x.trim());data.upload_id=uploadId;data.output_dir=$('output_dir').value.trim();data.attachment_ids=$('grant_type').value==='invention'?{...attachmentIds}:{};if($('grant_type').value!=='invention'){data.abstract_text='';data.figure_caption='';}return data}
recipientFieldIds.forEach(id=>$(id).addEventListener('input',()=>{$('recipient_profile').value='custom'}));
$('grant_date_long').readOnly=true;
$('grant_date_numeric').addEventListener('input',()=>{
  const m=$('grant_date_numeric').value.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  const d=m?new Date(Date.UTC(Number(m[3]),Number(m[2])-1,Number(m[1]))):null;
  $('grant_date_long').value=d&&d.getUTCDate()===Number(m[1])&&d.getUTCMonth()===Number(m[2])-1 ? String(m[1]).padStart(2,'0')+' '+d.toLocaleString('en-GB',{month:'long',timeZone:'UTC'})+' '+m[3] : '';
});
$('recipient_profile').addEventListener('change',event=>{if(event.target.value!=='custom')applyRecipientProfile(event.target.value)});
document.querySelectorAll('.tab').forEach(tab=>tab.onclick=()=>{document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));document.querySelectorAll('.page').forEach(x=>x.classList.remove('active'));tab.classList.add('active');$(tab.dataset.page).classList.add('active')});
$('grant_type').addEventListener('change',updateAnnex);
for(const role of ['abstract','figure','specification']){
 const input=$(role+'Attachment');
 input.addEventListener('change',async()=>{
  const file=input.files[0];if(!file||!uploadId)return;
  const serial=grantParseSerial,sourceId=uploadId;
  const form=new FormData();form.append('file',file);form.append('role',role);form.append('upload_id',sourceId);
  setBusy(true,'Đang nhận tệp đính kèm…');
  try{const response=await fetch('/api/attachment',{method:'POST',body:form});const value=await response.json();
   if(serial!==grantParseSerial||sourceId!==uploadId)return;
   if(!response.ok)throw new Error(value.error||'Chưa nhận được tệp.');attachmentIds[role]=value.id;
   $(role+'AttachmentStatus').textContent=value.name;if(role==='abstract')$('abstract_text').value='';
  }catch(error){if(serial===grantParseSerial){input.value='';toast(error.message,true);}}
  finally{if(serial===grantParseSerial)setBusy(false,'Sẵn sàng xuất report.');}
 });
 $('clear'+role[0].toUpperCase()+role.slice(1)+'Attachment').addEventListener('click',()=>{delete attachmentIds[role];input.value='';$(role+'AttachmentStatus').textContent='Chưa đính kèm tệp';updateAnnex();});
}
let grantParseSerial=0;
$('pdfFile').onchange=async()=>{
  const file=$('pdfFile').files[0];if(!file)return;
  const serial=++grantParseSerial;uploadId='';clearAnnex();$('results').classList.remove('show');$('generate').disabled=true;
  $('fileName').textContent=file.name;setBusy(true,'Đang OCR trang 1–2…');
  const form=new FormData();form.append('pdf',file);
  try{
    const res=await fetch('/api/parse',{method:'POST',body:form});const payload=await res.json();
    if(serial!==grantParseSerial)return;
    if(!res.ok)throw new Error(payload.error||'Không đọc được PDF');
    if(payload.route_stage==='invitation'){
      if(window.parent!==window){
        window.parent.postMessage({type:'softip-invitation-route',kind:payload.route_kind,file},'*');
        $('status').textContent='Đã nhận diện thông báo nộp phí. Đang chuyển sang Invitation…';
      }else toast(payload.message,true);
      return;
    }
    if(payload.route_kind==='industrial_design'){
      if(window.parent!==window){
        window.parent.postMessage({type:'softip-granting-route',kind:'industrial_design',file},'*');
        $('status').textContent='Đã nhận diện bằng kiểu dáng. Đang chuyển sang Granting kiểu dáng…';
      }else toast(payload.message,true);
      return;
    }
    uploadId=payload.upload_id;fill(payload.data);
    $('status').textContent='Đã OCR xong. Kiểm tra các ô màu vàng trước khi tạo Word.';
    toast('Đã nhận dạng dữ liệu cấp bằng.');
  }catch(err){if(serial===grantParseSerial){$('status').textContent='Lỗi khi đọc PDF.';toast(err.message,true)}}
  finally{if(serial===grantParseSerial)setBusy(false,$('status').textContent)}
};
$('generate').onclick=async()=>{setBusy(true,'Đang tạo 02 file Word…');try{const res=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(collect())});const payload=await res.json();if(!res.ok)throw new Error(payload.error||'Không tạo được Word');$('results').classList.add('show');$('resultLinks').innerHTML='';payload.files.forEach(file=>{const a=document.createElement('a');a.className='file-button';a.href='/download?id='+encodeURIComponent(file.id);a.textContent='Tải '+file.name;$('resultLinks').appendChild(a)});const open=document.createElement('button');open.className='secondary';open.textContent='Mở thư mục kết quả';open.onclick=()=>fetch('/api/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({output_dir:payload.output_dir})});$('resultLinks').appendChild(open);document.querySelector('[data-page="output"]').click();setBusy(false,'Đã tạo xong 02 file Word.');toast('Hoàn tất.')}catch(err){setBusy(false,'Lỗi khi tạo Word.');toast(err.message,true)}};
$('reset').onclick=()=>{location.reload()};
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "SoftIP/" + APP_VERSION

    def log_message(self, format, *args):
        return

    def _json(self, payload, status=HTTPStatus.OK):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _error(self, exc, status=HTTPStatus.BAD_REQUEST):
        self._json({"error": str(exc)}, status)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            body = HTML.replace("__DEFAULT_OUTPUT__", html_escape(str(default_output_dir()))).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/download":
            file_id = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
            path = DOWNLOADS.get(file_id)
            if not path or not path.exists():
                self._error("File không còn tồn tại.", HTTPStatus.NOT_FOUND)
                return
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
            self.send_header("Content-Length", str(path.stat().st_size))
            self.end_headers()
            with path.open("rb") as stream:
                shutil.copyfileobj(stream, self.wfile)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        try:
            if self.path == "/api/parse":
                self._parse_pdf()
            elif self.path == "/api/attachment":
                self._attachment()
            elif self.path == "/api/generate":
                self._generate()
            elif self.path == "/api/open-folder":
                self._open_folder()
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
        except (GrantingError, ValueError, OSError) as exc:
            self._error(exc)
        except Exception as exc:
            traceback.print_exc()
            self._error(f"Lỗi không mong muốn: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def _parse_pdf(self):
        if not self.headers.get("Content-Type", "").lower().startswith("multipart/form-data"):
            raise ValueError("Vui lòng chọn đúng file PDF bằng gốc.")
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > MAX_UPLOAD:
            raise ValueError("PDF trống hoặc vượt quá 100 MB.")
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers.get("Content-Type", "")},
        )
        item = form["pdf"] if "pdf" in form else None
        if item is None or not getattr(item, "file", None):
            raise ValueError("Chưa nhận được file PDF.")
        upload_id = uuid.uuid4().hex
        name = SAFE_NAME.sub("_", Path(getattr(item, "filename", "grant.pdf")).name)
        if not name.lower().endswith(".pdf"):
            raise ValueError("Vui lòng chọn đúng file PDF.")
        upload_dir = RUNTIME_TEMP / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        path = upload_dir / f"{upload_id}_{name}"
        with path.open("wb") as target:
            shutil.copyfileobj(item.file, target)
        try:
            data = parse_grant_pdf(path)
        except InvitationDetected as exc:
            path.unlink(missing_ok=True)
            self._json({'route_stage':'invitation','route_kind':exc.kind,'message':str(exc)})
            return
        except DesignGrantDetected as exc:
            path.unlink(missing_ok=True)
            self._json({'route_kind':'industrial_design','message':str(exc)})
            return
        except Exception:
            path.unlink(missing_ok=True)
            raise
        UPLOADS[upload_id] = path
        self._json({"upload_id": upload_id, "data": data_as_dict(data)})

    def _attachment(self):
        from grant_annex import validate_attachment
        if not self.headers.get('Content-Type','').lower().startswith('multipart/form-data'):
            raise ValueError('Anh chọn tệp đính kèm trên máy.')
        length=int(self.headers.get('Content-Length','0') or 0)
        if length<=0 or length>MAX_UPLOAD+65536:raise ValueError('Tệp đính kèm trống hoặc quá 100 MB.')
        if len(ANNEX_FILES)>=96:raise ValueError('Phiên này đã đính kèm nhiều tệp. Anh mở lại app để tiếp tục.')
        form=cgi.FieldStorage(fp=self.rfile,headers=self.headers,environ={'REQUEST_METHOD':'POST','CONTENT_TYPE':self.headers.get('Content-Type','')})
        upload_id=str(form.getfirst('upload_id',''));role=str(form.getfirst('role',''))
        if upload_id not in UPLOADS:raise ValueError('Anh đọc PDF bằng trước khi đính kèm nội dung.')
        item=form['file'] if 'file' in form else None
        if item is None or not getattr(item,'file',None):raise ValueError('Chưa nhận được tệp đính kèm.')
        name=Path(str(getattr(item,'filename','attachment'))).name
        token=uuid.uuid4().hex;folder=RUNTIME_TEMP/'annex';folder.mkdir(exist_ok=True)
        path=folder/(token+Path(name).suffix.lower())
        try:
            with path.open('wb') as target:shutil.copyfileobj(item.file,target)
            validate_attachment(path,role)
        except (ValueError,OSError):
            path.unlink(missing_ok=True);raise
        except Exception as exc:
            path.unlink(missing_ok=True)
            raise ValueError('Chưa đọc được tệp đính kèm. Anh kiểm tra tệp Word, PDF hoặc ảnh gốc.') from exc
        ANNEX_FILES[token]={'path':path,'role':role,'upload_id':upload_id,'name':name}
        self._json({'id':token,'name':name,'role':role})

    def _generate(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 2 * 1024 * 1024:
            raise ValueError("Dữ liệu biểu mẫu không hợp lệ.")
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        upload_id = str(payload.pop("upload_id", ""))
        annex_ids = payload.pop('attachment_ids', {})
        attachments = {}
        if not isinstance(annex_ids,dict):raise ValueError('Danh sách tệp đính kèm không hợp lệ.')
        for role,token in annex_ids.items():
            if not token:continue
            item=ANNEX_FILES.get(str(token))
            if not item or item['upload_id']!=upload_id or item['role']!=role:
                raise ValueError('Tệp đính kèm không thuộc hồ sơ này. Anh chọn lại tệp.')
            attachments[role]=item['path']
        output_dir = payload.pop("output_dir", "") or str(default_output_dir())
        source = UPLOADS.get(upload_id)
        if source:
            payload["source_pdf"] = str(source)
        data = data_from_mapping(payload)
        # Each export owns a new folder, as in the industrial-design modules.
        # A later export must never silently replace a report already edited in Word.
        output_root = Path(output_dir).expanduser().resolve()
        stem = SAFE_NAME.sub("_", data.patent_no or data.application_no or "Granting")
        job_dir = new_export_folder(output_root, stem, [f"{stem} Report on grant.docx", f"{stem} [EN] Patent Registration.docx"])
        try:
            report, english = generate_documents(data, job_dir, attachments)
        except Exception:
            if job_dir.is_dir() and job_dir.parent == output_root:
                shutil.rmtree(job_dir)
            raise
        files = []
        for path in (report, english):
            file_id = uuid.uuid4().hex
            DOWNLOADS[file_id] = path
            files.append({"id": file_id, "name": path.name})
        self._json({"files": files, "output_dir": str(job_dir)})

    def _open_folder(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        path = Path(payload.get("output_dir") or default_output_dir()).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(path))
        self._json({"ok": True})


def html_escape(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def run_server(no_browser=False, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    if not no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    print(url, flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def self_test(pdf_path: str, output_dir: str):
    data = parse_grant_pdf(pdf_path)
    report, english = generate_documents(data, output_dir)
    print(json.dumps({"data": data_as_dict(data), "files": verify_docx_basic([report, english])}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--self-test", nargs=2, metavar=("PDF", "OUTPUT_DIR"))
    args = parser.parse_args()
    if args.self_test:
        self_test(*args.self_test)
        return
    run_server(no_browser=args.no_browser, port=args.port)


if __name__ == "__main__":
    main()
