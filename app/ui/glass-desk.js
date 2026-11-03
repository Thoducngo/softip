/* Shared Glass Desk presentation; original controls and export handlers are retained. */
(() => {
  if(!document.body.classList.contains('glass-desk')||!document.body.classList.contains('softip-module'))return;
  const $=id=>document.getElementById(id),editor=document.querySelector('.focus-editor'),viewer=document.querySelector('.focus-viewer');
  if(!editor||!viewer)return;
  const design=document.body.classList.contains('design-focus'),filing=!!$('application_type');
  const module=document.body.classList.contains('invitation-module')?'invitation':document.body.classList.contains('design-filing-module')?'design_filing':design?'design_granting':filing?'filing':$('grant_type')?'granting':'publication';
  document.body.classList.toggle('glass-filing',filing);
  const kind=new URLSearchParams(location.search).get('softip_kind')||(design?'industrial_design':'patent');
  const embedded=window.parent!==window;
  let parentOrigin=null;
  if(embedded){
    try{
      const referrer=new URL(location.ancestorOrigins?.[0]||document.referrer);
      if(referrer.protocol==='http:'&&['127.0.0.1','localhost'].includes(referrer.hostname))parentOrigin=referrer.origin;
    }catch(_){}
  }
  const send=(type,data)=>{if(parentOrigin)window.parent.postMessage({type,...data},parentOrigin)};
  const names={invitation:'Invitation · Mời nộp phí cấp bằng',filing:'Hồ sơ nộp đơn',publication:'Hồ sơ công bố',granting:'Hồ sơ cấp bằng',design_granting:'Hồ sơ cấp bằng kiểu dáng',design_filing:'Hồ sơ nộp đơn kiểu dáng'};
  const heading=document.createElement('h2');heading.className='glass-editor-heading';heading.textContent=names[module];editor.prepend(heading);
  viewer.querySelector('.focus-viewer-heading strong').textContent='Nguồn PDF';
  editor.querySelectorAll('.focus-form-scroll>.page').forEach(page=>page.classList.add('focus-form-panel'));
  const tabs=editor.querySelector('.focus-tabs');
  const tabButtons=[...tabs.querySelectorAll('button')].filter(button=>!button.hidden);
  const notify=()=>{const phase=Math.max(0,tabButtons.findIndex(button=>button.classList.contains('active')))+1;send('softip-glass-phase',{phase})};
  new MutationObserver(notify).observe(tabs,{subtree:true,attributes:true,attributeFilter:['class']});
  const input=$(design||filing?'pdfInput':'pdfFile'),pick=viewer.querySelector('.focus-pick-button'),source=viewer.querySelector('.focus-source');
  const fileName=$(design?'filename':filing?'fileName':'fileName')||source.querySelector('.filename,.file-name');
  const card=filing?$('drop'):source;
  const icon=document.createElement('span');icon.className='glass-pdf-icon';icon.textContent='PDF';icon.setAttribute('aria-hidden','true');
  const info=document.createElement('div');info.className='glass-file-info';
  const meta=document.createElement('small');meta.className='glass-file-meta';meta.textContent='PDF được xử lý cục bộ trên máy';
  if(fileName)info.append(fileName);info.append(meta);
  const clear=document.createElement('button');clear.type='button';clear.className='glass-clear-file';clear.textContent='×';clear.title='Bỏ PDF';clear.setAttribute('aria-label','Bỏ PDF nguồn');clear.hidden=true;
  card.classList.add('glass-file-card');card.replaceChildren(icon,info,input,pick,clear);
  const badge=viewer.querySelector('.focus-local');badge.classList.add('glass-pdf-badge');badge.textContent='Chưa có PDF';
  let selectedFile=null;
  const fileUpdate=()=>{const file=input.files?.[0];if(file){selectedFile=file;if(fileName){fileName.textContent=file.name;fileName.title=file.name}const bytes=file.size;const size=bytes>=1048576?(bytes/1048576).toFixed(1)+' MB':Math.max(1,Math.round(bytes/1024))+' KB';const stamp=new Date(file.lastModified);meta.textContent=size+' · '+stamp.toLocaleDateString('vi-VN')+' '+stamp.toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'});pick.hidden=true;clear.hidden=false;badge.textContent='Đang đọc PDF';badge.classList.remove('loaded')}else{if(fileName){fileName.textContent='Chọn PDF để bắt đầu';fileName.removeAttribute('title')}pick.hidden=false;clear.hidden=true}};
  input.addEventListener('change',fileUpdate);
  if(filing)card.addEventListener('drop',event=>{const file=event.dataTransfer?.files?.[0];if(file){selectedFile=file;if(fileName)fileName.title=file.name;meta.textContent=(file.size/1048576).toFixed(1)+' MB';pick.hidden=true;clear.hidden=false}});
  clear.onclick=()=>{if(!confirm('Bỏ PDF và dữ liệu đang nhập của mục này?'))return;send('softip-focus-file',{name:''});location.reload()};
  const tools=viewer.querySelector('.focus-pdf-tools'),page=document.createElement('div'),zoom=document.createElement('div');
  page.className='glass-page-controls';zoom.className='glass-zoom-controls';
  const prev=$(design?'prevPage':'focusPrev'),number=$(design?'previewPage':'focusPage'),count=$(design?'focusDesignCount':'focusPageCount'),next=$(design?'nextPage':'focusNext');
  const zoomSelect=$(design?'focusDesignZoom':'focusZoom'),out=tools.querySelector('[aria-label="Thu nhỏ PDF"]'),plus=tools.querySelector('[aria-label="Phóng to PDF"]');
  const fit=document.createElement('button');fit.type='button';fit.className='glass-fit-page';fit.setAttribute('aria-label','Vừa trang PDF');fit.title='Vừa trang PDF';fit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 6 6M7 10h6"/></svg>';
  const fitWidth=document.createElement('button');fitWidth.type='button';fitWidth.className='glass-fit-width';
  fitWidth.setAttribute('aria-label','Vừa chiều rộng PDF');fitWidth.title='Vừa chiều rộng PDF';fitWidth.textContent='↔';
  let fitMode='page';
  const syncFit=()=>{
    const fitted=zoomSelect.value==='fit';
    fit.setAttribute('aria-pressed',String(fitted&&fitMode==='page'));
    fitWidth.setAttribute('aria-pressed',String(fitted&&fitMode==='width'));
  };
  const selectFit=mode=>{
    fitMode=mode;
    if(zoomSelect.value==='fit'){fitPreview();return}
    zoomSelect.value='fit';
    zoomSelect.dispatchEvent(new Event('change',{bubbles:true}));
  };
  fit.onclick=()=>selectFit('page');fitWidth.onclick=()=>selectFit('width');
  page.append(prev,number,count,next);zoom.append(out,fit,fitWidth,plus,zoomSelect);zoomSelect.hidden=true;tools.replaceChildren(page,zoom);
  const refresh=()=>{const total=Number((count.textContent.match(/\d+/)||[])[0])||0;const busy=filing?$('parseBusy')?.classList.contains('show'):design?/^Đang đọc/.test($('status').textContent):input.disabled;if(selectedFile&&!busy&&total){const parsed=!$('generate')?.disabled;badge.textContent=parsed?'Đã đọc PDF':'Chỉ xem PDF · chưa đọc dữ liệu';badge.classList.toggle('loaded',parsed)}fit.disabled=fitWidth.disabled=zoomSelect.disabled;syncFit()};
  new MutationObserver(refresh).observe(count,{childList:true,characterData:true,subtree:true});
  if($('generate'))new MutationObserver(refresh).observe($('generate'),{attributes:true,attributeFilter:['disabled']});
  const busyNode=filing?$('parseBusy'):design?$('status'):input;
  new MutationObserver(refresh).observe(busyNode,{attributes:true,childList:true,characterData:true,subtree:true});
  const canvas=viewer.querySelector('.focus-pdf-canvas');
  function fitPreview(){
    syncFit();
    if(zoomSelect.value!=='fit'||!canvas.clientWidth)return;
    const image=canvas.querySelector('.focus-pdf-page');
    if(!image?.naturalWidth||image.hidden)return;
    const style=getComputedStyle(canvas);
    const width=canvas.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    const height=canvas.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom);
    const pageWidth=height*image.naturalWidth/image.naturalHeight;
    image.style.width=Math.max(1,Math.floor(fitMode==='width'?width:Math.min(width,pageWidth)))+'px';
    image.style.maxWidth='none';
  }
  let fitFrame=0;
  function scheduleFit(){
    if(fitFrame)return;
    fitFrame=requestAnimationFrame(()=>{fitFrame=0;fitPreview()});
  }
  new MutationObserver(scheduleFit).observe(canvas,{childList:true});
  new ResizeObserver(scheduleFit).observe(canvas);
  canvas.addEventListener('load',scheduleFit,true);
  for(const button of [out,plus])button.addEventListener('click',scheduleFit);
  zoomSelect.addEventListener('change',scheduleFit);
  if(filing){
    const grid=editor.querySelector('.focus-form-panel .grid'),anchor=grid?.querySelector('.section-title');
    const group=id=>$(id)?.closest('[class*="span-"]');
    if(anchor){
      anchor.textContent='Thông tin đơn';let previous=anchor;
      for(const id of ['application_no','filing_date','application_type','title_vn','title_en']){const field=group(id);if(field){previous.after(field);previous=field;if(id==='application_type')field.classList.add('glass-type-field')}}
      const section=document.createElement('div');section.className='section-title';section.textContent='Nội dung hồ sơ';previous.after(section);previous=section;
      for(const id of ['applicant_name','inventor_name']){const field=group(id);if(field){previous.after(field);previous=field;field.classList.remove('focus-wide')}}
      // Recipient selection belongs with its name, address and contact fields in Report.
      // Keep the original select and change listener together in that panel.
      for(const [id,label] of [['application_no','Số đơn'],['filing_date','Ngày nộp đơn'],['title_vn','Tên tiếng Việt'],['title_en','Tên tiếng Anh'],['applicant_name','Chủ đơn'],['inventor_name','Tác giả']]){const field=group(id);const caption=field?.querySelector('label');if(caption)caption.textContent=label}
      const date=$('filing_date'),dateWrap=document.createElement('div');dateWrap.className='glass-date-field';date.before(dateWrap);dateWrap.append(date);
      const datePicker=document.createElement('input');datePicker.type='date';datePicker.className='glass-native-date';datePicker.tabIndex=-1;datePicker.setAttribute('aria-hidden','true');
      const calendar=document.createElement('button');calendar.type='button';calendar.className='glass-calendar';calendar.title='Chọn ngày nộp đơn';calendar.setAttribute('aria-label','Chọn ngày nộp đơn');calendar.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="16" rx="2"/><path d="M8 3v4M16 3v4M4 10h16M8 14h2M14 14h2"/></svg>';
      calendar.onclick=()=>{const parts=date.value.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);datePicker.value=parts?parts[3]+'-'+parts[2]+'-'+parts[1]:'';if(datePicker.showPicker)datePicker.showPicker();else datePicker.click()};
      datePicker.onchange=()=>{if(!datePicker.value)return;const parts=datePicker.value.split('-');date.value=parts[2]+'/'+parts[1]+'/'+parts[0];date.dispatchEvent(new Event('input',{bubbles:true}));date.dispatchEvent(new Event('change',{bubbles:true}))};dateWrap.append(calendar,datePicker);
    }
  }
  const typeSelect=design?null:$(filing?'application_type':module==='granting'?'grant_type':'publication_type');
  const values=filing?{patent:'Patent',utility_solution:'Utility Solution',industrial_design:'industrial_design'}:module==='granting'?{patent:'invention',utility_solution:'utility_solution',industrial_design:'industrial_design'}:{patent:'patent',utility_solution:'utility_solution',industrial_design:'industrial_design'};
  if(embedded&&typeSelect){
    if(![...typeSelect.options].some(option=>option.value===values.industrial_design)){const option=document.createElement('option');option.value=values.industrial_design;option.textContent='Kiểu dáng công nghiệp';typeSelect.append(option)}
    let switching=false;typeSelect.addEventListener('change',()=>{if(switching)return;const chosen=Object.keys(values).find(key=>values[key]===typeSelect.value);if(chosen&&chosen!==kind){send('softip-glass-kind',{kind:chosen});switching=true;typeSelect.value=values[kind];typeSelect.dispatchEvent(new Event('change',{bubbles:true}));switching=false}});
  }
  if(design&&embedded){const wrap=document.createElement('div');wrap.className='field glass-design-kind';const label=document.createElement('label');label.textContent='Loại hồ sơ';label.htmlFor='glassDesignKind';const select=document.createElement('select');select.id='glassDesignKind';for(const [value,text] of [['patent','Sáng chế'],['utility_solution','Giải pháp hữu ích'],['industrial_design','Kiểu dáng công nghiệp']]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option)}select.value='industrial_design';select.onchange=()=>{send('softip-glass-kind',{kind:select.value});select.value='industrial_design'};wrap.append(label,select);$('data').prepend(wrap)}
  const status=editor.querySelector('#status'),busy=editor.querySelector('#generateBusy');
  if(status){const runtime=document.createElement('div');runtime.className='glass-runtime-status';runtime.append(status);editor.querySelector('.focus-messages').append(runtime);const show=()=>{runtime.hidden=!status.classList.contains('error')&&!/Đang|[Ll]ỗi|[Đđ]ã (xuất|tạo)/.test(status.textContent)};new MutationObserver(show).observe(status,{attributes:true,childList:true,characterData:true,subtree:true});show()}
  if(busy)editor.querySelector('.focus-messages').append(busy);
  window.addEventListener('message',event=>{
    if(!parentOrigin||event.source!==window.parent||event.origin!==parentOrigin)return;
    if(event.data?.type==='softip-glass-pdf'&&event.data.file instanceof File){
      if(window.softipCanReplaceSource?.()===false)return;
      const transfer=new DataTransfer();transfer.items.add(event.data.file);input.files=transfer.files;
      input.dispatchEvent(new Event('change',{bubbles:true}));return;
    }
    if(event.data?.type!=='softip-glass-command')return;
    const phase=event.data.phase;
    if(!Number.isInteger(phase)||phase<0||phase>3||
       (event.data.focusSource!==undefined&&typeof event.data.focusSource!=='boolean'))return;
    if(phase===0){
      if(event.data.focusSource){
        if(viewer.hidden)editor.querySelector('.glass-pdf-toggle')?.click();
        card.tabIndex=-1;card.focus();
      }else{pick.click();pick.focus()}
      return;
    }
    const button=tabButtons[phase-1];
    if(!button||button.disabled)return;
    const alreadyActive=button.classList.contains('active');
    button.click();
    if(alreadyActive)notify();
  });
  fileUpdate();refresh();notify();
  send('softip-glass-ready',{});
})();
