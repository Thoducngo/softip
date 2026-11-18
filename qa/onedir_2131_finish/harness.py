"""Local frozen-process test support; never launches the real installation."""
from pathlib import Path
import ctypes as C, json, os, re, subprocess, sys, time, urllib.error, urllib.request
REPO=Path(__file__).resolve().parents[2];QA=Path(__file__).resolve().parent
sys.path.insert(0,str(REPO/'app'));sys.path.insert(0,str(REPO/'qa/onedir_2131'))
import benchmark as bench
from update_install import process_identity
FINAL=REPO.parents[1]/'outputs/SoftIP_2.1.31_Final_Cho_duyet'

def processes():
    handle=bench.k.CreateToolhelp32Snapshot(2,0);entry=bench.ProcessEntry();entry.size=C.sizeof(entry);result=[]
    try:
        present=bench.k.Process32FirstW(handle,C.byref(entry))
        while present:
            result.append((entry.pid,entry.name));present=bench.k.Process32NextW(handle,C.byref(entry))
    finally:bench.k.CloseHandle(handle)
    return result

def pids_at(target):
    result=[]
    for pid,name in processes():
        if name.casefold()!=target.name.casefold():continue
        try:
            identity=process_identity(pid)
            if os.path.normcase(identity['image'])==os.path.normcase(str(target)):result.append(identity)
        except OSError:pass
    return result

def req(url, data=None, raw=None, content_type=None, timeout=240):
    if data is not None:raw=json.dumps(data,ensure_ascii=False).encode('utf-8');content_type='application/json'
    request=urllib.request.Request(url,data=raw,headers={'Content-Type':content_type} if content_type else {})
    try:
        with bench.opener.open(request,timeout=timeout) as response:body=response.read()
    except urllib.error.HTTPError as exc:raise RuntimeError(f'{url} {exc.code}: {exc.read()[:1000]!r}') from exc
    return json.loads(body) if body.startswith(b'{') else body

def server_at(target, gui=False):
    for identity in pids_at(target):
        try:
            if gui:
                value=bench.ready(identity['pid'])
                if not value:continue
                shell=value['shell_port']
            else:
                ports=bench.ports(bench.tree(identity['pid']))
                if len(ports)!=7:continue
                htmls={p:req(f'http://127.0.0.1:{p}/',timeout=.4).decode('utf-8') for p in ports}
                shell=next(p for p,html in htmls.items() if 'id="licenseGate"' in html)
                value={'ports':ports,'shell_port':shell}
            html=req(f'http://127.0.0.1:{shell}/',timeout=.4).decode('utf-8')
            value['urls']=dict(re.findall(r"\b(filing|publication|granting|design_granting|design_filing|invitation):\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html))
            value['version']=req(f'http://127.0.0.1:{shell}/api/update/status',timeout=.4)['current_version']
            value['license_valid']=req(f'http://127.0.0.1:{shell}/api/license-status',timeout=.4)['valid']
            if len(value['urls'])==6:return identity,value
        except (OSError,ValueError,StopIteration,AssertionError):pass
    return None,None

def wait_app(target,version,gui=False,timeout=180):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        identity,value=server_at(target,gui)
        if value and value['version']==version:return identity,value
        time.sleep(.1)
    raise TimeoutError(f'{version}: app / seven services not ready at {target}')

def stop(target):
    for identity in pids_at(target):
        for window in bench.windows(bench.tree(identity['pid'])):bench.u.PostMessageW(window,16,0,0)
    deadline=time.monotonic()+12
    while pids_at(target) and time.monotonic()<deadline:time.sleep(.15)
    for identity in pids_at(target):
        try:
            current=process_identity(identity['pid'])
            if current==identity:
                subprocess.run(['taskkill','/PID',str(identity['pid']),'/T','/F'],capture_output=True,creationflags=0x08000000)
        except OSError:pass
    deadline=time.monotonic()+10
    while pids_at(target) and time.monotonic()<deadline:time.sleep(.1)
    assert not pids_at(target),'Test app did not stop fully'

def update_api(port,action,data=None):
    base=f'http://127.0.0.1:{port}';html=req(base+'/').decode('utf-8')
    token=re.search(r'<meta name="softip-update-token" content="([^"]+)"',html)[1]
    request=urllib.request.Request(base+'/api/update/'+action,data=json.dumps(data or {}).encode('utf-8'),
        headers={'Content-Type':'application/json','X-SoftIP-Update-Token':token})
    with bench.opener.open(request,timeout=20) as response:return json.load(response)
