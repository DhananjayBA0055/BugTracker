"""Real HTTP/PostgreSQL checks; TEST_DATABASE_URL must be an empty disposable database."""
import base64,io,os,re
from datetime import datetime,timedelta,timezone,date
import pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from openpyxl import load_workbook
from psycopg.types.json import Jsonb
from app.permissions import BASE

pytestmark=pytest.mark.skipif(not os.environ.get('TEST_DATABASE_URL'),reason='Requires disposable PostgreSQL')
PASSWORD='Disposable-Test-Password-456!'

@pytest.fixture(scope='module')
def env():
    import app.main as m
    old=m.DB_URL;m.DB_URL=os.environ['TEST_DATABASE_URL'];m.COOKIE_SECURE=False;m.MFA_REQUIRED=False  # legacy suites log in with a password only; MFA has its own tests below
    os.environ.update(ADMIN_EMAIL='qa-admin@bancapp.in',ADMIN_PASSWORD=PASSWORD,SETTINGS_ENCRYPTION_KEY=Fernet.generate_key().decode())
    with m.db() as c:assert c.execute("SELECT count(*) AS n FROM information_schema.tables WHERE table_schema='public'").fetchone()['n']==0,'Use an EMPTY disposable database'
    with TestClient(m.app) as admin:
        r=admin.post('/api/login',json={'email':'qa-admin@bancapp.in','password':PASSWORD});assert r.status_code==200,r.text
        admin.headers['X-CSRF-Token']=r.json()['csrf'];people={};clients={}
        for role in ['product_developer','process_developer','process_designer','quality_analyst','manager','admin','client']:
            r=admin.post('/api/users',json={'name':'QA '+role,'email':role+'@bancapp.in','role':role,'password':PASSWORD,'clients':['FCB'] if role=='client' else []});assert r.status_code==201,r.text;people[role]=r.json()
            client=TestClient(m.app);r=client.post('/api/login',json={'email':role+'@bancapp.in','password':PASSWORD});assert r.status_code==200
            client.headers['X-CSRF-Token']=r.json()['csrf'];clients[role]=client
        yield {'admin':admin,'people':people,'clients':clients,'main':m}
        for c in clients.values():c.close()
    m.DB_URL=old

def create(e,route='product',**overrides):
    p=e['people'];d={'title':'Duplicate reference decimals in file parser','date_reported':date.today().isoformat(),'client':'FCB','severity':'S2 - High','priority':'P2 - High','product_module':'File Parser / Format Mapping','developer_user_id':p[route+'_developer']['id'],'tester_user_id':p['quality_analyst' if route=='product' else 'process_designer']['id'],'reported_against_user_id':p[route+'_developer']['id']}
    d.update(current_stage='Development',source='Internal QA',bug_scope='Product / Platform (Core)',recon_type='Not Applicable',environment='UAT',detection_stage='Pre: QA / SIT',bug_category='Functional',steps_to_reproduce='Upload the reference file, run parser, inspect output.',expected_result='References preserved as text.',actual_result='References gain decimal suffixes.');d.update(overrides)
    r=e['clients']['process_designer'].post('/api/issues',json={'data':d});assert r.status_code==201,r.text;return r.json()
def act(e,b,role,action,**kw):return e['clients'][role].post('/api/issues/'+b['bug_id']+'/workflow',json={'revision':b['revision'],'action':action,**kw})
def fix(e,b,route='product'):
    r=act(e,b,route+'_developer','submit_fix',resolution='Treat numeric reference fields as text to avoid duplicate decimals.',rca='Parser inferred a numeric type and added decimal suffixes.',data={'resolution_type':'Fixed - Code Change','root_cause_category':'Code Defect','code_ref':'commit:abc123','developer_test_evidence':'Parser unit tests run 42','verification_steps':'Import the source reference sample; compare exact text output.'});assert r.status_code==200,r.text;return r.json()
def close(e,b,route='product'):
    r=act(e,b,'quality_analyst' if route=='product' else 'process_designer','accept',note='Retested source file and verified text output.',data={'qa_test_evidence':'QA case PARSER-42 passed'});assert r.status_code==200,r.text;return r.json()

def test_seed_roles_and_permissions(env):
    env['main'].initialize();assert env['admin'].get('/api/issues').json()['total']==99
    assert env['admin'].get('/api/me').json()['user']['role']=='super_admin'
    for role in ['manager','product_developer','process_developer']:
        assert env['clients'][role].post('/api/issues',json={'data':{'title':'Forbidden'}}).status_code==403
    assert env['clients']['manager'].get('/api/performance').status_code==200
    assert env['clients']['product_developer'].get('/api/performance').status_code==403

def test_v1_upgrade_preserves_users_and_sets_business_teams(env):
    m=env['main']
    with m.db() as c:
        c.execute('CREATE SCHEMA migration_check')
        c.execute('SET LOCAL search_path TO migration_check')
        c.execute((m.ROOT/'app/schema.sql').read_text())
        for role in ['admin','editor','viewer']:
            c.execute('INSERT INTO users(email,name,password_hash,role) VALUES(%s,%s,%s,%s)',(role+'@upgrade.example',role,'placeholder-hash',role))
        c.execute((m.ROOT/'app/migration_v2.sql').read_text())
        rows=c.execute('SELECT role,team FROM users ORDER BY id').fetchall()
        assert rows[0]['role']=='super_admin'
        assert rows[1]=={'role':'product_developer','team':'Product Team'}
        assert rows[2]['role']=='manager'
        c.execute('SET LOCAL search_path TO public')
        c.execute('DROP SCHEMA migration_check CASCADE')

def test_product_flow_mandatory_rca_tester_and_library(env):
    b=create(env);assert b['bug_id']=='BUG-0100';assert b['workflow_route']=='product'
    assert act(env,b,'product_developer','submit_fix',resolution='Fix',rca='').status_code==422
    assert act(env,b,'process_designer','accept',note='Wrong tester').status_code==403
    b=fix(env,b);assert b['assignee_user_id']==env['people']['quality_analyst']['id']
    assert act(env,b,'product_developer','accept',note='Forbidden').status_code==403
    b=close(env,b);env['closed']=b;assert b['status']=='Closed'
    assert b['bug_id'] in {x['bug_id'] for x in env['admin'].get('/api/knowledge').json()['items']}

def test_process_return_loop_and_response(env):
    b=create(env,'process');r=act(env,b,'process_developer','acknowledge');assert r.status_code==200;b=r.json();b=fix(env,b,'process')
    assert act(env,b,'quality_analyst','accept',note='Wrong route').status_code==403
    r=act(env,b,'process_designer','return',note='Blank reference still fails');assert r.status_code==200,r.text;b=r.json();assert b['return_count']==1
    b=close(env,fix(env,b,'process'),'process')
    with env['main'].db() as c:
        cycles=c.execute('SELECT * FROM work_cycles WHERE issue_id=%s ORDER BY id',(b['bug_id'],)).fetchall();assert len(cycles)==2;assert cycles[0]['responded_at'];assert cycles[0]['returned_at']

def test_reopen_withdraws_article(env):
    b=env['closed'];r=act(env,b,'quality_analyst','reopen',note='Regression detected');assert r.status_code==200,r.text;b=r.json();assert b['reopen_count']==1
    assert b['bug_id'] not in {a['bug_id'] for a in env['admin'].get('/api/knowledge').json()['items']}
    env['closed']=close(env,fix(env,b))

def test_workflow_cannot_be_bypassed_and_concurrency(env):
    b=create(env);c=env['clients']['process_designer'];url='/api/issues/'+b['bug_id']
    assert c.patch(url,json={'revision':b['revision'],'data':{'status':'Closed'}}).status_code==422
    payload={'revision':b['revision'],'data':{'priority':'P1 - Immediate'}}
    assert c.patch(url,json=payload).status_code==200;assert c.patch(url,json=payload).status_code==409
    b=create(env,'process');assert act(env,b,'process_developer','reassign',developer_user_id=env['people']['product_developer']['id'],tester_user_id=env['people']['process_designer']['id']).status_code==422

def test_upload_documents_and_size(env):
    b=create(env);c=env['clients']['process_designer'];url='/api/issues/'+b['bug_id']
    assert c.post(url+'/attachments',files={'file':('evidence.csv',b'key,value\na,1')}).status_code==201
    assert c.post(url+'/attachments',files={'file':('spoof.pdf',b'not PDF')}).status_code==422
    assert c.post(url+'/attachments',files={'file':('bad.exe',b'MZ')}).status_code==422
    assert c.post(url+'/attachments',files={'file':('large.csv',b'a'*(20*1024*1024+1))}).status_code==413
    assert c.post(url+'/comments',json={'body':'Staff note','internal':True}).status_code==201

