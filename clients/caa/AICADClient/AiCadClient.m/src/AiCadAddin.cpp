#include "AiCadAddin.h"
#include "AiCadTrace.h"
#include "CATCreateWorkshop.h"
#include "CATCommandHeader.h"
#include "TIE_CATIAfrGeneralWksAddin.h"
MacDeclareHeader(AiCadHeader);
TIE_CATIAfrGeneralWksAddin(AiCadAddin);
// 字典登记AiCadExtension；它必须与DataExtension的扩展目标一致。
CATImplementClass(AiCadAddin,DataExtension,CATBaseUnknown,AiCadExtension);
AiCadAddin::AiCadAddin() { AiCadTrace("constructor"); }
AiCadAddin::~AiCadAddin() {}
void AiCadAddin::CreateCommands()
{
 AiCadTrace("CreateCommands");
 new AiCadHeader("AiCadOpen","AiCadClient","AiCadCommand",(void*)0);
 // 原生读取与构造能力由CAD模块执行；客户端仅登记命令，不拥有建模状态。
 new AiCadHeader("AiCadReadOffsets","AiCadNativeCommands","AiCadReadOffsetsCommand",(void*)0);
 new AiCadHeader("AiCadSurfaceOffset","AiCadNativeCommands","AiCadSurfaceOffsetCommand",(void*)0);
 new AiCadHeader("AiCadInternalOffset","AiCadNativeCommands","AiCadInternalOffsetCommand",(void*)0);
 new AiCadHeader("AiCadPositionSketch","AiCadNativeCommands","AiCadPositionSketchCommand",(void*)0);
 new AiCadHeader("AiCadSectionOffset","AiCadNativeCommands","AiCadSectionOffsetCommand",(void*)0);
}
CATCmdContainer *AiCadAddin::CreateToolbars()
{
 AiCadTrace("CreateToolbars");
 NewAccess(CATCmdContainer,bar,AiCadToolbar);
 NewAccess(CATCmdStarter,button,AiCadButton);
 SetAccessCommand(button,"AiCadOpen");
 SetAccessChild(bar,button);
 AddToolbarView(bar,1,Right);
 return bar;
}
