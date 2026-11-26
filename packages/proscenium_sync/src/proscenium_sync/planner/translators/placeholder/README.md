# The fallback translator's planner half

A gprim whose schema no other translator translates ([M8 plan](../../../../../../../docs/plans/M08-geometry.md), settled 7): a box of its usable bounds (MODEL-04), or with none, an empty marker, whose object holds no data (MODEL-05), with an `untranslated-type` diagnostic naming which. Its builder is [`synchronization/translators/placeholder.py`](../../../synchronization/translators/README.md).

| File | Holds |
|---|---|
| `placeholder_translator.h`, `placeholder_translator.cpp` | `PlaceholderTranslator`: the placeholder table, each placeholder's own bounds, and each copy's placeholder or marker, with its diagnostic; a placeholder's local bounds. |
