// 宿主内原生命令：借用当前文档执行读取或构造，不创建会话、不打开/关闭文档。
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
 virtual int Run(CATDocument *document, std::ostream &report) {
  int count=AiCadDescribeSurfaceOffsets(document,report);
  report<<"{\"record\":\"surface_offset_summary\",\"count\":"<<count<<"}"<<std::endl;
  return AiCadDescribeOffsets(document,report);
 }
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

// 设置与读取命令分开，单次只改一个属性，不更新、不保存、不自动重试。
class AiCadSurfaceOffsetCommand:public AiCadReadOffsetsCommand
{
 protected:
 virtual int Run(CATDocument *document, std::ostream &report)
 {
  std::wstring target=Env(L"AI_CAD_SURFACE_TARGET"),field=Env(L"AI_CAD_SURFACE_FIELD"),value=Env(L"AI_CAD_SURFACE_VALUE");
  if(target.empty()||(field!=L"constant"&&field!=L"deviation_native"))
   throw std::runtime_error("Explicit surface offset target and field required");
  wchar_t *end=NULL;double deviation=wcstod(value.c_str(),&end);
  if(!end||end==value.c_str()||*end)throw std::runtime_error("Invalid native deviation value");
  CATUnicodeString alias;alias.BuildFromWChar(target.c_str());
  AiCadSetSurfaceOffset(document,alias,field==L"deviation_native",deviation);
  int count=AiCadDescribeSurfaceOffsets(document,report);
  report<<"{\"record\":\"surface_offset_summary\",\"count\":"<<count<<"}"<<std::endl;
  return 0;
 }
 public:
 AiCadSurfaceOffsetCommand():AiCadReadOffsetsCommand("AiCadSurfaceOffsetCommand") {}
 virtual ~AiCadSurfaceOffsetCommand() {}
};
CATCreateClass(AiCadSurfaceOffsetCommand);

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

// 辐条定位不附带偏置创建；共享宿主绑定及一次性报告语义。
class AiCadPositionSketchCommand:public AiCadReadOffsetsCommand
{
 protected:
 virtual int Run(CATDocument *document, std::ostream &report)
 {
  std::wstring target=Env(L"AI_CAD_POSITION_SKETCH"),axis=Env(L"AI_CAD_POSITION_AXIS"),plane=Env(L"AI_CAD_POSITION_PLANE");
  if(target.empty()||axis.empty()||(plane!=L"XY"&&plane!=L"YZ"))
   throw std::runtime_error("Explicit sketch, axis and XY/YZ plane required");
  CATUnicodeString targetName,axisName;targetName.BuildFromWChar(target.c_str());axisName.BuildFromWChar(axis.c_str());
  AiCadPositionSketch(document,targetName,axisName,plane==L"XY");
  report<<"{\"record\":\"sketch_position\",\"plane\":\""<<(plane==L"XY"?"XY":"YZ")<<"\"}"<<std::endl;
  return AiCadDescribeOffsets(document,report);
 }
 public:
 AiCadPositionSketchCommand():AiCadReadOffsetsCommand("AiCadPositionSketchCommand") {}
 virtual ~AiCadPositionSketchCommand() {}
};
CATCreateClass(AiCadPositionSketchCommand);
