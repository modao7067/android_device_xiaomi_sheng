"""Exercise the shipped ELF and a fresh stock renderer per socket connection."""
from pathlib import Path
import sys, re, shutil, array, hashlib, json, os, socket, statistics, struct, subprocess, threading, time

for required in ('HISTEN_REFERENCE', 'HISTEN_ANDROID_SYSTEM', 'HISTEN_BUILD'):
    if not os.environ.get(required):
        sys.exit(f'{required} is unset; run via bash verify.sh BUILD')
out = Path.cwd()
reference = Path(os.environ['HISTEN_REFERENCE'])
system = Path(os.environ['HISTEN_ANDROID_SYSTEM'])
stock = reference / 'stock'
for name in ('render', 'SHA256SUMS'):
    if not (stock/name).is_file():
        sys.exit(f'HISTEN_REFERENCE: missing stock renderer input {stock/name}')
music_file = reference/'music.f32'
if not music_file.is_file():
    # An existing verified service run already holds the full fixed input.
    manifest = reference/'results.json'
    if manifest.is_file():
        fixed = json.loads(manifest.read_text()).get('fixed', {})
        music_file = reference/fixed.get('directory', 'fixed')/'input.f32'
    if not music_file.is_file():
        sys.exit(f'HISTEN_REFERENCE: supply {reference}/music.f32 or a verified fixed/input.f32 via results.json')
qemu = ['qemu-aarch64']
renderer = qemu + ['-E', 'LD_LIBRARY_PATH=./lib', './render', '--stream']
run_stock = dict(cwd=stock, user=65534, group=65534, extra_groups=[])
sockpath = '/dev/socket/sheng_histen'
size = 1920
zeros = bytes(size)
plugin = out / 'libsheng_histen_speaker_effect.so'
if not (out/'guest/system').exists(): (out/'guest/system').symlink_to(system)
# The private /dev is visible to the unprivileged guest without traversal
# through /root. Only the isolated test socket is opened for this uid.
public=Path('/dev/histen-test-client'); public.mkdir(exist_ok=True)
for file in (plugin,out/'replay'): shutil.copy2(file,public/file.name)
if not (public/'system').exists(): (public/'system').symlink_to(system)
client = qemu + ['-L',str(public),'-E',f'LD_LIBRARY_PATH={system}/lib64', str(system/'bin/linker64'), str(public/'replay'),str(public/plugin.name)]
subprocess.run(['sha256sum','-c','SHA256SUMS'], cwd=stock, check=True, stdout=(out/'stock-check.log').open('wb'))
music = music_file.read_bytes()
if hashlib.sha256(music).hexdigest() != 'bbd4a4ba9139411420b7d78096f66217ff5fd4df8db5bc2f1468dc72ccba04cc':
    sys.exit(f'HISTEN_REFERENCE: unexpected stock music SHA-256 in {music_file}')

def packet(sock):
    data=bytearray()
    while len(data)<size:
        part=sock.recv(size-len(data))
        if not part:
            assert not data
            return None
        data.extend(part)
    return bytes(data)

def wait_marker(name):
    deadline=time.monotonic()+4
    while not Path(name).exists():
        assert time.monotonic()<deadline,name
        time.sleep(.001)

