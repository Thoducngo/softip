"""Start only the new checkout in a separate profile, leaving installed SoftIP alone."""
from pathlib import Path
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'app'))
from unified_app import RunningApp

app=RunningApp(quiet=True)
root=Path(__file__).resolve().parent
data={'url':app.url,'pid':__import__('os').getpid(),'urls':{name:getattr(app.server,name+'_url')
    for name in ('filing','publication','invitation','granting','design_filing','design_granting')}}
(root/'source_session.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
print(app.url,flush=True)
app.serve(no_browser=True)
