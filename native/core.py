import re

CHUNK_SIZE = 1200

def split_text(text):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("The file contains no readable text.")
    chunks = []
    while text:
        if len(text) <= CHUNK_SIZE:
            chunks.append(text)
            break
        window = text[:CHUNK_SIZE + 1]
        boundaries = list(re.finditer(r"[.!?…][\"»)]*\s+", window))
        end = boundaries[-1].end() if boundaries else window.rfind(" ")
        if end <= 0:
            end = CHUNK_SIZE
        chunks.append(text[:end].strip())
        text = text[end:].strip()
    return chunks

def split_chapters(text):
    """Split explicit chapter headings, retaining all source text in order."""
    lines = text.splitlines(keepends=True)
    chapter = re.compile(r"^(?:chapter|глава|kapitel)\s+(?:\d+|[ivxlcdm]+)(?:\s*[:.\-—–]\s*\S.*)?$", re.I)
    closing = re.compile(r"^(?:conclusion|заключение|afterword|послесловие|эпилог|acknowledg(?:e)?ments|благодарности|notes(?: and references)?|references|примечания(?: и ссылки)?|appendix|приложение|about the author|об авторе)(?:\s*[:—–-]\s*.*)?$", re.I)
    part = re.compile(r"^(?:part|teil|часть)\s+(?:[ivxlcdm]+|\d+|one|two|three|four|первая|вторая|третья|четв[её]ртая)\b", re.I)
    starts = []
    found_chapter = False
    for i, line in enumerate(lines):
        title = line.strip()
        if len(title) > 120 or re.search(r"[.·…]{2,}\s*\d+\s*$", title):
            continue
        if chapter.fullmatch(title):
            found_chapter = True
            start = i
            for j in range(max(0, i-3), i):
                if part.match(lines[j].strip()) and (not starts or j > starts[-1][0]):
                    start = j
                    break
            starts.append((start, title))
        elif found_chapter and closing.fullmatch(title):
            starts.append((i, title))
    if not found_chapter:
        return [("Audiobook", text)]
    if starts[0][0] > 0:
        opening = "Opening pages"
        for line in lines[:starts[0][0]]:
            if re.fullmatch(r"foreword|preface|introduction|предисловие|введение|vorwort|einleitung", line.strip(), re.I):
                opening = line.strip()
                break
        if "".join(lines[:starts[0][0]]).strip():
            starts.insert(0, (0, opening))
        else:
            starts[0] = (0, starts[0][1])
    return [(title, "".join(lines[start:starts[i+1][0] if i+1 < len(starts) else len(lines)]))
            for i, (start, title) in enumerate(starts)]

def chapter_filename(index, title):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title)
    title = re.sub(r"\s+", " ", title).strip(" .")[:100] or "Chapter"
    title=title.encode('utf-8')[:220].decode('utf-8',errors='ignore').rstrip(' .') or 'Chapter'
    return f"{index:02d}_{title}.mp3"
