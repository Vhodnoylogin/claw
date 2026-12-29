# Release, source layout and development branches

This is the owner's default CLAW workflow. The shared repository standard is
[published separately](https://github.com/Vhodnoylogin/ai-project-meta/blob/55e5087852e6ac9c5037b3aeccb3812fa617e7eb/infrastructure/admin/knowledge/release-branches.md).

## Source and ownership

Each module under development/ keeps implementation in src/ and authored inputs in resources/; maintain all
unit/integration tests, actor/scene source, presets and inspection configuration
in `test/`. Include both trees on `main`. This replaces the former root
`test/` and `tests/` split. Keep generated files in ignored `target/` or an
explicit external build directory. DLL, PEX, compiled ESP, reproducible NIF/TRI,
ZIPs and build reports are output, not source; LFS does not change that boundary.
Binary source resources need origin/hash/licence records within the hierarchy.
See [versioning.md](versioning.md).

The [Morphbench comparison plugin](../../morphbench-plugin/README.md) is built from
CLAW's own sources and shipped separately. Consumers pin the public headers
and compile a compatible evaluator. Keep the editor out of both gameplay packages.

## Build and release correspondence

Build from a known source commit with pinned donors, tools and dependencies.
Keep the build recipe, compile/packaging code and reusable tests in source.
Record selected input identities and generated member/archive hashes outside the
installable runtime payload, with maintained publication facts linked to the
matching source commit. Do not label an archived reference set as a fresh build.
The reorganized donor pipeline passed its strict Blender/body checks and
reproduced all six 0.7 body destinations; [rebuild.md](rebuild.md) records that
scope. Native/archive acceptance remains a separate check. Old gameplay
acceptance applies to its exact original runtime set.

Prepare one complete working CLAW archive and, when useful, a separate optional
`test_` archive. The working archive contains ready runtime/install files,
required copyright/licence notices and brief user instructions only. Keep
developer source bundles, build instructions/toolchains and test fixtures out
of it. Publish matching source and rebuild instructions on GitHub, with an exact
source reference and any required source-availability notices; necessary
interpreted runtime code remains runtime content.

Keep dependencies installed as separate mods with the full
transitive requirement chain. Validate the actual ZIP and serialized FOMOD for
every supported choice: required destinations, duplicate-source copies, licences,
matching source delivery where required and minimality. Exclude test actors,
physics/VR experiments, tools, backups and unrelated donor material from the
working installer. Verify the selected files and manager accounting when
installation is in scope. Packaging alone does not install or test the mod.

The serialized installer must require active `RaceMenu.esp`. For the optional
FSMP routes, validate every XML system inside the ZIP against its driven bones
and anchors. Check all four combinations when the breast option is included.
Check every model selection against the matching sex and weight. The FSMP
model must preserve the base geometry and add the matching XML link at its scene
root. When neither effect applies to a body, select its base models with no FSMP
hook or installed XML.

Publish generated archives as GitHub Release assets or distribution-site files,
not inside Git/LFS. Preserve historical release assets and tags. A new source
layout does not retroactively alter or requalify those archives.

For an authorized Nexus update, use the built-in browser. Keep every working
previous version visible in Old files, with both download options available.
Only archive an earlier file for a confirmed defect. Check the visible file
list and scan result after saving. Lead the description with the difference
players will see, the affected characters and how to enable the options.
Keep technical evidence in the linked test notes.

## Feature branches and releases

`main` is the primary branch. Base `develop` on `main`. Start every
independent feature on `dev/<feature_name>` from `develop`. Separate
worktrees let multiple local features progress at the same time.

1. When preparing a version, create `release_<version>` from the
   synchronized base. For example, use `release_0.15.0` for 0.15.0.
2. Merge only completed features selected for that version into its
   release branch. Keep ongoing work on its own feature branches.
3. Check the combined sources, tests, installer contents and compatibility
   on the release branch. Record any release fixes there. Verify the
   intended remote is `Vhodnoylogin/claw`.
4. Merge the completed release branch into `main`. Tag the resulting
   release commit on `main` and synchronize `develop` to that commit.
   Check that both branch tips and the peeled tag agree. Preserve existing
   worktrees, historical tags and assets.

The release branch is for the selected features of one version. Changes
to a separately distributed editor can remain on its feature branch
while the game is released independently.

## Page and file publication

For SE and VR measurements, use the body and equipment required by the test.
Before taking a screenshot, make sure every human in the frame is dressed,
including bystanders. If clothing would change the measurement, finish that
test without screenshots and stage a separate shot. Check the framing and
materials before selecting images for publication.

Prepare description, file text, changelog, requirements and approved screenshots
before uploading. Keep technical details in the final spoiler and linked author
credits last. Respect the owner's gallery and formatting decisions. On Nexus use
a descriptive version-free public file display name and its separate version
field. Local archive filenames may retain a version for immutable provenance.

The owner-set public product title is **CLAW - Customizable Lycanthrope Appearance
and Weight**. Nexus file/update-group fields have a 50-character limit; their
saved version-free label is **CLAW - Custom Lycanthrope Appearance and Weight**.
The version belongs in its separate field. Preserve the owner's current page
title; changing a download label never authorizes a separate General-page rename.
Required tool groups use the stable
names **Morphbench Application** and **Morphbench Launcher**. Keep historical
records and game plugin identifiers unchanged when changing presentation names.

Apply the prepared content only within the owner's publication authority, then
verify public file/page identities and actual download availability. Uploaded,
quarantined, reviewed and downloadable are different states. Preserve the source
commit and archive hash, actual runtime coverage and remaining limitations.
A universal CommonLib build does not itself prove equivalent SE/AE/VR engine
acceptance. Never bypass scanner review by repeatedly reuploading the same file.

## Cleanup

After preserving source and reusable tests and completing the relevant work or
publication, inventory exact task-owned temporary files. Resolve every deletion
target inside the intended staging directory. Retain the final archive, necessary
input/rollback material, provenance and evidence. Owner screenshot originals and
unrelated mods or checkouts are not temporary files.

For game tests, exit through the game menu and verify native plus separately held
optional restoration before cleaning their session files. Active workers, live
profiles, saves, command databases and custody remain protected. An unresolved
restoration or publication issue delays affected cleanup. Record what was removed;
never fabricate completion or bypass a hold to make an inventory executable.
