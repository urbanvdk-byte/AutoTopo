importScripts("runtime/pyodide.js");
async function start(){
 const py=await loadPyodide({indexURL:new URL('runtime/',location.href).href});
 await Promise.all([py.loadPackage(['shapely','pyproj']),...['topo','signs','terrain','engine'].map(async n=>{
   py.FS.writeFile(n+'.py',await (await fetch(n+'.py')).text())
 })]);
 py.runPython("from engine import run");
 return py;
}
let queue=start();
onmessage=({data})=>{
 queue=queue.then(async py=>{
  try{
   py.globals.set('request',JSON.stringify(data));
   const value=await py.runPythonAsync("await run(request)");
   postMessage({key:data.key,value:JSON.parse(value)});
  }catch(e){postMessage({key:data.key,error:String(e)})}
  return py;
 },e=>{postMessage({key:data.key,error:String(e)});throw e});
}
