"""工程报告的纯HTML呈现；阶段目录和移交包共用，不计算或修改检查结论。"""
from html import escape


def _clearance_lines(group):
    """区分投影偏置与最终轮廓距离，未测全时保留缺项位置。"""
    if group['id'] == 'Q04':
        for evidence in group.get('measurement_evidence', []):
            rows = evidence['measurement'].get('curves', [])
            if rows:
                values = []
                for row in rows:
                    distance = f"{row['minimum_distance_mm']:.8g} mm" if row['status'] == 'measured' else '未测量'
                    values.append(f"{row['projection']} {distance}")
                yield '12 点投影到偏置曲线的无向最小距离分别为 ' + '、'.join(values) + '。'
    for evidence in group.get('final_profile_evidence', []):
        measured = evidence['measurement']
        clock = {'Q04':'12', 'Q05':'6'}[group['id']]
        if 'local_sides' in measured:
            sides = measured['local_sides']
            labels = {'toward':'朝向轮廓','away':'背离轮廓','ambiguous':'轮廓跨侧或接近分界'}
            for item in sides['curves']:
                label = labels.get(item.get('side'),'未测得')
                yield f"{clock} 点 {item['source']} 的局部偏置方向为{label}。"
            if sides['status'] != 'measured':
                yield f"{clock} 点偏置方向未测全，需复核投影、最近点与截面轴系。"
            yield '每条曲线只观察一对最近点，不能据此判断全段包覆或自动翻转偏置。'
        for row in measured.get('curves', []):
            edges = row.get('edges', [])
            prefix = f"{clock} 点最终轮廓到 {row['source']}"
            if row['status'] != 'measured':
                missing = [e['name'] for e in edges if e['status'] != 'measured']
                reason = '缺少 ' + '、'.join(missing) if missing else '请核对截线和引用'
                yield f"{prefix} 未测全，{reason}。"
                continue
            distance = row['minimum_distance_mm']
            nearest = [e['name'] for e in edges if e.get('minimum_distance_mm') == distance]
            detail = '，最近轮廓边为 ' + '、'.join(nearest) if nearest else ''
            yield f"{prefix} 的无向最小距离为 {distance:.8g} mm{detail}。"
        if measured.get('curves'):
            yield f"{clock} 点距离只描述当前截面，包覆方向和适用范围待确认。"


