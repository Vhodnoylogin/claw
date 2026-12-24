# CLAW dependency graph

[dependency-graph.json](dependency-graph.json) is the portable view of the CLAW product graph. It includes selected features, requirements, obligations, observations, issues, and immediate relationships that are useful to users and contributors. The stable IDs and edge direction come from the project graph. This file is an informational snapshot. The original Git journal and pinned Dolt revision identify the historical export. [graph-snapshot.json](graph-snapshot.json) retains the later product checkpoint from f5096e9. Both snapshots and their recorded locators are preserved unchanged. See [provenance](../verification/README.md).

## Reading the graph

- A feature state records the status of that node in the project graph. Look for the linked obligations and observations to determine the scope actually verified.
- A requirement describes expected behavior. An obligation describes a check. An observation describes a bounded result for its recorded inputs. An isolated pass or offline test does not qualify the complete retail installation.
- A product ( `belongs-to` edge target) owns its feature or capability. In a `uses-test` or `uses-operations` edge the source uses the target. In `observed-on` the observation points to the tested feature. In `affects` the open or resolved issue points to the affected feature.
- Observation commit and digest fields identify recorded inputs or evidence. Raw logs, local paths, screenshots and unpublished working materials are omitted.

## Integration boundaries

| Area | Boundary |
| --- | --- |
| Human-to-wolf conversion | CLAW owns body-family selection, the morph matrices, shape projection, regional coat selection and transformation lifecycle. |
| Runtime assets | The core composes models, TRI morphs, textures and physics provider options. A passing configuration is scoped to its actual assets and provider. |
| Skyrim VR | The add-on composes with the CLAW core and VRIK for the first-person body. Optional contact and NPC tail motion have separate claims and controls. The VR player does not require autonomous tail motion. |
| Morphbench | Offline morph and matrix inspection, XML editing, and collider authoring are scoped to the checked assets and utility revision. |
| Skyrim Autotest and MO2 API Bridge | Automated game observations and test environment operations are engineering dependencies. Ordinary CLAW users do not need these test tools. |

## Browse from any checkout

Use the `architecture/graph/` directory of the repository or open the JSON file on GitHub. Stable IDs are searchable in both graph data and the [core documentation](../../development/docs/core/), [VR add-on documentation](../../development/claw%20vr/README.md) and [continuation notes](current-state.md). Run these read-only commands at the root of a local checkout.

```sh
rg -n '"claw-vr-extension-feature"' architecture/graph/dependency-graph.json
rg -n '"claw-vr-posed-skin-and-provider-frames"' architecture/graph/dependency-graph.json
git log -1 -- architecture/graph/dependency-graph.json
git show <revision>:architecture/graph/dependency-graph.json
```

Read the graph at the revision under review. Use the branch's present source to find the current implementation and a node's recorded commit to identify earlier verified inputs, when that commit is available. To follow an issue or requirement, search its ID, inspect edges with that ID as either endpoint, then open the neighboring nodes. A newer implementation calls for its own applicable evidence.

The [formal architecture files](../verification/) keep their original identifiers. The current portable view is exported from the shared 14 December 2026 checkpoint. It includes CLAW and the directly relevant graph edges from engineering dependencies.
