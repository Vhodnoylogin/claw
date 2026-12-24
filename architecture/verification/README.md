# Recorded models and checks

The pre-migration CLAW revision f5096e97e7d98d00c798ad6e64f1b2c757ddb6c5 contains the originals of c13q2.json under claw-graph/formal, the portable graph under claw-graph and the later graph snapshot under docs/development. The snapshots cover different revisions. Preserve the original identifiers and paths when comparing them.

The functional, product-architecture and product-plans/claw-delivery files in architecture/graph and architecture/verification come from the Skyrim Modding Journal at 86429109a2cf0f90bdb57077c290d083ad23fb6b, under projects/skyrim-modding/knowledge followed by the same subpath. Relative links in those historical inputs refer to that tree. Model, proof and Lean records in claw-delivery are evidence for their specified inputs. Proposals in the historical specification do not supersede product decisions.

The [audit contract](../graph/functional/claw-audit-visibility-contract.json) was accepted in decision 3373098153514000005 at Journal cfcc1a4c9474f790c994655be64c56c0102fddcc. Check product-architecture/claw-audit-visibility.lean with Lean and the standalone SMT-LIB cases with Z3. Keep negative cases separate. These models describe a locked read and the returned bytes before VM transport. They do not establish execution of the native callback. The proposed Plugin.cpp changes were still pending at migration. The earlier module refactor preceded its final contract review.

No historical archive, graph service or proof tool is needed for an offline product build.