def design_lines(records):
    """只呈现该次输出的计算依据，独立于实测和工程评分。"""
    from ai_cad.domain.steering_wheel.flow import TRIAL_NAMES
    origins = {'reference_value':'样件参考值，设计规则待核','tree_rim_template':'知识树 L42–L44 样件初值，选值规则待补','spec_f14':'用户选定 V1.1 图 1-c，仅12点','tree_v42':'知识树 V42 材料试算，平台适用性待核',
               'tree_v45':'知识树 V45 辐板试算，平台适用性待核','geometry':'本件几何推导', 'default':'流程默认', 'submitted':'启动提交', 'revision':'改参提交', 'explicit_trial':'用户指定 · 仅本次试验', 'estimated_trial':'本件比例估算 · 自动试算', 'angle_seed':'0056 模板试算角，底罩取角依据待核', 'guide_seed':'知识树 0041–0044 比例初值 · 原线试算，分缝待核'}
    seen = set()
    for row in records:
        for number, item in sorted(row.get('sketch_roles', {}).items()):
            label = f"明细 {number} {item['name']}"
            if item.get('status') == 'missing_reference':
                yield (f"{label} 缺少{item['missing']}的绑定，待核。"
                       f"至原点的对照距离 {item['origin_comparison_mm']:.8g} mm，仅供对比。")
            else:
                role = '本次驱动值，跨件依据待补' if item['mode'] == 0 else '参考测量'
                yield f"{label} {item['value']:.8g} {item['unit']}（{role}）。"
        for hint in row.get('middle_estimates', {}).values():
            yield (f"中间段比例估算依据 {hint['label']} {hint['length_mm']:.8g} mm"
                   f" × {hint['ratio']:.0%} ≈ {hint['estimate_mm']:.8g} mm。")
        if row.get('reopened_extents_mm'):
            spans = row['reopened_extents_mm']
            for key,name in [('middle','中间'),('baffle','辐板'),('rim','轮圈')]:
                blank = spans.get(key+'_blank')
                pad = f"薄壁双向半长 {blank[0]:.6g} mm，" if blank else ''
                yield (f"{name}段重开读回，{pad}保留域深度 {spans[key+'_retention'][0]:.6g} mm，"
                       f"中性支撑两端参数 {spans[key+'_neutral'][0]:.6g} / {spans[key+'_neutral'][1]:.6g} mm。")
        for name,mm in row.get('reopened_join_mm',{}).items():
            yield f"{name}重开合并距离 {mm:g} mm，连通检查已启用。此值仅为拼接精度。"
        if row.get('rim_template'):
            yield f"{row['rim_template']['clock']} 点采用 L42–L44 共用外形，中心按本件定位。截宽来源见下方记录，模板尺寸仅用于构造。"
        if row.get('section6_recipe'):
            recipe=row['section6_recipe']
            yield f"6 点 V44 材料叠层合计 {recipe['total_mm']:g} mm，C07 方向冲突，保持本次输入符号。"
        for name, item in row.get('bindings', {}).items():
            if name in seen:
                continue
            seen.add(name)
            unit = {'ratio':'', 'deg':'°'}.get(item['unit'], item['unit'])
            origin=origins[item['origin']]
            if item['origin']=='reference_value' and name in ('center12_u_mm','center12_v_mm','center9_v_mm','center6_v_mm','seam_drop_mm'):
                origin='历史 G3 截面定位试建参考值，适用性待核'
            yield f"{item.get('label',TRIAL_NAMES.get(name,(name,))[0])} {item['value']:.9g} {unit}（{origin}）"
        if 'local_basis' in row:
            axes = row['local_basis']
            yield (f"设计轴系按 9 点定向，极值 Y 为 {axes['nine_y_mm']:.6f} mm，"
                   f"高度为 {axes['nine_z_mm']:.6f} mm。原点至三项支撑的最大残差 "
                   f"{max(axes['support_residuals_mm'].values()):.6g} mm。底部区域和车辆正向待核。")
        if 'direction_readback' in row:
            side = row['direction_readback']
            kind = '最大' if side['extremum_type'] else '最小'
            yield (f"按 9 点选边定侧，沿原生方向取{kind}值。重开后极值点至对称面 "
                   f"{side['radius_mm']:.6f} mm。")
        if 'section_placement' in row:
            placement = row['section_placement']
            clock = placement['clock']
            u,v = placement['targets_uv_mm'][clock]
            yield (f"{clock} 点定位采用本件截线极值，L1 为 {placement['length_mm']:.6f} mm，"
                   f"下移 {placement['drop_mm']:g} mm 后草图目标为 ({u:.1f}, {v:.1f}) mm。"
                   "包含试验输入，成品间隙另验。")
        for name, station in row.get('stations',{}).items():
            clock = {'twelve':'12','nine':'9','six':'6'}[name]
            ratio = station['station_ratio']
            length = station['source_length_mm']
            total = station['continuous_mm']
            basis = f"整段 {total:.7g} mm" if total is not None else f"本段 {length:.7g} mm"
            spans = ' / '.join(f"{abs(cut-ratio)*length:.7g}" for cut in station['cut_ratios'])
            yield (f"{clock} 点比例基准为{basis}，站位距原线起算端 {ratio*length:.7g} mm，"
                   f"至切口弧长 {spans} mm，截面残差 {station['residual_mm']:.4g} mm。")
        for name, result in row.get('extension_solutions',{}).items():
            clock = {'twelve':'12','six':'6'}[name]
            if result.get('automatic'):
                yield (f"{clock} 点自动求解越界，依据 0.001 mm 建模容差，"
                       f"试探 {len(result.get('attempts', []))} 次，仅用于几何构造。")
            if result['mode']=='already_clear':
                yield f"{clock} 点源边已越过对称面，投影 {result['start_mm']:.9g} mm 已满足余量，无需外推。"
            else:
                yield (f"{clock} 点到对称面弧长 {result['to_plane_mm']:.9g} mm，"
                       f"加余量后外推 {result['length_mm']:.9g} mm。")
        for name, trim in row.get('trim_readback',{}).items():
            clock = {'twelve':'12','nine':'9','six':'6'}[name]
            start = row['trim_plan'][name]['start_index']
            lo,hi = trim['retained_interval']
            if start:
                lo,hi = 1-hi,1-lo
            if trim.get('trim_reference') == 'source':
                length = trim['raw_length_mm']
                yield (f"{clock} 点原始选边弧长 {length:.7g} mm，按原线保留 {lo*length:.7g} 至 "
                       f"{hi*length:.7g} mm，另含外推 {trim['extended_length_mm']-length:.7g} mm，"
                       f"重开实测段长 {trim['trimmed_length_mm']:.7g} mm。")
                continue
            length = trim['extended_length_mm']
            end = '靠 12 点端' if name=='nine' else '跨面端'
            yield (f"{clock} 点从{end}起算，全长 {length:.7g} mm，按比例换算保留弧长区间 "
                   f"{lo*length:.7g} 至 {hi*length:.7g} mm，重开实测段长 {trim['trimmed_length_mm']:.7g} mm。")
        for target,limit in row.get('middle_limits_mm',{}).items():
            yield f"本次要求中间段到{target}的最小间距至少为 {limit:.9g} mm。"
        for target,limit in row.get('middle_guards_mm',{}).items():
            yield f"{target}仅检查技术分离（{limit:g} mm），该侧工程间距待定。"
        if 'wheel_readback' in row:
            whole=row['wheel_readback']
            yield (f"成品重开核对：整轮体积 {whole['volume_mm3']:.9g} mm³，"
                   f"A 面间距 {whole['A面']:.8g} mm，开关间距 {whole['开关包络']:.8g} mm。")
        if 'wheel_limits_mm' in row:
            yield "整轮填充按完成桥接和镜像后的骨架实体体积择优，未定义可填充域，未计算填充率。"
            yield "试算范围为辐条中间段的位置与长度，轮圈及辐板保持不变。"
            for label in ('A面','开关包络'):
                if label not in row['wheel_limits_mm']:
                    yield f"整轮至{label}未指定最小间距，暂用 0.00001 mm 数值分离容差作检查，不能证明满足工程间隙。"
            for label,limit in row['wheel_limits_mm'].items():
                yield f"整轮至{label}最小间距要求 {limit:.9g} mm。"
        elif row.get('middle_priority')=='volume_mm3':
            yield "中间段在满足间距的试算位置中优先选取实体体积较大者。仅比较局部体积，整轮填充率未测。"
        elif row.get('middle_priority'):
            yield f"在满足双侧下限的试算位置中，优先增大中间段到{row['middle_priority']}的最小间距。"
        search = row.get('middle_search')
        if search and search['status']!='not_applicable':
            if search.get('contact_retry'):
                retry = search['contact_retry']
                u,v = retry['anchor_mm']
                yield (f"开关侧间距不足，首次位置搜索未找到可用结果。回到起点距离 {u:.6g}、{v:.6g} mm，"
                       f"沿壁面及法向联合试算 {retry['attempts']} 次，保留原间距下限。")
            if 'wheel_trials' in search:
                yield f"整轮组合候选 {len(search['wheel_trials'])} 个。"
                for candidate in search['wheel_trials']:
                    whole=candidate.get('wheel')
                    if whole:
                        yield (f"整轮候选体积 {whole['volume_mm3']:.9g} mm³，"
                               f"A 面间距 {whole['A面']:.8g} mm，开关间距 {whole['开关包络']:.8g} mm。")
            if 'volume_mm3' in search.get('initial',{}):
                yield f"中间段初始体积 {search['initial']['volume_mm3']:.9g} mm³。"
                if 'reopened_volume_mm3' in search:
                    yield (f"中间段长度由 {search['initial']['length_mm']:.9g} 调整至 "
                           f"{search['selected']['length_mm']:.9g} mm，采用后重开体积 "
                           f"{search['reopened_volume_mm3']:.9g} mm³。")
            if search['applied']:
                selected = search['selected']
                yield (f"中间段已采用起点距离 {selected['u_mm']:.9g}、{selected['v_mm']:.9g} mm，"
                       "取代前述自动估算初值。")
            else:
                yield '中间段位置试算仅在副本执行，当前模型保持原位置。'
            for trial in search['trials']:
                yield (f"起点距离 {trial['u_mm']:.6g}、{trial['v_mm']:.6g} mm，"
                       f"A 面间距 {trial['A面']:.6g} mm，开关间距 {trial['开关包络']:.6g} mm。")
                if trial.get('bridge_supports')=='unavailable':
                    yield '该位置无法唯一确定桥接顶点或切向支撑，已排除。'
            yield {'retained':'保留满足下限的原位置，已测候选未提供更高的目标间距。',
                   'applied':'已保存并重开复核，仍需检查下游连接和整体间隙。',
                   'wheel_limits_not_met':'完整组合后没有候选满足整轮约束，未采用。',
                   'limits_not_met':'没有候选同时满足间距和桥接要求。',
                   'positive_pair':'找到两处无向距离均为正的候选，工程间隙及下游连接待核。',
                   'no_positive_pair':'本轮未找到两处正间距，其他方向仍待评估。',
                   'missing_measurement':'距离测量不完整，未试算。',
                   'technical_error':'试算遇到技术错误，不能据此判断可行性。'}[search['status']]
        if 'baffle_width' in row:
            yield f"辐板宽度沿用本轮草图实测 {row['baffle_width']['value_mm']:g} mm，定位时复核。"
        rule = row.get('derived')
        if not rule:
            continue
        inputs = rule['operands_mm']
        value = rule['value_mm']
        if rule['target'] == 'offset_mm':
            yield (f"搜索辅助面取 9 点选边最大投影 {inputs['max_projection']:.9g} mm"
                   f" 加最长边长 {inputs['longest_edge']:.9g} mm，合计 {value:.9g} mm。"
                   "该距离仅用于搜索，最近点由实际 A 面确定。")
        elif rule['target'] == 'line_limits_mm':
            yield (f"9 点侧最近点至对称面 {abs(inputs['signed_seed']):.9g} mm，"
                   f"法线范围 [{value[0]:.9g}, {value[1]:.9g}] mm。"
                   f"最近点至辅助面 {inputs['gap']:.9g} mm，仅用于复核。")
        elif rule['target'] == 'neutral_offset_mm':
            yield (f"辐板中性面设计偏置 {inputs['bottom_reserved_thickness_mm']:g}（样件预留）"
                   f" + {inputs['thickness_mm']:g} / 2 = {value:.9g} mm")
        elif rule['target'] == 'half_thickness_mm':
            yield f"辐板单侧拉伸设计值 {inputs['thickness_mm']:g} / 2 = {value:.9g} mm"
        elif rule['target'] == 'baffle_wall_pair_mm':
            yield f"辐板段每侧壁厚设计值 {inputs['baffle_thickness_mm']:g} / 2 = {value[0]:.9g} mm。"
            if 'locator_height_mm' in row:
                yield f"F20 辐板段水平线随中性面定位，重开读回高度 {row['locator_height_mm']:.9g} mm。"
            if 'wall_readback' in row:
                for role,label in [('baffle','辐板段'),('middle','中间段')]:
                    a,b = row['wall_readback'][role]
                    yield f"{label}两侧壁厚重开读回 {a:.9g}、{b:.9g} mm。"
        elif rule['target'] == 'section12_offsets_mm':
            if value is None:
                yield '12 点材料已登记，等待本件偏置试算及重开复测。'
                continue
            direction = ('按本件截面中心试算并重开复核' if rule.get('rule')=='sum_layers_center_trial'
                         else '按样件方向')
            offsets = '、'.join(f'{v:.9g}' for v in value)
            yield (f"12 点材料合计 {inputs['leather']:g} + {inputs['mat']:g} + {inputs['foam']:g}"
                   f" = {abs(value[-1]):.9g} mm，{direction}偏置 {offsets} mm")


