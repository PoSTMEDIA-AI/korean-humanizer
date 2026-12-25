#!/usr/bin/env python3
# Copyright 2026 PoSTMEDIA-AI
# SPDX-License-Identifier: Apache-2.0
"""doctext: edit the Korean text of a document without touching anything else, and check what changed.

Standard library only (Python 3.8+), so it runs on any machine without installing packages.

  doctext.py extract FILE [-o SEG.json]                  paragraphs of docx, pptx, xlsx, hwpx, html (no -o: readable list)
  doctext.py apply   FILE EDITS.json -o OUT              write OUT with the edited paragraphs, everything else kept
  doctext.py check   ORIGINAL EDITED [-o RESULT.json]    facts, status words and structure that differ (also md, txt, csv)
  doctext.py diff    ORIGINAL EDITED [-o TABLE.md]       table of changed sentences
  --force                                                let -o replace a file that is already there

SEG.json    {"warnings": […], "segments": [{"id": …, "where": …, "runs": ["text", …], "view": …}], "others": […]}
            A run is a stretch of text with one formatting and nothing in between. "view" shows the whole paragraph:
            │ marks a change of formatting, ⟨…⟩ something that stays where it is (line break, field, equation, link edge).
            ⟨숨김⟩ in "view" or 숨김 in "where" marks text that Word does not show on screen.
            xlsx: "locked" text cannot change because a formula, table or drop-down uses it; the words in "keep" must stay in the cell.
EDITS.json  {"<id>": ["new run", …]} with the same number of runs; a plain string for one run; null deletes the paragraph.
Exit code   0 done, 1 check found something that must be explained, 2 error.
"""
import argparse, bisect, collections, contextlib, copy, csv, decimal, difflib, hashlib, html, io, json, os, posixpath, re, secrets, shutil, sys, unicodedata, zipfile, zlib

# Limits for files from strangers. A plain 200-slide deck has about 130,000 tags and 8,000 paragraphs. Pictures and films are only copied, never held in memory.
MAX_TEXT = 100 * 1024 * 1024       # bytes: a text file, one XML part, all the parts that are cut into paragraphs
MAX_ALL = 1024 * 1024 * 1024       # bytes: everything in the package, unpacked; a package that is itself large may hold three times its size
MAX_TAGS, MAX_PARAS, MAX_FILES = 3000000, 200000, 50000
MAX_LINES = 500000                 # lines of a text file
MAX_CHARS = 10000000               # letters that check and diff compare: about 5,000 pages
MAX_CHANGED = 1000000              # letters of the paragraphs that differ, which are searched for numbers and listed words: about 500 pages
MAX_STEPS = 100000000              # steps spent on lining up texts before a rougher way is taken: a few seconds

HANGUL = re.compile(r'[가-힣\u1100-\u11ff]')
# "<" ends a broken tag, and "open" swallows the rest after something never closed: otherwise every "<" would search to the end of the file again
# a tag may hold 5,000 quoted pieces: the regex engine keeps about 250 bytes for each one it has passed
INSIDE = r'[^<>"\']*(?:(?:"[^"]*"|\'[^\']*\')[^<>"\']*){0,5000}'
RAW = r'(?:script|style|template|noscript|math|pre)(?![\w:.-])'
XML = re.compile(r'<(?:!--.*?--|!\[CDATA\[.*?\]\]|\?.*?\?)>|(?P<open><(?:!--|!\[CDATA\[|\?)).*|<%s>|[^<]+|<' % INSIDE, re.S)
HTML = re.compile(r'<!--(?:-?>|.*?-->)|<(?P<raw>%s)%s(?<!/)>.*?</(?P=raw)\s*>|(?P<open><(?:!--|%s(?=%s(?<!/)>))).*|<[!?][^>]*>?|</?[a-zA-Z]%s>|[^<]+|<'
                  % (RAW, INSIDE, RAW, INSIDE, INSIDE), re.S | re.I)
KINDS = {'.docx': '.docx', '.docm': '.docx', '.pptx': '.pptx', '.pptm': '.pptx', '.xlsx': '.xlsx', '.xlsm': '.xlsx', '.hwpx': '.hwpx',
         '.html': '.html', '.htm': '.html', '.xhtml': '.html', '.svg': '.html', '.md': '.md', '.markdown': '.md',
         '.txt': '.txt', '.text': '.txt', '.srt': '.txt', '.vtt': '.txt', '.csv': '.csv', '.tsv': '.csv'}
OFFICE = {'.docx', '.pptx', '.xlsx', '.hwpx'}
SAVE_AS = {'.hwp': '한글에서 HWPX로', '.doc': 'DOCX로', '.dotx': 'DOCX로', '.ppt': 'PPTX로', '.potx': 'PPTX로', '.xls': 'XLSX로',
           '.key': 'PPTX로', '.pages': 'DOCX로', '.pdf': '원본 문서 형식으로'}


class Problem(Exception):
    pass


def too_big(name, why):
    return Problem('%s: 너무 큽니다(%s). 문서를 나누어 저장한 파일을 주십시오.' % (name, why))


def kind_of(path):
    ext = os.path.splitext(path)[1].lower()
    if ext not in KINDS:
        hint = SAVE_AS.get(ext)
        raise Problem('%s 형식은 고칠 수 없습니다.%s' % (ext or '확장자가 없는', ' %s 저장한 파일을 주십시오.' % hint if hint else ''))
    return KINDS[ext]


def natural(name):
    return [int(p[:18]) if p.isdecimal() else p for p in re.split(r'(\d+)', name)]


def cut(text, rx, name, most):
    """tags, comments and pieces of text; joined again they are the text"""
    if text.count('<') > most:
        raise too_big(name, '태그 %d개' % text.count('<'))
    toks = [m.group() for m in rx.finditer(text)]
    last = rx.match(toks[-1]) if toks else None
    if last and last.group('open'):
        raise Problem('%s: 닫히지 않은 %s 때문에 그 뒤의 글을 가려낼 수 없습니다. 그 자리를 닫은 파일을 주십시오.' % (name, last.group('open')))
    return toks


def unescape(s):
    """html.unescape, but an absurdly long character number stays as written: int() would take forever"""
    return html.unescape(re.sub(r'&#(?=\d{20})', '&amp;#', s)) if '&' in s else s


def korean(xml):
    return HANGUL.search(xml) or '&#' in xml and HANGUL.search(unescape(xml))


def tag(tok):
    """(qualified name, is_close, is_self_closing) or None for text, comments and declarations."""
    m = re.match(r'<(/?)([A-Za-z_][^\s/>]*)', tok)
    return m and (m.group(2), bool(m.group(1)), tok.endswith('/>'))


def attr(tok, name):
    m = re.search(r'\s' + re.escape(name) + r'\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', tok)
    return None if not m else unescape(m.group(1) if m.group(1) is not None else m.group(2))


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


USUAL = dict(wordprocessingml='w', drawingml='a', presentationml='p', officeDocument='r', hwpml='hp', owpml='hp')


def renamer(xml):
    """A file may bind any prefix to a namespace. Returns a function that gives one tag the usual prefixes, None if the file has them already."""
    new = {}
    for p, a, b in re.findall(r'\sxmlns(?::([\w.-]+))?\s*=\s*(?:"([^"<]*)"|\'([^\'<]*)\')', xml):
        m = re.search(r'/(\w+)/(?:\d+/)?(?:main|relationships|paragraph)$', a or b)
        if m and USUAL.get(m.group(1), p) != p:
            new[p] = USUAL[m.group(1)]

    def element(m):
        p = new.get(m.group(2) or '', m.group(2))
        return m.group(1) + (p + ':' if p else '')

    def usual(tok):
        tok = re.sub(r'^(</?)(?:([\w.-]+):)?(?=\w)', element, tok)
        return re.sub(r'(\s)([\w.-]+)(?=:[\w.-]+\s*=)', lambda m: m.group(1) + new.get(m.group(2), m.group(2)), tok)
    return usual if new else None


# ---------------------------------------------------------------- one scanner for Office XML

HIDDEN = '\0'                       # first character of the key of a run that Word hides


class Para:
    __slots__ = 'start end where style runs keys gaps box branch layout odd dark'.split()

    def __init__(self, start):
        self.start, self.end, self.where, self.style = start, None, '', None
        self.runs, self.keys, self.gaps = [], [], [[]]      # gaps[i]: fixed things before run i; the last one is after all runs
        self.box, self.branch, self.layout, self.odd, self.dark = None, None, [], False, False

    def add(self, key, i, text):
        if self.runs and self.keys[-1] == key and not self.gaps[-1]:
            self.runs[-1].append((i, text))
            return
        self.runs.append([(i, text)])
        self.keys.append(key)
        self.gaps.append([])

    def gap(self, label, i, j=None):
        self.gaps[-1].append((label, i, i if j is None else j))

    def texts(self):
        return [''.join(t for _, t in r) for r in self.runs]

    def text(self):
        return ''.join(self.texts())

    def labels(self, k):
        return list(dict.fromkeys(l for l, _, _ in self.gaps[k] if l))

    def hidden(self):
        """for each run, whether it holds text that Word hides"""
        return [bool(t.strip()) and (self.dark or k.startswith(HIDDEN)) for k, t in zip(self.keys, self.texts())]

    def view(self, marks=()):
        out, texts = [], self.texts()
        for k in range(len(self.gaps)):
            out.append('⟨%s⟩' % ' '.join(self.labels(k)) if self.labels(k) else '│' if 0 < k < len(self.runs) else '')
            out += ['⟨숨김⟩%s⟨숨김 끝⟩' % t if any(marks[k:k + 1]) else t for t in texts[k:k + 1]]
        return ''.join(out)


# local names that may stand between two pieces of one run without separating them
PLAIN = {'r', 'run', 't', 'proofErr', 'lastRenderedPageBreak', 'noProof'}
UNSEEN = {'줄바꿈', '책갈피', '메모'}      # labels of things that leave no mark on their line
LABEL = {'br': '줄바꿈', 'cr': '줄바꿈', 'lineBreak': '줄바꿈', 'tab': '탭', 'drawing': '그림', 'pict': '그림', 'pic': '그림', 'object': '개체',
         'oMath': '수식', 'oMathPara': '수식', 'equation': '수식', 'm': '수식', 'footnoteReference': '각주', 'endnoteReference': '미주', 'footNote': '각주',
         'endNote': '미주', 'hyperlink': '링크', 'bookmarkStart': '책갈피', 'bookmarkEnd': '책갈피', 'commentRangeStart': '메모', 'commentRangeEnd': '메모',
         'commentReference': '메모', 'sdt': '입력칸', 'ins': '추가 표시', 'del': '삭제 표시', 'moveFrom': '이동 표시', 'moveTo': '이동 표시', 'sym': '기호',
         'fld': '자동 글', 'tbl': '표', 'nbSpace': '빈칸', 'fwSpace': '빈칸', 'markpenBegin': '형광펜', 'markpenEnd': '형광펜', 'fldChar': '필드'}
OPAQUE = {'oMath', 'oMathPara', 'equation', 'del', 'moveFrom', 'instrText', 'delText', 'fld', 'rPh', 'pPr', 'rPr', 'endParaRPr', 'tblPr', 'trPr', 'tcPr',
          'sdtPr', 'sdtEndPr', 'numbering', 'secPr', 'linesegarray', 'nvSpPr', 'nvPr', 'shapeComment', 'parameters'}
SAME = [(re.compile(r'\s(?:lang|altLang|dirty|err|noProof|smtClean|bmk|w:rsid\w*|w:hint)="[^"]*"'), ''),
        (re.compile(r'<w:(?:lang|noProof)\b[^<>]*/>|<w:rFonts\s*/>'), ''), (re.compile(r'<(\w+:rPr)\s*(?:/>|>\s*</\1>)'), '')]


