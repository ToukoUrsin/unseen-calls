"""Numbers for the session study: stock aider on Claude Haiku 4.5 (a model aider knows), twelve chats of eight tasks.
python3 analysis/sessions.py runs/sessions-haiku > web/static/data/sessions_haiku.json"""
import json,collections,re,sys,os
D=sys.argv[1]
OVH=91  # fixed preamble our upstream gateway adds to every call (measured: a 2-token message is billed as ~101 input tokens)
PIN=1.0; POUT=5.0  # Claude Haiku 4.5 list price, $ per 1M tokens
recs=[json.loads(l) for l in open(os.path.join(D,'relay.jsonl')) if l.strip()]
ends={r['END']['task'] if False else r['END'].get('harness')+'/'+str(r['END'].get('conv')): r['END'] for r in recs if 'END' in r}
calls=[r for r in recs if 'END' not in r and r.get('status')==200]
out={}
def agg(cs):
    d=collections.defaultdict(lambda: dict(n=0,in_tok=0,out_tok=0))
    for c in cs:
        k=c['kind']; d[k]['n']+=1; d[k]['in_tok']+=c['in_tok']-OVH; d[k]['out_tok']+=c['out_tok']
    tin=sum(v['in_tok'] for v in d.values()); tout=sum(v['out_tok'] for v in d.values())
    hid_in=sum(v['in_tok'] for k,v in d.items() if k!='agent_step'); hid_out=sum(v['out_tok'] for k,v in d.items() if k!='agent_step')
    cost=(tin*PIN+tout*POUT)/1e6; hcost=(hid_in*PIN+hid_out*POUT)/1e6
    return dict(by_kind=dict(d), calls=len(cs), in_tok=tin, out_tok=tout, hidden_in=hid_in, hidden_share_in=round(hid_in/tin,4), summary_share_in=round(d['summary']['in_tok']/tin,4), cost_usd=round(cost,4), hidden_cost_usd=round(hcost,4), hidden_cost_share=round(hcost/cost,4))
for s in sorted(set(c['t'] for c in calls)):
    cs=[c for c in calls if c['t']==s]; a=agg(cs)
    log=open(os.path.join(D,f'{s}.out')).read()
    k=lambda x: float(x[:-1])*1000 if x.endswith('k') else float(x)
    said=re.findall(r'Tokens: ([0-9.]+k?) sent, ([0-9.]+k?) received', log)
    a['aider_said_sent']=sum(k(x) for x,_ in said); a['aider_said_lines']=len(said)
    costs=re.findall(r'Cost: \$[0-9.]+ message, \$([0-9.]+) session', log); a['aider_said_session_cost']=float(costs[-1]) if costs else None
    a['summarizer_failed_at_exit']='summarizer unexpectedly failed for all models' in log
    a['summary_errors_lines']=len(re.findall('Summarization failed', log))
    a['non200']=sum(1 for r in recs if 'END' not in r and r['t']==s and r.get('status')!=200)
    a['retries_429']=sum(r['up']['r429'] for r in recs if 'END' not in r and r['t']==s)
    out[s]=a
out['all']=agg(calls)
SS=sorted([s for s in out if s!='all'], key=lambda s:int(s[1:]))
out['all']['aider_said_sent']=sum(out[s]['aider_said_sent'] for s in SS)
out['all']['aider_said_session_cost']=round(sum(out[s]['aider_said_session_cost'] or 0 for s in SS),4)
res=[json.loads(l) for l in open(os.path.join(D,'results.jsonl')) if l.strip()]
out['results']=[{k:r.get(k) for k in ('task','tasks','tasks_passed','tests_passed','tests_failed','harness_wall_s','test_files_modified','git_commits','trace_id','conv')} for r in res]

A=out['all']; bk=A['by_kind']
A['said_cost_gap_usd']=round(A['cost_usd']-A['aider_said_session_cost'],4)
A['visible_cost_usd']=round(A['cost_usd']-A['hidden_cost_usd'],4)
A['undercount_visible_usd']=round(A['visible_cost_usd']-A['aider_said_session_cost'],4)
A['hidden_calls']=bk['summary']['n']+bk['commit_message']['n']
A['commit_share_in']=round(bk['commit_message']['in_tok']/A['in_tok'],4)
A['sessions']=len(SS); A['tasks']=sum(r['tasks'] for r in out['results']); A['tasks_passed']=sum(r['tasks_passed'] for r in out['results'])
A['sessions_with_issue_3700_error']=sum(1 for s in SS if out[s]['summarizer_failed_at_exit'])
hs=sorted(out[s]['hidden_share_in'] for s in SS); A['hidden_share_min']=hs[0]; A['hidden_share_max']=hs[-1]; A['hidden_share_median']=hs[len(hs)//2] if len(hs)%2 else round((hs[len(hs)//2-1]+hs[len(hs)//2])/2,4)
gap=[(out[s]['cost_usd']-(out[s]['aider_said_session_cost'] or 0))/out[s]['cost_usd'] for s in SS]; A['said_under_share_min']=round(min(gap),4); A['said_under_share_max']=round(max(gap),4)
A['sessions_list']=SS
lat=collections.defaultdict(list)
for c in calls: lat[c['kind']].append(c['s'])
A['latency_by_kind']={k:dict(n=len(v), median_s=round(sorted(v)[len(v)//2] if len(v)%2 else (sorted(v)[len(v)//2-1]+sorted(v)[len(v)//2])/2,2), p95_s=round(sorted(v)[max(0,int(0.95*len(v))-1)],2), total_s=round(sum(v),1)) for k,v in lat.items()}
A['first_call_s1']=dict(aider_printed='8.0k', span_in_tok=calls[0]['in_tok'], span_in_tok_minus_preamble=calls[0]['in_tok']-OVH) if calls[0]['t']=='s1' else None
A['preamble_tokens_subtracted_per_call']=OVH; A['price_in_per_m']=PIN; A['price_out_per_m']=POUT
print(json.dumps(out,indent=1))