def review_lines(review):
    if not review:
        return
    yield f"AI CAD v{review['version']} · 任务状态 {review['status']} · 已登记产物 {len(review['steps'])} 项"
    if review.get('failed_trial'):
        stages={'opening':'打开副本','position':'调整位置','bridging':'构建桥接及组合',
                'measuring':'测量整轮','closing':'释放副本','closed':'已关闭副本'}
        for trial in sorted(review['failed_trial'].values(),key=lambda item:item['index']):
            msg=f"整轮试算 {trial['index']}/{trial['total']} · {stages[trial['phase']]}"
            if 'wheel' in trial:
                m=trial['wheel']
                msg+=f" · 体积 {m['volume_mm3']:.6g} mm³，至 A 面 {m['A面']:.6g} mm，至开关 {m['开关包络']:.6g} mm"
            if 'rejected' in trial:
                msg+=' · '+trial['rejected']
            yield msg
        yield '试算中断，以上记录供排查。候选未作为最终结果提交。'
    for step in review['steps']:
        search = step.get('measurements',{}).get('middle_search',{})
        if search.get('contact_preview'):
            gap = search['selected']['wheel']['开关包络']
            yield (f"重点复核 · 仅供试建，整轮至开关包络间距 {gap:.8g} mm，未通过技术分离检查。"
                   "所有已试组合均未满足双侧分离。未指定工程间距，保留开关间距较大、同间距下体积较大的试验件。"
                   "可能存在接触或干涉，不可作为合格设计。")
        notice = step.get('trial')
        if notice:
            yield (f"重点复核 · {step['step']}（明细 {notice['rows']}）{notice['reason']}。"
                   f"{notice['method']} 仅作本次试建，待工程师核对。")
    for issue in review['issues']:
        yield '待处理 · ' + str(issue.get('message', issue))
    for i in review['instructions']:
        yield f"设计指令（基于版本 {i['revision']}）{i['text']}"
        for feedback in i['feedback']:
            yield '修改意见 · ' + feedback
        yield '模型解释 · ' + i['reason']
        for key,value in i['changes'].items():
            yield f"提交参数 {key} 从 {i.get('previous',{}).get(key,'初始')} 到 {value}"
    for event in review['changes']:
        if event.get("event") == "revision":
            yield "改参 " + str(event["changes"]) + "，失效步骤 " + "、".join(event["invalidated"])
        if event.get('event') == 'parameter_retry':
            yield f"改参 {event['parameter']}，失效步骤 " + '、'.join(event.get('invalidated',[]))
    for step in review['steps']:
        duration = step.get('elapsed_s')
        yield f"{step['step']} · {step['file']} · " + (f"{duration:g} 秒" if duration is not None else '耗时未记录')


