# Local Asset Store: Bioicons

Official repository https://github.com/duerrsimon/bioicons pinned at 30f1dd71314bf99d22668318769e5f91834660ee. Repository tree lists 2,830 SVG files; 940 in the selected core categories and CC0/CC BY 3.0/CC BY 4.0 folders before format checks. These are candidate counts, not accepted assets. CC BY-SA, MIT, BSD and unknown licenses are excluded from first pack. No third-party assets are bundled or committed.

The user explicitly downloads one bounded fixed-version archive, cached locally in AssetHub/downloads, or imports the matching ZIP. The app reads ZIP members without extraction, checks sizes, exact expected path structure, and license files. Each accepted SVG passes existing static vector validation/rendering; author alias, exact pinned source link and license stored even on deduplication. License files and import report stored locally. Unsupported SVGs (including actual raster images embedded inside SVG) are rejected, not flattened. Category/keyword aliases are limited, not a complete bilingual ontology. A local archive is user supplied; pin-shaped path alone is not cryptographic provenance proof. Download source is fixed HTTPS codeload. No user files sent.

Individual figure attribution must still be reviewed and carried into publication. Current source dialog records source/author/license, not automatic figure attribution export. No promise of license clearance or unrestricted use. Public CI downloads only public upstream content, logs counts and sample rejection reasons, does not upload the icon pack. A full actual import must be verified before claiming usable icon counts.


## V3.3.1 universal local manifest packs

The optional universal pack format uses a ZIP containing `manifest.json` and declared SVG members. Schema 1:

```json
{
  "schema": 1,
  "pack": "example-science",
  "version": "v1",
  "assets": [
    {
      "path": "icons/cell.svg",
      "name": "Cell",
      "category": "Cell biology",
      "tags": ["cell", "细胞"],
      "author": "Example author",
      "source": "https://example.invalid/cell",
      "license": "CC-BY-4.0"
    }
  ]
}
```

The manifest and its per-item metadata are optional. The inclusive importer also scans unlisted SVG members. Missing authors, source links and licenses are recorded as unregistered; other declared licenses are preserved as review-required. Explicit --reviewed attestation applies only to complete supported CC0/CC BY records. HTTPS links are recorded, not fetched. The manifest itself is not proof of rights. ZIP size, expanded size, item count, member names, missing members, encryption, symlinks and metadata are checked before import. Files are never extracted. Each asset goes through the existing SVG validation/rendering, normalized-content deduplication, thumbnails and portable provenance. Unsupported individual SVGs are counted, not rasterized. A local report records archive hash, added/duplicate/rejected counts, categories and reasons. This is not an all-or-nothing transaction for valid individual assets.

GUI: AssetHub → 导入任意科研 SVG ZIP. Unknown or review-required records are marked in the browser and warned about on insertion or replacement; local draft use is distinct from publication permission. CLI:
```sh
python -m vectorstudio.asset_manifest_pack --library ./AssetHub --archive ./pack.zip --reviewed
```

Bioicons desktop download/import now uses all categories and includes nonstandard or missing license records as review-required; the CLI retains the original conservative default, with --all-candidates for full intake. Actual unique compatible count still requires a real corpus run. This provides the common target for future audited Servier, NIH, Reactome and other source-specific adapters, not actual ingestion of those collections yet. No new third-party art or upstream application code is bundled.
