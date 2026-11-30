import re
from pathlib import Path
import requests

license=requests.get('https://raw.githubusercontent.com/google/fonts/main/ofl/bricolagegrotesque/OFL.txt',timeout=30)
license.raise_for_status()
Path(__file__).with_name('static').joinpath('FONT-LICENSE.txt').write_text(license.text,encoding='utf-8')

for weight in (400,700):
    css=requests.get(f'https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@{weight}',timeout=30)
    css.raise_for_status()
    url=re.findall(r'url\((https[^)]+)\)',css.text)[-1]
    response=requests.get(url,timeout=30); response.raise_for_status()
    Path(__file__).with_name('static').joinpath(f'BricolageGrotesque-{weight}.woff2').write_bytes(response.content)
    print('Font saved:',weight,len(response.content),'bytes')