def serve(listener, mode, stop, counts, errors):
    try:
        listener.settimeout(.1)
        while not stop.is_set():
            try: peer,_=listener.accept()
            except TimeoutError: continue
            counts.append(0)
            with peer, open(f'tx-{len(counts)}.pcm','wb') as tx, open(f'rx-{len(counts)}.pcm','wb') as rx, open('renderer.log','ab') as log, subprocess.Popen(renderer,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,**run_stock) as child:
                while True:
                    try: request=packet(peer)
                    except ConnectionResetError: break
                    if request is None: break
                    if counts[-1]==0:
                        assert request==zeros
                        if mode=='cold': time.sleep(.060)
                    elif mode=='fault' and len(counts)==1 and counts[-1]==30:
                        peer.sendall(b'x'*73)
                        break
                    elif mode=='fault' and len(counts)==2 and counts[-1]==25:
                        time.sleep(.120)
                        break
                    begin=time.monotonic()
                    counts[-1]+=1
                    tx.write(request)
                    child.stdin.write(request)
                    child.stdin.flush()
                    reply=child.stdout.read(size)
                    assert len(reply)==size
                    rx.write(reply)
                    try:
                        if mode.startswith('period') and counts[-1]>1:
                            minimum=.002955 if counts[-1]%100==0 else .001785
                            time.sleep(max(0,begin+minimum-time.monotonic()))
                        peer.sendall(reply[:123])
                        if mode=='idle-close':
                            prefix='first' if len(counts)==1 else 'second'
                            Path(prefix+'-half').touch()
                            wait_marker(prefix+'-finish')
                        peer.sendall(reply[123:])
                        if mode=='idle-close' and len(counts)==1:
                            wait_marker('close-idle')
                            peer.shutdown(socket.SHUT_WR)
                            break
                    except (BrokenPipeError, ConnectionResetError): break
                child.stdin.close()
                assert child.wait(timeout=4)==0
    except BaseException as exc: errors.append(repr(exc))

