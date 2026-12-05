// 外部面求交偏置的CAD原子实现；文档/空草图由执行端准备，保存及检查仍归执行端。
#define AICAD_NATIVE_READ_BUILD
#include "AiCadSketchRead.h"
#include "CATDocument.h"
#include "CATInit.h"
#include "CATIPrtContainer.h"
#include "CATIDescendants.h"
#include "CATLISTV_CATISpecObject.h"
#include "CATIAlias.h"
#include "CATISketch.h"
#include "CATI2DWFFactory.h"
#include "CATI2DOffset.h"
#include "CATICkeParm.h"
#include "CAT2DOffsetDefs.h"
#include <cmath>
#include <stdexcept>

static void Require(HRESULT result, const char *operation)
{
 if(FAILED(result))throw std::runtime_error(operation);
}
void AiCadCreateSectionOffset(CATDocument *document, const CATUnicodeString &targetAlias,
                             const CATUnicodeString &sourceAlias, double offsetMm)
{
 if(!document||!std::isfinite(offsetMm)||offsetMm==0)
  throw std::runtime_error("Explicit document and nonzero finite offset required");
 CATInit_var init(document);
 if(init==NULL_var)throw std::runtime_error("Part initialization unavailable");
 CATBaseUnknown *root=init->GetRootContainer("CATIPrtContainer");
 if(!root)throw std::runtime_error("Part container unavailable");
 CATIPrtContainer_var container(root);root->Release();
 if(container==NULL_var)throw std::runtime_error("Part container interface unavailable");
 CATIDescendants_var descendants(container->GetPart());
 if(descendants==NULL_var)throw std::runtime_error("Part descendants unavailable");
 CATListValCATISpecObject_var objects;descendants->GetAllChildren("CATISpecObject",objects);
 CATISpecObject_var source=NULL_var,target=NULL_var;int sources=0,targets=0;
 for(int i=1;i<=objects.Size();++i) {
  CATIAlias_var alias(objects[i]);if(alias==NULL_var)continue;
  if(alias->GetAlias()==sourceAlias) {source=objects[i];++sources;}
  if(alias->GetAlias()==targetAlias) {target=objects[i];++targets;}
 }
 if(sources!=1||targets!=1)throw std::runtime_error("Source and target aliases must be unique in Part");
 CATISketch_var sketch(target);CATI2DWFFactory_var factory(target);
 if(sketch==NULL_var||factory==NULL_var||sketch->InEdition()||!sketch->IsEmpty())
  throw std::runtime_error("Target must be an empty closed sketch");
 Require(sketch->OpenEdition(),"OpenEdition failed");
 try {
  CATISpecObject_var created=factory->OffsetGeometry(OffsetCornerType_Sharp,source,offsetMm,
      OffsetPropagType_None,NULL,NULL,OffsetModeType_Intersect);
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
