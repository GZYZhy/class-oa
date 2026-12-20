/** 通过实际页面与演示数据拍摄。失败项只记清单，不覆盖已有图片。 */
import {createRequire} from 'node:module';import os from 'node:os';import fs from 'node:fs';import path from 'node:path';
const require=createRequire(import.meta.url);
let playwrightModule=process.env.PLAYWRIGHT_MODULE;
if(!playwrightModule){const cache=path.join(os.homedir(),'.npm/_npx');playwrightModule=fs.existsSync(cache)?fs.readdirSync(cache).map(id=>path.join(cache,id,'node_modules/playwright')).find(p=>fs.existsSync(path.join(p,'package.json'))):null;}
const {chromium}=require(playwrightModule||'playwright');
const base=process.env.SCREENSHOT_URL||'http://127.0.0.1:5191',out=process.env.SCREENSHOT_DIR||'/tmp/class-oa-shots';
const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_PATH || undefined});
const context=await browser.newContext({viewport:{width:1440,height:1080},acceptDownloads:true});
const login=await context.request.post(base+'/api/auth/login',{data:{student_no:'20260001',password:'010001'}});if(!login.ok())throw Error(await login.text());
const adminApi=await browser.newContext();await adminApi.request.post(base+'/api/auth/login',{data:{student_no:'20260001',password:'010001'}});
const page=await context.newPage();page.setDefaultTimeout(5000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
let lastRole='admin';
const exact=(role,name)=>page.getByRole(role,{name,exact:true,disabled:false});
let navigation=0;
async function go(route){if(route.startsWith('@')){const [kind,id]=route.slice(1).split('/');if(kind==='qr'){const d=await (await adminApi.request.get(base+`/api/checkins/${id}/qr`)).json();const u=new URL(d.link,base);route=u.hash.slice(1)||(u.pathname+u.search)}else {const api=kind==='vote'?'polls':'collections';const d=await (await adminApi.request.get(base+`/api/${api}/${id}`)).json();route=`/share/${kind}/${d.share_token}`}}await page.goto(base+'/?capture='+ ++navigation+'#'+route);await page.waitForTimeout(650);}
async function tab(name){await page.getByRole('tab').filter({hasText:name}).first().click();await page.waitForTimeout(350)}
async function click(name){await exact('button',name).filter({visible:true}).first().click();await page.waitForTimeout(350)}
async function shot(name, resetScroll){await page.evaluate(()=>document.activeElement?.blur());await page.waitForTimeout(350);if(resetScroll)await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}));const messages=await page.locator('.el-message--error').allTextContents();if(messages.length)throw Error(messages.join(';'));await page.screenshot({path:path.join(out,name+'.png'),fullPage:true});console.log('截图 '+name)}
if(process.argv[2]==='inventory'){
 const inventory={};for(const route of ['/students','/schedule','/attendance','/vote','/review','/admin','/admin-ops','/admin-security','/my-info','/leave','/certificate','/ev-pass','/feedback','/announcements','/downloads']){
 await go(route);inventory[route]={tabs:await page.getByRole('tab').allTextContents(),buttons:await page.getByRole('button').filter({visible:true}).allTextContents()};}
 fs.writeFileSync(out+'/inventory.json',JSON.stringify(inventory,null,2));console.log(JSON.stringify(inventory));await browser.close();process.exit();
}
const jobs=JSON.parse(fs.readFileSync(new URL('./manifest.json',import.meta.url)));
const filter=process.argv[2];const report=[];
for(const job of jobs.filter(j=>!filter||j.group===filter||j.name===filter)){
 const start=Date.now();try{
 const role=job.public?'public':(job.role||'admin');if(role!==lastRole){if(role==='public')await context.clearCookies();else {const r=await context.request.post(base+'/api/auth/login',{data:{student_no:role==='student'?'20260002':'20260001',password:role==='student'?'010002':'010001'}});if(!r.ok())throw Error(await r.text())}lastRole=role;}
 await page.setViewportSize(job.mobile&&!job.row?{width:390,height:844}:{width:1440,height:1080});await go(job.route);
 for(const name of job.tabs||[])await tab(name);
 for(const name of job.buttons||[])await click(name);
 for(const name of job.menus||[]){await exact('menuitem',name).click();await page.waitForTimeout(350)}
 if(job.row){const row=page.locator('.el-table__body-wrapper tr').filter({hasText:job.row.text}).first();await row.getByRole('button',{name:job.row.button,exact:true}).click();await page.waitForTimeout(500)}
 for(const name of job.menusAfter||[]){await exact('menuitem',name).click();await page.waitForTimeout(350)}
 for(const name of job.after||[])await click(name);
 for (const [label, option] of Object.entries(job.selects || {})) {
   await page.locator('.el-select').filter({has: exact('combobox', label)}).click();
   await exact('option', option).click();
 }
 for (const label of job.labelButtons || []) await exact('button', label).click();
 if(job.afterPrefix){await page.getByRole('button').filter({hasText:job.afterPrefix}).first().click();await page.waitForTimeout(300)}
 if(job.afterRadio)await page.getByText(job.afterRadio,{exact:true}).filter({visible:true}).click();
 for(const name of job.texts||[]){await page.getByText(name,{exact:true}).filter({visible:true}).first().click();await page.waitForTimeout(400)}
 if(job.titleButton){await page.getByTitle(job.titleButton,{exact:true}).click();await page.waitForTimeout(350)}
 if(job.scheduleSelect){await page.locator('.attendance-schedule-picker .el-select').click();await page.getByRole('option').filter({hasText:'晚自习'}).first().click();await page.waitForTimeout(350)}
 if(job.upload){await page.locator('.el-dialog input[type=file]').first().setInputFiles(path.join(out,job.upload));await page.waitForTimeout(400);if(job.preview)await click(typeof job.preview==='string'?job.preview:'下一步：预览');await page.waitForTimeout(500)}
 if(job.mobile&&job.row)await page.setViewportSize({width:390,height:844});
 if(job.scrollBlock)await page.locator('.channel-block').filter({hasText:job.scrollBlock}).first().evaluate(el=>el.scrollIntoView({block:'center'}));
 if(job.scroll)await page.getByText(job.scroll,{exact:true}).filter({visible:true}).first().evaluate(el=>el.scrollIntoView({block:'center'}));
 if(job.input)for(const [placeholder,value] of Object.entries(job.input))await page.getByPlaceholder(placeholder,{exact:true}).fill(value);
 if(job.loginTwofa){await click('登 录');await page.getByPlaceholder('6 位验证码，或恢复码').waitFor()}
 if(job.exportProgress){await page.getByText('同时打包申请材料和已上传成品',{exact:true}).click();await click('开始导出');await page.waitForFunction(()=>{const e=document.querySelector('.el-progress__text');return e&&parseInt(e.textContent)>15&&parseInt(e.textContent)<95},{},{timeout:20000})}
 if(job.waitCanvas){await page.locator('.el-dialog canvas').first().waitFor({state:'visible',timeout:15000});await page.waitForFunction(()=>{const c=document.querySelector('.el-dialog canvas');if(!c?.width||!c.height)return false;const p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let n=0;for(let i=0;i<p.length;i+=64)if(p[i+3]>100&&p[i]<220&&p[i+1]<220&&p[i+2]<220)n++;return n>20},{},{timeout:15000});await page.waitForTimeout(500)}
 if (job.waitHeading) await exact('heading', job.waitHeading).waitFor();
 if (job.waitDialog) await exact('dialog', job.waitDialog).waitFor();
 if (job.waitImage) await page.getByAltText(job.waitImage, {exact: true}).waitFor();
 await shot(job.name, job.resetScroll);report.push({name:job.name,ok:true,ms:Date.now()-start});
 }catch(e){console.log('失败 '+job.name+' '+e.message.split('\n')[0]);report.push({name:job.name,ok:false,error:e.message,buttons:await page.getByRole('button').filter({visible:true}).allTextContents(),tabs:await page.getByRole('tab').allTextContents()});await page.screenshot({path:out+'/failed-'+job.name+'.png',fullPage:true}).catch(()=>{});}
}
fs.writeFileSync(out+'/report-'+(filter||'all')+'.json',JSON.stringify({report,errors},null,2));await browser.close();
