import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED
from .store import Store
from .core import split_text, chapter_filename

class Cancelled(Exception): pass

async def synthesize(text, voice, rate, destination, cancelled):
    import edge_tts
    with destination.open('wb') as stream:
        async for item in edge_tts.Communicate(text,voice,rate=f'{rate:+d}%',connect_timeout=15,receive_timeout=45).stream():
            if cancelled(): raise Cancelled()
            if item['type']=='audio': stream.write(item['data'])
    if destination.stat().st_size<100: raise ConnectionError('No audio')

class Worker:
    def __init__(self, store, synthesize=synthesize, attempts=5):
        self.store=store; self.synthesize=synthesize; self.attempts=attempts

    def cancelled(self, ident):
        row=self.store.get(ident)
        return not row or row['state'] in ('cancelling','cancelled')

    def run_once(self, role=None):
        job=None
        for current in ([role] if role else ['prepare','convert']):
            job=self.store.claim(current)
            if job: break
        if not job: return False
        ident=job['id']; folder=self.store.root/ident
        try:
            if current=='prepare':
                result=folder/'extracted.json'
                subprocess.run([sys.executable,'-m','native.extract',str(folder/job['source']),str(result),str(job['clean']).lower()],check=True,timeout=120)
                data=json.loads(result.read_text(encoding='utf-8'))
                if data.get('error'): raise ValueError(data['error'])
                sections=data['sections']
                if job['mode']=='single': sections=[('Audiobook',''.join(t for _,t in sections))]
                (folder/'plan.json').write_text(json.dumps(sections),encoding='utf-8')
                self.store.set_state(ident,'review',chapters=[{'title':t,'characters':len(s),'preview':s[:300],'file':None} for t,s in sections],error='')
            else:
                asyncio.run(self.convert(job,folder))
        except Cancelled:
            self.store.set_state(ident,'cancelled')
        except Exception as exc:
            message=str(exc) if current=='prepare' and isinstance(exc,ValueError) else 'The speech service or document processing stopped. Resume to retry; completed audio is saved.'
            self.store.set_state(ident,'error',error=message)
        return True

    async def convert(self, job, folder):
        ident=job['id']; cache=folder/'parts'; cache.mkdir(exist_ok=True)
        output=folder/'files'; output.mkdir(exist_ok=True)
        sections=json.loads((folder/'plan.json').read_text(encoding='utf-8'))
        selected=job['selected']; chapters=job['chapters']
        total=sum(len(split_text(sections[i][1])) for i in selected)
        done=0; self.store.update(ident,total=total,done=0)
        for number,i in enumerate(selected,1):
            chunks=split_text(sections[i][1]); parts=[]
            for chunk in chunks:
                if self.cancelled(ident): raise Cancelled()
                if shutil.disk_usage(folder).free<2*1024**3:
                    raise OSError('Storage reserve reached')
                if sum(f.stat().st_size for f in self.store.root.rglob('*') if f.is_file())>10*1024**3:
                    raise OSError('Storage budget reached')
                key=hashlib.sha256((job['voice']+'\0'+str(job['rate'])+'\0'+chunk).encode()).hexdigest()
                part=cache/(key+'.mp3'); temp=cache/(key+'.tmp')
                if not part.exists():
                    for attempt in range(self.attempts):
                        try:
                            await asyncio.wait_for(self.synthesize(chunk,job['voice'],job['rate'],temp,lambda:self.cancelled(ident)),180)
                            if self.cancelled(ident): raise Cancelled()
                            if temp.stat().st_size<100: raise ConnectionError()
                            temp.replace(part); break
                        except Cancelled: raise
                        except Exception:
                            temp.unlink(missing_ok=True)
                            if attempt==self.attempts-1: raise
                            await asyncio.sleep(2*(attempt+1))
                parts.append(part); done+=1; self.store.update(ident,done=done)
            filename=chapter_filename(number,sections[i][0])
            if not (output/filename).exists():
                # ffmpeg demuxes concatenated MP3 streams and writes a single seekable header.
                joined=folder/'joined.mp3'
                with joined.open('wb') as stream:
                    for part in parts:
                        with part.open('rb') as source: shutil.copyfileobj(source,stream)
                subprocess.run(['ffmpeg','-v','error','-y','-i',str(joined),'-c:a','copy',str(output/'chapter.tmp.mp3')],check=True,timeout=120,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                if self.cancelled(ident): raise Cancelled()
                (output/'chapter.tmp.mp3').replace(output/filename); joined.unlink(missing_ok=True)
            chapters[i]['file']=filename; self.store.update(ident,chapters=chapters)
        with ZipFile(output/'book.tmp.zip','w',compression=ZIP_STORED) as archive:
            for i in selected: archive.write(output/chapters[i]['file'],chapters[i]['file'])
        if self.cancelled(ident): raise Cancelled()
        (output/'book.tmp.zip').replace(output/'book.zip')
        self.store.set_state(ident,'complete',zip=True,error='')

    def cleanup(self):
        with self.store.connect() as db:
            rows=db.execute("SELECT id FROM jobs WHERE state IN ('review','complete','error','cancelled') AND updated<?",(time.time()-7*86400,)).fetchall()
            # Hold the write lock while deleting so a concurrent resume cannot race retention.
            db.execute('BEGIN IMMEDIATE')
            for row in rows:
                current=db.execute('SELECT state,updated FROM jobs WHERE id=?',(row['id'],)).fetchone()
                if current and current['state'] in ('review','complete','error','cancelled') and current['updated']<time.time()-7*86400:
                    shutil.rmtree(self.store.root/row['id'],ignore_errors=True)
                    db.execute('DELETE FROM jobs WHERE id=?',(row['id'],))

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--role',choices=['prepare','convert'],required=True)
    role=parser.parse_args().role
    store=Store(os.environ.get('AUDIOBOOK_DATA','/var/lib/audiobook-maker'))
    import fcntl
    lock=(store.root/(role+'.lock')).open('w'); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    store.recover(role); worker=Worker(store)
    while True:
        worker.cleanup()
        if not worker.run_once(role): time.sleep(2)
