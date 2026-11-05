(() => {
  if(!document.body.matches('.softip-module.glass-desk'))return;
  const $=id=>document.getElementById(id),work=document.querySelector('.focus-workbench'),viewer=document.querySelector('.focus-viewer'),editor=document.querySelector('.focus-editor');
  if(!work||!viewer||!editor)return;
  const design=document.body.classList.contains('design-focus'),filing=!!$('application_type');
  const input=$(design||filing?'pdfInput':'pdfFile'),badge=viewer.querySelector('.glass-pdf-badge');
  // Fee/document ticks remain in the form for parsing and Word export only.
  // Their visibility is independent of the optional empty-field toggle.
  if(filing){
    const flags=$('filing_fee_selected')?.closest('.flags');
    if(flags){flags.classList.add('glass-internal-flags');const caption=flags.previousElementSibling;if(caption?.classList.contains('section-title'))caption.classList.add('glass-internal-flags')}
  }
  const generate=$('generate');
  const rename=()=>{if(generate&&!/^Đang/.test(generate.textContent)&&generate.textContent!=='Xuất báo cáo'){generate.textContent='Xuất báo cáo';generate.title='Xuất báo cáo và bản dịch tiếng Anh'}};
  rename();if(generate)new MutationObserver(rename).observe(generate,{childList:true,subtree:true,characterData:true});

  // A real separator supports pointer, touch, and keyboard resizing.
  const separator=document.createElement('div');separator.className='glass-pane-resizer';separator.tabIndex=0;separator.role='separator';
  separator.setAttribute('aria-label','Độ rộng vùng Nguồn PDF');separator.setAttribute('aria-orientation','vertical');separator.title='Kéo hoặc dùng phím mũi tên · Nhấp đúp hoặc Home để đặt lại';
  viewer.after(separator);work.classList.add('glass-resizable');
  const header=document.createElement('div');header.className='glass-editor-top';
  const heading=editor.querySelector('.glass-editor-heading');
  heading.before(header);
  const togglePdf=document.createElement('button');togglePdf.type='button';togglePdf.className='glass-pdf-toggle';
  togglePdf.textContent='Thu gọn PDF';togglePdf.setAttribute('aria-expanded','true');
  header.append(heading,togglePdf);
  let ratio=null,drag=null,resizeFrame=0,renderedWidth,renderedTotal;
  const min=220;
  const maxWidth=total=>Math.max(min,Math.min(total*.65,total-370));
  separator.setAttribute('aria-valuemin',String(min));
  function renderWidth(){
    if(!separator.getClientRects().length)return;
    const total=work.clientWidth;
    if(!total)return;
    const max=maxWidth(total);
    const pixels=Math.round(Math.max(min,Math.min(max,total*(ratio??.32))));
    if(pixels!==renderedWidth){
      work.style.setProperty('--glass-pdf-width',pixels+'px');
      separator.setAttribute('aria-valuenow',String(pixels));
      renderedWidth=pixels;
    }else if(total===renderedTotal)return;
    separator.setAttribute('aria-valuemax',String(Math.round(max)));
    separator.setAttribute('aria-valuetext',Math.round(100*pixels/total)+'% vùng làm việc');
    renderedTotal=total;
  }
  function setWidth(pixels){
    const total=work.clientWidth;
    if(!total)return;
    ratio=Math.max(min,Math.min(maxWidth(total),pixels))/total;
    renderWidth();
  }
  function applyDrag(){
    resizeFrame=0;
    if(drag?.pending===undefined)return;
    const width=drag.pending;
    delete drag.pending;
    setWidth(width);
  }
  togglePdf.onclick=()=>{
    const collapsed=work.classList.toggle('glass-pdf-collapsed');
    viewer.hidden=collapsed;separator.hidden=collapsed;
    togglePdf.textContent=collapsed?'Hiện PDF':'Thu gọn PDF';
    togglePdf.setAttribute('aria-expanded',String(!collapsed));
    if(!collapsed)renderWidth();
  };
  separator.addEventListener('pointerdown',event=>{if(event.button!==0||!event.isPrimary)return;event.preventDefault();separator.focus();drag={id:event.pointerId,x:event.clientX,width:viewer.getBoundingClientRect().width};separator.setPointerCapture(event.pointerId);separator.classList.add('dragging');document.body.classList.add('glass-pane-dragging')});
  separator.addEventListener('pointermove',event=>{
    if(drag?.id!==event.pointerId)return;
    drag.pending=drag.width+event.clientX-drag.x;
    if(!resizeFrame)resizeFrame=requestAnimationFrame(applyDrag);
  });
  const stop=event=>{
    if(drag?.id!==event.pointerId)return;
    if(resizeFrame){cancelAnimationFrame(resizeFrame);applyDrag()}
    drag=null;separator.classList.remove('dragging');document.body.classList.remove('glass-pane-dragging');
  };
  separator.addEventListener('pointerup',stop);separator.addEventListener('pointercancel',stop);separator.addEventListener('lostpointercapture',stop);
  const reset=()=>{ratio=null;renderWidth()};
  separator.ondblclick=reset;
  separator.onkeydown=event=>{if(event.key==='Home'){event.preventDefault();reset()}else if(['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();setWidth(viewer.getBoundingClientRect().width+(event.key==='ArrowRight'?24:-24))}};
  new ResizeObserver(renderWidth).observe(work);
  renderWidth();

  // Fold only PDF data controls. Report recipients, review checks and output settings stay editable.
  const dataPanel=design?$('data'):filing?editor.querySelector('.focus-form-panel'):$('publication')||$('patent');
  const tools=document.createElement('div');tools.className='glass-compact-tools';tools.hidden=true;
  const summary=document.createElement('span'),toggle=document.createElement('button');toggle.type='button';toggle.textContent='Hiện tất cả';toggle.setAttribute('aria-expanded','false');tools.append(summary,toggle);dataPanel?.prepend(tools);
  let folded=[],showAll=false,parseGeneration=0,completedGeneration=-1;
  const controls=node=>[...node.querySelectorAll('input:not([type="hidden"]),textarea,select')].filter(el=>!el.classList.contains('glass-native-date'));
  const nonempty=el=>['checkbox','radio'].includes(el.type)?el.checked:String(el.value??'').trim()!=='';
  const reveal=node=>{node?.removeAttribute('data-glass-empty-hidden');for(let p=node?.parentElement;p&&p!==dataPanel;p=p.parentElement)p.removeAttribute('data-glass-empty-hidden')};
  const renderFold=()=>{folded=folded.filter(el=>{if(controls(el).some(nonempty)){reveal(el);return false}return true});for(const el of folded)el.toggleAttribute('data-glass-empty-hidden',!showAll);const count=folded.length;tools.hidden=!count;summary.textContent=showAll?'Đang hiện tất cả các trường':`Đã ẩn ${count} nhóm thông tin trống`;toggle.textContent=showAll?'Ẩn ô trống':'Hiện tất cả';toggle.setAttribute('aria-expanded',String(showAll))};
  const fold=()=>{if(!dataPanel)return;for(const el of folded)el.removeAttribute('data-glass-empty-hidden');folded=[];showAll=false;
    const candidates=[...dataPanel.querySelectorAll('.field,[class*="span-"],.flag,.author')];
      for(const node of candidates){if(node.closest('.grant-annex,.publication-design-images')||node===tools||node.contains(tools)||node.closest('.glass-internal-flags'))continue;const fields=controls(node);if(!fields.length)continue;
      if(fields.some(el=>['application_type','grant_type','publication_type','glassDesignKind','layout','recipient_profile','title_en','abstract_en'].includes(el.id)))continue;
      if(fields.some(el=>el.type==='file'||el.id.startsWith('recipient_')))continue;
      if(!fields.some(nonempty)&&!node.querySelector('button'))folded.push(node);
    }
    // Suppress empty section labels as well, without affecting any values.
      for(const title of dataPanel.querySelectorAll('.section-title')){if(title.closest('.grant-annex,.publication-design-images'))continue;let sibling=title.nextElementSibling,fields=[];while(sibling&&!sibling.classList.contains('section-title')){fields.push(...controls(sibling));sibling=sibling.nextElementSibling}if(fields.length&&!fields.some(nonempty)&&!fields.some(el=>el.id==='title_en'))folded.push(title)}
    renderFold();
  };
  toggle.onclick=()=>{showAll=!showAll;renderFold()};
  generate?.addEventListener('click',()=>{if(folded.length){showAll=true;renderFold()}},true);

  // The proposal never replaces source English or a title the user has edited.
  const vn=$('title_vn'),en=$('title_en');let lastAuto='',requestSerial=0,timer=null;
  const note=document.createElement('small');note.className='glass-title-note';note.hidden=true;en?.after(note);
  const approve=document.createElement('button');approve.type='button';approve.className='secondary';
  approve.textContent='Đã kiểm tra tên, gợi ý tiếng Anh';approve.hidden=true;note.after(approve);
  const propose=async()=>{const title=vn?.value.trim();if(!title||!en)return;if(en.value.trim()&&en.value!==lastAuto)return;
    if(vn.dataset.ocrTitleReview==='true'){
      note.hidden=false;note.dataset.state='review';note.textContent='Anh đối chiếu tên tiếng Việt với PDF trước khi gợi ý.';
      approve.hidden=false;return;
    }
    const serial=++requestSerial,generation=parseGeneration,existing=en.value;note.hidden=false;note.dataset.state='busy';note.textContent='Đang đề xuất tên tiếng Anh trên máy…';
    try{const res=await fetch('/api/title-suggestion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title_vn:title})});const body=await res.json();
      if(serial!==requestSerial||generation!==parseGeneration||title!==vn.value.trim()||en.value!==existing)return;
      if(!res.ok)throw Error(body.error||'Chưa đề xuất được tên tiếng Anh.');
      en.value=body.title_en;lastAuto=en.value;reveal(en.closest('.field,[class*="span-"]'));en.dispatchEvent(new Event('input',{bubbles:true}));en.dispatchEvent(new Event('change',{bubbles:true}));
      note.dataset.state='suggested';note.textContent='Đề xuất tiếng Anh · Anh kiểm tra thuật ngữ trước khi xuất.';
      // Clear only the now-resolved English-title warning, retaining all other parser warnings.
      for(const warning of document.querySelectorAll('#alerts li,#warnings li,#warnings>div,#warnings>p'))if(/(nhập|bổ sung|chưa.*(có|được))[^.]*tên[^.]*tiếng [Aa]nh/.test(warning.textContent))warning.hidden=true;
      for(const box of document.querySelectorAll('#alerts,#parseWarning,#warnings'))if([...box.children].every(el=>el.tagName==='BR')){const lines=box.innerText.split(/\n/),remaining=lines.filter(line=>!/(nhập|bổ sung|chưa.*(có|được))[^.]*tên[^.]*tiếng [Aa]nh/.test(line));if(remaining.length!==lines.length){box.replaceChildren(...remaining.flatMap((line,i)=>i?[document.createElement('br'),document.createTextNode(line)]:[document.createTextNode(line)]));if(!box.textContent.trim())box.classList.remove('show')}}
    }catch(error){if(serial===requestSerial&&generation===parseGeneration){note.dataset.state='error';note.textContent='Chưa đề xuất được tên. Anh có thể nhập tiếng Anh trực tiếp.'}}
  };
  approve.onclick=()=>{delete vn.dataset.ocrTitleReview;approve.hidden=true;propose()};
  vn?.addEventListener('input',()=>{clearTimeout(timer);++requestSerial;timer=setTimeout(propose,650)});
  en?.addEventListener('input',event=>{if(event.isTrusted){++requestSerial;lastAuto='';note.hidden=true;approve.hidden=true}});
  const resetParse=()=>{parseGeneration++;requestSerial++;lastAuto='';note.hidden=true;approve.hidden=true;if(vn)delete vn.dataset.ocrTitleReview;for(const el of folded)el.removeAttribute('data-glass-empty-hidden');folded=[];tools.hidden=true};
  input?.addEventListener('change',resetParse);viewer.querySelector('.glass-file-card')?.addEventListener('drop',resetParse);
  const afterRead=()=>{if(!badge?.classList.contains('loaded')||completedGeneration===parseGeneration)return;completedGeneration=parseGeneration;fold();propose()};
  if(badge)new MutationObserver(afterRead).observe(badge,{attributes:true,childList:true,characterData:true,subtree:true});afterRead();
})();
