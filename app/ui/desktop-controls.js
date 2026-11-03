/* Bind traffic-light buttons only to the dedicated SoftIP desktop window. */
(() => {
  const token=new URLSearchParams(location.search).get('desktop_token');
  const minimize=document.getElementById('windowMinimize'),maximize=document.getElementById('windowMaximize');
  const notice=document.getElementById('windowNotice');
  if(!minimize||!maximize)return;
  const controls=[minimize,maximize];controls.forEach(button=>button.disabled=true);
  const call=async action=>{const response=await fetch('/api/window',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,token})});const result=await response.json();if(!response.ok)throw new Error(result.error||'Không điều khiển được cửa sổ.');return result};
  const act=async action=>{try{const state=await call(action);maximize.setAttribute('aria-pressed',String(state.maximized));notice.textContent=''}catch(error){notice.textContent=error.message}};
  minimize.onclick=()=>act('minimize');maximize.onclick=()=>act('toggle-maximize');
  document.querySelector('.mac-titlebar').addEventListener('pointerdown',event=>{if(token&&event.button===0&&!event.target.closest('button'))act('drag')});
  if(!token){controls.forEach(button=>button.title='Mở SoftIP bằng file EXE để sử dụng nút cửa sổ');return}
  document.title='SoftIP — '+token;
  let attempts=0;
  const attach=async()=>{try{const state=await call('attach');if(!state.ready)throw new Error('Đang mở cửa sổ SoftIP…');document.title='SoftIP · Glass Desk';controls.forEach(button=>button.disabled=false)}catch(error){if(++attempts<30)setTimeout(attach,150);else{document.title='SoftIP · Glass Desk';notice.textContent='Chưa kết nối được nút cửa sổ.'}}};
  attach();
})();