def scan(xml, kind, part, styles=None, hidden=(), room=None):
    """(tokens, paragraphs, whether Hangul was left unread). kind: docx, pptx, hwpx, xlsx.
    Everything except plain runs is a fixed boundary inside its paragraph."""
    real = toks = cut(xml, XML, part, MAX_TAGS)
    broken = Problem('%s: XML이 깨져 읽을 수 없습니다. 손상된 파일일 수 있습니다.' % part)
    if '<' in toks:
        raise broken
    usual = renamer(xml)
    if usual:
        toks = [usual(t) if t.startswith('<') else t for t in toks]
    names = {'docx': ('w:p', 'w:t', 'w:r'), 'pptx': ('a:p', 'a:t', 'a:r'), 'hwpx': ('hp:p', 'hp:t', 'hp:run'), 'xlsx': ('si', 't', 'r')}[kind]
    paras, stack, boxes, rows, branches = [], [], [], [], []
    key, in_t, lost, fields, inline_cell, ph, deleted, n_box = '', False, False, [], None, None, False, 0
    i, n = 0, len(toks)

    def skip(i, name):
        """index of the token that closes the element opened at i"""
        depth = 0
        for j in range(i, n):
            t = tag(toks[j])
            if t and t[0] == name and not t[2]:
                depth += -1 if t[1] else 1
                if depth == 0:
                    return j
        return n - 1

    while i < n:
        tok, t = toks[i], tag(toks[i])
        if t is None:
            data = tok.startswith('<![CDATA[')
            if (data or not tok.startswith('<')) and not deleted:
                if in_t and stack:
                    made = next((f for f in reversed(fields[-50:]) if f['skip']), None)      # text that Word makes itself
                    if not made:
                        stack[-1].add(key, i, tok[9:-3] if data else unescape(tok))
                    elif len(made['text']) < 40:
                        made['text'] += unescape(tok)
                elif kind != 'xlsx' and korean(tok):
                    lost = True
            i += 1
            continue
        name, close, single = t
        local = name.split(':')[-1] if kind != 'xlsx' else re.sub(r'^\w+:', '', name)
        full = local if kind == 'xlsx' else name
        top = stack[-1] if stack else None
        # containers: which box a paragraph lives in, table position, old-format copies
        if local in ('txBody', 'txbxContent', 'tc', 'body', 'hdr', 'ftr', 'footnote', 'endnote', 'subList', 'comment') and not single:
            if close:
                boxes and boxes.pop()
            else:
                n_box += 1
                boxes.append(n_box)
        if local == 'tbl' and not single:
            rows.pop() if close and rows else (rows.append([0, 0]) if not close else None)
        elif local == 'tr' and not close and rows:
            rows[-1] = [rows[-1][0] + 1, 0]
        elif local == 'tc' and not close and rows:
            rows[-1][1] += 1
        elif local == 'AlternateContent' and not single:
            branches.pop() if close and branches else (branches.append([i, None]) if not close else None)
        elif local in ('Choice', 'Fallback') and not close and branches:
            branches[-1][1] = local
        elif local == 'sp' and not close:
            ph = None
        elif local == 'ph':
            ph = attr(tok, 'type')
        elif kind == 'xlsx' and local == 'c' and not close:
            inline_cell = (attr(tok, 'r') or '')[:20]
        # paragraphs
        if full == names[0] or (kind == 'xlsx' and local == 'is'):
            if room is not None and len(paras) + len(stack) > room:
                raise too_big(part, '문단 %d개 넘음' % MAX_PARAS)
            if single:
                p = Para(i); p.end = i; paras.append(p)
            elif close and stack:
                p = stack.pop(); p.end = i; paras.append(p)
            elif not close:
                p = Para(i)
                p.box = boxes[-1] if boxes else 0
                p.branch = tuple(branches[-1]) if branches else None
                p.where = '표 %d행 %d열' % tuple(rows[-1]) if rows else {'title': '제목', 'ctrTitle': '제목', 'subTitle': '부제'}.get(ph, '')
                if local == 'is':
                    p.where = inline_cell or ''
                stack.append(p)
                key = ''
            i += 1
            continue
        if top is None:
            i += 1
            continue
        if full == names[2] and not single:
            if not close:
                key = attr(tok, 'charPrIDRef') or '' if kind == 'hwpx' else ''
        elif local == 'rPr' and not close:
            j = i if single else skip(i, name)
            if full in ('w:rPr', 'a:rPr', 'rPr'):
                key = ''.join(toks[i:j + 1])
                for rx, new in SAME:
                    key = rx.sub(new, key)
                if full == 'w:rPr' and hides(key, hidden):
                    key = HIDDEN + key
            i = j + 1
            continue
        elif full == names[1]:
            in_t = not close and not single
        elif local == 'fldChar':
            state, label = attr(tok, 'w:fldCharType'), ''
            if state == 'begin':
                fields.append(dict(skip=False, text='', code=''))
            elif state == 'separate' and fields:
                fields[-1]['skip'] = not fields[-1]['code'].strip().upper().startswith('HYPERLINK')
                label = '' if fields[-1]['skip'] else '링크'
            elif state == 'end' and fields:
                f = fields.pop()
                label = (f['text'].strip() if len(f['text']) < 40 else '') or '필드' if f['skip'] else '링크' if f['code'].strip().upper().startswith('HYPERLINK') else ''
            top.gap(label, i)
            top.odd = True
        elif local == 'instrText' and not close:
            j = i if single else skip(i, name)
            if fields:
                fields[-1]['code'] = (fields[-1]['code'] + ''.join(x for x in toks[i:j] if not x.startswith('<')))[:200]
            i = j + 1
            continue
        elif local == 'fldSimple' and not single:
            if not close and not (attr(tok, 'w:instr') or '').strip().upper().startswith('HYPERLINK'):
                j = skip(i, name)
                top.gap(re.sub(r'<[^>]*>', '', ''.join(toks[i:j + 1])) or '필드', i, j)
                top.odd = True
                i = j + 1
                continue
            top.gap('링크', i)
            top.odd = True
        elif local in ('deleteBegin', 'deleteEnd'):
            deleted = local == 'deleteBegin'
            top.gap('삭제 표시', i)
            top.odd = True
        elif local == 'linesegarray' and not close:
            j = i if single else skip(i, name)
            top.layout.append((i, j))
            i = j + 1
            continue
        elif local == 'br':
            j = i if single or close else skip(i, name)              # <a:br><a:rPr/></a:br>
            label = {'page': '쪽 나눔', 'column': '단 나눔'}.get(attr(tok, 'w:type'), '줄바꿈')
            top.gap(label, i, j)
            top.odd = top.odd or label != '줄바꿈'                 # chapters must not run together because a paragraph went
            i = j + 1
            continue
        elif local in OPAQUE and not close:
            j = i if single else skip(i, name)
            if local == 'pPr':
                props = ''.join(toks[i:j + 1])
                m = re.search(r'<w:pStyle\b[^<>]*>', props)
                style = attr(m.group(0), 'w:val') if m else None
                top.style, top.dark, top.odd = (styles or {}).get(style), style in hidden, top.odd or '<w:pageBreakBefore' in props
            elif local not in ('endParaRPr', 'rPh'):
                inner = unescape(re.sub(r'<[^>]*>', '', ''.join(toks[i:j + 1]))).strip()
                top.gap(inner if local in ('fld', 'oMath') and 0 < len(inner) < 40 else LABEL.get(local, ''), i, j)
                top.odd = top.odd or local != 'fld'
            i = j + 1
            continue
        elif local not in PLAIN:
            top.gap(LABEL.get(local, ''), i)
            top.odd = top.odd or local not in ('cr', 'tab', 'lineBreak')
        i += 1
    if stack:
        raise broken
    paras.sort(key=lambda p: p.start)
    return real, paras, lost


def hides(xml, hidden):
    """whether these run properties hide the text, by themselves or through a character style"""
    m = re.search(r'<w:vanish\b[^<>]*>', xml)
    if m:
        return attr(m.group(0), 'w:val') not in ('0', 'false', 'off')
    m = hidden and re.search(r'<w:rStyle\b[^<>]*>', xml)
    return bool(m) and attr(m.group(0), 'w:val') in hidden


# ---------------------------------------------------------------- Office packages

def unpack(path):
    """open the package, unless its table of contents looks like a trap"""
    name = os.path.basename(path)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise Problem('%s 파일을 열 수 없습니다. 암호가 걸렸거나 손상된 파일일 수 있습니다.' % name)
    items = z.infolist()
    odd = next((i.orig_filename for i in items if re.search(r'^[/\\]|^[A-Za-z]:|(?:^|[/\\])\.\.(?:[/\\]|$)', i.orig_filename)), None)
    size, why = sum(i.file_size for i in items), None
    if odd is not None:
        why = Problem('%s: 폴더 밖을 가리키는 이름이 들어 있어 열지 않습니다(%r).' % (name, odd[:80]))
    elif len(items) > MAX_FILES or size > max(MAX_ALL, 3 * os.path.getsize(path)):
        why = too_big(name, '풀면 파일 %d개, %d MB' % (len(items), size >> 20))
    elif len({i.filename for i in items}) < len(items):            # programs do not agree on which of the two counts
        why = Problem('%s: 같은 이름의 파일이 두 번 들어 있습니다. 원본 프로그램에서 열어 새로 저장한 파일을 주십시오.' % name)
    elif any(i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in items):      # the others are unpacked whole, whatever we ask for
        why = Problem('%s: 문서 파일이 쓰지 않는 방식으로 압축되어 있어 열지 않습니다. 원본 프로그램에서 새로 저장한 파일을 주십시오.' % name)
    if why:
        z.close()
        raise why
    z.looked, z.used, z.drawings = set(), [0, 0], {}
    return z


def has(z, name):
    return name in z.NameToInfo


def read_raw(z, name):
    """The size in the table of contents is only a claim, so reading stops at the limit as well."""
    if z.getinfo(name).file_size <= MAX_TEXT:
        with z.open(name) as f:
            data = f.read(MAX_TEXT + 1)
        if len(data) <= MAX_TEXT:
            return data.decode('utf-8-sig')
    raise too_big(name, '%d MB 넘음' % (MAX_TEXT >> 20))


def read(z, name):
    """for looking things up: with the usual prefixes. All that is looked up has one limit as well."""
    xml = read_raw(z, name)
    if name not in z.looked:
        z.looked.add(name)
        z.used = [z.used[0] + len(xml), z.used[1] + xml.count('<')]
        if z.used[0] > 4 * MAX_TEXT or z.used[1] > 2 * MAX_TAGS:
            raise too_big(os.path.basename(z.filename), '%d MB, 태그 %d개' % (z.used[0] >> 20, z.used[1]))
    usual = renamer(xml)
    return re.sub(r'<[^<>]*>', lambda m: usual(m.group()), xml) if usual else xml


def crc(z, name):
    with z.open(name) as f:
        value = 0
        for block in iter(lambda: f.read(1 << 20), b''):
            value = zlib.crc32(block, value)
    return value


def rels(z, part):
    d, b = posixpath.split(part)
    name = posixpath.join(d, '_rels', b + '.rels')
    out = {}
    if has(z, name):
        for m in re.finditer(r'<(?:\w+:)?Relationship\b[^<>]*>', read(z, name)):      # no XML parser on untrusted files
            target = attr(m.group(0), 'Target') or ''
            full = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(d, target))
            out[attr(m.group(0), 'Id')] = ((attr(m.group(0), 'Type') or '').rsplit('/', 1)[-1], full)
    return out


def main_part(z, ext):
    """The part that Office opens. Its name is only a habit, the package says which one it is."""
    usual = {'.docx': 'word/document.xml', '.pptx': 'ppt/presentation.xml', '.xlsx': 'xl/workbook.xml', '.hwpx': 'Contents/section0.xml'}[ext]
    for name in [full for typ, full in rels(z, '').values() if typ == 'officeDocument'] + [usual]:
        if has(z, name):
            return name
    raise Problem('%s 파일의 본문을 찾지 못했습니다. 암호가 걸렸거나 손상된 파일일 수 있습니다.' % ext)


def related(z, typ, usual):
    return next((full for t, full in rels(z, z.main).values() if t == typ and has(z, full)), usual)


def drawn(xml):
    """whether a slide layout holds Korean of its own, not only the prompts of its placeholders"""
    shapes = [s.split('</p:sp>')[0] for s in xml.split('<p:sp>')[1:]]
    return any('<p:ph' not in s and korean(re.sub(r'<[^<>]*>', '', s)) for s in shapes)


