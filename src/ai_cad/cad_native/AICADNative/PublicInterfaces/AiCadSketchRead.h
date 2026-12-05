// 同一RADE/MSVC运行时的宿主内只读接口。借用document，不创建/删除会话，不保存文档。
#pragma once
#include <iosfwd>
class CATDocument;
#ifdef AICAD_NATIVE_READ_BUILD
#define AICAD_NATIVE_READ_API __declspec(dllexport)
#else
#define AICAD_NATIVE_READ_API __declspec(dllimport)
#endif
// 返回偏置数；失败抛出std::exception。输出可能不完整，调用者必须在成功后记录completion。
AICAD_NATIVE_READ_API int AiCadDescribeOffsets(CATDocument *document, std::ostream &report);
