"""Exercise public HTTPS upload → chapters → real Svetlana audio → ZIP."""
import io
import json
import re
import time
from pathlib import Path
from zipfile import ZipFile
import requests

BASE='https://thepointis.studio/apps/audiobook/'
client=requests.Session()
page=client.get(BASE,timeout=30); page.raise_for_status()
token=re.search(r'name="csrf-token" content="([^"]+)"',page.text)[1]
headers={'X-CSRF-Token':token}
text='ГЛАВА 1\nЗдравствуйте. Это первая глава нашей аудиокниги.\nГЛАВА 2\nЭто вторая глава. Приятного прослушивания.'
response=client.post(BASE+'api/jobs',headers=headers,files={'file':('Проверка.txt',text.encode(),'text/plain')},data={'voice':'ru-RU-SvetlanaNeural','rate':'0','mode':'chapters','clean':'true'},timeout=30)
response.raise_for_status(); ident=response.json()['id']
url=BASE+'api/jobs/'+ident
other=requests.Session()
assert other.get(url,timeout=30).status_code==404
assert requests.post(BASE+'api/jobs',timeout=30).status_code==403
for step in range(60):
    job=client.get(url,timeout=30).json()
    if job['state']=='error': raise RuntimeError(job['error'])
    if job['state']=='review': break
    time.sleep(2)
else: raise RuntimeError('Preparation timed out')
assert len(job['chapters'])==2,job
response=client.post(url+'/start',headers=headers,json={'selected':[0,1]},timeout=30); response.raise_for_status()
print('Prepared 2 Russian chapters; narration started; visitor isolation and CSRF passed.',flush=True)
for step in range(120):
    job=client.get(url,timeout=30).json()
    if step%10==0: print(job['state'],job['done'],'/',job['total'],flush=True)
    if job['state']=='error': raise RuntimeError(job['error'])
    if job['state']=='complete': break
    time.sleep(3)
else: raise RuntimeError('Narration timed out')
archive=client.get(url+'/files/book.zip',timeout=30); archive.raise_for_status()
with ZipFile(io.BytesIO(archive.content)) as z:
    assert len(z.namelist())==2
    assert all(len(z.read(n))>1000 for n in z.namelist())
assert other.get(url+'/files/book.zip',timeout=30).status_code==404
for chapter in job['chapters']:
    r=client.get(url+'/files/'+requests.utils.quote(chapter['file']),timeout=30);r.raise_for_status()
    assert r.headers['Content-Type'].startswith('audio/')
    assert len(r.content)>1000
print('PASS: real Svetlana narration, 2 individual MP3s, valid ZIP and private downloads.',flush=True)
Path('native/live_verification.json').write_text(json.dumps({'url':BASE,'status':'passed','chapters':2,'zip_bytes':len(archive.content),'voice':'ru-RU-SvetlanaNeural','verified_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2))
response=client.delete(url,headers=headers,timeout=30);response.raise_for_status()
assert client.get(url,timeout=30).status_code==404
print('Smoke-test files deleted.',flush=True)