def parts_of(z, ext):
    """[(part, label)] in reading order, and warnings."""
    names, warn, out, main = z.namelist(), [], [], z.main
    if any(re.match(r'(?i)_xmlsignatures/|META-INF/[^/]*signature', n) for n in names):
        warn.append('전자 서명이 든 문서입니다. 글을 고쳐 저장하면 서명이 깨지므로 다시 서명해야 합니다.')
    if ext == '.docx':
        label = {'header': '머리글', 'footer': '바닥글', 'footnotes': '각주', 'endnotes': '미주'}
        more = {n: label[m.group(1)] for n in names for m in [re.match(r'word/(header|footer|footnotes|endnotes)\d*\.xml$', n)] if m}
        more.update({full: label[typ] for typ, full in rels(z, main).values() if typ in label and has(z, full)})
        out = [(main, '본문')] + [(n, more[n]) for n in sorted(more, key=natural) if n != main]
        body = read(z, main)
        if re.search(r'<w:(ins|del|moveFrom|moveTo)\b', body):
            warn.append('변경 추적이 남은 문서입니다. 추가·삭제 표시의 경계는 그대로 두며, 지운 글은 보여 주지 않습니다.')
        if '<w:fldChar' in body or '<w:fldSimple' in body:
            warn.append('목차, 상호 참조, 그림 번호는 Word가 만드는 글이라 ⟨ ⟩로만 보입니다. 제목을 고쳤으면 Word에서 필드를 새로 고쳐야 합니다.')
        rest = 'charts|diagrams|comments'
    elif ext == '.hwpx':
        out = [(p, '구역 %d' % (k + 1)) for k, p in enumerate(sorted((n for n in names if re.match(r'Contents/section\d+\.xml$', n)), key=natural))]
        out += [(p, '바탕쪽') for p in sorted((n for n in names if re.match(r'Contents/masterpage\d+\.xml$', n)), key=natural)]
        if any(re.search(r'<hp:(?:delete|insert)Begin', read(z, p)) for p, _ in out):
            warn.append('변경 추적이 남은 문서입니다. 지운 글은 보여 주지 않습니다.')
        rest = 'Chart'
    elif ext == '.pptx':
        r, order, seen, behind = rels(z, main), {}, set(), {}      # each part once, however often it is named
        for m in re.finditer(r'<p:sldId\b[^<>]*>', read(z, main)):
            part = r.get(attr(m.group(0), 'r:id'), ('', ''))[1]
            if has(z, part):
                order[part] = 1
        if not order and any(n.startswith('ppt/slides/slide') for n in names):
            warn.append('슬라이드 순서를 읽지 못해 읽지 못한 글이 있습니다. 원본 프로그램에서 확인해야 합니다.')
        for k, part in enumerate(order, 1):
            head = '슬라이드 %d%s' % (k, '(숨김)' if re.search(r'<p:sld\b[^<>]*\sshow="0"', read(z, part)[:3000]) else '')
            out.append((part, head))
            links = {i: (typ, full) for i, (typ, full) in rels(z, part).items() if has(z, full)}
            for typ, target in links.values():
                if target in seen or typ not in ('notesSlide', 'chart', 'diagramData', 'slideLayout'):
                    continue
                seen.add(target)
                if typ == 'slideLayout':
                    behind.update({n: 1 for n in [target] + [full for t, full in rels(z, target).values() if t == 'slideMaster' and has(z, full)]})
                    continue
                out.append((target, head + {'notesSlide': ' 발표자 노트', 'chart': ' 차트', 'diagramData': ' 도해'}[typ]))
                if typ == 'chart':
                    warn.append('차트의 항목 이름과 범례는 차트 데이터에 있어 고치지 않습니다(%s).' % head)
                elif typ == 'diagramData':                         # the data names the picture that PowerPoint shows for it
                    m = re.search(r'<(?:\w+:)?dataModelExt\b[^<>]*>', read(z, target))
                    z.drawings[target] = links.get(attr(m.group(0), 'relId') if m else None, ('', None))[1]
            z.drawings.update({full: None for typ, full in links.values() if typ == 'diagramDrawing'})      # spoken for: no name may claim it
        if any(drawn(read(z, n)) for n in behind):
            warn.append('슬라이드 레이아웃이나 마스터에 직접 쓴 글은 읽지 않았습니다. 원본 프로그램에서 확인해야 합니다.')
        rest = 'comments'
    else:
        sst, paper = related(z, 'sharedStrings', 'xl/sharedStrings.xml'), False
        out = [(sst, '칸')] if has(z, sst) else []
        for p, _ in sheets(z):
            xml = read(z, p)
            if re.search(r'<(?:\w+:)?is>|inlineStr', xml):
                out.append((p, '칸'))
            paper = paper or any(korean(t) for t in re.findall(r'<(?:\w+:)?(?:odd|even|first)(?:Header|Footer)>([^<]*)<', xml))
        dark = [(attr(m.group(0), 'name') or '')[:31] for m in re.finditer(r'<(?:\w+:)?sheet\b[^<>]*>', read(z, main)) if attr(m.group(0), 'state') in ('hidden', 'veryHidden')]
        if dark:
            warn.append('숨긴 시트가 있습니다(%s). 밖으로 보내기 전에 남겨도 되는지 확인해야 합니다.' % ', '.join(dark[:10]))
        if paper:
            warn.append('인쇄할 때 찍히는 머리글과 바닥글은 읽지 않았습니다. 원본 프로그램에서 확인해야 합니다.')
        rest = 'charts|comments|drawings'
    unread = sorted({m.group(1) for n in names for m in [re.search(r'/(%s)' % rest, n, re.I)] if m and n.endswith('.xml') and korean(read(z, n))})
    if unread:
        warn.append('차트, 도해, 메모, 도형 안의 글은 읽지 않았습니다(%s).' % ', '.join(unread))
    return out, warn


def sheets(z):
    """[(part, title)], each part once; Excel allows 31 letters in a title"""
    r, out = rels(z, z.main), {}
    for m in re.finditer(r'<(?:\w+:)?sheet\b[^<>]*>', read(z, z.main)):
        part = r.get(attr(m.group(0), 'r:id'), ('', ''))[1]
        if has(z, part):
            out.setdefault(part, (attr(m.group(0), 'name') or '')[:40])
    return list(out.items())


SHARED = re.compile(r'<(?:\w+:)?c\b(?=[^<>]*?\st\s*=\s*["\']s["\'])([^<>]*)>\s*<(?:\w+:)?v\b[^<>]*>([^<]*)')      # a cell that shows a shared string


def plain_cell(s):
    """a cell or column name as the formulas know it: Excel writes a line break in an attribute as _x000a_"""
    return re.sub(r'_x([0-9A-Fa-f]{4})_', lambda m: chr(int(m.group(1), 16)), s or '').replace('\r\n', '\n').strip()


def fits(pattern, text):
    """whether COUNTIF and SEARCH find the pattern in the cell, both in small letters; ? is taken for any stretch, like *"""
    parts, at = re.split(r'[*?]+', pattern), 0
    for p in parts:
        at = text.find(p, at) + len(p)
        if at < len(p):
            return False
    return text.startswith(parts[0]) and text.endswith(parts[-1])


def workbook_facts(z):
    """{shared string: [how many cells show it, the first three]}; texts that must stay as they are, because formulas, tables or drop-downs use them;
    patterns that a cell must go on matching; whether there are formulas"""
    where, locked, words, formulas = {}, {}, {}, False
    for part, title in sheets(z):
        xml = read(z, part)
        for m in SHARED.finditer(xml):
            n, at = m.group(2).strip(), (attr(m.group(1), 'r') or '')[:20]
            if len(n) > 9:
                raise Problem('%s 시트의 %s 칸이 가리키는 글의 번호가 잘못되었습니다. 손상된 파일일 수 있습니다.' % (title, at))
            if n.isdecimal():
                cells = where.setdefault(int(n), [0, []])
                cells[0] += 1
                if cells[0] < 4:
                    cells[1].append('%s!%s' % (title, at))
        for tagname, why in (('f', '수식'), ('formula1', '드롭다운'), ('formula', '조건부 서식')):
            for f in re.findall(r'<(?:\w+:)?%s\b[^<>]*>([^<]*)</' % tagname, xml):
                formulas, f = formulas or tagname == 'f', unescape(f)
                quoted = re.findall(r'"([^"]*)"', f)
                for s in quoted:
                    for one in [s] + s.split(','):
                        locked.setdefault(one.strip(), why)
                part_of = re.findall(r'(?i)(?:SEARCH|FIND)B?\s*\(\s*"([^"]*)"|"\*"\s*&\s*"([^"]*)"|(?:LEFT|RIGHT|MID)B?\s*\([^()]*\)\s*=\s*"([^"]*)"', f)
                for s in [s for s in quoted if re.search('[*?]', s)] + ['*%s*' % ''.join(t) for t in part_of]:
                    if len(words) < 50 and len(s) < 256 and re.search(r'[가-힣]|\w\w', s):
                        words.setdefault(s.lower(), (s.strip('*'), why))
    for n in z.namelist():
        if re.match(r'xl/tables/[^/]+\.xml$', n):
            for m in re.finditer(r'<(?:\w+:)?tableColumn\b[^<>]*>', read(z, n)):
                locked.setdefault(plain_cell(attr(m.group(0), 'name')), '표의 열 이름')
        elif re.match(r'xl/pivotCache/[^/]+\.xml$', n):
            for m in re.finditer(r'<(?:\w+:)?(?:cacheField|s)\b[^<>]*>', read(z, n)):
                locked.setdefault(plain_cell(attr(m.group(0), 'name') or attr(m.group(0), 'v')), '피벗')
    return where, {k: v for k, v in locked.items() if k}, words, formulas


def word_styles(z):
    """{style id: name}, and the ids of styles that hide their text"""
    names, base, dark, cur = {}, {}, set(), None
    part = related(z, 'styles', 'word/styles.xml')
    for tok in re.findall(r'<w:(?:style|name|basedOn|vanish)\b[^<>]*>', read(z, part)) if has(z, part) else []:
        what = tag(tok)[0]
        if what == 'w:style':
            cur = attr(tok, 'w:styleId')
            names[cur] = ''
        elif what == 'w:name':
            names[cur] = attr(tok, 'w:val') or ''
        elif what == 'w:basedOn':
            base[cur] = attr(tok, 'w:val')
        elif hides(tok, ()):
            dark.add(cur)

    def inherits(s):
        for _ in range(20):
            if s in dark:
                return True
            s = base.get(s)
    return names, {s for s in names if s is not None and inherits(s)}


