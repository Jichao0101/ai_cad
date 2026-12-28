#define AICAD_NATIVE_READ_BUILD
#include "AiCadSketchRead.h"
#include "CATDocument.h"
#include "CATInit.h"
#include "CATIPrtContainer.h"
#include "CATIDescendants.h"
#include "CATLISTV_CATISpecObject.h"
#include "CATISketch.h"
#include "CATI2DWFGeometry.h"
#include "CATI2DOffset.h"
#include "CATI2DOffsetOperator.h"
#include "CATIGSMUseOffset.h"
#include "CATICkeParm.h"
#include "CATIAlias.h"
#include <windows.h>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <vector>
#include <cmath>

static void Check(HRESULT status, const char *operation)
{
 if(FAILED(status)) {std::ostringstream message;message<<operation<<" failed: "<<std::hex<<status;throw std::runtime_error(message.str());}
}

static std::string Json(const CATUnicodeString &text)
{
 std::vector<wchar_t> value(text.GetLengthInChar()+1,0);text.ConvertToWChar(&value[0]);
 std::ostringstream out;out<<'"';
 // 转义UTF-16码元，保留中文及代理对，不依赖进程ANSI代码页。
 for(size_t i=0;value[i];++i) out<<"\\u"<<std::hex<<std::setw(4)<<std::setfill('0')<<unsigned(value[i]);
 out<<'"';return out.str();
}

static std::string Identity(CATBaseUnknown *object)
{
 if(!object)return "null";
 CATISpecObject_var spec(object);CATIAlias_var alias(object);
 std::ostringstream out;out<<"{";
 if(spec!=NULL_var)out<<"\"native_name\":"<<Json(spec->GetName())<<",\"type\":"<<Json(spec->GetType());
 if(alias!=NULL_var) {if(spec!=NULL_var)out<<',';out<<"\"alias\":"<<Json(alias->GetAlias());}
 out<<"}";return out.str();
}

void AiCadSetSurfaceOffset(CATDocument *document, const CATUnicodeString &alias,
                          bool setDeviation, double deviationNative)
{
 if(setDeviation&&(!std::isfinite(deviationNative)||deviationNative<0))
  throw std::runtime_error("Finite nonnegative native deviation required");
 CATInit_var init(document);
 if(init==NULL_var)throw std::runtime_error("Part document has no CATInit");
 CATBaseUnknown *root=init->GetRootContainer("CATIPrtContainer");
 if(!root)throw std::runtime_error("Part container unavailable");
 CATIPrtContainer_var container(root);root->Release();
 if(container==NULL_var)throw std::runtime_error("Part container interface unavailable");
 CATISpecObject_var part=container->GetPart();CATIDescendants_var descendants(part);
 if(descendants==NULL_var)throw std::runtime_error("Part descendants unavailable");
 CATListValCATISpecObject_var features;descendants->GetAllChildren("CATIGSMUseOffset",features);
 CATIGSMUseOffset_var target;int matches=0;
 for(int i=1;i<=features.Size();++i) {
  CATIAlias_var name(features[i]);
  if(name!=NULL_var&&name->GetAlias()==alias){target=features[i];++matches;}
 }
 if(matches!=1||target==NULL_var)throw std::runtime_error("Surface offset alias must match exactly once");
 if(setDeviation)Check(target->SetOffsetDeviation(deviationNative),"SetOffsetDeviation");
 else Check(target->SetOffsetType(CATGSMOffset_Constant),"SetOffsetType Constant");
}

int AiCadDescribeSurfaceOffsets(CATDocument *document, std::ostream &out)
{
 CATInit_var init(document);
 if(init==NULL_var)throw std::runtime_error("Part document has no CATInit");
 CATBaseUnknown *root=init->GetRootContainer("CATIPrtContainer");
 if(!root)throw std::runtime_error("Part container unavailable");
 CATIPrtContainer_var container(root);root->Release();
 if(container==NULL_var)throw std::runtime_error("Part container interface unavailable");
 CATISpecObject_var part=container->GetPart();CATIDescendants_var descendants(part);
 if(descendants==NULL_var)throw std::runtime_error("Part descendants unavailable");
 CATListValCATISpecObject_var features;descendants->GetAllChildren("CATIGSMUseOffset",features);
 for(int i=1;i<=features.Size();++i) {
  CATIGSMUseOffset_var offset(features[i]);
  if(offset==NULL_var)throw std::runtime_error("Surface offset interface unavailable");
  CATGSMOffsetType type;CATGSMOffsetRegularisationType regularization;
  double deviation=0;int suppress=-1;CATBoolean reversed;
  CATICkeParm_var value;CATLISTV(CATIMmiMechanicalFeature_var) tricky;
  Check(offset->GetOffsetType(type),"GetOffsetType");
  Check(offset->GetOffsetDeviation(deviation),"GetOffsetDeviation");
  // 常量偏置可能没有正则化属性；保留HRESULT，不能把读取失败当成默认设置。
  HRESULT regularizationStatus=offset->GetRegularizationType(regularization);
  Check(offset->GetSuppressModeValue(suppress),"GetSuppressModeValue");
  Check(offset->GetInvertDirection(reversed),"GetInvertDirection");
  Check(offset->GetCkeOffsetValue(value),"GetCkeOffsetValue");
  Check(offset->GetTrickyFaces(tricky),"GetTrickyFaces");
  if(value==NULL_var)throw std::runtime_error("Surface offset value unavailable");
  out<<"{\"record\":\"surface_offset\",\"feature\":"<<Identity(features[i])
     <<",\"offset_type\":"<<int(type)<<",\"regularization_status\":"<<static_cast<long>(regularizationStatus)
     <<",\"regularization_type\":";
  if(SUCCEEDED(regularizationStatus))out<<int(regularization);else out<<"null";
  out<<",\"deviation_native\":"<<std::setprecision(17)<<deviation
     <<",\"suppress_mode\":"<<suppress<<",\"reversed\":"<<(reversed?"true":"false")
     <<",\"value_text\":"<<Json(value->Show())<<",\"tricky_face_count\":"<<tricky.Size()<<"}"<<std::endl;
 }
 return features.Size();
}

