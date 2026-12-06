# V3.5.32 local SVG precision revision

The new local editor operates on an existing static editable SVG (including
compatible Codex, DeepSeek, TT Image, and reconstructed figures), not on a
regenerated scene. Open AI drawing > SVG 局部精修, select a saved SVG, choose
1–12 visible object IDs, and set a local padding of 0–80 SVG coordinate units.
An existing source file is never overwritten by this dialog. Plain live text
may be replaced locally after entering the exact new label; no model needed.

For a style or small move proposal, enter an instruction, then choose ChatGPT
visual proposal. Explicit consent is required to send the whole bounded
figure preview and selected metadata to the existing authorized official
inference interface. No full SVG source or API keys are sent in the prompt.
No paid fallback and no automatic retry. Actual live account/model behavior
has not been tested.

The model returns only a bounded JSON operation list, not SVG or executable
code. The application allows native fill/stroke, stroke width, text size,
family/weight/style, small translations, and exact explicitly authorized
plain text replacements. No opacity, arbitrary geometry, relationship
addition/deletion, shared definition edits or full figure regeneration.

Every candidate is built on a separate document copy. The revision hash,
selection and allowed region must still match. Other SVG subtrees, ordering
and shared definitions must be identical, and no actual RGBA pixel may change
outside the authorized rectangle (one-pixel rounding allowance). Cross-scope
references are refused. Locked objects and fully invisible selections are
rejected. Preview original and candidate; explicit confirmation creates
one native undo checkpoint. Save to a new SVG only. A modified scientific
label does not automatically update a separately saved scene JSON.

Limits: selected-group style can change inherited appearance within that
group, and changes within the authorized rectangle may affect perceived
occlusion of neighboring objects. The pixel check does not prove biological
identity, correct arrow semantics, individual child editability, aesthetics
or publication readiness. The first release supports style, plain text and
small translation only, not arbitrary biological morphology redrawing.
Existing native path editing and isolated asset replacement remain separate
tools. No native application or real remote model acceptance is claimed.
The tests perform real local SVG rendering, pixel checks and undo, and
simulate the official remote proposal response.
