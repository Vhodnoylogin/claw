#include "src/main/cpp/include/claw/StockFsmpWriteAdmission.h"
#include <cstdio>
#include <type_traits>

int main() {
    static_assert(std::is_same_v<decltype(ClawStockFsmpWriteAdmission(static_cast<int>(1), static_cast<int>(1))), int>);
    if (ClawStockFsmpWriteAdmission(static_cast<int>(1), static_cast<int>(1)) != 1) {
        std::puts("AGPK_EFFICACY_ASSERTION:0");
        return 86;
    }
    if (ClawStockFsmpWriteAdmission(static_cast<int>(0), static_cast<int>(1)) != 0) {
        std::puts("AGPK_EFFICACY_ASSERTION:1");
        return 86;
    }
    if (ClawStockFsmpWriteAdmission(static_cast<int>(1), static_cast<int>(0)) != 0) {
        std::puts("AGPK_EFFICACY_ASSERTION:2");
        return 86;
    }
    if (ClawStockFsmpWriteAdmission(static_cast<int>(0), static_cast<int>(0)) != 0) {
        std::puts("AGPK_EFFICACY_ASSERTION:3");
        return 86;
    }
    if (ClawStockFsmpWriteAdmission(static_cast<int>(2), static_cast<int>(1)) != 0) {
        std::puts("AGPK_EFFICACY_ASSERTION:4");
        return 86;
    }
    if (ClawStockFsmpWriteAdmission(static_cast<int>(1), static_cast<int>(2)) != 0) {
        std::puts("AGPK_EFFICACY_ASSERTION:5");
        return 86;
    }
    std::puts("AGPK_EFFICACY_TEST_COMPLETED");
    return 0;
}
