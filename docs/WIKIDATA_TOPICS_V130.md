# Kristalizer 1.3.0 — source-first Wikidata topics

This is an additive candidate-production workflow, distinct from historical K50/K22 migrations. It does not replace, repair, activate or publish any original Kristal. Arketype defines structural design; `source_strategy` is independently selected. The initial plan keeps the historical Manager archetype candidates from Spek, with their unverified status. Seeds originate from the existing UNESCO P3916 candidates and narrower relations in the EncyK snapshot, not from newly guessed mappings. Route choices, filters and budgets are proposed production parameters.

## Native dependencies

1.3.1 accepts the exact EncyK checkout or its parent (up to two wrapper directories), with package under root or src. Multiple matches are refused. Optional `--encyk-recovery` selects a separate, explicit native snapshot only if no installed pair is found. For full compressed dumps the existing `wikidata_reader_worker.py` is used, not a new reader, and its report and code digests are recorded. The recovery snapshot is external to the repository and is not installed in it.


- EncyKlopedia `encyk_v32.sources.WikidataGraph.page` for bounded discovery from `entity_edge`; it provides routes, not statement evidence.
- EncyKlopedia `ecosystem/Kristal_UNESCO_Factory/wikidata_full.py` for original records, via existing Skope indexed access or an explicit JSONL(.gz)/Skope export. The full dump requires an existing QID locator, compression index, and compatible backend. No new ingestion or full sequential dump scan is performed.
- Arketype `catalogue.json` and its referenced definition; the actual definition determines the optional Kit profile.
- Independently installed Authoring Kit 4.0.0-draft.4 and Framework 11.0.0-draft.4 for private build. The existing pin guard is used; nothing is bundled.

## Run a private campaign on Windows

```powershell
$K = 'C:\mycode\Kristal\Kristalizer'
$E = 'C:\mycode\EncyKlopedia'
$A = 'C:\mycode\Kristal\Arketype\arketype'
$Kit = 'C:\mycode\Kristal\Kristal-Authoring-Kit'
$FW = 'C:\mycode\Kristal\Kristal-Framework'
$Index = 'D:\EncyKlopedia\30_working\wikidata\wikidata.compact.sqlite'
$Dump = 'D:\EncyKlopedia\10_sources\wikidata\dumps\current\wikidata-20260922-all.json.bz2'
$Out = Join-Path $HOME ('Documents\kOA-Production-Massive\WikidataTopics_'+(Get-Date -Format yyyyMMdd_HHmmss))
py -3 -B "$K\kristalizer.py" wikidata-topics --plan "$K\examples\wikidata-topics-sciences.json" --output $Out --encyk $E --arketype $A --index $Index --entities $Dump --kit $Kit --framework $FW --build-private
```

Remove `--build-private` for evidence and graph projection only. `--entities` can instead point to an existing Skope export directory or a bounded extracted JSONL/JSONL.GZ containing the selected QIDs. `--index` is needed when the plan uses discovery routes. The GUI keeps its existing migration features; this new campaign is currently CLI-only.

## Campaign plan and results

The plan is an ordered list of topics with explicit QID seeds, Arketype ID, source strategy, optional P/property filters, directed exploration routes, depth and bounded budgets. Each topic is independent; source QIDs are deduplicated across topics before extraction. The supplied eight-topic plan has at most 600 selected QIDs per topic (not a completeness target). P279, P361 and P921 are discovery routes, not universal guarantees of relevance. Modify the plan to control scope. Values reached by assertions/qualifiers may extend beyond the selected root set. The report lists missing QIDs and traversal limits. Output must be a new directory outside existing workspaces and dependencies; rerun into a new directory if interrupted. A campaign is not a durable resumable scheduler yet.

`CAMPAIGN_REPORT.json`, `selection.json`, `source-record-index.json` and `raw-entities.jsonl` bind the selected QIDs, original content, record SHA-256 and offsets. Each topic contains `graph.json`, `registry.json`, `crosswalk.json`, `catalog.json`, raw entity records, `source-catalog.json`, `statement-proofs.json`, `deferred-statements.json`, `lexical-observations.json`, `arketype.json`, a direct Q/P demand inventory for diK and `report.json`. The extract SHA identifies the local extracted content, not an authenticated signature of the full dump. Original statement rank, qualifiers and all reference groups are preserved in raw records; KS records attest the Wikidata observation, not independent proof of its truth. The optional private Kit build copies topic evidence into `PRIVATE_BUILD/sources/wikidata` and invokes only init/register/enable profile/check/build; no publish or activation command. This new workspace is only a technical candidate.

## Identity and conversion boundary

Q/P-derived KQ/KP numbers are used in an isolated `kristal:wikidata-candidate:<slug>` namespace. The original Q/P is retained as a source key in namespace `wikidata` for direct diK lookups. No historical proprietary ID is reused or equated. The v11 crosswalk stays candidate-only, because the installed Framework requires an explicit reviewed exactMatch for trusted dictionary layers. Consequently the canonical-format candidate catalog has empty layers; the observed labels, aliases and descriptions are separately retained. The next integration is an approved source-native admission policy plus native diK catalog handoff, not millions of manually guessed mappings. `wikidata-requests.json` is a neutral demand inventory (not R6 CLI input); R1–R7 are untouched.

The v11 graph projects item-valued, string, external identifier, URL, and monolingual-text statements with representable qualifiers. Both normal and preferred statements remain distinct; rank is retained in proof/raw data, not lost as if it were a v11 field. Deprecated statements, unknown/no-value snaks, structured quantities, times, coordinates and other unsupported values remain explicitly deferred. An unsupported qualifier defers the entire statement; it is never dropped to obtain a misleading unqualified sentence. Property filters leave nonselected facts in source records. A later adapter may use the Framework's structured native profiles. No truth qualification, grammatical certification, admission or public release is implied by a successful technical build.
