"""Deploy the native service to the existing The Point Is VPS."""
import io
import subprocess
import tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SSH=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','StrictHostKeyChecking=yes','-i',str(Path.home()/'.ssh/hostinger_vps'),'root@179.67.198.64']

def remote(script):
    subprocess.run(SSH+['sh','-s'],input=script.encode(),check=True)

def deploy():
    buffer=io.BytesIO()
    with tarfile.open(fileobj=buffer,mode='w:gz') as archive:
        for path in (ROOT/'native').rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                archive.add(path,arcname=str(path.relative_to(ROOT)).replace('\\','/'))
    subprocess.run(SSH+['cat > /tmp/audiobook-release.tar.gz'],input=buffer.getvalue(),check=True)
    remote('''set -eu
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup=/var/backups/audiobook-$stamp
mkdir -p "$backup"
cp /etc/nginx/sites-available/thepointis.studio "$backup/nginx"
cp /var/www/thepointis.studio/apps/index.html "$backup/apps.html"
if [ -d /opt/audiobook-maker ]; then cp -a /opt/audiobook-maker "$backup/code"; fi
id audiobook >/dev/null 2>&1 || useradd --system --home-dir /var/lib/audiobook-maker --shell /usr/sbin/nologin audiobook
install -d -o audiobook -g audiobook -m 700 /var/lib/audiobook-maker
install -d -m 755 /opt/audiobook-maker
tar -xzf /tmp/audiobook-release.tar.gz -C /opt/audiobook-maker
/opt/audiobook-maker-venv/bin/pip -q install -r /opt/audiobook-maker/native/requirements.txt
if [ ! -f /etc/audiobook-maker.env ]; then
  umask 077
  python3 -c 'import secrets; print("AUDIOBOOK_SECRET="+secrets.token_hex(48)); print("AUDIOBOOK_DATA=/var/lib/audiobook-maker")' > /etc/audiobook-maker.env
fi
chmod 600 /etc/audiobook-maker.env
python3 /opt/audiobook-maker/native/server_setup.py
systemctl daemon-reload
systemctl enable audiobook-web audiobook-prepare audiobook-convert
systemctl restart audiobook-web audiobook-prepare audiobook-convert
sleep 2
curl -fsS http://127.0.0.1:8766/apps/audiobook/ >/dev/null
nginx -t
systemctl reload nginx
echo "DEPLOYED; backup: $backup"
''')

if __name__=='__main__': deploy()
