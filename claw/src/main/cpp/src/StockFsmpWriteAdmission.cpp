#include "src/main/cpp/include/claw/StockFsmpWriteAdmission.h"

// Obligation claw-stock-fsmp-write-admission-check: the definition below is the
// single source of truth for the contract claw-stock-fsmp-write-admission-contract.
extern "C" int ClawStockFsmpWriteAdmission(int provider, int binding) {
    return (provider == 1 && binding == 1) ? 1 : 0;
}