def summary_lines(report):
    review = list(review_lines(report.get('review')))
    counts = report.get('rule_counts')
    if not counts:
        return review
    lines = review + [
        f"工程组 {report['total']} 项，通过 {report['passed']}，未通过 {report['failed']}，"
        f"部分覆盖待判定 {report['partial']}，待实现 {report['not_implemented']}，未执行 {report['not_executed']}。",
        f"已登记子规则通过 {counts['passed']}，未通过 {counts['failed']}，未执行 {counts['not_executed']}。"
        "子规则通过仅表示对应测量满足已登记判据。"]
    scope = report.get('design_scope')
    if scope:
        for issue in scope.get('source_issues', []):
            lines.append('设计依据缺项 · '+issue['message'])
        locks = '、'.join(sorted(scope['parameter_locks'])) or '无'
        lines.append('当前设计试建。平台选型、冻结区域、整面对称性和平台镜像许可均未判定。'
                     '阶段确认仅允许继续构建，镜像保留设计负 Y 侧。')
        lines.append(f"已复制输入角色 {len(scope.get('copied_roles', []))} 项。登记冻结参数：{locks}。")
        for step, check in scope['basis_checks'].items():
            lines.append(f"{step} 两对点与管柱基准核对，最大点对镜像残差 "
                         f"{check['maximum_pair_deviation_mm']:.6g} mm，"
                         f"最大端点漂移 {max(check['pair_drift_mm']):.6g} mm。")
    for item in report.get('tree_audit',[]):
        key=item['id']
        lines.append(f"{key} 知识树第 {item['row']} 行，跳过未定义的验收部分。{item['skipped_decision']}")
        if 'offset_magnitude' in item:
            offset = item['offset_magnitude']
            lines.append(f"Q07 {offset['source']}底罩发泡厚度 {offset['foam_mm']:g} mm，"
                         f"偏置幅值 {offset['magnitude_mm']:g} mm，方向与面域待定，未创建几何。")
        if 'missing_input' in item:
            lines.append(f"{key} {item['missing_input']}")
        if 'sample_stack' in item:
            stack=item['sample_stack']
            lines.append(f"{key} {stack['cell']} 样件皮革、垫层、发泡合计 {stack['total_mm']:g} mm。")
        for row in item['construction']:
            conclusion='一致' if row['consistent'] else '有差异'
            lines.append(f"{key} {row['name']}与样件{conclusion}，"
                         f"读回 {row['actual_mm']:.8g} mm，偏差 {row['deviation_mm']:+.6g} mm。")
    budget = report.get('attempt_budget')
    if budget:
        lines.append(f"首次执行后最多重试 {budget['retry_limit']} 次。"
                     f"已按原参数重试 {budget['technical_retries']} 次，改参重跑 {budget['parameter_retries']} 次，"
                     f"剩余 {budget['remaining']} 次。")
    if report.get('selection_review'):
        labels = {'continuous':'连续半圈引导','twelve':'12 点引导', 'nine':'9 点引导', 'six':'6 点引导',
                  'middle':'辐条中间段', 'baffle':'辐板段', 'sections':'截交曲线'}
        methods = {'automatic':'程序自动识别', 'manual':'手动选择', 'accepted':'采纳建议', 'edited':'建议后调整'}
        lines.append('面板选区记录（输入与选区摘要 ' + report['selection_sha256'] + '）')
        for key, label in labels.items():
            if key not in report['selection_review']:
                continue
            row = report['selection_review'][key]
            if row['method'] == 'automatic':
                if key in ('middle','baffle'):
                    detail = f"上下边界组合 {row['candidates']}，按共同跨度和三段长度一致性试算，尚未验证跨件适用性"
                elif key == 'sections':
                    detail = f"按引导端点、闭环和绕行方向确定 {row['candidates']} 条构造曲线"
                else:
                    detail = f"外缘候选 {row['candidates']}，按投影、空间连通性及同端点轴向范围筛选"
                lines.append(f"{label}，程序自动识别，候选总数 {row['pool']}，{detail}。")
                continue
            choices = '、'.join(f'{rank}/{total}' for rank,total in row['choices'])
            detail = f'，填入时选择序号/备选数 {choices}' if choices else ''
            lines.append(f"{label}，{methods[row['method']]}，候选总数 {row['pool']}{detail}。")
    for group in report['results']:
        if group['id'] in ('Q04', 'Q05'):
            offsets = group.get('measurement_evidence' if group['id']=='Q04' else 'offset_evidence', [])
            for item in offsets:
                if item.get('reopened_verified') is True:
                    lines.append(f"{item['step']} 保存重开后已核对五条偏置的投影引用、带符号参数、长度及草图轴系。包覆仍待判定。")
        lines.extend(_clearance_lines(group))
        for evidence in group.get('offset_evidence', []):
            values = evidence['signed_offsets_mm']
            detail = '、'.join(f'{v:+.6g}' for v in values) + ' mm' if values else '未测全'
            lines.append(f'Q05 6点截线 1 至 5 的原生偏置读回为 {detail}。'
                         '符号对应构造引用，知识树引用与偏置方向待核对，包覆待判定。')
        for evidence in group.get('planar_evidence', []):
            obs = evidence['observation']
            if obs['status'] != 'measured':
                lines.append('Q03 辐板平面倾角未测量。' + obs['reason'])
                continue
            lines.append(f"Q03 组合前辐板共 {obs['face_count']} 个面，排除 {obs['cap_count']} 个端面，"
                         f"测得 {len(obs['planar_sides'])} 个平面侧壁相对中性面法向的倾角绝对值为 "
                         f"{obs['min_absolute_deg']:.6g}° 至 {obs['max_absolute_deg']:.6g}°，"
                         f"另有 {obs['nonplanar_count']} 个非平面未测。"
                         "实际脱模方向、外法向及排除区域待确认，区域拔模仍待判定。")
        readback = group.get('construction_readback', {})
        if 'neutral_to_base_mm' in readback and 'cap_offsets_from_neutral_mm' in readback:
            offsets = '、'.join(f'{x:.6g}' for x in readback['cap_offsets_from_neutral_mm'])
            conclusion = '一致' if readback.get('technical_consistency') is True else '未确认一致'
            if readback.get('reference_direction') == 'upstream_axis_positive_z':
                prefix = '重开零件后，' if readback.get('source') == 'reopened_catpart' else ''
                lines.append(f"{prefix}沿管柱轴系 +Z，基面相对原点 {readback['base_axis_offset_mm']:.6g} mm，"
                             f"底部预留 {readback['bottom_reserve_mm']:.6g} mm，"
                             f"设计输入 {readback['expected_bottom_reserve_mm']:.6g} mm。")
            lines.append(f"辐板中性面偏置 {readback['neutral_to_base_mm']:.6g} mm，"
                         f"两端面相对中性面偏移 {offsets} mm，构造读回{conclusion}。")
    lines.extend(observation_lines(report.get('observations', [])))
    pending = report.get('pending_parameter')
    if pending:
        lines.append(f"{pending['step']} 等待指定{pending['label']}（{pending['unit']}）。{pending['reason']}")
    if report.get('design_decisions'):
        lines.append('设计输入与推导值（实测结果另列）')
        lines.extend(design_lines(report['design_decisions']))
    return lines


