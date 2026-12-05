// 指定Part的原生草图偏置读取器：独立只读会话，不操作交互宿主，不更新/保存来源。
// 输出逐行JSON；调用者必须看到最后的complete=true，不能把中途记录当完整成功。
#include "CATSessionServices.h"
#include "CATDocumentServices.h"
#include "CATDocument.h"
#include "CATInit.h"
#include "CATIPrtContainer.h"
#include "CATIDescendants.h"
#include "CATLISTV_CATISpecObject.h"
#include "CATISketch.h"
#include "CATI2DWFGeometry.h"
#include "CATI2DOffset.h"
#include "CATI2DOffsetOperator.h"
#include "CATICkeParm.h"
#include "CATIAlias.h"
#include <windows.h>
#include <shellapi.h>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <vector>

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

static int DescribeOffsets(CATDocument *document, std::ostream &out)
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
  out<<"{\"record\":\"sketch\",\"sketch\":"<<Identity(sketches[i])<<",\"geometry_count\":"<<geometries.Size()<<"}"<<std::endl;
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

int main(int, char **)
{
 int count=0;wchar_t **args=CommandLineToArgvW(GetCommandLineW(),&count);
 if(!args||count!=3) {if(args)LocalFree(args);return 2;}
 CATUnicodeString input;input.BuildFromWChar(args[1]);
 // 独占创建报告，拒绝覆盖已有路径（包括误传的输入Part）。
 HANDLE output=CreateFileW(args[2],GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);LocalFree(args);
 if(output==INVALID_HANDLE_VALUE)return 3;
 std::ostringstream report;
 CATSession *session=NULL;CATDocument *document=NULL;bool created=false;int result=1;
 try {
  Check(Create_Session("AiCadSketchInspect",session),"Create_Session");created=true;
  Check(CATDocumentServices::OpenDocument(input,document,TRUE),"OpenDocument(read-only)");
  int offsets=DescribeOffsets(document,report);
  Check(CATDocumentServices::Remove(*document),"Remove");document=NULL;
  Check(Delete_Session("AiCadSketchInspect"),"Delete_Session");created=false;
  report<<"{\"record\":\"completion\",\"complete\":true,\"offset_count\":"<<offsets<<"}"<<std::endl;result=0;
 } catch(const std::exception &error) {
  report<<"{\"record\":\"completion\",\"complete\":false,\"error\":"<<Json(CATUnicodeString(error.what()))<<"}"<<std::endl;
 }
 if(document)CATDocumentServices::Remove(*document);
 if(created)Delete_Session("AiCadSketchInspect");
 std::string bytes=report.str();DWORD written=0;
 if(!WriteFile(output,bytes.data(),static_cast<DWORD>(bytes.size()),&written,NULL)||written!=bytes.size())result=4;
 CloseHandle(output);
 return result;
}
