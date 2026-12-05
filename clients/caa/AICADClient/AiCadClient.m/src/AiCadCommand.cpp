#include "CATStateCommand.h"
#include "CATCreateExternalObject.h"
#include "CATFrmEditor.h"
#include "CATDocument.h"
#include "CATUnicodeString.h"
#include "AiCadTrace.h"
#include <string>
#include <vector>

static std::wstring Environment(const wchar_t *name)
{
 wchar_t value[32768]; DWORD length=GetEnvironmentVariableW(name,value,32768);
 return length>0 && length<32768 ? std::wstring(value,length) : std::wstring();
}
static std::wstring Argument(const std::wstring &value)
{
 // Windows CreateProcess参数转义；不经过cmd.exe或命令字符串替换。
 std::wstring result=L"\""; size_t slashes=0;
 for(size_t i=0;i<value.size();++i) {
  wchar_t c=value[i];
  if(c==L'\\') {++slashes;continue;}
  result.append(c==L'"'?slashes*2+1:slashes,L'\\'); slashes=0; result+=c;
 }
 result.append(slashes*2,L'\\'); result+=L'"'; return result;
}
class AiCadCommand : public CATStateCommand
{
 std::wstring _document;
 public:
 AiCadCommand():CATStateCommand("AiCadCommand")
 {
  // CAA要求在命令构造时读取当前Editor；不把CAA/COM对象交给外部进程。
  CATFrmEditor *editor=CATFrmEditor::GetCurrentEditor();
  CATDocument *doc=editor?editor->GetDocument():NULL;
  if(doc) {
   CATUnicodeString name=doc->StorageName();
   std::vector<wchar_t> buffer(name.GetLengthInChar()+1,0);
   name.ConvertToWChar(&buffer[0]); _document=&buffer[0];
  }
 }
 virtual ~AiCadCommand() {}
 virtual void BuildGraph()
 {
  AiCadTrace("callback");
  std::wstring python=Environment(L"AI_CAD_PYTHON"),panel=Environment(L"AI_CAD_PANEL"),connection=Environment(L"AI_CAD_CONNECTION"),journals=Environment(L"AI_CAD_CLIENT_JOURNALS");
  DWORD attributes=GetFileAttributesW(_document.c_str());
  if(_document.empty() || attributes==INVALID_FILE_ATTRIBUTES || attributes&FILE_ATTRIBUTE_DIRECTORY) {
   MessageBoxW(NULL,L"Open a saved target document before starting AI CAD.",L"AI CAD",MB_OK|MB_ICONINFORMATION);
   AiCadTrace("no_saved_document"); RequestDelayedDestruction(); return;
  }
  if(python.empty()||panel.empty()||connection.empty()||journals.empty()) {
   MessageBoxW(NULL,L"AI CAD launch configuration is missing. Use the isolated CATEnv launcher.",L"AI CAD",MB_OK|MB_ICONERROR);
   AiCadTrace("missing_launch_configuration"); RequestDelayedDestruction(); return;
  }
  wchar_t pid[32];swprintf_s(pid,L"%lu",GetCurrentProcessId());
  std::wstring line=Argument(python)+L" -X utf8 "+Argument(panel)+L" --pid "+pid+L" --document "+Argument(_document)+L" --connection "+Argument(connection)+L" --journals "+Argument(journals);
  if(Environment(L"AI_CAD_AUTO_CONFIRM")==L"1") line+=L" --auto-confirm-technical";
  std::vector<wchar_t> command(line.begin(),line.end());command.push_back(0);
  STARTUPINFOW startup={sizeof(startup)};PROCESS_INFORMATION process={0};
  if(CreateProcessW(python.c_str(),&command[0],NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,NULL,&startup,&process)) {
   CloseHandle(process.hThread);CloseHandle(process.hProcess);AiCadTrace("panel_started");
  } else {
   MessageBoxW(NULL,L"Unable to start the local AI CAD task panel.",L"AI CAD",MB_OK|MB_ICONERROR);AiCadTrace("panel_start_failed");
  }
  RequestDelayedDestruction();
 }
};
CATCreateClass(AiCadCommand);
