#include "AiCadAddin.h"
#include "AiCadTrace.h"
#include "CATCreateWorkshop.h"
#include "CATCommandHeader.h"
#include "TIE_CATIAfrGeneralWksAddin.h"
MacDeclareHeader(AiCadHeader);
TIE_CATIAfrGeneralWksAddin(AiCadAddin);

CATImplementClass(AiCadAddin,DataExtension,CATBaseUnknown,AiCadExtension);
AiCadAddin::AiCadAddin() { AiCadTrace("constructor"); }
AiCadAddin::~AiCadAddin() {}
void AiCadAddin::CreateCommands()
{
 AiCadTrace("CreateCommands");
 new AiCadHeader("AiCadOpen","AiCadClient","AiCadCommand",(void*)0);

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
