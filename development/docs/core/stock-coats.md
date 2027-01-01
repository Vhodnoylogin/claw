# Stock coat experiment (CLAW-015)

Offline only. Use the installed, decompressed SE or VR male werewolf mesh.
Keep all NIF and DDS files local. The generator changes texture references
on two torso layers and the head. It leaves teeth, eyes, skin maps and
all non-texture blocks alone. An incomplete set returns the original bytes.

From development, with Python 3.12+ and MorphBench 0.11.0:

    python -IB tools/stock_coat.py stock.nif inventory.txt trial.nif --coat dwc-p005
    python -IB claw/test/python/unit/check_stock_coat.py stock.nif inventory.txt PATH_TO_io_scene_nifly WORK_DIR

Use UTF-8 Data-relative texture paths, one per line. The inventory is a
caller input. In a running game verify loose winners and mounted archives
before enabling a coat. Regenerate on provider changes. A stored inventory
cannot detect uninstall. Never install the trial over the original.

## Offline observations, 2026-12-31

* Diverse Werewolves Collection 1.3.2 (7009), ZIP SHA-256
  887e84de33d950d7a63121476259a5b6f584e4ae937152b7bf114c29eca56021.
  The textures BSA has 132 entries. The two presets use four DDS files
  each, including the shared p005–028 normals for Natural. Verify the
  plugin mounts the BSA and check race and skin record conflicts in game.
* Werewolf Colour Sync Fluffworks Quality 2.0 (147697), archive SHA-256
  9d1e8b25ca89bfc534fc3bfe09946637c558cf24b73f44dbfaaefa69bccc73e1.
  Five diffuse pairs use stock normals. Shell textures require separate
  geometry. Comparing Red to stock at 1/1024 UV precision, 1736/1918,
  502/1212 and 862/977 unique stock UV triangles matched on the two body
  layers and head. Check seams and fur opacity. Avoid concurrent writers
  to the same skin when testing the original mod.
* Apex has separate fur and combined mouth/eye assets. Tamaska supplies
  meshes. Neither is an established drop-in stock coat. Elegant uses
  separate surfaces and needs its own layout. Do not ship third-party maps.

All seven generated variants reopened with matching geometry, normals,
UVs and weights. All 18 single-map omissions fell back. Only the file
inventory and DDS headers were checked for the providers. No in-game
rendering, permission to redistribute, or support for CLAW morphs implied.

