"""B10：用显式配对的四个CAS点构建并核对共同垂直平分面。"""
import math
from .datum import vector,unit,dot




def solve(pairs,positive_normal):
    """第一对确定候选面，第二对验证；不做最佳拟合或自动重新配对。"""
    if len(pairs)!=2 or any(len(pair)!=2 for pair in pairs):
        raise ValueError('Symmetry requires exactly two point pairs')
    pairs=[[vector(point) for point in pair] for pair in pairs]
    midpoints=[[(a+b)/2 for a,b in zip(*pair)] for pair in pairs]
    if math.dist(*midpoints)<1e-6:raise ValueError('Symmetry pair midpoints must be distinct')
    for pair in pairs:
        if math.dist(*pair)<1e-6:raise ValueError('Symmetry pair must contain distinct points')
    normal=unit([b-a for a,b in zip(*pairs[0])])
    orientation=dot(normal,unit(positive_normal))
    if abs(orientation)<1e-8:raise ValueError('Positive normal does not determine symmetry orientation')
    if orientation<0:normal=[-v for v in normal]
    point=midpoints[0]
    deviations=[]
    for left,right in pairs:
        distance=dot([a-b for a,b in zip(left,point)],normal)
        mirrored=[a-2*distance*n for a,n in zip(left,normal)]
        deviations.append(math.dist(mirrored,right))
    # 此处是共同平面构造一致性，而非整张CAS的工程对称公差。
    if max(deviations)>1e-6:
        raise ValueError('Point pairs do not define one common symmetry plane; mirror deviations mm: '+str(deviations))
    return {'point_mm':point,'normal':normal,'pairs_mm':pairs,'midpoints_mm':midpoints,
            'pair_mirror_deviations_mm':deviations,'maximum_pair_deviation_mm':max(deviations)}
