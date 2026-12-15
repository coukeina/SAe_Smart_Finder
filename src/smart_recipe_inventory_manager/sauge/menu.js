(() => {
  const home = document.querySelector('#login');
  const css = document.createElement('style');
  css.textContent = `
  .sf-app-header:has(sf-profile){display:flex!important;align-items:center!important;justify-content:space-between!important;flex-wrap:nowrap!important;overflow:visible!important}
  .sf-app-header:has(sf-profile)>*:has(.sf-user-label,.sf-logout-form),.sf-app-header:has(sf-profile)>.sf-user-label{display:none!important}
  .sf-app-header:has(sf-profile)>*:has(.sf-logo){min-width:0!important}
  @media(max-width:540px){.sf-app-header .sf-logo{font-size:17px!important;gap:2px!important}.sf-app-header .sf-logo svg{width:23px!important}}
  `;
  document.head.append(css);
  function mount(header, user) {
    if (!user || header.querySelector('sf-profile')) return;
    const host = document.createElement('sf-profile');
    const root = host.attachShadow({mode:'open'});
    root.innerHTML = `<style>
    :host{display:block;flex:none;color:#203e30;font:15px Arial,sans-serif}
    button,a{display:block;font:inherit;color:inherit;cursor:pointer;background:none;text-decoration:none;border:none;text-align:left;padding:13px;border-radius:12px}
    button{width:100%}button:hover,a:hover{background:#e5ebd9}
    #toggle{background:#244934;color:white;display:flex;align-items:center;gap:9px;border-radius:32px;padding:13px 17px}
    #toggle:hover{background:#426144}
    span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:min(23vw,200px)}
    #panel,dialog{color:#203e30;background:#fffdf7;border:1px solid #d6ddca;border-radius:18px;padding:8px;box-shadow:0 12px 42px #203e3028}
    #panel{position:fixed;inset:auto;margin:0;width:min(220px,82vw);max-height:70vh;overflow:auto}
    form{border-top:1px solid #d6ddca;margin:0}form button{color:#93442b}
    dialog{padding:24px;width:min(350px,72vw);overflow-wrap:anywhere}dialog::backdrop{background:#203e3055}
    dialog button{background:#e5ebd9;text-align:center}h2{font:26px Georgia;margin:0}p{line-height:1.55;white-space:pre-line}
    </style>
    <button id="toggle" aria-expanded="false" aria-controls="panel"><span></span><svg width="13" height="9" aria-hidden="true"><path d="M1 1l5 5 5-5" fill="none" stroke="currentColor" stroke-width="2"/></svg></button>
    <div id="panel" popover="auto"><button>Mon compte</button><button>Informations</button>
    <a href="/">Accueil</a><form action="/auth/logout" method="post"><button>Déconnexion</button></form></div>
    <dialog aria-labelledby="titre"><h2 id="titre"></h2><p></p><button>Fermer</button></dialog>`;
    const get = s => root.querySelector(s);
    const toggle = get('#toggle'), panel = get('#panel'), dialog = get('dialog');
    get('span').textContent = user.first?.trim() || user.email;
    toggle.popoverTargetElement = panel;
    function position(){
      const box = toggle.getBoundingClientRect();
      panel.style.top = (box.bottom+8)+'px';
      panel.style.right = Math.max(8,innerWidth-box.right)+'px';
    }
    panel.onbeforetoggle = e => {
      position();
      toggle.setAttribute('aria-expanded',e.newState==='open');
    };
    const cleanup = new AbortController();
    for(const event of ['scroll','resize']) window.addEventListener(event,()=>{
      if(!host.isConnected) cleanup.abort();
      else if(panel.matches(':popover-open')) position();
    },{capture:true,signal:cleanup.signal});
    root.querySelectorAll('#panel > button').forEach((button,i)=>{
      button.onclick = ()=>{
        panel.hidePopover();
        get('h2').textContent = button.textContent;
        get('p').textContent = i ? 'SmartFinder t’aide à cuisiner les aliments disponibles. Dans Mon frigo, ajoute tes produits. Consulte Inventaire pour les retrouver et Recettes pour choisir un plat.' : [user.full?.trim(),user.email].filter(Boolean).join('\n');
        dialog.showModal();
      };
    });
    get('dialog button').onclick = ()=>dialog.close();
    dialog.onclose = ()=>toggle.focus();
    if(home){
      home.replaceWith(host);
      get('a').remove();
      document.querySelector('#start').href='/app/';
    } else {
      header.append(host);
      header.querySelector('.sf-user-label')?.setAttribute('hidden','');
      header.querySelector('.sf-logout-form')?.setAttribute('hidden','');
    }
  }
  async function init(){
    const response = await fetch('/session-sauge',{cache:'no-store'});
    if(!response.ok) return;
    const user = await response.json();
    if(!user) return;
    const attach = ()=>{
      const header = document.querySelector('.sf-app-header');
      if(header) mount(header,user);
    };
    attach();
    if(!home) new MutationObserver(attach).observe(document.body,{subtree:true,childList:true});
  }
  init().catch(console.error);
  window.addEventListener('pageshow',e=>{if(e.persisted) location.reload()});
})();
