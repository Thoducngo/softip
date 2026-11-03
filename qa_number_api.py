"""Exercise number-led routing through the real local HTTP services."""
from pathlib import Path
import base64,io,json,re,sys,urllib.request
from reportlab.pdfgen.canvas import Canvas

def run(port,label):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def req(url,body=None):
        raw=json.dumps(body).encode() if body is not None else None
        request=urllib.request.Request(url,data=raw,headers={'Content-Type':'application/json'} if raw else {})
        with opener.open(request,timeout=120) as response:
            content=response.read()
            return json.loads(content) if content.startswith(b'{') else content.decode()
    html=req(f'http://127.0.0.1:{port}/')
    assert 'SoftIP 2.1.19' in html
    urls=dict(re.findall(r"\b(filing|design_filing):\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html))
    cases=[]
    for prefix,kind in [('1','patent'),('2','utility_solution'),('3','industrial_design')]:
        buffer=io.BytesIO();canvas=Canvas(buffer)
        canvas.drawString(50,790,'DAU NHAN DON')
        canvas.drawString(50,770,'SO DON: '+prefix+'-2026-01171')
        canvas.showPage();canvas.save()
        module='filing' if prefix=='3' else 'design_filing'
        value=req(urls[module]+'/api/parse',{'filename':'wrong-name-3-2026-00001.pdf','data_url':'data:application/pdf;base64,'+base64.b64encode(buffer.getvalue()).decode()})
        assert value['route_kind']==kind,(prefix,value)
        cases.append({'prefix':prefix,'kind':kind,'no_readable_form_title':True,'misleading_filename':True,'status':'PASS'})
    out=Path(__file__).resolve().parent/'qa'/label;out.mkdir(parents=True,exist_ok=True)
    (out/'number-api.json').write_text(json.dumps(cases,indent=2),'utf8')
    print(json.dumps(cases),flush=True)

if __name__=='__main__':run(int(sys.argv[1]),sys.argv[2])
