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
// 曲面偏置设置只读快照；不更新特征，不推断单位或几何等效性。
AICAD_NATIVE_READ_API int AiCadDescribeSurfaceOffsets(CATDocument *document, std::ostream &report);

class CATUnicodeString;
// 仅设置唯一命名曲面偏置的Constant类型或原生偏差；更新/保存由执行端负责。
AICAD_NATIVE_READ_API void AiCadSetSurfaceOffset(CATDocument *document,
    const CATUnicodeString &alias, bool setDeviation, double deviationNative);
// 在调用者准备的空草图内创建外部面求交偏置。单位为mm；不保存文档或创建会话。
// sourceAlias/targetAlias在该Part内必须唯一；失败后禁止盲目重放，调用者核对产物。
AICAD_NATIVE_READ_API void AiCadCreateSectionOffset(CATDocument *document,
    const CATUnicodeString &targetAlias, const CATUnicodeString &sourceAlias,
    const CATUnicodeString &axisAlias, double offsetMm);

// 在ZX定位草图中关联投影一条3D曲线，再建立内部二维偏置；禁止重复投影同一源。
AICAD_NATIVE_READ_API void AiCadCreateInternalSectionOffset(CATDocument *document,
    const CATUnicodeString &targetAlias, const CATUnicodeString &sourceAlias,
    const CATUnicodeString &axisAlias, double offsetMm);

// 仅定位空草图：false=YZ(Y/Z)，true=XY(Y/-X)；不创建偏置或写死空间坐标。
AICAD_NATIVE_READ_API void AiCadPositionSketch(CATDocument *document,
    const CATUnicodeString &targetAlias, const CATUnicodeString &axisAlias, bool xyPlane);