int AiCadDescribeOffsets(CATDocument *document, std::ostream &out)
{
 CATInit_var init(document);
 if(init==NULL_var)throw std::runtime_error("Part document has no CATInit");
 CATBaseUnknown *root=init->GetRootContainer("CATIPrtContainer");
 if(!root)throw std::runtime_error("Part container unavailable");
 CATIPrtContainer_var container(root);root->Release();
 if(container==NULL_var)throw std::runtime_error("Part container interface unavailable");
 CATISpecObject_var part=container->GetPart();CATIDescendants_var descendants(part);
 if(descendants==NULL_var)throw std::runtime_error("Part descendants unavailable");
 CATListValCATISpecObject_var sketches;descendants->GetAllChildren("CATISketch",sketches);
 int offsets=0;
 for(int i=1;i<=sketches.Size();++i) {
  CATISketch_var sketch(sketches[i]);CATListValCATI2DWFGeometry_var geometries;
  Check(sketch->GetComponents("CATI2DWFGeometry",geometries),"GetComponents");
  CATISpecObject_var support=NULL_var;
  HRESULT supportStatus=sketch->GetPlanarSupport(support);
  double origin[3],horizontal[3],vertical[3];
  Check(sketch->GetAxisData(origin,horizontal,vertical),"GetAxisData");
  out<<"{\"record\":\"sketch\",\"sketch\":"<<Identity(sketches[i])<<",\"geometry_count\":"<<geometries.Size()
     <<",\"support_status\":"<<static_cast<long>(supportStatus)<<",\"support\":"<<Identity(support)<<",\"axis_data\":[";
  for(int k=0;k<9;++k) {if(k)out<<',';out<<std::setprecision(17)<<(k<3?origin[k]:(k<6?horizontal[k-3]:vertical[k-6]));}
  out<<"]}"<<std::endl;
  for(int j=1;j<=geometries.Size();++j) {
   CATI2DOffset_var offset(geometries[j]);
   if(offset==NULL_var)continue;
   CATICkeParm *parameter=NULL;CATBaseUnknown *reference=NULL;int corner=-1;
   Check(offset->GetOffsetParm(&parameter),"GetOffsetParm");
   if(!parameter)throw std::runtime_error("Offset parameter is null");
   // 参数单位文本与内部实数同时保留，不能将未确认单位的实数直接当mm。
   CATUnicodeString value=parameter->Show();double internal=parameter->Value()->AsReal();parameter->Release();
   Check(offset->GetCornerType(&corner),"GetCornerType");
   Check(offset->GetReferenceGeometry(IID_CATISpecObject,&reference),"GetReferenceGeometry");
   std::string referenceIdentity=Identity(reference);if(reference)reference->Release();
   out<<"{\"record\":\"offset\",\"sketch\":"<<Identity(sketches[i])
      <<",\"geometry\":"<<Identity(geometries[j])<<",\"reference\":"<<referenceIdentity
      <<",\"value_text\":"<<Json(value)<<",\"internal_value\":"<<std::setprecision(17)<<internal<<",\"corner_type\":"<<corner;
   CATI2DOffsetOperator_var external(geometries[j]);
   if(external!=NULL_var) {
    int mode=-1,propagation=-1;Check(external->GetOperMode(&mode),"GetOperMode");
    Check(external->GetPropagationType(&propagation),"GetPropagationType");
    out<<",\"external_operation_mode\":"<<mode<<",\"propagation_type\":"<<propagation;
   }
   out<<"}"<<std::endl;++offsets;
  }
 }
 return offsets;
}
