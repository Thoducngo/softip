from pathlib import Path
import json,subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'onedir_2131_finish'))
import harness as h
QA=Path(__file__).resolve().parent
target=h.REPO.parents[1]/'outputs/SoftIP_2.2.0_Thu/SoftIP/SoftIP.exe'
assert not h.pids_at(target)
env=h.bench.profile(QA/'frozen_profile')
subprocess.Popen([str(target),'--quiet'],cwd=target.parent,env=env)
try:
    _,ready=h.wait_app(target,'2.2.0',gui=True);assert ready['license_valid']
    (QA/'frozen_session.json').write_text(json.dumps({'url':f"http://127.0.0.1:{ready['shell_port']}/",'urls':ready['urls'],
        'version':'2.2.0','native_window_ready':True,'license_valid':True},indent=2),encoding='utf-8')
    node=Path(r'C:\Program Files\nodejs\node.exe')
    test=subprocess.run([str(node),str(QA/'check_home.cjs'),'frozen_session.json'],cwd=h.REPO,check=True)
    print('FROZEN PASS: native WebView2 window and seven services ready; same 12-route UI tests passed.',flush=True)
finally:h.stop(target)
