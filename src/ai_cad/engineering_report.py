"""工程报告的纯HTML呈现；阶段目录和移交包共用，不计算或修改检查结论。"""
from html import escape


def render_html(engineering, evidence_file):
    # 报告只呈现运行快照；未实现/未执行没有通过率，不用颜色伪造验收。
    rows = []
    labels = {'passed': '通过', 'failed': '未通过', 'not_implemented': '待实现',
              'not_executed': '未执行'}
    for result in engineering['results']:
        values = [result['id'], result['name'], labels.get(result['status'], result['status']),
                  result.get('criterion', ''), result.get('actual'),
                  result.get('reason', ''), result.get('next_action', '')]
        cells = ''.join('<td>'+escape('—' if value is None else str(value))+'</td>' for value in values)
        color = {'passed': '#d9ead3', 'failed': '#f4cccc'}.get(result['status'], '#eeeeee')
        rows.append('<tr style="background:'+color+'">'+cells+'</tr>')
        for rule in result.get('rule_results', []):
            detail = [rule['id'], rule['name'], labels.get(rule['status'], rule['status']),
                      str(rule['source_cells'])+'；目标 '+str(rule['target_mm'])+' mm',
                      rule.get('actual_mm'), '偏差 '+str(rule.get('deviation_mm'))+' mm；数值容差 '+
                      str(rule['numerical_tolerance_mm'])+' mm', rule['scope']]
            cells = ''.join('<td>'+escape('—' if value is None else str(value))+'</td>' for value in detail)
            color = {'passed': '#d9ead3', 'failed': '#f4cccc'}.get(rule['status'], '#eeeeee')
            rows.append('<tr style="background:'+color+'">'+cells+'</tr>')
        for evidence in result.get('final_profile_evidence', []):
            measured = evidence['measurement']
            detail = ['Q04.final_profile_distance', '最终12点轮廓到A面截线',
                      '已测量，未判定' if measured['status'] == 'measured' else '未测全',
                      '无向最小距离；判定口径未定义', measured.get('minimum_distance_mm'),
                      '不代表向内包覆、分层厚度或整轮余量', '完整测量与失败原因见JSON报告']
            cells = ''.join('<td>'+escape('—' if value is None else str(value))+'</td>' for value in detail)
            rows.append('<tr style="background:#eeeeee">'+cells+'</tr>')
    gaps = ''.join('<li>'+escape(str(gap.get('subject', ''))+'：'+str(gap.get('reason', ''))+
                  '；下一动作：'+str(gap.get('next_action', '')))+'</li>'
                  for gap in engineering.get('scope_gaps', []))
    rate = engineering.get('pass_rate')
    rate_text = '未计算（检查尚未完整执行）' if rate is None else str(rate)
    html = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<title>工程检查报告</title><style>body{font-family:sans-serif;margin:2em}'
            'table{border-collapse:collapse;width:100%}td,th{border:1px solid #aaa;padding:.5em;'
            'text-align:left;vertical-align:top}</style><body><h1>工程检查报告</h1><p>运行：'+
            escape(engineering['run_id'])+'；revision：'+str(engineering['revision'])+'；DS：'+
            escape(engineering['ds_status'])+'</p><p>范围：'+escape(engineering.get('scope', ''))+
            '</p><p>通过率：'+escape(rate_text)+'</p><p>开发阶段报告，不授予工程发布状态。</p>'
            '<table><thead><tr><th>编号</th><th>检查项</th><th>状态</th><th>依据</th>'
            '<th>实际值</th><th>原因</th><th>下一动作</th></tr></thead><tbody>'+''.join(rows)+
            '</tbody></table><h2>范围缺项</h2><ul>'+gaps+'</ul>'
            '<p>完整来源、测量证据和文件哈希见 '+escape(evidence_file)+'。</p></body></html>')
    return html
