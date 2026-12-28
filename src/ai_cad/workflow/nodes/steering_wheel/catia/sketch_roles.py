"""知识树 0053、0056–0060 的约束角色。CAD 驱动模式不授予跨件取值依据。"""
from ai_cad.operators.cad.construction import ops
import math

from .section_profile import _coordinates


# 仅供已登记的样件重建。斜线和圆角用原草图角色绑定，独立于 CATIA 自动编号。
VERTICALS = [('直线.2','偏移.470',40.), ('直线.4','偏移.472',100.)]
SLOPES = [('直线.1','角度.475',10.), ('直线.3','角度.477',10.)]
RADII = [('圆.2','直线.3','半径.489',15.), ('圆.3','直线.1','半径.503',10.)]


def read_constraint(sketch, name, target=None):
    c = sketch.Constraints.Item(name)
    mode = int(target is None)
    if c.Mode != mode or c.Status != 0:
        raise ValueError(f'{name} 约束驱动模式或求解状态不符')
    value = float(c.Dimension.Value)
    if not math.isfinite(value) or (not mode and not math.isclose(value,target,abs_tol=1e-6,rel_tol=0)):
        raise ValueError(f'{name} 约束读数无效或与本次输入不符')
    return dict(name=name,mode=mode,value=value,unit='deg' if c.Type==6 else 'mm')


def origin_distance(a, b):
    length = math.dist(a,b)
    if not math.isfinite(length) or length<1e-8:
        raise ValueError('斜线无有效方向')
    result = abs(a[0]*b[1]-a[1]*b[0])/length
    if not math.isfinite(result):
        raise ValueError('斜线距离无效')
    return result


def read_profile(sketch, top, bottom):
    return {'100':read_constraint(sketch,'辐板上边距',top),
            '101':read_constraint(sketch,'辐板下边距',bottom)}


def read_locators(part, spec):
    sketches = ops().groups(ops().groups(part).Item('工作界面')).Item('4.辐条结构创建').HybridSketches
    rows = {}
    def read(title, entries):
        sk = sketches.Item(title)
        if not part.IsUpToDate(sk):
            raise ValueError(title+' 未更新')
        for number,name,expected in entries:
            rows[str(number)] = read_constraint(sk,name,expected)
        return sk

    read('中间段草绘图',[(107,'偏移.429',None)])
    for role,title,ids in [('baffle','辐板段草绘图',[(112,'偏移.439'),(115,'半径.496')]),
                           ('rim','轮圈段边界草绘图',[(119,'半径.449'),(120,'半径.450')])]:
        data = spec[role] if role=='baffle' else spec[role]['boundary']
        targets = {c['name']:c['Dimension'] for c in data['constraints'] if 'Dimension' in c}
        read(title,[(n,k,targets[k]) for n,k in ids])
    middle = spec['middle']['boundary']
    read('中间段边界草绘图',[(121,'偏移.458',None),(122,'偏移.460',None),
         (123,'偏移.462',middle['inner_u_mm']),(124,'偏移.464',middle['outer_u_mm'])])
    drivers = VERTICALS+SLOPES+RADII
    sk = read('辐板段边界草绘图',[(n,r[-2],r[-1]) for n,r in
              zip((127,128,129,130,133,134),drivers,strict=True)]+[(131,'偏移.479',None)])
    # 原件 481 引用标记而非原点。在新件上只给独立对照，不合成标记。
    lines = {c['name']:c['ReportName'] for c in spec['baffle']['boundary_sources']['curves']}
    elements = sk.GeometricElements
    for n,key in [(131,'直线.1'),(132,'直线.3')]:
        line, = [obj for i in range(2,elements.Count+1)
                 if ops().kind((obj := elements.Item(i)))=='Line2D'
                 and obj.ReportName==lines[key]]
        d = origin_distance(_coordinates(line.StartPoint),_coordinates(line.EndPoint))
        if n==131 and abs(d-rows['131']['value'])>1e-6:
            raise ValueError('偏移.479 与斜线至原点的距离不一致')
        if n==132:
            rows['132'] = dict(name='偏移.481',status='missing_reference',
                               missing='标记.1',origin_comparison_mm=d)
    return rows
