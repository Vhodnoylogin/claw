#pragma once

// Graph node: claw-stock-fsmp-write-admission (requirement)
// Graph node: claw-stock-fsmp-write-admission-contract (contract)
//   defines: claw-stock-fsmp-write-admission -> claw-stock-fsmp-write-admission-contract
// Graph node: claw-stock-fsmp-write-admission-check (obligation)
//   checked-by: claw-stock-fsmp-write-admission-contract -> claw-stock-fsmp-write-admission-check
//
// Contract: the C ABI integer predicate returns 1 exactly when both the provider
// and the binding equal 1, and 0 for every other pair of int values. This is a
// pure declaration/definition pair only; no runtime writes and no DLL admission
// behaviour are introduced by this contract.

extern "C" int ClawStockFsmpWriteAdmission(int provider, int binding);
