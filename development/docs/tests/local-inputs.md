# Offline builds and integration fixtures

Use the local kit when reproducing a build on a machine with prepared assets. It
stays outside Git and outside the player distribution. Use a new build directory
for each SDK, runtime and generator. The normal individual CMake settings are
still available.

```powershell
$kit = 'D:/Skyrim Modding/Tools/CLAW'
$build = Join-Path $env:TEMP 'claw-se'
cmake -S development/tools/build -B $build -G 'Visual Studio 18 2026' -A x64 "-DCLAW_SDK_ROOT=$kit/sdk" -DCLAW_RUNTIME=SE -DFETCHCONTENT_FULLY_DISCONNECTED=ON -DCLAW_BUILD_PLUGIN=ON -DCLAW_BUILD_TESTS=ON
cmake --build $build --config Release --parallel 3
ctest --test-dir $build -C Release --output-on-failure
```

The SDK contains CommonLibSSE-NG sources under `commonlib`, a dependency
`prefix`, `pugixml` and `include/{IPluginInterface.h,claw-obody-api.h}`.
For the [SE reader](../../claw/src/cpp/stock-fsmp/build.py), use the same
`commonlib` and `prefix` with `reader/CommonLibSSE.lib` and `reader/3.25`.
The Bullet test uses `bullet/include/bullet`, `bullet/lib` and `tbb/lib`.
These are independent build inputs. Preserve the source revisions and licenses.

## Integration checks in another checkout

Prepare [the private Autotest adapter](../../claw/test/python/autotest/README.md)
outside the game. Set `$assets` to an existing prepared `development/claw/target`
directory and `$runner` to the adapter root. Set `$archive` to the original
Elegant 4K Player Only archive and `$nif` to the pinned `io_scene_nifly`
directory for the historical reproduction.

```powershell
$cli = "$build/development/claw/src/cpp/Release/claw-preset-tool.exe"
python -B development/tools/build/local_integration.py --kit $kit --assets $assets --adapter $runner --preset $cli --elegant $archive --pynifly $nif --seven-zip (Get-Command 7z.exe).Source
```

`test-assets.json` lists SHA-256 by relative path for the prepared body
resources, release references and Wild Preset fixture. Only missing files in
the ignored target are staged. Conflicting files stop the check.
`provenance.json` identifies the other kit files by relative name, size and
SHA-256. The six Player Only pins in `fixtures/receipt.json` describe the two
archives, Elegant, the historical native plugin and PyNifly. Replay variable
names come from `fixtures/replay` file stems. Archival path strings remain
provenance only. A successful offline check does not certify game behaviour.