def test_bulk_users_and_master_management(env):
    data=b'email,name,role,team,active,password\nbulk@example.com,Bulk User,process_developer,Process Team,true,Disposable-Password-123!\n'
    for apply in ['false','true']:
        r=env['admin'].post('/api/bulk/users',files={'file':('users.csv',data)},data={'apply':apply});assert r.status_code==200,r.text
    assert sum(x['email']=='bulk@example.com' for x in env['admin'].get('/api/users').json())==1
    bad=data+b'invalid,Bad,process_developer,Process Team,true,short\n'
    assert env['admin'].post('/api/bulk/users',files={'file':('bad.csv',bad)},data={'apply':'true'}).status_code==422
    for op,value,new in [('add','Test module',''),('rename','Test module','Renamed module'),('delete','Renamed module','')]:
        assert env['admin'].post('/api/masters',json={'group':'Module','operation':op,'value':value,'new_value':new}).status_code==200
    csv=b'group,operation,value,new_value\nModule,add,Bulk Module,\n'
    assert env['admin'].post('/api/bulk/masters',files={'file':('masters.csv',csv)},data={'apply':'true'}).status_code==200

def test_admin_and_last_superadmin_protection(env):
    assert env['clients']['admin'].put('/api/rights',json={'roles':BASE}).status_code==200
    u=env['admin'].get('/api/me').json()['user'];body={k:u[k] for k in ['email','name','role','clients','active']};body['role']='admin'
    assert env['clients']['admin'].put('/api/users/'+str(u['id']),json=body).status_code==403
    assert env['admin'].put('/api/users/'+str(u['id']),json=body).status_code==422

def test_chat_sources_and_client_boundaries(env):
    r=env['clients']['manager'].post('/api/chat',json={'message':'duplicate reference decimals parser'});assert r.status_code==200;assert r.json()['sources']
    client=env['clients']['client'];assert client.get('/api/knowledge').json()['items']==[]
    assert env['admin'].post('/api/knowledge/'+env['closed']['bug_id']+'/publish',json={'visibility':'client_specific'}).status_code==200
    assert client.post('/api/chat',json={'message':'duplicate decimals parser'}).json()['sources']
    assert client.get('/api/archive').status_code==403;assert client.get('/api/performance').status_code==403
    assert all('source_metadata' not in d and 'developer_rca' not in d for d in client.get('/api/issues').json()['items'])

def test_performance_metrics_and_drilldown(env):
    data=env['clients']['manager'].get('/api/performance').json();assert data['tracked_cycles']>0
    p=next(x for x in data['employees'] if x['role']=='process_developer' and x['assigned_bugs']);assert p['returns']==1;assert p['avg_response_hours'] is not None
    assert env['clients']['manager'].get('/api/performance/'+str(p['user_id'])+'/issues').json()

def test_branded_xlsx_and_pdf_reports(env):
    for kind in ['dashboard','issues','clients','performance','knowledge','releases','coverage','users','audit']:
        for fmt in ['xlsx','pdf']:
            r=env['admin'].get('/api/reports/'+kind+'.'+fmt);assert r.status_code==200,(kind,fmt,r.text[:200])
            if fmt=='pdf':assert r.content.startswith(b'%PDF-')
            else:
                wb=load_workbook(io.BytesIO(r.content));assert wb.active['A4'].value.startswith('BancApp Automation');wb.close()

def test_export_filters_and_qa_performance(env):
    r=env['admin'].get('/api/reports/issues.xlsx?status=Closed&client=FCB')
    assert r.status_code==200
    wb=load_workbook(io.BytesIO(r.content));rows=list(wb.active.values);headers=rows[6]
    for row in rows[7:]:
        assert row[headers.index('Status')]=='Closed'
        assert 'FCB' in row[headers.index('Client / Tenant')]
    wb.close()
    employees=env['clients']['manager'].get('/api/performance').json()['employees']
    qa=next(x for x in employees if x['role']=='quality_analyst')
    designer=next(x for x in employees if x['role']=='process_designer')
    assert qa['tests_completed']>0 and qa['avg_test_hours'] is not None
    assert designer['raised_bugs']>0 and designer['tests_completed']>0

def test_email_config_encryption_cc_sla_digest_and_dedup(env,monkeypatch):
    from app import notifications as n
    cfg={'enabled':True,'transport':'smtp_starttls','sender':'support@example.com','host':'smtp.office365.com','port':587,'username':'support@example.com','secret':'Never-Echo-This-Secret','manager_cc':['boss@example.com'],'day_end_hour':0,'day_end_minute':0,'timezone':'Asia/Kolkata'}
    r=env['admin'].put('/api/connections/mail',json={'data':cfg});assert r.status_code==200,r.text;assert 'Never-Echo' not in r.text
    assert 'secret' not in env['admin'].get('/api/connections/mail').json()
    with env['main'].db() as c:stored=env['main'].setting(c,'mail');assert stored['secret']!=cfg['secret'];assert n.decrypt(stored['secret'])==cfg['secret']
    create(env)
    with env['main'].db() as c:n.scheduled(c,datetime.now(timezone.utc)+timedelta(days=5))
    with env['main'].db() as c:first=c.execute('SELECT count(*) AS n FROM notification_outbox').fetchone()['n'];n.scheduled(c,datetime.now(timezone.utc)+timedelta(days=5))
    with env['main'].db() as c:
        assert c.execute('SELECT count(*) AS n FROM notification_outbox').fetchone()['n']==first
        rows=c.execute('SELECT * FROM notification_outbox').fetchall();assert rows;assert all('boss@example.com' in x['cc'] for x in rows)
        assert any('response overdue' in x['subject'] for x in rows);assert any('resolution overdue' in x['subject'] for x in rows);assert any('Day-end' in x['subject'] for x in rows)
    sent=[];monkeypatch.setattr(n,'send',lambda cfg,to,cc,subject,body:sent.append(subject));n.run_once(env['main'].db);assert sent

def test_email_retry_and_csrf(env,monkeypatch):
    from app import notifications as n
    with env['main'].db() as c:n.queue(c,'retry-test',['user@example.com'],['boss@example.com'],'Retry test','body')
    def fail(*a):raise RuntimeError('sensitive provider detail')
    monkeypatch.setattr(n,'send',fail);n.run_once(env['main'].db)
    with env['main'].db() as c:r=c.execute("SELECT * FROM notification_outbox WHERE dedup_key='retry-test'").fetchone();assert r['status']=='retry';assert r['last_error']=='RuntimeError'
    client=env['clients']['process_designer'];old=client.headers.pop('X-CSRF-Token');assert client.post('/api/issues',json={'data':{'title':'Forbidden'}}).status_code==403;client.headers['X-CSRF-Token']=old

def test_reporting_stage_cannot_forge_closure_and_required_fields(env):
    template=create(env)
    base={k:template[k] for k in ['title','client','environment','date_reported','source','bug_scope','product_module','recon_type','detection_stage','bug_category','severity','priority','steps_to_reproduce','expected_result','actual_result','developer_user_id','tester_user_id']}
    c=env['clients']['process_designer']
    for key in ['expected_result','actual_result','steps_to_reproduce','recon_type']:
        d=dict(base);d.pop(key);assert c.post('/api/issues',json={'data':d}).status_code==422,key
    for key,value in [('closure_date',date.today().isoformat()),('developer_rca','Made up'),('qa_test_evidence','not tested'),('resolution_type','Fixed - Code Change')]:
        assert c.post('/api/issues',json={'data':{**base,key:value}}).status_code==422,key
    assert c.post('/api/issues',json={'data':{**base,'regression':'Yes'}}).status_code==422
    assert c.post('/api/issues',json={'data':{**base,'financial_impact':'Yes','severity':'S4 - Low','impact_notes':'money mismatch'}}).status_code==422
    assert c.post('/api/issues',json={'data':{**base,'financial_impact':'Yes','impact_assessment':'Quantified','impact_notes':'incorrect settlement','records_affected':0,'amount_impacted_inr':'0'}}).status_code==422
    r=c.post('/api/issues',json={'data':{**base,'financial_impact':'Yes','impact_assessment':'Under assessment','impact_notes':'Investigating settlement mismatch','watcher_user_ids':[env['people']['manager']['id']]}})
    assert r.status_code==201,r.text;assert r.json()['watcher_user_ids']==[env['people']['manager']['id']]

