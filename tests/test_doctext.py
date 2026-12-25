"""Tests for skills/korean-humanizer/scripts/doctext.py. Standard library only.   Run:  python3 tests/test_doctext.py"""
import ast, gc, io, json, os, re, struct, subprocess, sys, tempfile, threading, tracemalloc, unittest, zipfile
from unittest import mock
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skills', 'korean-humanizer', 'scripts', 'doctext.py')
sys.path.insert(0, os.path.dirname(SCRIPT))
sys.dont_write_bytecode = True
import doctext as D

W = 'xmlns:w="w" xmlns:r="r" xmlns:m="m" xmlns:mc="mc"'
REL = '<Relationships>%s</Relationships>'


def wr(t, pr=''):
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ('<w:rPr>%s</w:rPr>' % pr if pr else '', t)


def fld(code, shown):
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>%s</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            '%s<w:r><w:fldChar w:fldCharType="end"/></w:r>') % (code, wr(shown))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.n = 0

    def tearDown(self):
        gc.collect()                                               # Windows does not delete a file that is still open
        self.dir.cleanup()

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def pack(self, name, files):
        with zipfile.ZipFile(self.path(name), 'w', zipfile.ZIP_DEFLATED) as z:
            for k, v in files.items():
                z.writestr(k, v)
        return self.path(name)

    def docx(self, *paras, name='가 나.docx', **extra):
        body = ''.join(p if p.startswith('<') and not p.startswith('<w:r') and not p.startswith('<w:h') and not p.startswith('<w:i') else '<w:p>%s</w:p>' % p for p in paras)
        files = {'word/document.xml': '<w:document %s><w:body>%s<w:sectPr/></w:body></w:document>' % (W, body), 'word/media/a.png': b'\x89PNG'}
        files.update(extra)
        return self.pack(name, files)

    def text(self, name, body, enc='utf-8'):
        with open(self.path(name), 'wb') as f:
            f.write(body.encode(enc))
        return self.path(name)

    def edit(self, path, edits, force=False):
        self.n += 1
        out = self.path('out%d%s' % (self.n, os.path.splitext(path)[1]))
        D.load(path).apply(edits, out)
        return out

    def part(self, path, name):
        with zipfile.ZipFile(path) as z:
            return z.read(name).decode('utf-8')

    def cli(self, *argv):
        """(exit code, stdout, stderr) of a real run; a run that hangs fails the test"""
        r = subprocess.run([sys.executable, '-B', SCRIPT] + list(argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        return r.returncode, r.stdout.decode('utf-8'), r.stderr.decode('utf-8')

    def refused(self, path, word):
        with self.assertRaises(D.Problem) as e:
            D.load(path)
        self.assertIn(word, str(e.exception))

    def peak(self, path):
        """megabytes that reading the file takes at most"""
        tracemalloc.start()
        try:
            D.load(path)
        except D.Problem:
            pass
        finally:
            top = tracemalloc.get_traced_memory()[1] / 1e6; tracemalloc.stop()
        return top

    def seg(self, path, word):
        return next(s for s in D.load(path).segments if word in ''.join(s['runs']))


class Docx(Base):
    def test_same_format_runs_join_and_bold_splits(self):
        f = self.docx(wr('본 사') + '<w:proofErr w:type="spellStart"/>' + wr('업은 ', '<w:rFonts w:hint="eastAsia"/>') + wr('검수', '<w:b/>') + wr('를 한다.'))
        s = D.load(f).segments[0]
        self.assertEqual(s['runs'], ['본 사업은 ', '검수', '를 한다.'])
        out = self.edit(f, {s['id']: ['이 사업은 ', '검수', '를 맡는다.']})
        self.assertIn('<w:b/></w:rPr><w:t xml:space="preserve">검수<', self.part(out, 'word/document.xml'))

    def test_field_equation_link_and_tracked_change_stay_in_place(self):
        f = self.docx(wr('일정은 ') + fld(' REF _a ', '표 3') + wr('에서 본다.'),
                      wr('하중은 ') + '<m:oMath><m:r><m:t>F=ma</m:t></m:r></m:oMath>' + wr('로 구한다.'),
                      wr('자세한 내용은 ') + '<w:hyperlink r:id="r9">' + wr('안내') + '</w:hyperlink>' + wr('를 본다.'),
                      '<w:ins w:id="1">' + wr('특히 ') + '</w:ins>' + wr('비용은 발주처가 낸다.'),
                      wr('참고: ') + fld(' HYPERLINK "http://a.b" ', '누리집 화면') + wr(' 참조'))
        d = D.load(f)
        self.assertEqual([s['view'] for s in d.segments], ['일정은 ⟨표 3⟩에서 본다.', '하중은 ⟨F=ma⟩로 구한다.', '자세한 내용은 ⟨링크⟩안내⟨링크⟩를 본다.',
                                                          '⟨추가 표시⟩특히 ⟨추가 표시⟩비용은 발주처가 낸다.', '참고: ⟨링크⟩누리집 화면⟨링크⟩ 참조'])
        ids = [s['id'] for s in d.segments]
        x = self.part(self.edit(f, {ids[0]: ['일정은 ', '에 정리했다.'], ids[2]: ['', '안내 화면', '에 적었다.']}), 'word/document.xml')
        self.assertLess(x.index('일정은 '), x.index('표 3')); self.assertLess(x.index('표 3'), x.index('에 정리했다.'))
        self.assertRegex(x, r'<w:hyperlink r:id="r9"><w:r><w:t[^>]*>안내 화면</w:t></w:r></w:hyperlink>')
        self.assertIn('<m:t>F=ma</m:t>', x)

    def test_toc_is_not_offered(self):
        toc = '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>TOC</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>' \
              + fld(' HYPERLINK \\l "a" ', '1장 개요') + '</w:p><w:p>' + wr('2장 결과') + '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
        f = self.docx(toc, wr('본문이다.'))
        self.assertEqual([''.join(s['runs']) for s in D.load(f).segments], ['본문이다.'])

    def test_text_box_copies_are_paired_by_box(self):
        def box(t):
            p = '<w:txbxContent><w:p>%s</w:p></w:txbxContent>' % wr(t)
            return '<w:r><mc:AlternateContent><mc:Choice>%s</mc:Choice><mc:Fallback>%s</mc:Fallback></mc:AlternateContent></w:r>' % (p, p)
        f = self.docx(wr('앞 글') + box('안내 문구'), wr('뒤 글') + box('안내 문구'))
        two = [s['id'] for s in D.load(f).segments if s['runs'] == ['안내 문구']]
        self.assertEqual(len(two), 2)
        x = self.part(self.edit(f, {two[0]: '첫 상자', two[1]: '둘째 상자'}), 'word/document.xml')
        self.assertEqual(re.findall('첫 상자|둘째 상자', x), ['첫 상자', '첫 상자', '둘째 상자', '둘째 상자'])

    def test_heading_table_position_and_warnings(self):
        st = '<w:styles><w:style w:styleId="1"><w:name w:val="heading 1"/></w:style></w:styles>'
        f = self.docx('<w:p><w:pPr><w:pStyle w:val="1"/></w:pPr>%s</w:p>' % wr('배경'),
                      '<w:tbl><w:tr><w:tc><w:p>%s</w:p></w:tc><w:tc><w:p>%s</w:p></w:tc></w:tr></w:tbl>' % (wr('구분'), wr('35%')), **{'word/styles.xml': st, 'word/comments.xml': '메모 글'})
        d = D.load(f)
        self.assertEqual([s['where'] for s in d.segments], ['본문 · 제목', '본문 · 표 1행 1열'])
        self.assertEqual(d.others, [{'where': '본문 · 표 1행 2열', 'text': '35%'}])
        self.assertTrue(any('comments' in w for w in d.warnings))

    def test_delete_paragraph(self):
        f = self.docx(wr('첫째.'), wr('둘째.'), '<w:tbl><w:tr><w:tc><w:p>%s</w:p></w:tc></w:tr></w:tbl>' % wr('칸'))
        ids = {''.join(s['runs']): s['id'] for s in D.load(f).segments}
        self.assertEqual([''.join(s['runs']) for s in D.load(self.edit(f, {ids['둘째.']: None})).segments], ['첫째.', '칸'])
        with self.assertRaises(D.Problem):
            self.edit(f, {ids['칸']: None})

    def test_everything_else_is_byte_identical(self):
        f = self.docx(wr('가 &amp; 나'))
        with zipfile.ZipFile(f) as a, zipfile.ZipFile(self.edit(f, {'word/document.xml#0': '다 & <라>'})) as b:
            self.assertEqual(a.namelist(), b.namelist()); self.assertEqual(a.read('word/media/a.png'), b.read('word/media/a.png'))
            self.assertIn('다 &amp; &lt;라&gt;', b.read('word/document.xml').decode())


    def test_other_prefixes_are_read_and_kept(self):
        ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        for a, b, c, d in (('ns0:', ':ns0', 'ns0:', ''), ('', '', 'q:', ' xmlns:q="%s"' % ns), ('w-1.x:', ':w-1.x', 'w-1.x:', '')):
            x = ('<{a}document xmlns{b}="{ns}"{d}><{a}body><{a}p><{a}pPr><{a}pStyle {c}val="1"/></{a}pPr><{a}r><{a}t>앞 글</{a}t></{a}r><{a}r><{a}rPr><{a}b/></{a}rPr><{a}t>굵게</{a}t></{a}r>'
                 '<{a}r><{a}fldChar {c}fldCharType="begin"/></{a}r><{a}r><{a}instrText>REF</{a}instrText></{a}r><{a}r><{a}fldChar {c}fldCharType="separate"/></{a}r><{a}r><{a}t>표 1</{a}t></{a}r>'
                 '<{a}r><{a}fldChar {c}fldCharType="end"/></{a}r></{a}p></{a}body></{a}document>').format(a=a, b=b, c=c, d=d, ns=ns)
            f = self.pack('prefix.docx', {'word/document.xml': x, 'word/styles.xml': '<{a}styles xmlns{b}="{ns}"{d}><{a}style {c}styleId="1"><{a}name {c}val="heading 1"/></{a}style></{a}styles>'.format(a=a, b=b, c=c, d=d, ns=ns)})
            s = D.load(f).segments[0]
            self.assertEqual((s['where'], s['view']), ('본문 · 제목', '앞 글│굵게⟨표 1⟩'))
            self.assertEqual(self.part(self.edit(f, {s['id']: ['뒤 글 ', '굵게']}), 'word/document.xml'), x.replace('t>앞 글<', 't xml:space="preserve">뒤 글 <'))

    def test_text_that_cannot_be_read_is_reported(self):
        f = self.docx(wr('본문이다.'), '<z:p><z:r><z:t>놓친 글</z:t></z:r></z:p>')
        self.assertTrue(any('읽지 못한 글' in w and '본문' in w for w in D.load(f).warnings))
        self.assertIn('읽지 못한 글', self.cli('extract', f)[1])
        g = self.docx(wr('쪽 ') + fld('PAGE', '세 쪽') + wr('이다.'), '<w:p><w:del><w:r><w:delText>지운 글</w:delText></w:r></w:del></w:p>')
        self.assertFalse(any('읽지 못한 글' in w for w in D.load(g).warnings))

    def test_cdata_text(self):
        f = self.docx('<w:r><w:t><![CDATA[가 & 나]]></w:t></w:r>'); s = D.load(f).segments[0]
        self.assertEqual(s['runs'], ['가 & 나'])
        out = self.edit(f, {s['id']: '다 & 라'})
        self.assertIn('<w:t>다 &amp; 라</w:t>', self.part(out, 'word/document.xml')); self.assertEqual(D.check(f, out)['반드시 확인'], [])

    def test_hidden_text_is_marked(self):
        st = ('<w:styles><w:style w:styleId="H"><w:name w:val="Secret"/><w:rPr><w:vanish/></w:rPr></w:style><w:style w:styleId="C"><w:name w:val="Child"/><w:basedOn w:val="H"/></w:style></w:styles>')
        f = self.docx(wr('보이는 글 ') + wr('숨은 글', '<w:vanish/>') + wr(' 다시 보임', '<w:vanish w:val="0"/>'), wr('모두 숨김', '<w:vanish w:val="1"/>'), wr('스타일로 숨김', '<w:rStyle w:val="H"/>'),
                      '<w:p><w:pPr><w:pStyle w:val="C"/></w:pPr>%s</w:p>' % wr('물려받아 숨김'), wr('보통 글', '<w:webHidden/>'), **{'word/styles.xml': st})
        d = D.load(f)
        self.assertEqual(d.segments[0]['view'], '보이는 글 │⟨숨김⟩숨은 글⟨숨김 끝⟩│ 다시 보임')
        self.assertEqual([s['where'] for s in d.segments], ['본문', '본문 · 숨김', '본문 · 숨김', '본문 · 숨김', '본문'])
        self.assertTrue(any('숨긴 글' in w and '4곳' in w for w in d.warnings))

    def test_main_part_is_the_one_the_package_names(self):
        rel = REL % '<Relationship Id="r1" Type="http://x/officeDocument" Target="word/body.xml"/>'
        body = '<w:document %s><w:body><w:p>%s</w:p></w:body></w:document>' % (W, wr('진짜 본문'))
        f = self.docx(wr('미끼'), **{'_rels/.rels': rel, 'word/body.xml': body, 'word/_rels/body.xml.rels': REL % '<Relationship Id="h" Type="x/header" Target="top.xml"/>', 'word/top.xml': '<w:hdr><w:p>%s</w:p></w:hdr>' % wr('머리글')})
        self.assertEqual([(s['id'], s['runs']) for s in D.load(f).segments], [('word/body.xml#0', ['진짜 본문']), ('word/top.xml#0', ['머리글'])])
        self.assertIn('새 본문', self.part(self.edit(f, {'word/body.xml#0': '새 본문'}), 'word/body.xml'))
        g = self.pack('other.docx', {'_rels/.rels': rel.replace('word/body', '/word/document2'), 'word/document2.xml': body})
        self.assertEqual(D.load(g).segments[0]['id'], 'word/document2.xml#0')

    def test_page_break_is_shown_and_kept(self):
        page = '<w:r><w:br w:type="page"/></w:r>'
        f = self.docx(wr('1장의 끝 문장이다.') + page + wr('이하 여백'), wr('앞') + '<w:r><w:br w:type="column"/></w:r>' + wr('뒤'), wr('부록 안내이다.') + page, '<w:p><w:pPr><w:pageBreakBefore/></w:pPr>%s</w:p>' % wr('새 쪽 글'), wr('끝.'))
        s = D.load(f).segments
        self.assertEqual([x.get('view') for x in s[:3]], ['1장의 끝 문장이다.⟨쪽 나눔⟩이하 여백', '앞⟨단 나눔⟩뒤', '부록 안내이다.⟨쪽 나눔⟩'])
        self.assertEqual(self.part(self.edit(f, {s[0]['id']: ['1장의 끝 문장이다.', '']}), 'word/document.xml').count('w:type="page"'), 2)
        for k in (0, 2, 3):
            with self.assertRaises(D.Problem):
                self.edit(f, {s[k]['id']: None})

    def test_line_break_stays_while_something_stands_on_the_line(self):
        br = '<w:r><w:br/></w:r>'
        f = self.docx(wr('담당: 운영팀') + br + wr('쪽 ') + fld('PAGE', '3'), wr('식은 다음과 같다.') + br + wr('식 ') + '<m:oMath><m:r><m:t>s=F/A</m:t></m:r></m:oMath>', wr('담당: 운영팀') + br + wr('이하 여백') + '<w:bookmarkEnd w:id="1"/>',
                      wr('담당: 운영팀') + br + wr('쪽 ') + fld('PAGE', ''))
        for k, left in enumerate((1, 1, 0, 1)):
            self.assertEqual(self.part(self.edit(f, {'word/document.xml#%d' % k: ['바뀐 글', '']}), 'word/document.xml').count('<w:br/>'), 3 + left, k)

    def test_no_place_is_left_without_a_paragraph(self):
        cell = lambda *t: '<w:tc><w:tcPr/>%s</w:tc>' % ''.join('<w:p>%s</w:p>' % wr(x) for x in t)
        tbl = lambda *c: '<w:tbl><w:tr>%s</w:tr></w:tbl>' % ''.join(c)
        f = self.docx(wr('표 앞 글이다.'), tbl(cell('빈말 하나.', '빈말 둘.'), cell('옆 칸 글.')), wr('사이 하나.'), wr('사이 둘.'), tbl(cell('둘째 표')), wr('끝 하나.'), wr('끝 둘.'), wr('끝 셋.'))
        ids = {''.join(s['runs']): s['id'] for s in D.load(f).segments}
        for two in (('빈말 하나.', '빈말 둘.'), ('사이 하나.', '사이 둘.'), ('끝 하나.', '끝 둘.', '끝 셋.')):
            with self.assertRaises(D.Problem) as e:
                self.edit(f, {ids[t]: None for t in two})
            self.assertIn('하나는 빈 글', str(e.exception))
            self.edit(f, {ids[t]: None for t in two[1:]})
        out = self.edit(f, {ids[t]: None for t in ('빈말 둘.', '사이 하나.', '끝 하나.', '끝 셋.')})
        self.assertEqual([''.join(s['runs']) for s in D.load(out).segments], ['표 앞 글이다.', '빈말 하나.', '옆 칸 글.', '사이 둘.', '둘째 표', '끝 둘.'])

    def test_check_sees_what_cannot_be_edited(self):
        field = lambda t: wr('계약금 ') + fld('QUOTE', t) + wr('이다.')
        for a, b in (('<w:p>%s<m:oMath><m:r><m:t>x=100</m:t></m:r></m:oMath></w:p>' % wr('값은 '), ('100', '900')), (field('100만 원'), ('100', '900')), ('<w:sdt><w:t>계약금 100만 원</w:t></w:sdt>', ('100', '900')),
                     (wr('비용은 ') + '<w:del><w:r><w:delText>3억 원</w:delText></w:r></w:del>' + wr('4억 원'), ('3억', '5억'))):
            f, g = self.docx(a, name='a.docx'), self.docx(a.replace(*b), name='b.docx')
            self.assertIn(b[1], json.dumps(D.check(f, g)['반드시 확인'], ensure_ascii=False)); self.assertEqual(D.check(f, f)['반드시 확인'], [])
        r = D.check(f, self.docx('<w:sdt><w:t>놓친 글</w:t></w:sdt>', name='c.docx')); self.assertIn('읽지 못한 글', ''.join(r['주의']))


class Pptx(Base):
    def deck(self, slide, notes='', **extra):
        files = {'ppt/presentation.xml': '<p:presentation><p:sldIdLst><p:sldId id="1" r:id="r2"/><p:sldId id="2" r:id="r1"/></p:sldIdLst></p:presentation>',
                 'ppt/_rels/presentation.xml.rels': REL % '<Relationship Id="r1" Type="x/slide" Target="slides/slide1.xml"/><Relationship Id="r2" Type="x/slide" Target="slides/slide2.xml"/>',
                 'ppt/slides/slide1.xml': '<p:sld><p:txBody><a:p><a:r><a:t>뒤 장</a:t></a:r></a:p></p:txBody></p:sld>', 'ppt/slides/slide2.xml': '<p:sld>%s</p:sld>' % slide,
                 'ppt/slides/_rels/slide2.xml.rels': REL % ('<Relationship Id="n" Type="x/notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
                                                            '<Relationship Id="d" Type="x/diagramData" Target="../diagrams/data1.xml"/>'),
                 'ppt/notesSlides/notesSlide1.xml': '<p:notes><p:txBody>%s</p:txBody></p:notes>' % notes}
        files.update(extra)
        return self.pack('덱.pptx', files)

    @staticmethod
    def p(*runs):
        return '<a:p>%s</a:p>' % ''.join('<a:br><a:rPr lang="ko-KR"/></a:br>' if r == '\n' else '<a:r><a:rPr lang="ko-KR" dirty="0"%s/><a:t>%s</a:t></a:r>' % (' b="1"' if r[0] == '*' else '', r.lstrip('*')) for r in runs)

    def test_order_break_and_notes(self):
        f = self.deck('<p:sp><p:nvPr><p:ph type="title"/></p:nvPr><p:txBody>%s</p:txBody></p:sp><p:sp><p:txBody>%s</p:txBody></p:sp>' % (self.p('첫 장 제목'), self.p('*기계실', '은 24시간', '\n', '곁에서 보살핌')),
                      self.p('네, 대본입니다.') + self.p('발표를 시작합니다.'))
        s = D.load(f).segments
        self.assertEqual([x['where'] for x in s], ['슬라이드 1 · 제목', '슬라이드 1', '슬라이드 1 발표자 노트', '슬라이드 1 발표자 노트', '슬라이드 2'])
        self.assertEqual(s[1]['view'], '기계실│은 24시간⟨줄바꿈⟩곁에서 보살핌')
        out = self.edit(f, {s[1]['id']: ['기계실', ' 24시간 관리', ''], s[2]['id']: None})
        self.assertNotIn('<a:br>', self.part(out, 'ppt/slides/slide2.xml'))
        self.assertEqual(self.part(out, 'ppt/notesSlides/notesSlide1.xml').count('<a:p>'), 1)

    def test_deck_with_other_prefixes(self):
        o = 'http://schemas.openxmlformats.org/'; ns = ' xmlns:x="%spresentationml/2006/main" xmlns:d="%sdrawingml/2006/main" xmlns:q="%sofficeDocument/2006/relationships"' % (o, o, o)
        f = self.deck('', **{'ppt/presentation.xml': '<x:presentation%s><x:sldIdLst><x:sldId id="1" q:id="r2"/></x:sldIdLst></x:presentation>' % ns,
                             'ppt/slides/slide2.xml': '<x:sld%s show="0"><x:sp><x:nvPr><x:ph type="title"/></x:nvPr><x:txBody><d:p><d:r><d:t>제목 글</d:t></d:r></d:p></x:txBody></x:sp></x:sld>' % ns})
        s = D.load(f).segments
        self.assertEqual([(x['where'], x['runs']) for x in s], [('슬라이드 1(숨김) · 제목', ['제목 글'])])
        self.assertIn('<d:t>새 제목</d:t>', self.part(self.edit(f, {s[0]['id']: '새 제목'}), 'ppt/slides/slide2.xml'))

    def test_smartart_drawing_follows_the_data(self):
        data = ''.join('<dgm:t>%s</dgm:t>' % self.p(t) for t in ('검토', '검토', '확인'))
        draw = self.p('검토') + self.p('검토') + self.p('확', '*인')
        f = self.deck('', **{'ppt/diagrams/data1.xml': '<dgm:x>%s</dgm:x>' % data, 'ppt/diagrams/drawing1.xml': '<dsp:x><p:txBody>%s</p:txBody></dsp:x>' % draw})
        ids = [s['id'] for s in D.load(f).segments if '도해' in s['where']]
        x = self.part(self.edit(f, {ids[0]: '기안', ids[1]: '결재', ids[2]: '승인'}), 'ppt/diagrams/drawing1.xml')
        self.assertEqual(re.findall('<a:t>([^<]*)</a:t>', x), ['기안', '결재', '승인', ''])

    def test_box_and_notes_keep_a_paragraph(self):
        f = self.deck('<p:sp><p:txBody><a:bodyPr/>%s</p:txBody></p:sp>' % ''.join(self.p(t) for t in ('가 줄', '나 줄', '다 줄')), self.p('첫 말') + self.p('다음 말'))
        ids = [s['id'] for s in D.load(f).segments][:5]
        for some in (ids[:3], ids[3:]):
            with self.assertRaises(D.Problem):
                self.edit(f, {i: None for i in some})
        self.assertEqual(len(D.load(self.edit(f, {i: None for i in ids[1:4]})).segments), 3)

    def test_drawing_is_the_one_the_data_names(self):
        data = lambda ts, rel='': '<dgm:x>%s%s</dgm:x>' % (''.join('<dgm:t>%s</dgm:t>' % self.p(t) for t in ts), '<dsp:dataModelExt relId="%s"/>' % rel if rel else '')
        f = self.deck('', **{'ppt/slides/_rels/slide1.xml.rels': REL % '<Relationship Id="d" Type="x/diagramData" Target="../diagrams/data1.xml"/>',
                             'ppt/slides/_rels/slide2.xml.rels': REL % '<Relationship Id="d" Type="x/diagramData" Target="../diagrams/data2.xml"/><Relationship Id="w" Type="x/diagramDrawing" Target="../diagrams/drawing1.xml"/>',
                             'ppt/diagrams/data1.xml': data(('기획', '검토')), 'ppt/diagrams/data2.xml': data(('접수', '검토', '완료'), 'w'),
                             'ppt/diagrams/drawing1.xml': '<dsp:x><p:txBody>%s</p:txBody></dsp:x>' % ''.join(self.p(t) for t in ('접수', '검토', '완료'))})
        out = self.edit(f, {'ppt/diagrams/data1.xml#1': '협의', 'ppt/diagrams/data2.xml#0': '신청'})
        self.assertEqual(re.findall('<a:t>([^<]*)<', self.part(out, 'ppt/diagrams/drawing1.xml')), ['신청', '검토', '완료'])

    def test_animated_paragraphs_are_not_deleted(self):
        box = lambda n, *t: '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="x"/></p:nvSpPr><p:txBody>%s</p:txBody></p:sp>' % (n, ''.join(self.p(x) for x in t))
        fx = '<p:timing><p:spTgt spid="3"><p:txEl><p:pRg st="1" end="1"/></p:txEl></p:spTgt></p:timing>'
        f = self.deck(box(3, '움직임 하나', '움직임 둘') + box(4, '그냥 하나', '그냥 둘') + fx)
        s = [x['id'] for x in D.load(f).segments]
        with self.assertRaises(D.Problem) as e:
            self.edit(f, {s[0]: None})
        self.assertIn('애니메이션', str(e.exception)); self.edit(f, {s[2]: None})

    def test_text_on_layouts_is_reported(self):
        def deck(shape):
            return self.deck(self.p('글'), **{'ppt/slides/_rels/slide2.xml.rels': REL % '<Relationship Id="y" Type="x/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>', 'ppt/slideLayouts/slideLayout1.xml': '<p:sldLayout><p:sp>%s</p:sp></p:sldLayout>' % shape})
        self.assertFalse(any('레이아웃' in w for w in D.load(deck('<p:nvPr><p:ph type="title"/></p:nvPr><a:t>제목을 입력하십시오</a:t>')).warnings))
        self.assertTrue(any('레이아웃' in w for w in D.load(deck('<a:t>대외비 표시</a:t>')).warnings))


class Xlsx(Base):
    def book(self, sst, sheet, **extra):
        files = {'xl/workbook.xml': '<workbook><sheets><sheet name="현황" r:id="r1"/></sheets><calcPr calcId="1"/></workbook>',
                 'xl/_rels/workbook.xml.rels': REL % '<Relationship Id="r1" Type="x/worksheet" Target="worksheets/sheet1.xml"/>',
                 'xl/worksheets/sheet1.xml': '<worksheet><sheetData>%s</sheetData></worksheet>' % sheet}
        if sst:
            files['xl/sharedStrings.xml'] = '<sst>%s</sst>' % ''.join('<si><t>%s</t></si>' % t if t else '<si><t/></si>' for t in sst)
        files.update(extra)
        return self.pack('표.xlsx', files)

    def test_hidden_sheet_is_announced(self):
        book = '<workbook><sheets><sheet name="현황" r:id="r1"/><sheet name="원가" state="%s" r:id="r1"/></sheets></workbook>'
        for state, seen in (('hidden', True), ('veryHidden', True), ('visible', False)):
            f = self.book(['점검을 마쳤다.'], '<row><c r="A1" t="s"><v>0</v></c></row>', **{'xl/workbook.xml': book % state})
            self.assertEqual(any('숨긴 시트' in w and '원가' in w for w in D.load(f).warnings), seen)

    def test_addresses_locks_and_recalculation(self):
        f = self.book(['업무', '', '완료', '점검을 마쳤습니다.'], '<row><c r="A1" t="s"><v>0</v></c><c r="B1" s="1"/><c r="C1" t="s"><v>2</v></c></row>'
                      '<row><c r="A2" t="s"><v>3</v></c><c r="B2" t="s"><v>3</v></c><c r="C2"><f>COUNTIF(C1:C1,"완료")</f><v>1</v></c></row>')
        d = D.load(f); by = {''.join(s['runs']): s for s in d.segments}
        self.assertEqual((by['업무']['where'], by['완료']['where'], by['점검을 마쳤습니다.']['where']), ('현황!A1', '현황!C1', '현황!A2, 현황!B2'))
        self.assertEqual(by['완료']['locked'], '수식')
        with self.assertRaises(D.Problem):
            self.edit(f, {by['완료']['id']: '종료'})
        self.assertIn('fullCalcOnLoad="1"', self.part(self.edit(f, {by['점검을 마쳤습니다.']['id']: '점검 완료함'}), 'xl/workbook.xml'))

    def test_inline_strings(self):
        f = self.book(None, '<row><c r="A1" t="inlineStr"><is><t>장비 도입을 마쳤습니다.</t></is></c></row>')
        s = D.load(f).segments
        self.assertEqual((s[0]['where'], s[0]['runs']), ('현황!A1', ['장비 도입을 마쳤습니다.']))


    def test_absurd_cell_number_is_a_clean_message(self):
        f = self.book(['업무'], '<row><c r="A1" t="s"><v>%s</v></c></row>' % ('9' * 5000))
        code, out, err = self.cli('extract', f)
        self.assertEqual((code, 'Traceback' in err, 'ValueError' in err), (2, False, False)); self.assertIn('손상', err)
        self.assertEqual(D.load(self.book(['업무'], '<row><c r="A1" t="s"><v></v></c><c r="B1" t="s"/><c r="C1" t="s"><v>0</v></c></row>')).segments[0]['where'], '현황!C1')

    def test_line_breaks_inside_a_cell(self):
        f = self.book(['점검하였음\n이상 없음', '한 줄'], '<row><c r="A1" t="s"><v>0</v></c><c r="A2" t="s"><v>1</v></c></row>')
        out = self.edit(f, {'xl/sharedStrings.xml#0': '점검함\n이상 없음'})
        self.assertIn('<t>점검함\n이상 없음</t>', self.part(out, 'xl/sharedStrings.xml')); self.assertNotIn('줄바꿈', json.dumps(D.check(f, out), ensure_ascii=False))
        self.assertIn('줄바꿈', D.check(f, self.edit(f, {'xl/sharedStrings.xml#0': '점검함, 이상 없음'}))['뜻을 확인할 곳'][0])
        self.assertIn('점검하였음\\n이상 없음', self.cli('extract', f)[1])
        for bad in ({'xl/sharedStrings.xml#1': '두\n줄'}, {'xl/sharedStrings.xml#0': '점검함\r\n이상 없음'}):
            with self.assertRaises(D.Problem):
                self.edit(f, bad)

    def test_words_that_formulas_look_for(self):
        rows = '<row><c r="A1" t="s"><v>0</v></c><c r="A2" t="s"><v>1</v></c><c r="A3" t="s"><v>2</v></c><c r="B1"><f>COUNTIF(A1:A9,"*완료*")</f></c></row></sheetData><conditionalFormatting><cfRule><formula>NOT(ISERROR(SEARCH("보류",A2)))</formula></cfRule></conditionalFormatting><sheetData>'
        f = self.book(['1차 완료', '보류한 건', '상태\n(기준일)'], rows, **{'xl/tables/table1.xml': '<table><tableColumn id="1" name="상태_x000a_(기준일)"/></table>'})
        s = D.load(f).segments
        self.assertEqual((s[0]['keep'], s[1]['keep'], s[2]['locked']), (['완료'], ['보류'], '표의 열 이름'))
        for k, t in ((0, '1차 종료'), (1, '미룬 건'), (1, '보류 뒤 완료한 건'), (2, '상태(기준일)')):
            with self.assertRaises(D.Problem):
                self.edit(f, {s[k]['id']: t})
        self.edit(f, {s[0]['id']: '첫 번째 완료', s[1]['id']: '보류 건'})
        for p, t, yes in (('*완료*', '1차 완료됨', 1), ('완료*', '1차 완료', 0), ('*완료', '1차 완료', 1), ('가*나*가', '가나', 0), ('a?c', 'abc', 1)):
            self.assertEqual(D.fits(p, t), bool(yes), (p, t))

    def test_printed_header_is_reported(self):
        for t in ('대외비', '&#45824;외비'):
            self.assertTrue(any('머리글' in w for w in D.load(self.book(['글'], '</sheetData><headerFooter><oddHeader>&amp;C%s</oddHeader></headerFooter><sheetData>' % t)).warnings))


class Hwpx(Base):
    def test_layout_cache_and_marks(self):
        body = ('<hs:sec><hp:p><hp:run charPrIDRef="0"><hp:t>이 글은 </hp:t></hp:run><hp:run charPrIDRef="1"><hp:t>굵은</hp:t></hp:run><hp:run charPrIDRef="0"><hp:t> 글<hp:lineBreak/>둘째 줄'
                '<hp:deleteBegin/>지운 글<hp:deleteEnd/></hp:t></hp:run><hp:linesegarray><hp:lineseg textpos="0"/></hp:linesegarray></hp:p>'
                '<hp:p><hp:run charPrIDRef="0"><hp:t>둘째 문단</hp:t></hp:run><hp:linesegarray><hp:lineseg textpos="0"/></hp:linesegarray></hp:p></hs:sec>')
        with zipfile.ZipFile(self.path('a.hwpx'), 'w') as z:
            z.writestr('mimetype', 'application/hwp+zip', zipfile.ZIP_STORED); z.writestr('Contents/section0.xml', body, zipfile.ZIP_DEFLATED)
        d = D.load(self.path('a.hwpx'))
        self.assertEqual(d.segments[0]['view'], '이 글은 │굵은│ 글⟨줄바꿈⟩둘째 줄⟨삭제 표시⟩')
        out = self.edit(self.path('a.hwpx'), {d.segments[0]['id']: ['이 글은 ', '굵은', ' 문장', '다음 줄']})
        x = self.part(out, 'Contents/section0.xml')
        self.assertEqual(x.count('linesegarray>'), 2); self.assertIn('지운 글', x)
        with zipfile.ZipFile(out) as z:
            self.assertEqual((z.infolist()[0].filename, z.infolist()[0].compress_type), ('mimetype', zipfile.ZIP_STORED))

    def test_master_page_is_read(self):
        f = self.pack('m.hwpx', {'Contents/section0.xml': '<hs:sec><hp:p><hp:run><hp:t>본문 글이다.</hp:t></hp:run></hp:p></hs:sec>', 'Contents/masterpage0.xml': '<m><hp:subList><hp:p><hp:run><hp:t>대외비 표시</hp:t></hp:run></hp:p></hp:subList></m>'})
        self.assertEqual([(s['where'], s['runs']) for s in D.load(f).segments], [('구역 1', ['본문 글이다.']), ('바탕쪽', ['대외비 표시'])])
        self.assertIn('내부용 표시', self.part(self.edit(f, {'Contents/masterpage0.xml#0': '내부용 표시'}), 'Contents/masterpage0.xml'))

    def test_check_sees_equations(self):
        a = '<hs:sec><hp:p><hp:run><hp:t>힘은 </hp:t><hp:equation><hp:script>F = 9.8 m</hp:script></hp:equation></hp:run></hp:p></hs:sec>'
        self.assertTrue(D.check(self.pack('a.hwpx', {'Contents/section0.xml': a}), self.pack('b.hwpx', {'Contents/section0.xml': a.replace('9.8', '98')}))['반드시 확인'])


class Web(Base):
    def test_script_code_entities_and_attributes(self):
        f = self.text('a.html', '<p>앞 문단.</p><script>for(i=0;i<n;i++){a("글")}</script>\r\n<p>값이 3 < 5인 <b>경우</b>만 <code>실행</code>한다.</p><IMG ALT="큰 글" src=x>'
                                '<input type=submit value=보내기><a xlink:title="그대로">링크 글</a><td>1,200</td>')
        d = D.load(f)
        texts = [s.get('view') or ''.join(s['runs']) for s in d.segments]
        for t in ('앞 문단.', '값이 3 < 5인 │경우│만 ⟨실행⟩한다.', '큰 글', '보내기'):
            self.assertIn(t, texts)
        self.assertEqual(d.others, [{'where': 'td', 'text': '1,200'}])
        i = self.seg(f, '값이')['id']
        with open(self.edit(f, {i: ['값이 3 < 5일 ', '때', '만 ', '한다.'], self.seg(f, '보내기')['id']: '신청하기'}), encoding='utf-8', newline='') as g:
            x = g.read()
        self.assertIn('<p>값이 3 &lt; 5일 <b>때</b>만 <code>실행</code>한다.</p>', x); self.assertIn('value="신청하기"', x); self.assertIn('</script>\r\n<p>', x)

    def test_cp949_page_keeps_its_encoding(self):
        f = self.text('b.html', '<p>한글 문장</p>', 'cp949')
        with open(self.edit(f, {'n1': '새 문장 — ©'}), 'rb') as g:
            self.assertEqual(g.read().decode('cp949'), '<p>새 문장 &#8212; &#169;</p>')

    def test_scripts_are_never_offered(self):
        x = '<script>\n let title = \'안내 "글"\', alt = "큰 그림";\n</script><style>.b{ title = "가" }</style><a data-x="y title=\'속 글\'" title="겉 글">링크</a><p>글</p>'
        self.assertEqual([''.join(s['runs']) for s in D.load(self.text('s.html', x)).segments], ['겉 글', '링크', '글'])

    def test_code_that_is_never_closed(self):
        page = '<p>첫 글</p><p>값은 <code>x</p><p>계약금은 %s만 원이다.</p><div>또 <kbd>y</div><div>끝 글</div>'
        f = self.text('a.html', page % 100)
        self.assertEqual([s.get('view') or s['runs'][0] for s in D.load(f).segments], ['첫 글', '값은 ⟨x⟩', '계약금은 100만 원이다.', '또 ⟨y⟩', '끝 글'])
        self.assertTrue(D.check(f, self.text('b.html', page % 900))['반드시 확인'])
        g = self.text('c.html', '<p>색 <code><div>한 줄</div><div>두 줄</div></code>이다.</p>'); self.assertEqual(D.load(g).segments[0]['view'], '색 ⟨한 줄두 줄⟩이다.')

    def test_check_sees_code_and_values(self):
        for a in ('<p>금액은 <var>100만 원</var>입니다.</p>', '<td><code>100만 원</code></td>', '<input type="text" value="100만 원">', '<pre>금액 100만 원</pre>', '<option value="가 100">가</option>'):
            self.assertTrue(D.check(self.text('a.html', a), self.text('b.html', a.replace('100', '900')))['반드시 확인'], a)
        self.assertTrue(any('<pre>' in w for w in D.load(self.text('c.html', '<pre>그림 글</pre><p>글</p>')).warnings))

    def test_broken_letter_is_reported(self):
        a, b = ('계약금은 %s만 원이다. 해지할 수 %s다.'.encode() + b'\xff' for _ in 'ab')
        for name, data in (('a.txt', a), ('b.txt', a + b'.'), ('c.html', b'<p>' + a + b'</p>')):
            with open(self.path(name), 'wb') as f:
                f.write(b'x\n' + data)
            with self.assertRaises(D.Problem) as e:
                D.read_text(self.path(name))
            self.assertIn('2번째 줄', str(e.exception))
        for enc in ('utf-16', 'cp949', 'utf-8-sig', 'utf-8'):
            self.assertEqual(D.read_text(self.text('d.txt', '한글 문장이다.', enc))[0], '한글 문장이다.')


class Limits(Base):
    """A small hostile file must be answered quickly; a large honest one must pass."""
    def test_broken_markup_does_not_hang(self):
        self.assertEqual(self.cli('extract', self.text('tags.html', '<p>한글</p>' + '<a ' * 60000))[0], 0)
        self.assertEqual(self.cli('extract', self.text('less.html', '<p>한글</p>' + '<' * 300000))[0], 0)
        self.assertEqual(self.cli('extract', self.text('bang.html', '<p>한글</p>' + '<!x ' * 60000))[0], 0)
        for name, body in (('c.html', '<p>글</p>' + '<!-- ' * 60000), ('s.html', '<script>' * 40000), ('p.html', '<pre>' * 40000)):
            code, _, err = self.cli('extract', self.text(name, body))
            self.assertEqual(code, 2, name); self.assertIn('닫히지 않은', err)
        for body in ('<a ' * 60000, '<!--' * 60000, '<![CDATA[' * 40000, '<?' * 60000, '<w:p><w:r><w:t>글'):
            code, _, err = self.cli('extract', self.pack('broken.docx', {'word/document.xml': '<w:p>' + body}))
            self.assertEqual((code, 'Traceback' in err), (2, False), (body[:9], err))

    def test_comments_and_scripts_browsers_accept(self):
        f = self.text('ok.html', '<!--[if IE]><p>옛 글</p><![endif]--><!--[if !IE]><!--><p>첫 글</p><!--<![endif]--><!--><p>둘째 글</p><script src="a.js"/><p>셋째 글</p><script>"<!--"</script><p>끝 글</p>')
        self.assertEqual([s['runs'][0] for s in D.load(f).segments], ['첫 글', '둘째 글', '셋째 글', '끝 글'])

    def test_other_slow_inputs(self):
        pre = '<w:document %s><w:body>' % W
        docx = {'fields': '<w:p>' + '<w:fldChar w:fldCharType="begin"/><w:fldChar w:fldCharType="separate"/>' * 60000 + '<w:t>가</w:t>' * 60000,
                'pieces': '<w:p>' + '<w:br/><w:r><w:t>가</w:t></w:r>' * 60000 + '</w:p>'}
        for name, body in docx.items():
            code, _, err = self.cli('extract', self.pack(name + '.docx', {'word/document.xml': pre + body}))
            self.assertNotIn('Traceback', err); self.assertIn(code, (0, 2))
        style = self.docx(wr('글'), **{'word/styles.xml': '<w:style w:styleId="1">' * 60000})
        self.assertEqual(self.cli('extract', style)[0], 0)
        cells = {'xl/workbook.xml': '<workbook><sheet name="가" r:id="r1"/></workbook>', 'xl/_rels/workbook.xml.rels': REL % '<Relationship Id="r1" Target="worksheets/sheet1.xml"/>',
                 'xl/sharedStrings.xml': '<sst><si><t>글</t></si></sst>', 'xl/worksheets/sheet1.xml': '<c r="A1">' * 60000}
        self.assertEqual(self.cli('extract', self.pack('cells.xlsx', cells))[0], 0)

    def test_very_long_lines(self):
        for k, (a, ext) in enumerate((('1' * 60000, '.txt'), ('가' * 60000 + ' 끝', '.txt'), ('a@' * 40000, '.txt'), ('1 월 ' * 60000, '.txt'), ('](' * 60000, '.md'), ('```a\n' * 40000, '.md'), ('\n' * 100000, '.md'), ('가\u0301\u0323' * 40000, '.txt'))):
            x, y = self.text('x%d%s' % (k, ext), a + '이다'), self.text('y%d%s' % (k, ext), a + '였다')
            for cmd in ('check', 'diff'):
                code, _, err = self.cli(cmd, x, y); self.assertEqual((code == 2, err), (False, ''), (a[:9], cmd))

    def test_long_tags_and_attributes(self):
        f = self.docx('<w:p><w:r><w:rPr><w:x a="%s"></w:x></w:rPr><w:t>한글</w:t></w:r></w:p>' % ('<w:lang' * 200000)); self.assertEqual(self.cli('extract', f)[0], 0)
        a, b = (self.docx('<w:p><w:r><w:t%s>%s</w:t></w:r></w:p>' % (' ' * 200000, t), name=t + '.docx') for t in ('한글', '한국'))
        self.assertEqual((self.cli('check', a, b)[0], self.cli('diff', a, b)[0]), (0, 0))
        self.assertLess(self.peak(self.docx(wr('글'), '<w:x %s>' % ('""' * 300000))), 20); self.assertLess(self.peak(self.text('q.html', '<p>글</p><a %s>' % ('""' * 300000))), 20)
        self.assertEqual(len(D.load(self.text('ok.html', '<p %s>글</p>' % ' '.join('a%d="b"' % k for k in range(3000)))).segments), 1)

    def test_heavy_workbooks(self):
        def book(sheet, title='가', sheets=None):
            return self.pack('w.xlsx', {'xl/workbook.xml': '<workbook>%s</workbook>' % (sheets or '<sheet name="%s" r:id="r1"/>' % title), 'xl/_rels/workbook.xml.rels': REL % '<Relationship Id="r1" Target="worksheets/sheet1.xml"/>',
                                        'xl/sharedStrings.xml': '<sst><si><t>글</t></si></sst>', 'xl/worksheets/sheet1.xml': sheet})
        self.assertEqual(self.cli('extract', book('<c ' + 'a ' * 320000 + '>' + '<v>0</v>' * 64000))[0], 0)
        self.assertLess(self.peak(book('<c t="s" r="%s"><v>0</v></c>' % ('A' * 20000) * 500)), 60)
        self.assertLess(self.peak(book('<c t="s" r="A1"><v>0</v></c>' * 1000, 'x' * 50000)), 30); self.assertLess(self.peak(book('<c t="inlineStr" r="A1"><is><t>글</t></is></c>' * 1000, 'x' * 50000)), 30)
        self.assertEqual(D.load(book('<c r="A1" t="s"><v>0</v></c>' * 5)).segments[0]['where'], '가!A1, 가!A1, 가!A1 외 2칸')
        self.assertEqual(self.cli('extract', book('<x>%s</x>' % (' ' * 5000000), sheets='<sheet name="s" r:id="r1"/>' * 200))[0], 0)

    def test_one_part_named_many_times(self):
        files = {'ppt/presentation.xml': '<p:presentation>%s</p:presentation>' % ('<p:sldId id="1" r:id="r1"/>' * 2000), 'ppt/_rels/presentation.xml.rels': REL % '<Relationship Id="r1" Target="slides/slide1.xml"/>',
                 'ppt/slides/slide1.xml': '<p:sld>%s<a:p><a:r><a:t>글</a:t></a:r></a:p></p:sld>' % (' ' * 5000000), 'ppt/charts/chart1.xml': '<c:chart/>',
                 'ppt/slides/_rels/slide1.xml.rels': REL % ''.join('<Relationship Id="c%d" Type="x/chart" Target="../charts/chart1.xml"/>' % k for k in range(2000))}
        code, out, _ = self.cli('extract', self.pack('n.pptx', files)); self.assertEqual((code, out.count('차트의 항목')), (0, 1))

    def test_other_compression_and_double_names_are_refused(self):
        for how in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            f = self.docx(wr('글'))
            with zipfile.ZipFile(f, 'a') as z:
                z.writestr('word/media/b.png', b'x' * 1000, compress_type=how)
            self.refused(f, '압축')
        f = self.docx(wr('글'))
        with zipfile.ZipFile(f, 'a') as z, self.assertWarns(UserWarning):
            z.writestr('word/document.xml', 'x')
        self.refused(f, '두 번')

    def test_looking_things_up_has_a_limit_too(self):
        with mock.patch.object(D, 'MAX_TAGS', 500):
            self.refused(self.docx(wr('글'), **{'word/styles.xml': '<w:styles>%s</w:styles>' % ('<a/>' * 1200)}), '너무 큽니다')

    def test_pages_and_texts_without_end(self):
        with mock.patch.object(D, 'MAX_PARAS', 40):
            self.refused(self.text('p.html', '<p>글' * 60), '너무 큽니다')
        a, b = self.text('a.txt', '1\n' * 600), self.text('b.txt', '1\n' * 600 + '2')
        with mock.patch.object(D, 'MAX_LINES', 500), self.assertRaises(D.Problem):
            D.check(a, b)
        a, b = self.text('a.txt', '1 ' * 600 + '가'), self.text('b.txt', '1 ' * 600 + '나')
        with mock.patch.object(D, 'MAX_CHARS', 1000), self.assertRaises(D.Problem):
            D.check(a, b)
        with mock.patch.object(D, 'MAX_CHANGED', 1000), self.assertRaises(D.Problem):
            D.check(a, b)
        for name, body in (('p.html', '<p>가' * 2900000), ('l.txt', '1\n' * 9000000)):
            f = self.text(name, body); self.assertEqual(self.cli(*(['extract', f] if name[0] == 'p' else ['check', f, f]))[0], 2)

    def test_sizes_are_refused_before_reading(self):
        body = '<w:p>%s</w:p>' % wr('글') * 50
        with mock.patch.object(D, 'MAX_TEXT', 2000):
            self.refused(self.docx(body, name='part.docx'), '너무 큽니다'); self.refused(self.text('big.html', '<p>글</p>' * 900), '너무 큽니다')
            self.refused(self.docx(wr('글'), name='sum.docx', **{'word/header%d.xml' % k: '<w:hdr><w:p>%s</w:p></w:hdr>' % wr('머리글' * 20) for k in range(20)}), '너무 큽니다')
        with mock.patch.object(D, 'MAX_PARAS', 40):
            self.refused(self.docx(body, name='paras.docx'), '너무 큽니다')
        with mock.patch.object(D, 'MAX_TAGS', 100):
            self.refused(self.docx(body, name='tags.docx'), '너무 큽니다'); self.refused(self.text('tags.html', '<b>글</b>' * 99), '너무 큽니다')
        with mock.patch.object(D, 'MAX_FILES', 5):
            self.refused(self.docx(wr('글'), name='files.docx', **{'a%d' % k: '' for k in range(9)}), '너무 큽니다')

    def test_bomb_is_refused_but_real_pictures_pass(self):
        with mock.patch.object(D, 'MAX_ALL', 50000):
            self.refused(self.docx(wr('글'), name='bomb.docx', **{'word/media/b.png': b'\0' * 100000}), '너무 큽니다')
            f = self.docx(wr('글이다.'), name='real.docx', **{'word/media/b.png': os.urandom(100000)})
            out = self.edit(f, {'word/document.xml#0': '새 글이다.'})
            with zipfile.ZipFile(f) as a, zipfile.ZipFile(out) as b:
                self.assertEqual(a.read('word/media/b.png'), b.read('word/media/b.png')); self.assertIsNone(b.testzip())

    def test_understated_size_is_not_trusted(self):
        f = self.docx(wr('글' * 5000))
        with open(f, 'rb') as g:
            raw = g.read()
        with zipfile.ZipFile(f) as z:
            size = struct.pack('<L', z.getinfo('word/document.xml').file_size)
        with open(f, 'wb') as g:
            g.write(raw.replace(size, struct.pack('<L', 300)))
        code, _, err = self.cli('extract', f)
        self.assertEqual((code, 'Traceback' in err), (2, False)); self.assertTrue(err.startswith('doctext: '))

    def test_suspicious_names_and_signatures(self):
        for bad in ('../../evil.txt', 'word/../../evil', '/etc/x', 'C:/Windows/x', '..\\evil', '\\\\host\\x'):
            self.refused(self.docx(wr('글'), **{bad: 'x'}), '이름')
        self.assertEqual(len(D.load(self.docx(wr('글'), **{'word/a..b.xml': 'x', 'customXml/..item': 'x'})).segments), 1)
        for d in (D.load(self.docx(wr('글'), **{'_xmlsignatures/sig1.xml': '<Signature/>'})), D.load(self.pack('s.hwpx', {'Contents/section0.xml': '<hp:p/>', 'META-INF/signatures.xml': '<s/>'}))):
            self.assertTrue(any('서명' in w for w in d.warnings))
        self.assertEqual(D.load(self.docx(wr('글'))).warnings, [])

    def test_python_38_syntax(self):
        for p in (SCRIPT, os.path.abspath(__file__)):
            with open(p, encoding='utf-8') as f:
                ast.parse(f.read(), feature_version=(3, 8))


class Check(Base):
    def compare(self, a, b, ext='.txt'):
        return D.check(self.text('a' + ext, a), self.text('b' + ext, b))

    def test_changed_facts_must_be_explained(self):
        for a, b in [('5,000만 달러', '5,000만 원'), ('$500', '₩500'), ('12개월', '12개년'), ('100톤', '100평'), ('3만 명', '3만 건'), ('△3억 원', '3억 원'), ('▲5%', '▼5%'),
                     ('A안은 30%, B안은 50%다.', 'A안은 50%, B안은 30%다.'), ('10 kW', '10 MW'), ('3%p 상승', '3% 상승'), ('Q3 매출', 'Q4 매출'), ('ISO27001 인증', 'ISO27002 인증'),
                     ('네 단계로', '세 단계로'), ('① 접수 ② 심사', '① 접수 ③ 심사'), ('https://a.kr/1 참고', 'https://a.kr/2 참고'), ('-3억 원', '3억 원'), ('2027년 3월', '2027년 4월')]:
            self.assertTrue(self.compare(a, b)['반드시 확인'], (a, b))

    def test_number_words_and_day_words(self):
        for a, b in [('금 삼백만원정', '금 오백만원정'), ('금삼백만원정', '금오백만원정'), ('일억 이천만 원', '이억 이천만 원'), ('만 원', '천 원'), ('이십 명', '삼십 명'), ('수십 명', '수백 명'), ('십여 년', '백여 년'),
                     ('삼 년', '오 년'), ('육개월', '삼개월'), ('열흘 안에', '보름 안에'), ('이틀이 걸린다', '사흘이 걸린다'), ('사흘째', '나흘째'), ('일주일 전', '열흘 전'), ('하루 안에', '이틀 안에'),
                     ('석 달', '넉 달'), ('열두 명', '열세 명'), ('스무 명', '서른 명'), ('삼백만 원', '삼백만 달러'), ('보름치', '이틀치'), ('만 원, 천 명', '천 원, 만 명')]:
            self.assertTrue(self.compare(a, b)['반드시 확인'], (a, b))

    def test_same_number_in_other_words_is_no_must(self):
        for a, b in [('삼백만 원', '300만 원'), ('삼백만 원', '3,000,000원'), ('일억 이천만 원', '1억 2,000만 원'), ('3천만 원', '3,000만 원'), ('이틀', '2일'), ('보름 안에', '15일 안에'), ('열흘간', '10일간'), ('일주일', '1주일'),
                     ('이십 명', '스무 명'), ('일 년', '1년'), ('석 달', '3개월'), ('하루 3회', '1일 3회'), ('1.5억 원', '15,000만 원'), ('5 천만 원', '5천만 원'), ('십여 명', '10여 명')]:
            self.assertEqual(self.compare(a, b)['반드시 확인'], [], (a, b))

    def test_words_that_only_look_like_numbers(self):
        for w in ('한번 보자', '세상이 넓다', '이사 명단', '이사가 왔다', '사이 원만한 관계', '일이 많다', '이 일은 급하다', '이 건은 끝났다', '사회 일반', '만일 사람이 다치면', '만일 건의가 있으면', '천장이 높다', '조원이 모였다', '백일장에 나갔다',
                  '십분 활용한다', '이만 줄입니다', '입장을 천명하고', '만년 하위', '젊은 세대를 위한', '회원에 한해 준다', '열대 지방', '보름달이 떴다', '하루빨리 끝낸다', '오늘 하루 고생했다', '이미 일이 만든', '오차가 크다', '일조 시간이 길다', '이조 시대', '만점을 받았다',
                  '그것만 원한다', '할 수 만 있다면', 'AI만 일을 한다', '“가”만 원한다', '조사 권한', '조사 쪽 의견', '한쪽 벽', '열주 사이', '입장을 천명했다', '일만 건의한다', '천만에요', '만 대신'):
            self.assertEqual(D.numbers(w), [], w); self.assertEqual(self.compare('비용은 3억 원이다. ' + w, '비용은 3억 원이다.')['반드시 확인'], [], w)

        self.assertEqual(D.numbers('만 세 살 아이가 두 번, 금 삼백만원정을'), [('3', '살', '세 살'), ('2', '회', '두 번'), ('300만', '원', '금 삼백만원')])

    def test_units_at_the_end_of_a_sentence(self):
        for a, b in [('보증금은 1억 원이다', '보증금은 1억 달러다'), ('1억 원인 계약', '1억 달러인 계약'), ('기간이 2년인 과제', '기간이 2개월인 과제'), ('오류는 3개다', '오류는 3배다'), ('100만 원대다', '100만 달러대다'), ('3개월뿐이다', '3년뿐이다'),
                     ('5억 원쯤 든다', '5억 달러쯤 든다'), ('10포인트 올랐다', '10퍼센트 올랐다'), ('500미터 떨어져', '500킬로미터 떨어져'), ('500그램', '500킬로그램'), ('수수료는 5%입니다', '수수료는 5입니다'), ('30만 원입니다', '30만입니다'),
                     ('100제곱미터이다', '100평이다'), ('2리터입니다', '2갤런입니다')]:
            self.assertTrue(self.compare(a, b)['반드시 확인'], (a, b))
        for a, b in [('3~4일', '3일~4일'), ('5~10%', '5%~10%'), ('3개 부서', '세 부서'), ('2개의 방안', '두 방안'), ('두 가지 방안', '두 방안'), ('5킬로그램', '5kg'), ('30㎡', '30제곱미터'), ('10:00부터 12:30까지', '10시부터 12시 30분까지'), ('09:00', '9시'), ('이백 가구', '200가구'), ('세 살', '3세'), ('주 40시간', '주당 40시간'), ('두 분기', '2분기')]:
            self.assertEqual(self.compare(a, b)['반드시 확인'], [], (a, b))
        self.assertEqual(D.numbers('2 개인정보와 3 시스템, 제4 시대'), [('2', '', '2'), ('3', '', '3'), ('4', '', '4')])

    def test_number_words_before_any_noun(self):
        for a, b in [('세 부서가 맡는다', '네 부서가 맡는다'), ('서너 명이다', '대여섯 명이다'), ('삼 주 안에', '사 주 안에'), ('칠 퍼센트를', '오 퍼센트를'), ('가운데 둘은', '가운데 셋은'), ('매주 한다', '매달 한다'), ('한 달에 두 번', '하루에 두 번')]:
            self.assertTrue(self.compare(a, b)['반드시 확인'], (a, b))
        for a, b in [('서너 명', '3~4명'), ('여러 개를 한번에 올린다', '여러 개를 한 번에 올린다'), ('다시 한번 확인', '한 번 더 확인'), ('지난 한해 동안', '지난 한 해 동안'), ('한 달에 한 번', '매달 한 번'), ('하루에 한 번', '날마다 한 번'), ('월 2회', '매월 두 번'), ('매년', '해마다')]:
            self.assertEqual(self.compare(a, b)['반드시 확인'], [], (a, b))
        for w in ('사 주는 선물', '이 일 뒤에', '둘 다 좋다', '매달린 등', '할 일이 많다', '열 발생', '매일경제'):
            self.assertEqual(D.numbers(w), [], w)

    def test_every_way_to_say_no(self):
        for a, b in [('환불해 드리지 못합니다', '환불해 드립니다'), ('끝내지 못했습니다', '끝냈습니다'), ('의무가 아닙니다', '의무입니다'), ('정식이 아닌 제품', '정식인 제품'), ('뛰지 마시기 바랍니다', '뛰시기 바랍니다'), ('만지지 말아 주세요', '만져 주세요'),
                     ('보내면 안됩니다', '보내면 됩니다'), ('안 보냅니다', '보냅니다'), ('신청이 불필요합니다', '신청이 필요합니다'), ('부가세 불포함', '부가세 포함'), ('불합격입니다', '합격입니다'), ('무제한 요금제', '제한 요금제')]:
            self.assertIn('부정', self.compare(a, b)['뜻을 확인할 곳'][0], (a, b))
        for a, b in [('설치 과정 없이 쓴다', '설치하지 않고 쓴다'), ('이용이 불가합니다', '이용할 수 없습니다'), ('끊임없이 애쓴다', '계속 애쓴다'), ('잘못을 고친다', '틀린 곳을 고친다'), ('비용뿐만 아니라 품질까지 본다', '비용과 품질을 본다'), ('무상 점검', '무료 점검')]:
            self.assertEqual(self.compare(a, b)['뜻을 확인할 곳'], [], (a, b))

    def test_words_that_exclude_each_other(self):
        for a, b in [('복구를 시작합니다', '복구를 마칩니다'), ('준공일로부터', '계약일로부터'), ('발주기관이 부담합니다', '수행사가 부담합니다'), ('다음 달 초에', '다음 달 말에'), ('매출이 줄었습니다', '매출이 늘었습니다'), ('일주일 안에만 받습니다', '일주일 안에 받습니다'),
                     ('월요일에 엽니다', '화요일에 엽니다'), ('베타 단계입니다', '정식 출시했습니다'), ('오전 10시', '오후 10시'), ('홍길동 팀장이 승인', '성춘향 팀장이 승인'), ('국내 서버에', '국내외 서버에'), ('합격한 뒤 준다', '합격하기 전에 준다'), ('식후에', '식전에'),
                     ('3월 1일 이전 가입자', '3월 1일 이후 가입자'), ('상반기에', '하반기에'), ('올해 개통', '내년에 개통'), ('당일 발송', '다음 날 발송'), ('100명이 넘었다', '100명에 가까웠다'), ('부가세 별도입니다', '부가세 포함입니다'), ('시공사가 낸다', '시행사가 낸다'),
                     ('반드시 원본으로', '되도록 원본으로'), ('회사가 책임집니다', '회사가 돕겠습니다'), ('접수된 상태', '승인된 상태'), ('초당 20장', '분당 20장'), ('수입 품목', '수출 품목'), ('이용은 늘고 민원은 줄었다', '이용은 줄고 민원은 늘었다')]:
            self.assertTrue(self.compare(a, b)['뜻을 확인할 곳'], (a, b))
        for a, b in [('작업이 완료되면', '작업이 끝나면'), ('7일 이내에', '7일 안에'), ('약 30분', '30분쯤'), ('회원에 한해 준다', '회원에게만 준다'), ('중요하다고 할 수 있습니다', '중요합니다'), ('만족도 향상에', '만족도가 높아지도록'), ('전체 예산은 1억 원', '예산은 모두 1억 원'),
                     ('계약일정과 운영사업', '계약하는 날과 사업'), ('구매 후 등록', '구매하고 등록')]:
            self.assertEqual(self.compare(a, b)['뜻을 확인할 곳'], [], (a, b))

    def test_names_that_changed_places(self):
        for a, b in [('A사가 60%, B사가 40%를 낸다.', 'B사가 60%, A사가 40%를 낸다.'), ('영업팀이 3월에, 개발팀이 5월에 시작한다.', '개발팀이 3월에, 영업팀이 5월에 시작한다.'), ('서울은 완료했고 부산은 검토 중이다.', '부산은 완료했고 서울은 검토 중이다.'),
                     ('본사는 대전에 있고 공장은 판교에 있다.', '본사는 판교에 있고 공장은 대전에 있다.'), ('총무과는 재무과에 돈을 준다.', '재무과는 총무과에 돈을 지급한다.')]:
            self.assertIn('자리', self.compare(a, b)['뜻을 확인할 곳'][0], (a, b))
        for a, b in [('회의는 본사에서 3시에 엽니다.', '회의는 3시에 본사에서 엽니다.'), ('자료를 모아 보고서를 쓴다.', '보고서를 쓰려고 자료를 모은다.'), ('본사는 서울에, 공장은 부산에 있다.', '공장은 부산에, 본사는 서울에 있다.')]:
            self.assertEqual(self.compare(a, b)['뜻을 확인할 곳'], [], (a, b))

    def test_weighty_words_and_parties_are_listed(self):
        for a, b in [('사과드립니다', '양해 바랍니다'), ('개인정보가 유출되었다', '개인정보가 노출되었다'), ('갑은 을에게 대금을 준다', '을은 갑에게 대금을 준다'), ('갑이 부담한다', '을이 부담한다'), ('“갑”의 책임', '“을”의 책임'),
                     ('임대인이 고친다', '임차인이 고친다'), ('영업팀이 부담한다', '인사팀이 부담한다')]:
            self.assertTrue(self.compare(a, b)['뜻을 확인할 곳'], (a, b))
        for a, b in [('문서을 갑자기 고침', '문서를 갑자기 고침'), ('AI을 쓴다', 'AI를 쓴다'), ("'문서'을 본다", "'문서'를 본다"), ('을지로에서 만난다', '종로에서 만난다'), ('팀이 일한다', '팀은 일한다')]:
            self.assertEqual(self.compare(a, b)['뜻을 확인할 곳'], [], (a, b))

    def test_result_line_is_never_an_all_clear(self):
        for a, b, n in [('해가 진다', '달이 뜬다', 1), ('가.\n나.\n다.\n라.', '가.\n마.\n바.\n라.', 2), ('영업팀이 부담', '인사팀이 부담', 1), ('이틀', '사흘', 1), ('같다', '같다', 0)]:
            r = self.compare(a, b); self.assertEqual(r['바뀐 문단'], n)
            self.assertIn('바뀐 문단 %d곳' % n, r['결과']); self.assertIn('읽어야', r['결과'])
            if not r['반드시 확인'] and not r['뜻을 확인할 곳']:
                self.assertIn('숫자·단위·주소·구조', r['결과'])

    def test_lost_negation_and_status_are_listed(self):
        for a, b in [('불가능하다', '가능하다'), ('환불 불가 상품', '환불 상품'), ('공유하면 안 된다', '공유하면 된다'), ('저장하지 말아야 한다', '저장해야 한다'), ('반출을 금지한다', '반출을 허용한다'),
                     ('미승인 장비', '승인 장비'), ('비공개 자료', '공개 자료'), ('무상 점검', '유상 점검'), ('도입을 검토한다', '도입한다'), ('약 30명', '30명'), ('10명 이상', '10명'),
                     ('A는 지원하지 않는다.\nB는 지원한다.', 'A는 지원한다.\nB는 지원하지 않는다.')]:
            self.assertTrue(self.compare(a, b)['뜻을 확인할 곳'], (a, b))

    def test_harmless_edits_raise_no_must(self):
        for a, b in [('2회 실시', '두 번 실시'), ('1000명', '1,000명'), ('30퍼센트', '30%'), ('2026-12-25', '2026년 12월 25일'), ('2 대상 지역', '2 사업 대상 지역'), ('3~4일', '3-4일'), ('4 시스템을', '4 체계를')]:
            self.assertEqual(self.compare(a, b)['반드시 확인'], [], (a, b))

    def test_number_from_elsewhere_is_told_apart(self):
        r = self.compare('표: 1.9%에서 0.7%로\n많이 줄었다', '표: 1.9%에서 0.7%로\n0.7%로 줄어 목표 0.5%에 근접했다')
        self.assertEqual(r['반드시 확인'][0]['숫자']['새로 생김'], ['0.7', '0.5 (원본에 없는 값)'])

    def test_structure(self):
        self.assertTrue(self.compare('- 가\n- 나\n', '- 가\n', '.md')['반드시 확인'])
        self.assertTrue(self.compare('가 | 나\n--- | ---\n다 | 라\n마 | 바\n', '가 | 나\n--- | ---\n다 | 라\n', '.md')['반드시 확인'])
        self.assertTrue(self.compare('이름,상태\n가,"나, 다"\n', '이름,상태\n가,나, 다\n', '.csv')['반드시 확인'])
        self.assertTrue(self.compare('가.\n\n책임은 발주처가 진다.\n', '가.\n')['뜻을 확인할 곳'])
        self.assertTrue(self.compare('<td>매출</td><td>1,200</td>', '<td>매출</td><td>1,500</td>', '.html')['반드시 확인'])
        self.assertEqual(self.compare('가.\n나.', '가.\n나.')['반드시 확인'], [])

    def test_far_apart_edits_are_lined_up(self):
        a = ['%d번째 줄이다.' % k for k in range(3000)]; b = [x.replace('줄', '문장') if k % 2 else x for k, x in enumerate(a) if k != 700]
        ops = D.changed(a, b); self.assertEqual(len(ops), 1499)
        rows = [a[i:j] for i, j, _, _ in ops]; self.assertIn(['699번째 줄이다.', '700번째 줄이다.', '701번째 줄이다.'], rows)
        two = ['가', '나'] * 300
        self.assertEqual(D.changed(two + ['끝'], two[:100] + ['새 줄'] + two[100:] + ['끝']), [(100, 100, 100, 101)])
        with mock.patch.object(D, 'MAX_STEPS', 10):
            self.assertEqual(D.changed(['가', '나', '가', '다', '라'], ['가', '마', '나', '가', '나', '라']), [(1, 4, 1, 5)])
        with mock.patch.object(D, 'MAX_STEPS', 24):                # one short stretch must not use up what the next one may spend
            self.assertEqual(len(D.changed(['가', '가', '나', '끝1', '다', '다', '라'], ['가', '나', '가', '끝1', '다', '라', '다'])), 4)

    def test_long_repetitive_text_is_fast(self):
        import time
        a = '\n'.join('담당자가 %d번 창고의 재고를 확인하고 결과를 적는다.' % (i % 7) for i in range(4000)); t = time.time()
        self.compare(a, a.replace('확인하고 결과를', '점검하고 결과를')); self.assertLess(time.time() - t, 20)


class Command(Base):
    def run_(self, *argv):
        old = sys.stdout; sys.stdout = io.StringIO()
        try:
            return D.run(list(argv)), sys.stdout.getvalue()
        finally:
            sys.stdout = old

    def test_words_that_only_look_like_limits(self):
        a = self.text('a1.md', '하늘 한번 보기 어렵다. 이상한 점을 넘어 그 이상의 가치를 준다.\n'); b = self.text('b1.md', '하늘 보기 어렵다. 가치를 준다.\n')
        r = json.dumps(D.check(a, b), ensure_ascii=False)
        self.assertNotIn('한번 (', r); self.assertNotIn('범위', r); self.assertEqual(D.check(a, b)['반드시 확인'], [])
        c = self.text('c1.md', '한 번에 10개 이상 산다.\n'); d = self.text('d1.md', '10개 산다.\n')
        self.assertIn('범위', json.dumps(D.check(c, d), ensure_ascii=False)); self.assertTrue(D.check(c, d)['반드시 확인'])

    def test_guards(self):
        f = self.docx(wr('글이다.')); e = self.text('e.json', '\ufeff' + json.dumps({'word/document.xml#0': {'runs': ['새 글']}}))
        for argv in (['extract', f, '-o', f], ['apply', f, e, '-o', f], ['extract', self.path('없음.docx')], ['extract', self.text('a.hwp', 'x')], ['extract', self.text('b.docx', 'x')],
                     ['apply', f, self.text('bad.json', '{'), '-o', self.path('z.docx')], ['apply', f, e, '-o', self.path('없는폴더/z.docx')]):
            with self.assertRaises(D.Problem):
                self.run_(*argv)
        out = self.path('out.docx')
        self.assertEqual(self.run_('apply', f, e, '-o', out)[0], 0)
        with self.assertRaises(D.Problem):
            self.run_('apply', f, e, '-o', out)
        self.run_('apply', f, e, '-o', out, '--force')
        for bad in ({'word/document.xml#0': '가\x0b나'}, {'word/document.xml#0': ['가', '나']}, {'x#1': '가'}):
            with self.assertRaises(D.Problem):
                D.load(f).apply(bad, self.path('q.docx'))
        self.assertIn('| 본문 | 글이다. | 새 글 |', self.run_('diff', f, out)[1])

    def test_no_output_is_overwritten_without_force(self):
        f = self.docx(wr('글이다.')); g = self.docx(wr('새 글이다.'), name='나.docx')
        for name, argv in (('s.json', ['extract', f]), ('c.json', ['check', f, g]), ('d.md', ['diff', f, g])):
            out = self.text(name, '남의 글')
            with self.assertRaises(D.Problem) as e:
                self.run_(*(argv + ['-o', out]))
            self.assertIn('--force', str(e.exception))
            with open(out, encoding='utf-8') as h:
                self.assertEqual(h.read(), '남의 글')
            self.run_(*(argv + ['-o', out, '--force']))
            with open(out, encoding='utf-8') as h:
                self.assertIn({'s.json': '글이다', 'c.json': '바뀐 문단', 'd.md': '새 글'}[name], h.read())
            with self.assertRaises(D.Problem):
                self.run_(*(argv + ['-o', f, '--force']))

    def test_file_made_meanwhile_is_not_overwritten(self):
        out = self.path('late.json')
        with self.assertRaises(D.Problem), D.saving(out) as f:
            f.write(b'mine'); self.text('late.json', '남의 글')
        with open(out, encoding='utf-8') as g:
            self.assertEqual(g.read(), '남의 글')
        self.assertEqual(os.listdir(self.dir.name), ['late.json'])
        new, done, gate = self.path('new.json'), [], threading.Barrier(4)

        def work(k):
            try:
                with D.saving(new) as f:
                    f.write(b'%d' % k); gate.wait()
                done.append(k)
            except D.Problem:
                pass
        ts = [threading.Thread(target=work, args=(k,)) for k in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        with open(new) as f:
            self.assertEqual([int(f.read())], done)
        with mock.patch.object(D.os, 'replace', side_effect=OSError('x')), mock.patch.object(D.os, 'rename', side_effect=OSError('x')), self.assertRaises(OSError):
            D.save(self.path('gone.json'), b'x')
        with mock.patch.object(D.os, 'name', 'posix'), self.assertRaises(D.Problem):      # the way of the other systems
            D.save(out, b'x')
        with mock.patch.object(D.os, 'name', 'posix'):
            D.save(self.path('gone.json'), b'x')
        os.remove(self.path('gone.json'))
        self.assertEqual(sorted(os.listdir(self.dir.name)), ['late.json', 'new.json'])

    def test_temporary_file_is_unique_and_removed(self):
        f = self.docx(wr('글이다.')); e = self.text('e.json', '{"word/document.xml#0": "새 글이다."}'); out = self.path('out.docx'); mine = self.text('out.docx.tmp', '내 글')
        self.run_('apply', f, e, '-o', out)
        with open(mine, encoding='utf-8') as g:
            self.assertEqual(g.read(), '내 글')
        before = sorted(os.listdir(self.dir.name))
        with mock.patch.object(D.os, 'replace', side_effect=OSError('x')), self.assertRaises(OSError):
            self.run_('apply', f, e, '-o', out, '--force')
        with mock.patch.object(D.shutil, 'copyfileobj', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_('apply', f, e, '-o', out, '--force')
        self.assertEqual(sorted(os.listdir(self.dir.name)), before); self.assertEqual(D.load(out).segments[0]['runs'], ['새 글이다.'])


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8'); sys.stderr.reconfigure(encoding='utf-8')
    unittest.main(verbosity=1)
