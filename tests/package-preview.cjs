/* Render the packaged desktop engine, with no dependency on the authoring tree. */
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require(require.resolve('playwright',{paths:[path.resolve(__dirname,'../frontend')]}));
let browser;
(async()=>{
 browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,ignoreDefaultArgs:['--unsafely-disable-devtools-self-xss-warnings'],args:['--enable-webgl','--ignore-gpu-blocklist']});
 const page=await browser.newPage({viewport:{width:1540,height:980}}),errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await page.goto(process.env.NAHIDAGIASTUDIO_URL||process.env.NAHIDAGIA_URL||'http://127.0.0.1:8788');await page.locator('#loading-overlay').waitFor({state:'hidden'});await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor({timeout:120000});
 await page.evaluate(()=>document.fonts.ready);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
   getComputedStyle(document.body).fontFamily.includes('Dream Han Sans SC') &&
   document.fonts.check('12px "Dream Han Sans SC"')));
 const {project}=await (await page.request.get(new URL('/api/project',page.url()).href)).json();
 assert.equal(await page.locator('#place-name').innerText(),project.name);
 assert.equal(await page.locator('.outliner-row').count(),project.nodes.length);
 assert.equal(await page.locator('#node-count').innerText(),String(project.nodes.length));
 await page.waitForFunction(()=>{
   const bounds=document.querySelector('#asset-list').getBoundingClientRect();
   return [...document.querySelectorAll('.asset-card img')].filter(img=>{
     const rect=img.getBoundingClientRect();
     return img.complete && img.naturalWidth>0 && rect.width>0 && rect.height>0 &&
       rect.top>=bounds.top && rect.bottom<=bounds.bottom && rect.left>=bounds.left && rect.right<=bounds.right;
   }).length>=16;
 },null,{timeout:60000});
 assert.equal(await page.locator('#output-panel,.native-status,footer #about').count(),0);
 await page.locator('.file-button').click();
 await page.getByRole('menuitem',{name:'关于 NahidaGIAStudio'}).click();
 await page.locator('#help-dialog[open] #help-title').filter({hasText:'NahidaGIAStudio'}).waitFor();
 await page.locator('#help-dialog .close').click();
 if(await page.locator('#design-panel,#settings-dialog').count() || !await page.locator('#explorer-panel').isVisible() || !await page.locator('#properties-panel').isVisible())throw Error('Preview layout mismatch');
 const editorPreview=path.resolve(__dirname,'../docs/images/editor-example.png');
 const screenshot=process.argv[2] ? path.resolve(process.argv[2]) : editorPreview;
 if(screenshot===editorPreview){
   assert.equal(await page.locator('.document-tab').count(),1);
   assert.equal(await page.locator('#open-scene-count').innerText(),'1');
   assert.equal(project.name,'未命名场景');
   assert.equal(project.nodes.length,0);
   assert(!project.terrain);
   assert.equal(await page.locator('#object-stats').innerText(),'0 个物件 · 0 个已选');
   assert.equal(await page.locator('#viewport-shading [data-shading="material"]').getAttribute('aria-pressed'),'true');
 }
 await page.mouse.move(0,0);
 await page.screenshot({path:screenshot});console.log(JSON.stringify({packagedEditor:'passed',models:await page.locator('#library-count').innerText(),objects:await page.locator('#object-stats').innerText(),thumbnailCount:await page.locator('.asset-card img').count(),errors}));
 await browser.close();if(errors.length)process.exitCode=1;
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1});
