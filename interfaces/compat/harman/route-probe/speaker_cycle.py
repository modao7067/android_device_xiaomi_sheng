#!/usr/bin/env python3
"""Exercise normal speaker standby/reopen with an installed RouteProbe and ordinary logcat."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import time

HERE = Path(__file__).resolve().parent
THREADTIME = re.compile(r'^\S+\s+\S+\s+(\d+)\s+(\d+)\s+[VDIWEF]\s+(.*)$')
HANDLE = r'(0x[\da-fA-F]+)K?'


def events(text):
    for line in text.splitlines():
        m = THREADTIME.match(line)
        if m:
            yield (m[1],m[2]), m[3]


def opened(text):
    pending = {}
    streams, graphs = [], []
    for thread, msg in events(text):
        if re.search(r'pal_stream_open: \d+: Enter, stream type:2\s*$',msg):
            pending[thread] = True
        if 'pal_stream_open:' in msg and 'Exit.' in msg and pending.pop(thread, False):
            m = re.search('Value of stream_handle '+HANDLE+r', status 0\s*$', msg)
            if m:
                streams.append((thread,m[1]))
        m = re.search(r'graph_open: \d+: graph_handle '+HANDLE+'$',msg)
        if m and any(t==thread for t,_ in streams):
            graphs.append((thread,m[1]))
    if len(streams) != 1 or len(graphs) != 1 or 'DONE stable route and advancing PCM' not in text:
        raise ValueError('no unique deep-buffer open/graph with finished speaker playback')
    return streams[0][0][0], streams[0][1], graphs[0][1]


def closed(text, opened_handles):
    pid, stream, graph = opened_handles
    # Only count closes following the captured open. Handles can be reused.
    started = False
    pending, finished = set(), set()
    for thread, msg in events(text):
        if thread[0] != pid:
            continue
        if re.search(r'graph_open: \d+: graph_handle '+re.escape(graph)+r'K?$',msg):
            started = True
            pending.clear(); finished.clear()
        if not started:
            continue
        for kind, name, entry, success in (
                ('pal','pal_stream_close',r'Enter\. Stream handle\s*:\s*'+stream+r'K?$',r'Exit\. status 0$'),
                ('agm','graph_close','entry handle '+graph+r'K?$',r'exit, ret 0$')):
            if not re.search(r'\b'+name+r': \d+: ',msg):
                continue
            token = kind, thread
            if re.search(entry,msg):
                pending.add(token)
            elif 'Enter.' in msg or 'entry handle' in msg:
                pending.discard(token)
            elif token in pending:
                if re.search(success,msg):
                    finished.add(kind)
                if 'exit' in msg.lower():
                    pending.discard(token)
    return finished == {'pal','agm'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('serial'); p.add_argument('out',type=Path,help='new evidence directory')
    args = p.parse_args(); out = args.out.resolve(); out.mkdir()
    adb = [os.environ.get('ADB','adb'),'-s',args.serial]
    since = subprocess.check_output([*adb,'shell','date','+%s.%N'],text=True).strip()
    if not re.fullmatch(r'\d+\.\d+',since):
        raise ValueError('unrecognized device timestamp')
    log = out/'lifecycle.log'
    with log.open('xb') as dest, (out/'logcat.err').open('xb') as errors:
        logger = subprocess.Popen([*adb,'logcat','-b','all','-v','threadtime','-T',since],stdout=dest,stderr=errors)
        try:
            def play(name):
                directory = out/name
                subprocess.run([HERE/'capture.sh',args.serial,'speaker',directory],check=True)
                return opened((directory/'window.log').read_text(errors='replace'))
            first = play('before')
            limit = time.monotonic()+30
            while not closed(log.read_text(errors='replace'),first):
                if logger.poll() is not None or time.monotonic() >= limit:
                    raise SystemExit('first graph close unconfirmed; evidence saved; second playback skipped')
                time.sleep(.25)
            second = play('after')
            print(f'Observed PAL and AGM close, then a fresh speaker open: {first} -> {second}. Evidence: {log}')
        finally:
            logger.terminate(); logger.wait()


if __name__ == '__main__':
    main()
