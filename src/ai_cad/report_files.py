"""从已保存的工程快照导出审阅文件，不连接 CAD 或重新判定规则。"""
from html import escape
from io import BytesIO
from textwrap import wrap

from .engineering_report import COLUMNS, rate_label, status_label, summary_lines, table_rows


def _notes(report, evidence):
    yield f"运行 {report['run_id']}    revision {report['revision']}    DS {status_label(report['ds_status'])}"
    yield "通过率 " + rate_label(report) + "    开发阶段报告，供工程复核。"
    yield report.get('scope', '')
    yield from summary_lines(report)
    for gap in report.get('scope_gaps', []):
        yield f"范围缺项  {gap.get('subject','')}  {gap.get('reason','')}  {gap.get('next_action','')}"
    yield "完整测量证据和来源见 " + evidence


def workbook(report, evidence):
    from xlsxwriter import Workbook
    buffer = BytesIO()
    with Workbook(buffer, {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False}) as book:
        header = book.add_format({'bold': True, 'font_color': 'white', 'bg_color': '#17365D', 'valign':'vcenter'})
        formats = {}
        def sheet(name, titles, widths):
            page = book.add_worksheet(name)
            page.freeze_panes(1, 1)
            page.hide_gridlines(2)
            page.set_landscape()
            page.fit_to_pages(1, 0)
            page.repeat_rows(0)
            page.set_row(0, 26)
            page.write_row(0, 0, titles, header)
            for index, width in enumerate(widths):
                page.set_column(index, index, width)
            return page

        def row(page, index, values, widths, color='#F3F7FC'):
            if color not in formats:
                formats[color] = book.add_format({'text_wrap':True, 'valign':'top', 'bg_color':color, 'bottom':1,
                                                  'bottom_color':'#FFFFFF'})
            lines = 1
            for col, (value, width) in enumerate(zip(values, widths, strict=True)):
                if not isinstance(value, (int, float)) and value is not None:
                    value = str(value)
                    lines = max(lines, sum(max(1, len(wrap(line, width//2))) for line in value.splitlines()))
                if page.write(index, col, value, formats[color]) != 0:
                    raise ValueError('Excel report exceeds worksheet limits')
            page.set_row(index, min(405, 17*lines+9))

        summary = sheet('审阅摘要', ['工程检查报告'], [115])
        for i, line in enumerate(_notes(report, evidence), 1):
            row(summary, i, [line], [115])
        widths = [28,26,20,35,24,45,42]
        details = sheet('检查明细', COLUMNS, widths)
        for i, (color, values) in enumerate(table_rows(report), 1):
            row(details, i, values, widths, color)
        numeric = [30,26,20,20,20,20,20,18]
        rules = sheet('子规则数值', ['编号','检查项','原始状态','目标 (mm)','实测 (mm)','偏差 (mm)','数值容差 (mm)','来源单元格'], numeric)
        i = 0
        for group in report['results']:
            for rule in group.get('rule_results', []):
                i += 1
                row(rules, i, [rule.get(k) for k in ('id','name','status','target_mm','actual_mm',
                    'deviation_mm','numerical_tolerance_mm','source_cells')], numeric)
        if i:
            rules.autofilter(0, 0, i, len(numeric)-1)
    return buffer.getvalue()


def pdf(report, evidence):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, Spacer, PageBreak
    font = 'STSong-Light'
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=26, rightMargin=26,
                            topMargin=24, bottomMargin=34, title='工程检查报告')
    def text(value, size=8.5, color='#163149'):
        style = ParagraphStyle('cell', fontName=font, fontSize=size, leading=size*1.32,
                               wordWrap='CJK', textColor=colors.HexColor(color))
        return Paragraph(escape('—' if value is None else str(value)), style)
    story = [text('工程检查报告', 18), Spacer(1,8)]
    for line in _notes(report, evidence):
        if line:
            story.extend([text(line, 10), Spacer(1, 3)])
    data = [[text(label,10,'#FFFFFF') for label in COLUMNS]]
    style = [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#17365D')),
             ('TOPPADDING',(0,0),(-1,-1),2), ('BOTTOMPADDING',(0,0),(-1,-1),2),
             ('VALIGN',(0,0),(-1,-1),'TOP'), ('GRID',(0,0),(-1,-1),0.45,colors.white)]
    for i,(color, values) in enumerate(table_rows(report),1):
        data.append([text(v) for v in values])
        style.append(('BACKGROUND',(0,i),(-1,i),colors.HexColor(color)))
    if len(data)>1:
        story.extend([PageBreak(), LongTable(data, colWidths=[94,80,65,115,95,166,155],
                                               style=style, repeatRows=1, splitInRow=1)])
    def footer(canvas, document):
        canvas.setFont(font, 9)
        canvas.drawString(32, 16, f"{report['run_id']}    revision {report['revision']}")
        canvas.drawRightString(808, 16, f"第 {document.page} 页")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def exports(report, evidence, stem):
    return {stem+'.pdf': pdf(report, evidence), stem+'.xlsx': workbook(report, evidence)}
