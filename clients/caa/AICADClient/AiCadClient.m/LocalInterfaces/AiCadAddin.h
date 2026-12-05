#include "CATBaseUnknown.h"
class CATCmdContainer;
class AiCadAddin : public CATBaseUnknown
{
 CATDeclareClass;
 public:
 AiCadAddin();
 virtual ~AiCadAddin();
 void CreateCommands();
 CATCmdContainer *CreateToolbars();
};
