# Maintaining CLAW

See [local builds and tests](tests/local-inputs.md) for the optional offline SDK and the external integration fixtures.

The four sibling modules share a source archive layout. Relative to development/, claw/ is the SE and VR runtime, claw vr/ adds first-person resources, common part/ supplies the shared evaluator and morphbench-plugin/ builds the offline editor. The tools/release-builder/ package owns archive composition. Run [build.py](../tools/build/build.py) from the repository root. Keep Git credentials, machine paths and generated files out of distributions.

* Check the public headers and seven-profile exchange digest against [the editor pins](../morphbench-plugin/src/dependencies.json). The Morphbench application is external. CLAW_SOURCE_DIR accepts a checkout root or its development directory. External consumers using the old relative paths can point to development/ or retain their pinned source revision.
* For FSMP or collider comparisons, use identical assets in Morphbench and the game. Record revisions, settings, expected positions, bone transforms, contacts and motion alongside native logs separately for SE and VR. Keep the [scene index](../claw/test/README.md) with reusable inputs. Store machine logs separately by tool outside source control.
* For offline integration tests, set CLAW_AUTOTEST_SOURCE and PYTHONPATH to the directory containing skyrim_autotest, and CLAW_MATRIX_CAPTURE_CLI to the compiled claw-preset-tool. The prepared models, test plugins, reference manifests and CLAW_PLAYERONLY_PACKAGE are separate inputs. See [rebuild instructions](core/rebuild.md).
* Preserve origin, digest and licence for authored binaries. Keep generated DLL, PEX, ESP and archive payloads out of Git and LFS. Ship installable runtime files including interpreted scripts, required notices and brief instructions. Supply matching sources and build instructions separately. See [release workflow](core/release-workflow.md).
