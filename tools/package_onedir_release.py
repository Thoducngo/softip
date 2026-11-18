"""Create a review-only dual-protocol release using the existing signing key."""
from pathlib import Path
import argparse, base64, importlib.util, json, shutil, sys, zipfile
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from app_version import APP_VERSION
from update_bundle import write_inventory, verify_tree
from update_protocol import manifest_bytes, sha256_file, verify_manifest, verify_payload
from update_trust import DATABASE_CONTRACT, PUBLIC_KEY_B64

def package(onedir, bootstrap, destination, signing_module, prepare_tool=None):
    destination=Path(destination).resolve()
    # Review package must not overwrite an installation or a live LAN channel.
    if destination.exists():raise FileExistsError('Choose a new review-only destination.')
    if 'softip-update' in str(destination).lower():raise ValueError('Do not target the live update share.')
    spec=importlib.util.spec_from_file_location('existing_softip_publisher',signing_module)
    publisher=importlib.util.module_from_spec(spec);spec.loader.exec_module(publisher)
    key=publisher.load_signing_key(publisher.default_key_directory())
    public=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
    if public!=PUBLIC_KEY_B64:raise ValueError('Existing signing key does not match SoftIP trust.')
    destination.mkdir(parents=True)
    app=destination/'SoftIP';shutil.move(str(onedir),app)
    write_inventory(app,APP_VERSION);verify_tree(app,APP_VERSION)
    if prepare_tool:
        (destination/'Tools').mkdir()
        shutil.copy2(prepare_tool,destination/'Tools/Prepare-OnedirTransition.exe')
        shutil.copy2(app/'_internal/update_runtime/SoftIPUpdater.exe',destination/'Tools/SoftIPUpdater.exe')
    update=destination/'Update';(update/'onedir').mkdir(parents=True)
    shutil.move(str(bootstrap),update/'SoftIP.exe')
    payload=update/'onedir'/'SoftIP.zip'
    with zipfile.ZipFile(payload,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in sorted(app.rglob('*')):
            if path.is_file():z.write(path,path.relative_to(app).as_posix())
    for channel,filename,protocol in [(update,'SoftIP.exe',1),(update/'onedir','SoftIP.zip',2)]:
        p=channel/filename
        data=dict(app_id='SoftIP',manifest_format=1,updater_protocol=protocol,version=APP_VERSION,
            filename=filename,size=p.stat().st_size,sha256=sha256_file(p),
            notes='SoftIP 2.1.31 one-dir. Admin chạy Prepare-OnedirTransition trên từng máy trước khi bấm cập nhật. Chưa phát hành, chỉ dùng bộ chờ duyệt.',
            database_contract=DATABASE_CONTRACT,released_at=datetime.now(timezone.utc).isoformat())
        raw=manifest_bytes(data);signature=base64.b64encode(key.sign(raw))+b'\n'
        verify_manifest(raw,signature);verify_payload(p,data)
        (channel/'version.json').write_bytes(raw);(channel/'version.json.sig').write_bytes(signature)
    files=[p for p in app.rglob('*') if p.is_file()]
    summary={'version':APP_VERSION,'onedir_files':len(files),'onedir_bytes':sum(p.stat().st_size for p in files),
        'bootstrap_bytes':(update/'SoftIP.exe').stat().st_size,'zip_bytes':payload.stat().st_size,
        'zip_sha256':sha256_file(payload),'status':'REVIEW ONLY - NOT PUBLISHED'}
    (destination/'package.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--onedir',required=True);p.add_argument('--bootstrap',required=True)
    p.add_argument('--destination',required=True);p.add_argument('--signing-module',required=True);p.add_argument('--prepare-tool')
    a=p.parse_args();package(a.onedir,a.bootstrap,a.destination,a.signing_module,a.prepare_tool)