def observation_lines(observations):
    lines = []
    for item in observations:
        if item.get('status')=='not_executed':
            lines.append(f"{item['name']} 未测得。{item['reason']}")
            continue
        value = f"{item['actual_mm2']:.9g} mm²" if 'actual_mm2' in item else f"{item['actual_mm']} mm"
        status = '。' if item.get('group')=='rim_process' else '，待判定。'
        lines.append(f"{item['name']} {value}{status}{item['reason']}")
        if 'first_point_mm' in item and 'second_point_mm' in item:
            labels = item.get('point_labels',['骨架','开关包络'])
            for name, key in zip(labels,('first_point_mm','second_point_mm'),strict=True):
                xyz = ', '.join(f'{v:.9g}' for v in item[key])
                lines.append(f'{name}最近点（设计全局 XYZ，mm） ({xyz})')
    return lines


COLUMNS = ('编号','检查项','状态','依据','实际值','原因','下一动作')


STATUS_LABELS = {'passed': '通过', 'failed': '未通过', 'not_implemented': '待实现', 'partial':'部分覆盖，待判定',
              'not_evaluated': '未评价', 'blocked': '待明确', 'pending': '待完成', 'not_executed': '未执行'}


def status_label(status):
    return STATUS_LABELS.get(status, str(status) if status else '未评价')


