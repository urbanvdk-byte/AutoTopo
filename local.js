const worker=new Worker("worker.js"), waiting=new Map();
let number=0;
worker.onmessage=({data:{key,value,error}})=>{
 const {resolve,reject}=waiting.get(key);
 waiting.delete(key);
 if(error){
   console.error(error);
   reject(new Error(error.split('\n').filter(Boolean).pop().replace(/^ValueError: /,'')));
 }else resolve(value);
};
worker.onerror=()=>{for(const r of waiting.values())r.reject(new Error("Не загрузились модули расчёта. Обновите страницу."));waiting.clear()};
function compute(op,params){
 return new Promise((resolve,reject)=>{
  const key=++number;
  waiting.set(key,{resolve,reject});
  worker.postMessage({key,op,mode,scale:el('scale').value,hidden:[...hidden],...params});
 });
}
const db=new Promise((resolve,reject)=>{
 const r=indexedDB.open('AutoTopo-v1',1);
 r.onupgradeneeded=()=>{for(const name of ['plans','history'])r.result.createObjectStore(name,{keyPath:'id'})};
 r.onsuccess=()=>resolve(r.result);
 r.onerror=()=>reject(r.error);
});
async function read(store,key){
 const s=(await db).transaction(store).objectStore(store);
 return new Promise((resolve,reject)=>{
  const r=key?s.get(key):s.getAll();
  r.onsuccess=()=>resolve(r.result);
  r.onerror=()=>reject(r.error);
 });
}
async function loadPlan(key){
 if(key==='demo')return (await fetch('plan.json')).json();
 return key?read('plans',key):null;
}
async function savePlan(p){
 const {id,date,cfg,parent}=p;
 const tx=(await db).transaction(['plans','history'],'readwrite');
 tx.objectStore('plans').put(p);
 tx.objectStore('history').put({id,date,cfg,parent});
 await new Promise((ok,no)=>{tx.oncomplete=ok;tx.onabort=()=>no(tx.error)});
 return {id};
}
async function api(url,body){
 const [route,query]=url.split('?'), [op,key]=route.split('/');
 if(op==='history')return [...(await read('history')).sort((a,b)=>b.date.localeCompare(a.date)),{id:'demo',cfg:{q:'Калинина, 82 и 84',radius:100,mode:'box',sheetScale:500},date:'2026-12-12'}];
 if(op==='interpret')return {command:body.text};
 if(op==='map'&&key==='demo'&&mode==='topo'&&el('scale').value==='500')return (await fetch('view.json')).json();
 if(op==='projects'){
   body.sheetScale=+el('scale').value;
   if(body.q!==data.cfg.q&&!body.q.match(/калинина.*8[24]/i))body.sources=body.sources.filter(s=>s==='osm');
   return savePlan(await compute(op,{plan:await loadPlan(body.parent),body,id:crypto.randomUUID(),layers:Object.keys(names).filter(k=>!['PROJECT_BOUNDARY','GRID','DIMENSIONS','VERTICES'].includes(k)&&!k.endsWith('TEXT'))}));
 }
 const plan=await loadPlan(key);
 if(op==='restore'){
  plan.id=crypto.randomUUID();plan.date=new Date().toISOString();plan.parent=new URLSearchParams(query).get('parent');
  Object.assign(plan.report,{version:plan.id,parent:plan.parent});
  return savePlan(plan);
 }
 return compute(op,{plan,body});
}
async function generate(formats){
 const plan=await loadPlan(id);
 plan.report.measurements=data.report.measurements;
 const files=await compute('export',{plan,formats});
 return Object.fromEntries(Object.entries(files).map(([k,b])=>[k,Uint8Array.from(atob(b),c=>c.charCodeAt(0))]));
}
async function raster(svg,pdf){
 const img=new Image();
 img.src=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
 try{await img.decode()}finally{URL.revokeObjectURL(img.src)}
 const [,w,h]=new TextDecoder().decode(svg.slice(0,200)).match(/width="([.\d]+)mm" height="([.\d]+)mm"/);
 const c=document.createElement('canvas');
 c.width=5000;c.height=Math.round(c.width*h/w);
 const ctx=c.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(img,0,0,c.width,c.height);
 if(pdf){
  if(Math.max(+w,+h)>5080)throw Error('Выберите более мелкий масштаб для PDF');
  const doc=new jspdf.jsPDF({unit:'mm',format:[+w,+h],orientation:+w>=+h?'l':'p'});
  doc.addImage(c.toDataURL('image/jpeg',.98),'JPEG',0,0,+w,+h);
  return new Uint8Array(doc.output('arraybuffer'));
 }
 return new Uint8Array(await (await new Promise(r=>c.toBlob(r))).arrayBuffer());
}
async function download(fmt){
 dlg.close();
 toast("Подготовка "+fmt.toUpperCase()+"…");
 const files=await generate(fmt==='zip'?['svg','csv','json','dxf','geojson']:['pdf','png'].includes(fmt)?['svg']:[fmt]);
 if(['zip','png','pdf'].includes(fmt))files[fmt==='pdf'?'pdf':'png']=await raster(files.svg,fmt==='pdf');
 const buf=fmt==='zip'?fflate.zipSync(Object.fromEntries(Object.entries(files).map(([k,v])=>['plan.'+k,v]))):files[fmt];
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([buf]));
 a.download='AutoTopo.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),60000);
 toast('Файл готов');
}
