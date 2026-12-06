// 关联草图定位及偏置的CAD原子实现；文档/空草图由执行端准备，保存及检查仍归执行端。
#define AICAD_NATIVE_READ_BUILD
#include "AiCadSketchRead.h"
#include "CATDocument.h"
#include "CATInit.h"
#include "CATIPrtContainer.h"
#include "CATIDescendants.h"
#include "CATLISTV_CATISpecObject.h"
#include "CATIAlias.h"
#include "CATISketch.h"
#include "CATISketchPositioning.h"
#include "CATLISTV_CATBaseUnknown.h"
#include "CATI2DWFFactory.h"
#include "CATI2DOffset.h"
#include "CATI2DWFGeometry.h"
#include "CATICkeParm.h"
#include "CAT2DOffsetDefs.h"
#include "CATIMf3DAxisSystem.h"
#include "CATIBRepAccess.h"
#include "CATIFeaturize.h"
#include "CATMathPoint.h"
#include "CATMathVector.h"
#include <cmath>
#include <stdexcept>

static void Require(HRESULT result, const char *operation)
{
 if(FAILED(result))throw std::runtime_error(operation);
}
static CATISpecObject_var FindUnique(CATDocument *document, const CATUnicodeString &name)
{
 if(!document)throw std::runtime_error("Explicit document required");
 CATInit_var init(document);
 if(init==NULL_var)throw std::runtime_error("Part initialization unavailable");
 CATBaseUnknown *root=init->GetRootContainer("CATIPrtContainer");
 if(!root)throw std::runtime_error("Part container unavailable");
 CATIPrtContainer_var container(root);root->Release();
 if(container==NULL_var)throw std::runtime_error("Part container interface unavailable");
 CATIDescendants_var descendants(container->GetPart());
 if(descendants==NULL_var)throw std::runtime_error("Part descendants unavailable");
 CATListValCATISpecObject_var objects;descendants->GetAllChildren("CATISpecObject",objects);
 CATISpecObject_var found=NULL_var;int count=0;
 for(int i=1;i<=objects.Size();++i) {
  CATIAlias_var alias(objects[i]);
  if(alias!=NULL_var&&alias->GetAlias()==name) {found=objects[i];++count;}
 }
 if(count!=1)throw std::runtime_error("Native object alias must be unique in Part");
 return found;
}

