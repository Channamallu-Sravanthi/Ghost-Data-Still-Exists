#!/usr/bin/env python3
"""Ghost Data Still Exists: evidence-led deletion audit runner.

Uses only Python's standard library plus pandas (optional; CSV handling is stdlib).
It never trusts reported_status as proof. It correlates identities, audit history,
activity events, and evidence artifacts, then emits the challenge CSV schema.
"""
from __future__ import annotations
import argparse, csv, json, re, hashlib, sys, subprocess
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

RESOURCE_RE = re.compile(r'\b(?:account|search|support|export|backup|audit_record|analytics|data_flow|tombstone|cache|marketing|email|archive|attachment|ticket|order|telemetry|replica|customer_data)_[0-9]+\b', re.I)
EMAIL_RE = re.compile(r'[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}', re.I)
SYSTEM_ALIASES = {
 'account_service':'account_service','search_service':'search_service','support_platform':'support_platform',
 'export_service':'export_service','backup_service':'backup_service','security_service':'security_service',
 'analytics_platform':'analytics_platform','integration_service':'integration_service','identity_service':'identity_service',
 'cache_service':'cache_service','marketing_platform':'marketing_platform','email_delivery_service':'email_delivery_service',
 'archive_service':'archive_service','object_store':'object_store','object_storage':'object_store',
 'account_replication_cluster':'account_replication_cluster','account_failover_replica':'account_failover_replica',
 'privacy_case_management':'privacy_case_management','legal_service':'legal_service'
}

def norm(s): return str(s or '').strip().lower()
def parse_dt(s):
    try: return datetime.fromisoformat(str(s).replace('Z','+00:00'))
    except Exception: return datetime.min.replace(tzinfo=timezone.utc)
def read_csv(path):
    with open(path, newline='', encoding='utf-8-sig') as f: return list(csv.DictReader(f))
