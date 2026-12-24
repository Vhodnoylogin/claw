# CLAW module contracts

Claim claw-layout-contracts-1216. The baseline is c7203e581aca068db3f31cd4a07e30f14ccd77e0. The first file moves and exploratory code predate this model. It specifies the replacement contracts before implementing the final design.

* PresetSelection receives the requested family, retained family, empty flag and a unique name lookup. Reuse the existing preset only for a matching family. Choose again for a reset or opposite family. A missing saved name without a reset fails. An invalid catalog fails before selection. For an ordered catalog a matching entry has rank equal to the count of earlier matches. The scan counts down from the stable hash remainder. Its invariant through every prefix is remaining = target minus matches so far. No mutation during the scan.
* RequestChannels uses the same channel for the ledger and its terminal witness. A matching live pin takes precedence. Otherwise require an unquarantined binding with matching runtime and ownership. Check equivalence for either channel and arbitrary opposing signals.
* BuildPlan chooses core or VR test groups independently. The release builder owns archive actions. An input is selected by exact membership or source prefix. For a tracked regular file in src, test or resources, selection and omission form a partition. Paths are assumed normalized and module-relative. A rebuilt archive still requires the original hash checks and readback. No proof of file identity or tool execution is inferred.

Run formal-verify.py --claim claw-layout-contracts-1216 --strict. Check actual routing, source inventories, catalog ordering, request handling and fixtures separately. Exact native game behavior and release readiness are outside this claim.

The core and VR packagers may share one 7z round trip when each uses a fresh private staging directory. Commands fail on nonzero status. The helper returns only after creation, integrity test, exact membership, extraction and byte inventory equality. Each caller still validates its installer and owns the final rename. This proves the logical admission predicate under truthful outcomes. The model does not establish 7z behavior.