def test_fix_and_testing_capture_evidence_and_actor_checks(env):
    b=create(env,regression='Yes',last_working_version='2.8')
    payload={'resolution':'Fix parser type mapping','rca':'Incorrect numeric inference','data':{'resolution_type':'Fixed - Code Change','root_cause_category':'Code Defect','developer_test_evidence':'unit tests','verification_steps':'Compare reference strings'}}
    assert act(env,b,'product_developer','submit_fix',**payload).status_code==422
    payload['data'].update(code_ref='commit:def456',regression_test_ref='REG-22',prevention_action='Add a permanent reference-type test')
    r=act(env,b,'product_developer','submit_fix',**payload);assert r.status_code==200,r.text;b=r.json()
    assert act(env,b,'quality_analyst','accept',note='Looks good').status_code==422
    assert act(env,b,'quality_analyst','accept',note='Regression failed',data={'qa_test_evidence':'QA-22','regression_test_result':'Failed'}).status_code==422
    r=act(env,b,'quality_analyst','accept',note='Regression passed',data={'qa_test_evidence':'QA-22','regression_test_result':'Passed'});assert r.status_code==200,r.text;b=r.json()
    assert env['clients']['product_developer'].patch('/api/issues/'+b['bug_id'],json={'revision':b['revision'],'data':{'qa_test_evidence':'forged'}}).status_code==422

def test_production_release_deployment_and_client_closure_gates(env):
    admin=env['admin'];today=date.today().isoformat();release={'release_id':'LIFECYCLE-1','version':'3.1','type':'Hotfix','planned_date':today,'status':'Planned'}
    r=admin.put('/api/releases/LIFECYCLE-1',json=release);assert r.status_code==200,r.text
    b=create(env,source='Client Reported',environment='Production',detection_stage='Post: Production - BAU',target_fix_release='LIFECYCLE-1',release_blocker='Yes',release_blocker_reason='Incorrect exported reference')
    r=act(env,b,'product_developer','submit_fix',resolution='Preserve reference strings',rca='Numeric inference bug',data={'resolution_type':'Fixed - Code Change','root_cause_category':'Code Defect','code_ref':'pr:91','developer_test_evidence':'CI-91','verification_steps':'Run parser smoke test','prevention_action':'Reference string regression suite','post_deploy_action':'Hotfix','target_fix_release':'LIFECYCLE-1'})
    assert r.status_code==200,r.text;b=r.json()
    assert act(env,b,'quality_analyst','accept',note='QA passed',data={'qa_test_evidence':'QA-91'}).status_code==422
    blocked={**release,'revision':1,'status':'Released','actual_date':today};assert admin.put('/api/releases/LIFECYCLE-1',json=blocked).status_code==422
    r=act(env,b,'quality_analyst','verify',note='QA cases passed',data={'qa_test_evidence':'QA-91'});assert r.status_code==200,r.text;b=r.json();assert b['status']=='Ready for Deployment'
    assert admin.put('/api/releases/LIFECYCLE-1',json=blocked).status_code==200
    assert act(env,b,'product_developer','deploy',data={'actual_fix_release':'LIFECYCLE-1'}).status_code==422
    r=act(env,b,'product_developer','deploy',data={'actual_fix_release':'LIFECYCLE-1','deployment_ticket_ref':'CHG-91','deployment_evidence':'Pipeline run 91','client_production_deployment_date':today});assert r.status_code==200,r.text;b=r.json();assert b['status']=='Ready for Closure'
    assert act(env,b,'quality_analyst','accept',note='Production verified').status_code==422
    r=act(env,b,'quality_analyst','accept',note='Production verified; client confirmed',data={'client_confirmation':'Confirmed','client_confirmation_ref':'Client ticket 91 reply','rca_shared':'Yes','rca_shared_ref':'Client ticket 91 RCA attachment'});assert r.status_code==200,r.text;b=r.json();assert b['status']=='Closed'
    r=admin.get('/api/issues/'+b['bug_id']+'/record.xlsx');assert r.status_code==200
    wb=load_workbook(io.BytesIO(r.content));rows=list(wb.active.values);assert any(row[0]=='Developer RCA' and row[1]=='Numeric inference bug' for row in rows);assert any(row[0]=='Deployment Evidence Ref' and row[1]=='Pipeline run 91' for row in rows);wb.close()
    assert admin.get('/api/issues/'+b['bug_id']+'/record.pdf').content.startswith(b'%PDF-')
    # Reopening withdraws the approved answer and resets the verification gate.
    r=act(env,b,'quality_analyst','reopen',note='Regression in production');assert r.status_code==200,r.text;b=r.json();assert not b.get('deployed_at') and not b.get('developer_rca') and not b.get('deployment_evidence') and not b.get('actual_fix_release')

def test_milestone_signoff_requires_designated_tester(env):
    b=create(env,'process');today=date.today().isoformat()
    assert act(env,b,'process_developer','milestones',data={'process_signoff_date':today}).status_code==403
    r=act(env,b,'process_developer','milestones',data={'actual_handover_date':today});assert r.status_code==200,r.text;b=r.json()
    r=act(env,b,'process_designer','milestones',data={'process_signoff_date':today});assert r.status_code==200,r.text
    assert act(env,r.json(),'process_designer','milestones',data={'process_signoff_date':(date.today()+timedelta(days=1)).isoformat()}).status_code==422

def test_client_intake_and_no_internal_assignment(env):
    client=env['clients']['client'];data={'title':'Client source mismatch','client':'FCB','environment':'UAT','steps_to_reproduce':'Run the sample reconciliation','expected_result':'Balanced totals','actual_result':'Unbalanced totals'}
    r=client.post('/api/issues',json={'data':data});assert r.status_code==201,r.text;assert r.json()['status']=='New'
    assert client.post('/api/issues',json={'data':{**data,'developer_user_id':env['people']['product_developer']['id']}}).status_code==403
    assert client.post('/api/issues',json={'data':{**data,'client':'NPCI'}}).status_code==403

def test_admin_and_manager_rbac_for_direct_api_requests(env):
    manager=env['clients']['manager'];dev=env['clients']['product_developer'];client=env['clients']['client']
    for c in [manager,dev,client]:
        assert c.post('/api/masters',json={'group':'Module','operation':'add','value':'Forbidden'}).status_code==403
        assert c.post('/api/bulk/masters',files={'file':('master.csv',b'group,operation,value,new_value\nModule,add,Forbidden,\n')},data={'apply':'true'}).status_code==403
        assert c.put('/api/rights',json={'roles':BASE}).status_code==403
        assert c.put('/api/connections/mail',json={'data':{'enabled':False}}).status_code==403
    for c in [dev,client]:
        assert c.get('/api/reports/performance.xlsx').status_code==403
        assert c.get('/api/performance').status_code==403
    assert manager.get('/api/reports/performance.xlsx').status_code==200

def test_multiple_attachment_categories_and_document_client_isolation(env):
    from pathlib import Path
    b=create(env,client='NPCI');c=env['clients']['process_designer'];url='/api/issues/'+b['bug_id']
    for name,content in [('evidence-one.csv',b'a,b\n1,2'),('evidence-two.csv',b'a,b\n2,3'),('screenshot.png',(env['main'].ROOT/'app/static/bancapp-logo.png').read_bytes())]:
        assert c.post(url+'/attachments',files={'file':(name,content)}).status_code==201
    files=c.get(url).json()['attachments'];assert len(files)==3
    assert sum(f['category']=='supporting_document' for f in files)==2
    assert sum(f['category']=='media' for f in files)==1
    rows=env['admin'].get('/api/documents').json();assert len([r for r in rows if r['issue_id']==b['bug_id']])==2
    outsider=env['clients']['client'];assert all(r['issue_id']!=b['bug_id'] for r in outsider.get('/api/documents').json())
    assert outsider.get('/api/attachments/'+files[0]['id']).status_code==404

def test_employee_specific_exports(env):
    uid=env['people']['product_developer']['id'];r=env['clients']['manager'].get('/api/reports/performance.xlsx?developer_id='+str(uid));assert r.status_code==200,r.text
    wb=load_workbook(io.BytesIO(r.content));rows=list(wb.active.values);data=rows[7:];assert len(data)==1;assert data[0][0]=='QA product_developer';wb.close()

