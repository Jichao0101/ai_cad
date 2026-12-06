// 宿主内只读命令：借用当前文档，不创建会话、不打开/关闭/修改来源。
#include "CATStateCommand.h"
#include "CATCreateExternalObject.h"
#include "CATFrmEditor.h"
#include "CATDocument.h"
#include "AiCadSketchRead.h"
#include <windows.h>
#include <sstream>
#include <string>
#include <vector>
#include <stdexcept>
#include <cwchar>
#include <iomanip>

static std::wstring Env(const wchar_t *key)
{
 wchar_t value[32768];DWORD n=GetEnvironmentVariableW(key,value,32768);
 return n>0&&n<32768?std::wstring(value,n):std::wstring();
}
class AiCadReadOffsetsCommand:public CATStateCommand
{
 CATDocument *_document;
 protected:
 virtual int Run(CATDocument *document, std::ostream &report) {return AiCadDescribeOffsets(document,report);}
 public:
 AiCadReadOffsetsCommand(const char *name="AiCadReadOffsetsCommand"):CATStateCommand(name),_document(NULL)
 {
  CATFrmEditor *editor=CATFrmEditor::GetCurrentEditor();
  if(editor)_document=editor->GetDocument();
 }
 virtual ~AiCadReadOffsetsCommand() {}
 virtual void BuildGraph()
 {
  std::wstring expected=Env(L"AI_CAD_NATIVE_DOCUMENT"),target=Env(L"AI_CAD_NATIVE_REPORT");
  if(!_document||expected.empty()||target.empty()) {RequestDelayedDestruction();return;}
  CATUnicodeString name=_document->StorageName();
  std::vector<wchar_t> storage(name.GetLengthInChar()+1,0);name.ConvertToWChar(&storage[0]);
  // 只接受启动时显式绑定的文件；独占创建输出，绝不覆盖Part或旧报告。
  if(_wcsicmp(&storage[0],expected.c_str())!=0) {RequestDelayedDestruction();return;}
  HANDLE output=CreateFileW(target.c_str(),GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
  if(output==INVALID_HANDLE_VALUE) {RequestDelayedDestruction();return;}
  std::ostringstream report;
  report<<"{\"record\":\"host\",\"pid\":"<<GetCurrentProcessId()<<"}"<<std::endl;
  try {
   int count=Run(_document,report);
   report<<"{\"record\":\"completion\",\"complete\":true,\"offset_count\":"<<count<<"}"<<std::endl;
  } catch(const std::exception &error) {
   // 转义错误字节，保留具体失败操作；不把部分执行误报为成功。
   report<<"{\"record\":\"completion\",\"complete\":false,\"error\":\"";
   for(const unsigned char *p=reinterpret_cast<const unsigned char *>(error.what());*p;++p)
    report<<"\\u00"<<std::hex<<std::setw(2)<<std::setfill('0')<<unsigned(*p);
   report<<"\"}"<<std::endl;
  }
  std::string bytes=report.str();DWORD written=0;
  WriteFile(output,bytes.data(),static_cast<DWORD>(bytes.size()),&written,NULL);
  CloseHandle(output);RequestDelayedDestruction();
 }
};
CATCreateClass(AiCadReadOffsetsCommand);

// 独立写命令，不改变既有只读命令语义；仍使用相同宿主绑定与报告生命周期。
class AiCadSectionOffsetCommand:public AiCadReadOffsetsCommand
{
 bool _internal;
 protected:
 virtual int Run(CATDocument *document, std::ostream &report)
 {
  std::wstring target=Env(L"AI_CAD_OFFSET_SKETCH"),source=Env(L"AI_CAD_OFFSET_SOURCE"),value=Env(L"AI_CAD_OFFSET_MM"),axis=Env(L"AI_CAD_OFFSET_AXIS");
  if(target.empty()||source.empty()||value.empty()||axis.empty())throw std::runtime_error("Missing explicit offset arguments");
  wchar_t *end=NULL;double offset=wcstod(value.c_str(),&end);
  if(!end||end==value.c_str()||*end)throw std::runtime_error("Invalid offset value");
  CATUnicodeString targetName,sourceName,axisName;axisName.BuildFromWChar(axis.c_str());targetName.BuildFromWChar(target.c_str());sourceName.BuildFromWChar(source.c_str());
  if(_internal)AiCadCreateInternalSectionOffset(document,targetName,sourceName,axisName,offset);
  else AiCadCreateSectionOffset(document,targetName,sourceName,axisName,offset);
  return AiCadDescribeOffsets(document,report);
 }
 public:
 AiCadSectionOffsetCommand(bool internal=false):AiCadReadOffsetsCommand(internal?"AiCadInternalOffsetCommand":"AiCadSectionOffsetCommand"),_internal(internal) {}
 virtual ~AiCadSectionOffsetCommand() {}
};
CATCreateClass(AiCadSectionOffsetCommand);

class AiCadInternalOffsetCommand:public AiCadSectionOffsetCommand
{
 public:
 AiCadInternalOffsetCommand():AiCadSectionOffsetCommand(true) {}
 virtual ~AiCadInternalOffsetCommand() {}
};
CATCreateClass(AiCadInternalOffsetCommand);
