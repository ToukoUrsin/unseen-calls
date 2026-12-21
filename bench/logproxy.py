
"""Logging proxy: forwards Anthropic Messages calls unchanged and writes the usage Anthropic returned for each one, one JSON line per call.
    UPSTREAM=https://.../v1/messages UPSTREAM_KEY=... python bench/logproxy.py PORT OUT.jsonl
aider's ANTHROPIC_API_BASE is http://127.0.0.1:PORT/<lane>/<chat>. Used for runs/haiku-caching/usage.jsonl (analysis/caching.py)."""
import os,json,time,sys,re
import httpx
from starlette.applications import Starlette
from starlette.responses import StreamingResponse, Response
from starlette.routing import Route
UP=os.environ['UPSTREAM']; KEY=os.environ['UPSTREAM_KEY']; LOG=open(sys.argv[2],'a')
cl=httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20))
async def msg(req):
    lane,chat=req.path_params['lane'],req.path_params['chat']; b=await req.body(); t0=time.time(); d=json.loads(b)
    H={'x-api-key':KEY,'content-type':'application/json','accept-encoding':'identity','anthropic-version':req.headers.get('anthropic-version','2023-06-01')}
    if req.headers.get('anthropic-beta'): H['anthropic-beta']=req.headers['anthropic-beta']
    sysm=json.dumps(d.get('system') or '')[:4000]+json.dumps(d['messages'][:2])[:4000]
    kind='summary' if re.search(r'summari[sz]e this partial conversation|Briefly.. summarize',sysm,re.I) else ('commit' if 'commit message' in sysm.lower() else 'answer')
    r=await cl.send(cl.build_request('POST',UP,content=b,headers=H),stream=True)
    async def gen():
        buf=b''
        async for c in r.aiter_raw(): buf+=c; yield c
        u={}
        try:
            if d.get('stream'):
                for ln in buf.decode(errors='replace').split('\n'):
                    if ln.startswith('data:'):
                        try: e=json.loads(ln[5:])
                        except Exception: continue
                        x=e.get('usage') or (e.get('message') or {}).get('usage')
                        if x: u.update({k:v for k,v in x.items() if v is not None})
            else: u=json.loads(buf)['usage']
        except Exception as ex: u={'err':str(ex)[:100],'body':buf[:300].decode(errors='replace')}
        LOG.write(json.dumps({'t0':t0,'t1':time.time(),'lane':lane,'chat':chat,'kind':kind,'status':r.status_code,'model':d.get('model'),'marks':b.count(b'cache_control'),'chars':len(b),'org':r.headers.get('anthropic-organization-id'),'usage':u})+'\n'); LOG.flush()
    h={k:v for k,v in r.headers.items() if k.lower() in ('content-type','content-encoding','request-id','retry-after')}
    return StreamingResponse(gen(),status_code=r.status_code,headers=h)
app=Starlette(routes=[Route('/{lane}/{chat}/v1/messages',msg,methods=['POST'])])
if __name__=='__main__':
    import uvicorn; uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[1]),log_level='warning')