def table_rows(engineering):
    # 报告只呈现运行快照；未实现/未执行没有通过率，不用颜色伪造验收。
    for result in engineering['results']:
        values = [result['id'], result['name'], status_label(result['status']),
                  result.get('criterion', ''), result.get('actual'),
                  result.get('reason', ''), result.get('next_action', '')]
        color = {'passed': '#d9ead3', 'failed': '#f4cccc'}.get(result['status'], '#eeeeee')
        yield color, values
        for rule in result.get('rule_results', []):
            detail = [rule['id'], rule['name'], status_label(rule['status']),
                      str(rule['source_cells'])+'；目标 '+str(rule['target_mm'])+' mm'
                      + (f"；样件参考 {rule['reference_mm']:g} mm，仅对照" if 'reference_mm' in rule else ''),
                      (str(rule['actual_mm'])+' mm' if rule.get('actual_mm') is not None else None),
                      ('偏差 '+str(rule['deviation_mm'])+' mm' if rule.get('deviation_mm') is not None else '尚无实测值')+'，数值容差 '+
                      str(rule['numerical_tolerance_mm'])+' mm', rule['scope']]
            color = {'passed': '#d9ead3', 'failed': '#f4cccc'}.get(rule['status'], '#eeeeee')
            yield color, detail
        for evidence in result.get('final_profile_evidence', []):
            measured = evidence['measurement']
            clock = {'Q04': '12', 'Q05': '6'}[result['id']]
            detail = [result['id']+'.final_profile_distance', f'最终{clock}点轮廓到A面截线',
                      '已测量，未判定' if measured['status'] == 'measured' else '未测全',
                      '无向最小距离；判定口径未定义', measured.get('minimum_distance_mm'),
                      '不代表向内包覆、分层厚度或整轮余量', '完整测量与失败原因见JSON报告']
            yield '#eeeeee', detail


