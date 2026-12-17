/* Context-aware lifecycle forms. Fields are editable only at their relevant stage. */
'use strict';
const multiSelectInstances=new WeakMap();
let activeMultiSelect=null,multiSelectId=0,multiSelectEventsReady=false;
function initMultiSelect(selectElement){
 if(!selectElement||selectElement.tagName!=='SELECT'||!selectElement.multiple)throw new TypeError('initMultiSelect requires a select[multiple] element');
 if(multiSelectInstances.has(selectElement))return multiSelectInstances.get(selectElement).wrapper;
 const wrapper=document.createElement('div'),trigger=document.createElement('button'),chips=document.createElement('span'),panel=document.createElement('div'),search=document.createElement('input'),allRow=document.createElement('label'),allCheckbox=document.createElement('input'),allText=document.createElement('span'),optionsList=document.createElement('div'),chevron=document.createElement('span');
 const id=++multiSelectId,labelId=selectElement.getAttribute('aria-labelledby'),labelText=labelId?document.getElementById(labelId)?.textContent.trim():'';
 wrapper.className='follower-multiselect';wrapper.dataset.multiSelectId=String(id);
 trigger.type='button';trigger.className='follower-multiselect-trigger';trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-expanded','false');trigger.setAttribute('aria-controls','follower-list-'+id);if(labelId)trigger.setAttribute('aria-labelledby',labelId);
 chips.className='follower-multiselect-chips';
 chevron.className='follower-multiselect-chevron';chevron.setAttribute('aria-hidden','true');
 trigger.append(chips,chevron);
 panel.className='follower-multiselect-panel';panel.hidden=true;
 search.type='search';search.className='follower-multiselect-search';search.placeholder='search';search.setAttribute('aria-label','Search followers');search.autocomplete='off';
 allRow.className='follower-multiselect-all';
 allCheckbox.type='checkbox';allCheckbox.className='follower-multiselect-checkbox';allCheckbox.setAttribute('aria-label','Select all followers');allText.textContent='All';allRow.append(allCheckbox,allText);
 optionsList.id='follower-list-'+id;optionsList.className='follower-multiselect-options';optionsList.setAttribute('role','listbox');optionsList.setAttribute('aria-multiselectable','true');if(labelText)optionsList.setAttribute('aria-label',labelText);
 panel.append(search,allRow,optionsList);wrapper.append(trigger,panel);selectElement.insertAdjacentElement('afterend',wrapper);selectElement.style.display='none';selectElement.setAttribute('aria-hidden','true');selectElement.tabIndex=-1;
 const optionRows=[];
 function updateSelection(){
  const selected=[...selectElement.options].filter(option=>option.selected),names=selected.map(option=>option.textContent.split(' · ')[0].trim());
  chips.replaceChildren();
  if(!names.length){const placeholder=document.createElement('span');placeholder.className='follower-multiselect-placeholder';placeholder.textContent='Select followers';chips.append(placeholder)}
  else{names.slice(0,2).forEach(name=>{const chip=document.createElement('span');chip.className='follower-multiselect-chip';chip.textContent=name;chip.title=name;chips.append(chip)});if(names.length>2){const more=document.createElement('span');more.className='follower-multiselect-more';more.textContent='+'+(names.length-2)+' more';chips.append(more)}}
  const chosen=selected.length,total=selectElement.options.length;allCheckbox.checked=total>0&&chosen===total;allCheckbox.indeterminate=chosen>0&&chosen<total;allCheckbox.disabled=total===0;
  trigger.setAttribute('aria-label',(labelText||'Select followers')+': '+(names.length?names.join(', '):'none selected'));
  optionRows.forEach(({option,checkbox,row})=>{checkbox.checked=option.selected;row.setAttribute('aria-selected',String(option.selected))});
 }
 function filterOptions(){
  const query=search.value.trim().toLocaleLowerCase();
  optionRows.forEach(({option,row})=>{row.hidden=query!==''&&!option.textContent.toLocaleLowerCase().includes(query)});
 }
 [...selectElement.options].forEach(option=>{
  const name=option.textContent.split(' · ')[0].trim(),row=document.createElement('label'),checkbox=document.createElement('input'),text=document.createElement('span');
  row.className='follower-multiselect-option';row.setAttribute('role','option');row.setAttribute('aria-selected',String(option.selected));
  checkbox.type='checkbox';checkbox.className='follower-multiselect-checkbox';checkbox.checked=option.selected;checkbox.disabled=option.disabled;checkbox.setAttribute('aria-label',name);
  text.className='follower-multiselect-option-text';text.textContent=name;row.append(checkbox,text);optionsList.append(row);optionRows.push({option,row,checkbox});
  checkbox.addEventListener('change',()=>{option.selected=checkbox.checked;selectElement.dispatchEvent(new Event('change',{bubbles:true}));updateSelection()});
 });
 allCheckbox.addEventListener('change',()=>{[...selectElement.options].forEach(option=>{option.selected=allCheckbox.checked});selectElement.dispatchEvent(new Event('change',{bubbles:true}));updateSelection()});
 selectElement.addEventListener('change',updateSelection);
 search.addEventListener('input',filterOptions);
 function close(focusTrigger){panel.hidden=true;trigger.setAttribute('aria-expanded','false');if(activeMultiSelect===wrapper)activeMultiSelect=null;if(focusTrigger)trigger.focus()}
 trigger.addEventListener('click',()=>{if(!panel.hidden){close(false);return}if(activeMultiSelect&&activeMultiSelect!==wrapper)activeMultiSelect.querySelector('.follower-multiselect-trigger').setAttribute('aria-expanded','false'),activeMultiSelect.querySelector('.follower-multiselect-panel').hidden=true;activeMultiSelect=wrapper;search.value='';filterOptions();panel.hidden=false;trigger.setAttribute('aria-expanded','true');search.focus()});
 if(!multiSelectEventsReady){document.addEventListener('click',event=>{if(activeMultiSelect&&!activeMultiSelect.contains(event.target)){const current=activeMultiSelect;current.querySelector('.follower-multiselect-panel').hidden=true;current.querySelector('.follower-multiselect-trigger').setAttribute('aria-expanded','false');activeMultiSelect=null}});document.addEventListener('keydown',event=>{if(event.key==='Escape'&&activeMultiSelect){event.preventDefault();const current=activeMultiSelect;current.querySelector('.follower-multiselect-panel').hidden=true;current.querySelector('.follower-multiselect-trigger').setAttribute('aria-expanded','false');activeMultiSelect=null;current.querySelector('.follower-multiselect-trigger').focus()}});multiSelectEventsReady=true}
 updateSelection();
 const instance={wrapper};multiSelectInstances.set(selectElement,instance);return wrapper
}
window.initMultiSelect=initMultiSelect;
const REPORTING_REQUIRED=new Set(['title','date_reported','client','source','bug_scope','product_module','recon_type','environment','detection_stage','bug_category','severity','priority','steps_to_reproduce','expected_result','actual_result']);
const LIFECYCLE_EXTRA=[
 ['action_requested','Action Requested / Business Outcome','textarea'],
 ['last_working_version','Last Working Build / Version','text'],['impact_assessment','Impact Assessment','select','Impact Assessment'],
 ['impact_notes','Impact Details / Assessment Notes','textarea'],['release_blocker_reason','Release Blocker Reason','textarea'],
 ['data_correction_plan','Data Correction Scope & Plan','textarea'],['developer_test_evidence','Developer Test Evidence Ref','text'],
 ['regression_test_ref','Regression Test Ref','text'],['regression_test_result','Regression Test Result','select','Test Result'],
 ['qa_test_evidence','QA / Designer Test Evidence Ref','text'],['deployment_evidence','Deployment Evidence Ref','text'],
 ['client_confirmation_ref','Client Confirmation Evidence Ref','text'],['rca_shared_ref','RCA Communication Evidence Ref','text'],
 ['duplicate_of_issue_id','Duplicate Of Bug ID','text'],['repeat_signature','Problem Family / Repeat Signature','text'],
 ['prevention_action','Preventive / Recurrence Action','textarea'],['verification_steps','Fix Verification / L1 Check Steps','textarea']
];
for(const field of LIFECYCLE_EXTRA)if(!INTAKE_EXTRA_FIELDS.some(f=>f[0]===field[0]))INTAKE_EXTRA_FIELDS.push(field);
for(const[id,keys]of [['description',['action_requested']],['classification',['last_working_version','release_blocker_reason']],['impact',['impact_assessment','impact_notes','data_correction_plan']],['ownership',['repeat_signature']]]){const group=INTAKE_GROUPS.find(g=>g.id===id);for(const key of keys)if(!group.keys.includes(key))group.keys.push(key)}
for(const key of ['developer_test_evidence','regression_test_ref','regression_test_result','qa_test_evidence','deployment_evidence','client_confirmation_ref','rca_shared_ref','duplicate_of_issue_id','prevention_action','verification_steps']){INTAKE_LATER[key]='Completed at the relevant rectification / testing stage';if(!INTAKE_GROUPS.find(g=>g.id==='closure').keys.includes(key))INTAKE_GROUPS.find(g=>g.id==='closure').keys.push(key)}
INTAKE_LATER.root_cause_summary='Built from the developer RCA and rectification response';
const intakeFieldV4=intakeField;
intakeField=function(f,defaults={}){let html=intakeFieldV4(f,defaults);if(!clientRole()&&REPORTING_REQUIRED.has(f.key)&&!INTAKE_LATER[f.key]&&!INTAKE_AUTO.has(f.key)){if(!/\srequired(?:\s|>)/.test(html))html=html.replace(`name="${f.key}"`,`name="${f.key}" required`);if(!html.includes('required-star'))html=html.replace(esc(f.label),esc(f.label)+' <span class="required-star">*</span>')}return html};
const intakeHTMLV4=issueIntakeHTML;
issueIntakeHTML=function(){let html=intakeHTMLV4();html=html.replace('Complete bug record','Report, classify & assign').replace('All 62 main tracker fields, source delivery milestones and workflow assignments. Automatic and later-stage fields are labelled.','Capture the reporting and triage information now. Developer, testing, deployment and closure records are completed in their own workflow forms.');return html};
const bindIntakeV4=bindIntake;
bindIntake=function(form,onSubmit){bindIntakeV4(form,onSubmit);const closure=form.querySelector('[data-intake-section="closure"]');if(closure){closure.classList.add('intake-reference');const title=closure.querySelector('summary strong');if(title)title.textContent='Full-record reference: fields completed later';const note=closure.querySelector('summary small');if(note)note.textContent='Reference only here. The responsible developer or tester completes these during rectification, verification and closure.'}
 const setConditions=()=>{const get=key=>form.querySelector(`[name="${key}"]`)?.value;for(const[key,show,required]of [['last_working_version',get('regression')==='Yes',get('regression')==='Yes'],['release_blocker_reason',get('release_blocker')==='Yes',get('release_blocker')==='Yes'],['impact_assessment',get('financial_impact')==='Yes',get('financial_impact')==='Yes'],['impact_notes',get('financial_impact')==='Yes'||get('regulatory_impact')==='Yes',get('financial_impact')==='Yes'||get('regulatory_impact')==='Yes'],['data_correction_plan',get('data_correction_required')==='Yes',get('data_correction_required')==='Yes']]){const wrap=form.querySelector(`[data-workbook-key="${key}"]`),input=form.querySelector(`[name="${key}"]`);if(wrap)wrap.hidden=!show;if(input){input.required=required;input.disabled=!show}}};form.addEventListener('change',setConditions);setConditions();
 if(!clientRole()){const ownership=form.querySelector('[data-intake-section="ownership"] .intake-routing');ownership?.insertAdjacentHTML('beforeend',`<div class="field wide follower-field"><span id="watcher-user-ids-label">Additional followers / notification participants</span><select multiple name="watcher_user_ids" aria-labelledby="watcher-user-ids-label">${state.meta.people.filter(p=>p.role!=='client').map(p=>`<option value="${p.id}">${esc(p.name)} · ${esc(p.role.replaceAll('_',' '))}</option>`).join('')}</select><small class="intake-help">Reporter, developer, testing owner and configured managers are included automatically.</small></div>`);const followerSelect=ownership?.querySelector('select[name="watcher_user_ids"]');if(followerSelect)initMultiSelect(followerSelect)}
};
function lifecycleField(key,data,required=false){const def=intakeFields().get(key);if(!def)return '';const id='stage-'+key;const opts=intakeOptions(def);const label=`<label for="${id}">${esc(def.label)}${required?' <span class="required-star">*</span>':''}</label>`;let input;
 if(def.type==='select')input=`<select id="${id}" name="${key}" ${required?'required':''}>${optionList(opts,data[key]||'','Choose '+def.label.toLowerCase())}</select>`;
 else if(def.type==='textarea')input=`<textarea id="${id}" name="${key}" rows="3" ${required?'required':''} maxlength="20000">${esc(data[key]||'')}</textarea>`;
 else input=`<input id="${id}" name="${key}" type="${def.type==='date'?'date':'text'}" value="${attr(data[key]||'')}" ${required?'required':''}>`;
 return `<div class="field ${def.type==='textarea'?'wide':''}">${label}${input}</div>`;
}
const workflowFormV2=workflowForm;
workflowForm=function(action){const b=state.drawer.issue;if(['acknowledge','reassign','return','reopen'].includes(action)){workflowFormV2(action);if(action==='reassign'){const form=$('#workflow-form');form?.insertAdjacentHTML('afterbegin','<div class="field wide"><label>Reason for reassignment</label><textarea name="note" required placeholder="Explain the handover or routing change"></textarea></div>')}return;}
 $('#workflow-form')?.remove();let fields=[];let top='',label='Save';
 if(action==='submit_fix'){
  top='<div class="banner">Submit the actual rectification, root cause, change references and developer verification. This hands the issue to its designated tester.</div><div class="form-grid"><div class="field wide"><label>Developer Resolution / Product Solution Recommendation *</label><textarea name="resolution" required maxlength="20000" placeholder="What was changed, where and why it resolves the issue"></textarea></div><div class="field wide"><label>Developer RCA *</label><textarea name="rca" required maxlength="20000" placeholder="Cause analysis; state uncertainty explicitly if the cause is not established"></textarea></div></div>';
  fields=['resolution_type','root_cause_category','code_ref','deployment_ticket_ref','target_fix_release','post_deploy_action','developer_test_evidence','verification_steps','regression_test_ref','duplicate_of_issue_id','data_correction_plan','prevention_action','repeat_signature'];label='Submit rectification for testing';
 }else if(action==='milestones'){
  top='<div class="banner">Record actual handover, deployment and communication dates. Only the designated tester can record UAT or ProcessDev sign-off.</div>';fields=['current_stage','actual_handover_date','bancapp_uat_deployment_date','processdev_deployment_date','client_uat_deployment_date','communication_email_date','responded_to_client'];if(state.user.id===b.tester_user_id)fields.push('bancapp_uat_signoff_date','process_signoff_date');label='Save delivery milestones';
 }else if(action==='deploy'){
  top='<div class="banner">QA has passed. Record what actually reached production, the change ticket and deployment evidence. The issue returns to the tester for final closure.</div>';fields=['actual_fix_release','deployment_ticket_ref','deployment_evidence','post_deploy_action','client_production_deployment_date','data_correction_completed_on'];label='Record deployment & send for closure';
 }else{
  top=`<div class="banner">${action==='verify'?'Record testing evidence. A production fix remains open for deployment.':'Confirm the fix, required data correction and client communication before closure.'}</div><div class="field" style="margin-bottom:17px"><label>Test result / closure findings *</label><textarea name="note" required maxlength="20000" placeholder="Cases tested, expected versus actual outcome and any remaining limitations"></textarea></div>`;
  fields=['qa_test_evidence','test_evidence_ref','regression_test_result','tested_by_process_team'];
  if(action==='accept')fields.push('data_correction_completed_on','client_confirmation','client_confirmation_ref','rca_shared','rca_shared_ref');label=action==='verify'?'QA passed · release for deployment':'Tests passed · close issue';
 }
 const required=new Set(action==='submit_fix'?['resolution_type','root_cause_category','developer_test_evidence','verification_steps']:action==='deploy'?['deployment_ticket_ref','deployment_evidence','client_production_deployment_date']:action==='milestones'?[]:['qa_test_evidence']);
 if(action==='submit_fix'){if(b.regression==='Yes'){required.add('regression_test_ref');required.add('prevention_action')}if(b.environment==='Production'&&['S1 - Critical','S2 - High'].includes(b.severity))required.add('prevention_action')}if(action==='accept'){if(b.data_correction_required==='Yes')required.add('data_correction_completed_on');if(b.source==='Client Reported'){required.add('client_confirmation');required.add('client_confirmation_ref');if(b.environment==='Production'&&['S1 - Critical','S2 - High'].includes(b.severity)){required.add('rca_shared');required.add('rca_shared_ref')}}}if(['accept','verify'].includes(action)&&b.regression==='Yes')required.add('regression_test_result');if(action==='deploy'&&b.resolution_type==='Fixed - Code Change')required.add('actual_fix_release');
 const html=`<form id="workflow-form" data-stage="${action}" style="margin-top:20px">${top}<div class="form-grid">${fields.map(k=>lifecycleField(k,b,required.has(k))).join('')}</div><div id="lifecycle-hint" class="intake-help"></div><div class="form-footer"><button class="btn primary" type="submit">${label}</button></div></form>`;$('.workflow-panel').insertAdjacentHTML('beforeend',html);const form=$('#workflow-form');
 const conditional=()=>{if(action!=='submit_fix')return;const resolution=form.elements.resolution_type.value;for(const[key,visible,needed]of [['target_fix_release',resolution==='Fixed - Code Change',resolution==='Fixed - Code Change'&&b.environment==='Production'],['post_deploy_action',b.environment==='Production',b.environment==='Production'&&resolution.startsWith('Fixed -')],['code_ref',resolution==='Fixed - Code Change',resolution==='Fixed - Code Change'],['deployment_ticket_ref',resolution==='Fixed - Config Change'||b.environment==='Production',resolution==='Fixed - Config Change'],['regression_test_ref',b.regression==='Yes',b.regression==='Yes'],['duplicate_of_issue_id',resolution==='Duplicate',resolution==='Duplicate'],['data_correction_plan',b.data_correction_required==='Yes'||resolution==='Data Correction Only',b.data_correction_required==='Yes'||resolution==='Data Correction Only']]){const input=form.elements[key];if(input){input.closest('.field').hidden=!visible;input.disabled=!visible;input.required=needed}}};form.addEventListener('change',conditional);conditional();form.onsubmit=e=>{e.preventDefault();const values=Object.fromEntries(new FormData(form));const payload={action,data:{}};for(const key of ['resolution','rca','note'])if(key in values){payload[key]=values[key];delete values[key]}for(const[key,value]of Object.entries(values))if(value!=='')payload.data[key]=value;runWorkflow(payload)};
};
const drawIssueV4=drawIssue;
drawIssue=function(){drawIssueV4();if(clientRole())return;const b=state.drawer.issue,me=state.user.id;const actions=$('.workflow-panel .actions');const developer=b.developer_user_id===me&&b.assignee_user_id===me;const tester=b.tester_user_id===me&&b.assignee_user_id===me;let buttons='';const terminal=['Closed','Duplicate','Rejected - Not a Bug'].includes(b.status);
 if(developer&&hasRight('fix')){if(b.status==='Ready for Deployment')buttons='<button class="btn primary" data-wf="deploy">Record production deployment</button>';else if(!terminal&&b.status!=='Ready for Closure')buttons='<button class="btn" data-wf="acknowledge">Acknowledge</button><button class="btn primary" data-wf="submit_fix">Submit rectification & RCA</button>'}
 if(tester&&hasRight('test_close')){if(terminal)buttons='<button class="btn" data-wf="reopen">Reopen issue</button>';else if(b.status==='In QA'||b.status==='Ready for Closure'){const production=b.environment==='Production'&&['Fixed - Code Change','Fixed - Config Change','Data Correction Only'].includes(b.resolution_type)&&!b.deployed_at;buttons='<button class="btn" data-wf="return">Return to developer</button><button class="btn primary" data-wf="'+(production?'verify':'accept')+'">'+(production?'QA passed · ready for deployment':'Verify & close issue')+'</button>'}}
 if(!terminal&&hasRight('edit')&&[b.developer_user_id,b.tester_user_id].includes(me))buttons+='<button class="btn" data-wf="milestones">Delivery milestones</button>';
 if(!terminal&&hasRight('reassign'))buttons+='<button class="btn" data-wf="reassign">Assign / reassign</button>';if(actions)actions.innerHTML=buttons;
 const body=$('.drawer-content');if(body)body.insertAdjacentHTML('afterbegin',`<div class="intake-policy"><span>Reporting → Rectification → Testing${b.environment==='Production'?' → Production deployment':''} → Closure → Knowledge</span><a href="/api/issues/${encodeURIComponent(b.bug_id)}/record.pdf">Full record PDF</a><a href="/api/issues/${encodeURIComponent(b.bug_id)}/record.xlsx">Full record Excel</a></div>`);
 if(state.tab==='Activity'&&(state.drawer.cycles||[]).length){body.insertAdjacentHTML('beforeend','<section class="form-section"><h3>Developer correction cycles</h3>'+state.drawer.cycles.map(c=>`<article class="comment"><div class="comment-top"><strong>${esc(c.developer_name)}</strong><span>${esc(c.assigned_at)}</span></div><p><strong>Resolution:</strong> ${esc(c.resolution||'Awaiting submission')}<br><strong>RCA:</strong> ${esc(c.rca||'Awaiting analysis')}</p></article>`).join('')+'</section>')}
};

const fieldHtmlBeforeLifecycle=fieldHtml;
const STAGE_MANAGED=new Set([...Object.keys(INTAKE_LATER),'status','assigned_to','team','bucket','reported_by','root_cause_summary','target_fix_release','post_deploy_action','repeat_signature','current_stage','communication_email_date']);
fieldHtml=function(f,data,locked=false){return fieldHtmlBeforeLifecycle(f,data,locked||STAGE_MANAGED.has(f.key))};
for(const key of ['action_requested','last_working_version','release_blocker_reason','impact_assessment','impact_notes','data_correction_plan']){const group=['impact_assessment','impact_notes','data_correction_plan'].includes(key)?'Impact':'Description';if(groups[group]&&!groups[group].includes(key))groups[group].push(key)}

groups['Resolution & closure'].push('source_solution_recommendation');

for(const field of LIFECYCLE_EXTRA)if(!groups['Resolution & closure'].includes(field[0])&&!groups.Description.includes(field[0])&&!groups.Impact.includes(field[0]))groups['Resolution & closure'].push(field[0]);
