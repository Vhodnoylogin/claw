# Actor queries and material leases

Claim claw-plugin-queries-1216 refers to CLAW ddd89d8db4154392088bd990b6ce36fef506c954. Keep the mutex across each read. Keep the raw identity lookup for status and error. Factor the additional quarantine check into visibleState. Audit reads also exclude unloaded actors. A recognized, available trait may be zero. Preserve the two distinct weight fields, profile and preset visibility, own morph suppression and coat request priority even when no state is visible. Use typed selectors with unchanged native signatures.

Move the retry and donor definitions intact beside MaterialLeaseState. The retry comparison is over mathematical integers after the original unsigned guard. Do not replace it with unsigned addition. Verify definition identity separately.

The last SMT assertion checks predicate and selector equivalence for arbitrary stable inputs. It assumes lookup, ledger and lock semantics. It does not certify the plugin binary. Compare the original and replacement C++ queries on synthetic states, check registrations and run the material tests.
