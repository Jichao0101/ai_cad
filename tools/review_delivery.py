"""从仓库根目录运行。导出开发回归证据，CAD 集成脚本仅列目录。"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from datetime import datetime
from collections import Counter

from xlsxwriter import Workbook
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


def load(name):
    return json.loads(Path('migration',name+'.json').read_text(encoding='utf8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def sheet(book, name, widths, titles, rows):
    page = book.add_worksheet(name)
    page.freeze_panes(1,1)
    page.hide_gridlines(2)
    header = book.add_format({'bold':True,'font_color':'white','bg_color':'#183852','valign':'vcenter'})
    page.write_row(0,0,titles,header)
    page.set_row(0,26)
    for col,width in enumerate(widths):
        page.set_column(col,col,width)
    cells = [book.add_format({'text_wrap':True,'valign':'top','bg_color':color})
             for color in ('#FFFFFF','#EEF4F8')]
    for i,row in enumerate(rows,1):
        page.set_row(i, max(46,18*max(1+len(str(v))*2//w for v,w in zip(row,widths,strict=True))))
        page.write_row(i,0,row,cells[i%2])
    page.autofilter(0,0,len(rows),len(widths)-1)


def main():
    rows = load('test-inventory')['files']
    records = {r['path']:r for r in rows}
    for r in load('cad-script-current-audit')['files']:
        if r['path'].startswith('tests/cad/'):
            records.setdefault(r['path'],dict(scope=r['purpose'],source_sha256=r['sha256']))
    paths = {p.as_posix() for p in Path('tests').rglob('*.py') if p.name!='__init__.py'}
    if set(records)!=paths:
        raise ValueError(sorted(set(records)^paths))
    for path,r in records.items():
        if digest(Path(path))!=r['source_sha256']:
            raise ValueError('Refresh reviewed test inventory: '+path)
    expected = Counter((r['path'],name) for r in rows for name in r['test_functions'])
    sys.path.insert(0,str(Path.cwd()))
    suite = unittest.defaultTestLoader.discover('tests')
    tests = {test.id(): 'tests/'+test.__class__.__module__.replace('.','/')+'.py' for test in flatten(suite)}
    if Counter((path,tid.split('.')[-1]) for tid,path in tests.items()) != expected:
        raise ValueError('Discovered cases differ from inventory')
    register = load('remaining-work-audit')['current_plan']['delivery_review']
    items = register['items']
    if [r['id'] for r in items]!=list(range(1,24)):
        raise ValueError('Incomplete S18–19 delivery list')
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder = Path('runs','review-'+stamp)
    folder.mkdir()
    print(folder,flush=True)
    commit = subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    dirty = bool(subprocess.check_output(['git','status','--porcelain']))
    version = commit + (' (工作区有改动)' if dirty else '')
    with (folder/'tests.log').open('w',encoding='utf8') as stream:
        result = unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=Results).run(suite)
    skipped = {t.id() for t,_ in result.skipped}
    cases = [[tid, '通过' if tid in result.passed else '跳过' if tid in skipped else '未通过或未完成',
              path,records[path]['scope'],records[path]['source_sha256']] for tid,path in tests.items()]
    cad = [[path,'未执行',records[path]['scope'],records[path]['source_sha256']]
           for path in sorted(paths) if path.startswith('tests/cad/')]
    with Workbook(folder/'cases.xlsx',{'strings_to_formulas':False,'strings_to_urls':False}) as book:
        sheet(book,'自动回归',[72,18,42,62,35],['用例','结果','脚本','覆盖范围','源码 SHA256'],cases)
        sheet(book,'标准 V5 待核对',[52,16,75,35],['脚本','本轮状态','用途，运行前核对宿主与输入','源码 SHA256'],cad)
        sheet(book,'交付核对',[8,9,26,25,23,18,18,18,50,62],
              ['序号','物理页','递交物','形式','适用性','提供方','验收人','签认版本','开发线索','核验动作'],
              [[r['id'],r['page'],r['name'],r['format'],r['applicability'],r['provider'],r['acceptor'],
                r['accepted_version'],'\n'.join(r['development_refs']),r['verification']] for r in items])
        sheet(book,'复现信息',[25,88],['项目','记录'],[['Git',version],['运行',stamp],['Python',sys.version],
              ['运行命令','python -m tools.review_delivery'],['依据',register['source']],['边界',register['scope']]])
    n = len(tests)
    passed = len(result.passed)
    lines = [f'运行  {stamp}', f'Git  {version}', f'Python  {sys.version.split()[0]}   /   Windows',
             f'自动回归已登记 {n} 项，实际运行 {result.testsRun} 项，成功 {passed} 项，跳过 {len(skipped)} 项。',
             f'成功数占登记用例 {passed/n:.2%}。跳过、失败及未执行均不计为成功。',
             f'错误 {len(result.errors)} 条，断言失败 {len(result.failures)} 条。详见 tests.log。',
             f'另有 {len(cad)} 个 CAD 脚本未执行，单列于 cases.xlsx，不计入上述比例。',
             '客户测试、生成成功率、泛化率、工程 DS 与真实插件验收均待独立核验。',
             '用例级结果、适用范围及源码哈希见 cases.xlsx，复现时请核对 Git 版本。']
    font = 'STSong-Light'
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    pdf = canvas.Canvas(str(folder/'test-report.pdf'),pagesize=(595,842))
    pdf.setTitle('AI CAD 开发回归报告')
    pdf.setFillColorRGB(.09,.22,.34)
    pdf.setFont(font,21)
    pdf.drawString(42,780,'AI CAD  /  开发回归测试报告')
    pdf.line(42,761,550,761)
    pdf.setFont(font,11)
    for i,line in enumerate(lines):
        pdf.drawString(42,730-i*31,line)
    pdf.save()
    manifest = dict(commit=commit,dirty=dirty,registered=n,run=result.testsRun,passed=passed,
                    cad_scripts_not_run=len(cad),files={p.name:digest(p) for p in folder.iterdir()})
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print(manifest)
    return int(not result.wasSuccessful() or passed!=n)


if __name__ == '__main__':
    raise SystemExit(main())
