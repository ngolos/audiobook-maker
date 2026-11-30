"""Bounded subprocess for parsing untrusted documents."""
import json
import sys
from pathlib import Path
from .core import split_chapters

def extract(source, clean):
    sections=None
    if source.suffix=='.txt':
        text=source.read_text(encoding='utf-8-sig')
    else:
        import pdfplumber
        with pdfplumber.open(source) as pdf:
            if len(pdf.pages)>1000: raise ValueError('Maximum 1,000 PDF pages.')
            pages=[]
            for page in pdf.pages:
                pages.append((page.extract_text() or '')+'\n\n')
                if sum(map(len,pages))>1_000_000: raise ValueError('Maximum 1,000,000 text characters.')
            text=''.join(pages)
            # Prefer top-level PDF bookmarks when the document provides them.
            try:
                from pdfminer.pdftypes import resolve1
                from pdfminer.psparser import PSLiteral, literal_name
                page_numbers={p.page_obj.pageid:i for i,p in enumerate(pdf.pages)}
                bookmarks=[]
                for level,title,dest,action,_ in pdf.doc.get_outlines():
                    if dest is None and action is not None:
                        action=resolve1(action)
                        if literal_name(action.get('S'))!='GoTo': continue
                        dest=action.get('D')
                    if isinstance(dest,PSLiteral): dest=literal_name(dest)
                    if isinstance(dest,(str,bytes)): dest=pdf.doc.get_dest(dest)
                    dest=resolve1(dest)
                    if isinstance(dest,dict): dest=resolve1(dest.get('D'))
                    if not isinstance(dest,(list,tuple)) or not dest: continue
                    page=page_numbers.get(getattr(dest[0],'objid',None))
                    if page is not None: bookmarks.append((level,str(title),page))
                if bookmarks:
                    level=min(b[0] for b in bookmarks)
                    entries=dict(sorted((page,title) for depth,title,page in bookmarks if depth==level))
                    if len(entries)>1:
                        entries=list(entries.items())
                        if entries[0][0]>0: entries.insert(0,(0,'Opening pages'))
                        sections=[(title,''.join(pages[start:entries[i+1][0] if i+1<len(entries) else len(pages)])) for i,(start,title) in enumerate(entries)]
                        sections=[(t,s) for t,s in sections if s.strip()]
            except Exception:
                sections=None
    if clean:
        import re
        text=re.sub(r'(?m)^\s*\d{1,4}[ \t]*\r?\n[ \t]*\\?---[ \t]*(?:\r?\n|$)','',text)
    if not text.strip(): raise ValueError('The file contains no readable text. Scanned PDFs need OCR first.')
    if len(text)>1_000_000: raise ValueError('Maximum 1,000,000 text characters.')
    if sections:
        if clean:
            sections=[(t,re.sub(r'(?m)^\s*\d{1,4}[ \t]*\r?\n[ \t]*\\?---[ \t]*(?:\r?\n|$)','',s)) for t,s in sections]
        return sections
    return split_chapters(text)

if __name__=='__main__':
    try:
        if sys.platform!='win32':
            import resource
            resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
            resource.setrlimit(resource.RLIMIT_CPU,(100,100))
        result={'sections':extract(Path(sys.argv[1]),sys.argv[3]=='true')}
    except UnicodeDecodeError:
        result={'error':'Save the TXT file using UTF-8 encoding and upload again.'}
    except ValueError as exc:
        result={'error':str(exc)}
    except Exception:
        result={'error':'This PDF could not be read. Try exporting it as a UTF-8 TXT file.'}
    Path(sys.argv[2]).write_text(json.dumps(result),encoding='utf-8')
