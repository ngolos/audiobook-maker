"""Run as root during deployment; preserve existing vhost and catalog content."""
from pathlib import Path

common='''[Unit]
Description=Audiobook Maker {name}
After=network-online.target
Wants=network-online.target
[Service]
User=audiobook
Group=audiobook
WorkingDirectory=/opt/audiobook-maker
EnvironmentFile=/etc/audiobook-maker.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart={command}
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/audiobook-maker
MemoryMax={memory}
TasksMax=64
LimitNOFILE=1024
[Install]
WantedBy=multi-user.target
'''
venv='/opt/audiobook-maker-venv/bin/'
for name,command,memory in [('web',venv+'gunicorn --bind 127.0.0.1:8766 --workers 2 --threads 2 --timeout 60 native.web:create_app()', '512M'),('prepare',venv+'python -m native.worker --role prepare','1500M'),('convert',venv+'python -m native.worker --role convert','768M')]:
    Path('/etc/systemd/system/audiobook-'+name+'.service').write_text(common.format(name=name,command=command,memory=memory))
conf=Path('/etc/nginx/sites-available/thepointis.studio')
text=conf.read_text()
if 'location /apps/audiobook/' not in text:
    block='''    location = /apps/audiobook { return 301 /apps/audiobook/; }
    location /apps/audiobook/ {
        client_max_body_size 51m;
        proxy_pass http://127.0.0.1:8766;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 70s;
    }
'''
    text=text.replace('    location / {',block+'    location / {',1)
    conf.write_text(text)
catalog=Path('/var/www/thepointis.studio/apps/index.html')
text=catalog.read_text().replace('https://audiobook-maker.streamlit.app/','/apps/audiobook/')
text=text.replace('Keep the browser session open during conversion. If it stops, use <strong>Resume conversion</strong>.','You can close the page during narration. Return in the same browser to download your chapters. If narration stops, use <strong>Resume narration</strong>.')
catalog.write_text(text)
