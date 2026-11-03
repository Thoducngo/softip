// Isolated browser profile; only this local SoftIP test server is visited.
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const root=__dirname,work=path.dirname(root);
async function main(){
 const port=process.argv[2]||'9082',label=process.argv[3]||'source';
 const out=path.join(root,'qa',label);fs.mkdirSync(out,{recursive:true});
 const inputs=JSON.parse(fs.readFileSync(path.join(work,'softip_filing_exe_20261023','inputs.json'),'utf8'));
 const designDir=path.join(work,'softip_design_filing_20261024','source');
 const cases={patent:inputs.find(x=>x.case==='1-2026-03056').local,
  utility_solution:inputs.find(x=>x.case==='2-2026-00528').local,
  industrial_design:path.join(designDir,fs.readdirSync(designDir).find(x=>x.startsWith('3-2026-02879')&&x.endsWith('.pdf')))};
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:900}});
 const page=await context.newPage(),errors=[],results=[];
 page.on('pageerror',error=>errors.push(error.message));
 try{
  await page.goto('http://127.0.0.1:'+port+'/');
  await page.locator('iframe[data-workspace="filing_patent"]').waitFor({state:'visible'});
  for(const from of Object.keys(cases))for(const [kind,pdf] of Object.entries(cases)){
   await page.locator('#settings').click();
   await page.locator('#settingsPanel button[data-kind="'+from+'"]').click();
   const before=page.frameLocator('iframe[data-workspace="filing_'+from+'"]');
   await before.locator('#'+(from==='industrial_design'?'pdfFile':'pdfInput')).waitFor({state:'attached'});
   await before.locator('#'+(from==='industrial_design'?'pdfFile':'pdfInput')).setInputFiles(pdf);
   const target='filing_'+kind;
   await page.locator('iframe[data-workspace="'+target+'"]').waitFor({state:'visible',timeout:120000});
   const frame=page.frameLocator('iframe[data-workspace="'+target+'"]');
   const expected=path.basename(pdf).match(/[123]-\d{4}-\d{5}/)[0];
   await page.waitForFunction(({target,expected})=>{
    const el=document.querySelector('iframe[data-workspace="'+target+'"]');
    // Cross-origin frame values are checked through the frame locator below.
    return el&&!el.hidden;
   },{target,expected});
   await frame.locator('#application_no').filter({visible:true}).waitFor({state:'visible'});
   await frame.locator('#application_no').evaluate((el,expected)=>new Promise((resolve,reject)=>{
    const started=Date.now();const poll=()=>{if(el.value===expected)return resolve();if(Date.now()-started>120000)return reject(new Error('Application number not loaded: '+el.value));setTimeout(poll,200)};poll();
   }),expected);
   assert(await frame.locator('#title_vn').inputValue());
   await frame.locator('#generate').waitFor({state:'visible'});
   await frame.locator('#generate').evaluate(el=>new Promise((resolve,reject)=>{
    const started=Date.now();const poll=()=>{if(!el.disabled)return resolve();if(Date.now()-started>120000)return reject(new Error('Export stayed disabled'));setTimeout(poll,200)};poll();
   }));
   assert(await frame.locator('#generate').isEnabled(),'Export must be enabled after routing');
   results.push({from,to:kind,application_no:expected,status:'PASS'});
   console.log(from+' -> '+kind+' PASS');
   if(from==='industrial_design'&&kind==='utility_solution')await page.screenshot({path:path.join(out,'auto-utility-light.png')});
  }
  assert.equal(errors.length,0,errors.join('\n'));
  fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify({results,errors},null,2));
 }finally{await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1});
