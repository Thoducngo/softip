// Real local module servers in a separate profile, not a synthetic UI or the installed app.
const {chromium}=require('playwright');const fs=require('node:fs'),path=require('node:path');
const root=__dirname,session=JSON.parse(fs.readFileSync(path.join(root,process.argv[2]||'source_session.json'),'utf8'));
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}});page.setDefaultTimeout(15000);
  const errors=[],results=[],requests=[];page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>requests.push(r.url()));
  await page.goto(session.url,{waitUntil:'networkidle'});
  await page.locator('#licenseGate').waitFor({state:'hidden',timeout:45000});
  if(!await page.locator('#softipHome').isVisible())throw Error('Expected four-card home screen after license check');
  if(await page.locator('#softipHome [data-stage]').count()!==4)throw Error('Four home entry points required');
  if(await page.locator('iframe[data-workspace]').count()!==12)throw Error('Original 12 workspaces must remain');
  const geometry=await page.locator('#softipHome').evaluate(el=>{const nav=el.querySelector('.home-functions'),card=el.querySelector('[data-stage]'),icon=card.querySelector('svg');return{gridHeight:nav.getBoundingClientRect().height,cardHeight:card.getBoundingClientRect().height,iconDisplay:getComputedStyle(icon).display,radius:parseFloat(getComputedStyle(card).borderRadius)}});
  if(geometry.gridHeight<geometry.cardHeight*2||geometry.iconDisplay==='none'||geometry.radius>20)throw Error('Legacy tab styling leaked into home cards '+JSON.stringify(geometry));
  for(const kind of ['patent','utility_solution','industrial_design']){
   await page.locator(`#softipHome [data-kind="${kind}"]`).click();
   if(!await page.locator('#softipHome').isVisible())throw Error('Case selection must stay on home');
   for(const stage of ['filing','publication','invitation','granting']){
    await page.locator(`#softipHome [data-stage="${stage}"]`).click();
    const key=stage+'_'+kind,selector=`iframe[data-workspace="${key}"]`,el=page.locator(selector);
    await el.waitFor({state:'visible'});
    const src=new URL(await el.getAttribute('src'));
    const module=kind==='industrial_design'&&stage==='filing'?'design_filing':kind==='industrial_design'&&stage==='granting'?'design_granting':stage;
    if(src.origin!==new URL(session.urls[module]).origin||src.searchParams.get('softip_kind')!==kind||src.searchParams.get('softip_stage')!==stage)throw Error('Incorrect original routing '+key);
    await page.frameLocator(selector).locator('.focus-editor').waitFor({state:'visible'});
    await page.locator('#homeBack').click();
    if(!await page.locator('#softipHome').isVisible())throw Error('Home return failed');
    results.push({workspace:key,module,route:'PASS'});
   }
  }
  // Unsaved input survives home, another module, and reopening the original frame.
  await page.locator('#softipHome [data-kind="patent"]').click();await page.locator('#softipHome [data-stage="filing"]').click();
  const selector='iframe[data-workspace="filing_patent"]',frame=page.frameLocator(selector);
  await frame.locator('#or_ref').fill('HOME220-KEEP-UNSAVED');const src=await page.locator(selector).getAttribute('src');
  const requestCount=requests.filter(x=>x===src).length;
  await page.locator('#homeBack').click();await page.locator('#softipHome [data-stage="publication"]').click();await page.locator('#homeBack').click();await page.locator('#softipHome [data-stage="filing"]').click();
  if(await frame.locator('#or_ref').inputValue()!=='HOME220-KEEP-UNSAVED')throw Error('Unsaved user input was lost');
  if(requests.filter(x=>x===src).length!==requestCount)throw Error('Existing iframe was reloaded');
  await page.locator('#homeBack').click();
  await page.locator('#softipHome [data-kind="industrial_design"]').click();
  const priorFrame=page.frames().find(f=>f.url()===src);
  await priorFrame.evaluate(origin=>window.parent.postMessage({type:'softip-glass-kind',kind:'utility_solution'},origin),new URL(session.url).origin);
  await page.waitForTimeout(150);
  if(!await page.locator('#softipHome').isVisible()||await page.locator('#softipHome [data-kind="industrial_design"]').getAttribute('aria-pressed')!=='true')throw Error('Background frame changed the explicit home selection');
  for(const theme of ['light','dark']){
   const current=await page.locator('html').getAttribute('data-softip-theme');if(current!==theme)await page.locator('#themeToggle').click();
   await page.locator('#softipHome .focus-stage').evaluateAll(async nodes=>{nodes.forEach(n=>getComputedStyle(n).backgroundColor);await Promise.all(nodes.flatMap(n=>n.getAnimations()).map(a=>a.finished.catch(()=>{})));});
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const contrast=await page.locator('#softipHome .focus-stage').first().evaluate(el=>{
    const rgb=s=>s.match(/[\d.]+/g).map(Number),lum=values=>values.slice(0,3).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4}).reduce((sum,x,i)=>sum+x*[.2126,.7152,.0722][i],0);
    const bg=rgb(getComputedStyle(el).backgroundColor),base=rgb(getComputedStyle(document.body).backgroundColor),alpha=bg[3]??1;
    const blend=bg.slice(0,3).map((x,i)=>x*alpha+base[i]*(1-alpha));
    return ['.home-card-name','.home-card-desc'].map(selector=>{const a=lum(rgb(getComputedStyle(el.querySelector(selector)).color)),b=lum(blend);return(Math.max(a,b)+.05)/(Math.min(a,b)+.05)});
   });
   if(contrast.some(v=>v<4.5))throw Error('Home card text contrast failed '+theme+' '+contrast);
   if(await page.frameLocator('iframe[data-workspace="publication_patent"]').locator('html').getAttribute('data-softip-theme')!==theme)throw Error('Theme stopped propagating to existing modules');
   await page.screenshot({path:path.join(root,'home-'+theme+'.png')});
  }
  for(const viewport of [{width:1920,height:1080},{width:1093,height:615},{width:768,height:900}]){
   await page.setViewportSize(viewport);const boxes=await page.locator('#softipHome [data-stage]').evaluateAll(nodes=>nodes.map(el=>el.getBoundingClientRect().toJSON()));
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Horizontal overflow');
   if(boxes.some(b=>b.width<1||b.height<1||b.bottom>viewport.height))throw Error('Home function below viewport '+JSON.stringify(viewport));
  }
  await page.setViewportSize({width:1366,height:768});if((await page.locator('html').getAttribute('data-softip-theme'))!=='light')await page.locator('#themeToggle').click();
  await page.locator('#softipHome [data-kind="industrial_design"]').click();await page.locator('#softipHome [data-stage="filing"]').click();
  // The original file-number auto-router still changes a design Filing view to GPHI.
  const source=path.resolve(root,'../../tests/fixtures/softip_filing_exe_20261023/inputs/2-2026-00536/2-2026-00536 [VIE] Application as filed.pdf');
  await page.route(new URL('api/parse',session.urls.design_filing).href,async route=>{await new Promise(resolve=>setTimeout(resolve,400));await route.continue()});
  await page.frameLocator('iframe[data-workspace="filing_industrial_design"]').locator('#pdfFile, #pdfInput').first().setInputFiles(source);
  await page.locator('#homeBack').click();
  const utility='iframe[data-workspace="filing_utility_solution"]';
  const field=page.frameLocator(utility).locator('#application_no');await field.waitFor({state:'attached'});
  for(let i=0;i<360;i++){if((await field.inputValue())==='2-2026-00536')break;await page.waitForTimeout(250);}
  if((await field.inputValue())!=='2-2026-00536')throw Error('Original PDF auto-route did not retain parsed fields');
  if(!await page.locator('#softipHome').isVisible())throw Error('Background parsing unexpectedly left the home screen');
  await page.locator('#softipHome [data-stage="filing"]').click();await page.locator(utility).waitFor({state:'visible'});
  if((await field.inputValue())!=='2-2026-00536')throw Error('Parsed case disappeared after home return');
  const pdfImage=page.frameLocator(utility).locator('.focus-pdf-page').first();await pdfImage.waitFor({state:'visible',timeout:30000});
  for(let i=0;i<120;i++){if(await pdfImage.evaluate(el=>el.complete&&el.naturalWidth>0&&el.getBoundingClientRect().width>0))break;await page.waitForTimeout(250);}
  if(!await pdfImage.evaluate(el=>el.complete&&el.naturalWidth>0&&el.getBoundingClientRect().width>0))throw Error('PDF preview failed to resume after home return');
  await page.screenshot({path:path.join(root,'filing-retained.png')});
  if(errors.length)throw Error(errors.join('\n'));
  fs.writeFileSync(path.join(root,'browser_results.json'),JSON.stringify({routes:results,unsaved_input_retained:true,iframe_not_reloaded:true,
   original_pdf_auto_route:'2-2026-00536 -> filing_utility_solution',parsed_fields_retained:true,pdf_preview_retained:true,theme_propagation:true,background_parsing_keeps_home:true,explicit_home_kind_retained:true,page_errors:errors,
   real_backend:true,scope:'Separate test profile; installed app and live share not changed'},null,2));
  console.log('PASS: 12 original routes, unsaved input retained, original PDF auto-routing, light/dark, viewports, zero JavaScript errors.');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
