"""Render the paired sections of the package README as a bilingual offline guide."""
import re
from pathlib import Path

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas


def sections(source):
    pages = []
    for block in source.split('\n## ')[1:]:
        title, *entries = block.strip().split('\n### ')
        zh, en = title.strip().split(' | ')
        rows = []
        for entry in entries:
            heading, chinese, english = entry.strip().split('\n\n')
            left, right = heading.split(' | ')
            if not all((left, right, chinese, english)) or '\n' in chinese + english:
                raise ValueError('Expected a bilingual section under ' + heading)
            rows.append(((left, chinese), (right, english)))
        if len(rows) != 4:
            raise ValueError('Expected four sections under ' + title)
        pages.append(((zh, en), rows))
    if len(pages) != 6:
        raise ValueError('Expected six user guide chapters')
    return pages


def runs(line):
    for part in re.findall(r'[ -~]+|[^ -~]+', line):
        yield part, 'Helvetica' if part.isascii() else 'STSong-Light'


def lines(text, size, width):
    line = ''
    for token in re.findall(r'[!-~]+|\s+|.[，。、“”？）]*', text):
        proposed = line + token
        if sum(pdfmetrics.stringWidth(s, f, size) for s, f in runs(proposed)) > width:
            if not line or sum(pdfmetrics.stringWidth(s, f, size) for s, f in runs(token)) > width:
                raise ValueError('Guide token too long: ' + token)
            yield line.rstrip()
            line = ''
        line += token if line else token.lstrip()
    yield line.rstrip()


def write_manual(source, output, label):
    pages = sections(Path(source).read_text(encoding='utf-8'))
    if not re.fullmatch(r'AI_CAD_v\d+\.\d+\.\d+_\d{8}', label):
        label = 'Development build'
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    width, height = landscape(A4)
    pdf = Canvas(str(output), pagesize=(width, height), invariant=1)
    pdf.setTitle('AI CAD | Steering wheel armature user guide')
    pdf.setAuthor('AI CAD')
    ink, teal, body = map(HexColor, ('#102D46', '#006E70', '#233E52'))
    columns = (47, 438)
    for n, (titles, rows) in enumerate(pages, 1):
        pdf.bookmarkPage(str(n))
        pdf.addOutlineEntry(titles[1], str(n))
        pdf.setFillColor(teal)
        pdf.rect(0, height-6, width, 6, fill=1, stroke=0)
        pdf.setFont('Helvetica-Bold', 10)
        pdf.drawString(columns[0], 560, 'AI CAD    /    CATIA V5')
        pdf.drawRightString(width-38, 560, 'USER GUIDE     /     %02d' % n)
        pdf.setFillColor(ink)
        for x, title, font in zip(columns, titles, ('STSong-Light', 'Helvetica-Bold')):
            pdf.setFont(font, 21)
            pdf.drawString(x, 522, title)
        pdf.setStrokeColor(HexColor('#C4D9DE'))
        pdf.setLineWidth(.65)
        for i, pair in enumerate(rows):
            y = 500 - i*112
            pdf.line(28, y, width-32, y)
            pdf.setFillColor(teal)
            pdf.setFont('Helvetica-Bold', 9)
            pdf.drawString(23, y-21, '%02d' % (i+1))
            for x, (heading, text), font in zip(columns, pair, ('STSong-Light', 'Helvetica-Bold')):
                pdf.setFillColor(teal)
                pdf.setFont(font, 13)
                pdf.drawString(x, y-21, heading)
                pdf.setFillColor(body)
                for j, line in enumerate(lines(text, 10.5, 363)):
                    if j >= 5:
                        raise ValueError('Guide section exceeds page space: ' + heading)
                    paragraph = pdf.beginText(x, y-40-j*14)
                    for part, face in runs(line):
                        paragraph.setFont(face, 10.5)
                        paragraph.textOut(part)
                    pdf.drawText(paragraph)
        pdf.line(28, 52, width-32, 52)
        pdf.setFont('Helvetica', 9)
        pdf.drawString(columns[0], 29, label)
        pdf.drawRightString(width-38, 29, '%02d    /    %02d' % (n, len(pages)))
        pdf.showPage()
    pdf.save()
