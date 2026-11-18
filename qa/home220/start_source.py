from pathlib import Path
import os,subprocess,sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'onedir_2131_finish'))
import harness as h
env=h.bench.profile(root/'source_profile')
with (root/'source_server.log').open('w',encoding='utf-8') as log:
    child=subprocess.Popen([sys.executable,str(root/'source_server.py')],env=env,cwd=h.REPO,
        stdout=log,stderr=log,creationflags=0x08000000)
print('Separate source server PID',child.pid)