def floats(data): return array.array('f',data)
def sha(b): return hashlib.sha256(b).hexdigest()
record=out/'results.json'
results=json.loads(record.read_text()) if record.exists() else {}
for mode in sys.argv[1:] or ('period1920','period960','period240','silence','idle-close','absent','headphones','fixed','ragged','alias','cold','fault','overflow'):
    if mode in results: continue
    d=out/mode
    while d.exists(): d=d.with_name(d.name+'-retry')
    d.mkdir(); os.chown(d,65534,65534); os.chdir(d)
    # The fixed case uses the entire 10.5-second input. Offset the shorter
    # cases into active music and end within a block to check the padded tail.
    pcm=music if mode=='fixed' else music[100*size:400*size+97*8]
    if mode in ('fault','overflow'): pcm=music[100*size:1100*size+97*8]
    if mode.startswith('period'): pcm=music[100*size:1100*size]
    if mode=='silence': pcm=bytes(100*size)
    if mode=='period1920': pcm=pcm*4
    delay={'period1920':12,'period960':8}.get(mode,4)
    Path('input.f32').write_bytes(pcm)
    stop=threading.Event(); counts=[]; errors=[]; listener=None
    if mode not in ('absent',):
        listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); listener.bind(sockpath); os.chmod(sockpath,0o666); listener.listen()
        th=threading.Thread(target=serve,args=(listener,mode,stop,counts,errors),daemon=True); th.start()
    try:
        with open('client.log','wb') as log:
            subprocess.run(client+['input.f32',mode],user=65534,group=65534,extra_groups=[],stdout=log,stderr=log,check=True,timeout=55)
    finally:
        if listener:
            stop.set(); th.join(timeout=4); listener.close(); os.unlink(sockpath)
            assert not th.is_alive() and not errors,errors
    if mode=='idle-close':
        assert counts==[1,1],counts
        results[mode]=dict(directory=d.name,connections=counts,audio_callbacks=0,
            states=[0,1,0,1,0],partial_prime_ready=0,second_instance_ready=0)
        record.write_text(json.dumps(results,indent=2)+'\n'); continue
    output=Path('output.f32').read_bytes()
    timings=[int(row.split(',')[-1]) / 1e6 for row in Path('callbacks.csv').read_text().splitlines()]
    row=results[mode]=dict(directory=d.name,callbacks=len(timings),first_ms=timings[0],p99_ms=sorted(timings)[int(.99*len(timings))],max_ms=max(timings),connections=counts,output_sha256=sha(output))
    states=[int(x) for x in re.findall(r'^ready=(\d+)',Path('client.log').read_text(),re.M)]
    row['readiness']=states
    assert states[-1]==0  # disabled, including buffered drain
    if mode=='fault': assert states.count(1)>=3 and states.count(0)>=4,states
    if mode=='cold': assert states[0]==0 and 1 in states,states
    if mode in ('headphones','absent'):
        assert states==[0],states
        assert all(int(r.split(',')[2])==0 for r in Path('counts.csv').read_text().splitlines())
        assert not counts and output==pcm+(bytes(960*8) if mode=='absent' else b'')
    else:
        assert len(output)==len(pcm)+delay*size and counts
        samples=floats(pcm+bytes(delay*size)); actual=floats(output)
        assert output[:4*size]==(array.array('f',[2*x for x in samples[:4*480]]).tobytes() if mode=='alias' else pcm[:4*size])
        padded=pcm+bytes((-len(pcm))%size)
        aligned=matches=non_dry=unequal=0
        exact_indices=set(); starts=[]
        for j,count in enumerate(counts,1):
            sent=Path(f'tx-{j}.pcm').read_bytes(); received=Path(f'rx-{j}.pcm').read_bytes()
            if not count: assert not sent and not received; continue
            assert sent[:size]==zeros and len(sent)==count*size
            expected=subprocess.run(renderer,input=sent,stdout=subprocess.PIPE,stderr=open(f'reference-{j}.log','wb'),check=True,**run_stock).stdout
            assert expected==received
            if len(sent)==size: continue
            # Require the entire post-prime request stream to be a contiguous
            # slice of source data, including the padded partial last block.
            pos=padded.find(sent[size:]); assert pos>=0 and pos%size==0
            start_block=pos//size
            starts.append(start_block)
            for k in range(1,count-1):  # first block of each instance can crossfade
                index=start_block+k
                first=index*480; last=min(first+480,len(pcm)//4)
                ref=floats(expected[(k+1)*size:(k+1)*size+(last-first)*4]); dry=floats(pcm[first*4:last*4]); delta=delay*480
                if mode=='alias':
                    bias=samples[first+delta:last+delta]
                    ref=array.array('f',[w+b for w,b in zip(ref,bias)])
                    dry=array.array('f',[v+b for v,b in zip(dry,bias)])
                result=actual[first+delta:last+delta]
                aligned+=1
                if result.tobytes()==ref.tobytes():
                    matches+=1; exact_indices.add(index); non_dry+=ref.tobytes()!=dry.tobytes()
                unequal+=sum(x!=y for x,y in zip(result,ref))
        last_index=(len(pcm)-1)//size
        last32=len(exact_indices & set(range(last_index-31,last_index+1)))
        row.update(first_input_per_connection=starts,aligned_blocks=aligned,exact_reference_blocks=matches,verified_non_dry_blocks=non_dry,unequal_reference_samples=unequal,final32_exact=last32)
        if mode=='silence':
            row['output_peak']=max(map(abs,actual)); assert row['output_peak']<1e-5
            assert all(int(r.split(',')[2])==0 for r in Path('counts.csv').read_text().splitlines())
        else:
            assert aligned and matches>aligned*.93 and non_dry>last_index*(.30 if mode in ('fault','cold') else .50) and last32>=30,(mode,row)
        if mode.startswith('period'):
            assert starts==[0] and matches==aligned==last_index and non_dry==aligned,(mode,row)
            quantum=int(mode[6:])
            stats=[list(map(int,line.split(','))) for line in Path('counts.csv').read_text().splitlines()]
            active=[r for r in stats if r[0]<len(pcm)//8]
            assert all(r[1]==quantum for r in active)
            intervals=[(b[3]-a[3])/1e6 for a,b in zip(active,active[1:])]
            row.update(active_calls=len(active),median_interval_ms=statistics.median(intervals),
                       max_interval_ms=max(intervals),min_interval_ms=min(intervals),delay_blocks=delay)
        if mode in ('fault','overflow'): assert len(counts)>=(3 if mode=='fault' else 2),counts
    print(mode,row,flush=True)
    (out/'results.json').write_text(json.dumps(results,indent=2)+'\n')