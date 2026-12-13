/* Isolated application QA; never attaches to a personal browser/profile. */
const {chromium}=require('playwright');
const fs=require('node:fs');const path=require('node:path');
const {spawnSync}=require('node:child_process');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'.runtime','qa');fs.mkdirSync(out,{recursive:true});let browser;
(async()=>{
 browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,ignoreDefaultArgs:['--unsafely-disable-devtools-self-xss-warnings'],args:['--enable-webgl','--ignore-gpu-blocklist']});
 const context=await browser.newContext({viewport:{width:1540,height:980},acceptDownloads:true});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 const base=process.env.NAHIDAGIASTUDIO_URL||process.env.NAHIDAGIA_URL||'http://127.0.0.1:8770';
 const bootResponse=await context.request.get(base+'/api/boot');if(!bootResponse.ok())throw Error('Boot API failed: '+bootResponse.status());const boot=await bootResponse.json();
 const canonical=new Map(boot.catalog.flatMap(a=>[[String(a.id),a],...(a.aliases||[]).map(x=>[String(x.id),a])]));
 await page.goto(base);await page.locator('#loading-overlay').waitFor({state:'hidden'});await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor({timeout:120000});
 assert.equal(await page.locator('#output-panel,.native-status,footer #about').count(),0);
 await page.locator('.file-button').click();
 await page.getByRole('menuitem',{name:'关于 NahidaGIAStudio'}).click();
 await page.locator('#help-dialog[open] #help-title').filter({hasText:'NahidaGIAStudio'}).waitFor();
 await page.locator('#help-dialog .close').click();
 assert.equal(await page.locator('.asset-card .badge,.asset-card .unbound-tag').count(),0);
 await page.locator('.asset-card img').nth(15).waitFor({timeout:60000});await page.screenshot({path:path.join(out,'01-editor.png')});
 console.log('READY',await page.locator('#object-stats').innerText(),await page.locator('#load-status').innerText());
 // Capture the actual Three.js scene used for a rendered frame, without production test hooks.
 await page.evaluate(async()=>{
   const {Scene}=await import('/scene-effects.js');
   const previous=Scene.prototype.onBeforeRender;
   Scene.prototype.onBeforeRender=function(renderer,scene,camera,...rest){
     if(this.getObjectByName('Terrain')){
       window.renderedScene=this;window.renderedCamera=camera;window.mainRenderer=renderer;Scene.prototype.onBeforeRender=previous;
     }
     return previous.call(this,renderer,scene,camera,...rest);
   };
 });
 await page.waitForFunction(()=>!!window.renderedScene);
 const pose=()=>page.evaluate(()=>[...window.renderedCamera.position.toArray(),...window.renderedCamera.quaternion.toArray()].map(v=>v.toFixed(5)));
 assert.equal(boot.project.name,'未命名场景');assert.deepEqual(boot.project.nodes,[]);
 assert.equal(await page.locator('#object-stats').innerText(),'0 个物件 · 0 个已选');
 const shade=mode=>page.locator('#viewport-shading [data-shading="'+mode+'"]');
 await shade('wireframe').click();
 await page.locator('#ribbon-home button[data-part="10009001"]').click();
 const primitiveColor=page.getByLabel('基元颜色');
 await primitiveColor.evaluate(field=>{field.value='#e38432';field.dispatchEvent(new Event('change'))});
 await shade('solid').click();
 await page.getByLabel('不透明度 Opacity').fill('45');await page.getByLabel('不透明度 Opacity').press('Tab');
 await shade('material').click();
 await page.waitForFunction(()=>{
   const root=renderedScene.getObjectByName('NahidaGIAStudio'),p=root.getObjectByProperty('isMesh',true)?.material;
   return p?.isMeshStandardMaterial && p.color.getHexString()==='e38432' && p.opacity===.45;
 });
 const firstName='房屋与植被',nodes=[
   {id:'house',assetId:'20002078'},
   {id:'grass',assetId:'20003163',position:[8,0,0]},
 ],originalCount=nodes.length;
 await page.locator('#project-file').setInputFiles({name:firstName+'.nahidagia.json',mimeType:'application/json',
   buffer:Buffer.from(JSON.stringify({schema:'nahidagia/1',name:firstName,nodes}))});
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 await page.getByRole('button',{name:'关闭场景 未命名场景'}).click();
 await page.waitForFunction(()=>document.querySelectorAll('.document-tab').length===1);
 await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor();
 assert.equal(await page.locator('.outliner-row').count(),originalCount);
 const firstTab=await page.locator('.document-tab').getAttribute('data-scene-id');
 const firstTerrainBatches=0;
 const menu=page.locator('#shading-menu'),options=page.locator('#shading-options');
 const activeShade=async mode=>{
   assert.equal(await shade(mode).getAttribute('aria-pressed'),'true');
   assert.equal(await page.locator('#ribbon-view [data-shading="'+mode+'"]').getAttribute('aria-pressed'),'true');
 };
 await activeShade('material');
 await page.evaluate(()=>{
   window.foliage=[];
   renderedScene.getObjectByName('NahidaGIAStudio').traverse(o=>{
     if(o.isMesh && o.material.alphaTest>0 && o.material.map)foliage.push([o,o.material]);
   });
 });
 await shade('solid').click();
 assert(await page.evaluate(()=>foliage.length>0 && foliage.every(([mesh,original])=>
   mesh.material.alphaMap===original.map && mesh.material.alphaTest===original.alphaTest && !mesh.material.map)));
 await shade('material').click();
 assert(await page.evaluate(()=>foliage.every(([mesh,original])=>mesh.material===original)));
 await shade('toon').click();
 assert(await page.evaluate(()=>foliage.every(([mesh,original])=>mesh.material.isMeshToonMaterial &&
   mesh.material.map===original.map && mesh.material.alphaTest===original.alphaTest)));
 await shade('rendered').click();
 assert(await page.evaluate(()=>foliage.every(([mesh,original])=>mesh.material===original)));
 await shade('solid').click();
 await page.locator('.outliner-row').first().click();
 const originalSelection=await page.locator('#selection-label').innerText();
 await page.getByRole('button',{name:'顶 Y',exact:true}).click();
 const originalPose=await pose();
 const lampAsset=boot.catalog.find(a=>a.id==='20001056')||boot.catalog.find(a=>a.templateId===20001056);
 let allowLamp,lampRequested;
 const heldLamp=new Promise(resolve=>allowLamp=resolve),requestedLamp=new Promise(resolve=>lampRequested=resolve);
 await page.route(base+lampAsset.modelUrl,async route=>{lampRequested();await heldLamp;await route.continue()});
 const picker=page.waitForEvent('filechooser');await page.locator('#import-gia').click();
 await (await picker).setFiles(path.join(__dirname,'fixtures','pond.gia'));
 await page.locator('#place-name').filter({hasText:'池畔测试'}).waitFor();
 await requestedLamp;
 await page.keyboard.press('Alt+1');
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor({timeout:8000});
 assert.equal(await page.evaluate(()=>renderedScene.getObjectByName('Terrain').children.length),firstTerrainBatches);
 await page.keyboard.press('Alt+2');
 await page.locator('#place-name').filter({hasText:'池畔测试'}).waitFor();
 allowLamp();
 await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor();
 assert.equal(await page.locator('.document-tab').count(),2);
 assert.equal(await page.locator('.outliner-row').count(),2);
 assert.equal(await page.locator('#node-count').innerText(),'2');
 const effects=page.locator('.tree-special[data-special="lighting"]');
 await page.unroute(base+lampAsset.modelUrl);
 assert.match(await page.locator('.document-tab[aria-selected=true]').getAttribute('title'),/2 个物件 · 含地形 · 已保存本机/);
 assert.equal(await page.locator('#open-scene-count').innerText(),'2');
 await activeShade('material');
 await page.evaluate(()=>{
   window.liveMeshes=()=>[renderedScene.getObjectByName('NahidaGIAStudio'),renderedScene.getObjectByName('Terrain')]
     .flatMap(root=>{const list=[];root.traverse(o=>{if(o.isMesh)list.push(o)});return list});
   window.originalPBR=liveMeshes().map(o=>o.material);
 });
 assert(await page.evaluate(async()=>{
   const {AgXToneMapping}=await import('/scene-effects.js');
   return renderedScene.environment?.isCubeTexture && !renderedScene.fog &&
     !renderedScene.getObjectByName('Lamp glow').visible && mainRenderer.toneMapping===AgXToneMapping &&
     originalPBR.some(m=>m.isMeshPhysicalMaterial && m.map);
 }));
 await options.click();
 const envs=new Set();
 for(const preset of ['bright','contrast','studio']){
   await menu.locator('[data-option=lookdev]').selectOption(preset);
   envs.add(await page.evaluate(()=>renderedScene.environment.uuid));
 }
 assert.equal(envs.size,3);
 await page.keyboard.press('z');await activeShade('material');
 await options.click();
 await page.keyboard.press('z');await activeShade('rendered');
 await page.keyboard.press('z');await activeShade('toon');
 assert(await page.evaluate(()=>liveMeshes().every(m=>m.material.isMeshToonMaterial ||
   m.material===renderedScene.getObjectByName('Terrain').userData.waterMaterial)));
 await options.click();await menu.locator('#shading-atmosphere').selectOption('daylight');
 await activeShade('toon');
 await menu.locator('[data-option=outline]').uncheck();await options.click();
 await page.keyboard.press('z');await activeShade('wireframe');
 assert(await page.evaluate(()=>liveMeshes().every(m=>m.material.wireframe && m.material.depthWrite) &&
   renderedScene.background.getHexString()==='2b2b30' && !renderedScene.environment && !renderedScene.fog));
 await options.click();await menu.locator('[data-option=xray]').check();
 assert(await page.evaluate(()=>liveMeshes().every(m=>m.material.transparent &&
   m.material.opacity===.55 && !m.material.depthWrite && !m.material.depthTest)));
 await options.click();await page.keyboard.press('Shift+z');await activeShade('toon');
 await page.keyboard.press('Shift+z');await activeShade('wireframe');
 await page.keyboard.press('z');await activeShade('solid');
 assert(await page.evaluate(()=>liveMeshes().every(m=>m.material.isMeshMatcapMaterial && !m.material.map) &&
   !renderedScene.environment && !renderedScene.fog && !renderedScene.getObjectByName('Lamp glow').visible));
 const clay=await page.evaluate(()=>liveMeshes()[0].material.matcap.uuid);
 await options.click();await menu.locator('[data-option=color]').selectOption('object');
 await menu.locator('[data-option=cavity]').check();
 assert(await page.evaluate(id=>liveMeshes()[0].material.matcap.uuid!==id &&
   new Set(liveMeshes().map(m=>m.material.color.getHex())).size>1,clay));
 await options.click();
 const preview=page.locator('#character-preview'),beforePreview=await pose();
 assert.equal(await preview.isVisible(),!!boot.hasCharacterPreview);
 if(boot.hasCharacterPreview){
   await preview.click();
   await page.getByRole('button',{name:'顶 Y',exact:true}).click();
   await page.locator('#viewport canvas').click();
   await page.locator('#character-tools').getByText('聚焦人物').waitFor();
   assert.equal(await page.locator('#node-count').innerText(),'2');
 }
 for(const mode of ['solid','wireframe','toon']){
   await shade(mode).click();
   const gltf=await pondGLB();
   assert(!gltf.nodes.some(n=>n.name==='Character preview'));
   assert(gltf.materials.some(m=>m.pbrMetallicRoughness?.baseColorTexture &&
     m.extensions?.KHR_materials_specular),'Textured physical material in '+mode+' export');
   assert(gltf.images.some(i=>Number.isInteger(i.bufferView)));
 }
 if(boot.hasCharacterPreview){
   assert(await page.evaluate(()=>renderedScene.getObjectByName('Character preview')
     .getObjectByProperty('isMesh',true).material.isMeshToonMaterial));
   await page.keyboard.press('Escape');
   assert(await page.evaluate(()=>!renderedScene.getObjectByName('Character preview')));
   assert.deepEqual(await pose(),beforePreview);
 }
 await page.locator('#tab-view').click();
 for(const mode of ['rendered','toon','wireframe','solid','material']){
   await page.locator('#ribbon-view [data-shading="'+mode+'"]').click();await activeShade(mode);
 }
 await page.locator('#tab-home').click();
 assert(await page.evaluate(()=>liveMeshes().every((m,i)=>m.material===originalPBR[i])));
 await options.click();await menu.locator('#shading-atmosphere').selectOption('sunset');
 await activeShade('rendered');
 await menu.locator('[data-option=shadows]').uncheck();
 assert.equal(await page.evaluate(()=>mainRenderer.shadowMap.enabled),false);
 await menu.locator('[data-option=shadows]').check();await options.click();
 await effects.click();
 assert.equal(await page.getByLabel('视图着色 Viewport Shading',{exact:true}).inputValue(),'rendered');
 await shade('material').click();
 for(const [mode,intensity] of [['daylight',1],['sunset',1],['studio',0],['night',.28]]){
   await page.getByLabel('光照预设 Atmosphere',{exact:true}).selectOption(mode);
   await activeShade('rendered');
   await page.waitForFunction(async()=>{
     const {PCFShadowMap}=await import('/scene-effects.js');
     const sun=renderedScene.children.find(o=>o.isDirectionalLight && o.castShadow);
     return mainRenderer.shadowMap.type===PCFShadowMap && sun?.shadow.map?.width===2048 &&
       liveMeshes().some(m=>m.castShadow && m.receiveShadow);
   });
   const appearance=await page.evaluate(()=>{
     const group=renderedScene.getObjectByName('Terrain'),water=group.userData.waterMaterial;
     const walls=group.children.filter(m=>m.geometry.type==='BoxGeometry');
     const hud=getComputedStyle(document.querySelector('#viewport-help'));
     return [water.envMapIntensity,!!water.envMap,!!renderedScene.background.isTexture,!!renderedScene.fog,hud.color,hud.backgroundColor,
       walls.map(m=>[m.instanceMatrix.array[13],m.instanceMatrix.array[5]]),
       group.children.some(m=>m.geometry.type==='BufferGeometry' && m.count===1)];
   });
   assert.deepEqual(appearance,[intensity,true,mode!=='studio',true,'rgb(230, 230, 230)','rgb(38, 38, 44)',Array(4).fill([-1.25,2.5]),true]);
 }
 await page.waitForFunction(()=>{
   const group=window.renderedScene.getObjectByName('Terrain'), lights=window.renderedScene.getObjectByName('Lamp glow');
   const batch=group.children.find(m=>m.material===group.userData.waterMaterial);
   return group.visible && group.children.some(m=>m.isInstancedMesh && m.count===20) && group.children.some(m=>m.count===12) &&
     batch?.count===1 && batch.material.opacity===.72 && lights.children.some(l=>l.children.some(o=>o.isPointLight));
 });
 await page.locator('.tree-special[data-special="terrain"]').click();
 await page.getByLabel('显示地形 Terrain').uncheck();
 assert.equal(await page.evaluate(()=>window.renderedScene.getObjectByName('Terrain').visible),false);
 async function pondGLB(){
   const pending=page.waitForEvent('download');await page.locator('#export-glb').click();
   const download=await pending;
   assert.equal(download.suggestedFilename(),'池畔测试.glb');
   const data=fs.readFileSync(await download.path());
   assert.equal(data.toString('ascii',0,4),'glTF');
   return JSON.parse(data.toString('utf8',20,20+data.readUInt32LE(12)));
 }
 assert(!(await pondGLB()).nodes.some(n=>n.name==='Terrain'));
 await page.locator('#undo').click();
 assert(await page.getByLabel('显示地形 Terrain').isChecked());
 assert((await page.locator('#properties-title').innerText()).includes('Terrain'));
 await page.locator('#redo').click();
 assert(!await page.getByLabel('显示地形 Terrain').isChecked());
 await page.getByLabel('显示地形 Terrain').check();
 const pondGLTF=await pondGLB();
 const terrainNode=pondGLTF.nodes.find(n=>n.name==='Terrain');
 assert(terrainNode?.children.length>0);
 assert(terrainNode.children.every(i=>pondGLTF.nodes[i].extensions?.EXT_mesh_gpu_instancing));
 const proxy=pondGLTF.nodes.find(n=>n.extras?.templateId===4123456789);
 assert.equal(proxy.children.length,2);
 assert(proxy.children.some(i=>pondGLTF.meshes[pondGLTF.nodes[i].mesh].primitives.some(p=>p.mode===1)));
 // Only object geometry contributes to the selection bounds and pointer target.
 const proxyRow=page.locator('.outliner-row').nth(1);
 await proxyRow.click();await page.locator('[data-mode="select"]').click();await page.keyboard.press('f');
 await page.getByRole('button',{name:'前 Z',exact:true}).click();
 const proxyPoints=await page.evaluate(async()=>{
   const {Vector3}=await import('/scene-effects.js'),target=renderedScene.getObjectByProperty('name',document.querySelector('#selection-label').textContent);
   const rect=document.querySelector('#viewport canvas').getBoundingClientRect();
   return [0,.72].map(y=>{
     const p=target.localToWorld(new Vector3(0,y,0)).project(renderedCamera);
     return [rect.left+(1+p.x)*rect.width/2,rect.top+(1-p.y)*rect.height/2];
   });
 });
 await page.mouse.click(...proxyPoints[1]);assert.equal(await page.locator('.outliner-row.selected').count(),0);
 await page.mouse.click(...proxyPoints[0]);assert(await proxyRow.evaluate(r=>r.classList.contains('selected')));
 for(const label of ['锁定 Locked','显示 Visible']){
   const flag=page.getByLabel(label);
   await flag.setChecked(label.startsWith('锁定'));
   await page.mouse.click(...proxyPoints[0]);assert.equal(await page.locator('.outliner-row.selected').count(),0);
   await proxyRow.click();await flag.setChecked(label.startsWith('显示'));
 }
 const x=page.getByRole('spinbutton',{name:'位置 X',exact:true});
 await x.fill('-91');await x.press('Tab');
 assert.deepEqual(await page.evaluate(()=>{
   const h=renderedScene.getObjectByProperty('renderOrder',99);
   return [h.box.min.x,h.box.max.x,h.box.max.y-h.box.min.y];
 }),[-91.5,-90.5,2]);
 await page.locator('[data-mode="translate"]').click();
 const blockHeights=await page.evaluate(async()=>{
   const {terrainRenderer,Group,Matrix4}=await import('/scene-effects.js');
   const group=new Group(),view=terrainRenderer(group),matrix=new Matrix4();
   await view.update({origin:[0,0,0],cells:[
     {gx:0,gz:0,x:-2.5,z:2.5,water:true,waterY:2.32},
     {gx:0,gz:0,x:-12.5,z:2.5,origin:[10,7,0],water:true,waterY:9.32}
   ]},[]);
   const heights=group.children.map(mesh=>{
     mesh.getMatrixAt(1,matrix);return +matrix.elements[13].toFixed(2);
   });
   await view.update(null,[]);return heights;
 });
 assert.deepEqual(blockHeights,[9.32,7,8.25,8.25,8.25,8.25]);
 await page.evaluate(()=>{
   window.releasedPond={geometry:false,label:false,batch:false};
   const scene=window.renderedScene;
   scene.traverse(o=>{
     if(o.userData.templateId===4123456789){
       o.children[0].geometry.addEventListener('dispose',()=>window.releasedPond.geometry=true);
       o.children.find(c=>c.isSprite).material.map.addEventListener('dispose',()=>window.releasedPond.label=true);
     }
   });
   const glow=scene.getObjectByName('Lamp glow').children[0].children[0];
   window.releasedPond.glow=false;window.releasedPond.glowTexture=false;
   glow.material.addEventListener('dispose',()=>window.releasedPond.glow=true);
   glow.material.map.addEventListener('dispose',()=>window.releasedPond.glowTexture=true);
   scene.getObjectByName('Terrain').children[0].addEventListener('dispose',()=>window.releasedPond.batch=true);
 });
 const rowLamp=page.locator('.outliner-row').filter({hasText:'木质路灯'});await rowLamp.click();
 assert.equal(await page.getByLabel('着色 Tint',{exact:true}).inputValue(),'#ffdd99');
 assert.equal(await page.getByLabel('不透明度 Opacity').inputValue(),'72');
 assert(await page.getByLabel('碰撞 Collision').isChecked());
 assert.equal(await page.getByLabel('基元颜色').count(),0);
 await shade('solid').click();
 await page.getByLabel('着色 Tint',{exact:true}).fill('');
 await page.getByLabel('着色 Tint',{exact:true}).press('Tab');
 await page.getByLabel('碰撞 Collision').uncheck();
 await page.getByLabel('不透明度 Opacity').fill('36.5');await page.getByLabel('不透明度 Opacity').press('Tab');
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor();
 await shade('rendered').click();
 const savedLamp=(await (await context.request.get(base+'/api/project')).json()).project.nodes.find(n=>n.name==='木质路灯');
 assert.equal(savedLamp.collision,false);assert.equal(savedLamp.opacity,36.5);assert(!('tint' in savedLamp));
 assert(await page.evaluate(()=>{
   let mesh;renderedScene.getObjectByName('木质路灯').traverse(o=>{if(o.isMesh)mesh=o});
   return Math.abs(mesh.material.opacity-.365)<1e-6;
 }));
 await page.getByRole('button',{name:'前 Z',exact:true}).click();
 const pondPose=await pose();
 await page.keyboard.press('Alt+1');
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 await page.waitForFunction(()=>Object.values(window.releasedPond).every(Boolean));
 assert.equal(await page.locator('#node-count').innerText(),String(originalCount));
 assert.equal(await page.locator('#selection-label').innerText(),originalSelection);
 assert.deepEqual(await pose(),originalPose);await activeShade('solid');
 await page.locator('#window-switcher').click();await page.locator('#window-menu button').filter({hasText:'池畔测试 · 2 个物件'}).click();
 await rowLamp.waitFor();
 assert.equal(await page.locator('#place-name').innerText(),'池畔测试');
 assert.equal(await page.locator('#selection-label').innerText(),'木质路灯');
 assert.deepEqual(await pose(),pondPose);
 assert(await page.locator('#undo').isEnabled());
 // Track live resources and inject a thumbnail encoding failure before the cache fills.
 await page.evaluate(async()=>{
   window.liveDisposals=0;
   for(const root of [renderedScene.getObjectByName('Terrain'),renderedScene.getObjectByName('木质路灯')]){
     root.traverse(o=>{
       if(!o.isMesh)return;
       for(const r of [o.geometry,o.material,o.material.map].filter(Boolean))
         r.addEventListener('dispose',()=>window.liveDisposals++);
     });
   }
   const {GLTFLoader,GLTFExporter}=await import('/scene-effects.js'),load=GLTFLoader.prototype.loadAsync;
   GLTFLoader.prototype.loadAsync=async function(url,...args){
     const result=await load.call(this,url,...args);
     if(url.endsWith('/terrain-001.glb')){
       GLTFLoader.prototype.loadAsync=load;
       result.scene.traverse(o=>o.geometry?.addEventListener('dispose',()=>window.failedThumbReleased=true));
       const encode=HTMLCanvasElement.prototype.toDataURL;
       HTMLCanvasElement.prototype.toDataURL=function(...args){
         if(this.width!==210)return encode.apply(this,args);
         HTMLCanvasElement.prototype.toDataURL=encode;throw Error('缩略图编码测试');
       };
     }
     return result;
   };
   const original=GLTFExporter.prototype.parseAsync;
   GLTFExporter.prototype.parseAsync=async function(output,options){
     GLTFExporter.prototype.parseAsync=original;
     window.exportDisposals=0;
     output.traverse(o=>{
       if(!o.isMesh)return;
       for(const resource of [o.geometry,o.material,o.material.map].filter(Boolean))
         resource.addEventListener('dispose',()=>window.exportDisposals++);
     });
     await new Promise(resolve=>window.resumeExport=resolve);
     return original.call(this,output,options);
   };
 });
 await page.locator('#ready-only').uncheck();await page.locator('#asset-search').fill('Beyd_Tile_');
 await page.locator('.asset-card[data-asset-id="terrain-001"]').waitFor();
 await page.locator('#load-more').click();
 async function scrollThumbs(start,end){
   for(let i=start;i<end;i+=10){
     const tile=page.locator('.asset-card').nth(i+9);
     await tile.scrollIntoViewIfNeeded();await tile.locator('img').waitFor();
   }
 }
 await scrollThumbs(0,60);
 assert(await page.locator('.asset-card img').count()>=55);
 assert(await page.evaluate(()=>window.failedThumbReleased && window.liveDisposals===0));
 const heldGLB=page.waitForEvent('download',{timeout:120000});
 await page.locator('#export-glb').click();await page.waitForFunction(()=>!!window.resumeExport);
 await page.keyboard.press('Alt+1');
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 await page.locator('#load-more').click();await scrollThumbs(60,120);
 assert.equal(await page.evaluate(()=>window.exportDisposals),0);
 await page.evaluate(()=>window.resumeExport());
 assert.equal((await heldGLB).suggestedFilename(),'池畔测试.glb');
 await page.locator('#asset-search').fill('');await page.locator('#ready-only').check();
 await page.locator('.asset-card[data-asset-id="20002078"]').waitFor();
 await page.getByRole('tab',{name:'池畔测试',exact:true}).click();
 await page.locator('.document-tab[aria-selected="true"] .tab-close').click();
 await page.waitForFunction(()=>document.querySelectorAll('.document-tab').length===1);
 assert.equal(await page.locator('.document-tab').getAttribute('data-scene-id'),firstTab);
 assert.equal(await page.locator('#place-name').innerText(),firstName);
 await page.locator('#new-scene-tab').click();await page.locator('#place-name').filter({hasText:'未命名场景'}).waitFor();
 await page.evaluate(()=>{
   const dt=new DataTransfer();
   for(const name of ['拖入一','拖入二'])dt.items.add(new File([JSON.stringify({schema:'nahidagia/1',name,nodes:[]})],name+'.nahidagia.json'));
   document.querySelector('#viewport').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}));
 });
 await page.locator('#place-name').filter({hasText:'拖入二'}).waitFor();
 assert.equal(await page.locator('.document-tab').count(),4);
 const activeTab=page.locator('.document-tab[aria-selected=true]');
 await activeTab.evaluate(tab=>{window.lastOpenedTab=tab});
 await page.setViewportSize({width:701,height:844});
 await activeTab.focus();await activeTab.press('Home');
 await page.waitForFunction(expected=>document.activeElement.querySelector('#place-name')?.textContent===expected,firstName);
 await page.keyboard.press('End');await page.locator('#place-name').filter({hasText:'拖入二'}).waitFor();
 assert(await activeTab.evaluate(tab=>{
   const strip=tab.parentElement,a=tab.getBoundingClientRect(),b=strip.getBoundingClientRect();
   return tab===window.lastOpenedTab && strip.scrollWidth>strip.clientWidth && a.left>=b.left-1 && a.right<=b.right+1;
 }));
 await page.setViewportSize({width:1540,height:980});
 assert.equal(await page.locator('#open-scene-count').innerText(),'4');
 await page.keyboard.press('[');await page.locator('#place-name').filter({hasText:'拖入一'}).waitFor();
 await page.keyboard.press('Alt+ArrowRight');await page.locator('#place-name').filter({hasText:'拖入二'}).waitFor();
 const post=async(path,data)=>{
   const r=await context.request.post(base+path,{data,headers:{'X-NahidaGIAStudio':'1'}});
   assert.equal(r.status(),200);return r.json();
 };
 const gotoTab=async name=>{
   await page.getByRole('tab',{name,exact:true}).click();
   await page.waitForFunction(name=>document.querySelector('#place-name').textContent===name,name);
 };
 const rename=async name=>{
   await page.locator('#project-name').fill(name);await page.locator('#project-name').press('Tab');
 };
 await gotoTab('拖入一');
 const addressed=await page.locator('.document-tab[aria-selected=true]').getAttribute('data-scene-id');
 let releaseSave, heldSave;
 const gate=new Promise(resolve=>releaseSave=resolve), held=new Promise(resolve=>heldSave=resolve);
 await page.route('**/api/project',async route=>{
   if(route.request().method()==='POST'){heldSave();await gate}
   await route.continue();
 });
 await rename('后台已保存');await held;
 await gotoTab('拖入二');
 const saved=page.waitForResponse(r=>r.request().method()==='POST' && r.url()===base+'/api/project');
 releaseSave();const savedRevision=(await (await saved).json()).revision;
 await page.unroute('**/api/project');
 assert.equal(await page.locator('#place-name').innerText(),'拖入二');
 const remote=await post('/api/project/patch',{sceneId:addressed,revision:savedRevision,name:'外部修改'});
 assert(remote.revision>savedRevision);
 await gotoTab('外部修改');
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor();
 // Change the server revision immediately before the dirty tab's actual save.
 await page.route('**/api/project',async route=>{
   if(route.request().method()==='POST'){
     await post('/api/project/patch',{sceneId:addressed,revision:remote.revision,name:'外部新版'});
   }
   await route.continue();
 });
 const conflictResponse=page.waitForResponse(r=>r.url()===base+'/api/project' && r.status()===409);
 await rename('本地未保存');await conflictResponse;
 await page.locator('#save-state').filter({hasText:'保存冲突'}).waitFor();
 assert.match(await activeTab.getAttribute('title'),/保存冲突/);
 await page.unroute('**/api/project');
 const expectedError=errors.findIndex(s=>s.includes('409') && s.includes('Failed to load resource'));
 if(expectedError>=0)errors.splice(expectedError,1);
 await gotoTab('拖入二');
 const recoveredFile=page.waitForEvent('download');
 await post('/api/scenes/close',{sceneId:addressed});
 assert.equal(JSON.parse(fs.readFileSync(await (await recoveredFile).path(),'utf8')).name,'本地未保存');
 assert.equal(await page.locator('#place-name').innerText(),'拖入二');
 for(const name of ['拖入二','未命名场景']){
   await page.getByRole('tab',{name,exact:true}).click({button:'middle'});
   await page.getByRole('tab',{name,exact:true}).waitFor({state:'detached'});
 }
 assert.equal(await page.locator('.document-tab').count(),1);
 // Count actual geometry disposal while the real editor cache is under pressure.
 const models=boot.catalog.filter(a=>a.modelUrl && !a.primitive).slice(-54);
 const failedModel=models.pop();
 await page.evaluate(async({assets,failed})=>{
   const {GLTFLoader,Mesh,BoxGeometry,MeshBasicMaterial}=await import('/scene-effects.js');
   const original=GLTFLoader.prototype.loadAsync,urls=new Set(assets.map(a=>a.modelUrl));
   window.cacheProbe={created:0,disposed:0};
   GLTFLoader.prototype.loadAsync=async function(url,...args){
     if(url===failed.modelUrl)throw Error('测试模型读取失败');
     if(!urls.has(url))return original.call(this,url,...args);
     if(url===assets[0].modelUrl && !window.resumeModel)await new Promise(resolve=>window.resumeModel=resolve);
     const geometry=new BoxGeometry(4,2,3);
     window.cacheProbe.created++;
     geometry.addEventListener('dispose',()=>window.cacheProbe.disposed++);
     return {scene:new Mesh(geometry,new MeshBasicMaterial())};
   };
   window.restoreLoader=()=>GLTFLoader.prototype.loadAsync=original;
 },{assets:models,failed:failedModel});
 const components=models.map(a=>({id:'m'+a.id,assetId:a.id}));
 components[2].visible=false;components[3].locked=true;
 const cacheDoc={schema:'nahidagia/1',name:'缓存回归',nodes:components};
 await post('/api/scenes/open',{project:cacheDoc});
 await page.locator('#place-name').filter({hasText:'缓存回归'}).waitFor();
 const cacheRows=page.locator('.outliner-row');
 await cacheRows.first().click();
 const posX=page.getByRole('spinbutton',{name:'位置 X',exact:true});
 await posX.fill('11');await posX.press('Tab');
 await page.evaluate(()=>window.resumeModel());
 await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor();
 assert(await page.evaluate(()=>window.cacheProbe.created>48 && window.cacheProbe.disposed===0));
 assert.deepEqual(await page.evaluate(()=>{
   const b=renderedScene.getObjectByProperty('renderOrder',99).box;return [b.min.x,b.max.x];
 }),[9,13]);
 for(let i=1;i<4;i++)await cacheRows.nth(i).click({modifiers:['Shift']});
 const moved=await page.evaluate(()=>{
   const controls=renderedScene.children.find(o=>o.isTransformControlsRoot).controls;
   controls.dragging=true;controls.object.position.x+=5;
   controls.dispatchEvent({type:'objectChange'});controls.pointerUp(null);
   return renderedScene.getObjectByName('NahidaGIAStudio').children.slice(0,4).map(o=>o.position.x);
 });
 assert.deepEqual(moved,[16,5,0,0]);
 await page.getByRole('button',{name:'关闭场景 缓存回归'}).click();
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 assert(await page.evaluate(()=>window.cacheProbe.created-window.cacheProbe.disposed<=48));
 const broken={...cacheDoc,name:'组合失败',nodes:[{id:'group',assetId:'mixed'}],
   definitions:{mixed:{components:[...components,{id:'fail',assetId:failedModel.id}]}}};
 await post('/api/scenes/open',{project:broken});
 await page.locator('#load-status').filter({hasText:'模型预览失败'}).waitFor();
 assert(await page.evaluate(()=>window.cacheProbe.created-window.cacheProbe.disposed<=48));
 await page.getByRole('button',{name:'关闭场景 组合失败'}).click();
 await page.locator('#place-name').filter({hasText:firstName}).waitFor();
 await page.evaluate(()=>window.restoreLoader());
 console.log('GIA_TABS', originalCount, 'native land, water, night lamps and per-tab selection/camera restored');
 await shade('material').click();
 const gridView=page.getByRole('button',{name:'网格视图',exact:true});
 const listView=page.getByRole('button',{name:'列表视图',exact:true});
 const house=page.locator('.asset-card[data-asset-id="20002078"]');
 const tile=await house.boundingBox();
 assert.equal(await gridView.getAttribute('aria-pressed'),'true');
 await listView.click();
 assert.equal(await listView.getAttribute('aria-pressed'),'true');
 assert.equal(await page.locator('.asset-card img').count(),0);
 assert(await house.locator('.thumb svg').isVisible());
 assert.equal(await house.locator('.card-id').innerText(),'#20002078');
 const row=await house.boundingBox();
 assert(row.width>tile.width && row.height<tile.height,'compact single-column asset rows');
 // Real library asset insertion and numeric editing, followed by undo/redo.
 await house.dblclick();
 await gridView.click();
 assert.equal(await listView.getAttribute('aria-pressed'),'false');
 await page.locator('.asset-card img').nth(15).waitFor({timeout:60000});
 await page.getByRole('spinbutton',{name:'位置 X',exact:true}).fill('18');await page.getByRole('spinbutton',{name:'位置 X',exact:true}).press('Tab');
 await page.waitForTimeout(1000);await page.locator('#undo').click();await page.waitForTimeout(200);await page.locator('#redo').click();
 if(await page.getByRole('spinbutton',{name:'位置 X',exact:true}).inputValue()!=='18')throw Error('Numeric transform undo/redo failed');
 // Group two independent objects, scale uniformly, then recover editable parts.
 const countBefore=Number(await page.locator('#node-count').innerText());await page.locator('.outliner-row').nth(0).click();await page.locator('.outliner-row').nth(1).click({modifiers:['Shift']});await page.locator('#group').click();
 if(Number(await page.locator('#node-count').innerText())!==countBefore-1)throw Error('Grouping failed');
 for(const axis of ['X','Y','Z']){const field=page.getByRole('spinbutton',{name:'缩放 '+axis,exact:true});await field.fill('1.2');await field.press('Tab')}
 await page.locator('#ungroup').click();if(Number(await page.locator('#node-count').innerText())!==countBefore)throw Error('Ungrouping failed');
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor();
 assert.equal(await page.locator('#design-panel,#settings-dialog,.right-docks,[data-split="design"]').count(),0);
 const [toolbox,viewport,inspector]=await Promise.all(['#toolbox-panel','#viewport-wrap','#scene-panel'].map(s=>page.locator(s).boundingBox()));
 assert(viewport.y+viewport.height<=toolbox.y && toolbox.x===viewport.x && toolbox.width===viewport.width && toolbox.x+toolbox.width<=inspector.x);
 await page.locator('#tab-view').click();
 for(const pane of ['explorer','properties','toolbox']){
   await page.locator('[data-close="'+pane+'"]').click();
   assert(await page.locator('#'+pane+'-panel').isHidden());
   await page.locator('#ribbon-view [data-dock="'+pane+'"]').click();
   assert(await page.locator('#'+pane+'-panel').isVisible());
 }
 for(const [pane,key] of [['toolbox','ArrowUp'],['scene','ArrowLeft'],['explorer','ArrowDown']]){
   const target=page.locator('#'+pane+'-panel'), before=await target.boundingBox();
   await page.locator('[data-split="'+pane+'"]').press(key);
   const after=await target.boundingBox();
   assert(after.width>before.width || after.height>before.height,pane+' splitter');
 }
 for(const width of [1540,980,701,700,390]){
   await page.setViewportSize({width,height:844});
   assert(await page.evaluate(()=>{
     const box=id=>document.getElementById(id).getBoundingClientRect();
     const pill=box('viewport-shading'),selected=box('selection-toolbar');
     return document.body.scrollWidth<=innerWidth+1 && pill.right<box('view-selector').left &&
       (!selected.width || selected.right<=pill.left) && pill.left>=box('viewport').left;
   }),'viewport layout at '+width);
   if(width<=700){
     await page.locator('#ribbon-view [data-dock="properties"]').click();
     assert(await page.locator('#properties-panel').isVisible());
     await page.locator('[data-close="properties"]').click();
   }
 }
 await page.setViewportSize({width:1540,height:980});
 await page.locator('#reset-layout').click();
 await page.locator('#mcp-status').click();
 await page.locator('#mcp-dialog [data-mcp-snippet]').filter({hasText:'mcp_server.py'}).waitFor();
 assert.equal(await page.locator('#mcp-dialog :is(.mcp-table,[data-copy-prompt],[data-guide])').count(),0);
 for(const format of ['claudeCodeCli','mcpServersJson','vscodeMcpJson','codexToml','codexCli']){
   await page.locator('#mcp-dialog [data-mcp-format]').selectOption(format);
   assert((await page.locator('#mcp-dialog [data-mcp-snippet]').innerText()).includes('mcp_server.py'));
 }
 await page.locator('#mcp-run-selftest').click();
 await page.locator('[data-mcp-results]').filter({hasText:'自检通过'}).waitFor();
 await page.locator('#mcp-dialog .close').click();
 await page.locator('#tab-mcp').click();
 await page.locator('#mcp-quick-test').click();
 await page.locator('#mcp-dialog[open] [data-mcp-results]').filter({hasText:'自检通过'}).waitFor();
 await page.locator('#mcp-dialog .close').click();
 await page.locator('#tab-home').click();

 const current=await (await context.request.get(base+'/api/project')).json();
 const runtime=await (await context.request.get(base+'/api/mcp/status')).json();
 const bridge=boot.catalog.find(a=>a.exportable && !a.primitive && a.name==='木质桥梁');
 assert(bridge && canonical.has(bridge.id),'native bridge required');
 function mcpCall(name,args={}){
   const input=JSON.stringify({id:1,method:'tools/call',params:{name,arguments:args}});
   const child=spawnSync(runtime.pythonExecutable,[runtime.mcpServerPath,'--url',base],{input:input+'\n',encoding:'utf8',timeout:16000,windowsHide:true});
   assert.equal(child.status,0,child.stderr);
   const result=JSON.parse(child.stdout).result;
   assert(!result.isError,result.content[0].text);
   if(name==='viewport_capture'){
     const image=result.content[1];
     assert(image.type==='image' && image.mimeType==='image/jpeg' && image.data.startsWith('/9j/'));
   }
   return JSON.parse(result.content[0].text);
 }
 const patch=(revision,ops)=>mcpCall('scene_patch',{revision,ops});
 const first=patch(current.revision,{addNodes:[{assetId:bridge.id,name:'MCP 测试桥',position:[7,0,10]}]});
 await page.locator('.outliner-row').filter({hasText:'MCP 测试桥'}).waitFor({timeout:10000});
 patch(first.revision,{updateNodes:[{id:first.addedIds[0],name:'MCP 同步木桥',position:[12,0,10]}]});
 await page.locator('.outliner-row').filter({hasText:'MCP 同步木桥'}).click();
 assert.equal(await page.getByRole('spinbutton',{name:'位置 X',exact:true}).inputValue(),'12');
 await page.locator('#viewport #selection-label').filter({hasText:'MCP 同步木桥'}).waitFor();
 await page.locator('#mcp-status').filter({hasText:'scene_patch'}).waitFor();
 await page.waitForFunction(before=>parseInt(document.querySelector('#mcp-pill').textContent,10)>=before+2,runtime.telemetry.callCount);
 await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor({timeout:120000});
 const {project:savedProject}=await (await context.request.get(base+'/api/project')).json();
 assert.equal(savedProject.nodes.length,current.project.nodes.length+1);
 const oldView=mcpCall('viewport_get'),xy={x:.5,y:.5};
 assert.deepEqual(oldView.selectedIds,first.addedIds);
 const overhead=mcpCall('viewport_set',{mode:'toon',position:[250,50,250],target:[250,0,250]});
 assert.equal(overhead.shading.mode,'toon');
 const {hit}=mcpCall('viewport_pick',xy);
 assert(hit.canStand && hit.kind==='ground');
 if(boot.hasCharacterPreview){
   const placed=mcpCall('character_preview',{action:'place',...xy});
   assert.deepEqual(placed.character.position,hit.point);
 }
 const shot=mcpCall('viewport_capture',{atmosphere:'night',maxEdge:512});
 assert.equal(shot.capture.atmosphere,'night');assert.equal(Math.max(shot.capture.width,shot.capture.height),512);
 if(boot.hasCharacterPreview) assert.equal(mcpCall('character_preview',{action:'hide'}).character.state,'off');
 const restored=mcpCall('viewport_set',{mode:oldView.shading.mode,position:oldView.camera.position,target:oldView.camera.target});
 assert.equal(restored.atmosphere,oldView.atmosphere);
 assert.equal(restored.revision,oldView.revision);
 assert.deepEqual((await (await context.request.get(base+'/api/project')).json()).project,savedProject);
 // Export the actual composed GLB for independent Blender verification.
 const glbDownload=page.waitForEvent('download',{timeout:120000});await page.locator('#export-glb').click();const glb=await glbDownload;await glb.saveAs(path.join(out,'browser-scene.glb'));
 const exportResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/export'&&r.request().method()==='POST');await page.locator('#export').click();const exportResult=await exportResponse;if(!exportResult.ok())throw Error('Static GIA export failed: '+exportResult.status());const {report}=await exportResult.json();if(report.exportMode!=='static_entities'||report.staticEntities!==savedProject.nodes.length||report.dynamicEntities!==0||report.decorationComponents!==0||report.groups.length||report.checks.parents!==0||report.checks.entities!==savedProject.nodes.length)throw Error('Default export still contains a dynamic parent or decorations');await page.locator('.download-button').waitFor({timeout:60000});if(!await page.locator('.export-counts').innerText().then(t=>t.includes('独立静态单位')&&t.includes('动态父实体')))throw Error('Static export summary was not shown');
 const giaDownload=page.waitForEvent('download');
 await page.locator('#export-dialog .download-button').click();
 const gia=await giaDownload;
 assert(gia.suggestedFilename().endsWith('.gia'));
 const giaPath=path.join(out,'browser-scene.gia');
 await gia.saveAs(giaPath);
 assert.equal(require('node:crypto').createHash('sha256').update(fs.readFileSync(giaPath)).digest('hex'),report.sha256);
 await page.screenshot({path:path.join(out,'03-gia-checks.png')});
 await page.locator('#export-dialog .close').click();
 // Exercise unknown-template blocking using a local terrain tile from the real catalog.
 await page.locator('[data-category="地块"]').click();await page.locator('#ready-only').uncheck();const terrain=page.locator('.asset-card').first();await terrain.locator('.unbound-tag').filter({hasText:'待绑定'}).waitFor();await terrain.dblclick();await page.locator('#export').click();await page.locator('.blocked-list').waitFor({timeout:30000});console.log('UNBOUND_BLOCKED',await page.locator('.blocked-list').innerText());await page.locator('#export-dialog .close').click();await page.locator('#delete').click();
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor({timeout:15000});await page.reload();await page.locator('#loading-overlay').waitFor({state:'hidden'});await page.locator('#load-status').filter({hasText:'模型已就绪'}).waitFor({timeout:120000});
 const stats=await page.locator('#object-stats').innerText();
 const sceneFile=(name,notes)=>({name:name+'.nahidagia.json',mimeType:'application/json',
   buffer:Buffer.from(JSON.stringify({schema:'nahidagia/1',name,nodes:[],design:{notes}}))});
 await page.locator('#project-file').setInputFiles([sceneFile('小场景',''),sceneFile('大场景','池'.repeat(24000))]);
 await page.locator('#place-name').filter({hasText:'大场景'}).waitFor();
 await page.evaluate(()=>{
   window.lifecycleWrites=[];
   const fetchNormally=window.fetch;
   window.fetch=async (url,options)=>{
     if(url!=='/api/project' || options?.method!=='POST')return fetchNormally(url,options);
     const body=JSON.parse(options.body);
     lifecycleWrites.push({keepalive:!!options.keepalive,sceneId:body.sceneId,name:body.project.name,revision:body.revision});
     const response=await fetchNormally(url,options);
     if(lifecycleWrites.length===1)await new Promise(resolve=>window.releaseWrite=resolve);
     return response;
   };
   window.renameForTest=name=>{
     const field=document.querySelector('#project-name');
     field.value=name;field.dispatchEvent(new Event('change'));
   };
   renameForTest('大场景一');
   Object.defineProperty(document,'hidden',{value:true,configurable:true});
   document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;
 });
 await page.waitForFunction(()=>!!window.releaseWrite);
 await page.evaluate(()=>{
   renameForTest('大场景二');dispatchEvent(new PageTransitionEvent('pagehide'));releaseWrite();
 });
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor();
 const largeWrites=await page.evaluate(()=>lifecycleWrites);
 assert.deepEqual(largeWrites.map(w=>[w.keepalive,w.name]),[[false,'大场景一'],[false,'大场景二']]);
 assert(largeWrites[1].revision>largeWrites[0].revision);
 await page.locator('.document-tab').filter({hasText:'小场景'}).click();
 await page.locator('#place-name').filter({hasText:'小场景'}).waitFor();
 await page.evaluate(()=>{renameForTest('小场景离开');dispatchEvent(new PageTransitionEvent('pagehide'))});
 assert.equal(await page.evaluate(()=>lifecycleWrites.at(-1).keepalive),true);
 await page.locator('#save-state').filter({hasText:'已保存本机'}).waitFor();
 page.once('dialog',dialog=>dialog.accept());
 await page.evaluate(()=>{renameForTest('离开前最后修改');location.assign('/guide')});
 await page.waitForURL('**/guide');
 const afterLeave=await (await context.request.get(base+'/api/project')).json();
 assert.equal(afterLeave.project.name,'离开前最后修改');
 console.log('PASS UTF-8 keepalive budget, in-flight edit, hidden/pagehide flush and real navigation');
 const result={errors,stats,exportMode:report.exportMode,staticEntities:report.staticEntities,dynamicEntities:report.dynamicEntities,decorationComponents:report.decorationComponents,glbBytes:fs.statSync(path.join(out,'browser-scene.glb')).size,giaBytes:fs.statSync(giaPath).size};fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));await browser.close();if(errors.length)process.exitCode=1;
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1});
