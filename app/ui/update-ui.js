(() => {
  'use strict';
  const $=id=>document.getElementById(id), dialog=$('softipUpdateDialog');
  const token=document.querySelector('meta[name="softip-update-token"]').content;
  let shownVersion='',manual=false,busy=false,editing=false;
  const recoveryCodes=['NETWORK','SHARE_AUTH','SHARE_ACCESS','SHARE_CONFLICT','SHARE_CANCELLED'];
  async function request(action,data={}){
    const response=await fetch('/api/update/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-SoftIP-Update-Token':token},body:JSON.stringify(data)});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'Không thực hiện được yêu cầu cập nhật.');return result;
  }
  function show(){if(!dialog.open)dialog.showModal()}
  function note(message){$('updateMessage').textContent=message;show()}
  function render(info){
    busy=['downloading','verifying','handoff','installing'].includes(info.state);
    const checking=['checking','connecting'].includes(info.state);
    const retryable=info.state==='error'&&(recoveryCodes.includes(info.code)||info.code==='SHARE_FILES');
    $('updateCurrent').textContent=info.current_version;
    $('updateNew').textContent=info.new_version||'—';
    const detail=info.windows_error ? ` (Mã Windows ${info.windows_error})` : '';
    $('updateMessage').textContent=(info.message||'')+detail;
    $('updateNotes').textContent=info.notes||'';
    $('updateNotes').hidden=!info.notes;
    $('updateVersions').hidden=!info.new_version;
    $('updateProgress').hidden=!busy;
    $('updateProgress').value=Number(info.progress)||0;
    $('updateInstall').hidden=info.state!=='available';
    $('updateInstall').disabled=!info.can_install;
    $('updateLater').disabled=busy;
    $('updateConfigure').disabled=busy||checking;
    $('updateSave').disabled=busy||checking;
    $('updateConnect').hidden=!(info.can_connect&&retryable&&recoveryCodes.includes(info.code));
    $('updateRetry').hidden=!retryable;
    $('updateChecking').hidden=info.state!=='checking';
    $('updateCloseHint').hidden=info.state!=='available';
    $('updateTitle').textContent=info.state==='available'?'SOFTIP — CÓ BẢN CẬP NHẬT MỚI':'Cập nhật SoftIP';
    if(!editing){$('updateShare').value=info.share_path||'';$('updateAuto').checked=info.auto_check!==false}
    if(info.state==='available'&&shownVersion!==info.new_version){shownVersion=info.new_version;show()}
    if(busy||manual)show();
  }
  async function poll(){try{const r=await fetch('/api/update/status');if(r.ok)render(await r.json())}catch(e){if(manual&&!busy)$('updateMessage').textContent='Không lấy được trạng thái. Anh mở lại SoftIP để kiểm tra.'}}
  $('checkUpdates').onclick=async()=>{manual=true;editing=false;$('updateConfigFields').hidden=true;show();try{render(await request('check'))}catch(e){note(e.message)}};
  $('updateRetry').onclick=$('checkUpdates').onclick;
  $('updateConnect').onclick=async()=>{
    manual=true;
    editing=false;
    $('updateConfigFields').hidden=true;
    $('updateConnect').disabled=true;
    try{render(await request('connect'))}catch(e){note(e.message)}
    finally{$('updateConnect').disabled=false}
  };
  $('updateSettings').onclick=async()=>{manual=true;editing=true;$('updateConfigFields').hidden=false;show();await poll()};
  $('updateConfigure').onclick=()=>{editing=true;$('updateConfigFields').hidden=false;$('updateShare').focus()};
  $('updateSave').onclick=async()=>{try{render(await request('configure',{share_path:$('updateShare').value,auto_check:$('updateAuto').checked}));editing=false;$('updateConfigFields').hidden=true;render(await request('check'))}catch(e){note(e.message)}};
  $('updateLater').onclick=()=>{if(busy)return;manual=false;editing=false;dialog.close()};
  dialog.addEventListener('cancel',event=>{if(busy){event.preventDefault();return}manual=false;editing=false});
  $('updateInstall').onclick=async()=>{if(busy)return;$('updateInstall').disabled=true;try{render(await request('install'))}catch(e){note(e.message);await poll()}};
  // The same notification is shown once per app session; 'Để sau' never closes SoftIP.
  setTimeout(poll,1500);setInterval(poll,1200);
})();
