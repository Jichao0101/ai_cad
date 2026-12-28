"""从交付包中文说明生成可离线阅读的用户指南。"""
import os
import re
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

TITLE = 'AI CAD 方向盘绘制插件用户指南'
FILENAME = '用户指南.pdf'
FIGURES = {


    '打开方向盘设计面板': ('toolbar.png', '红框内为 AI CAD 方向盘按钮，工具栏位置可随布局变化。'),
    '查看当前设计': ('armature.png', '方向盘骨架示例。实际外形取决于您的设计资料。'),
}


def sections(source):
    intro, *parts = source.strip().split('\n## ')
    if intro.strip() != f'# {TITLE}\n\n[打开用户指南]({FILENAME})' or not parts:
        raise ValueError('请检查指南标题、链接和章节')
    pages = []
    for part in parts:
        lead, *entries = part.strip().split('\n### ')
        title, summary = lead.strip().split('\n\n')
        rows = []
        for entry in entries:
            heading, *paragraphs = entry.strip().split('\n\n')
            if not paragraphs or any(not p.strip() or '\n' in p for p in paragraphs):
                raise ValueError('请检查指南段落：' + heading)
            rows.append((heading, paragraphs))
        if not rows or any('|' in s or not re.search('[一-龥]', s)
                           for s in (title, summary, *(x for h, ps in rows for x in [h, *ps]))):
            raise ValueError('指南仅使用中文标题和正文')
        pages.append((title, summary, rows))
    return pages


def lines(text, size, width):
    line = ''
    for token in re.findall(r'[!-~]+[，。、“”？）]*|\s+|[“（]?.[，。、”？）！]*', text):
        if pdfmetrics.stringWidth(line + token, 'Guide', size) > width:
            if not line or pdfmetrics.stringWidth(token, 'Guide', size) > width:
                raise ValueError('指南文字超出行宽：' + token)
            yield line.rstrip()
            line = ''
        line += token if line else token.lstrip()
    if line:
        yield line.rstrip()


def write_manual(source, output, label):
    pages = sections(Path(source).read_text(encoding='utf-8'))
    fonts = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
    for family, file in [('Guide', 'msyh.ttc'), ('GuideBold', 'msyhbd.ttc')]:
        pdfmetrics.registerFont(TTFont(family, str(fonts/file)))
    w, h = A4
    left, right = 45, w-45
    area = right-left
    pdf = Canvas(str(output), pagesize=A4, invariant=1)
    pdf.setTitle(TITLE)
    pdf.setAuthor('AI CAD')
    ink, teal, body, muted, rule, tint = map(HexColor, (
        '#102D46', '#006960', '#223E54', '#496477', '#CFDFE2', '#E8F5F2'))
    version = re.fullmatch(r'AI_CAD_(v\d+\.\d+\.\d+)_\d{8}', label)
    edition = version.group(1) if version else '试用版'

    def draw(x, y, text, size, color=body, bold=False):
        font = 'GuideBold' if bold else 'Guide'
        if x + pdfmetrics.stringWidth(text, font, size) > right+1:
            raise ValueError('指南文字过宽：' + text)
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        pdf.drawString(x, y, text)

    def picture(key, y):
        file, caption = FIGURES[key]
        img = ImageReader(str(Path(__file__).with_name('guide_assets')/file))
        iw, ih = img.getSize()
        if file == 'toolbar.png':
            # 直接嵌入实拍图，用 PDF 裁剪框显示右上角，避免缩小时看不清图标。
            scale, width, height = .76, 158, 90
            x = (w-width)/2
            pdf.saveState()
            crop = pdf.beginPath()
            crop.rect(x, y-height, width, height)
            pdf.clipPath(crop, stroke=0)
            pdf.drawImage(img, x+width-iw*scale, y-ih*scale, iw*scale, ih*scale)
            pdf.setStrokeColor(HexColor('#D21F36'))
            pdf.setLineWidth(1.6)
            pdf.rect(x+width-41*scale, y-79*scale, 36*scale, 36*scale)
            draw(x+12,y-49,'方向盘按钮   →',11,HexColor('#FFFFFF'),True)
            pdf.restoreState()
            draw((w-pdfmetrics.stringWidth(caption, 'Guide', 9))/2, y-height-15, caption, 9, muted)
            return y-height-25
        height = 212
        width = height*iw/ih
        x = (w-width)/2
        pdf.setStrokeColor(rule)
        pdf.rect(x-1, y-height-1, width+2, height+2)
        pdf.drawImage(img, x, y-height, width, height)

        draw((w-pdfmetrics.stringWidth(caption, 'Guide', 9))/2, y-height-16, caption, 9, muted)
        return y-height-30

    for n, (title, summary, rows) in enumerate(pages, 1):
        pdf.bookmarkPage(str(n))
        pdf.addOutlineEntry(title, str(n))
        pdf.setFillColor(teal)
        pdf.rect(left, h-46, 4, 14, fill=1, stroke=0)
        draw(left+12, h-44, TITLE, 11, teal, True)
        draw(left, h-98, title, 25, ink, True)
        y = h-129
        for line in lines(summary, 11.5, area):
            draw(left, y, line, 11.5, muted)
            y -= 19
        pdf.setStrokeColor(rule)
        pdf.line(left, y-2, right, y-2)
        y -= 34
        gap = 16 if any(key in FIGURES for key, _ in rows) else 32
        if n == 1:
            gap = 10
        for heading, paragraphs in rows:
            draw(left, y, heading, 14, teal, True)
            y -= 24
            for paragraph in paragraphs:
                if paragraph.startswith('> '):
                    pdf.setFillColor(tint)
                    pdf.roundRect(left, y-20, area, 38, 5, fill=1, stroke=0)
                    draw(left+15, y-5, '“' + paragraph[2:] + '”', 12, teal, True)
                    y -= 42
                else:
                    for line in lines(paragraph, 11.5, area):
                        draw(left, y, line, 11.5)
                        y -= 20
                    y -= 5
            if heading in FIGURES:
                y = picture(heading, y+2)
            if y < 43:
                raise ValueError('指南页面内容过多：' + heading)
            y -= gap
        pdf.setStrokeColor(rule)
        pdf.line(left, 49, right, 49)
        draw(left, 30, edition, 9, muted)
        pdf.setFont('Guide', 9)
        pdf.drawRightString(right, 30, f'第 {n} 页，共 {len(pages)} 页')
        pdf.showPage()
    pdf.save()
