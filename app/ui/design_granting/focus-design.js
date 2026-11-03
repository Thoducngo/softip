/* Focus Split presentation adapter. Move existing controls; keep their handlers. */
(() => {
  const byId=id=>document.getElementById(id);
  const main=document.querySelector('main');
  const editor=main.querySelector('.workspace');
  const viewer=main.querySelector('aside');
  const tabs=editor.querySelector('nav');
  const actionbar=document.querySelector('body>footer');
  main.classList.add('focus-workbench');editor.classList.add('focus-editor');
  viewer.classList.add('focus-viewer');tabs.classList.add('focus-tabs');
  const heading=document.createElement('div');heading.className='focus-viewer-heading';
  heading.innerHTML='<strong>PDF nguồn</strong><span class="focus-local"><i></i>Trên máy</span>';
  const source=document.createElement('div');source.className='focus-source';
  const choose=byId('choosePdf');choose.textContent='Chọn PDF…';choose.setAttribute('aria-label','Chọn PDF nguồn');choose.className='focus-pick-button';
  source.append(byId('filename'),choose,byId('pdfInput'));
  const oldHead=viewer.querySelector('.previewhead');
  const tools=document.createElement('div');tools.className='focus-pdf-tools';
  const count=document.createElement('span');count.id='focusDesignCount';count.textContent='/ 0';
  const number=byId('previewPage');number.className='focus-design-page-number';
  const divider=document.createElement('span');divider.className='focus-tool-divider';
  const zoomOut=document.createElement('button');zoomOut.type='button';zoomOut.textContent='−';zoomOut.setAttribute('aria-label','Thu nhỏ PDF');
  const zoom=document.createElement('select');zoom.setAttribute('aria-label','Mức phóng PDF');zoom.id='focusDesignZoom';
  zoom.innerHTML='<option value="fit">Vừa trang</option><option value="100">100%</option><option value="125">125%</option><option value="150">150%</option><option value="175">175%</option><option value="200">200%</option>';
  const zoomIn=document.createElement('button');zoomIn.type='button';zoomIn.textContent='+';zoomIn.setAttribute('aria-label','Phóng to PDF');
  tools.append(byId('prevPage'),number,count,byId('nextPage'),divider,zoomOut,zoom,zoomIn);
  const pageInfo=byId('pageInfo');pageInfo.hidden=true;
  const body=document.createElement('div');body.className='focus-pdf-body';
  const thumbnails=document.createElement('div');thumbnails.className='focus-thumbnails';thumbnails.setAttribute('aria-label','Các trang PDF');
  const canvas=viewer.querySelector('.previewbody');canvas.classList.add('focus-pdf-canvas');canvas.tabIndex=0;canvas.setAttribute('aria-label','Nội dung PDF');
  const preview=byId('preview');preview.classList.add('focus-pdf-page');
  byId('previewEmpty').classList.add('focus-pdf-empty');
  body.append(thumbnails,canvas);viewer.replaceChildren(heading,source,tools,pageInfo,body);
  const messages=document.createElement('div');messages.className='focus-messages';messages.append(byId('warnings'));
  const scroll=document.createElement('div');scroll.className='focus-form-scroll';
  editor.append(scroll);
  for(const page of [...editor.querySelectorAll(':scope>.page')])scroll.append(page);
  const ocrDetails=byId('ocrText').closest('details');byId('data').append(ocrDetails);
  for(const button of tabs.querySelectorAll('button')){
    const name=button.dataset.tab;
    if(name==='source'){button.hidden=true;continue}
    button.textContent={data:'Dữ liệu đơn',report:'Báo cáo',drawings:'Bộ hình và xuất Word'}[name];
    button.addEventListener('click',()=>{scroll.scrollTop=0});
  }
  actionbar.className='actionbar focus-actionbar';byId('status').classList.add('status');
  actionbar.querySelector('div').classList.add('actions');
  byId('generate').textContent='Tạo 02 file Word';byId('generate').title='Tạo Report và bản dịch bằng kiểu dáng tiếng Anh';
  editor.replaceChildren(tabs,messages,scroll,actionbar);main.replaceChildren(viewer,editor);
  if(window.parent===window){
    const top=document.createElement('div');top.className='focus-standalone-header';
    top.innerHTML='<strong>SoftIP</strong><span>Cấp bằng kiểu dáng công nghiệp</span><small>design by Thod.Ngo</small>';main.before(top);
  }
  let lastToken='';
  const update=()=>{
    const total=uploadId?(Number(data.source_pages)||0):0;count.textContent='/ '+total;
    byId('prevPage').disabled=!total||pageNo<=1;byId('nextPage').disabled=!total||pageNo>=total;number.disabled=!total;
    for(const element of [zoom,zoomOut,zoomIn])element.disabled=!total;
    if(!total){lastToken='';thumbnails.replaceChildren()}
    if(total&&lastToken!==uploadId){
      lastToken=uploadId;thumbnails.replaceChildren();
      for(let page=1;page<=total;page++){
        const button=document.createElement('button');button.type='button';button.setAttribute('aria-label','Trang PDF '+page);button.dataset.page=String(page);
        const image=document.createElement('img');image.loading='lazy';image.src='/api/page?id='+uploadId+'&page='+page+'&width=112';image.alt='';
        const label=document.createElement('span');label.textContent=String(page);button.append(image,label);
        button.addEventListener('click',()=>{number.value=page;number.dispatchEvent(new Event('change',{bubbles:true}))});thumbnails.append(button);
      }
    }
    for(const button of thumbnails.children){const active=Number(button.dataset.page)===pageNo;button.classList.toggle('active',active);if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current')}
  };
  new MutationObserver(update).observe(pageInfo,{childList:true,characterData:true,subtree:true});
  const applyZoom=()=>{
    if(preview.hidden)return;
    const ratio=(preview.naturalHeight||842)/(preview.naturalWidth||595);
    const width=zoom.value==='fit'?Math.min(canvas.clientWidth-32,(canvas.clientHeight-32)/ratio):(preview.naturalWidth||1100)*Number(zoom.value)/100;
    preview.style.width=Math.max(120,width)+'px';preview.style.maxWidth='none';
  };
  preview.addEventListener('load',applyZoom);zoom.addEventListener('change',applyZoom);
  const levels=['fit','100','125','150','175','200'];
  zoomOut.onclick=()=>{zoom.value=levels[Math.max(0,levels.indexOf(zoom.value)-1)];applyZoom()};
  zoomIn.onclick=()=>{zoom.value=levels[Math.min(levels.length-1,levels.indexOf(zoom.value)+1)];applyZoom()};
  window.addEventListener('resize',applyZoom);
  const selectTab=()=>{scroll.scrollTop=0;for(const button of tabs.querySelectorAll('button')){if(button.classList.contains('active'))button.setAttribute('aria-current','page');else button.removeAttribute('aria-current')}};
  new MutationObserver(selectTab).observe(tabs,{subtree:true,attributes:true,attributeFilter:['class']});
  tab('data');update();
})();