class Office:
    def __init__(self, path):
        self.path, self.ext, self.z = path, kind_of(path), unpack(path)
        z, self.scans, self.paras, self.twin, self.effects, self.used = self.z, {}, {}, {}, {}, collections.Counter()
        z.main = main_part(z, self.ext)
        self.parts, self.warnings = parts_of(z, self.ext)
        cell, self.locked, self.words, self.formulas = workbook_facts(z) if self.ext == '.xlsx' else ({}, {}, {}, False)
        if self.formulas:
            self.warnings.append('수식이 있는 통합 문서입니다. 수식·표·드롭다운이 쓰는 글자는 잠겨 있습니다.')
        styles, hidden = word_styles(z) if self.ext == '.docx' else ({}, set())
        titles = dict(sheets(z)) if self.ext == '.xlsx' else {}
        self.segments, self.others, missed, dark = [], [], [], 0
        for part, label in self.parts:
            if part in self.scans:
                continue
            paras, lost = self.scan(part, styles, hidden)
            if lost:
                missed.append(label)
            title = titles.get(part, '')
            firsts = collections.defaultdict(list)
            for p in paras:
                if p.branch and p.branch[1] == 'Choice' and p.runs:
                    firsts[p.branch[0]].append(p)
            used = collections.Counter()
            for n, p in enumerate(paras):
                sid = '%s#%d' % (part, n)
                self.paras[sid] = p
                if p.branch and p.branch[1] == 'Fallback' and p.runs:       # older-format copy of a text box
                    k = used[p.branch[0]]
                    used[p.branch[0]] += 1
                    same = firsts[p.branch[0]]
                    if k < len(same) and same[k].text() == p.text():
                        self.twin.setdefault(id(same[k]), []).append((part, p))
                        continue
                text = p.text()
                if not text.strip():
                    continue
                if self.ext == '.xlsx':
                    count, c = (1, ['%s!%s' % (title, p.where)]) if p.where else cell.get(n, (0, []))
                    where = ', '.join(c) + (' 외 %d칸' % (count - 3) if count > 3 else '') if c else '쓰는 칸 없음'
                else:
                    spot = '제목' if p.style and re.match(r'(?i)(heading|title|제목|개요)', p.style) else p.where
                    where = label + (' · ' + spot if spot else '')
                marks, seen = p.hidden(), sum(1 for t in p.texts() if t.strip())
                if any(marks):
                    dark += 1
                    if sum(marks) == seen:                              # all of it: say so once, not at every run
                        where, marks = where + ' · 숨김', ()
                seg = dict(id=sid, where=where, runs=p.texts())
                if len(p.runs) > 1 or any(p.labels(k) for k in range(len(p.gaps))):
                    seg['view'] = p.view(marks)
                if self.locked and plain_cell(text) in self.locked:
                    seg['locked'] = self.locked[plain_cell(text)]
                small = text.lower() if self.words else ''
                keep = [word for w, (word, _) in self.words.items() if fits(w, small)]
                if keep and 'locked' not in seg:
                    seg['keep'] = keep
                (self.segments if HANGUL.search(text) else self.others).append(seg if HANGUL.search(text) else dict(where=where, text=text))
        if dark:
            self.warnings.append('Word 화면에 보이지 않는 숨긴 글이 %d곳 있습니다. "숨김"으로 표시했습니다. 밖으로 보내기 전에 남겨도 되는 글인지 확인해야 합니다.' % dark)
        if missed:
            self.warnings.append('읽지 못한 글이 있습니다(%s%s). 이 도구가 모르는 구조이므로 원본 프로그램에서 직접 확인해야 합니다.' % (', '.join(missed[:5]), ' 등 %d곳' % len(missed) if missed[5:] else ''))
        if self.ext == '.pptx':
            self.pair_smartart()
        self.known = {s['id']: s for s in self.segments}

    def scan(self, part, styles=None, hidden=()):
        """cut one part into paragraphs, within what the whole file may use"""
        xml, used = read_raw(self.z, part), self.used
        used['text'] += len(xml)
        used['tags'] += xml.count('<')
        if used['text'] > MAX_TEXT or used['tags'] > MAX_TAGS:
            raise too_big(os.path.basename(self.path), '글 %d MB, 태그 %d개' % (used['text'] >> 20, used['tags']))
        toks, paras, lost = scan(xml, self.ext[1:], part, styles, hidden, MAX_PARAS - used['paras'])
        used['paras'] += len(paras)
        self.scans[part] = toks, paras
        return paras, lost

    def pair_smartart(self):
        """PowerPoint shows SmartArt from a cached drawing: pair the k-th equal text of the data with the k-th of the drawing."""
        for part, twin in list(self.z.drawings.items()):
            guess = re.sub(r'/data(\d*\.xml)$', r'/drawing\1', part)
            if not twin and guess != part and guess not in self.z.drawings:      # a file that does not say: the numbers usually agree
                twin = guess
            if part not in self.scans or not twin or not has(self.z, twin) or twin in self.scans:
                continue
            pool = collections.defaultdict(collections.deque)
            for p in self.scan(twin)[0]:
                pool[p.text()].append(p)
            for p in self.scans[part][1]:
                if p.text().strip():
                    if pool[p.text()]:
                        self.twin.setdefault(id(p), []).append((twin, pool[p.text()].popleft()))
                    elif HANGUL.search(p.text()):
                        self.warnings.append('도해의 "%s"는 화면용 그림에서 짝을 찾지 못했습니다. 고치면 PowerPoint에서 확인해야 합니다.' % p.text()[:20])

    def properties(self):
        if not has(self.z, 'docProps/core.xml'):
            return {}
        xml = read(self.z, 'docProps/core.xml')
        out = {}
        for tagname, label in (('creator', '만든 이'), ('lastModifiedBy', '마지막 수정'), ('title', '제목'), ('subject', '주제'), ('description', '설명'), ('keywords', '키워드')):
            m = re.search(r'<\w+:%s\b[^<>]*>([^<]+)<' % tagname, xml)
            if m and m.group(1).strip():
                out[label] = unescape(m.group(1).strip())
        return out

    def apply(self, edits, out, force=False):
        todo, gone, copies = {}, collections.defaultdict(list), set()
        for sid, new in edits.items():
            if sid not in self.known:
                raise Problem('문서에 없는 id입니다: ' + sid)
            seg, p = self.known[sid], self.paras[sid]
            new = check_runs(sid, new, seg['runs'], office=True, breaks=self.ext == '.xlsx')
            if new is None or new != seg['runs']:
                old = ''.join(seg['runs'])
                if 'locked' in seg:
                    raise Problem('%s "%s"은(는) %s에 쓰이는 글자라 고칠 수 없습니다.' % (sid, old[:20], seg['locked']))
                if new is None:
                    self.deletable(sid, p)
                    gone[sid.rsplit('#', 1)[0]].append(p)
                    for where, q in self.twin.get(id(p), []):
                        gone[where].append(q)
                        copies.add(id(q))
                for w, (word, why) in self.words.items():
                    had = fits(w, old.lower())
                    if had != fits(w, ''.join(new).lower()):
                        raise Problem('%s: %s이 "%s"라는 말을 찾습니다. 고친 글에도 그 말이 %s 합니다.' % (sid, why, word[:40], '있어야' if had else '없어야'))
                todo[sid] = new
        for where, paras in gone.items():                          # together they may leave a cell, a shape or the place between two tables empty
            for q in self.stranded(where, paras):
                if id(q) not in copies:
                    raise Problem('%s 문단까지 지우면 그 칸이나 자리에 문단이 하나도 남지 않습니다. 하나는 빈 글("")로 두십시오.' %
                                  next(s for s in todo if self.paras[s] is q))
                copies.discard(id(q))                              # a copy with another build is emptied instead
        touched = set()
        for sid, new in todo.items():
            part, p = sid.rsplit('#', 1)[0], self.paras[sid]
            for where, q in [(part, p)] + self.twin.get(id(p), []):
                touched.add(where)
                toks = self.scans[where][0]
                if new is None:
                    if q is p or id(q) in copies:
                        for k in range(q.start, q.end + 1):
                            toks[k] = ''
                        continue
                    self.write(toks, q, [''] * len(q.runs))
                elif len(q.runs) == len(new):
                    self.write(toks, q, new)
                elif q.runs:                                       # same words, different pieces: keep the first formatting
                    self.write(toks, q, [''.join(new)] + [''] * (len(q.runs) - 1))
        data = {part: ''.join(self.scans[part][0]).encode('utf-8') for part in touched}
        if touched and self.formulas:                              # formula cells keep old results until Excel recalculates
            wb = read_raw(self.z, self.z.main)
            wb = re.sub(r'\sfullCalcOnLoad="[^"]*"', '', wb)
            wb = re.sub(r'<((?:\w+:)?calcPr)\b', r'<\1 fullCalcOnLoad="1"', wb, count=1)
            data[self.z.main] = wb.encode('utf-8')
        with saving(out, force) as f, zipfile.ZipFile(f, 'w') as zo:
            for item in self.z.infolist():
                new = copy.copy(item)                              # writing changes the record
                if item.filename in data:
                    zo.writestr(new, data[item.filename], compress_type=item.compress_type)
                else:
                    with self.z.open(item) as src, zo.open(new, 'w') as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
        return len(todo)

    def deletable(self, sid, p):
        part = sid.rsplit('#', 1)[0]
        toks = self.scans[part][0]
        if self.ext in ('.xlsx', '.hwpx') or p.odd or 'sectPr' in ''.join(toks[p.start:p.end + 1]):
            raise Problem('%s 문단은 통째로 지울 수 없습니다. 빈 글("")로 두십시오.' % sid)
        moving = self.moving(part) if self.ext == '.pptx' else ()
        if moving and next((attr(toks[k], 'id') for k in range(p.start, -1, -1) if re.match(r'<(?:[\w.-]+:)?cNvPr\b', toks[k])), None) in moving:
            raise Problem('%s: 문단마다 애니메이션이 걸린 상자라 문단을 통째로 지울 수 없습니다. 빈 글("")로 두십시오.' % sid)

    def moving(self, part):
        """the shapes whose paragraphs appear one by one: the effects know them by their number"""
        if part not in self.effects:
            shape, self.effects[part] = None, set()
            for t in self.scans[part][0]:
                m = re.match(r'<(?:[\w.-]+:)?(spTgt|pRg)\b', t)
                if m and m.group(1) == 'pRg':
                    self.effects[part].add(shape)
                elif m:
                    shape = attr(t, 'spid')
        return self.effects[part]

    def stranded(self, part, paras):
        """those that cannot be deleted together: each unbroken row of them needs a paragraph that stays right before or after it"""
        toks, out, row = self.scans[part][0], [], []
        paras = sorted(paras, key=lambda p: p.start)
        for p, after in zip(paras, paras[1:] + [None]):
            row.append(p)
            k = next((k for k in range(p.end + 1, len(toks)) if toks[k].strip()), -1)
            if after and k == after.start:
                continue
            j = next((j for j in range(row[0].start - 1, -1, -1) if toks[j].strip()), 0)
            name, here, prev = (tag(toks[x]) or ('', True) for x in (p.start, k, j))
            if not (here[0] == name[0] and not here[1] or prev[0] == name[0] and (prev[1] or prev[2])):
                out += row
            row = []
        return out

    def write(self, toks, p, new):
        full = max([k + 1 for k, text in enumerate(new) if text] or [0])
        firm = max([k for k in range(len(p.gaps)) if set(p.labels(k)) - UNSEEN] or [0])      # a field or picture still stands on the line here
        for k, (run, text) in enumerate(zip(p.runs, new)):
            for j, (i, _) in enumerate(run):
                toks[i] = esc(text) if j == 0 else ''
            i = run[0][0]
            if text != text.strip() and self.ext in ('.docx', '.xlsx') and re.match(r'<([\w.-]+:)?t[\s>]', toks[i - 1]) and 'xml:space' not in toks[i - 1]:
                toks[i - 1] = toks[i - 1][:-1] + ' xml:space="preserve">'
            if k >= max(full, firm, 1) and ''.join(t for _, t in run) and p.labels(k) == ['줄바꿈']:
                for label, a, b in p.gaps[k]:                      # an emptied last line takes its line break with it
                    toks[a:b + 1] = [''] * (b + 1 - a) if label else toks[a:b + 1]
        for a, b in p.layout:                                      # Hangul lays the paragraph out again without this cache
            for x in range(a, b + 1):
                toks[x] = ''


def check_runs(sid, new, old, office, breaks=False):
    if new is None:
        return None
    if isinstance(new, dict):
        new = new.get('runs')
    new = [new] if isinstance(new, str) else new
    if not isinstance(new, list) or not all(isinstance(x, str) for x in new):
        raise Problem('%s: 고친 글은 글자 목록이어야 합니다. 예: ["앞", "뒤"]' % sid)
    if len(new) != len(old):
        raise Problem('%s: 원문은 %d조각인데 %d조각을 받았습니다. 조각 수는 같아야 합니다.' % (sid, len(old), len(new)))
    if any(re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]' + ('|[\r\t]' if breaks and '\n' in b else '|[\n\r\t]' if office else ''), a) and a != b for a, b in zip(new, old)):
        raise Problem('%s: 줄바꿈이나 제어 문자는 글에 넣을 수 없습니다.' % sid)
    return new


def taken(path):
    return Problem('이미 있는 파일입니다. 덮어쓰려면 --force를 붙이십시오: ' + path)


@contextlib.contextmanager
def saving(path, force=False):
    """write beside the target under a name nobody uses, then swap; a failure leaves nothing behind"""
    tmp, mine = os.path.join(os.path.dirname(os.path.abspath(path)), '.doctext-%s.tmp' % secrets.token_hex(8)), []
    try:
        with open(tmp, 'xb') as f:
            mine.append(tmp)
            yield f
        try:                                                       # another program may have made the file while we worked
            if not force and os.name == 'nt':
                os.rename(tmp, path)                               # refuses a file that is there
            else:
                if not force:
                    open(path, 'xb').close()
                    mine.append(path)
                os.replace(tmp, path)
        except FileExistsError:
            raise taken(path)
        mine.clear()
    finally:
        for p in mine:
            if os.path.exists(p):
                os.remove(p)


def save(path, data, force=False):
    with saving(path, force) as f:
        f.write(data)


# ---------------------------------------------------------------- html

BLOCK = set('address article aside blockquote body button caption center dd details dialog div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 '
            'head header hr html label legend li main nav ol optgroup option p section select summary table tbody td text textarea tfoot th thead title tr ul '
            'desc tspan-block video audio iframe'.split())
FIXED = {'code', 'kbd', 'samp', 'var'}
ATTRS = ['alt', 'title', 'aria-label', 'placeholder', 'content', 'value']
HTML_ATTR = re.compile(r'(?<=[\s"\'/])([^\s=<>"\'/]+)\s*=\s*("[^"]*"|\'[^\']*\'|[^\s"\'>]+)')


def html_attrs(tok):
    """{name: (start, end, value)} of an opening tag"""
    out = {}
    for m in HTML_ATTR.finditer(tok) if '=' in tok else ():
        raw = m.group(2)
        out.setdefault(m.group(1).lower(), (m.start(2), m.end(2), unescape(raw[1:-1] if raw[0] in '"\'' else raw)))
    return out