def rate_label(report):
    rate = report.get('pass_rate')
    return '未计算（检查尚未完整执行）' if rate is None else str(rate)


def review_html(review):
    import json
    from urllib.parse import quote
    if not review:
        return ''
    def block(label, data):
        return ('<details><summary>'+escape(label)+'</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'
                +escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre></details>')
    parts = ['<h2>输入、取值与重建范围</h2>',
             block("设计要求及对象选择", [review.get("goal"),review.get("binding")]),
             block("未通过的试算",review.get("failure")) if review.get("failure") else "",
             block('文件与对象角色', [review['inputs'],review['roles']]),
             block('实际参数和来源', [review['parameters'],review['origins']]),
             block('回退与确认', [review['recovery'],review['changes']]),
             '<h2>本版本组件与实际读数</h2>']
    for row in review['steps']:
        name = row.get('file') or ''
        if name.endswith('.CATPart') and not any(c in name for c in '/\\:'):
            parts.append('<p><a href="'+quote(name)+'">'+escape(name)+'</a></p>')
        parts.append(block(row['step']+' · 展开构造参数、测量和文件指纹',row))
    parts.append('<p>此页对应固定版本。当前构造记录见 current.json，历史组件请按文件指纹核对。</p>')
    return ''.join(parts)


def render_html(engineering, evidence_file, downloads=()):
    rows = []
    for color, values in table_rows(engineering):
        cells = ''.join('<td>'+escape('—' if value is None else str(value))+'</td>' for value in values)
        rows.append('<tr style="background:'+color+'">'+cells+'</tr>')
    links = '　'.join('<a href="'+escape(name)+'">'+escape(name)+'</a>' for name in downloads)
    gaps = ''.join('<li>'+escape(str(gap.get('subject', ''))+'：'+str(gap.get('reason', ''))+
                  '；下一动作：'+str(gap.get('next_action', '')))+'</li>'
                  for gap in engineering.get('scope_gaps', []))
    summary = ''.join(('<p style="background:#fff0bc;padding:.65em"><strong>'+escape(line)+'</strong></p>'
                       if line.startswith('重点复核') else '<p>'+escape(line)+'</p>')
                      for line in summary_lines(engineering))
    rate_text = rate_label(engineering)
    html = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<title>工程检查报告</title><style>body{font-family:sans-serif;margin:2em}'
            'table{border-collapse:collapse;width:100%}td,th{border:1px solid #aaa;padding:.5em;'
            'text-align:left;vertical-align:top}</style><body><h1>工程检查报告</h1><p>运行：'+
            escape(engineering['run_id'])+'；revision：'+str(engineering['revision'])+'；DS：'+
            escape(status_label(engineering['ds_status']))+'</p><p>范围：'+escape(engineering.get('scope', ''))+
            '</p>'+summary+'<p>通过率：'+escape(rate_text)+'</p><p>开发阶段报告，不授予工程发布状态。</p>'
            '<p>'+links+'</p><table><thead><tr><th>'+'</th><th>'.join(COLUMNS)+'</th></tr></thead><tbody>'+''.join(rows)+
            '</tbody></table><h2>范围缺项</h2><ul>'+gaps+'</ul>'
            +review_html(engineering.get('review'))+'<p>完整来源、测量证据和文件哈希见 '+escape(evidence_file)+'。</p></body></html>')
    return html
