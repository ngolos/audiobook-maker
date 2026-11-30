import hashlib
import hmac
import os
import secrets
import shutil
import time
import uuid
from datetime import timedelta
from pathlib import Path
from flask import Flask, abort, jsonify, render_template, request, session, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from .store import Store, BusyError

BASE='/apps/audiobook/'
VOICES={'Svetlana · Russian':'ru-RU-SvetlanaNeural','Dmitry · Russian':'ru-RU-DmitryNeural','Emma · English (US)':'en-US-EmmaNeural','Sonia · English (UK)':'en-GB-SoniaNeural','Katja · German':'de-DE-KatjaNeural','Conrad · German':'de-DE-ConradNeural'}

def create_app(config=None):
    app=Flask(__name__,static_url_path=BASE+'static')
    app.config.update(SECRET_KEY=os.environ.get('AUDIOBOOK_SECRET'),DATA_DIR=os.environ.get('AUDIOBOOK_DATA','/var/lib/audiobook-maker'),MAX_CONTENT_LENGTH=51*1024*1024,SESSION_COOKIE_NAME='audiobook_visitor',SESSION_COOKIE_SECURE=True,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_PATH=BASE,PERMANENT_SESSION_LIFETIME=timedelta(days=30))
    if config: app.config.update(config)
    if not app.config['SECRET_KEY']: raise RuntimeError('AUDIOBOOK_SECRET is required')
    app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1)
    store=Store(app.config['DATA_DIR']); app.extensions['store']=store

    @app.before_request
    def protect():
        if 'owner' not in session:
            session['owner']=secrets.token_urlsafe(32); session['csrf']=secrets.token_urlsafe(32); session.permanent=True
        if request.method not in ('GET','HEAD','OPTIONS'):
            if not hmac.compare_digest(request.headers.get('X-CSRF-Token',''),session['csrf']): abort(403)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; media-src 'self'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'"
        return response

    @app.errorhandler(BusyError)
    def busy(exc): return jsonify(error=str(exc)),409
    @app.errorhandler(ValueError)
    def invalid(exc): return jsonify(error=str(exc)),400
    @app.errorhandler(413)
    def large(exc): return jsonify(error='Maximum upload size is 50 MB.'),413

    def owned(ident):
        job=store.get(ident)
        if not job or job['owner']!=session['owner']: abort(404)
        return job

    def public(job):
        return {key:job.get(key) for key in ('id','title','state','updated','chapters','selected','done','total','error','zip','voice','rate','mode')}

    @app.get(BASE)
    def index(): return render_template('index.html',base=BASE,voices=VOICES,csrf=session['csrf'])
    @app.get(BASE+'api/jobs')
    def listing(): return jsonify(jobs=[public(j) for j in store.listing(session['owner'])])
    @app.get(BASE+'api/jobs/<ident>')
    def detail(ident): return jsonify(public(owned(ident)))

    @app.post(BASE+'api/jobs')
    def upload():
        source=request.files.get('file')
        if not source: raise ValueError('Choose a PDF or TXT file.')
        suffix=Path(source.filename or '').suffix.lower()
        if suffix not in ('.pdf','.txt'): raise ValueError('Choose a PDF or UTF-8 TXT file.')
        voice=request.form.get('voice','ru-RU-SvetlanaNeural')
        if voice not in VOICES.values(): raise ValueError('Choose a listed voice.')
        rate=int(request.form.get('rate','0'))
        if rate < -30 or rate > 30: raise ValueError('Speed must be between -30 and +30%.')
        mode=request.form.get('mode','chapters')
        if mode not in ('chapters','single'): raise ValueError('Choose a supported output format.')
        usage=shutil.disk_usage(store.root)
        stored=sum(f.stat().st_size for f in store.root.rglob('*') if f.is_file())
        if usage.free<2*1024**3 or stored>10*1024**3: raise BusyError('Storage is busy. Please try later.')
        ident=uuid.uuid4().hex; folder=store.root/ident; folder.mkdir(mode=0o700)
        try:
            path=folder/('source'+suffix); source.save(path)
            if path.stat().st_size>50*1024**2: raise ValueError('Maximum upload size is 50 MB.')
            ip=hashlib.sha256((str(app.config['SECRET_KEY'])+request.remote_addr).encode()).hexdigest()
            store.create(ident,session['owner'],ip,dict(title=(source.filename or 'Book')[:180],source=path.name,voice=voice,rate=rate,mode=mode,clean=request.form.get('clean')=='true',chapters=[],error='',zip=False,done=0,total=0))
        except Exception:
            shutil.rmtree(folder,ignore_errors=True); raise
        return jsonify(id=ident),201

    @app.post(BASE+'api/jobs/<ident>/start')
    def start(ident):
        owned(ident); payload=request.get_json(silent=True) or {}
        store.start(ident,payload.get('selected')); return jsonify(ok=True)
    @app.post(BASE+'api/jobs/<ident>/cancel')
    def cancel(ident): owned(ident); store.cancel(ident); return jsonify(ok=True)
    @app.delete(BASE+'api/jobs/<ident>')
    def delete(ident):
        owned(ident); store.delete(ident); shutil.rmtree(store.root/ident,ignore_errors=True); return jsonify(ok=True)
    @app.get(BASE+'api/jobs/<ident>/files/<filename>')
    def download(ident,filename):
        job=owned(ident)
        allowed={c['file'] for c in job.get('chapters',[]) if c.get('file')}
        if job.get('zip'): allowed.add('book.zip')
        if filename not in allowed: abort(404)
        return send_from_directory(store.root/ident/'files',filename,as_attachment=True)
    return app
