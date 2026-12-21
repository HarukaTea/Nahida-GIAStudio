/* Use only an isolated QA editor using the real local stdio bridge. */
const path=require('node:path');
const {chromium}=require(require.resolve('playwright',{paths:[path.resolve(__dirname,'../frontend')]}));
const base=process.env.NAHIDAGIASTUDIO_URL||process.env.NAHIDAGIA_URL;if(!base)throw Error('Set NAHIDAGIASTUDIO_URL to the isolated test editor');
let browser;
(async()=>{
 browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,ignoreDefaultArgs:['--unsafely-disable-devtools-self-xss-warnings']});
 const context=await browser.newContext({viewport:{width:1540,height:980},permissions:['clipboard-read','clipboard-write']});
 const errors=[];context.on('page',page=>{
   page.on('pageerror',e=>errors.push(e.message));
   page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 });
 const editor=await context.newPage();await editor.goto(base);await editor.locator('#loading-overlay').waitFor({state:'hidden'});
 const before=await context.request.get(base+'/api/project').then(r=>r.json());
 const guide=await context.newPage();await guide.goto(base+'/guide#mcp');await guide.locator('#field-idea').waitFor();
 const assert=require('node:assert/strict');
 await guide.locator('#mcp [data-mcp-facts]').filter({hasText:'14 工具'}).waitFor();
 const runtime=await (await context.request.get(base+'/api/mcp/status')).json();
 for(const client of ['codex','claude','json','vscode']){
   await guide.locator('[data-mcp-client="'+client+'"]').click();
   await guide.locator('#guide-copy-config').click();
   const copied=await guide.evaluate(()=>navigator.clipboard.readText());
   assert.equal(copied.replace(/\r\n/g,'\n'),await guide.locator('[data-mcp-snippet]').textContent());
   if(client==='vscode')assert.deepEqual(JSON.parse(copied).servers.NahidaGIAStudio.args,runtime.recommendedArgs);
 }
 await guide.locator('#guide-mcp-test').click();
 await guide.locator('[data-mcp-results] li').filter({hasText:'scene_validate'}).getByRole('img',{name:'通过'}).waitFor();
 assert.equal(await guide.locator('[data-mcp-tools] tr').count(),14);
 assert.equal(await guide.locator('[data-mcp-resources] tr').count(),6);
 assert.equal(await guide.locator('[data-mcp-prompts] tr').count(),3);
 await guide.locator('#confirm-stage').click();assert(!(await guide.locator('#confirm-stage').isChecked()));
 await guide.locator('#review-offline').click();await guide.locator('#review').filter({hasText:'还有'}).waitFor();
 await guide.locator('#load-example').click();
 assert.equal(await guide.locator('#stages li').count(),9);
 for(let i=0;i<9;i++){
   await guide.locator('#copy-task').click();
   const stage=await guide.locator('#stage-detail h3').innerText();
   await guide.locator('#copy-task:enabled').waitFor();
   const prompt=await guide.evaluate(()=>navigator.clipboard.readText());
   for(const name of ['editor_status','catalog_search','catalog_inspect','scene_patch','scene_validate','level_design_guide','四合院','当前阶段：'+stage])assert(prompt.includes(name),name);
   await guide.locator('#confirm-stage').check();
   if(i<8)await guide.locator('#next-stage').click();
 }
 const guideContent=await guide.locator('#mcp-tools').innerText();
 for(const term of ['自定义预制体','池塘','静谧夜色','多个文件','活动标签'])assert(guideContent.includes(term),term);
 let releaseManual,requestManual;
 const held=new Promise(resolve=>releaseManual=resolve),requested=new Promise(resolve=>requestManual=resolve);
 await guide.route(url=>decodeURIComponent(url.pathname).endsWith('MCP接入教程.md'),async route=>{
   requestManual();await held;await route.continue();
 },{times:1});
 await guide.locator('#show-mcp-manual').click();await requested;
 await guide.locator('#show-manual').click();
 await guide.locator('#manual-content h1').filter({hasText:'使用教程'}).waitFor();
 const response=guide.waitForResponse(r=>decodeURIComponent(r.url()).endsWith('MCP接入教程.md'));
 releaseManual();await (await response).finished();
 for(const [id,title] of [['show-mcp-manual','MCP 接入教程'],['show-manual','使用教程']]){
   await guide.locator('#'+id).click();
   await guide.locator('#manual-content h1').filter({hasText:title}).waitFor();
   const manual=await guide.locator('#manual-content').innerText();
   for(const term of ['活动标签','自定义预制体','池塘','晴朗昼景','夕照暖阳','静谧夜色'])assert(manual.includes(term),term);
 }
 await guide.setViewportSize({width:390,height:844});
 assert(await guide.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'390px overflow');
 assert.deepEqual(await (await context.request.get(base+'/api/project')).json(),before);
 assert.deepEqual(errors,[]);
 console.log('PASS tutorial handshake, 4 client formats, clipboard, 9 stages, manuals and 390px layout');
 await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1});
