# Research charter

## Primary question

Какие крупные данные на Windows-диске C: безопасно можно перенести на E:, какие можно очищать только после проверки, а какие нельзя переносить вручную? Провести read-only инвентаризацию объёма томов, крупнейших каталогов/файлов, кэшей, архивов, репозиториев, игр/медиа и временных артефактов; не раскрывать содержимое файлов и не менять состояние системы.

## Scope and exclusions

Scope is a local Windows storage audit as of 2026-11-30, using metadata only (paths, sizes,
timestamps, attributes and known file extensions; never file contents). The output is a prioritized
candidate list for a later, user-approved move from C: to E:, not an authorization to change files.

Bounded subquestions and observable outputs:

1. What are the total/free capacities of all fixed volumes, and how much headroom exists on E:?
   Output: volume table in the synthesis.
2. Which top-level and second-level directories on C: account for the most space?
   Output: ranked directory tables with scan coverage and exclusions.
3. Which individual files and file families are unusually large (archives, installers, VM/disk
   images, media, model weights, build artifacts, caches, logs and backups)?
   Output: ranked file candidates with exact path, size and confidence based on metadata.
4. Which candidates are movable data, cleanup candidates, system-managed data, or ambiguous?
   Output: classification with risk, prerequisites, recommended mechanism and rollback note.
5. What is the smallest safe next action that could recover meaningful space?
   Output: ordered plan that requires confirmation before any mutation.

Source families: local PowerShell/Win32 metadata observations; Microsoft support/documentation for
Windows-managed storage and known-folder/app relocation behavior; user-visible project/archive names
only when needed to explain a candidate. The time boundary is the scan timestamp; external guidance
must be current on or before 2026-11-30.

Exclusions: no deletion, move, rename, compression, registry or policy change, service stop,
installation, cloud upload, file-content inspection, secret discovery, or opening of personal media.
Protected/system paths are reported only at aggregate metadata level. Access-denied paths are logged
as coverage limits, not bypassed.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Each recommendation records an adopt/defer decision, affected boundary, local acceptance check and
  rollback path.
- The report clearly separates measured local observations from general Windows guidance and
  recommendations.

## Research owner and start date

- Owner: user
- Started: 2026-11-30T09:17:09.794677+00:00
