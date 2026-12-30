# SE motion trial 0.16.0-dev.1

Compare against the original 0.15.0 SE archive. The trial changes horizontal joint damping from 0.65 to 0.75. It keeps vertical damping at 0.8. The reader admits four additional XML hashes. The runtime DLL is unchanged.

Use motion_trial.py in development/tools/release-builder/src with the released archive, a fresh stock-fsmp reader build directory and a new .7z destination. Install each archive separately in MO2. Enable one at a time. Use HIMBO and 3BA, native linkage, both motion options, no OBody. Test platform was SE 1.7.104 with FSMP 4.1.1, DevBench 1.44.0, Autotest 0.7.0 and FSMP observer 1.1.2. The pinned save is in Tools/CLAW/fixtures/se/save. Use an isolated profile with local saves and QASmoke. Set the subject read policy for CLAWDistributionNative.GetStatus on 0x14. Only the exact localized achievement warning is eligible for confirmation.

Generate the scenario with turn_response.py --scenario. Check it with config-check before a managed run. After normal exit, unchanged saves, verified restoration and closure, pass the run directory and expected horizontal damping to turn_response.py. Verify providers against the selected archive before interpreting results.

turn-016.json records one run per variant. Each includes four yaw changes and ten post-step samples after each change. Reported horizontal path is the sum of sampled XY distances in each moving parent frame divided by the observed span. Z measures local body origin, not skin sag. The physics observer initially arms without a body sample. Only observed steps are analyzed.

No consistent improvement across the four sites. The timing and animation phase differ between runs. These samples cannot resolve the initial peak or prove shorter settling. Do not promote this tuning on the strength of this pair.
