"""Calls a child could have sent a turn earlier (Claude, 2026-12-09).

python3 -m pigbench.batch <results.jsonl> [arm ...]

A heuristic, reported and never judged. A direct tool call after the first
turn "needed the previous result" when its file, its read offset or a word of
its pattern first appeared in the results of the turn before; otherwise its
arguments were already known and it could have gone out with the turn before.
It reads arguments, not intentions, so "already known" is an upper bound on
what batching could save. Script calls are left out: a script batches inside.
"""
import json,sys,re,collections,os
from pigbench import session
IDENT=re.compile(r'[A-Za-z_][A-Za-z0-9_]{4,}')
def turns(path):
    out=[]; cur=None
    for m in session.messages(path):
        if m.get('role')=='assistant':
            calls=[(b['name'],b.get('arguments') or {}) for b in (m.get('content') or []) if isinstance(b,dict) and b.get('type')=='toolCall']
            cur={'calls':calls,'results':''}; out.append(cur)
        elif m.get('role')=='toolResult' and cur is not None:
            cur['results']+=' '.join(str(b.get('text','')) for b in (m.get('content') or []) if isinstance(b,dict))+'\n'
        elif m.get('role')=='user' and not out:
            out.append({'calls':[],'results':' '.join(str(b.get('text','')) for b in (m.get('content') or []) if isinstance(b,dict)) if isinstance(m.get('content'),list) else str(m.get('content'))})
    return out
def dependent(name,args,prev_results,older):
    """True when the call needed something first shown by the previous turn's results."""
    path=str(args.get('path') or '')
    if path and os.path.basename(path) and os.path.basename(path) not in older and os.path.basename(path) in prev_results: return True
    if name=='read' and args.get('offset'):
        off=int(args['offset']); base=os.path.basename(path)
        for m in re.finditer(re.escape(base)+r':(\d+)',prev_results):
            if abs(int(m.group(1))-off)<=40: return True
        if re.search(r'offset=%d\b'%off,prev_results): return True   # "Use offset=N to continue"
    if name in('grep','find'):
        ids=set(IDENT.findall(str(args.get('pattern') or '')))
        new=[i for i in ids if i not in older and i in prev_results]
        if new: return True
    return False
def analyse(f,arm,task):
    tot=collections.Counter(); chains=[]; n=0
    for r in (json.loads(l) for l in open(f)):
        if r['arm']!=arm or r['task']!=task or r.get('void') or not os.path.isfile(r.get('sessionFile') or ''): continue
        n+=1; T=turns(r['sessionFile']); older=T[0]['results'] if T else ''; prev_tools=None; run=0
        for i,t in enumerate(T[1:],1):
            names=[c[0] for c in t['calls'] if c[0]!='codemode']
            if not t['calls']: continue
            tot['tool turns']+=1
            if i>=2 and T[i-1]['calls']:
                for name,args in t['calls']:
                    if name=='codemode': continue
                    tot['calls after turn 1']+=1
                    if dependent(name,args,T[i-1]['results'],older): tot['needed the previous result']+=1
                    else: tot['arguments already known']+=1; tot['known:'+name]+=1
                if all(not dependent(nm,a,T[i-1]['results'],older) for nm,a in t['calls'] if nm!='codemode') and names: tot['whole turn could have merged into the one before']+=1
            same=prev_tools is not None and set(names)&prev_tools
            run=run+1 if same else 1
            if not same and run: pass
            chains.append(run); prev_tools=set(names)
            older+=T[i-1]['results'] if i>=1 else ''
    return n,tot
def main(argv):
    path=argv[0]; rows=[json.loads(l) for l in open(path)]
    arms=argv[1:] or sorted({r['arm'] for r in rows}); tasks=sorted({r['task'] for r in rows})
    print('%-4s %-10s %4s %6s %6s %6s %9s'%('task','arm','runs','turns','later','known','mergeable'))
    for task in tasks:
        for arm in arms:
            n,t=analyse(path,arm,task)
            if n: print('%-4s %-10s %4d %6d %6d %6d %9d'%(task,arm,n,t['tool turns'],t['calls after turn 1'],t['arguments already known'],t['whole turn could have merged into the one before']))
    return 0

if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