def test_separate_request_types_ids_and_exports(env):
    records=[]
    for kind,prefix in [('New Requirement','REQ-'),('Feature Request','FTR-'),('Change Request','CHG-')]:
        b=create(env,issue_type=kind,business_justification='Reduce manual investigation',acceptance_criteria='Export preserves exact identifiers and includes the audit reference',title=kind+' export enhancement')
        assert b['bug_id'].startswith(prefix);assert b['request_kind']==kind;assert b['due_date'] is None and b['sla_status']=='Not Applicable';records.append(b)
        items=env['admin'].get('/api/issues',params={'request_type':kind}).json()['items'];assert items and all(x['request_kind']==kind for x in items)
        r=env['admin'].get('/api/reports/issues.xlsx',params={'request_type':kind});assert r.status_code==200
        wb=load_workbook(io.BytesIO(r.content));rows=list(wb.active.values);assert all(row[0]==kind for row in rows[7:]);wb.close()
    assert env['admin'].patch('/api/issues/'+records[0]['bug_id'],json={'revision':records[0]['revision'],'data':{'issue_type':'Bug'}}).status_code==422
    summary=env['admin'].get('/api/dashboard').json()['request_type_summary'];assert {r['request_kind'] for r in summary}=={'Bug','New Requirement','Feature Request','Change Request'}

def test_sla_instance_counts_are_attributed_and_deduplicated_without_email(env):
    b=create(env,date_reported=(date.today()-timedelta(days=10)).isoformat());now=datetime.now(timezone.utc)
    with env['main'].db() as c:
        c.execute('UPDATE work_cycles SET assigned_at=%s,response_due_at=%s WHERE issue_id=%s',(now-timedelta(days=10),now-timedelta(days=9),b['bug_id']))
        c.execute("UPDATE issue_events SET created_at=%s WHERE issue_id=%s AND kind='assigned'",(now-timedelta(days=10),b['bug_id']))
    for _ in range(2):
        data=env['clients']['manager'].get('/api/performance').json();person=next(p for p in data['employees'] if p['user_id']==env['people']['product_developer']['id']);assert person['response_sla_breaches']>=1;assert person['resolution_sla_breaches']>=1
    rows=env['clients']['manager'].get('/api/sla-breaches').json();related=[r for r in rows if r['issue_id']==b['bug_id']];assert len(related)==2;assert all(r['user_id']==env['people']['product_developer']['id'] for r in related)

def test_rankings_return_top_three_eligible_people(env):
    b=create(env);now=datetime.now(timezone.utc)
    for i in range(6):
        r=env['admin'].post('/api/users',json={'name':f'Ranking developer {i}','email':f'ranking{i}@example.com','role':'product_developer','password':PASSWORD});assert r.status_code==201
        with env['main'].db() as c:
            for n in range(3):c.execute('INSERT INTO work_cycles(issue_id,developer_id,assigned_at,responded_at,fixed_at) VALUES(%s,%s,%s,%s,%s)',(b['bug_id'],r.json()['id'],now-timedelta(hours=20),now-timedelta(hours=19),now-timedelta(hours=19-i)))
    data=env['clients']['manager'].get('/api/performance').json();assert len(data['best_performers'])==3;assert len(data['worst_performers'])==3
    assert all(p['fix_sample']>=3 for p in data['best_performers']+data['worst_performers'])
    assert [p['avg_fix_hours'] for p in data['worst_performers']]==sorted([p['avg_fix_hours'] for p in data['worst_performers']],reverse=True)

def test_complete_management_dashboard_pdf(env):
    from pypdf import PdfReader
    r=env['admin'].get('/api/reports/dashboard.pdf');assert r.status_code==200,r.text[:200]
    reader=PdfReader(io.BytesIO(r.content));text='\n'.join(p.extract_text() for p in reader.pages)
    for label in ['Request category overview','Client workload','Status distribution','Attention and SLA breaches','Data readiness','Employee performance','Team averages','Top 3 best performers','Top 3 worst performers','Complete current request register']:assert label in text,label
    assert 'New Requirement' in text

def test_user_activity_admin_report_and_login(env):
    r=env['admin'].get('/api/user-activity');assert r.status_code==200;data=r.json();person=next(x for x in data['users'] if x['id']==env['people']['product_developer']['id']);assert person['last_login'];assert person['last_action_at'];assert person['action_count']>0
    assert any(a['action']=='Signed in' for a in data['actions'])
    assert env['clients']['manager'].get('/api/user-activity').status_code==403
    assert env['clients']['product_developer'].get('/api/reports/user_activity.xlsx').status_code==403
    for fmt in ['pdf','xlsx']:assert env['admin'].get('/api/reports/user_activity.'+fmt).status_code==200

def test_master_modify_and_downloadable_formats(env):
    lists=env['admin'].get('/api/settings').json()['lists'];values=lists['Module']+['Modified module example']
    r=env['admin'].post('/api/masters',json={'group':'Module','operation':'modify','values':values});assert r.status_code==200,r.text
    assert 'Modified module example' in env['admin'].get('/api/meta').json()['lists']['Module']
    assert env['admin'].post('/api/masters',json={'group':'Status','operation':'modify','values':['New']}).status_code==422
    assert env['admin'].get('/api/bulk/template/masters.csv').text.strip()=='group,operation,value,new_value'
    r=env['admin'].get('/api/bulk/template/masters');wb=load_workbook(io.BytesIO(r.content));assert list(next(wb.active.values))==['group','operation','value','new_value'];wb.close()
    assert env['clients']['manager'].get('/api/bulk/template/masters.csv').status_code==403

def test_complete_issue_detail_includes_latest_action_and_evidence(env):
    b=create(env);url='/api/issues/'+b['bug_id'];client=env['clients']['process_designer']
    client.post(url+'/attachments',files={'file':('Current_evidence.csv',b'expected,actual\n00123,123.0')})
    client.post(url+'/comments',json={'body':'Latest remarks: awaiting source-file retest'})
    d=client.get(url).json();assert d['attachments'][0]['name']=='Current_evidence.csv';assert d['latest_action']['action']=='Comment added';assert d['issue']['steps_to_reproduce'];assert d['cycles'];assert d['history'];assert d['comments'][-1]['body'].startswith('Latest remarks')

def test_client_can_submit_requirement_with_acceptance_criteria(env):
    c=env['clients']['client'];r=c.post('/api/issues',json={'data':{'title':'Client feature request','issue_type':'Feature Request','client':'FCB','environment':'UAT','business_justification':'Avoid manual export edits','acceptance_criteria':'Add selectable identifier columns and preserve string values','expected_result':'A reusable configurable export'}})
    assert r.status_code==201,r.text;d=r.json();assert d['bug_id'].startswith('FTR-');assert d['sla_status']=='Not Applicable';assert d['status']=='New'

def test_login_history_survives_user_email_edit(env):
    user=env['people']['quality_analyst'];r=env['admin'].put('/api/users/'+str(user['id']),json={'name':user['name'],'email':'quality.changed@example.com','role':'quality_analyst','active':True});assert r.status_code==200,r.text
    data=env['admin'].get('/api/user-activity').json();person=next(p for p in data['users'] if p['id']==user['id']);assert person['last_login'];assert any(a.get('user_id')==user['id'] and a['action']=='Signed in' for a in data['actions'])

@pytest.fixture
def notification_config(env):
    from copy import deepcopy
    old=env['admin'].get('/api/notification-centre').json()['policy']
    draft=deepcopy(old)
    for rule in draft['defaults'].values():rule.update(enabled=False,frequency='off',locked=False)
    draft.update(groups=[],users={},timezone='UTC',daily_time='23:59',weekly_time='17:00',weekly_day=4)
    def save(policy):
        current=env['admin'].get('/api/notification-centre').json()['policy'];policy=deepcopy(policy);policy['revision']=current['revision'];r=env['admin'].put('/api/notification-centre',json={'revision':current['revision'],'policy':policy});assert r.status_code==200,r.text;return r.json()['policy']
    yield draft,save
    save(old)

