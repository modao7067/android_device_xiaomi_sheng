"""Check every float in the Android output, including scheduled dry fallback."""
import math, array, ctypes, json, struct, sys
from pathlib import Path

f32 = ctypes.c_float
fma = ctypes.CDLL('libm.so.6').fmaf
fma.argtypes = [f32,f32,f32]
fma.restype = f32
out = Path(sys.argv[1])
results = {}
# A direct replay has no socket capture. Supply the independently verified
# stock transcript for the same input to audit late/dry/wet transitions.
reference = Path(sys.argv[3]) if len(sys.argv) > 3 else None
for mode in ([sys.argv[2]] if len(sys.argv) > 2 else ('period1920','period960','period240','silence','fixed','cold','ragged','alias','fault','overflow')):
    case=out/mode if reference else out/json.loads((out/'results.json').read_text())[mode].get('directory',mode)
    pcm=(case/'input.f32').read_bytes()
    padded=pcm+bytes((-len(pcm))%1920)
    table={}
    transcript = case
    if reference:
        index = reference/'results.json'
        directory = json.loads(index.read_text()).get(mode, {}).get('directory', mode) if index.is_file() else mode
        transcript = reference/directory
    if reference: assert pcm == (transcript/'input.f32').read_bytes()
    for tx in transcript.glob('tx-*.pcm'):
        sent=tx.read_bytes()[1920:]
        if not sent: continue
        start=padded.index(sent)//1920
        rx=(transcript/tx.name.replace('tx-','rx-')).read_bytes()[1920:]
        table.update({start+i//1920:rx[i:i+1920] for i in range(0,len(sent),1920)})
    delay={'period1920':12,'period960':8}.get(mode,4)
    dry=pcm+bytes(delay*1920)
    actual=(case/'output.f32').read_bytes(); assert len(actual)==len(dry)
    states={False:(0,0,0,0)}  # prior wet; count fully wet, dry and transition blocks
    checkpoints={0:0}
    for off in range(0,len(dry),1920):
        seq=off//1920-delay
        current=array.array('f',dry[off:off+1920]); length=len(current)
        observed=actual[off:off+1920]; possible={}
        for prev,counts in states.items():
            for wet in (True,False):
                if wet and seq not in table: continue
                delayed=(table[seq] if wet else padded[seq*1920:(seq+1)*1920]) if seq>=0 else bytes(1920)
                other=array.array('f',delayed)[:length]
                if wet==prev: result=other if wet else current
                else:
                    result=array.array('f')
                    for i,(c,s) in enumerate(zip(current,other)):
                        mix=f32((i//2+1)/240).value
                        if not wet: mix=f32(1-mix).value
                        result.append(fma(f32(s-c).value,mix,c))
                if mode=='alias': result=array.array('f',[c+s for c,s in zip(current,result)])
                if result.tobytes()==observed:
                    counted=(wet and length==480 and any(math.isfinite(w) and math.isfinite(y) and
                        abs(w if prev else f32(w*f32((i//2+1)/240).value).value)>=f32(1e-5).value and
                        abs(y)>=f32(1e-5).value for i,(w,y) in enumerate(zip(other,result))))
                    possible[wet]=tuple(a+b for a,b in zip(counts,(prev and wet, not (prev or wet),prev!=wet,counted)))
        assert possible,(mode,seq,states)
        states=possible
        candidates={v[3] for v in states.values()}
        assert len(candidates)==1,(mode,seq,candidates)
        checkpoints[off//1920+1]=candidates.pop()
    counts=next(iter(states.values()))
    for line in (case/'counts.csv').read_text().splitlines():
        pos,n,count,t=map(int,line.split(','))
        assert count==checkpoints[(pos+n)//240],(mode,pos,count,checkpoints[(pos+n)//240])
    results[mode]=dict(counter=counts[3],fully_wet=counts[0],current_dry=counts[1],crossfade=counts[2],checked_floats=len(actual)//4,unexplained_samples=0)
print(json.dumps(results,indent=2))
report = out/'mix-results.json'
if len(sys.argv) > 2 and report.exists():
    results = {**json.loads(report.read_text()), **results}
report.write_text(json.dumps(results,indent=2)+'\n')
