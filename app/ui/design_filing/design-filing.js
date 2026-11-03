(() => {
 const $=id=>document.getElementById(id);let data={},uploadId='',profiles={},lastOutput='',busy=false,generation=0;
 const basic=[['application_no','Số đơn'],['filing_date','Ngày nộp đơn'],['or_ref','O/R'],['locarno','Phân loại Locarno'],['title_vn','Tên kiểu dáng tiếng Việt',true],['title_en','Tên kiểu dáng tiếng Anh',true],['field_vn','Lĩnh vực sử dụng tiếng Việt',true],['field_en','Lĩnh vực sử dụng tiếng Anh',true]];
 const counts=[['form_pages','Số trang tờ khai'],['description_pages','Số trang mô tả'],['photos_count','Số ảnh/bản vẽ'],['sets_count','Số bộ ảnh/bản vẽ'],['embodiments','Số phương án/sản phẩm']];
 const representative=[['representative_name_en','Tên đại diện tiếng Anh',true],['representative_address_en','Địa chỉ đại diện tiếng Anh',true],['representative_phone','Điện thoại đại diện'],['representative_email','Email đại diện'],['representative_code','Mã đại diện'],['poa_previous_application','Đơn đã nộp bản gốc POA'],['divisional_no','Số đơn gốc của đơn tách'],['divisional_date','Ngày nộp đơn gốc'],['late_publication_months','Công bố muộn: tháng thứ']];
 const recipients=[['recipient_name','Tên người nhận/công ty',true],['recipient_address_line1','Địa chỉ dòng 1'],['recipient_address_line2','Địa chỉ dòng 2'],['recipient_address_line3','Địa chỉ dòng 3',true],['recipient_telephone_label','Nhãn liên hệ 1'],['recipient_telephone','Nội dung liên hệ 1'],['recipient_facsimile_label','Nhãn liên hệ 2'],['recipient_facsimile','Nội dung liên hệ 2'],['recipient_email_label','Nhãn email'],['recipient_email','Email'],['recipient_attention','Attention',true]];
 const report=[['yr_ref','Y/R'],['report_date','Ngày report'],['debit_note_no','Debit Note No.'],['salutation','Lời chào']];
 const feeKeys=[['filing','Lệ phí nộp đơn'],['examination','Phí thẩm định đơn'],['priority','Phí thẩm định ưu tiên'],['search','Phí tra cứu'],['publication','Phí công bố'],['extra_images','Phí công bố ảnh bổ sung']];
 const all=[...basic,...counts,...representative,...recipients,...report];
 function field(target,id,label,full=false,value=''){const wrap=document.createElement('div');wrap.className='field'+(full?' full':'');const caption=document.createElement('label');caption.htmlFor=id;caption.textContent=label;const input=document.createElement(['field_vn','field_en','representative_address_en'].includes(id)?'textarea':'input');input.id=id;input.value=value;wrap.append(caption,input);$(target).append(wrap);return wrap}
 const type=field('basicFields','publication_type','Loại hồ sơ');type.querySelector('input').remove();const select=document.createElement('select');select.id='publication_type';for(const [value,label] of [['industrial_design','Kiểu dáng công nghiệp'],['patent','Sáng chế'],['utility_solution','Giải pháp hữu ích']]){const option=document.createElement('option');option.value=value;option.textContent=label;if(window.parent===window&&value!=='industrial_design')option.disabled=true;select.append(option)}type.append(select);
 for(const spec of basic)field('basicFields',...spec);for(const spec of counts)field('countsFields',...spec);for(const spec of representative)field('representativeFields',...spec);for(const spec of recipients)field('recipientFields',...spec);for(const spec of report)field('reportFields',...spec);
 for(const [key,label] of feeKeys){field('feeFields','fee_'+key,label);if(['examination','search','priority','extra_images'].includes(key))field('feeFields','fee_count_'+key,'Số đối tượng tính '+label.toLowerCase())}field('feeFields','total_fee','Tổng phí');
 const hint=document.createElement('small');hint.className='suggestion-hint';hint.textContent='Tên tiếng Anh theo mẫu hoặc đề xuất, anh có thể chỉnh trước khi xuất.';$('title_en').after(hint);
 let fieldBusy=false,fieldRequest=0,lastSuggestedField='',fieldTimer;
 const fieldInput=$('field_en'),fieldBox=fieldInput.parentElement;
 const fieldActions=document.createElement('div');fieldActions.className='field-suggestion-actions';
 const fieldButton=document.createElement('button');fieldButton.id='regenerateField';fieldButton.type='button';fieldButton.textContent='Tạo lại đề xuất';
 fieldActions.append(fieldBox.querySelector('label'),fieldButton);fieldBox.insertBefore(fieldActions,fieldInput);
 const fieldHint=document.createElement('small');fieldHint.id='fieldSuggestionStatus';fieldHint.className='suggestion-hint';fieldHint.setAttribute('role','status');fieldHint.setAttribute('aria-live','polite');fieldHint.textContent='Tự đề xuất từ lĩnh vực sử dụng tiếng Việt. Anh có thể sửa trực tiếp.';fieldInput.after(fieldHint);
 function fieldControls(){fieldButton.disabled=busy||fieldBusy;$('generate').disabled=busy||fieldBusy||!uploadId}
 async function suggestField(automatic=false){
  const vn=$('field_vn').value.trim();if(!vn){if(!automatic)fieldHint.textContent='Anh nhập lĩnh vực sử dụng tiếng Việt trước nhé.';return}
  if(busy||fieldBusy)return;
  const serial=++fieldRequest,uploadSerial=generation,previous=fieldInput.value;
  fieldBusy=true;fieldControls();fieldHint.textContent='Đang đề xuất tiếng Anh…';
  try{
   const result=await api('/api/field-suggestion',{field_vn:vn,refresh:!automatic});
   if(serial!==fieldRequest||uploadSerial!==generation)return;
   if($('field_vn').value.trim()!==vn||fieldInput.value!==previous){fieldHint.textContent='Nội dung đã thay đổi. Anh bấm Tạo lại đề xuất khi sửa xong nhé.';return}
   if(!result.field_en)throw Error('Chưa có đề xuất. Anh thử lại hoặc nhập trực tiếp.');
   fieldInput.value=result.field_en;lastSuggestedField=result.field_en;fieldInput.dispatchEvent(new Event('input',{bubbles:true}));fieldHint.textContent='Đã đề xuất tiếng Anh. Anh có thể chỉnh trước khi xuất.';
  }catch(error){if(serial===fieldRequest&&uploadSerial===generation)fieldHint.textContent=error.message}
  finally{if(serial===fieldRequest){fieldBusy=false;fieldControls()}}
 }
 fieldButton.onclick=()=>{clearTimeout(fieldTimer);suggestField(false)};
 $('field_vn').addEventListener('input',()=>{clearTimeout(fieldTimer);if(!fieldInput.value.trim()||fieldInput.value===lastSuggestedField)fieldTimer=setTimeout(()=>suggestField(true),650)});
 const status=(text,error=false)=>{$('status').textContent=text;$('status').classList.toggle('error',error)};
 function setBusy(value,text){busy=value;$('pdfFile').disabled=value;fieldControls();if(text)status(text)}
 async function api(path,body){const res=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const value=await res.json();if(!res.ok)throw Error(value.error||'Không xử lý được yêu cầu.');return value}
 function row(group,value={}){const wrap=document.createElement('div');wrap.className=group==='priorities'?'priority-row':'person-row';const remove=document.createElement('button');remove.type='button';remove.className='remove-row';remove.textContent='Bỏ';remove.onclick=()=>{wrap.remove()};const fields=document.createElement('div');fields.className='row-fields grid';const specs=group==='priorities'?[['number','Số đơn ưu tiên'],['date','Ngày ưu tiên'],['country','Nước ưu tiên']]:[['name',group==='authors'?'Tên tác giả':'Tên chủ đơn'],...(group==='authors'?[['nationality','Quốc tịch']]:[]),['address','Địa chỉ',true],['identifier','Số định danh'],['phone','Điện thoại'],['email','Email']];
  for(const [key,label,full] of specs){const box=document.createElement('div');box.className='field'+(full?' full':'');const caption=document.createElement('label');caption.textContent=label;const input=document.createElement(key==='address'?'textarea':'input');input.dataset.recordField=key;input.setAttribute('aria-label',label);input.value=value[key]||'';box.append(caption,input);fields.append(box)}wrap.append(remove,fields);$(group).append(wrap)}
 function rows(group){return [...$(group).children].map(node=>Object.fromEntries([...node.querySelectorAll('[data-record-field]')].map(el=>[el.dataset.recordField,el.value.trim()]))).filter(record=>Object.values(record).some(Boolean))}
 $('addApplicant').onclick=()=>row('applicants');$('addAuthor').onclick=()=>row('authors');$('addPriority').onclick=()=>row('priorities');
 function profile(id){const record=profiles[id];if(record)for(const [key] of recipients)$(key).value=record[key]||''}
 $('recipient_profile').onchange=()=>{profile($('recipient_profile').value)};
 function fill(value){data=value;for(const [key] of all)$(key).value=value[key]||'';lastSuggestedField=value.field_en_suggested?fieldInput.value:'';fieldHint.textContent=fieldInput.value?'Đề xuất tiếng Anh, anh có thể chỉnh trước khi xuất.':'Anh có thể bấm Tạo lại đề xuất hoặc nhập trực tiếp.';for(const group of ['applicants','authors','priorities']){$(group).replaceChildren();(value[group]||[]).forEach(record=>row(group,record))}for(const [key] of feeKeys){$('fee_'+key).value=value.fees?.[key]?.amount||'';if($('fee_count_'+key))$('fee_count_'+key).value=value.fees?.[key]?.count||''}$('total_fee').value=value.total_fee||'';const recipientKey=({fujimoto_template:'fujimoto',pintas_template:'pintas'})[value.recipient_profile]||value.recipient_profile;$('recipient_profile').value=profiles[recipientKey]?recipientKey:'custom';profile($('recipient_profile').value);$('warnings').textContent=(value.warnings||[]).join('\n');$('sourceText').textContent=(value.evidence?.pages||[]).map(page=>'TRANG '+page.number+'\n'+page.text).join('\n\n');$('results').hidden=true}
 function collect(){const value={...data,fees:{...data.fees}};for(const [key] of all)value[key]=$(key).value.trim();value.template_family='current';value.recipient_profile=$('recipient_profile').value;for(const group of ['applicants','authors','priorities'])value[group]=rows(group);for(const [key] of feeKeys){const amount=$('fee_'+key).value.trim().replace(/[.,\s]/g,'');value.fees[key]={...(data.fees?.[key]||{}),amount,count:$('fee_count_'+key)?.value.trim()||'',selected:!!amount&&Number(amount)>0}}value.total_fee=$('total_fee').value.trim().replace(/[.,\s]/g,'');return value}
 document.querySelectorAll('.tab').forEach(button=>button.onclick=()=>{document.querySelectorAll('.tab').forEach(other=>other.classList.toggle('active',other===button));document.querySelectorAll('.page').forEach(page=>page.classList.toggle('active',page.id===button.dataset.page))});
 
 $('pdfFile').onchange=async()=>{
  const file=$('pdfFile').files[0];const serial=++generation;uploadId='';$('results').hidden=true;
  clearTimeout(fieldTimer);++fieldRequest;fieldBusy=false;
  if(!file){setBusy(false,'Sẵn sàng. Anh chọn tờ khai PDF.');return}
  setBusy(true,'Đang đọc tờ khai kiểu dáng…');$('warnings').textContent='';
  try{
   const data_url=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file)});
   if(serial!==generation)return;
   const value=await api('/api/parse',{filename:file.name,data_url});if(serial!==generation)return;
   if(value.route_kind){
    if(window.parent!==window&&['patent','utility_solution'].includes(value.route_kind)){
     window.parent.postMessage({type:'softip-filing-route',kind:value.route_kind,file},'*');
     status(value.message);
    }else status(value.message,true);
    return;
   }
   uploadId=value.upload_id;fill(value.data);$('fileName').textContent=file.name;document.querySelector('[data-page="publication"]').click();status('Đã đọc PDF. Anh đối chiếu dữ liệu trước khi xuất.');
  }catch(error){if(serial===generation){status(error.message,true);$('warnings').textContent=error.message}}
  finally{if(serial===generation)setBusy(false)}
 };
 $('generate').onclick=async()=>{
  if(busy||fieldBusy)return;const serial=generation;setBusy(true,'Đang xuất report và bản tiếng Anh…');
  try{
   const value=await api('/api/generate',{upload_id:uploadId,data:collect(),output_dir:$('output_dir').value.trim()});if(serial!==generation)return;
   lastOutput=value.output_dir;$('results').replaceChildren();const caption=document.createElement('b');caption.textContent='Đã xuất 02 file Word';$('results').append(caption);
   for(const file of value.files){const link=document.createElement('a');link.className='result-link';link.textContent=file.name;link.href=file.url;link.download=file.name;$('results').append(link)}
   const folder=document.createElement('p');folder.textContent=value.output_dir;$('results').append(folder);$('results').hidden=false;document.querySelector('[data-page="output"]').click();status('Đã xuất report và bản tiếng Anh.');
  }catch(error){if(serial===generation){status(error.message,true);$('warnings').textContent=error.message}}
  finally{if(serial===generation)setBusy(false)}
 };
 $('openFolder').onclick=async()=>{try{await api('/api/open-folder',{output_dir:lastOutput})}catch(error){status(error.message,true)}};
 api('/api/defaults').then(value=>{profiles=value.recipients;$('output_dir').value=value.output_dir;for(const [key,record] of Object.entries(profiles)){const option=document.createElement('option');option.value=key;option.textContent=record.recipient_name;$('recipient_profile').append(option)}}).catch(error=>status(error.message,true));
})();