def test_notification_admin_access_templates_and_revision(env,notification_config):
    from copy import deepcopy
    draft,save=notification_config
    for role in ['manager','product_developer','client']:
        c=env['clients'][role];assert c.get('/api/notification-centre').status_code==403;assert c.post('/api/notification-centre/preview',json={'user_id':env['people']['product_developer']['id'],'event_type':'created'}).status_code==403
    draft['templates']['created']={'subject':'Custom {{issue_id}}','body':'Dear {{recipient_name}}\nStatus {{status}}\n{{app_url}}'};p=save(draft)
    r=env['admin'].post('/api/notification-centre/preview',json={'user_id':env['people']['product_developer']['id'],'event_type':'created','policy':p});assert r.status_code==200,r.text;assert r.json()['subject']=='Custom BUG-0123';assert 'QA product_developer' in r.json()['body'];assert r.json()['sample']
    assert env['admin'].put('/api/notification-centre',json={'revision':p['revision']-1,'policy':p}).status_code==409
    p=deepcopy(p);p['templates']['created']['body']='{{api_key}}';assert env['admin'].put('/api/notification-centre',json={'revision':p['revision'],'policy':p}).status_code==422

def test_group_and_individual_effective_policy_preview(env,notification_config):
    draft,save=notification_config;uid=env['people']['product_developer']['id']
    draft['defaults']['comment'].update(enabled=True,frequency='immediate')
    draft['groups']=[{'id':'product-team','name':'Product mandatory weekly','scope':'team','value':'Product Team','priority':0,'rules':{'comment':{'frequency':'weekly','locked':True}}}]
    draft['users']={str(uid):{'rules':{'comment':{'frequency':'off','enabled':False}}}}
    p=save(draft);r=env['admin'].post('/api/notification-centre/preview',json={'user_id':uid,'event_type':'comment','policy':p});assert r.status_code==200,r.text;rule=r.json()['effective_rule'];assert rule['frequency']=='weekly';assert rule['locked'];assert rule['source']=='Product mandatory weekly'

def test_notification_daily_digest_batches_and_deduplicates(env,notification_config):
    from app.notification_delivery import publish,process
    draft,save=notification_config;draft['defaults']['comment'].update(enabled=True,frequency='daily');draft['templates']['daily_digest']={'subject':'Daily {{item_count}} updates','body':'Hello {{recipient_name}}\n{{items}}'};save(draft)
    b=create(env);now=datetime(2026,11,18,10,tzinfo=timezone.utc)
    with env['main'].db() as c:
        first=publish(c,'comment',b,event_key='daily-policy-1',now=now);second=publish(c,'comment',b,event_key='daily-policy-2',now=now);process(c,now)
        assert c.execute('SELECT count(*) AS n FROM notification_deliveries WHERE event_id=ANY(%s) AND status=\'pending\'',([first,second],)).fetchone()['n']==6
    due=datetime(2026,11,18,23,59,1,tzinfo=timezone.utc)
    with env['main'].db() as c:process(c,due)
    with env['main'].db() as c:
        rows=c.execute("SELECT DISTINCT o.* FROM notification_outbox o JOIN notification_deliveries d ON d.outbox_id=o.id WHERE d.event_id=ANY(%s)",([first,second],)).fetchall();assert len(rows)==3;assert all(r['subject']==f"Daily {len(r['policy_metadata']['event_ids'])} updates" and 'boss@example.com' in r['cc'] for r in rows);assert all(r['body'].count(b['bug_id'])==2 for r in rows);process(c,due)
        assert c.execute('SELECT count(DISTINCT outbox_id) AS n FROM notification_deliveries WHERE event_id=ANY(%s)',([first,second],)).fetchone()['n']==3

def test_weekly_schedule_and_immediate_individual_override(env,notification_config):
    from app.notification_delivery import publish,process
    draft,save=notification_config;uid=env['people']['product_developer']['id'];draft['defaults']['comment'].update(enabled=True,frequency='weekly');draft['users']={str(uid):{'rules':{'comment':{'enabled':True,'frequency':'immediate'}}}};save(draft)
    b=create(env);now=datetime(2026,11,16,10,tzinfo=timezone.utc)
    with env['main'].db() as c:
        event=publish(c,'comment',b,event_key='weekly-policy-1',now=now);process(c,now)
        rows=c.execute('SELECT * FROM notification_deliveries WHERE event_id=%s',(event,)).fetchall();assert sum(r['status']=='queued' for r in rows)==1;assert next(r for r in rows if r['user_id']==uid)['frequency']=='immediate'
        process(c,datetime(2026,11,20,17,0,1,tzinfo=timezone.utc));assert all(r['status']=='queued' for r in c.execute('SELECT * FROM notification_deliveries WHERE event_id=%s',(event,)).fetchall())

def test_disabling_event_cancels_queued_notifications(env,notification_config):
    from app.notification_delivery import publish,process
    draft,save=notification_config;draft['defaults']['comment'].update(enabled=True,frequency='immediate');save(draft);b=create(env)
    with env['main'].db() as c:event=publish(c,'comment',b,event_key='cancel-policy-1');process(c)
    draft['defaults']['comment'].update(enabled=False,frequency='off');save(draft)
    with env['main'].db() as c:
        process(c);rows=c.execute('SELECT * FROM notification_deliveries WHERE event_id=%s',(event,)).fetchall();assert rows and all(r['status']=='suppressed' for r in rows)

def test_template_editor_permission_cannot_change_delivery_policy(env,notification_config):
    from copy import deepcopy
    draft,save=notification_config;save(draft)
    r=env['admin'].post('/api/users',json={'name':'Template Editor','email':'template.editor@bancapp.in','role':'product_developer','permissions':{'edit_notification_templates':True},'password':PASSWORD});assert r.status_code==201
    with TestClient(env['main'].app) as editor:
        r=editor.post('/api/login',json={'email':'template.editor@bancapp.in','password':PASSWORD});editor.headers['X-CSRF-Token']=r.json()['csrf'];p=editor.get('/api/notification-centre').json()['policy'];p['templates']['comment']['body']='Editor text {{issue_id}}'
        assert editor.put('/api/notification-centre',json={'revision':p['revision'],'policy':p}).status_code==200
        p=editor.get('/api/notification-centre').json()['policy'];p['defaults']['comment'].update(enabled=True,frequency='weekly');assert editor.put('/api/notification-centre',json={'revision':p['revision'],'policy':p}).status_code==403

def test_notification_delegation_persists_across_restart(env):
    from copy import deepcopy
    roles=deepcopy(BASE);roles['admin']=[k for k in roles['admin'] if k not in {'manage_notifications','edit_notification_templates','manage_notification_overrides'}]
    try:
        assert env['admin'].put('/api/rights',json={'roles':roles}).status_code==200;env['main'].initialize();assert env['clients']['admin'].get('/api/notification-centre').status_code==403
    finally:assert env['admin'].put('/api/rights',json={'roles':BASE}).status_code==200


# ---------------------------------------------------------------- release 4.2: MFA, email codes, password reset
import logging,time
import app.main  # noqa: F401 - main must load first (routers import it back)
from app import auth_flows as A
REAL_DELIVER=A.deliver

NEW_PASSWORD='Brand-New-Password-789!'

@pytest.fixture
def mfa(env,monkeypatch):
    """MFA enforced, outbound auth mail captured, throttles cleared (all test clients share one IP)."""
    m=env['main'];monkeypatch.setattr(m,'MFA_REQUIRED',True)
    sent=[];monkeypatch.setattr(A,'deliver',lambda to,subject,body,label='',code='':sent.append({'to':to,'subject':subject,'body':body,'code':code}))
    with m.db() as c:c.execute('DELETE FROM login_attempts')
    return {'sent':sent,'m':m,'admin':env['admin'],'env':env}

def set_mail(m,enabled):
    with m.db() as c:
        old=c.execute("SELECT data->>'enabled' AS v FROM settings WHERE key='mail'").fetchone()['v']=='true'
        c.execute("UPDATE settings SET data=jsonb_set(data,'{enabled}',%s::jsonb) WHERE key='mail'",('true' if enabled else 'false',))
    return old

def new_user(mfa,name,role='product_developer'):
    r=mfa['admin'].post('/api/users',json={'name':name,'email':name.lower().replace(' ','.')+'@bancapp.in','role':role,'password':PASSWORD});assert r.status_code==201,r.text
    return r.json()
def fresh(mfa):
    from fastapi.testclient import TestClient
    return TestClient(mfa['m'].app)
