# CLAW 0.14 core chest split

The core head material originally covered both the head and part of the
upper torso. The build moves the upper torso triangles into
`body_CLAWChest`. The true head remains `head`. Chest vertices still use
their original UVs and head material. The two shapes own independent shader
properties and the coat runtime applies the same head surface selection to
both. Existing fur shapes stay whole on the world body.

## Reproduce the asset build

Extract the base and motion meshes from the exact 0.13.0 SE release. The
recipe in `src/main/resources/recipes/core-chest-split.json` pins all five
NIFs, both TRI files and the XP32 skeleton. Supply an external output folder
and the reviewed PyNifly installation.

```text
python src/main/python/build-tools/split-core-chest.py --input-root <extracted-core> --skeleton <skeleton.nif> --pynifly <addon> --out <split-output>
```

The build checks the original packing, material, binds and weights through
PyNifly. Motion routes must agree with the static triangle partition so both
use the same remapped TRI. The head must contain zero breast morph entries
and zero positive breast weights. Copies of its original palette may still
declare the two P1 bones. The stock reader therefore binds breast geometry
through the new chest shape and its exact model/physics route hashes. The
two original NIF weight endpoints were byte-identical. Package the split into
the base SE installer with [`build.py package-core`](rebuild.md#claw-014-core-fomod),
which applies the matching geometry to every player and NPC route.

## Skyrim VR preview

Build `src/main/components/vr-body/build.py` with
`--profile src/main/components/vr-body/current-014-chest.json`. Supply
`<split-output>/vr-input` as the body root and the corresponding
`core-chest-split.json` as the runtime receipt. Keep the authored reference
and approved dependency inputs from the existing component build.

The preview hides the true head first-person shape and keeps the chest
visible. The matching static dispatch FOMOD still requires CLAW and VRIK.
Runtime observation must establish actual first-person dispatch, ordinary
transformation and return, material parity and virtual-hand contact.

Fit world contacts with explicit skin support from `body`,
`body_CLAWChest`, `head` and `claws`. The head region retains all source
triangles assigned to its attachment, including triangles from the chest-side
cut. Export those through the existing 42-slot pose interface. Keep the
geometric fit, CBPC registration and contact observations separate.
