from __future__ import annotations
import argparse, cgi, io, json, mimetypes, os, re, shutil, sys, tempfile, threading, time, uuid, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote
from PIL import Image, ImageOps
import pypdfium2 as pdfium
from design_core import RESOURCE, DesignError, parse_pdf, generate, dates
UI_DIR=RESOURCE/'ui/design_granting'

MAX_UPLOAD=180*1024*1024
TEMP=Path(tempfile.mkdtemp(prefix='SoftIP_DesignGrant_'))
UPLOADS={};DRAWINGS={};DOWNLOADS={};LOCK=threading.RLock()

def default_output():
    return Path.home()/'Documents'/'SoftIP'/'Granting Kieu dang'

def image_from_page(path,index):
    with LOCK:
        doc=pdfium.PdfDocument(str(path))
        try:
            if index<0 or index>=len(doc):raise DesignError('Trang PDF không tồn tại.')
            page=doc[index];bm=page.render(scale=2.5)
            try:return bm.to_pil().convert('RGB').copy()
            finally:bm.close();page.close()
        finally:doc.close()

def add_image(image,label):
    if len(DRAWINGS)>=160:raise DesignError('Mỗi phiên tối đa 160 trang hình. Khởi động lại app để đổi bộ hồ sơ lớn.')
    key=uuid.uuid4().hex;path=TEMP/(key+'.png');image.save(path)
    thumb=image.copy();thumb.thumbnail((260,340));thumb.save(TEMP/(key+'.jpg'),format='JPEG',quality=82)
    DRAWINGS[key]={'id':key,'path':str(path),'label':label,'width':image.width,'height':image.height,'crop_top':0}
    return {k:v for k,v in DRAWINGS[key].items() if k!='path'}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,data,status=200,kind='application/json; charset=utf-8'):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode('utf8')
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        try:
            u=urlparse(self.path);q=parse_qs(u.query);key=q.get('id',[''])[0]
            if u.path=='/':return self.send((UI_DIR/'index.html').read_bytes(),kind='text/html; charset=utf-8')
            if u.path=='/focus.css':return self.send((RESOURCE/'ui/focus.css').read_bytes(),kind='text/css; charset=utf-8')
            if u.path in ('/glass-desk.css','/glass-reference.css','/glass-desk.js','/glass-enhancements.css','/glass-enhancements.js','/theme.css','/balanced-workspace.css','/theme-bootstrap.js','/theme.js'):
                return self.send((RESOURCE/('ui'+u.path)).read_bytes(),kind='text/javascript; charset=utf-8' if u.path.endswith('.js') else 'text/css; charset=utf-8')
            if u.path in ('/app.js','/style.css','/focus-design.css','/focus-design.js','/recipients.js'):
                return self.send((UI_DIR/u.path[1:]).read_bytes(),kind='text/javascript; charset=utf-8' if u.path.endswith('js') else 'text/css; charset=utf-8')
            if u.path=='/api/defaults':return self.send({'output_dir':str(default_output()),'report_date':time.strftime('%d/%m/%Y')})
            if u.path=='/api/thumb' and key in DRAWINGS:return self.send((TEMP/(key+'.jpg')).read_bytes(),kind='image/jpeg')
            if u.path=='/api/drawing' and key in DRAWINGS:return self.send(Path(DRAWINGS[key]['path']).read_bytes(),kind='image/png')
            if u.path=='/api/page' and key in UPLOADS:
                image=image_from_page(UPLOADS[key],int(q.get('page',['1'])[0])-1);width=max(112,min(1800,int(q.get('width',['1100'])[0])));image.thumbnail((width,round(width*1.6)));buf=io.BytesIO();image.save(buf,format='JPEG',quality=86);return self.send(buf.getvalue(),kind='image/jpeg')
            if u.path=='/download' and key in DOWNLOADS:
                path=DOWNLOADS[key];self.send_response(200);self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.wordprocessingml.document');self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(path.name));self.send_header('Content-Length',str(path.stat().st_size));self.end_headers()
                with path.open('rb') as f:shutil.copyfileobj(f,self.wfile)
                return
            return self.send({'error':'Không tìm thấy.'},404)
        except (ValueError,OSError) as exc:self.send({'error':str(exc)},400)
    def body(self,max_size=2*1024*1024):
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=max_size:raise DesignError('Dữ liệu trống hoặc quá dung lượng cho phép.')
        return json.loads(self.rfile.read(n).decode('utf8'))
    def multipart(self):
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=MAX_UPLOAD:raise DesignError('Bộ tệp quá 180 MB hoặc trống.')
        return cgi.FieldStorage(fp=self.rfile,headers=self.headers,environ={'REQUEST_METHOD':'POST','CONTENT_TYPE':self.headers.get('Content-Type','')})
    def check_origin(self):
        origin=self.headers.get('Origin','');host=self.headers.get('Host','')
        if host not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'):raise DesignError('Địa chỉ truy cập không hợp lệ.')
        if origin and origin not in ('http://'+host,):raise DesignError('Yêu cầu phải được gửi từ cửa sổ module này.')
    def do_POST(self):
        try:
            self.check_origin()
            if self.path=='/api/parse':
                form=self.multipart();item=form['pdf'] if 'pdf' in form else None
                if item is None or not getattr(item,'filename','').lower().endswith('.pdf'):raise DesignError('Chọn PDF bằng gốc.')
                key=uuid.uuid4().hex;path=TEMP/(key+'.pdf')
                with path.open('wb') as f:shutil.copyfileobj(item.file,f)
                with LOCK:data=parse_pdf(path)
                data['source_name']=Path(item.filename).name;data['_source_upload_id']=key;UPLOADS[key]=path
                return self.send({'upload_id':key,'data':data})
            if self.path=='/api/drawings':
                form=self.multipart();items=form['files'] if 'files' in form else []
                if not isinstance(items,list):items=[items]
                if not items:raise DesignError('Chọn bộ hình PDF, JPG hoặc PNG.')
                result=[]
                for item in items:
                    name=Path(item.filename).name;ext=Path(name).suffix.lower()
                    if ext not in ('.pdf','.png','.jpg','.jpeg','.tif','.tiff','.bmp','.webp'):raise DesignError('Chỉ nhận PDF hoặc tệp hình thông dụng.')
                    raw=item.file.read();path=TEMP/(uuid.uuid4().hex+ext);path.write_bytes(raw)
                    if ext=='.pdf':
                        with LOCK:
                            d=pdfium.PdfDocument(str(path));count=len(d);d.close()
                        if count>80:raise DesignError('Một PDF bộ hình tối đa 80 trang.')
                        for i in range(count):result.append(add_image(image_from_page(path,i),f'{name} · trang {i+1}'))
                    else:
                        with Image.open(path) as im:
                            if im.width*im.height>60_000_000:raise DesignError('Hình quá lớn, vui lòng giảm kích thước.')
                            if getattr(im,'n_frames',1)>1:raise DesignError('Tệp TIFF nhiều trang: chuyển sang PDF để giữ đủ trang.')
                            result.append(add_image(ImageOps.exif_transpose(im).convert('RGB'),name))
                return self.send({'drawings':result})
            if self.path=='/api/source-pages':
                p=self.body();source=UPLOADS.get(p.get('upload_id',''))
                if not source:raise DesignError('Chọn PDF bằng trước.')
                selected=[]
                for part in str(p.get('pages','')).replace(' ','').split(','):
                    if re.fullmatch(r'\d+',part):selected.append(int(part))
                    elif re.fullmatch(r'\d+-\d+',part):
                        a,b=map(int,part.split('-'))
                        if b<a:raise DesignError('Khoảng trang phải tăng dần.')
                        if b-a>79:raise DesignError('Tối đa 80 trang một lần.')
                        selected.extend(range(a,b+1))
                    else:raise DesignError('Nhập số trang, ví dụ 3-7 hoặc 4,6,8.')
                if not selected or len(selected)>80 or len(set(selected))!=len(selected):raise DesignError('Danh sách trang trống, trùng hoặc quá 80 trang.')
                # Validate all bounds before importing any images.
                with LOCK:d=pdfium.PdfDocument(str(source));count=len(d);d.close()
                if any(x<1 or x>count for x in selected):raise DesignError('Trang nằm ngoài PDF bằng gốc.')
                return self.send({'drawings':[add_image(image_from_page(source,i-1),f'Bằng gốc · trang {i}') for i in selected]})
            if self.path=='/api/dates':
                p=self.body();return self.send(dates(p.get('filing_date',''),p.get('expiry_date','')))
            if self.path=='/api/generate':
                p=self.body();attachments=[]
                for entry in p.get('drawings',[]):
                    src=DRAWINGS.get(entry.get('id',''))
                    if not src:raise DesignError('Bộ hình hết phiên hoặc không hợp lệ. Đính kèm lại bộ hình.')
                    crop=float(entry.get('crop_top',0))
                    if not 0<=crop<=30:raise DesignError('Cắt lề trên phải từ 0 đến 30%.')
                    attachments.append({**src,'crop_top':crop})
                if len({x['id'] for x in attachments})!=len(attachments):raise DesignError('Có trang hình bị lặp.')
                source=UPLOADS.get(p['data'].get('_source_upload_id',''))
                if p['data'].get('layout')=='classic' and source is None:
                    raise DesignError('Không tìm thấy PDF bằng gốc của phiên này. Anh chọn lại PDF trước khi xuất.')
                paths=generate(p['data'],p.get('output_dir') or default_output(),attachments,source_pdf=source);files=[]
                for path in paths:
                    key=uuid.uuid4().hex;DOWNLOADS[key]=path;files.append({'id':key,'name':path.name})
                return self.send({'files':files,'output_dir':str(paths[0].parent)})
            if self.path=='/api/open-folder':
                p=self.body();folder=Path(p.get('output_dir') or default_output()).expanduser().resolve();folder.mkdir(parents=True,exist_ok=True)
                if os.name=='nt':os.startfile(str(folder))
                return self.send({'ok':True})
            return self.send({'error':'Không tìm thấy.'},404)
        except (DesignError,ValueError,OSError,KeyError) as exc:self.send({'error':str(exc)},400)
        except Exception as exc:
            import traceback
            (TEMP/'error.log').write_text(traceback.format_exc(),encoding='utf8')
            self.send({'error':'Chưa xử lý được tệp: '+str(exc)},500)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=0);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);url=f'http://127.0.0.1:{server.server_port}/'
    if not args.no_browser:threading.Timer(.7,lambda:webbrowser.open(url)).start()
    if sys.stdout:print(url,flush=True)
    try:server.serve_forever(poll_interval=.3)
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
