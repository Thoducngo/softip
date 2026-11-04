(() => {
  if(window.parent!==window)document.body.classList.add('embedded');
  if(document.body.classList.contains('softip-module')){
    document.querySelectorAll('.field,[class*="span-"]').forEach(group=>{
      const label=group.querySelector(':scope > label'),control=group.querySelector(':scope > input,:scope > textarea,:scope > select');
      if(label&&!label.htmlFor&&control?.id)label.htmlFor=control.id;
    });
    const stepbar=document.querySelector('.stepbar');
    if(stepbar){
      document.body.classList.add('filing-form');
      const panels=[...document.querySelectorAll('main > .panel')],names=['Chọn PDF','Dữ liệu đơn','Báo cáo','Xuất báo cáo'];
      const buttons=panels.map((panel,index)=>{
        const button=document.createElement('button');button.type='button';button.className='step';button.textContent=(index+1)+' · '+(names[index]||'Thông tin');
        button.addEventListener('click',()=>{panel.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});buttons.forEach(item=>{item.classList.toggle('active',item===button);if(item===button)item.setAttribute('aria-current','step');else item.removeAttribute('aria-current')})});
        return button;
      });
      stepbar.replaceChildren(...buttons);stepbar.setAttribute('role','navigation');stepbar.setAttribute('aria-label','Các phần Filing Report');
      if(buttons[0]){buttons[0].classList.add('active');buttons[0].setAttribute('aria-current','step')}
    }
    // Move the original buttons, never clone them: Workspace listeners stay attached.
    const generate=document.getElementById('generate'),openFolder=document.getElementById('openFolder');
    if(document.body.classList.contains('filing-form')&&generate&&openFolder){
      const actionbar=document.createElement('div');actionbar.className='actionbar filing-actions';
      actionbar.setAttribute('role','region');actionbar.setAttribute('aria-label','Tạo Word và mở thư mục');
      const status=document.createElement('div');status.className='status';
      const hint=document.createElement('span');hint.className='action-hint';hint.textContent='Xuất tài liệu Word';status.append(hint);
      const busy=document.getElementById('generateBusy');if(busy)status.append(busy);
      const actions=document.createElement('div');actions.className='actions';actions.append(generate,openFolder);
      actionbar.append(status,actions);document.querySelector('main').append(actionbar);
    }else if(openFolder){
      const actions=document.querySelector('.actionbar .actions');if(actions&&generate)actions.insertBefore(openFolder,generate);
    }
  }
  const themeKey='softip-reference-color-theme',tintKey='softip-glass-tint',allowed=new Set(['light','dark']);
  let storedTheme,storedTint;
  try{storedTheme=localStorage.getItem(themeKey);storedTint=localStorage.getItem(tintKey)}catch(_){}
  let theme=allowed.has(storedTheme)?storedTheme:'dark';
  let tint=storedTint!==null&&storedTint!==undefined&&Number.isFinite(Number(storedTint))?Math.max(0,Math.min(100,Number(storedTint))):38;
  const themeButton=document.getElementById('themeSwitch'),slider=document.getElementById('glassTint'),panel=document.getElementById('appearancePanel'),appearanceButton=document.getElementById('appearanceSwitch');
  function applyAppearance(){
    document.documentElement.dataset.theme=theme;
    document.documentElement.style.setProperty('--glass-alpha',String(.18+.65*tint/100));
    document.documentElement.style.setProperty('--glass-strong-alpha',String(.65+.25*tint/100));
    try{localStorage.setItem(themeKey,theme);localStorage.setItem(tintKey,String(tint))}catch(_){}
    if(themeButton){
      themeButton.setAttribute('aria-label',theme==='dark'?'Chuyển giao diện sáng':'Chuyển giao diện tối');
      themeButton.title=theme==='dark'?'Giao diện sáng':'Giao diện tối';themeButton.setAttribute('aria-pressed',String(theme==='dark'));
      themeButton.innerHTML=theme==='dark'?'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>':'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.4 13.2A8.6 8.6 0 0 1 10.8 3.6a8.6 8.6 0 1 0 9.6 9.6Z"/></svg>';
    }
    if(slider)slider.value=String(tint);
    document.getElementById('appearanceLight')?.setAttribute('aria-pressed',String(theme==='light'));
    document.getElementById('appearanceDark')?.setAttribute('aria-pressed',String(theme==='dark'));
    const value=document.getElementById('glassTintValue');if(value)value.textContent=Math.round(tint)+'%';
    document.querySelectorAll('iframe.frame').forEach(frame=>{if(frame.contentWindow)frame.contentWindow.postMessage({type:'softip-theme',theme,tint},'*')});
  }
  applyAppearance();
  themeButton?.addEventListener('click',()=>{theme=theme==='light'?'dark':'light';applyAppearance()});
  document.getElementById('appearanceLight')?.addEventListener('click',()=>{theme='light';applyAppearance()});
  document.getElementById('appearanceDark')?.addEventListener('click',()=>{theme='dark';applyAppearance()});
  slider?.addEventListener('input',()=>{tint=Number(slider.value);applyAppearance()});
  document.querySelectorAll('iframe.frame').forEach(frame=>frame.addEventListener('load',applyAppearance));
  window.addEventListener('message',event=>{
    let host;try{host=new URL(event.origin).hostname}catch(_){return}
    if(window.parent!==window&&event.source===window.parent&&['localhost','127.0.0.1'].includes(host)&&event.data?.type==='softip-theme'&&allowed.has(event.data.theme)){
      theme=event.data.theme;if(Number.isFinite(event.data.tint))tint=Math.max(0,Math.min(100,event.data.tint));applyAppearance();
    }
  });
  function closePanel(restoreFocus=false){if(!panel)return;panel.hidden=true;appearanceButton?.setAttribute('aria-expanded','false');if(restoreFocus)appearanceButton?.focus()}
  appearanceButton?.addEventListener('click',()=>{panel.hidden=!panel.hidden;appearanceButton.setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden)slider?.focus()});
  document.getElementById('closeAppearance')?.addEventListener('click',()=>closePanel(true));
  document.addEventListener('click',event=>{if(panel&&!panel.hidden&&!panel.contains(event.target)&&!appearanceButton.contains(event.target))closePanel()});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&panel&&!panel.hidden)closePanel(true)});
  window.addEventListener('blur',()=>{if(document.activeElement?.tagName==='IFRAME')closePanel()});
  const search=document.getElementById('moduleSearch');
  const normalize=text=>text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/g,'d');
  function filterModules(){let count=0;const query=normalize(search.value.trim());document.querySelectorAll('.card[data-module]').forEach(card=>{card.hidden=!normalize(card.textContent+' '+(card.dataset.keywords||'')).includes(query);if(!card.hidden)count++});document.getElementById('noMatches').hidden=count!==0;}
  search?.addEventListener('input',filterModules);
  search?.addEventListener('keydown',event=>{if(event.key==='Escape'){search.value='';filterModules()}});
})();
