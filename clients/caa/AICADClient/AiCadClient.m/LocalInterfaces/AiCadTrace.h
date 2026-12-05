#include <windows.h>
#include <stdio.h>
// 只记录注册/回调阶段和宿主PID；凭据不进入插件日志。
static void AiCadTrace(const char *stage)
{
 wchar_t path[32768];
 if (!GetEnvironmentVariableW(L"AI_CAD_TRACE",path,32768)) return;
 HANDLE file=CreateFileW(path,FILE_APPEND_DATA,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
 if(file==INVALID_HANDLE_VALUE) return;
 char line[180]; int size=sprintf_s(line,"pid=%lu %s\r\n",GetCurrentProcessId(),stage);
 DWORD written=0; if(size>0) WriteFile(file,line,(DWORD)size,&written,NULL);
 CloseHandle(file);
}
