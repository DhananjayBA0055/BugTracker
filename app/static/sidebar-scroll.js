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
  function restore(menu){
    menu.scrollTop=saved;
    const active=menu.querySelector('.nav-item.active');
    if(!active)return;
    const menuRect=menu.getBoundingClientRect(),activeRect=active.getBoundingClientRect();
    if(activeRect.top<menuRect.top||activeRect.bottom>menuRect.bottom)active.scrollIntoView({block:'nearest'});
  }
  document.addEventListener('scroll',e=>{const t=e.target;if(t&&t.classList&&t.classList.contains('sidebar-menu'))save(t.scrollTop)},true);
  new MutationObserver(()=>{
    if(document.querySelector('.login-page')){saved=0;try{sessionStorage.removeItem(storageKey)}catch(_){}}
    const menu=document.querySelector('.sidebar-menu');
    if(menu&&menu!==current){current=menu;restore(menu)}
    else if(!menu)current=null;
  }).observe(document.getElementById('app')||document.body,{childList:true,subtree:true});
})();
