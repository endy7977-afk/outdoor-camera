(function(global){
  let catalogPromise=null;
  const dataPromises=new Map();
  async function fetchJson(path){
    const response=await fetch(path,{cache:"no-store"});
    if(!response.ok)throw new Error("HTTP "+response.status+" · "+path);
    return response.json();
  }
  async function catalog(){
    if(!catalogPromise)catalogPromise=fetchJson("data/camera-database.json");
    try{return await catalogPromise;}catch(error){catalogPromise=null;throw error;}
  }
  async function load(category){
    const manifest=await catalog();
    const path=manifest.datasets?.[category]||manifest.datasets?.all;
    if(!path)throw new Error("카테고리 데이터 경로가 없습니다: "+category);
    if(!dataPromises.has(path))dataPromises.set(path,fetchJson(path));
    try{
      const data=await dataPromises.get(path);
      return Array.isArray(data)?data:data;
    }catch(error){dataPromises.delete(path);throw error;}
  }
  global.CameraDatabase={load};
})(window);
