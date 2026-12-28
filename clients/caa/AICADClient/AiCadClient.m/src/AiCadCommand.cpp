#include "CATStateCommand.h"
#include "CATCreateExternalObject.h"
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
 public:
 AiCadCommand():CATStateCommand("AiCadCommand") {}
 virtual ~AiCadCommand() {}
 virtual void BuildGraph()
 {
  AiCadTrace("callback");
  std::wstring client=Environment(L"AICAD2_CLIENT"),installation=Environment(L"AICAD2_HOME");
  bool installed=!client.empty();
  if(!installed)client=Environment(L"AICAD2_PYTHON");
  if(client.empty()||installation.empty()) {
   MessageBoxW(NULL,L"AI CAD launch configuration is missing. Use the isolated CATEnv launcher.",L"AI CAD",MB_OK|MB_ICONERROR);
   AiCadTrace("missing_launch_configuration"); RequestDelayedDestruction(); return;
  }
  wchar_t pid[32];swprintf_s(pid,L"%lu",GetCurrentProcessId());
  std::wstring line=Argument(client)+(installed?L" panel --pid ":L" -E -s -B -X utf8 -m clients.panel --pid ")+pid;
  std::vector<wchar_t> command(line.begin(),line.end());command.push_back(0);
  STARTUPINFOW startup={sizeof(startup)};PROCESS_INFORMATION process={0};
  if(CreateProcessW(client.c_str(),&command[0],NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,installation.c_str(),&startup,&process)) {
   CloseHandle(process.hThread);CloseHandle(process.hProcess);AiCadTrace("panel_started");
  } else {
   MessageBoxW(NULL,L"Unable to start the local AI CAD task panel.",L"AI CAD",MB_OK|MB_ICONERROR);AiCadTrace("panel_start_failed");
  }
  RequestDelayedDestruction();
 }
};
CATCreateClass(AiCadCommand);
