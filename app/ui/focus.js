(() => {
  if (!document.body.classList.contains('softip-module')) return;
  const embedded = window.parent !== window;
  document.body.classList.toggle('embedded', embedded);
  const main = document.querySelector('main');
  if (!main) return;
  const filing = !!document.getElementById('pdfInput');
  const input = document.getElementById(filing ? 'pdfInput' : 'pdfFile');
  if (!input) return;
  const moduleName = document.body.classList.contains('invitation-module') ? 'invitation' : document.body.classList.contains('design-filing-module') ? 'design_filing' : filing ? 'filing' : document.getElementById('grant_type') ? 'granting' : 'publication';
  // Each menu entry has its own iframe and starts with the selected case type.
  const routeKind=new URLSearchParams(location.search).get('softip_kind');
  const kindValues={invitation:{patent:'patent',utility_solution:'utility_solution',industrial_design:'industrial_design'},filing:{patent:'Patent',utility_solution:'Utility Solution'},publication:{patent:'patent',utility_solution:'utility_solution',industrial_design:'industrial_design'},granting:{patent:'invention',utility_solution:'utility_solution'}};
  const kindSelect=document.getElementById({invitation:'publication_type',filing:'application_type',publication:'publication_type',granting:'grant_type'}[moduleName]);
  const preset=kindValues[moduleName]?.[routeKind];
  if(kindSelect&&preset){kindSelect.value=preset;kindSelect.dispatchEvent(new Event('change',{bubbles:true}))}
  if(filing){
    const dataGrid=main.querySelectorAll(':scope > .panel')[1]?.querySelector('.grid');
    if(dataGrid){
      const anchor=dataGrid.querySelector('.section-title');
      let previous=anchor;
      for(const id of ['application_no','filing_date','application_type','or_ref','title_vn','title_en','applicant_name','applicant_address']){
        const group=document.getElementById(id)?.closest('[class*="span-"]');
        if(group){if(['title_vn','title_en','applicant_name','applicant_address'].includes(id))group.classList.add('focus-wide');previous.after(group);previous=group}
      }
      const details=document.createElement('details');details.className='focus-extra-fields';
      details.innerHTML='<summary>Thông tin PCT và tùy chọn nộp đơn</summary><div class="grid"></div>';
      const more=details.querySelector('.grid');
      for(const id of ['pct_application_no','pct_filing_date','pct_publication_no','pct_publication_date']){const group=document.getElementById(id)?.closest('[class*="span-"]');if(group)more.append(group)}
      const flags=dataGrid.querySelector('.flags');if(flags)more.append(flags);
      previous.after(details);
      dataGrid.querySelector('.section-title.first').textContent='Thông tin đơn';
    }
  }
  const titles = {invitation:'Invitation · Mời nộp phí cấp bằng',filing:'Hồ sơ nộp đơn', publication:'Hồ sơ công bố', granting:'Hồ sơ cấp bằng',design_filing:'Filing kiểu dáng công nghiệp'};
  const icon = (paths) => '<svg viewBox="0 0 24 24" aria-hidden="true">' + paths + '</svg>';
  const chevron = '<path d="m15 5-7 7 7 7"/>';
  const workbench = document.createElement('div'); workbench.className='focus-workbench';
  const viewer = document.createElement('section'); viewer.className='focus-viewer'; viewer.setAttribute('aria-label','Xem PDF nguồn');
  main.append(workbench);workbench.append(viewer);
  viewer.innerHTML = '<div class="focus-viewer-heading"><strong>PDF nguồn</strong><span class="focus-local"><i></i>Trên máy</span></div>';
  const source = filing ? main.querySelector(':scope > .panel') : main.querySelector('.source,.source-card');
  if (!source) return;
  source.classList.add('focus-source');
  const typeControl = source.querySelector('.type-control');
  const pickLabel=filing?source.querySelector('label[for="pdfInput"]'):input.closest('label');
  const pickButton=document.createElement('button');pickButton.type='button';pickButton.className='focus-pick-button';pickButton.textContent='Chọn PDF…';pickButton.setAttribute('aria-label','Chọn PDF nguồn');
  pickButton.addEventListener('click',()=>input.click());
  if(pickLabel){pickLabel.before(input,pickButton);pickLabel.remove()}
  viewer.append(source);
  const tools = document.createElement('div'); tools.className='focus-pdf-tools';
  tools.innerHTML = '<button type="button" id="focusPrev" aria-label="Trang PDF trước">'+icon(chevron)+'</button><label class="focus-page-label"><span class="sr-only">Trang PDF</span><input id="focusPage" type="number" min="1" value="1" aria-label="Trang PDF"></label><span id="focusPageCount">/ 0</span><button type="button" id="focusNext" aria-label="Trang PDF tiếp theo">'+icon('<path d="m9 5 7 7-7 7"/>')+'</button><span class="focus-tool-divider"></span><button type="button" id="focusZoomOut" aria-label="Thu nhỏ PDF">'+icon('<path d="M5 12h14"/>')+'</button><select id="focusZoom" aria-label="Mức phóng PDF"><option value="fit">Vừa trang</option><option value="100">100%</option><option value="125">125%</option><option value="150">150%</option><option value="175">175%</option><option value="200">200%</option></select><button type="button" id="focusZoomIn" aria-label="Phóng to PDF">'+icon('<path d="M5 12h14M12 5v14"/>')+'</button>';
  viewer.append(tools);
  const pdfBody = document.createElement('div'); pdfBody.className='focus-pdf-body';
  const thumbnails = document.createElement('div'); thumbnails.className='focus-thumbnails'; thumbnails.setAttribute('aria-label','Các trang PDF');
  const canvas = document.createElement('div'); canvas.className='focus-pdf-canvas'; canvas.tabIndex=0; canvas.setAttribute('aria-label','Nội dung PDF');
  canvas.innerHTML='<div class="focus-pdf-empty">'+icon('<path d="M14 3H6v18h12V8ZM14 3v6h5M8 13h7M8 17h5"/>')+'<strong>Xem và đối chiếu PDF</strong><p>Chọn tệp PDF ở phía trên.<br>Nội dung sẽ hiển thị tại đây.</p></div>';
  pdfBody.append(thumbnails,canvas); viewer.append(pdfBody);
  const editor=document.createElement('section'); editor.className='focus-editor';editor.setAttribute('aria-label','Dữ liệu và báo cáo');
  const tabs=document.createElement('nav'); tabs.className='focus-tabs'; tabs.setAttribute('aria-label','Các phần hồ sơ');
  const messages=document.createElement('div'); messages.className='focus-messages'; messages.setAttribute('aria-live','polite');
  const scroll=document.createElement('div');scroll.className='focus-form-scroll';
  workbench.append(editor);editor.append(tabs,messages,scroll);
  let actionbar, showOutput;
  if(filing){
    const panels=[...main.querySelectorAll(':scope > .panel')];
    const names=['Dữ liệu đơn','Báo cáo','Xuất báo cáo'];
    const selectedPanels=panels.slice(0); // Source was moved out before collecting.
    const choose=index=>{selectedPanels.forEach((panel,i)=>panel.hidden=i!==index);tabs.querySelectorAll('button').forEach((button,i)=>{button.classList.toggle('active',i===index);i===index?button.setAttribute('aria-current','page'):button.removeAttribute('aria-current')});scroll.scrollTop=0};
    selectedPanels.forEach((panel,index)=>{panel.classList.add('focus-form-panel');scroll.append(panel);const button=document.createElement('button');button.type='button';button.textContent=names[index];button.addEventListener('click',()=>choose(index));tabs.append(button)});
    choose(0);showOutput=()=>choose(2);
    const alerts=document.getElementById('alerts');if(alerts)messages.append(alerts);
    const parseBusy=document.getElementById('parseBusy');if(parseBusy)messages.append(parseBusy);
    actionbar=document.createElement('div');actionbar.className='actionbar focus-actionbar';
    const state=document.createElement('div');state.className='focus-action-status';state.innerHTML='<span class="focus-ready">Sẵn sàng tạo file Word</span>';
    const busy=document.getElementById('generateBusy');if(busy)state.append(busy);
    const actions=document.createElement('div');actions.className='actions';
    const generate=document.getElementById('generate'),openFolder=document.getElementById('openFolder');
    generate.textContent='Tạo 02 file Word';generate.title='Tạo Application as filed và Report on filing';
    actions.append(openFolder,generate);actionbar.append(state,actions);
    const path=document.getElementById('output_dir');if(path){path.setAttribute('aria-label','Thư mục lưu kết quả');path.before(Object.assign(document.createElement('label'),{htmlFor:'output_dir',textContent:'Thư mục lưu kết quả'}))}
    const result=document.getElementById('results');if(result)new MutationObserver(()=>{if(result.querySelector('a'))showOutput()}).observe(result,{childList:true,subtree:true});
  }else{
    const nativeTabs=main.querySelector('.tabs');
    const buttons=[...nativeTabs.querySelectorAll('.tab')];
    buttons.forEach((button,index)=>{button.textContent=['Dữ liệu đơn','Báo cáo','Xuất báo cáo'][index];tabs.append(button);button.addEventListener('click',()=>{scroll.scrollTop=0;buttons.forEach(other=>{other===button?other.setAttribute('aria-current','page'):other.removeAttribute('aria-current')})})});
    buttons[0]?.setAttribute('aria-current','page');
    const panel=main.querySelector(':scope > .panel');if(panel){panel.classList.add('focus-form-panel');scroll.append(panel)}
    actionbar=main.querySelector('.actionbar');actionbar.classList.add('focus-actionbar');
    const openFolder=document.getElementById('openFolder');
    if(openFolder)actionbar.querySelector('.actions').insertBefore(openFolder,document.getElementById('generate'));
    showOutput=()=>buttons[2]?.click();
    if(typeControl){typeControl.classList.add('focus-publication-type');document.getElementById('publication')?.prepend(typeControl)}
    if(moduleName==='granting'){
      const slot=document.createElement('span');slot.className='focus-folder-slot';
      const placeholder=document.createElement('button');placeholder.type='button';placeholder.className='secondary';placeholder.textContent='Mở thư mục';placeholder.disabled=true;placeholder.title='Có thể mở thư mục sau khi xuất Word';slot.append(placeholder);
      actionbar.querySelector('.actions').prepend(slot);
      const resultLinks=document.getElementById('resultLinks');
      new MutationObserver(()=>{const nativeButton=resultLinks.querySelector('button');if(nativeButton){nativeButton.textContent='Mở thư mục';slot.replaceChildren(nativeButton)}}).observe(resultLinks,{childList:true});
    }
  }
  editor.append(tabs,messages,scroll,actionbar);workbench.append(viewer,editor);
  for(const id of ['title_vn','title_en'])document.getElementById(id)?.closest('.field')?.classList.add('full');
  main.replaceChildren(workbench);
  if(!embedded){const titlebar=document.createElement('div');titlebar.className='focus-standalone-header';titlebar.innerHTML='<strong>SoftIP</strong><span>'+titles[moduleName]+'</span><small>design by Thod.Ngo</small>';main.before(titlebar)}
  document.querySelectorAll('.field,[class*="span-"]').forEach(group=>{const label=group.querySelector(':scope > label'),control=group.querySelector(':scope > input,:scope > textarea,:scope > select');if(label&&!label.htmlFor&&control?.id)label.htmlFor=control.id});
  const doc=document, byId=id=>doc.getElementById(id);
  let token='',pageCount=0,page=1,zoom='fit',requestId=0,pendingFile=null,fileGeneration=0;
  function announceFile(name){if(embedded)window.parent.postMessage({type:'softip-focus-file',name},'*')}
  function updateTools(){byId('focusPage').value=String(page);byId('focusPage').max=String(pageCount||1);byId('focusPageCount').textContent='/ '+pageCount;byId('focusZoom').value=zoom;byId('focusPrev').disabled=!token||page<=1;byId('focusNext').disabled=!token||page>=pageCount;['focusPage','focusZoom','focusZoomOut','focusZoomIn'].forEach(id=>byId(id).disabled=!token)}
  function imageUrl(number,width){return '/api/focus-page?token='+encodeURIComponent(token)+'&page='+number+'&width='+width}
  function showPage(number){
    if(!token)return;page=Math.max(1,Math.min(pageCount,Math.trunc(Number(number))||1));const current=++requestId;updateTools();
    thumbnails.querySelectorAll('button').forEach(button=>{const active=Number(button.dataset.page)===page;button.classList.toggle('active',active);active?button.setAttribute('aria-current','page'):button.removeAttribute('aria-current')});
    const image=document.createElement('img');image.className='focus-pdf-page';image.alt='PDF nguồn — trang '+page;image.draggable=false;
    image.style.width=zoom==='fit'?'100%':zoom+'%';image.style.maxWidth=zoom==='fit'?'100%':'none';
    const spinner=document.createElement('p');spinner.className='focus-render-status';spinner.textContent='Đang hiển thị trang '+page+'…';canvas.replaceChildren(spinner);
    image.onload=()=>{if(current!==requestId)return;canvas.replaceChildren(image);canvas.scrollTop=0;canvas.scrollLeft=0};
    image.onerror=()=>{if(current!==requestId)return;spinner.textContent='Không hiển thị được trang PDF. Anh chọn lại file để tải bản xem.'};
    image.src=imageUrl(page,Math.min(1800,Math.max(1000,Math.round(canvas.clientWidth*(zoom==='fit'?1.7:Number(zoom)/100)))));
  }
  function buildThumbnails(){
    thumbnails.replaceChildren();
    for(let number=1;number<=pageCount;number++){
      const button=document.createElement('button');button.type='button';button.dataset.page=String(number);button.setAttribute('aria-label','Xem trang '+number);
      const img=document.createElement('img');img.alt='Trang '+number;img.loading='lazy';img.src=imageUrl(number,112);
      const caption=document.createElement('span');caption.textContent=String(number);button.append(img,caption);button.addEventListener('click',()=>showPage(number));thumbnails.append(button);
    }
  }
  function isParsing(){return moduleName==='filing'?byId('parseBusy')?.classList.contains('show'):byId('pdfFile').disabled}
  async function loadPreview(file,generation){
    if(!file||generation!==fileGeneration)return;
    if(isParsing()){pendingFile={file,generation};return}
    pendingFile=null;const notice=document.createElement('div');notice.className='focus-pdf-empty';notice.textContent='Đang mở PDF nguồn…';canvas.replaceChildren(notice);
    try{
      const response=await fetch('/api/focus-preview',{method:'POST',headers:{'Content-Type':'application/pdf'},body:file});const data=await response.json();
      if(generation!==fileGeneration)return;if(!response.ok)throw new Error(data.error||'Không mở được PDF.');
      token=data.token;pageCount=data.pages;page=1;zoom='fit';buildThumbnails();showPage(1);
    }catch(error){if(generation===fileGeneration){notice.textContent=error.message;updateTools()}}
  }
  function picked(file){if(!file||!file.name.toLowerCase().endsWith('.pdf'))return;fileGeneration++;token='';pageCount=0;page=1;requestId++;thumbnails.replaceChildren();updateTools();announceFile(file.name);const item={file,generation:fileGeneration};pendingFile=item;canvas.innerHTML='<div class="focus-pdf-empty"><strong>Đang đọc PDF</strong><p>Bản xem sẽ hiển thị sau khi nhận dạng xong.</p></div>';queueMicrotask(()=>loadPreview(item.file,item.generation))}
  input.addEventListener('change',()=>picked(input.files[0]));
  if(filing){byId('drop')?.addEventListener('drop',event=>picked(event.dataTransfer.files[0]))}
  const parsingTarget=filing?byId('parseBusy'):input;
  new MutationObserver(()=>{if(pendingFile&&!isParsing())loadPreview(pendingFile.file,pendingFile.generation)}).observe(parsingTarget,{attributes:true,attributeFilter:filing?['class']:['disabled']});
  byId('focusPrev').addEventListener('click',()=>showPage(page-1));byId('focusNext').addEventListener('click',()=>showPage(page+1));
  byId('focusPage').addEventListener('change',event=>showPage(event.target.value));byId('focusPage').addEventListener('keydown',event=>{if(event.key==='Enter')showPage(event.target.value)});
  byId('focusZoom').addEventListener('change',event=>{zoom=event.target.value;showPage(page)});
  function changeZoom(delta){const value=zoom==='fit'?100:Number(zoom);zoom=String(Math.max(100,Math.min(200,value+delta)));showPage(page)}
  byId('focusZoomOut').addEventListener('click',()=>changeZoom(-25));byId('focusZoomIn').addEventListener('click',()=>changeZoom(25));
  updateTools();
})();
