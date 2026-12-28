from ai_cad.operators.cad.construction import ops
def prepare_display(doc):
    """只整理发布副本的显隐：显示主实体，保留并隐藏辅助对象。"""
    part=doc.Part;main=part.MainBody
    hidden=[]
    for collection in [part.AxisSystems,ops().groups(part),ops().groups(main),main.Sketches]:
        if collection is not None:
            hidden.extend(collection.Item(i) for i in range(1,collection.Count+1))
    hidden.extend([part.OriginElements.PlaneXY,part.OriginElements.PlaneYZ,part.OriginElements.PlaneZX])
    for i in range(1,part.Bodies.Count+1):
        body=part.Bodies.Item(i)
        if body.Name!=main.Name:hidden.append(body)
    selection=doc.Selection
    try:
        selection.Clear()
        for obj in hidden:selection.Add(obj)
        selection.VisProperties.SetShow(1)
        if selection.VisProperties.GetShow()!=(0,1):
            raise ValueError('Auxiliary geometry visibility could not be set uniformly')
        selection.Clear();selection.Add(main);selection.VisProperties.SetShow(0)
        if selection.VisProperties.GetShow()!=(0,0):
            raise ValueError('Main body is not shown')
    finally:selection.Clear()
    doc.Activate()
    viewer=doc.Application.ActiveWindow.ActiveViewer
    viewer.Reframe();viewer.Update()
    return {'hidden_support_count':len(hidden),'main_body_shown':True}