def squeeze(s):
    return re.sub(r'[ \t\r\n\f]+', ' ', unescape(s))


class Html:
    def __init__(self, path):
        self.path, self.warnings = path, []
        self.text, self.enc = read_text(path)
        self.toks = cut(self.text, HTML, os.path.basename(path), MAX_TAGS // 3)
        self.segments, self.others, self.spots, self.marks, self.all = [], [], {}, collections.defaultdict(list), []
        cur, gaps, block, fixed, buf, inside, skipped = [], [[]], 'body', None, '', 0, {}

        def flush():
            nonlocal cur, gaps
            runs = [''.join(t) for _, t in cur]
            full = ''.join(''.join(t for _, t in g) + r for g, r in zip(gaps, runs + ['']))      # with the code in it, for check
            if ''.join(runs).strip():
                sid = 'n%d' % cur[0][0][0]
                self.spots[sid] = [idx for idx, _ in cur]
                seg = dict(id=sid, where=block, runs=runs)
                if len(cur) > 1 or any(gaps):
                    marks = ['⟨%s⟩' % ' '.join(l for l, _ in g) if g else '' for g in gaps]
                    seg['view'] = ''.join((marks[k] or ('│' if k else '')) + t for k, t in enumerate(runs)) + marks[-1]
                self.keep(seg, full)
            elif full.strip():
                self.all.append((block, full))
                self.others.append(dict(where=block, text=full))
            cur, gaps = [], [[]]

        joined = False
        for i, tok in enumerate(self.toks):
            t = tag(tok) if not tok.startswith('<!') else None
            if t is None or tok == '<':
                if tok.startswith('<') and tok != '<':
                    continue                                       # comment, declaration
                if fixed:
                    buf += squeeze(tok)
                elif tok.strip() or (cur and tok):
                    if joined and cur:                             # "3 < 5": pieces of one text
                        cur[-1][0].append(i)
                        cur[-1][1].append(squeeze(tok))
                    elif tok.strip():
                        cur.append(([i], [squeeze(tok)]))
                        gaps.append([])
                    else:
                        gaps[-1].append(('빈칸', ' '))
                    joined = True
                continue
            joined = False
            name, close = t[0].lower(), t[1]
            if fixed:
                if name == 'div' and (inside or not close):        # colored code is sometimes built from these
                    inside += -1 if close else 1
                    continue
                if name not in BLOCK and not (close and name == fixed):
                    continue
                gaps[-1].append((buf.strip() or fixed, buf))       # closed, or never closed: then the paragraph ends it
                fixed, buf, inside = None, '', 0
                if name not in BLOCK:
                    continue
            if name in ('script', 'style', 'template', 'noscript', 'math', 'pre') and not close:      # one token holds all that is in it
                if name in ('pre', 'template', 'noscript'):
                    flush()
                if name not in ('script', 'style') and HANGUL.search(tok):
                    skipped[name] = 1
                continue
            given = html_attrs(tok) if not close else {}
            for a in ATTRS if given else ():
                v = given.get(a)
                if v and v[2].strip() and (a != 'content' or name == 'meta') and \
                        (a != 'value' or (name == 'input' and given.get('type', ('', '', ''))[2].lower() in ('submit', 'button', 'reset'))):
                    self.marks[i].append(v[:2])
                    self.keep(dict(id='n%d@%s' % (i, a), where='%s 속성 %s' % (name, a), runs=[v[2]]), v[2])
            if name in FIXED and not close:
                fixed, buf = name, ''
            elif name == 'br':
                gaps[-1].append(('줄바꿈', ' '))
            elif name in ('img', 'svg', 'input') and not close:
                gaps[-1].append(('그림' if name != 'input' else '입력칸', ''))
            elif name in BLOCK:
                flush()
                if len(self.all) > MAX_PARAS:
                    raise too_big(os.path.basename(path), '문단 %d개 넘음' % MAX_PARAS)
                if not close:
                    block = name
        if fixed:
            gaps[-1].append((buf.strip() or fixed, buf))
        flush()
        if skipped:
            self.warnings.append('<%s> 안의 글은 읽지 않았습니다. 원본에서 확인해야 합니다.' % '>, <'.join(skipped))
        self.known = {s['id']: s for s in self.segments}

    def keep(self, seg, full):
        self.all.append((seg['where'], full))
        if HANGUL.search(''.join(seg['runs'])):
            self.segments.append(seg)
        elif '@' not in seg['id']:
            self.others.append(dict(where=seg['where'], text=''.join(seg['runs'])))

    def properties(self):
        return {}

    def apply(self, edits, out, force=False):
        toks, n = list(self.toks), 0
        for sid, new in edits.items():
            if sid not in self.known:
                raise Problem('문서에 없는 id입니다: ' + sid)
            old = self.known[sid]['runs']
            new = check_runs(sid, new, old, office=False)
            if new is None:
                raise Problem('%s: html 문단은 통째로 지울 수 없습니다. 빈 글("")로 두십시오.' % sid)
            if new == old:
                continue
            n += 1
            if '@' in sid:
                i, a = sid[1:].split('@')
                s, e, _ = html_attrs(toks[int(i)])[a]
                toks[int(i)] = toks[int(i)][:s] + '"' + esc(new[0]).replace('"', '&quot;') + '"' + toks[int(i)][e:]
                continue
            for idx, was, now in zip(self.spots[sid], old, new):
                if was == now:
                    continue
                raw = ''.join(toks[k] for k in idx)
                lead, tail = raw[:len(raw) - len(raw.lstrip())], raw[len(raw.rstrip()):]
                body = esc(now).replace('\xa0', '&nbsp;')
                if '\n' in lead:
                    body = lead + body.lstrip(' ')
                if '\n' in tail:
                    body = body.rstrip(' ') + tail
                for k in idx:
                    toks[k] = ''
                toks[idx[0]] = body
        save(out, ''.join(toks).encode(self.enc, 'xmlcharrefreplace'), force)
        return n


def read_text(path):
    if os.path.getsize(path) > MAX_TEXT:
        raise too_big(os.path.basename(path), '%d MB 넘음' % (MAX_TEXT >> 20))
    with open(path, 'rb') as f:
        raw = f.read()
    marked = 'utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig' if raw[:3] == b'\xef\xbb\xbf' else None
    for enc in [marked] if marked else ['utf-8', 'cp949']:         # never utf-16 without its mark: almost any bytes pass for it
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError as e:
            if enc[:5] == 'utf-8' and len(HANGUL.findall(raw.decode('utf-8', 'ignore'))) > raw.decode('utf-8', 'replace').count('\ufffd'):
                raise Problem('%s: UTF-8로 쓴 글인데 %d번째 줄에 깨진 글자가 있습니다. 편집기에서 그 글자를 고쳐 다시 저장한 파일을 주십시오.' %
                              (os.path.basename(path), raw.count(b'\n', 0, e.start) + 1))
    raise Problem('글자 인코딩을 알 수 없습니다: ' + path)


def load(path):
    if not os.path.isfile(path):
        raise Problem('파일이 없습니다: ' + path)
    k = kind_of(path)
    if k in OFFICE:
        return Office(path)
    if k == '.html':
        return Html(path)
    raise Problem('%s 파일은 복사본을 직접 고친 뒤 check로 비교하면 됩니다.' % os.path.splitext(path)[1])


# ---------------------------------------------------------------- check

UNITS = ('개월 개년 개소 개사 개국 개교 개점 개동 %p 퍼센트포인트 퍼센트 포인트 % ％ 배 명 인 건 원 달러 엔 유로 위안 년 월 일 시간 시 분 초 주일 주 회 번 차 쪽 페이지 장 대 곳 종 점 위 등 세 살 톤 평 층 동 호 채 '
         '권 편 줄 칸 단계 항목 자 박 병상 석 마리 그루 상자 km/h km kg cm mm ㎢ ㎡ ㎥ m² m³ m ha g GB TB MB KB kWh MWh kW MW W V GHz MHz kHz Hz ms px ℓ mL ml L ℃ 도 개 '
         '킬로미터 센티미터 밀리미터 제곱미터 세제곱미터 미터 킬로그램 밀리그램 그램 밀리리터 리터 갤런 헥타르 인치 피트 마일 파운드 킬로와트시 킬로와트 메가와트 와트 볼트 테라바이트 기가바이트 메가바이트 킬로바이트 바이트').split()
COUNTER = {'번': '회', '차례': '회', '달': '개월', '가지': '개', '사람': '명', '퍼센트포인트': '%p', '퍼센트': '%', '％': '%', '개소': '곳', '주일': '주', '해': '년', '세': '살', '페이지': '쪽', 'm²': '㎡', 'm³': '㎥', 'ℓ': 'L', 'ml': 'mL',
           **dict(zip('킬로미터 센티미터 밀리미터 제곱미터 세제곱미터 미터 킬로그램 밀리그램 그램 밀리리터 리터 헥타르 킬로와트시 킬로와트 메가와트 와트 볼트 테라바이트 기가바이트 메가바이트 킬로바이트'.split(),
                      'km cm mm ㎡ ㎥ m kg mg g mL L ha kWh kW MW W V TB GB MB KB'.split()))}
# a lost 원, % or 년 changes the fact; a lost counter need not: 세 부서 is 3개 부서
STRICT = {COUNTER.get(u, u) for u in UNITS} - set('개 명 인 건 회 곳 종 점 위 대 쪽 장 권 편 줄 칸 단계 항목 차 등 호 채 동 개사 개국 개교 개점 개동 마리 그루 상자'.split())
TAIL = r'(?![가-힣])|(?=[은는이가을를의에로와과도만나까부마며고라였입씩당간째여내미초]|정도|동안|마다|처럼|보다|하|임|안팎|안에|뿐|쯤|인데|[다인](?![가-힣]))|(?<=[원러%살도점년])(?=대(?:[가를는의로에이다]|(?![가-힣])))'
AFTER = re.compile(TAIL)
NUM = re.compile(r'(?P<sign>[△▲▼+\-−–±$₩€¥])?\s?(?<![A-Za-z0-9.,])(?P<v>\d[\d,]*(?:\.\d+)?)(?P<scale>(?:\s?[십백천만억조])*)'
                 r'(?:(?P<sp>\s?)(?P<u>%s)(?:%s))?' % ('|'.join(re.escape(u) for u in sorted(set(UNITS), key=len, reverse=True)), TAIL))
# numbers written as words: 두 명, 열두 달 / 이틀, 보름 / 삼백만 원, 수십 명. A word counts only before a unit; 한번, 세대, 이사, 만일 and the like do not
WTAIL = TAIL + r'|(?=정|전|후|뒤|치|어치|짜리)'
ONES, TENS = '한 두 세 네 다섯 여섯 일곱 여덟 아홉'.split(), '열 스물 서른 마흔 쉰 예순 일흔 여든 아흔'.split()
NATIVE = dict({t + o: i * 10 + j for i, t in enumerate([''] + TENS) for j, o in enumerate([''] + ONES) if t + o}, 스무=20, 석=3, 넉=4)
NATIVE = {k: (v,) for k, v in NATIVE.items()}
NATIVE.update(한두=(1, 2), 두세=(2, 3), 서너=(3, 4), 너댓=(4, 5), 네댓=(4, 5), 네다섯=(4, 5), 대여섯=(5, 6), 예닐곱=(6, 7), 일고여덟=(7, 8), 여덟아홉=(8, 9), 둘=(2,), 셋=(3,), 넷=(4,))
WORDNUM = re.compile(r'(?<![가-힣])(?!한번|한해|한시(?!간)|한대|한배|한쪽|세대|열대|열주)(?:(%s)\s?(번|달|곳|가지|단계|차례|명|사람|개월|개|배|시간|시|주|해|대|장|건|쪽|살|마리|권|분기)(?:%s)'
                     r'|(%s)(?=\s[가-힣])|(둘|셋|넷|다섯|여섯|일곱|여덟|아홉)(?=[은이을도의과만,.]|로 |$))'      # 세 부서, 가운데 둘은; 한 and 열 are too often something else
                     % ('|'.join(sorted(NATIVE, key=len, reverse=True)), WTAIL, '|'.join(k for k in sorted(NATIVE, key=len, reverse=True) if k not in '한 열 석 넉 쉰 둘 셋 넷'.split())))
DAYS = dict(이틀=2, 사흘=3, 나흘=4, 닷새=5, 엿새=6, 이레=7, 여드레=8, 아흐레=9, 열흘=10, 보름=15, 하루=1, 일주일=1)
DAYWORD = re.compile(r'(?<![가-힣])(?<!하루 )(?:(%s)(?:%s)|(하루)(?=\s?(?:안에|만에|이내|전|후|뒤|간|동안|씩|치|이상|이하)|에?\s(?:\d|[한두세네]\s)|로\s|이?다|입니다|이[며고]))'
                     % ('|'.join(w for w in DAYS if w != '하루'), WTAIL))
# 매월, 달마다, 월 2회 say what 한 달에 says
EVERY = re.compile(r'(?<![가-힣])(?:매(일(?!경제|신문)|주|월|달(?![리려린릴렸])|년)|(날|주|달|해)마다|(?<!\d)(?<!\d )(?:([월연주])당?(?=\s?\d[\d,.]*\s?(?:회|번|차례|시간|일|만|억|원|%|퍼센트|건|명)|\s?[한두세네]\s?(?:번|차례))|(일)(?=\s?\d+\s?(?:회|번|차례))))')
PERIOD = dict(일='일', 날='일', 주='주', 월='개월', 달='개월', 년='년', 연='년', 해='년')
CLOCK = re.compile(r'(?<![\d:])(\d{1,2}):([0-5]\d)(?![\d:])')
SCALE = {'십': 10, '백': 100, '천': 1000, '만': 10 ** 4, '억': 10 ** 8, '조': 10 ** 12}
MONEY = '원 달러 엔 유로 위안'.split()
GROUP = '(?:{0}?천)?(?:{0}?백)?(?:{0}?십)?{0}?'.format('[일이삼사오육칠팔구]')
SINO = re.compile(r'(?<![가-힣A-Za-z\d])(?<!\d )(?!만일|만년|만\s?세|백일장|십분|천명[하한했할]|[일이]만\s(?!원|명|개|년)|(?<=[^\s“‘「『(\[〈·,/])만)(?:일?금\s?)?'
                  r'(?P<some>[수몇](?=[십백천만억조]))?(?=[일이삼사오육칠팔구십백천만억조])(?P<word>(?:(?P<조>{0})조\s?)?(?:(?P<억>{0})억\s?)?(?:(?P<만>{0})만\s?)?(?P<rest>{0})여?\s?)'
                  r'(?P<u>{1}|명|사람|개월|개|년|일|시간|분|건|회|번|대|배|평|톤|장|권|곳|주|퍼센트|미터|가구|세대|마리|쪽|세|차례|점)(?:{2})'.format(GROUP, '|'.join(MONEY), WTAIL))
DATE = re.compile(r'(\d{4})\s?(?:년|[.\-/])\s?(\d{1,2})\s?(?:월|[.\-/])\s?(\d{1,2})(?:일|\.)?(?!\d)')
URL = re.compile(r'https?://[^\s<>")\]]+|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.]+')
CODE = re.compile(r'[A-Za-z][A-Za-z0-9_.+#/&-]*[A-Za-z0-9+#]|[A-Za-z]')
# {what is reported: how it is written}; '' reports the word itself. Two ways to say one thing have one name, so a change between them is no finding
END = r'(?=[에까의부로이,.\s~)]|$)'
DONE = '완료|끝[나났난날내냈낸]|마[쳤친칩쳐]|마치[고면는기]|종료'
WORDS = {
    '부정': {'않·못·없': r'않|(?<![잘연])못|(?<!뿐 )(?<!뿐만 )아[니닌님닙닐]|(?<!끊임)(?<!변함)(?<!아낌)없|불가(?!피)|(?:(?<=지 )|(?<=지[는를도] ))(?:말(?![씀하해])|마[시십세라])|말아야|마십시오|마세요|말 것'
                        r'|(?<![가-힣\d])안 ?[되된됩돼될됨]|(?<![가-힣\d])안 (?=[가-힣]*(?:[다요고면는함음]|지만)(?![가-힣]))|금지|비공개|무제한|불(?:필요|포함|합격|허|참|이행|일치|충분)'
                        r'|미(?:승인|정|확정|완료|지원|포함|납|제출|실시|도입|비)',
             '무료': '무상|무료', '유료': '유상|유료', '': '제외|취소|거부|중단|반려|탈락|무효|불법|위법'},
    '상태': {'완료': DONE, '가능': '(?<!불)가능|(?<!고 할 )수(?:도)? 있(?!을 것으로)',
             '': '예정|계획|검토|추정|예상|전망|기대|목표|잠정|협의|논의|확정|진행 ?중|보류|필요|필수|의무|권장|노력|보장|약속|시범|추진|합의|결정|베타'},
    '책임': {'': '사과|사죄|양해|유감|유출|노출|누출|배상|보상|변상|책임[지진질집져]'},
    '당사자': {'': r'(?<![^\s“‘「『(\[〈·,/])[갑을](?=[은는이가을를의에과와도]|[\s”’」』)\]〉·,/(]|$)|(?<=")[갑을](?=")|(?<=\')[갑을](?=\')'
                  r'|(?:발주|수주|수행|주관|참여|수요|공급|시공|시행|운영|제조|판매|구매|고객|협력|용역|위탁|수탁|원청|하청|도급|수급|운송|감리|설계|계약|보험|임대|임차|매도|매수|채권|채무|이용|사용)'
                  r'(?:기관|업체|부서|처|사|자|인)(?:(?![가-힣])|(?=[은는이가을를의에와과도만로들측]))'},
    '이름': {'': r'(?<![가-힣A-Za-z0-9])[가-힣A-Za-z0-9]+(?:팀|본부|사업부|위원회|센터)'
                r'|(?<![가-힣])[가-힣]{2,4}(?= (?:팀장|본부장|부장|과장|차장|대리|대표|이사|실장|소장|교수|박사|위원장|센터장|주임|선임|수석)(?![가-힣]{2}))'},
    '때': {'올해': '올해|금년', '작년': '작년|지난해', '다음 날': '다음 ?날|이튿날|익일|내일', '당일': '당일|오늘(?!날)', '초': '(?:(?<=[달월년해주기연] )|(?<=[월연]))초' + END, '말': '(?:(?<=[달월년해주기연] )|(?<=[월연기]))말' + END,
           '': '오전|오후|[월화수목금토일]요일|주말|평일|상반기|하반기|내년|식전|식후|(?:준공|계약|착공|검수|납품|발행|접수|신청|등록|시행|통지|발송|수령|입금|결제|만료|개시|공고|마감|기준)일(?![정괄시반])'},
    '범위': {'모두': r'모두(?! ?\d)|전부', '이내': r'이내|(?<=[일주월년간달분초틀흘름])\s?안에', '약': r'(?<![가-힣])약(?= ?\d)|대략|안팎|내외|(?<=[명개원건일월년주간분곳회%도점배시])\s?(?:정도|쯤)',
             '만(한정)': r'(?:에|에서|에게|으로|로|까지|부터)만(?![가-힣])|(?<=[가-힣]{2})(?<![지다수백천십몇얼뿐])만(?=을|\s(?!원|명|개|년|건)|$)|에 한[해하정]|에 국한|뿐(?!만|\s?아니)|오직',
             '': r'(?<!그 )이상(?![한하히해])|이하|미만|초과|최대|최소(?!화)|까지|부터|다만|단,|경우|일부(?!터)|각각|만약|국내외|국내|해외|전국|(?<![가-힣])(?:초|분|시간|일|건|인|명|개|대|회|평)당(?![가-힣])'}}
# words that exclude each other: reported only when one of them gives way to another
AGAINST = [dict(전=r'(?<=기 )전|(?:(?<=[\d일월년시분초기말점] )|(?<=[일월년시]))이전|(?<=[일월년주간달] )전' + END, 후=r'이후|(?<![가-힣])[후뒤]' + END),
           dict(증가='늘[어었리렸린릴림고면]|증가|높[아았여였이일임]|올[랐려렸린]|오[르른]|상승|상향|확대|급증|향상', 감소='줄[어었이였인일임고면]|감소|낮[아았추춰췄춘출춤]|떨어(?!져 ?있|진 곳)|하락|하향|축소|급감|절감'),
           dict(넘음='넘[는었을은긴겼어]|초과|웃돌', 미달='가까[운웠이]|육박|미치지 못|못 미[치쳤]|밑돌|미달|미만'), dict(의무='반드시|꼭|필수|의무|무조건', 권장='되도록|가급적|가능하면|가능한 한|면 좋|권장|권합'),
           dict(시작='시작|착수|개시', 완료=DONE), dict(접수='접수', 승인='(?<!미)승인', 반려='반려')]
PAIRS = [p.split('/') for p in '별도/포함 수입/수출 매출/매입 흑자/적자 이익/손실 입금/출금 발신/수신 허용/금지 찬성/반대 선불/후불 가입/해지/탈퇴 전액/일부 직접/간접 온라인/오프라인 실내/실외 정규직/계약직 개인/법인 왼쪽/오른쪽'.split()]


def one_regex(names, first=''):
    return list(names), re.compile('%s(?:%s)' % (first, '|'.join('(%s)' % rx for rx in names.values())))


MARKS = [(label, one_regex(w)) for label, w in WORDS.items()]
AGAINST = [(one_regex(w), [list(w)]) for w in AGAINST] + [(one_regex({w: w for p in PAIRS for w in p}, '(?<![불미비])(?=[%s])' % ''.join({w[0] for p in PAIRS for w in p})), PAIRS)]


def listed(rule, text):
    """the listed words of the text in their order, each by its name"""
    return [rule[0][m.lastindex - 1] or m.group(0) for m in rule[1].finditer(text)]


def turned(x, y):
    """["오전 → 오후"]: one of the words that exclude each other gave way to another, or they changed places"""
    out = []
    for rule, sets in AGAINST:
        fx, fy = listed(rule, x), listed(rule, y)
        for one in sets if fx != fy else ():
            a, b = ([w for w in f if w in one] for f in (fx, fy))
            gone, came = bag(a) - bag(b), bag(b) - bag(a)
            if gone and came or not gone and not came and a != b:
                out.append('%s → %s' % (', '.join(gone or a[:6]), ', '.join(came or b[:6])))
    return out


ROLE = re.compile(r'(.*[가-힣A-Za-z\d%)])(에게|에서|으로|까지|부터|[은는이가을를에와과의로])[,.]?')
ALIKE = dict(는='은', 가='이', 를='을', 와='과', 으로='로')


def traded(x, y):
    """words that took each other's place while the rest stayed: 갑은 을에게 became 을은 갑에게"""
    out, one, two = [], sentences(x), sentences(y)
    for pair in zip(one, two) if len(one) == len(two) else ():
        words = [[(ROLE.fullmatch(w), w) for w in t.split()] + [(None, '')] for t in pair]
        count = [bag(m.group(1) for m, _ in t if m) for t in words]
        once = {w for w, n in count[0].items() if n == count[1][w] == 1}
        known = lambda m: m and m.group(1) in once
        a, b = ([(m.group(1), ALIKE.get(m.group(2), m.group(2)), '' if known(n) else after[:1]) for (m, _), (n, after) in zip(t, t[1:]) if known(m)] for t in words)
        if [r for _, r, _ in a] == [r for _, r, _ in b]:
            rows = [{(p[0], q[0]) for p, q in zip(t, t[1:])} for t in (a, b)]
            along = {w for near in rows[0] & rows[1] for w in near}      # whole phrases that moved, 서울은 3월 and 부산은 5월
            moved = [w for (w, _, n), (v, _, m) in zip(a, b) if w != v and n == m and w not in along]
            out += moved if len(moved) > 1 else []
    return out


def sino(m):
    """[(value, unit)] of a match of SINO, one for each 조, 억 and 만 as NUM does it; [] if it only looks like a number"""
    before, unit, some = m.string[m.start('word'):m.start('u')], m.group('u'), m.group('some') or ''
    word = re.sub(r'\s', '', before).rstrip('여')
    if not word or not some and '' in (m.group('조'), m.group('억')) or m.group('조') is not None and unit not in MONEY:      # 일이, 조사 권, 억 원, 일조 시간
        return []
    if len(word) == 1 and not some:                                # 삼 년, 만 원, 천 장 are numbers; 이 건, 천장, 만점 are not
        soon = re.match(r'\s?(?:안|이내|동안|간|뒤|후|전에|만에|차)', m.string[m.end('u'):])      # 삼 주 안에, but 사 주는 선물
        if unit not in (('원', '명', '년') if word in SCALE else ('년', '개월')) and not (word in SCALE and before[-1].isspace()) and \
                not (word != '이' and (unit in ('퍼센트', '미터') or unit == '일' and soon) or unit == '주' and soon):
            return []
    out = []
    for scale in ('조', '억', '만', 'rest'):
        digits, total, last = m.group(scale), 0, 0
        for c in digits or '':
            if c in SCALE:
                total, last = total + (last or 1) * SCALE[c], 0
            else:
                last = '일이삼사오육칠팔구'.index(c) + 1
        if digits or digits == '' and scale != 'rest':             # 만 원 is 1만, 수만 원 is 수만
            out.append([(str(total + last) if digits else '' if some and not out else '1') + scale.replace('rest', ''), ''])
    out[0][0] = some + out[0][0]
    out[-1][1] = unit
    return out


def size(v):
    """a value written with 천, 만, 억 as plain digits: 3천만, 3000만 and 30000000 are one number"""
    m = re.fullmatch(r'(\D*)(\d+(?:\.\d+)?)([십백천만억조]+)', v)
    if not m:
        return v
    n = decimal.Decimal(m.group(2))
    for c in m.group(3):
        n *= SCALE[c]
    return m.group(1) + format(n.normalize(), 'f')


def numbers(text):
    """[(value, unit, as written)] in the order of the text"""
    text = re.sub(r'[가-힣]?[\u1100-\u11ff]+', lambda m: unicodedata.normalize('NFC', m.group(0)), text)      # Hangul typed on a Mac
    blank, out = lambda m: ' ' * len(m.group(0)), []

    def put(m, value, unit, start=None):
        out.append([m.start() if start is None else start, value, COUNTER.get(unit, unit), m.group(0).strip(), m.end()])
    rest = URL.sub(blank, text)
    for m in DATE.finditer(rest):
        put(m, '%s-%d-%d' % (m.group(1), int(m.group(2)), int(m.group(3))), '날짜')
    rest = DATE.sub(blank, rest)
    for m in CLOCK.finditer(rest):                                 # 10:00 is 10시
        put(m, str(int(m.group(1))), '시')
        if m.group(2) != '00':
            put(m, str(int(m.group(2))), '분', m.start(2))
    rest = CLOCK.sub(blank, rest)
    for m in NUM.finditer(rest):
        unit = m.group('u') or ''
        if m.group('sp') and unit and re.match(r'[가-힣]', rest[m.end():m.end() + 1] or ' ') and len(unit) == 1 and not AFTER.match(rest, m.end()):
            unit = ''
        v = m.group('v').replace(',', '').rstrip('.')
        if v.isdigit() and unit in ('월', '일', '시', '분', '초'):
            v = v.lstrip('0') or '0'
            if v == '0' and unit == '분':                          # 10시 00분
                continue
        sign = (m.group('sign') or '').replace('−', '-')
        if sign in ('+', '–', '~') or sign == '-' and (re.match(r'[\w%.)]', rest[m.start() - 1:m.start()]) or rest[m.start() + 1] == ' '):
            sign = ''                                              # plus sign, range or dash, not a negative number
        put(m, sign + v + re.sub(r'\s', '', m.group('scale') or ''), unit, m.start('v'))
    for m in WORDNUM.finditer(rest):
        for k, v in enumerate(NATIVE[m.group(1) or m.group(3) or m.group(4)]):
            put(m, str(v), m.group(2) or '', m.start() + k)
    for m in DAYWORD.finditer(rest):
        word = m.group(1) or m.group(2)
        put(m, str(DAYS[word]), '주' if word == '일주일' else '일')
    for m in EVERY.finditer(rest):
        put(m, '1', PERIOD[m.group(m.lastindex)])
    for m in SINO.finditer(rest):
        for v, u in sino(m):
            put(m, v, u)
    for m in re.finditer(r'[①-⑳]|(?<![가-힣])절반', rest):
        put(m, m.group(0), '')
    out.sort(key=lambda x: x[0])
    for a, b in zip(out[-2::-1], out[:0:-1]):                      # 3~4일 is 3일~4일
        if not a[2] and b[2] != '날짜' and re.fullmatch(r'\s?(?:[~∼〜\-–·,/]|에서)\s?', rest[a[4]:b[0]]):
            a[2] = b[2]
    return [tuple(x[1:4]) for x in out]


def fences(text):
    """(text without its code blocks, [code blocks]); a block that is never closed runs to the end"""
    body, blocks, mark = [], [], None
    for line in text.splitlines(True):
        if mark:
            blocks[-1].append(line)
            if line.startswith(mark) and not line[3:].strip():
                mark = None
        elif re.match('```|~~~', line):
            mark = line[:3]
            blocks.append([line])
        else:
            body.append(line)
    return ''.join(body), [''.join(b).rstrip() for b in blocks]


def lines_of(path):
    """([(where, text, which pieces hold text)], [things whose change must be explained: (name, value)], warnings)"""
    k = kind_of(path)
    if k in OFFICE:
        d = Office(path)
        lines, shape, old, shown = [], [], {id(q) for v in d.twin.values() for _, q in v}, dict(d.parts)
        for part, label in shown.items():
            for n, p in enumerate(d.scans[part][1]):
                if id(p) not in old:
                    s = d.known.get('%s#%d' % (part, n))
                    lines.append((s['where'] if s else label, p.text(), [bool(t.strip()) for t in p.texts()]))
        for part, (toks, paras) in d.scans.items():
            cache = {x for p in paras for a, b in p.layout for x in range(a, b + 1)}
            tags = [re.sub(r'(?<!\s)\s+xml:space="preserve"', '', t) for x, t in enumerate(toks) if t.startswith('<') and not t.startswith('<![CDATA[') and x not in cache]
            shape.append((part + '의 서식', '%d개 %s' % (len(tags), hashlib.sha1(''.join(tags).encode()).hexdigest()[:8])))
            seen = {i for p in paras if part in shown or id(p) in old for r in p.runs for i, _ in r}
            shape.append((part + '의 고치지 않는 글(수식, 필드, 지운 글)', [unescape(t.strip()) for x, t in enumerate(toks) if x not in seen and t.strip() and (t[0] != '<' or t.startswith('<![CDATA['))]))
        for n in d.z.namelist():
            if n == d.z.main and k == '.xlsx':
                shape.append((n, zlib.crc32(re.sub(r'\sfullCalcOnLoad="[^"]*"', '', read_raw(d.z, n)).encode())))
            elif n not in d.scans:
                shape.append((n, crc(d.z, n)))
        return lines, shape, d.warnings
    if k == '.html':
        d, tags = Html(path), []
        for i, t in enumerate(d.toks):
            if t.startswith('<') and t != '<':
                for a, b in sorted(d.marks.get(i, ()), reverse=True):
                    t = t[:a] + '""' + t[b:]
                tags.append(t)
        return [(where, full, []) for where, full in d.all], [('태그와 코드', hashlib.sha1(''.join(tags).encode()).hexdigest()[:8])], d.warnings
    text, _ = read_text(path)
    n = sum(text.count(c) for c in '\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029') - text.count('\r\n')
    if n > MAX_LINES or len(text) > MAX_CHARS:
        raise too_big(os.path.basename(path), '%d줄, %d자' % (n, len(text)))
    if k == '.csv':
        rows = list(csv.reader(io.StringIO(text), delimiter='\t' if path.lower().endswith('.tsv') else ','))
        return [('%d행' % (i + 1), ' | '.join(r), []) for i, r in enumerate(rows)], [('줄별 칸 수', [len(r) for r in rows])], []
    if k != '.md':
        return [('%d행' % (i + 1), l, []) for i, l in enumerate(text.splitlines()) if l.strip()], [], []
    body, blocks = fences(text)
    cells = [re.sub(r'^\||\|$', '', l.strip()).count('|') + 1 for l in body.splitlines() if '|' in l.strip().strip('|')]
    shape = [('제목 단계', [len(m) for m in re.findall(r'(?m)^(#{1,6})\s', body)]), ('목록 항목 수', len(re.findall(r'(?m)^[^\S\n]*(?:[-*+]|\d+[.)])\s', body))),
             ('표의 줄과 칸', cells), ('코드 블록', blocks),
             ('코드 글자', sorted(re.findall(r'(?<!`)`[^`\n]+`(?!`)', body))), ('링크와 그림 주소', sorted(re.findall(r'\]\(((?:[^)\s\]]|\](?!\())+)', body)))]
    return [('%d행' % (i + 1), l, []) for i, l in enumerate(text.splitlines()) if l.strip()], shape, []


def bag(items):
    return collections.Counter(items)


def steps(a, b):
    """about how long difflib may take for these two lists"""
    ca, cb = bag(a), bag(b)
    return (len(a) + sum(n * cb[t] for t, n in ca.items())) * (1 + sum((ca & cb).values()))


def changed(a, b):
    """[(i, j, k, l)]: a[i:j] became b[k:l]. Lines that occur once in both are lined up first, difflib does the short stretches between them."""
    ca, cb = bag(a), bag(b)
    at = {t: k for k, t in enumerate(b) if cb[t] == ca[t] == 1}
    best, tops, back = [], [], {}                                  # the longest rising row of such lines
    for i, t in enumerate(a):
        if t in at:
            n = bisect.bisect(tops, at[t])
            tops[n:n + 1], best[n:n + 1] = [at[t]], [i]
            back[i] = best[n - 1] if n else None
    fixed, i = [], best[-1] if best else None
    while i is not None:
        fixed.append(i)
        i = back[i]
    out, i, k, left = [], 0, 0, MAX_STEPS
    for j, l in [(j, at[a[j]]) for j in reversed(fixed)] + [(len(a), len(b))]:
        after = j + 1, l + 1
        while i < j and k < l and a[i] == b[k]:
            i, k = i + 1, k + 1
        while i < j and k < l and a[j - 1] == b[l - 1]:
            j, l = j - 1, l - 1
        need = steps(a[i:j], b[k:l])
        if need <= left:
            left -= need
            out += [(i + p, i + q, k + r, k + s) for op, p, q, r, s in difflib.SequenceMatcher(None, a[i:j], b[k:l], autojunk=False).get_opcodes() if op != 'equal']
        else:
            out.append((i, j, k, l))
        i, k = after
    return out


def pair_up(a, b):
    """[(where, before, after, pieces before, pieces after)] for paragraphs that differ"""
    if sum(len(x[1]) for x in a + b) > 2 * MAX_CHARS:
        raise too_big('견줄 글', '%d자 넘음' % MAX_CHARS)
    if len(a) == len(b) and sum(x[1] == y[1] for x, y in zip(a, b)) * 3 >= len(a):
        return [(x[0], x[1], y[1], x[2], y[2]) for x, y in zip(a, b) if x[1] != y[1] or x[2] != y[2]]
    out = []
    ta, tb = [x[1] for x in a], [x[1] for x in b]
    for i, j, k, l in changed(ta, tb):
        if j - i == l - k:
            out += [(a[i + n][0], ta[i + n], tb[k + n], a[i + n][2], b[k + n][2]) for n in range(j - i)]
        else:
            where = a[i][0] if i < len(a) else '끝'
            out.append((where, '\n'.join(ta[i:j]), '\n'.join(tb[k:l]), [], []))
    return out


def check(path_a, path_b):
    if kind_of(path_a) != kind_of(path_b):
        raise Problem('두 파일의 형식이 다릅니다.')
    a, sa, _ = lines_of(path_a)
    b, sb, warnings = lines_of(path_b)
    must, look = [], []
    sb = dict(sb)
    for name, old in sa:
        new = sb.pop(name, None)
        if old != new:
            if isinstance(old, list) and isinstance(new, list):
                gone, came = list((bag(map(str, old)) - bag(map(str, new))).elements()), list((bag(map(str, new)) - bag(map(str, old))).elements())
                if len(old) != len(new) and not isinstance((old + new)[0], str):
                    old, new = '%d개' % len(old), '%d개' % len(new)
                else:
                    old, new = [t[:80] for t in gone[:5]], [t[:80] for t in came[:5]] or ('순서가 바뀜' if not gone else [])
            must.append({'무엇': '구조: ' + name, '원본': old, '수정본': new})
    must += [{'무엇': '구조: ' + n, '원본': None, '수정본': '새로 생김'} for n in sb]
    pairs, total, changed_words, left, whole = pair_up(a, b), sum(len(x[1].split()) for x in a), 0, MAX_STEPS, None
    if sum(len(p[1]) + len(p[2]) for p in pairs) > 2 * MAX_CHANGED:
        raise too_big('달라진 문단', '%d자 넘음' % MAX_CHANGED)
    for where, x, y, rx, ry in pairs:
        wx, wy = x.split(), y.split()
        need = steps(wx, wy)
        if need <= left:
            left -= need
            same = sum(m.size for m in difflib.SequenceMatcher(None, wx, wy, autojunk=False).get_matching_blocks())
        else:
            same = sum((bag(wx) & bag(wy)).values())
        changed_words += len(wx) - same
        sx, sy = x, y
        for apart, joined in (('한 번', '한번'), ('한 해', '한해')):      # 한번에 is a common misspelling of 한 번에
            if joined in x or joined in y:
                sx, sy = sx.replace(apart, joined), sy.replace(apart, joined)
        nx, ny = numbers(sx), numbers(sy)
        vx, vy, shown = [size(v) for v, _, _ in nx], [size(v) for v, _, _ in ny], {size(v): v if re.search(r'\d', raw) else raw for v, _, raw in ny + nx}
        gone, came = list((bag(vx) - bag(vy)).elements()), list((bag(vy) - bag(vx)).elements())
        note = {}
        if came and whole is None:
            whole = {size(v) for _, t, _ in a for v, _, _ in numbers(t)} if sum(len(t) for _, t, _ in a) < 2 * MAX_CHANGED else \
                {v.replace(',', '').rstrip('.') for _, t, _ in a for v in re.findall(r'\d[\d,.]*', t)}      # a rougher way for very long texts
        if gone or came:
            note['숫자'] = {'사라짐': [shown[v] for v in gone], '새로 생김': [shown[v] + ('' if v in whole else ' (원본에 없는 값)') for v in came]}
        elif vx != vy and len(nx) > 1:
            note['숫자 순서'] = '값의 자리가 바뀌었습니다'
        else:
            ux, uy = bag((size(v), u) for v, u, _ in nx), bag((size(v), u) for v, u, _ in ny)
            units = [(p, q) for p, q in zip(sorted((ux - uy).elements()), sorted((uy - ux).elements())) if p[1] and q[1] or (p[1] or q[1]) in STRICT]
            if units:
                num = {size(v): v for v, _, _ in ny + nx}
                note['단위'] = ['%s%s → %s%s' % (num[p[0]], p[1], num[q[0]], q[1] or '(단위 없음)') for p, q in units]
        url = [list((bag(URL.findall(p)) - bag(URL.findall(q))).elements()) for p, q in ((x, y), (y, x))]
        if any(url):
            note['주소'] = {'사라짐': url[0], '새로 생김': url[1]}
        cx, cy = bag(CODE.findall(URL.sub(' ', x))), bag(CODE.findall(URL.sub(' ', y)))
        lost, new = list((cx - cy).elements()), list((cy - cx).elements())
        if any(re.search(r'\d', c) for c in lost + new):
            note['영문·숫자 이름'] = {'사라짐': lost, '새로 생김': new}
        if note:
            must.append(dict({'위치': where}, **note, 전=x, 후=y))
        soft = {}
        if (lost or new) and y.strip() and '영문·숫자 이름' not in note:
            soft['영문'] = {'사라짐': lost, '새로 생김': new}
        tx, ty = (re.sub(r'(뿐만? ?아니라[^.!?\n]{0,80}?)까지', r'\1', t) for t in (x, y))      # "not only … but also", not a limit
        for label, rule in MARKS if y.strip() else []:             # a deleted paragraph is one finding, not ten
            fx, fy = listed(rule, tx), listed(rule, ty)
            mx, my = bag(fx), bag(fy)
            if mx != my:
                soft[label] = {'사라짐': list((mx - my).elements()), '새로 생김': list((my - mx).elements())}
            elif fx != fy:
                soft[label] = '앞뒤가 바뀌었습니다'
        other, moved = (turned(x, y), traded(x, y)) if y.strip() else ([], [])
        if other:
            soft['반대말'] = other
        if moved:
            soft['자리'] = '서로 자리를 바꾼 말이 있습니다: ' + ', '.join(moved[:6])
        if rx and ry and x.count('\n') != y.count('\n'):          # inside a spreadsheet cell
            soft['줄바꿈'] = '칸 안의 줄 수가 다릅니다'
        if rx and ry and len(rx) == len(ry) and any(p and not q for p, q in zip(rx, ry)) and y.strip():
            soft['서식'] = '글이 빠진 조각이 있습니다. 굵은 글씨나 링크가 사라지지 않았는지 보십시오'
        if x.count('**') != y.count('**') and kind_of(path_a) == '.md':
            soft['강조'] = '굵은 글씨 표시의 수가 다릅니다'
        if len(x) <= 40 and '\n' not in x and len(x) >= 4 and len(y) > len(x) * 1.2 and len(y) - len(x) >= 3 and kind_of(path_a) in OFFICE | {'.html'}:
            soft['길이'] = '%d자 → %d자. 칸이나 제목이면 넘칠 수 있습니다' % (len(x), len(y))
        if x.strip() and not y.strip():
            soft['비움'] = '글이 없어졌습니다'
        if soft:
            look.append(dict({'위치': where}, **soft, 전=x, 후=y))
    if kind_of(path_a) in ('.txt', '.md') and len(a) != len(b):
        look.insert(0, {'무엇': '줄 수', '원본': len(a), '수정본': len(b)})
    order = {'부정': 0, '당사자': 0, '책임': 0, '자리': 0, '반대말': 0, '상태': 1, '이름': 1, '때': 1, '범위': 2}
    look.sort(key=lambda d: min([order.get(k, 9) for k in d] or [9]) if '무엇' not in d else -1)
    found = '반드시 확인 %d곳, 뜻을 확인할 곳 %d곳' % (len(must), len(look)) if must or look else '숫자·단위·주소·구조에서 다른 점을 찾지 못함'
    return {'결과': found + '. 바뀐 문단 %d곳은 사람이 직접 읽어야 함' % len(pairs), **({'주의': warnings} if warnings else {}),
            '바뀐 문단': len(pairs), '바뀐 어절 비율(%)': round(100.0 * changed_words / max(1, total), 1),
            '반드시 확인': must, '뜻을 확인할 곳': look,
            '알림': '사람·회사·제품의 한글 이름과 문장의 뜻은 이 도구가 가려내지 못합니다. 고친 곳을 직접 다시 읽으십시오.'}


def sentences(t):
    return [s for s in re.split(r'(?<=[.!?。])\s+|\n', t) if s.strip()]


def table(path_a, path_b):
    if kind_of(path_a) != kind_of(path_b):
        raise Problem('두 파일의 형식이 다릅니다.')
    rows = ['| 위치 | 전 | 후 | 이유 |', '|---|---|---|---|']
    for where, x, y, _, _ in pair_up(lines_of(path_a)[0], lines_of(path_b)[0]):
        if x == y:
            continue
        if len(x) + len(y) > 240:                                  # long paragraph: only the sentences that differ
            sx, sy = sentences(x), sentences(y)
            kx, ky = set(sx), set(sy)
            x, y = ' '.join(s for s in sx if s not in ky), ' '.join(s for s in sy if s not in kx)
        cell = lambda s: '<br>'.join(l.strip() for l in s.split('\n') if l.strip()).replace('|', '\\|') or '(없음)'
        rows.append('| %s | %s | %s |  |' % (where, cell(x), cell(y)))
    return '\n'.join(rows) + '\n'


# ---------------------------------------------------------------- command line

def show(d):
    for w in d.warnings:
        print('주의: ' + w)
    props = d.properties()
    if props:
        print('문서 속성: ' + ', '.join('%s=%s' % p for p in props.items()))
    last = None
    for s in d.segments:
        head = s['where'].split(' · ')[0]
        if head != last and isinstance(d, Office) and d.ext != '.xlsx':
            print('\n[%s]' % head)
            last = head
        spot = s['where'][len(head):].lstrip(' ·') if isinstance(d, Office) and d.ext != '.xlsx' else s['where']
        body = s.get('view') or ''.join(s['runs'])
        print('%s%s%s%s%s  %s' % (s['id'], ' (%s)' % spot if spot else '', ' [잠김: %s]' % s['locked'] if 'locked' in s else '', ' [남길 말: %s]' % ', '.join(s['keep']) if 'keep' in s else '',
                                  ' [%d조각]' % len(s['runs']) if len(s['runs']) > 1 else '', body.replace('\n', '\\n') if isinstance(d, Office) and d.ext == '.xlsx' else body))
    if d.others:
        print('\n[한글이 없는 글과 코드: 고치지 않지만 수치를 맞춰 볼 때 봅니다]')
        for o in d.others:
            print('%s  %s' % (o['where'], o['text']))


def run(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for c, files in (('extract', ['file']), ('apply', ['file', 'edits']), ('check', ['original', 'edited']), ('diff', ['original', 'edited'])):
        p = sub.add_parser(c)
        for f in files:
            p.add_argument(f)
        p.add_argument('-o', '--out', required=c == 'apply')
        p.add_argument('--force', action='store_true', help='-o로 준 파일이 이미 있으면 덮어쓴다')
    a = ap.parse_args(argv)
    for f in [getattr(a, k) for k in ('file', 'edits', 'original', 'edited') if hasattr(a, k)]:
        if not os.path.isfile(f):
            raise Problem('파일이 없습니다: ' + f)
    if a.out:
        sources = [getattr(a, k) for k in ('file', 'edits', 'original', 'edited') if hasattr(a, k)]
        if os.path.exists(a.out) and any(os.path.samefile(a.out, f) for f in sources):
            raise Problem('원본 파일에는 쓰지 않습니다. 새 이름을 주십시오.')
        if a.cmd == 'extract' and not a.out.lower().endswith('.json') or a.cmd == 'diff' and not a.out.lower().endswith('.md'):
            raise Problem('결과 파일 이름은 %s로 끝나야 합니다.' % ('.json' if a.cmd == 'extract' else '.md'))
        if not os.path.isdir(os.path.dirname(os.path.abspath(a.out))):
            raise Problem('폴더가 없습니다: ' + os.path.dirname(os.path.abspath(a.out)))
        if os.path.exists(a.out) and not a.force:
            raise taken(a.out)
    if a.cmd == 'extract':
        d = load(a.file)
        if not a.out:
            show(d)
            return 0
        doc = {'warnings': d.warnings, 'properties': d.properties()}
        body = json.dumps(doc, ensure_ascii=False)[:-1] + ',\n "segments": [\n  ' + ',\n  '.join(json.dumps(s, ensure_ascii=False) for s in d.segments) + \
            '\n ],\n "others": [\n  ' + ',\n  '.join(json.dumps(s, ensure_ascii=False) for s in d.others) + '\n ]}\n'
        save(a.out, body.encode('utf-8'), a.force)
        print('%d개 문단을 적었습니다: %s' % (len(d.segments), a.out))
        for w in d.warnings:
            print('주의: ' + w)
        return 0
    if a.cmd == 'apply':
        if kind_of(a.out) != kind_of(a.file):
            raise Problem('결과 파일의 확장자가 원본과 다릅니다.')
        with open(a.edits, encoding='utf-8-sig') as f:
            try:
                edits = json.load(f)
            except ValueError as e:
                raise Problem('고친 글 파일의 JSON이 잘못되었습니다: %s' % e)
        if not isinstance(edits, dict):
            raise Problem('고친 글 파일은 {"id": ["글"]} 꼴이어야 합니다.')
        d = load(a.file)
        n = d.apply(edits, a.out, a.force)
        print('%d개 문단을 고쳐 저장했습니다: %s' % (n, a.out))
        for w in d.warnings:
            print('주의: ' + w)
        return 0
    if a.cmd == 'diff':
        t = table(a.original, a.edited)
        save(a.out, t.encode('utf-8'), a.force) if a.out else print(t)
        return 0
    r = check(a.original, a.edited)
    t = json.dumps(r, ensure_ascii=False, indent=1)
    t = re.sub(r'\[\s+("(?:[^"\\]|\\.)*"(?:,\s+"(?:[^"\\]|\\.)*")*)\s+\]', lambda m: '[' + re.sub(r'",\s+"', '", "', m.group(1)) + ']', t)
    save(a.out, t.encode('utf-8'), a.force) if a.out else print(t)
    return 1 if r['반드시 확인'] else 0


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, 'reconfigure'):
            s.reconfigure(encoding='utf-8')
    try:
        sys.exit(run(sys.argv[1:]))
    except Problem as e:
        sys.stderr.write('doctext: %s\n' % e)
    except Exception as e:                                         # damaged files fail in many ways; the reader gets one line, not a traceback
        sys.stderr.write('doctext: 파일을 읽거나 쓰지 못했습니다(%s: %s)\n' % (type(e).__name__, e))
    sys.exit(2)


if __name__ == '__main__':
    main()
