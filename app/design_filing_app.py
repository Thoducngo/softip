from __future__ import annotations
import argparse,base64,binascii,json,mimetypes,os,secrets,shutil,sys,tempfile,threading,webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs,quote
from branding import decorate_page
from focus_preview import FocusPreviewMixin,PreviewStore,_PDFIUM_LOCK
from title_suggestion import TitleSuggestionMixin,TitleSuggester
from design_filing_core import RESOURCE,TEMPLATES,DesignFilingError,OtherFilingRequired,parse_pdf,generate_documents

UI=RESOURCE/'ui/design_filing'
MAX_UPLOAD=100*1024*1024

class FilingDesignState:
    def __init__(self):
        self.folder=Path(tempfile.mkdtemp(prefix='SoftIP_DesignFiling_'))
        self.uploads={};self.downloads={};self.last_output=None
        self.lock=threading.RLock()
    def cleanup(self):shutil.rmtree(self.folder,ignore_errors=True)

class BaseHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    @property
    def state(self):return self.server.state
    def _json(self,value,status=200):self._send(json.dumps(value,ensure_ascii=False).encode('utf8'),'application/json; charset=utf-8',status)
    def _send(self,payload,kind,status=200):
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(payload)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(payload)
    def _origin(self):
        host=self.headers.get('Host','');origin=self.headers.get('Origin')
        if host not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}') or (origin and origin!='http://'+host):raise DesignFilingError('Yêu cầu phải được gửi từ cửa sổ module này.')
    def _body(self,limit=2*1024*1024):
        length=int(self.headers.get('Content-Length','0'))
        if not 0<length<=limit:raise DesignFilingError('Dữ liệu trống hoặc vượt dung lượng cho phép.')
        body=json.loads(self.rfile.read(length).decode('utf8'))
        if not isinstance(body,dict):raise DesignFilingError('Dữ liệu gửi không hợp lệ.')
        return body
    def do_GET(self):
        try:
            path=urlparse(self.path).path
            if path=='/':
                html=decorate_page((UI/'index.html').read_text('utf8'))
                html=html.replace('class="softip-module glass-desk"','class="softip-module glass-desk design-filing-module"')
                return self._send(html.encode('utf8'),'text/html; charset=utf-8')
            if path in ['/design-filing.js','/design-filing.css']:
                return self._send((UI/path[1:]).read_bytes(),'text/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
            if path=='/api/defaults':
                return self._json({'output_dir':str(Path.home()/'Documents/SoftIP/Filing Kieu dang'),'recipients':json.loads((TEMPLATES/'recipient_profiles.json').read_text('utf8'))})
            if path=='/download':
                key=parse_qs(urlparse(self.path).query).get('id',[''])[0]
                file=self.state.downloads.get(key)
                if file is None or not file.is_file():return self._json({'error':'Không tìm thấy file của phiên này.'},404)
                self.send_response(200);self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document');self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(file.name));self.send_header('Content-Length',str(file.stat().st_size));self.end_headers()
                with file.open('rb') as stream:shutil.copyfileobj(stream,self.wfile)
                return
            return self._json({'error':'Không tìm thấy chức năng.'},404)
        except (OSError,ValueError) as exc:return self._json({'error':str(exc)},400)
    def do_POST(self):
        try:
            self._origin();path=urlparse(self.path).path
            if path=='/api/parse':
                body=self._body(142*1024*1024)
                if len(self.state.uploads)>=32:raise DesignFilingError('Phiên này đã đọc 32 PDF. Anh khởi động lại module để tiếp tục.')
                name=Path(str(body.get('filename','source.pdf'))).name
                if not name.lower().endswith('.pdf'):raise DesignFilingError('Anh chọn tệp PDF tờ khai kiểu dáng.')
                payload=body.get('data_url','')
                if not isinstance(payload,str) or ',' not in payload:raise DesignFilingError('PDF gửi chưa đủ dữ liệu.')
                raw=base64.b64decode(payload.split(',',1)[1],validate=True)
                if not raw.startswith(b'%PDF-') or not 1<len(raw)<=MAX_UPLOAD:raise DesignFilingError('PDF không hợp lệ hoặc quá 100 MB.')
                key=secrets.token_urlsafe(18);file=self.state.folder/(key+'.pdf');file.write_bytes(raw)
                try:
                    with _PDFIUM_LOCK:data=parse_pdf(file)
                except OtherFilingRequired as exc:
                    file.unlink(missing_ok=True)
                    return self._json({'route_kind':exc.kind,'message':str(exc)})
                except Exception:file.unlink(missing_ok=True);raise
                data['source_name']=name;data.pop('source_pdf',None);self.state.uploads[key]=file
                if data.get('field_vn') and not data.get('field_en'):
                    try:
                        suggestion=self.server.title_suggester.suggest_field(data['field_vn'])
                        data['field_en']=suggestion['field_en']
                    except Exception:
                        data.setdefault('warnings',[]).append('Chưa đề xuất được lĩnh vực sử dụng tiếng Anh. Anh có thể bấm Tạo lại đề xuất hoặc nhập trực tiếp.')
                data['field_en_suggested']=bool(data.get('field_en'))
                return self._json({'upload_id':key,'data':data})
            if path=='/api/field-suggestion':
                body=self._body(16384)
                try:
                    return self._json(self.server.title_suggester.suggest_field(body.get('field_vn'),refresh=body.get('refresh',False)))
                except ValueError:
                    raise
                except Exception:
                    return self._json({'error':'Chưa đề xuất được lĩnh vực sử dụng tiếng Anh. Anh thử lại hoặc nhập trực tiếp.'},503)
            if path=='/api/generate':
                body=self._body();data=body.get('data');source=self.state.uploads.get(str(body.get('upload_id','')))
                if source is None:raise DesignFilingError('Anh đọc PDF trong phiên này trước khi xuất.')
                if not isinstance(data,dict):raise DesignFilingError('Dữ liệu hồ sơ không hợp lệ.')
                output=body.get('output_dir') or str(Path.home()/'Documents/SoftIP/Filing Kieu dang')
                with self.state.lock,_PDFIUM_LOCK:paths=generate_documents(data,source,output)
                files=[]
                for file in paths:
                    key=secrets.token_urlsafe(18);self.state.downloads[key]=file;files.append({'id':key,'name':file.name,'url':'/download?id='+key})
                self.state.last_output=paths[0].parent
                return self._json({'files':files,'output_dir':str(paths[0].parent)})
            if path=='/api/open-folder':
                body=self._body();requested=body.get('output_dir')
                folder=Path(requested).expanduser().resolve() if isinstance(requested,str) and requested.strip() else None
                known={file.parent.resolve() for file in self.state.downloads.values()}
                if folder is None or folder not in known or not folder.is_dir():raise DesignFilingError('Chưa có thư mục kết quả. Anh xuất report trước nhé.')
                os.startfile(str(folder));return self._json({'ok':True})
            return self._json({'error':'Không tìm thấy chức năng.'},404)
        except (DesignFilingError,ValueError,OSError,binascii.Error) as exc:return self._json({'error':str(exc)},400)
        except Exception:return self._json({'error':'Chưa xử lý được hồ sơ. Anh kiểm tra dữ liệu và thử lại.'},500)

class Handler(TitleSuggestionMixin,FocusPreviewMixin,BaseHandler):pass
class Server(ThreadingHTTPServer):daemon_threads=True;allow_reuse_address=True

def create_server(port=0):
    server=Server(('127.0.0.1',port),Handler);server.state=FilingDesignState()
    server.focus_preview=PreviewStore();server.title_suggester=TitleSuggester();return server

if __name__=='__main__':
    args=argparse.ArgumentParser();args.add_argument('--port',type=int,default=0);args.add_argument('--no-browser',action='store_true');options=args.parse_args()
    server=create_server(options.port);url=f'http://127.0.0.1:{server.server_port}/?softip_kind=industrial_design&softip_stage=filing'
    print(url,flush=True)
    if not options.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    finally:server.server_close();server.state.cleanup()
