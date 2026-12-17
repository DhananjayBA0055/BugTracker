'use strict';

Object.assign(labels,{recycle_bin:'Recycle bin'});
Object.assign(workspaceIcons,{recycle_bin:'↻'});

const pagesV9=availablePages;
availablePages=function(){
  const pages=pagesV9();
  if(hasRight('delete_issue')&&!pages.includes('recycle_bin'))pages.push('recycle_bin');
  return pages.filter(p=>p!=='recycle_bin'||hasRight('delete_issue'));
};

const navV9=workspaceNav;
workspaceNav=function(pages,page){
  const base=navV9(pages,page);
  if(!pages.includes('recycle_bin'))return base;
  return base+`<button class="nav-item ${page==='recycle_bin'?'active':''}" data-page="recycle_bin"><span class="nav-glyph">↻</span><span>Recycle bin</span></button>`;
};

async function recycleBinPage(){
  try{
    state.recycle=await api('/recycle-bin');
  }catch(e){
    return `<div class="error">${esc(e.message)}</div>`;
  }
  const items=state.recycle.items||[];
  const rows=items.map(item=>`<tr>
    <td><strong>${esc(item.id)}</strong><small class="muted" style="display:block">${esc(item.title||'Untitled issue')}</small></td>
    <td>${pill(item.status)}</td>
    <td><span class="recycle-reason">${esc(item.delete_reason||'No reason recorded')}</span></td>
    <td><strong>${esc(item.deleted_by||'Unknown')}</strong><small class="muted" style="display:block">${esc(item.deleted_at?new Date(item.deleted_at).toLocaleString('en-IN'):'')}</small></td>
    <td><div class="recycle-actions"><button class="btn" data-restore-issue="${attr(item.id)}" data-revision="${item.revision}">Restore</button>${state.recycle.purge_enabled&&state.user.role==='super_admin'?`<button class="btn danger" data-purge-issue="${attr(item.id)}">Purge</button>`:''}</div></td>
  </tr>`).join('');
  return `${heading('Recycle bin','Restore deleted issues or permanently purge them only when purge is enabled.')}
  <section class="panel recycle-table"><div class="table-wrap"><table><thead><tr><th>Issue</th><th>Status</th><th>Delete reason</th><th>Deleted by</th><th>Actions</th></tr></thead><tbody>${rows}</tbody></table>${items.length?'':'<div class="empty"><strong>No deleted issues</strong>The recycle bin is empty.</div>'}</div></section>`;
}

const renderPageV10=renderPage;
renderPage=async function(){
  if(state.page==='recycle_bin'){
    shell();
    $('#content').innerHTML=await recycleBinPage();
    return;
  }
  return renderPageV10();
};

const drawIssueV10=drawIssue;
drawIssue=function(){
  drawIssueV10();
  if(!hasRight('delete_issue')||!state.drawer)return;
  const b=state.drawer.issue;
  const actions=$('.drawer-actions');
  if(actions&&!actions.querySelector('[data-delete-issue]')){
    actions.insertAdjacentHTML('beforeend',`<button type="button" class="btn danger" data-delete-issue="${attr(b.bug_id)}">Delete issue</button>`);
  }
};

function deleteIssueDialog(id,revision){
  $('#modal').innerHTML=drawerFrame('Delete issue','RECYCLE BIN',`
    <form id="delete-issue-form" class="delete-confirm">
      <div class="warning">This moves <strong>${esc(id)}</strong> to the recycle bin. It can be restored later.</div>
      <div class="field"><label for="delete-reason">Deletion reason (10+ characters)</label><textarea id="delete-reason" minlength="10" maxlength="2000" required></textarea></div>
      <div class="field"><label for="delete-confirm-id">Type the exact issue ID</label><input id="delete-confirm-id" value="" autocomplete="off" required></div>
      <div class="error" id="delete-error"></div>
      <div class="form-footer"><button type="button" class="btn" data-action="close-modal">Cancel</button><button type="submit" class="btn danger">Move to recycle bin</button></div>
    </form>`);
  $('#delete-confirm-id').focus();
  $('#delete-issue-form').onsubmit=async e=>{
    e.preventDefault();
    const reason=$('#delete-reason').value.trim();
    const confirmId=$('#delete-confirm-id').value;
    if(reason.length<10){$('#delete-error').textContent='Deletion reason must be at least 10 characters';return}
    if(confirmId!==id){$('#delete-error').textContent='Type the exact issue ID';return}
    const button=$('button[type="submit"]',e.target);button.disabled=true;
    try{
      const deleted=await api('/issues/'+encodeURIComponent(id)+'/delete',{method:'POST',body:JSON.stringify({revision,reason})});
      closeModal();
      state.issues=state.issues.filter(issue=>issue.bug_id!==id);
      await renderPage();
      showToast('success',deleted.message||`Issue #${id} deleted`,{duration:UNDO_WINDOW_MS,showProgress:true,action:{label:'Undo',onClick:async()=>{
        const restored=await api('/issues/'+encodeURIComponent(id)+'/restore',{method:'POST',body:JSON.stringify({revision:deleted.revision})});
        await loadData();await renderPage();showToast('success',restored.message||`Issue #${id} restored`);
      }}});
    }catch(err){$('#delete-error').textContent=err.message;button.disabled=false}
  };
}

function purgeIssueDialog(id){
  $('#modal').innerHTML=drawerFrame('Permanently purge issue','RECYCLE BIN',`
    <form id="purge-issue-form" class="recycle-confirm">
      <div class="warning">This permanently deletes <strong>${esc(id)}</strong> and its associated issue data. Audit history is retained.</div>
      <div class="field"><label for="purge-confirm-id">Type the exact issue ID</label><input id="purge-confirm-id" autocomplete="off" required></div>
      <div class="error" id="purge-error"></div>
      <div class="form-footer"><button type="button" class="btn" data-action="close-modal">Cancel</button><button type="submit" class="btn danger">Permanently purge</button></div>
    </form>`);
  $('#purge-confirm-id').focus();
  $('#purge-issue-form').onsubmit=async e=>{
    e.preventDefault();
    if($('#purge-confirm-id').value!==id){$('#purge-error').textContent='Type the exact issue ID';return}
    try{
      await api('/issues/'+encodeURIComponent(id)+'/purge',{method:'POST',body:JSON.stringify({confirm_id:id})});
      closeModal();
      await renderPage();
      toast('Issue permanently purged');
    }catch(err){$('#purge-error').textContent=err.message}
  };
}

document.addEventListener('click',async e=>{
  const deleteButton=e.target.closest('[data-delete-issue]');
  if(deleteButton&&state.drawer){
    deleteIssueDialog(deleteButton.dataset.deleteIssue,state.drawer.issue.revision);
    return;
  }
  const restoreButton=e.target.closest('[data-restore-issue]');
  if(restoreButton){
    restoreButton.disabled=true;
    try{
      const restored=await api('/issues/'+encodeURIComponent(restoreButton.dataset.restoreIssue)+'/restore',{method:'POST',body:JSON.stringify({revision:Number(restoreButton.dataset.revision)})});
      await loadData();
      await renderPage();
      showToast('success',restored.message||`Issue #${restoreButton.dataset.restoreIssue} restored`);
    }catch(err){toast(err.message);restoreButton.disabled=false}
    return;
  }
  const purgeButton=e.target.closest('[data-purge-issue]');
  if(purgeButton){
    purgeIssueDialog(purgeButton.dataset.purgeIssue);
  }
});
