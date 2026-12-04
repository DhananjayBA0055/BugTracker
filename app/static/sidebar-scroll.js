(function(){
  const storageKey='bancapp.sidebar.scrollTop';
  let saved=0,current=null;
  try{
    const stored=sessionStorage.getItem(storageKey);
    if(stored!==null){const value=Number(stored);if(Number.isFinite(value)&&value>=0)saved=value}
  }catch(_){}
  function save(value){
    saved=value;
    try{sessionStorage.setItem(storageKey,String(value))}catch(_){}
  }
  function restore(side){
    side.scrollTop=saved;
    const active=side.querySelector('.nav-item.active');
    if(!active)return;
    const sideRect=side.getBoundingClientRect(),activeRect=active.getBoundingClientRect();
    if(activeRect.top<sideRect.top||activeRect.bottom>sideRect.bottom)active.scrollIntoView({block:'nearest'});
  }
  document.addEventListener('scroll',e=>{const t=e.target;if(t&&t.classList&&t.classList.contains('sidebar'))save(t.scrollTop)},true);
  new MutationObserver(()=>{
    if(document.querySelector('.login-page')){saved=0;try{sessionStorage.removeItem(storageKey)}catch(_){}}
    const side=document.querySelector('.sidebar');
    if(side&&side!==current){current=side;restore(side)}
    else if(!side)current=null;
  }).observe(document.getElementById('app')||document.body,{childList:true,subtree:true});
})();
