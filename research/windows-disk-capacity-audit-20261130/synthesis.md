# Synthesis

Scan date: 2026-11-30. This synthesis separates local metadata observations from Microsoft
documentation. No files were moved, deleted, opened, hashed, or otherwise modified.

## Observations

- C: had about 23.94 GB free (2.5%) at the first volume query, but only about 16.49 GB free
  (1.73%) at the final check; E: remained spacious (about 1453.26 GB free, 39.0%). The audit did
  not write files, so the reason for the observed C: decrease is unresolved and should be checked
  before any large copy starts.
- The full C: metadata pass saw 3,764,510 files and about 932.339 GB, with 125 access errors and
  721 reparse points skipped. The result is approximate because protected/active paths were not
  bypassed.
- C:\\Users\\admin is about 667.471 GB: AppData 318.185 GB, Downloads 154.723 GB, Desktop
  90.283 GB, VirtualBox VMs 30.027 GB, .codex 28.760 GB, .lmstudio 28.220 GB.
- The dominant unusual consumer is `C:\\Users\\admin\\AppData\\Roaming\\.tlauncher` at about
  219.399 GB. Its `village-worker` repository is about 176.477 GB, including
  `build\\native-test-runs` about 128.837 GB, `run-world-investigation\\saves` about 11.019 GB,
  and `installation-backups` about 10.322 GB.
- Other high-impact data: the DOOM download folder about 118.158 GB; `C:\\Games` about 61.353 GB;
  `C:\\FL Stuff` about 39.971 GB; VirtualBox VDI about 30.025 GB; Comfy-Desktop about 32.876 GB;
  LM Studio models about 24.072 GB; `AppData\\Local\\uv\\cache` about 9.517 GB.
- System-managed files include `pagefile.sys` about 25.061 GB and `hiberfil.sys` about 6.021 GB.
  Recycle Bin metadata accounts for about 5.598 GB.

## Why `.tlauncher` is 219 GB

The path is a container for a custom Minecraft development workspace, not the size of the
TLauncher application. A scan of `C:\\Users\\admin\\AppData\\Roaming\\.tlauncher\\legacy\\Minecraft`
found about 219.397 GB in 1,890,468 files:

- `village-worker`: 176.477 GB. Its `build` is 140.949 GB, including `build\\native-test-runs`
  at 128.837 GB; `run-world-investigation` is 11.074 GB and `installation-backups` 10.322 GB.
- `mod-edit-kit`: 30.501 GB. Its `adapters` subtree is 27.054 GB, mostly
  `retrograde-retrogen` at 26.937 GB: `run-qa-server` 12.778 GB,
  `run-integrated-client-qa` 7.073 GB, and `run-client` 6.668 GB.
- `game`: 2.310 GB, including saves 0.930 GB, assets 0.613 GB, libraries 0.363 GB and versions
  0.103 GB.
- Other mod/test projects: `ala-update-test-20261009` 2.227 GB, `sulfur-inventory-ammo` 1.733 GB,
  `base-mover` 1.676 GB, plus smaller projects and backups.
- Launcher-related pieces are comparatively small: `launcher` about 0.035 GB and bundled `jre`
  about 0.334 GB.

Therefore the correct description is: `.tlauncher` is being used as a workspace for Minecraft
development, QA runs, worlds, adapters and generated artifacts. It is not a 219 GB launcher.

## Interpretation and priority

1. Highest-impact, lowest-risk move candidate after a user check: archive or move old
   `village-worker` generated runs/backups to E:, keeping active source, `.git`, and current runs on
   C:. The candidate is not a generic `.tlauncher` cache; it is a large project with generated
   artifacts, so check for active processes and current run names first.
2. Move the DOOM download/install folder and other large installers/archives from Downloads to E:
   after confirming they are not in use. Change the browser's future download location separately.
3. Move or relocate `C:\\Games`, `C:\\FL Stuff`, VirtualBox VM storage, Comfy model storage, and
   LM Studio model storage through each application's supported mechanism. Do not drag arbitrary
   application folders and expect registrations/paths to survive.
4. Consider tool-specific cache cleanup or relocation (`uv`, pip, npm, Gradle, NVIDIA, Comfy
   download cache) only after checking active processes and whether the cache is reproducible.
   Cleanup is usually better than moving a cache, but it is a separate mutation requiring approval.
5. Treat pagefile configuration, WSL relocation, WindowsApps/Program Files, and AppData profiles as
   system/application operations, not ordinary file moves. They need supported settings/workflows,
   backups and often a reboot or application reconfiguration.

## Immediate safety boundary

Nothing has been changed. Before any action, verify the exact path, close the owning application,
copy or archive to E:, compare size and file count (and hashes for important files), open/test from
E:, then remove the C: copy only after explicit confirmation and a rollback path exist. Do not
manually move `C:\\Windows`, `C:\\Program Files`, `C:\\ProgramData`, `C:\\Users\\admin\\AppData`,
`pagefile.sys`, `hiberfil.sys`, or the registered WSL VHDX.

## Open questions

- Which `village-worker` runs/backups are still needed or active?
- Is the DOOM folder an archive, a portable installation, or managed by a launcher?
- Which Comfy/LM Studio/FL/VirtualBox paths are configurable on this machine?
- Are the same-size model files actually identical? Verify with hashes before deduplicating.