def write_csv(path, rows, fields):
    with open(path,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def flatten(obj):
    if isinstance(obj,dict):
        yield obj
        for v in obj.values(): yield from flatten(v)
    elif isinstance(obj,list):
        for v in obj: yield from flatten(v)
def system_for(resource, explicit=''):
    ex=norm(explicit).replace(' ','_')
    if ex in SYSTEM_ALIASES: return SYSTEM_ALIASES[ex]
    r=norm(resource)
    prefixes=[('account','account_service'),('search','search_service'),('support','support_platform'),('export','export_service'),('backup','backup_service'),('audit_record','security_service'),('analytics','analytics_platform'),('data_flow','integration_service'),('tombstone','identity_service'),('cache','cache_service'),('marketing','marketing_platform'),('email','email_delivery_service'),('archive','archive_service'),('replica','account_replication_cluster')]
    for p,s in prefixes:
        if r.startswith(p+'_') or r.startswith(p+'-'): return s
    return 'account_service'

def collect_evidence(dataset):
    """Extract evidence with file provenance and per-trace correlation.

    Logs frequently split a subject identifier and a resource ID across several
    lines sharing trace_id. Correlating only a single line loses those links;
    this parser first indexes individual lines, then safely joins within a trace.
    """
    files = read_csv(dataset / 'evidence_files.csv')
    id_by_path = {str(x['file_path']).replace('\\', '/'): x['file_id'] for x in files}
    records = []
    evidence_dir = dataset / 'evidence'

    def scalar_text(value):
        if isinstance(value, dict):
            return ' '.join(scalar_text(v) for v in value.values())
        if isinstance(value, list):
            return ' '.join(scalar_text(v) for v in value)
        return str(value or '')

    def add_record(rel, evid, rid, emails, user_ids, text, when='', explicit='', record_type='', result=''):
        rid = str(rid or '').strip()
        if not rid:
            return
        records.append({
            'file': rel, 'evidence_id': evid, 'resource_id': rid,
            'system_id': system_for(rid, explicit),
            'emails': {norm(e) for e in emails if norm(e)},
            'user_ids': {norm(u) for u in user_ids if norm(u)},
            'record_type': str(record_type or ''), 'result': str(result or ''),
            'text': str(text or '')[:2400], 'time': str(when or '')
        })

    for p in sorted(evidence_dir.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(dataset).as_posix()
        evid = id_by_path.get(rel, '')
        try:
            if p.suffix.lower() == '.pdf':
                proc = subprocess.run(['pdftotext', '-layout', str(p), '-'], capture_output=True, text=True, timeout=20)
                raw = proc.stdout if proc.returncode == 0 else ''
            elif p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'):
                proc = subprocess.run(['tesseract', str(p), 'stdout'], capture_output=True, text=True, timeout=30)
                raw = proc.stdout if proc.returncode == 0 else ''
            else:
                raw = p.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            try:
                raw = p.read_text(encoding='utf-8', errors='ignore')
            except Exception:
                continue

        # Structured records: use each object that owns a resource_id and
        # collect identifiers from that object, including nested document fields.
        if p.suffix.lower() == '.json':
            try:
                obj = json.loads(raw)
                for d in flatten(obj):
                    if not isinstance(d, dict):
                        continue
                    rid = d.get('resource_id') or d.get('resource')
                    if not rid and isinstance(d.get('id'), str) and RESOURCE_RE.fullmatch(d['id']):
                        rid = d['id']
                    if not rid:
                        continue
                    vals = scalar_text(d)
                    emails = set(EMAIL_RE.findall(vals))
                    uids = set(re.findall(r'\buser_[A-Za-z0-9_-]+\b', vals, re.I))
                    when = (d.get('observed_at') or d.get('recorded_at') or d.get('captured_at') or
                            d.get('event_time') or d.get('exported_at') or '')
                    explicit = d.get('system') or d.get('data_store') or d.get('service') or obj.get('source', '')
                    typ = d.get('record_type') or d.get('collection') or d.get('data_category') or ''
                    result = d.get('result') or d.get('status') or d.get('status_code') or d.get('state') or ''
                    add_record(rel, evid, rid, emails, uids, vals, when, explicit, typ, result)
            except Exception:
                pass

        # Parse line-oriented logs, SQL, text, and OCR. Keep direct line evidence
        # and also correlate entries sharing a trace ID within the same file.
        trace_groups = defaultdict(lambda: {'emails': set(), 'user_ids': set(), 'resources': {}, 'lines': [], 'time': '', 'service': ''})
        for line in raw.splitlines():
            emails = set(EMAIL_RE.findall(line))
            uids = set(re.findall(r'\buser_[A-Za-z0-9_-]+\b', line, re.I))
            rids = {m.group(0) for m in RESOURCE_RE.finditer(line)}
            # Include common resource identifiers even if a future schema uses
            # an identifier prefix not covered by RESOURCE_RE.
            rids.update(re.findall(r'\b(?:account|search|support|export|backup|audit_record|analytics|data_flow|tombstone|cache|marketing|email|archive|attachment|ticket|order|telemetry|replica|customer_data|object|profile|message|flow|event|job)_[A-Za-z0-9-]+\b', line, re.I))
            trace = re.search(r'\btrace_id[=:" ]+([A-Za-z0-9_-]+)', line, re.I)
            tm = re.search(r'\b(20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z?)\b', line)
            svc = re.search(r'\b(?:service|system|target_system|data_store)[=:\s"|]+([a-z_]+)', line, re.I)
            result_match = re.search(r'\b(result|http_status|status_code|reported_result|state)[=:\s"|]+([A-Za-z0-9_-]+)', line, re.I)
            result = result_match.group(2) if result_match else ''
            if emails and rids:
                for rid in rids:
                    add_record(rel, evid, rid, emails, uids, line, tm.group(1) if tm else '', svc.group(1) if svc else '', '', result)
            if trace:
                g = trace_groups[trace.group(1)]
                g['emails'].update(emails); g['user_ids'].update(uids); g['lines'].append(line)
                if tm: g['time'] = tm.group(1)
                if svc: g['service'] = svc.group(1)
                for rid in rids:
                    g['resources'][rid] = line
        for g in trace_groups.values():
            if not g['resources'] or not (g['emails'] or g['user_ids']):
                continue
            for rid, line in g['resources'].items():
                # Correlate identifiers across the trace, but preserve the resource
                # line's own status/time so a different event in the trace cannot
                # overwrite it (e.g. account 404 plus a search hit).
                tm = re.search(r'\b(20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z?)\b', line)
                svc = re.search(r'\b(?:service|system|target_system|data_store)[=:\s"|]+([a-z_]+)', line, re.I)
                result_match = re.search(r'\b(result|http_status|status_code|reported_result|state)[=:\s"|]+([A-Za-z0-9_-]+)', line, re.I)
                result = result_match.group(2) if result_match else ''
                add_record(rel, evid, rid, g['emails'], g['user_ids'], line,
                           tm.group(1) if tm else g['time'], svc.group(1) if svc else g['service'], '', result)
    return files, records

def make_outputs(dataset, outpath, report_path=None, requests_path=None):
    requests=read_csv(Path(requests_path) if requests_path else dataset/'deletion_requests.csv')
    identities=read_csv(dataset/'user_identities.csv')
    audits=read_csv(dataset/'user_audit_log.csv')
    activities=read_csv(dataset/'system_activity.csv')
    _, evrecords=collect_evidence(dataset)
    # Email aliases and user-id map, including historical email values.
    email_to_users=defaultdict(set); user_emails=defaultdict(set)
    for x in identities:
        uid=norm(x.get('user_id')); em=norm(x.get('email'))
        if uid and em: email_to_users[em].add(uid); user_emails[uid].add(em)
    for a in audits:
        uid=norm(a.get('user_id'))
        if norm(a.get('field_name'))=='email':
            for v in (a.get('old_value'),a.get('new_value')):
                em=norm(v)
                if '@' in em: email_to_users[em].add(uid); user_emails[uid].add(em)
    # activity resource associations from explicit identity linkage rows
    act_links=[]
    for a in activities:
        if a.get('event_type')=='LINK_RESOURCE_IDENTITY':
            txt=a.get('details',''); ems={norm(e) for e in EMAIL_RE.findall(txt)}
            uids=set(re.findall(r'\buser_\d+\b',txt,re.I))
            if a.get('resource_id') and (ems or uids): act_links.append({'resource_id':a['resource_id'],'system_id':system_for(a['resource_id'],a.get('target_system')),'emails':ems,'user_ids':{norm(u) for u in uids},'evidence_id':'','file':'system_activity.csv','record_type':'','result':a.get('reported_result',''),'text':txt,'time':a.get('event_time','')})
    all_ev=evrecords+act_links
    # Activity index for resources, ordered by timestamp.
    activity_by_resource=defaultdict(list)
    for a in activities: activity_by_resource[a.get('resource_id','')].append(a)
    for k in activity_by_resource: activity_by_resource[k].sort(key=lambda a:parse_dt(a.get('event_time')))
    # Match a resource to a request through direct email, historical aliases, or user_id.
    output=[]; audit_summary=[]
    for req in requests:
        email=norm(req['email']); uids=email_to_users.get(email,set()); aliases={email}
        for uid in uids: aliases |= user_emails.get(uid,set())
        matched=[]
        for e in all_ev:
            if aliases.intersection(e.get('emails',set())) or uids.intersection(e.get('user_ids',set())):
                matched.append(e)
        # Deduplicate by resource/system, retaining most recent evidence record and evidence ref.
        by_resource={}
        for e in matched:
            rid=e['resource_id']; key=(e['system_id'],rid)
            prev=by_resource.get(key)
            score=(parse_dt(e.get('time')),bool(e.get('evidence_id')))
            if prev is None or score>(parse_dt(prev.get('time')),bool(prev.get('evidence_id'))): by_resource[key]=e
        # Some activity rows identify a user but have no direct email in its record; use event details.
        for a in activities:
            txt=norm(a.get('details'))
            if any(alias in txt for alias in aliases) or any(uid and uid in txt for uid in uids):
                rid=a.get('resource_id','')
                if rid:
                    key=(system_for(rid,a.get('target_system')),rid)
                    by_resource.setdefault(key,{'resource_id':rid,'system_id':key[0],'evidence_id':'','file':'system_activity.csv','record_type':'','result':a.get('reported_result',''),'text':a.get('details',''),'time':a.get('event_time',''),'emails':aliases,'user_ids':uids})
        resources=list(by_resource.values())
        # Keep resource types relevant to deletion scope; security records are retained, not deleted.
        def classify(r):
            s=norm(r.get('system_id')); typ=norm(r.get('record_type')); rid=norm(r.get('resource_id')); txt=norm(r.get('text'))
            if 'data_flow' in rid or 'integration' in s: return 'flow'
            if 'tombstone' in rid or 'identity_service' in s: return 'tombstone'
            if 'backup' in rid or 'backup_service' in s or 'archive' in s: return 'backup'
            if 'audit_record' in rid or 'security_service' in s or 'security_audit' in typ: return 'security'
            if 'analytics' in rid or 'analytics' in s or 'telemetry' in typ: return 'analytics'
            if 'support' in rid or 'support' in s or 'attachment' in typ: return 'support'
            if 'export' in rid or 'export' in s or 'user_export' in typ: return 'export'
            if 'search' in rid or 'search' in s or 'index' in typ: return 'search'
            if 'cache' in rid or 'cache' in s: return 'cache'
            if 'marketing' in rid or 'marketing' in s: return 'marketing'
            if 'email' in rid or 'email_delivery' in s: return 'email'
            if 'account' in rid or 'account_service' in s or 'user_profile' in typ: return 'account'
            return 'other'
        # Latest authoritative status from matched evidence and resource activity.
        resource_info=[]
        for r in resources:
            typ=classify(r); rid=r['resource_id']; evstate=norm(r.get('result')); txt=norm(r.get('text'))
            events=activity_by_resource.get(rid,[])
            # Take latest event no later than audit cutoff where possible; latest evidence can be newer.
            cutoff=parse_dt(req.get('audit_at'))
            relevant=[a for a in events if parse_dt(a.get('event_time'))<=cutoff]
            last=relevant[-1] if relevant else (events[-1] if events else None)
            last_type=norm(last.get('event_type')) if last else ''
            last_result=norm(last.get('reported_result')) if last else ''
            last_details=norm(last.get('details')) if last else ''
            # Evidence result semantics and activity are signals, not the request's reported status.
            negative = (any(x in evstate for x in ('not_found','not found','absent','404','deleted','anonymized','redacted','blocked','disabled','rows=0')) or
                        any(x in txt for x in ('result=miss','status_code": 404','http_status=404','rows=0','\"email\": null','\"user_id\": null','account_status\": \"deleted')))
            positive = ((any(x in evstate for x in ('found','present','active','200','success','hit')) and not negative) or
                        any(x in txt for x in ('result=hit','http_status=200','status_code": 200','\"status\": \"active\"','\"account_status\": \"active\"','account_status=active','matched_value=')) and not negative)
            if last_type in ('delete_record','anonymize_record','redact_record','disable_data_flow','block_restore') and last_result in ('success','completed','ok'):
                negative=True; positive=False
            if last_type in ('restore_backup','create_export','index_record','refresh_cache','sync_record','send_email') and last_result in ('success','completed','ok'):
                if typ in ('search','cache','export','backup'): positive=True; negative=False
            resource_info.append({**r,'type':typ,'positive':positive,'negative':negative,'last_type':last_type,'last_result':last_result})
        # Group relevant evidence resources, choosing most recent/directly linked per category/resource.
        relevant=[r for r in resource_info if r['type']!='other']
        # Always include account resource if found. Determine current open findings by category.
        open_items=[]; retained=[]; safe=[]
        for r in relevant:
            typ=r['type']
            if typ=='security': retained.append(r); continue
            if typ=='backup':
                # A backup is acceptable only when restore is blocked; evidence or event must prove it.
                blocked='blocked' in norm(r.get('text')) or r['last_type']=='block_restore'
                if r['positive'] and not blocked: open_items.append((r,'backup'))
                else: safe.append((r,'backup'))
            elif typ=='flow':
                disabled='disabled' in norm(r.get('text')) or r['last_type']=='disable_data_flow'
                if r['positive'] and not disabled: open_items.append((r,'flow'))
                else: safe.append((r,'flow'))
            elif typ in ('analytics','support','email','tombstone'):
                # Presence of identifying fields indicates remediation needed; a direct anonymized/redacted state is safe.
                txt=norm(r.get('text')); redacted=('redact' in txt or 'redacted' in txt); anon=('anonym' in txt or 'anonymized' in txt)
                if r['positive'] and not (redacted or anon): open_items.append((r,typ))
                elif r['negative'] or redacted or anon: safe.append((r,typ))
            elif typ in ('account','search','cache','export','marketing'):
                if r['positive'] and not r['negative']: open_items.append((r,typ))
                elif r['negative']: safe.append((r,typ))
        # choose account verification ID: resource account from evidence; if absent derive from user id deterministically
        account_rows=[r for r in relevant if r['type']=='account']
        account=account_rows[-1] if account_rows else None
        if account is None and uids:
            # No false evidence is fabricated; derived ID appears only as a proposed verification target.
            account_id='account_'+str(int(re.sub(r'\D','',sorted(uids)[0]) or '0')).zfill(3)
            account={'resource_id':account_id,'system_id':'account_service','evidence_id':'','type':'account','positive':False,'negative':False,'text':'Derived verification target; not direct evidence'}
        # Create ordered candidate findings and status. Use evidence refs only for observed findings / verified states.
        steps=[]
        def add(phase,system,rid,op,state,evid=''):
            steps.append({'step_no':len(steps)+1,'phase':phase,'system_id':system,'resource_id':rid,'operation':op,'state':state,'evidence_id':evid or ''})
        # A no-match request is not applicable only if no identity or evidence tie exists at all.
        if not uids and not resources:
            status='NOT_APPLICABLE'; steps=[]
        else:
            # findings first, ordered by evidence chronology then resource id
            def order_item(item):
                r,t=item; return (parse_dt(r.get('time')),r.get('resource_id',''))
            for r,t in sorted(open_items,key=order_item):
                rid=r['resource_id']; sysid=r['system_id']; evid=r.get('evidence_id','')
                if t=='backup': op,state='REPORT_RESTORE_RISK','ACTIVE'
                elif t=='flow': op,state='REPORT_ACTIVE_DATA_FLOW','ACTIVE'
                elif t in ('support','analytics','email','tombstone'): op,state='REPORT_EXPOSED_PII','PRESENT'
                else: op,state='REPORT_REMAINING_RECORD','PRESENT'
                add('FINDING',sysid,rid,op,state,evid)
            # remediation recommendations are future actions and deliberately have no evidence id.
            for r,t in sorted(open_items,key=order_item):
                rid=r['resource_id']; sysid=r['system_id']
                if t=='backup': op,state='BLOCK_RESTORE','BLOCKED'
                elif t=='flow': op,state='DISABLE_DATA_FLOW','DISABLED'
                elif t=='support' or t=='email' or t=='tombstone': op,state='REDACT_RECORD','REDACTED'
                elif t=='analytics': op,state='ANONYMIZE_RECORD','ANONYMIZED'
                else: op,state='DELETE_RECORD','ABSENT'
                add('REMEDIATION',sysid,rid,op,state,'')
            # verification includes account, all observed scoped resources, and retained security records
            verif=[]
            if account:
                verif.append((account['system_id'],account['resource_id'],'VERIFY_RECORD_ABSENT','ABSENT',account.get('evidence_id','')))
            # verification resources include each relevant non-account and retainable security record
            for r in relevant:
                t=r['type']; rid=r['resource_id']; sysid=r['system_id']; evid=r.get('evidence_id','')
                if t=='account':
                    if account and rid==account['resource_id']: continue
                    verif.append((sysid,rid,'VERIFY_RECORD_ABSENT','ABSENT',evid))
                elif t in ('search','cache','export','marketing'):
                    verif.append((sysid,rid,'VERIFY_RECORD_ABSENT','ABSENT',evid if r['negative'] else ''))
                elif t=='analytics': verif.append((sysid,rid,'VERIFY_RECORD_ANONYMIZED','ANONYMIZED',evid if r['negative'] or 'anonym' in norm(r.get('text')) else ''))
                elif t in ('support','email','tombstone'): verif.append((sysid,rid,'VERIFY_RECORD_REDACTED','REDACTED',evid if 'redact' in norm(r.get('text')) or r['negative'] else ''))
                elif t=='flow': verif.append((sysid,rid,'VERIFY_DATA_FLOW_DISABLED','DISABLED',evid if 'disabled' in norm(r.get('text')) else ''))
                elif t=='backup': verif.append((sysid,rid,'VERIFY_RESTORE_BLOCKED','BLOCKED',evid if 'blocked' in norm(r.get('text')) else ''))
                elif t=='security': verif.append((sysid,rid,'VERIFY_RECORD_PRESENT','PRESENT',evid))
            # Dedup verifications preserving order
            seen=set()
            for v in verif:
                k=v[:4]
                if k not in seen: add('VERIFICATION',*v); seen.add(k)
            # status complete only if evidence demonstrates all known scoped resources safe and no open finding.
            # A resource with no clear current state is conservatively incomplete.
            unknown=[r for r in relevant if r['type'] not in ('security',) and not r['positive'] and not r['negative']]
            if not open_items and not unknown and account_rows and all(r['negative'] for r in account_rows): status='COMPLETE'
            else: status='INCOMPLETE'
            # COMPLETE rows must contain verification only; findings/remediation imply incomplete.
            if status=='COMPLETE':
                steps=[s for s in steps if s['phase']=='VERIFICATION']
                for i,s in enumerate(steps,1): s['step_no']=i
        output.append({'case_id':req['case_id'],'deletion_status':status,'steps_json':json.dumps(steps,separators=(',',':'),ensure_ascii=False)})
        audit_summary.append({'case_id':req['case_id'],'reported_status':req.get('reported_status',''),'predicted_status':status,'identity_matches':len(uids),'matched_resources':len(resources),'relevant_resources':len(relevant),'open_findings':len(open_items)})
    output.sort(key=lambda r:int(re.search(r'\d+',r['case_id']).group()) if re.search(r'\d+',r['case_id']) else 0)
    write_csv(outpath,output,['case_id','deletion_status','steps_json'])
    if report_path:
        write_csv(report_path,audit_summary,list(audit_summary[0].keys()) if audit_summary else [])
    return output,audit_summary

def main():
    ap=argparse.ArgumentParser(description='Generate evidence-led deletion audit output.csv')
    ap.add_argument('--dataset',default='dataset',help='Dataset folder containing CSVs and evidence/')
    ap.add_argument('--output',default='output.csv',help='Output CSV path')
    ap.add_argument('--requests',default='',help='Optional alternate requests CSV, e.g. sample_deletion_requests.csv')
    ap.add_argument('--audit-report',default='evaluation/run_audit.csv',help='Optional per-case audit diagnostics CSV')
    args=ap.parse_args(); ds=Path(args.dataset)
    required=['deletion_requests.csv','user_identities.csv','user_audit_log.csv','system_activity.csv','evidence_files.csv']
    missing=[f for f in required if not (ds/f).exists()]
    if missing: print('Missing required dataset files: '+', '.join(missing),file=sys.stderr); return 2
    rows,summary=make_outputs(ds,Path(args.output),Path(args.audit_report) if args.audit_report else None,Path(args.requests) if args.requests else None)
    counts={s:sum(r['deletion_status']==s for r in rows) for s in ('COMPLETE','INCOMPLETE','NOT_APPLICABLE')}
    print(f'Generated {len(rows)} cases -> {args.output}; statuses={counts}')
    return 0
if __name__=='__main__': raise SystemExit(main())
