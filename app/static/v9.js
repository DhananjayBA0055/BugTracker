/* Release 4.2 — sign-in: password, email code, Authenticator MFA, recovery codes, forgot/reset password.
   Replaces loginPage() from app.js; every request goes through call() because api() treats any 401 as "session expired". */
(function(){
const COOLDOWN=30;
const auth={view:'credentials',mode:'password',email:'',challenge:'',method:'',recovery:false,enroll:null,codes:[],session:null,notice:'',noticeKind:'ok',resendAt:0,ticker:null,
  options:{email_codes:true,password_reset:true,mfa_required:true}};

const existingShell=shell;
shell=function(){
  existingShell();
  const user=state.user,time=state.loginTime?new Date(state.loginTime).toLocaleString():'';
  const actions=$('.top-actions'),avatar=$('.top-actions > .avatar');
  if(!actions||!avatar)return;
  actions.insertAdjacentHTML('beforeend',`<div class="login-time-pill" ${time?'':'hidden'}><i class="fa-solid fa-calendar-days" aria-hidden="true"></i><strong class="login-time-label">Login Time</strong><time datetime="${attr(state.loginTime||'')}">${esc(time)}</time></div><div class="account-menu-wrap"><button type="button" class="account-menu-trigger" data-account-toggle aria-controls="account-menu" aria-haspopup="menu" aria-expanded="false" aria-label="Account menu for ${attr(user.name)}">${userAvatar(user.name)}<i class="fa-solid fa-chevron-down account-chevron" aria-hidden="true"></i></button><div class="account-menu" id="account-menu" role="menu" aria-label="Account menu" hidden><div class="account-menu-profile" role="none"><strong>${esc(user.name)}</strong><span>${esc(user.email||'')}</span><small>${esc(String(user.role||'').replaceAll('_',' ').replace(/\b\w/g,letter=>letter.toUpperCase()))}</small></div><button type="button" class="account-menu-item" role="menuitem" data-page="settings"><i class="fa-solid fa-gear" aria-hidden="true"></i><span>Settings</span></button><button type="button" class="account-menu-item account-menu-logout" role="menuitem" data-action="logout"><i class="fa-solid fa-right-from-bracket" aria-hidden="true"></i><span>Logout</span></button></div></div>`);
  avatar.remove();
};

let accountMenuCloseTimer,ignoreAccountFocus=false;
function openAccountMenu(){
  clearTimeout(accountMenuCloseTimer);
  const wrap=$('.account-menu-wrap'),button=$('[data-account-toggle]'),menu=$('#account-menu');
  if(!wrap||!button||!menu)return;
  if(wrap.classList.contains('is-open'))return;
  menu.hidden=false;
  menu.getBoundingClientRect();
  wrap.classList.add('is-open');
  button.setAttribute('aria-expanded','true');
}
function closeAccountMenu(restoreFocus=false){
  clearTimeout(accountMenuCloseTimer);
  const wrap=$('.account-menu-wrap'),button=$('[data-account-toggle]'),menu=$('#account-menu');
  if(!wrap||!button||!menu)return;
  wrap.classList.remove('is-open');
  button.setAttribute('aria-expanded','false');
  accountMenuCloseTimer=setTimeout(()=>{if(!wrap.classList.contains('is-open'))menu.hidden=true},150);
  if(restoreFocus){
    ignoreAccountFocus=true;
    button.focus();
    setTimeout(()=>{ignoreAccountFocus=false},0);
  }
}
document.addEventListener('pointerover',e=>{
  if(e.pointerType==='mouse'&&e.target.closest('.account-menu-wrap'))openAccountMenu();
});
document.addEventListener('pointerout',e=>{
  const wrap=e.target.closest('.account-menu-wrap');
  if(e.pointerType==='mouse'&&wrap&&!wrap.contains(e.relatedTarget))
    accountMenuCloseTimer=setTimeout(()=>closeAccountMenu(),150);
});
document.addEventListener('focusin',e=>{
  if(!ignoreAccountFocus&&e.target.closest('[data-account-toggle]'))openAccountMenu();
});
document.addEventListener('click',e=>{
  if(e.target.closest('[data-account-toggle]'))openAccountMenu();
  else if(!e.target.closest('.account-menu-wrap'))closeAccountMenu();
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&$('.account-menu-wrap.is-open'))closeAccountMenu(true);
});

async function call(path,body){
  return api(path.replace(/^\/api/,''),body===undefined?{}:{method:'POST',body:JSON.stringify(body)});
}
const EMAIL_ERROR='Please enter a valid email address.';
const validEmail=v=>/^[a-z0-9!#$%&'*+\/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+\/=?^_`{|}~-]+)*@bancapp\.in$/i.test(String(v||'').trim());
const group4=s=>String(s||'').replace(/(.{4})/g,'$1 ').trim();

/* ---------- layout ---------- */
function art(){return `<section class="login-art"><div class="brand"><img style="background:white;padding:12px;border-radius:10px;width:230px" src="/static/bancapp-logo.png" alt="BancApp Automation"></div><div><div class="eyebrow" style="color:#b6c79f">DELIVERY DESK</div><h1>Clarity from<br>report to<br><span style="color:#d8f06d">resolution.</span></h1><p>A shared workspace for product issues, client commitments and confident releases.</p><div class="art-grid"><div class="art-cell"><b>01</b>Track every issue</div><div class="art-cell"><b>02</b>Own the next step</div><div class="art-cell"><b>03</b>Close with evidence</div></div></div><small style="font-size:10px;letter-spacing:1px">BUILT FOR BANCAPP AUTOMATION</small></section>`}
function foot(){return auth.options.mfa_required?'Access is managed by your workspace administrator.<br>Local and email sign-in require Microsoft Authenticator MFA.':'Access is managed by your workspace administrator.<br>PostgreSQL-backed · Role-based access · Audit history'}
const link=(go,label)=>`<button type="button" class="link-btn" data-go="${go}">${label}</button>`;
const noticeHtml=()=>auth.notice?`<div class="auth-notice ${auth.noticeKind}" role="status">${esc(auth.notice)}</div>`:'';
const errBox='<div class="error" id="a-err" role="alert"></div>';
const emailField=(v,extra='')=>`<div class="field"><label for="a-email">Work email</label><input type="email" id="a-email" name="email" autocomplete="username" value="${attr(v)}" placeholder="you@bancapp.in" ${extra}></div>`;
const passwordField=(id,label,autocomplete,options='')=>`<div class="field"><label for="${id}">${label}</label><div class="auth-password"><input type="password" id="${id}" autocomplete="${autocomplete}" ${options}><button type="button" class="auth-password-toggle" data-password-toggle="${id}" data-password-label="${id==='a-new2'?'confirmation password':'password'}" aria-label="Show ${id==='a-new2'?'confirmation password':'password'}" aria-pressed="false"><i class="fa-solid fa-eye" aria-hidden="true"></i></button></div></div>`;
const codeField=(label,id='a-code',opts='inputmode="numeric" maxlength="8" placeholder="123456"')=>`<div class="field"><label for="${id}">${label}</label><input id="${id}" class="code-input" autocomplete="one-time-code" ${opts} required></div>`;

const views={
credentials(){
  const pw=auth.mode==='password';
  return {eyebrow:'WELCOME TO YOUR WORKSPACE',title:'Sign in to Delivery Desk',
    intro:auth.options.mfa_required?'Use your work account. Authenticator verification is required after sign-in.':'Keep your team, clients and release commitments connected.',
    html:`${noticeHtml()}<form id="a-form" novalidate>${emailField(auth.email,'data-autofocus')}${pw?passwordField('a-pass','Password','current-password','placeholder="Enter your password"'):''}${errBox}
      ${pw?'<button class="btn primary" type="submit">Sign in with password</button>':''}
      <button class="btn ${pw?'alt':'primary'}" type="${pw?'button':'submit'}" id="a-send-code">Send me an email sign-in code</button>
      <div class="auth-links">${link('forgot','Forgot password?')}<span aria-hidden="true">·</span>${pw?link('mode-code','Use an email code'):link('mode-password','Use a password')}</div></form>`};
},
emailcode(){
  return {eyebrow:'CHECK YOUR EMAIL',title:'Enter your sign-in code',intro:`If an account exists for ${esc(auth.email)}, we have emailed a 6-digit code. It expires in 10 minutes.`,
    html:`<form id="a-form" novalidate>${codeField('Sign-in code')}${errBox}<button class="btn primary" type="submit">Verify code</button><button class="btn alt" type="button" id="a-resend" disabled>Resend code</button><div class="auth-links">${link('credentials','Use a different email')}</div></form>`};
},
mfa(){
  const rec=auth.recovery;
  return {eyebrow:'TWO-STEP VERIFICATION',title:'Verify with Authenticator',
    intro:rec?'Enter one of the recovery codes you saved when you set up Authenticator. Each code works once.':'Open Microsoft Authenticator and enter the 6-digit code shown for Delivery Desk.',
    html:`<form id="a-form" novalidate>${rec?codeField('Recovery code','a-code','inputmode="text" maxlength="16" placeholder="ABCDE-FGHIJ" autocapitalize="characters" spellcheck="false"'):codeField('Authenticator code')}${errBox}<button class="btn primary" type="submit">Verify and sign in</button><div class="auth-links">${link('toggle-recovery',rec?'Use Authenticator instead':'Use a recovery code')}<span aria-hidden="true">·</span>${link('credentials','Back to sign in')}</div></form>`};
},
enroll(){
  const e=auth.enroll;
  const body=e?`<ol class="auth-steps"><li>Install <b>Microsoft Authenticator</b> on your phone.</li><li>Tap <b>+</b>, choose <b>Other account (Google, Facebook, etc.)</b>, then scan this QR code.</li></ol>
    <div class="qr-box"><img src="${attr(e.qr)}" width="176" height="176" alt="QR code that adds Delivery Desk to your authenticator app"></div>
    <details class="auth-manual"><summary>Can’t scan? Enter the key manually</summary><div class="key-box"><code id="a-key">${esc(group4(e.secret))}</code><button type="button" class="link-btn" data-go="copy-key">Copy</button></div><p class="auth-hint">Time-based, 6 digits, 30 seconds.</p></details>
    <form id="a-form" novalidate>${codeField('Then enter the 6-digit code it shows','a-code')}${errBox}<button class="btn primary" type="submit">Verify and finish setup</button></form>`
    :`<div class="auth-hint">Preparing your authenticator setup…</div>${errBox}`;
  return {eyebrow:'ONE-TIME SETUP',title:'Set up Authenticator',intro:'Your account needs a second step before you can enter the workspace.',html:`${body}<div class="auth-links">${link('credentials','Cancel')}</div>`};
},
recovery(){
  return {eyebrow:'SAVE THESE NOW',title:'Your recovery codes',intro:'If you lose your phone, each of these codes signs you in once. They are shown only now — keep them somewhere safe.',
    html:`<ul class="recovery-grid" id="a-codes">${auth.codes.map(c=>`<li>${esc(c)}</li>`).join('')}</ul><div class="auth-actions"><button type="button" class="btn alt" data-go="copy-codes">Copy</button><button type="button" class="btn alt" data-go="download-codes">Download .txt</button></div>
      <label class="inline-check" style="margin:16px 0 4px"><input type="checkbox" id="a-saved"> I have saved these codes</label>${errBox}<button class="btn primary" type="button" id="a-continue" disabled>Continue to Delivery Desk</button>`};
},
forgot(){
  return {eyebrow:'ACCOUNT RECOVERY',title:'Reset your password',intro:'Enter your work email and we will send a 6-digit reset code.',
    html:`<form id="a-form" novalidate>${emailField(auth.email,'data-autofocus')}${errBox}<button class="btn primary" type="submit">Send reset code</button><div class="auth-links">${link('credentials','Back to sign in')}</div></form>`};
},
reset(){
  return {eyebrow:'ACCOUNT RECOVERY',title:'Choose a new password',intro:`If an account exists for ${esc(auth.email)}, we have emailed a 6-digit code. It expires in 10 minutes.`,
    html:`<form id="a-form" novalidate>${codeField('Reset code')}${passwordField('a-new','New password (12+ characters)','new-password','minlength="12" required')}${passwordField('a-new2','Confirm new password','new-password','required')}${errBox}<button class="btn primary" type="submit">Reset password</button><button class="btn alt" type="button" id="a-resend" disabled>Resend code</button><div class="auth-links">${link('credentials','Back to sign in')}</div></form>`};
}};

/* ---------- rendering ---------- */
function paint(){
  clearInterval(auth.ticker);auth.ticker=null;
  const v=views[auth.view]();
  $('#app').innerHTML=`<main class="login-page">${art()}<section class="login-form-wrap"><div class="login-form" id="auth-box"><div class="eyebrow" style="margin-bottom:14px">${v.eyebrow}</div><h2>${v.title}</h2><p class="auth-intro">${v.intro}</p>${v.html}<div class="login-foot">${foot()}</div></div></section></main>`;
  auth.notice='';
  wire();
  const first=$('[data-autofocus]')||$('#a-code')||$('#a-email');if(first&&auth.view!=='recovery')first.focus();
}
function go(view,extra={}){Object.assign(auth,extra);auth.view=view;paint();if(view==='enroll'&&!auth.enroll)loadEnrol()}
const showError=m=>{const b=$('#a-err');if(b)b.textContent=m||''};
function busy(button,on,label){if(!button)return;if(on){button.dataset.label=button.textContent;button.textContent=label||'Please wait…'}else if(button.dataset.label){button.textContent=button.dataset.label}button.disabled=on}
function startCooldown(fresh=true){
  if(fresh)auth.resendAt=Date.now()+COOLDOWN*1000;
  const tick=()=>{const b=$('#a-resend');if(!b){clearInterval(auth.ticker);return}const s=Math.ceil((auth.resendAt-Date.now())/1000);b.disabled=s>0;b.textContent=s>0?`Resend code in ${s}s`:'Resend code'};
  clearInterval(auth.ticker);auth.ticker=setInterval(tick,500);tick();
}

/* ---------- flow ---------- */
async function finish(r){state.user=r.user;state.csrf=r.csrf;state.loginTime=r.login_time;state.meta=await api('/meta');await loadData();await renderPage();const issueId=new URLSearchParams(window.location.search||'').get('issue');if(issueId)await openIssue(issueId)}
async function afterFirstFactor(r){
  if(r.user)return finish(r);                                     // MFA switched off by the administrator
  auth.challenge=r.challenge;auth.method=r.method;auth.recovery=false;auth.enroll=null;
  go(r.mfa==='enroll'?'enroll':'mfa');
}
async function loadEnrol(){
  try{auth.enroll=await call('/api/auth/mfa/enroll',{challenge:auth.challenge});if(auth.view==='enroll'){paint()}}
  catch(e){expired(e)}
}
function expired(e){
  if(e.status===410||e.status===429){auth.noticeKind='bad';go('credentials',{notice:e.message,challenge:'',enroll:null})}else showError(e.message);
}
async function sendCode(purpose,button){
  const email=($('#a-email')?.value||auth.email).trim().toLowerCase();
  if(!validEmail(email)){showError(EMAIL_ERROR);showToast('warning','Please fill in the required fields');return}
  auth.email=email;
  if(purpose==='login'&&!auth.options.email_codes||purpose==='reset'&&!auth.options.password_reset)
    return showError('Email delivery is not set up yet. Ask your workspace administrator to enable it, or to reset your password.');
  busy(button,true,'Sending…');
  try{const result=await call(purpose==='login'?'/api/auth/email-code/request':'/api/auth/password/forgot',{email});go(purpose==='login'?'emailcode':'reset');showToast('info',result.message|| (purpose==='login'?'Verification code sent to your email':'Password reset link sent to your email'));startCooldown()}
  catch(e){showError(e.message);busy(button,false)}
}
async function resend(){
  const b=$('#a-resend');if(!b||b.disabled)return;busy(b,true,'Sending…');
  try{const result=await call(auth.view==='reset'?'/api/auth/password/forgot':'/api/auth/email-code/request',{email:auth.email});showError('');showToast('info',result.message|| (auth.view==='reset'?'Password reset link sent to your email':'Verification code sent to your email'));startCooldown()}
  catch(e){showError(e.message)}finally{busy(b,false);startCooldown()}
}

function wire(){
  const form=$('#a-form');
  const emailInput=$('#a-email'),passwordInput=auth.view==='credentials'&&auth.mode==='password'?$('#a-pass'):null;
  if(emailInput&&passwordInput){
    passwordInput.addEventListener('focus',()=>{
      if(validEmail(emailInput.value))return;
      showError(EMAIL_ERROR);
      emailInput.focus();
    });
    emailInput.addEventListener('keydown',event=>{
      if(event.key==='Tab'&&!event.shiftKey&&!validEmail(emailInput.value)){
        event.preventDefault();
        showError(EMAIL_ERROR);
      }
    });
    emailInput.addEventListener('input',()=>{if(validEmail(emailInput.value))showError('')});
  }
  $$('[data-password-toggle]',$('#auth-box')).forEach(button=>{button.onclick=()=>{const input=$('#'+button.dataset.passwordToggle);if(!input)return;const visible=input.type==='text';input.type=visible?'password':'text';button.setAttribute('aria-pressed',String(!visible));button.setAttribute('aria-label',`${visible?'Show':'Hide'} ${button.dataset.passwordLabel}`);const icon=button.querySelector('i');if(icon){icon.classList.toggle('fa-eye',visible);icon.classList.toggle('fa-eye-slash',!visible)}}});
  $$('[data-go]',$('#auth-box')).forEach(b=>b.onclick=()=>action(b.dataset.go));
  const send=$('#a-send-code');if(send&&send.type==='button')send.onclick=()=>sendCode('login',send);
  const resendButton=$('#a-resend');if(resendButton){resendButton.onclick=resend;if(auth.resendAt>Date.now())startCooldown(false)}
  const saved=$('#a-saved');if(saved){saved.onchange=()=>{$('#a-continue').disabled=!saved.checked};$('#a-continue').onclick=async e=>{busy(e.target,true,'Opening workspace…');try{await finish(auth.session)}catch(err){showError(err.message);busy(e.target,false)}}}
  if(!form)return;
  form.onsubmit=async ev=>{ev.preventDefault();showError('');const missing=[...form.querySelectorAll('[required]')].find(field=>field.type==='checkbox'?!field.checked:!String(field.value||'').trim());if(missing){showError('Please fill in the required fields');showToast('warning','Please fill in the required fields');missing.focus();return}const button=$('button[type="submit"]',form);
    try{busy(button,true,'Checking…');await submit(button)}catch(e){expired(e);busy(button,false)}};
}

async function submit(button){
  const v=auth.view,val=id=>($('#'+id)?.value||'').trim();
  if(v==='credentials'){
    const email=val('a-email').toLowerCase();if(!validEmail(email)){busy(button,false);return showError(EMAIL_ERROR)}
    auth.email=email;
    if(auth.mode==='code'){busy(button,false);return sendCode('login',$('#a-send-code'))}
    const password=$('#a-pass').value;if(!password){busy(button,false);return showError('Enter your password')}
    return afterFirstFactor(await call('/api/login',{email,password}));
  }
  if(v==='emailcode')return afterFirstFactor(await call('/api/auth/email-code/verify',{email:auth.email,code:val('a-code')}));
  if(v==='mfa'||v==='enroll'){
    const r=await call('/api/auth/mfa/verify',{challenge:auth.challenge,code:val('a-code')});
    if(r.recovery_codes){auth.codes=r.recovery_codes;auth.session=r;return go('recovery')}
    return finish(r);
  }
  if(v==='forgot'){auth.email=val('a-email').toLowerCase();busy(button,false);return sendCode('reset',button)}
  if(v==='reset'){
    const a=$('#a-new').value,b=$('#a-new2').value;
    if(a.length<12){busy(button,false);return showError('Use at least 12 characters for the new password')}
    if(a!==b){busy(button,false);return showError('The two passwords do not match')}
    const result=await call('/api/auth/password/reset',{email:auth.email,code:val('a-code'),new_password:a});
    auth.noticeKind='ok';go('credentials',{mode:'password',notice:'Password updated. Sign in with your new password. You will still need your Authenticator code.'});
    showToast('success',result.message||'Password updated successfully');
  }
}

function action(name){
  if(name==='credentials')return go('credentials',{challenge:'',enroll:null});
  if(name==='forgot'){auth.email=($('#a-email')?.value||auth.email).trim();return go('forgot')}
  if(name==='mode-code'){auth.email=($('#a-email')?.value||auth.email).trim();return go('credentials',{mode:'code'})}
  if(name==='mode-password'){auth.email=($('#a-email')?.value||auth.email).trim();return go('credentials',{mode:'password'})}
  if(name==='toggle-recovery'){auth.recovery=!auth.recovery;return go('mfa')}
  if(name==='copy-key')return copy(auth.enroll.secret,'Key copied');
  if(name==='copy-codes')return copy(auth.codes.join('\n'),'Recovery codes copied');
  if(name==='download-codes')return download('Bancapp_Delivery_Desk_recovery_codes.txt',recoveryText(auth.codes));
}
const recoveryText=codes=>`Bancapp Delivery Desk recovery codes\nAccount: ${auth.email||state.user?.email||''}\nEach code works once. Store this file somewhere safe.\n\n${codes.join('\n')}\n`;
async function copy(text,message){try{await navigator.clipboard.writeText(text);toast(message)}catch{toast('Copy failed — select the text and copy it manually')}}
function download(name,text){const url=URL.createObjectURL(new Blob([text],{type:'text/plain'}));const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}

/* ---------- entry point replaces app.js loginPage ---------- */
loginPage=function(){
  Object.assign(auth,{view:'credentials',mode:'password',challenge:'',enroll:null,session:null,codes:[],recovery:false});
  paint();
  consumeFlashToast();
  call('/api/auth/options').then(o=>{auth.options=o;if(auth.view==='credentials')paint()}).catch(()=>{});
};

/* ---------- signed-in extras: recovery codes in Settings, administrator authenticator reset ---------- */
const baseSettings=settingsPage;
settingsPage=function(){
  const html=baseSettings(),at=html.indexOf('Your account');if(at<0)return html;
  const cut=html.indexOf('</button></div></div>',at);if(cut<0)return html;
  const on=state.user.mfa_enabled;
  const panel=`<div class="panel" style="margin-bottom:22px"><div class="panel-head"><div><h2>Sign-in security</h2><p>${on?'Microsoft Authenticator is set up for this account.':'Authenticator is not set up. You will be asked to set it up at next sign-in.'}</p></div>${on?btn('new-recovery-codes','New recovery codes'):''}</div></div>`;
  return html.slice(0,cut+'</button></div></div>'.length)+panel+html.slice(cut+'</button></div></div>'.length);
};
function recoveryDialog(){
  $('#modal').innerHTML=drawerFrame('New recovery codes','SIGN-IN SECURITY',`<form id="rc-form"><p class="body-copy">Enter the current 6-digit code from your Authenticator app. Generating new codes immediately retires the old ones.</p><div class="field" style="margin-top:16px"><label for="rc-code">Authenticator code</label><input id="rc-code" class="code-input" inputmode="numeric" autocomplete="one-time-code" maxlength="8" required></div><div class="error" id="rc-error"></div><div class="form-footer"><button class="btn primary">Generate new codes</button></div></form>`);
  $('#rc-code').focus();
  $('#rc-form').onsubmit=async e=>{e.preventDefault();try{const r=await api('/auth/recovery-codes',{method:'POST',body:JSON.stringify({code:$('#rc-code').value})});
    $('.drawer-content').innerHTML=`<p class="body-copy">Save these codes now. They are not shown again.</p><ul class="recovery-grid" style="margin-top:16px">${r.recovery_codes.map(c=>`<li>${esc(c)}</li>`).join('')}</ul><div class="auth-actions"><button type="button" class="btn" id="rc-copy">Copy</button><button type="button" class="btn" id="rc-download">Download .txt</button></div>`;
    $('#rc-copy').onclick=()=>copy(r.recovery_codes.join('\n'),'Recovery codes copied');$('#rc-download').onclick=()=>download('Bancapp_Delivery_Desk_recovery_codes.txt',recoveryText(r.recovery_codes))}
    catch(err){$('#rc-error').textContent=err.message}};
}
const baseOpenUser=openUser;
openUser=function(id){
  baseOpenUser(id);
  const person=state.users.find(x=>x.id===Number(id)),form=$('#user-form-v2');if(!id||!person||!form)return;
  const section=document.createElement('section');section.className='form-section';section.style.marginTop='22px';
  section.innerHTML=`<h3>Sign-in security</h3><p class="body-copy">Authenticator: <b>${person.mfa_enabled?'set up':'not set up yet'}</b>. ${person.mfa_enabled?'If this person lost their phone, reset it: they are signed out now and set up a new authenticator at next sign-in.':'They will be asked to set it up at next sign-in.'}</p>${person.mfa_enabled?'<button type="button" class="btn" id="reset-mfa" style="margin-top:12px">Reset authenticator</button>':''}`;
  form.insertBefore(section,$('#user-error'));
  const reset=$('#reset-mfa');if(reset)reset.onclick=async()=>{
    if(!confirm(`Reset the authenticator for ${person.name}? They will be signed out and must set up a new one.`))return;
    try{await api('/users/'+person.id+'/mfa/reset',{method:'POST'});state.users=await api('/users');toast('Authenticator reset');openUser(id)}catch(err){toast(err.message)}};
};
document.addEventListener('click',e=>{if(e.target.closest('[data-action="new-recovery-codes"]'))recoveryDialog()});
})();