def password_login(client,email,password=PASSWORD):return client.post('/api/login',json={'email':email,'password':password})
def enroll(mfa,client,email):
    r=password_login(client,email);assert r.status_code==200 and r.json()['mfa']=='enroll',r.text
    ch=r.json()['challenge'];e=client.post('/api/auth/mfa/enroll',json={'challenge':ch});assert e.status_code==200,e.text
    secret=e.json()['secret'];v=client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':A.totp(secret,int(time.time()//30))});assert v.status_code==200,v.text
    return secret,v.json()

def test_totp_matches_rfc6238_vectors():
    secret=base64.b32encode(b'12345678901234567890').decode().rstrip('=')
    for moment,want in {59:'287082',1111111109:'081804',1234567890:'005924',2000000000:'279037',20000000000:'353130'}.items():assert A.totp(secret,moment//30)==want
    assert A.check_totp(secret,'287 082',now=59)==1                      # spaces are tolerated
    assert A.check_totp(secret,'287082',last_step=1,now=59) is None       # replay of an already used step
    assert A.check_totp(secret,'287082',now=59+30*5) is None              # outside the clock-skew window
    assert A.check_totp(secret,'28708',now=59) is None

def test_password_is_only_the_first_factor_and_first_login_enrols_authenticator(mfa):
    new_user(mfa,'Mfa One');client=fresh(mfa);email='mfa.one@bancapp.in'
    r=password_login(client,email);body=r.json();assert r.status_code==200 and body['mfa']=='enroll' and 'user' not in body and 'csrf' not in body
    assert 'tracker_session' not in client.cookies and client.get('/api/me').status_code==401        # no session yet
    ch=body['challenge'];e=client.post('/api/auth/mfa/enroll',json={'challenge':ch}).json()
    assert e['qr'].startswith('data:image/svg+xml') and e['uri'].startswith('otpauth://totp/') and 'secret='+e['secret'] in e['uri']
    assert client.post('/api/auth/mfa/enroll',json={'challenge':ch}).json()['secret']==e['secret']     # stable while enrolling
    assert client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':'000000'}).status_code==400
    assert client.get('/api/me').status_code==401
    v=client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':A.totp(e['secret'],int(time.time()//30))});assert v.status_code==200
    out=v.json();assert out['user']['mfa_enabled'] is True and len(out['recovery_codes'])==10 and all(re.fullmatch(r'[A-Z2-9]{5}-[A-Z2-9]{5}',x) for x in out['recovery_codes'])
    client.headers['X-CSRF-Token']=out['csrf'];assert client.get('/api/me').json()['user']['email']==email
    with mfa['m'].db() as c:
        row=c.execute('SELECT mfa_secret FROM users WHERE email=%s',(email,)).fetchone()
        assert row['mfa_secret']!=e['secret'] and A.decrypt(row['mfa_secret'])==e['secret']          # encrypted at rest
        assert c.execute("SELECT count(*) AS n FROM recovery_codes r JOIN users u ON u.id=r.user_id WHERE u.email=%s AND r.code_hash=ANY(%s)",(email,out['recovery_codes'])).fetchone()['n']==0
    assert all('mfa_secret' not in u for u in mfa['admin'].get('/api/users').json())

def test_returning_login_needs_fresh_code_and_blocks_replay_and_recovery_reuse(mfa):
    new_user(mfa,'Mfa Two');email='mfa.two@bancapp.in';secret,first=enroll(mfa,fresh(mfa),email)
    client=fresh(mfa);ch=password_login(client,email).json();assert ch['mfa']=='verify'
    assert client.post('/api/auth/mfa/verify',json={'challenge':ch['challenge'],'code':A.totp(secret,int(time.time()//30))}).status_code==400   # same step as enrolment = replay
    with mfa['m'].db() as c:last=c.execute('SELECT mfa_last_step FROM users WHERE email=%s',(email,)).fetchone()['mfa_last_step']
    ok=client.post('/api/auth/mfa/verify',json={'challenge':ch['challenge'],'code':A.totp(secret,last+1)});assert ok.status_code==200 and 'recovery_codes' not in ok.json()
    assert client.post('/api/auth/mfa/verify',json={'challenge':ch['challenge'],'code':A.totp(secret,last+1)}).status_code==410                 # challenge is single-use
    code=first['recovery_codes'][0];second=fresh(mfa);c2=password_login(second,email).json()
    r=second.post('/api/auth/mfa/verify',json={'challenge':c2['challenge'],'code':code.lower()});assert r.status_code==200 and r.json()['recovery_codes_remaining']==9
    third=fresh(mfa);c3=password_login(third,email).json();assert third.post('/api/auth/mfa/verify',json={'challenge':c3['challenge'],'code':code}).status_code==400

def test_wrong_authenticator_codes_burn_the_challenge_and_throttle(mfa):
    new_user(mfa,'Mfa Three');email='mfa.three@bancapp.in';secret,_=enroll(mfa,fresh(mfa),email)
    client=fresh(mfa);ch=password_login(client,email).json()['challenge']
    for _ in range(4):assert client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':'111111'}).status_code==400
    assert client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':'111111'}).status_code==410
    assert client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':A.totp(secret,int(time.time()//30)+1)}).status_code==410      # even a right code is refused now
    for _ in range(2):
        ch=password_login(client,email).json()['challenge']
        for _ in range(5):client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':'222222'})
    ch=password_login(client,email).json()['challenge'];assert client.post('/api/auth/mfa/verify',json={'challenge':ch,'code':'333333'}).status_code==429

def test_email_code_sign_in_is_first_factor_only(mfa):
    new_user(mfa,'Mail Code');email='mail.code@bancapp.in';client=fresh(mfa)
    assert client.post('/api/auth/email-code/request',json={'email':email}).json()=={'ok':True}
    assert len(mfa['sent'])==1 and mfa['sent'][0]['to']==email and re.fullmatch(r'\d{6}',mfa['sent'][0]['code']) and mfa['sent'][0]['code'] in mfa['sent'][0]['body']
    assert client.post('/api/auth/email-code/request',json={'email':'nobody@bancapp.in'}).json()=={'ok':True} and len(mfa['sent'])==1   # identical answer, nothing sent
    code=mfa['sent'][0]['code'];wrong='000000' if code!='000000' else '000001'
    assert client.post('/api/auth/email-code/verify',json={'email':email,'code':wrong}).status_code==400
    assert client.post('/api/auth/email-code/verify',json={'email':'nobody@bancapp.in','code':code}).status_code==400
    assert client.post('/api/auth/email-code/verify',json={'email':'product.developer@bancapp.in','code':code}).status_code==400    # a code is bound to its account
    r=client.post('/api/auth/email-code/verify',json={'email':email,'code':code});assert r.status_code==200 and r.json()['mfa']=='enroll' and 'user' not in r.json()
    assert client.get('/api/me').status_code==401
    assert client.post('/api/auth/email-code/verify',json={'email':email,'code':code}).status_code==400                              # single use
    secret=client.post('/api/auth/mfa/enroll',json={'challenge':r.json()['challenge']}).json()['secret']
    done=client.post('/api/auth/mfa/verify',json={'challenge':r.json()['challenge'],'code':A.totp(secret,int(time.time()//30))});assert done.status_code==200 and done.json()['user']['email']==email
    with mfa['m'].db() as c:assert c.execute("SELECT changes FROM audit WHERE actor=%s AND action='Signed in' ORDER BY id DESC LIMIT 1",(email,)).fetchone()['changes']['method']=='email code + authenticator'

def test_email_code_guessing_burns_code_resend_cooldown_and_request_throttle(mfa):
    new_user(mfa,'Mail Burn');email='mail.burn@bancapp.in';client=fresh(mfa)
    client.post('/api/auth/email-code/request',json={'email':email});code=mfa['sent'][-1]['code'];wrong='000000' if code!='000000' else '000001'
    for _ in range(5):assert client.post('/api/auth/email-code/verify',json={'email':email,'code':wrong}).status_code==400
    assert client.post('/api/auth/email-code/verify',json={'email':email,'code':code}).status_code==400                              # burned by the 5th wrong guess
    client.post('/api/auth/email-code/request',json={'email':email});assert len(mfa['sent'])==1                                       # 30 second resend cooldown: no second mail
    with mfa['m'].db() as c:c.execute("UPDATE auth_codes SET created_at=now()-interval '1 minute'")
    client.post('/api/auth/email-code/request',json={'email':email});assert len(mfa['sent'])==2 and mfa['sent'][-1]['code']
    with mfa['m'].db() as c:
        c.execute("UPDATE auth_codes SET expires_at=now()-interval '1 second'")
    assert client.post('/api/auth/email-code/verify',json={'email':email,'code':mfa['sent'][-1]['code']}).status_code==400          # expired
    for _ in range(3):client.post('/api/auth/email-code/request',json={'email':email})
    assert client.post('/api/auth/email-code/request',json={'email':email}).status_code==429
    assert client.post('/api/auth/email-code/request',json={'email':'unknown.person@bancapp.in'}).status_code==200               # per-address count, other addresses unaffected

def test_forgot_password_reset_flow(mfa):
    new_user(mfa,'Forgot Pw');email='forgot.pw@bancapp.in';secret,_=enroll(mfa,fresh(mfa),email)
    live=fresh(mfa)                                              # an already signed-in browser
    mfa['m'].MFA_REQUIRED=False;r=password_login(live,email);live.headers['X-CSRF-Token']=r.json()['csrf'];mfa['m'].MFA_REQUIRED=True;assert live.get('/api/me').status_code==200
    client=fresh(mfa);assert client.post('/api/auth/password/forgot',json={'email':email}).json()=={'ok':True}
    assert client.post('/api/auth/password/forgot',json={'email':'ghost@bancapp.in'}).json()=={'ok':True} and len(mfa['sent'])==1
    mail=mfa['sent'][0];code=mail['code'];assert 'reset' in mail['subject'].lower() and code in mail['body']
    wrong='000000' if code!='000000' else '000001'
    assert client.post('/api/auth/password/reset',json={'email':email,'code':wrong,'new_password':NEW_PASSWORD}).status_code==400
    assert client.post('/api/auth/password/reset',json={'email':email,'code':code,'new_password':'short'}).status_code==422             # rejected without spending the code
    r=client.post('/api/auth/password/reset',json={'email':email,'code':code,'new_password':NEW_PASSWORD});assert r.status_code==200 and r.json()=={'ok':True} and 'tracker_session' not in client.cookies
    assert client.post('/api/auth/password/reset',json={'email':email,'code':code,'new_password':NEW_PASSWORD+'x'}).status_code==400   # single use
    assert live.get('/api/me').status_code==401                                                                                          # old sessions revoked
    assert 'changed' in mfa['sent'][-1]['subject'].lower() and NEW_PASSWORD not in mfa['sent'][-1]['body']
    assert password_login(fresh(mfa),email).status_code==401
    after=password_login(fresh(mfa),email,NEW_PASSWORD);assert after.status_code==200 and after.json()['mfa']=='verify'                  # reset never skips MFA
    with mfa['m'].db() as c:assert c.execute("SELECT 1 FROM audit WHERE actor=%s AND action='Password reset'",(email,)).fetchone()

def test_reset_for_unknown_or_inactive_account_reveals_nothing(mfa):
    person=new_user(mfa,'Inactive Pw');email='inactive.pw@bancapp.in';client=fresh(mfa)
    client.post('/api/auth/password/forgot',json={'email':email});code=mfa['sent'][-1]['code']
    r=mfa['admin'].put('/api/users/'+str(person['id']),json={'name':'Inactive Pw','email':email,'role':'product_developer','active':False});assert r.status_code==200,r.text
    assert client.post('/api/auth/password/reset',json={'email':email,'code':code,'new_password':NEW_PASSWORD}).status_code==400
    assert client.post('/api/auth/email-code/request',json={'email':email}).json()=={'ok':True} and len(mfa['sent'])==1
    assert client.post('/api/auth/password/reset',json={'email':'ghost@bancapp.in','code':'123456','new_password':NEW_PASSWORD}).status_code==400

def test_admin_can_reset_lost_authenticator_with_role_protection(mfa):
    person=new_user(mfa,'Lost Phone');email='lost.phone@bancapp.in';secret,_=enroll(mfa,fresh(mfa),email)
    live=fresh(mfa);mfa['m'].MFA_REQUIRED=False;live.headers['X-CSRF-Token']=password_login(live,email).json()['csrf'];mfa['m'].MFA_REQUIRED=True
    assert mfa['env']['clients']['client'].post('/api/users/'+str(person['id'])+'/mfa/reset').status_code==403
    r=mfa['admin'].post('/api/users/'+str(person['id'])+'/mfa/reset');assert r.status_code==200
    assert live.get('/api/me').status_code==401
    assert password_login(fresh(mfa),email).json()['mfa']=='enroll'                                                                     # must enrol again
    assert next(u for u in mfa['admin'].get('/api/users').json() if u['id']==person['id'])['mfa_enabled'] is False
    assert mfa['admin'].post('/api/users/999999/mfa/reset').status_code==404
    super_id=mfa['admin'].get('/api/me').json()['user']['id']
    assert mfa['env']['clients']['admin'].post('/api/users/'+str(super_id)+'/mfa/reset').status_code==403                              # plain Admin cannot touch a Super Admin
    with mfa['m'].db() as c:assert c.execute("SELECT 1 FROM audit WHERE action='MFA reset'").fetchone()

def test_recovery_codes_can_be_regenerated_only_with_a_live_code(mfa):
    new_user(mfa,'Regen Codes');email='regen.codes@bancapp.in';client=fresh(mfa);secret,first=enroll(mfa,client,email)
    client.headers['X-CSRF-Token']=first['csrf']
    assert client.post('/api/auth/recovery-codes',json={'code':'000000'}).status_code==400
    with mfa['m'].db() as c:last=c.execute('SELECT mfa_last_step FROM users WHERE email=%s',(email,)).fetchone()['mfa_last_step']
    r=client.post('/api/auth/recovery-codes',json={'code':A.totp(secret,last+1)});assert r.status_code==200 and len(r.json()['recovery_codes'])==10
    assert set(r.json()['recovery_codes']).isdisjoint(first['recovery_codes'])
    other=fresh(mfa);challenge=password_login(other,email).json()['challenge']
    assert other.post('/api/auth/mfa/verify',json={'challenge':challenge,'code':first['recovery_codes'][1]}).status_code==400          # old set is dead

def test_options_endpoint_reflects_mail_availability(mfa,monkeypatch):
    previous=set_mail(mfa['m'],False)
    try:
        monkeypatch.delenv('AUTH_DEV_LOG_CODES',raising=False);client=fresh(mfa)
        assert client.get('/api/auth/options').json()=={'email_codes':False,'password_reset':False,'mfa_required':True}
        monkeypatch.setenv('AUTH_DEV_LOG_CODES','true');assert client.get('/api/auth/options').json()['email_codes'] is True
        monkeypatch.delenv('AUTH_DEV_LOG_CODES');set_mail(mfa['m'],True);assert client.get('/api/auth/options').json()['email_codes'] is True
    finally:set_mail(mfa['m'],previous)

def test_real_delivery_uses_direct_send_without_manager_cc_and_dev_log_only_when_enabled(mfa,monkeypatch,caplog):
    previous=set_mail(mfa['m'],False)
    try:
        caplog.set_level(logging.WARNING,logger='tracker.auth');monkeypatch.delenv('AUTH_DEV_LOG_CODES',raising=False)
        REAL_DELIVER('x@example.com','Subject','Body','sign-in code','123456');assert '123456' not in caplog.text and 'not enabled' in caplog.text
        monkeypatch.setenv('AUTH_DEV_LOG_CODES','true');REAL_DELIVER('x@example.com','Subject','Body','sign-in code','654321');assert '654321' in caplog.text
        calls=[];monkeypatch.setattr(A,'send',lambda cfg,to,cc,subject,body:calls.append((to,cc,subject,body)))
        set_mail(mfa['m'],True)
        REAL_DELIVER('x@example.com','Sub\nject','Body');assert calls==[(['x@example.com'],[],'Sub ject','Body')]
        def boom(*a):raise RuntimeError('provider said: secret-token')
        monkeypatch.setattr(A,'send',boom);caplog.clear();REAL_DELIVER('x@example.com','S','B');assert 'RuntimeError' in caplog.text and 'secret-token' not in caplog.text
    finally:set_mail(mfa['m'],previous)

def test_mfa_can_be_switched_off_for_legacy_deployments(mfa,monkeypatch):
    new_user(mfa,'No Mfa');monkeypatch.setattr(mfa['m'],'MFA_REQUIRED',False);client=fresh(mfa)
    r=password_login(client,'no.mfa@bancapp.in');assert r.status_code==200 and r.json()['user']['email']=='no.mfa@bancapp.in' and 'mfa' not in r.json()
    assert client.get('/api/auth/options').json()['mfa_required'] is False

def test_soft_delete_restore_recycle_bin_and_new_ids(env,monkeypatch):
    m=env['main']
    b=create(env)
    issue_id=b['bug_id']
    url='/api/issues/'+issue_id

    unauthorized=env['clients']['process_designer']
    assert unauthorized.post(url+'/delete',json={'revision':b['revision'],'reason':'This reason is long enough'}).status_code==403

    admin=env['clients']['admin']
    assert admin.post(url+'/delete',json={'revision':b['revision'],'reason':'short'}).status_code==422
    assert admin.post(url+'/delete',json={'revision':b['revision']+50,'reason':'This reason is long enough'}).status_code==409
    r=admin.post(url+'/delete',json={'revision':b['revision'],'reason':'Duplicate record; awaiting verified cleanup'});assert r.status_code==200,r.text
    deleted_revision=r.json()['revision']
    with m.db() as c:assert c.execute('SELECT is_deleted FROM issues WHERE id=%s',(issue_id,)).fetchone()['is_deleted'] is True
    assert admin.get(url).status_code==404
    assert all(x['bug_id']!=issue_id for x in admin.get('/api/issues').json()['items'])
    assert all(x['bug_id']!=issue_id for x in admin.get('/api/dashboard').json()['recent'])

    recycle=admin.get('/api/recycle-bin');assert recycle.status_code==200,recycle.text
    item=next(x for x in recycle.json()['items'] if x['id']==issue_id)
    assert item['delete_reason']=='Duplicate record; awaiting verified cleanup'
    assert item['deleted_by'] and item['deleted_at'] and item['revision']==deleted_revision

    assert admin.post(url+'/restore',json={'revision':deleted_revision+1}).status_code==409
    r=admin.post(url+'/restore',json={'revision':deleted_revision});assert r.status_code==200,r.text
    assert r.json()['message']==f'Issue #{issue_id} restored'
    with m.db() as c:assert c.execute('SELECT is_deleted FROM issues WHERE id=%s',(issue_id,)).fetchone()['is_deleted'] is False
    assert admin.get(url).status_code==200
    assert any(x['bug_id']==issue_id for x in admin.get('/api/issues').json()['items'])

    new_issue=create(env)
    assert new_issue['bug_id']!=issue_id

def test_delete_permission_migration_and_role_defaults(env):
    m=env['main']
    with m.db() as c:
        cols={r['column_name'] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='issues'").fetchall()}
        assert {'is_deleted','deleted_at','deleted_by','delete_reason'}<=cols
        assert c.execute("SELECT 1 FROM schema_versions WHERE version=10").fetchone()
        rights=m.setting(c,'role_permissions')
    assert 'delete_issue' in rights['admin']
    assert 'delete_issue' in rights['super_admin']
    for role in ['manager','product_developer','process_developer','process_designer','quality_analyst','client']:
        assert 'delete_issue' not in rights[role]

def test_assignment_notifications_are_per_user_and_once(env):
    developer=env['clients']['product_developer']
    developer.post('/api/assignments/seen')
    b=create(env)
    first=developer.get('/api/assignments/unseen');assert first.status_code==200
    assert first.json()['count']>=1
    assert any(item['issue_id']==b['bug_id'] for item in first.json()['new_assignments'])
    second=developer.get('/api/assignments/unseen');assert second.status_code==200
    assert all(item['issue_id']!=b['bug_id'] for item in second.json()['new_assignments'])
    assert env['clients']['manager'].get('/api/assignments/unseen').json()['count']==0
    assert developer.post('/api/assignments/seen').status_code==200
    assert developer.get('/api/assignments/unseen').json()['count']==0

def test_v10_migration_preserves_existing_issue_data(env):
    m=env['main']
    with m.db() as c:
        c.execute('CREATE SCHEMA migration_v9_check')
        c.execute('SET LOCAL search_path TO migration_v9_check')
        c.execute((m.ROOT/'app/schema.sql').read_text())
        for sql in ['migration_v2.sql','migration_v3.sql','migration_v4.sql','migration_v5.sql','migration_v6.sql']:
            c.execute((m.ROOT/'app'/sql).read_text())
        c.execute("INSERT INTO issues(id,data,revision) VALUES('BUG-TEST',%s,7)",(Jsonb({'bug_id':'BUG-TEST','title':'Preserved issue'}),))
        c.execute((m.ROOT/'app/migration_v9.sql').read_text())
        c.execute((m.ROOT/'app/migration_v10.sql').read_text())
        row=c.execute("SELECT id,data,revision,is_deleted,deleted_at,deleted_by,delete_reason FROM issues WHERE id='BUG-TEST'").fetchone()
        assert row['data']['title']=='Preserved issue'
        assert row['revision']==7
        assert row['is_deleted'] is False and row['deleted_at'] is None and row['deleted_by'] is None and row['delete_reason'] is None
        assert c.execute("SELECT 1 FROM live_issues WHERE id='BUG-TEST'").fetchone()
        assert c.execute("SELECT 1 FROM schema_versions WHERE version=10").fetchone()
        c.execute('SET LOCAL search_path TO public')
        c.execute('DROP SCHEMA migration_v9_check CASCADE')

def test_purge_defaults_and_guards(env,monkeypatch):
    m=env['main']
    monkeypatch.setattr(m,'ALLOW_PERMANENT_PURGE',False)
    b=create(env)
    issue_id=b['bug_id'];url='/api/issues/'+issue_id
    admin=env['clients']['admin']
    super_admin=env['admin']

    r=admin.post(url+'/delete',json={'revision':b['revision'],'reason':'Purge guard test record'});assert r.status_code==200,r.text
    deleted_revision=r.json()['revision']
    recycle=admin.get('/api/recycle-bin').json()
    assert recycle['purge_enabled'] is False
    assert admin.post(url+'/purge',json={'confirm_id':issue_id}).status_code==403
    assert super_admin.post(url+'/purge',json={'confirm_id':'WRONG-ID'}).status_code==403

    monkeypatch.setattr(m,'ALLOW_PERMANENT_PURGE',True)
    assert super_admin.post(url+'/purge',json={'confirm_id':'WRONG-ID'}).status_code==422
    r=super_admin.post(url+'/purge',json={'confirm_id':issue_id});assert r.status_code==200,r.text
    assert super_admin.get(url).status_code==404
    with m.db() as c:
        assert c.execute('SELECT 1 FROM issues WHERE id=%s',(issue_id,)).fetchone() is None
        assert c.execute("SELECT 1 FROM audit WHERE issue_id=%s AND action='Issue permanently purged'",(issue_id,)).fetchone()

def test_v7_migration_is_idempotent_and_registered(env):
    m=env['main'];m.initialize();m.initialize()
    with m.db() as c:
        assert c.execute('SELECT 1 FROM schema_versions WHERE version=7').fetchone()
        assert {r['column_name'] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users'").fetchall()}>={'mfa_secret','mfa_enabled_at','mfa_last_step','password_changed_at'}

def test_operator_cli_recovers_a_locked_out_account(mfa,monkeypatch,capsys):
    from app import manage
    new_user(mfa,'Cli Locked');email='cli.locked@bancapp.in';secret,_=enroll(mfa,fresh(mfa),email)
    for _ in range(3):assert password_login(fresh(mfa),email,'wrong-password-123').status_code==401
    answers=iter(['short']);monkeypatch.setattr(manage.getpass,'getpass',lambda prompt='':next(answers))
    with pytest.raises(SystemExit):manage.main(['reset-password',email])                                     # too short: nothing changes
    assert password_login(fresh(mfa),email).status_code==200
    monkeypatch.setattr(manage.getpass,'getpass',lambda prompt='':NEW_PASSWORD);manage.main(['reset-password',email])
    assert password_login(fresh(mfa),email).status_code==401
    r=password_login(fresh(mfa),email,NEW_PASSWORD);assert r.status_code==200 and r.json()['mfa']=='verify'  # MFA still enforced
    manage.main(['reset-mfa',email]);assert password_login(fresh(mfa),email,NEW_PASSWORD).json()['mfa']=='enroll'
    manage.main(['unlock',email]);manage.main(['list-users']);assert email in capsys.readouterr().out
    with pytest.raises(SystemExit):manage.main(['unlock','nobody@example.com'])
    with mfa['m'].db() as c:assert c.execute("SELECT count(*) AS n FROM audit WHERE action LIKE '%command line'").fetchone()['n']==2
