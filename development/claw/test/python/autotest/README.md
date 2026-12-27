# CLAW tests for Skyrim Autotest

Preset and OBody policies, matrix lifecycle, capture and morph analysis. The manual scene driver and the optional matrix field map are here too. Use skyrim_autotest.matrix_lifecycle.matrix_operations for the latter. A matrix test still needs a separately pinned native CLI and inputs. Preserve the complete target catalogue, sample windows and source keys.

## Prepare a private runner

Use 64-bit Python 3.12+ on Windows and trusted source checkouts. Set $repos to the folder containing both repositories. Select a new local output outside the game, MO2, mods and profiles. The preparation command copies the executor and the explicitly named Python test adapter, records hashes and runs offline tests. It never launches the game.

```powershell
$repos = 'D:/Skyrim Modding/Repositories'
$runner = Join-Path $env:TEMP ("autotest-claw-" + [guid]::NewGuid())
python -I -B "$repos/skyrim-autotest/development/tools/prepare_adapter.py" --claw "$repos/claw/development/claw/test/python/autotest" --output $runner --check
if ($LASTEXITCODE) { throw 'Check failed' }
python -I -B "$runner/run.py" guide --json
```

Skyrim Autotest 0.5.1 uses `--claw`. Starting with the tested 0.6.0a1
checkout, `--plugin` accepts the same directory. Pass one of those
arguments. The [descriptor](plugin.py) registers the eight modules under
`adapter/`, the preset selector and the native morph and matrix policies.
Keep `matrixLifecycle` separate from `morphSession`. The two-actor matrix
fixture requires the SE persistence profile.

To repeat the callback, read-policy and malformed-reply checks without
opening MO2, run these commands from the CLAW repository root after preparation.

```powershell
$env:CLAW_AUTOTEST_SOURCE = $runner
python -B -m unittest discover -s development/claw/test/python/integration -p test_cbpc_automatic_transport.py
python -I -B development/claw/test/python/integration/subject_reads.py $runner
```

Use `$runner` as the package root for source-based tests. Invoke `python -I -B "$runner/run.py" --config <config.json> config-check --scenario <scenario.json>` before a run. This developer-only code is outside the MO2 virtual filesystem. Install any required game-side DLL and manifest as a separate mod. Use a managed Autotest run with the shared Launch Queue for all game and MO2 access. Never request a second ticket for that run.

CLAW maintains these tests and the plugin descriptor. Skyrim Autotest
provides the shared session, transport and Geometry observer. Keep the
private runner out of the game distribution.

## Source

Adapted from Skyrim Autotest at `d0bdb4f0210ca54bff7ce8a16d033f6e70bc9fea`.
The transferred sources and tests retain the MIT license, copyright 2026 Vhodnoylogin.
