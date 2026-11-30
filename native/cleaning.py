"""Remove explicit page markers without stripping numbers from ordinary text."""
import re

SEPARATOR=re.compile(r'(?m)^[ \t]*\\?---[ \t]*\r?$')
HEADING=re.compile(r'^(?:chapter|глава|kapitel|part|часть|teil)\s+(?:\d+|[ivxlcdm]+)\b',re.I)

def clean_page_markers(text):
    pages=SEPARATOR.split(text)
    if len(pages)==1:
        return text
    for index,page in enumerate(pages):
        lines=page.splitlines(keepends=True)
        nonempty=[i for i,line in enumerate(lines) if line.strip()]
        if index and nonempty:
            first=nonempty[0]
            line=lines[first]
            if not HEADING.match(line.strip()):
                updated,count=re.subn(r'^([ \t]*)\d{1,4}(?:[ \t]+|(?=\r?\n|$))',r'\1',line,count=1)
                if not count:
                    updated=re.sub(r'[ \t]+\d{1,4}[ \t]*(\r?\n|$)',r'\1',line,count=1)
                lines[first]=updated
        nonempty=[i for i,line in enumerate(lines) if line.strip()]
        if index<len(pages)-1 and nonempty and re.fullmatch(r'\d{1,4}',lines[nonempty[-1]].strip()):
            lines[nonempty[-1]]=''
        pages[index]=''.join(lines).strip('\r\n')
    return '\n\n'.join(pages).strip()+'\n'
