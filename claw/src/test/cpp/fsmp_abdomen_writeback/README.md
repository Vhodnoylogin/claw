# CLAW abdomen FSMP writeback, local SE candidate

This downstream patch targets the published
[Faster HDT-SMP 4.1.1 source](https://github.com/DaymareOn/hdtSMP64/releases/tag/v4.1.1).
The release build source is commit 2215ec3ba09adf0843a3291ed0437a6ca6d385e2.
The patch follows the upstream licence and its exceptions. Apply it to the actual
release source, including its matching dependencies. Build with the published
FSMP build instructions and the runtime-specific options. The local SE 1.7.104
candidate used the no-AVX provider configuration.

Only the race-specific model's renamed CLAW abdomen node in
`SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAbdomenTrial.xml` gets
parent-relative writeback. The solver still publishes WORLD normally. When
the driver still owns LOCAL, it also publishes the solved transform
relative to the animated spine. Reset, kinematic transition and teardown
restore the original LOCAL if it still matches the last value written.
That ownership check preserves a later writer's changes.

Tail motion uses its existing FSMP chain. The CLAW installer and this local
provider have separate installations. Keep the upstream provider and its
settings available as the default in other profiles. Game results on the
diagnostic provider do not establish universal AE or VR support. Follow the
SE abdomen locomotion fixture in `src/test/python/integration/` for the
ordinary Beast Form and walk/run checks.