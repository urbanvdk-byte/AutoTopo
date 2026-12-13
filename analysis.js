// Z12 Terrarium, plus locally indexed Meta/WRI crown maxima in z15 tiles.
function world(lon,lat){
  return [(lon+180)/360,(1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)/2];
}
async function requestData(url){
  const res=await fetch(url,{signal:AbortSignal.timeout(14000)});
  if(!res.ok)throw Error('HTTP '+res.status);
  return res;
}
async function elevationGrid([west,south,east,north]){
  const n=2**20;
  const x0=Math.floor(west*n)-2,y0=Math.floor(north*n)-2;
  const width=Math.ceil(east*n)-x0+2,height=Math.ceil(south*n)-y0+2;
  const grid=Array.from({length:height},()=>Array(width).fill(null));
  const pending=[];
  async function tile(x,y){
    const bundled=x>=3547&&x<=3549&&y>=1501&&y<=1504;
    const url=bundled?'data/dem/'+x+'-'+y+'.png':
      'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/12/'+x+'/'+y+'.png';
    const img=await createImageBitmap(await (await requestData(url)).blob(),{colorSpaceConversion:'none'});
    const c=document.createElement('canvas');
    c.width=c.height=256;
    const context=c.getContext('2d');
    context.drawImage(img,0,0);img.close();
    const rgba=context.getImageData(0,0,256,256).data;
    for(let j=0;j<height;j++)for(let i=0;i<width;i++){
      const u=x0+i-x*256,v=y0+j-y*256;
      if(u<0||v<0||u>=256||v>=256)continue;
      const k=(v*256+u)*4;
      const z=rgba[k]*256+rgba[k+1]+rgba[k+2]/256-32768;
      if(rgba[k+3]&&z>=-500&&z<9000)grid[j][i]=z;
    }
  }
  for(let x=Math.floor(x0/256);x<=Math.floor((x0+width-1)/256);x++)
    for(let y=Math.floor(y0/256);y<=Math.floor((y0+height-1)/256);y++)pending.push(tile(x,y));
  await Promise.all(pending);
  if(!grid.some(row=>row.some(z=>z!==null)))throw Error('Нет высот');
  return {x0,y0,grid};
}
async function crowns(box){
  const [west,south,east,north]=box.map(v=>v*32768);
  if(west<28380||east>=28400||north<12008||south>=12040)return null;
  const index=await (await requestData('data/peaks.json')).json();
  const result=[];
  for(let i=Math.floor(west);i<=east;i++)for(let j=Math.floor(north);j<=south;j++){
    for(const code of index[i+'-'+j]){
      const x=i+((code&1023)+.5)/1024,y=j+(((code>>10)&1023)+.5)/1024;
      if(x>=west&&x<=east&&y>=north&&y<=south)result.push([x/32768,y/32768,code>>20]);
    }
  }
  return result;
}
async function enrich(plan,building=false){
  const corners=await compute('extent',{plan});
  const xy=corners.map(p=>world(...p));
  const xs=xy.map(p=>p[0]),ys=xy.map(p=>p[1]);
  const box=[Math.min(...xs),Math.max(...ys),Math.max(...xs),Math.min(...ys)];
  const [dem,trees]=await Promise.allSettled([elevationGrid(box),crowns(box)]);
  const warnings=[];
  if(!dem.value)warnings.push('Рельеф недоступен');
  if(!trees.value)warnings.push(trees.status==='rejected'?'Не загрузились кроны':'Кроны вне покрытия Владивостока');
  if(!dem.value&&!trees.value)return [plan,warnings.join('. ')];
  const next=await compute('analyse',{plan,building,dem:dem.value||null,trees:trees.value||null,id:crypto.randomUUID()});
  const counts=next.report.layers;
  if(trees.value)warnings.unshift('Возможных деревьев — '+(counts.CROWNS||0));
  if(dem.value)warnings.unshift(next.report.sources.dem?'Рельеф загружен':'Сохранены горизонтали из файла');
  return [next,warnings.join('. ')];
}
async function analyseCurrent(){
  if(busy||!data)return;
  busy=true;
  const original=id,view=[x,y,z];
  try{
    toast('Проверяю рельеф и кроны…');
    const [plan,note]=await enrich(await loadPlan(original));
    if(original!==id)return;
    if(plan.id!==original){
      await savePlan(plan);hidden.delete('CROWNS');
      await openPlan(plan.id);[x,y,z]=view;draw();
    }
    toast(note);
  }finally{busy=false}
}