static void PositionSketch(const CATISpecObject_var &target, const CATISpecObject_var &axisSpec, int mode)
{
 if(mode<0||mode>2)throw std::runtime_error("Unsupported axis plane mode");
 CATISketch_var sketch(target);
 if(sketch==NULL_var||sketch->InEdition())throw std::runtime_error("Closed sketch required");
 // mode: 0=YZ (Y/Z), 1=ZX (X/Z), 2=XY (Y/-X).
 CATIMf3DAxisSystem_var axis(axisSpec);
 if(axis==NULL_var)throw std::runtime_error("Named axis has no native axis interface");
 CATIBRepAccess_var plane;
 Require(axis->GetPlaneBRepAccess(mode==2?CATAxisSystemZNumber:(mode==1?CATAxisSystemYNumber:CATAxisSystemXNumber),plane),"Axis YZ plane unavailable");
 CATIFeaturize_var featurize(plane);
 if(featurize==NULL_var)throw std::runtime_error("Axis plane featurization unavailable");
 CATISpecObject_var support=featurize->FeaturizeF(MfNoDuplicateFeature|MfPermanentBody);
 if(support==NULL_var)throw std::runtime_error("Axis plane feature unavailable");
 // 定位属性驱动草图位置；AttachToPlane会转成滑动草图，不能表达原点/方向关联。
 CATISketchPositioning_var positioning(target);
 if(positioning==NULL_var)throw std::runtime_error("Sketch positioning unavailable");
 CATIBRepAccess_var originAccess,yAccess;
 Require(axis->GetOriginPointBRepAccess(originAccess),"Axis origin topology unavailable");
 Require(axis->GetAxisBRepAccess(mode==1?CATAxisSystemZNumber:CATAxisSystemYNumber,yAccess),"Axis Y topology unavailable");
 CATIFeaturize_var originFeature(originAccess),yFeature(yAccess);
 if(originFeature==NULL_var||yFeature==NULL_var)throw std::runtime_error("Axis reference featurization unavailable");
 CATISpecObject_var originRef=originFeature->FeaturizeF(MfNoDuplicateFeature|MfPermanentBody);
 CATISpecObject_var yRef=yFeature->FeaturizeF(MfNoDuplicateFeature|MfPermanentBody);
 if(originRef==NULL_var||yRef==NULL_var)throw std::runtime_error("Axis positioning reference unavailable");
 CATListValCATBaseUnknown_var supports,origins,directions;
 supports.Append(support);origins.Append(originRef);directions.Append(yRef);
 Require(positioning->SetSupportMode(CATSktSupOnePlane),"Set positioned support mode failed");
 Require(positioning->SetSupportReferences(supports),"Set positioned support failed");
 Require(positioning->SetOriginMode(CATSktOriProjectionOfAPoint),"Set positioned origin mode failed");
 Require(positioning->SetOriginReferences(origins),"Set positioned origin failed");
 Require(positioning->SetOrientationMode(CATSktOrtParallelToALine),"Set positioned direction mode failed");
 Require(positioning->SetOrientationReferences(directions),"Set positioned direction failed");
 Require(positioning->SetOrientationDirection(mode==1?CATSktDirVertical:CATSktDirHorizontal),"Set horizontal direction failed");
 HRESULT supportStatus,originStatus,directionStatus;
 Require(positioning->EvalPosition(supportStatus,originStatus,directionStatus),"Evaluate positioning failed");
 Require(supportStatus,"Positioned support invalid");Require(originStatus,"Positioned origin invalid");
 Require(directionStatus,"Positioned direction invalid");
 target->Update();
 CATMathPoint origin;CATMathVector x,y;
 Require(axis->GetOrigin(origin),"Axis origin unavailable");
 Require(axis->GetVectors(x,y),"Axis vectors unavailable");
 double o[3],vx[3],vy[3],vz[3];origin.GetCoord(o);x.GetCoord(vx);y.GetCoord(vy);
 for(int k=0;k<3;++k)vz[k]=vx[(k+1)%3]*vy[(k+2)%3]-vx[(k+2)%3]*vy[(k+1)%3];
 double actualO[3],actualU[3],actualV[3];Require(sketch->GetAxisData(actualO,actualU,actualV),"Read sketch axis failed");
 // 仅反转定位属性，保持原点及轴向的几何关联；有限一次调整后严格读回。
 double alignU=0,alignV=0;
 for(int k=0;k<3;++k)alignU+=actualU[k]*(mode==1?vx[k]:vy[k]);
 if(alignU < -0.999999)Require(positioning->ReverseHDirection(),"Reverse positioned horizontal failed");
 Require(positioning->EvalPosition(supportStatus,originStatus,directionStatus),"Reevaluate horizontal position failed");
 Require(supportStatus,"Support invalid");Require(originStatus,"Origin invalid");Require(directionStatus,"Direction invalid");
 target->Update();Require(sketch->GetAxisData(actualO,actualU,actualV),"Read adjusted sketch axis failed");
 for(int k=0;k<3;++k)alignV+=actualV[k]*(mode==2?-vx[k]:vz[k]);
 if(alignV < -0.999999)Require(positioning->ReverseVDirection(),"Reverse positioned vertical failed");
 Require(positioning->EvalPosition(supportStatus,originStatus,directionStatus),"Reevaluate vertical position failed");
 Require(supportStatus,"Support invalid");Require(originStatus,"Origin invalid");Require(directionStatus,"Direction invalid");
 target->Update();Require(sketch->GetAxisData(actualO,actualU,actualV),"Read final sketch axis failed");
 for(int k=0;k<3;++k)if(std::abs(actualO[k]-o[k])>1e-7||std::abs(actualU[k]-(mode==1?vx[k]:vy[k]))>1e-7||std::abs(actualV[k]-(mode==2?-vx[k]:vz[k]))>1e-7)
  throw std::runtime_error("Native axis plane sketch frame mismatch");
}

