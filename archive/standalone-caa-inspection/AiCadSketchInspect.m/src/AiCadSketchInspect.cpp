// 指定Part的原生草图偏置读取器：独立只读会话，不操作交互宿主，不更新/保存来源。
// 输出逐行JSON；调用者必须看到最后的complete=true，不能把中途记录当完整成功。
#include "AiCadSketchRead.h"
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
  int offsets=AiCadDescribeOffsets(document,report);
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