static void CreateSectionOffset(CATDocument *document, const CATUnicodeString &targetAlias,
                             const CATUnicodeString &sourceAlias, const CATUnicodeString &axisAlias, double offsetMm, bool internal)
{
 if(!document||!std::isfinite(offsetMm)||offsetMm==0)
  throw std::runtime_error("Explicit document and nonzero finite offset required");
 CATISpecObject_var source=FindUnique(document,sourceAlias),target=FindUnique(document,targetAlias),axisSpec=FindUnique(document,axisAlias);
 CATISketch_var sketch(target);CATI2DWFFactory_var factory(target);
 if(sketch==NULL_var||factory==NULL_var||sketch->InEdition()||(!internal&&!sketch->IsEmpty()))
  throw std::runtime_error("Target must be an empty closed sketch");
 PositionSketch(target,axisSpec,internal?1:0);
 CATUnicodeString projectedAlias=sourceAlias+"_Projection";
 if(internal) {
  CATListValCATI2DWFGeometry_var components;Require(sketch->GetComponents("CATI2DWFGeometry",components),"Read target geometry failed");
  for(int i=1;i<=components.Size();++i) {
   CATIAlias_var alias(components[i]);
   if(alias!=NULL_var&&alias->GetAlias()==projectedAlias)throw std::runtime_error("Projection already exists; do not replay");
  }
 }
 Require(sketch->OpenEdition(),"OpenEdition failed");
 try {
  CATISpecObject_var created=NULL_var;
  if(internal) {
   CATListValCATI2DWFGeometry_var projected;
   CATISpecObject_var projection=factory->ProjectGeometry(source,projected,0,NULL,NULL,0,1,0);
   if(projection==NULL_var||projected.Size()!=1)throw std::runtime_error("Expected one associated projected curve");
   CATIAlias_var alias(projected[1]);
   if(alias==NULL_var)throw std::runtime_error("Projected curve alias unavailable");
   alias->SetAlias(projectedAlias);
   created=factory->CreateOffsetCurve(OffsetCornerType_Sharp,projected[1],offsetMm);
  } else {
   created=factory->OffsetGeometry(OffsetCornerType_Sharp,source,offsetMm,
       OffsetPropagType_None,NULL,NULL,OffsetModeType_Intersect);
  }
  if(created==NULL_var)throw std::runtime_error("OffsetGeometry returned no feature");
  CATI2DOffset_var offset(created);
  if(offset==NULL_var)throw std::runtime_error("Created feature has no native offset interface");
  CATICkeParm *raw=NULL;Require(offset->GetOffsetParm(&raw),"Offset parameter unavailable");
  if(!raw)throw std::runtime_error("Null offset parameter");
  CATICkeParm_var parameter(raw);raw->Release();
  // SDK明确Valuate(double)使用MKS；在求解前赋值并读回，避免把内部米值当毫米。
  parameter->Valuate(offsetMm/1000.0);
  if(std::abs(parameter->Value()->AsReal()-offsetMm/1000.0)>1e-12)
   throw std::runtime_error("Offset parameter unit readback mismatch");
  Require(sketch->Evaluate(),"Sketch evaluation failed");
  Require(sketch->SaveEdition(),"SaveEdition failed");
 } catch(...) {sketch->CloseEdition();throw;}
 Require(sketch->CloseEdition(),"CloseEdition failed");
}

void AiCadCreateSectionOffset(CATDocument *document, const CATUnicodeString &targetAlias,
 const CATUnicodeString &sourceAlias, const CATUnicodeString &axisAlias, double offsetMm)
{
 CreateSectionOffset(document,targetAlias,sourceAlias,axisAlias,offsetMm,false);
}

void AiCadCreateInternalSectionOffset(CATDocument *document, const CATUnicodeString &targetAlias,
 const CATUnicodeString &sourceAlias, const CATUnicodeString &axisAlias, double offsetMm)
{
 CreateSectionOffset(document,targetAlias,sourceAlias,axisAlias,offsetMm,true);
}

void AiCadPositionSketch(CATDocument *document, const CATUnicodeString &targetAlias,
 const CATUnicodeString &axisAlias, bool xyPlane)
{
 CATISpecObject_var target=FindUnique(document,targetAlias),axis=FindUnique(document,axisAlias);
 CATISketch_var sketch(target);
 if(sketch==NULL_var||sketch->InEdition()||!sketch->IsEmpty())
  throw std::runtime_error("Positioning requires an empty closed sketch");
 PositionSketch(target,axis,xyPlane?2:0);
}
