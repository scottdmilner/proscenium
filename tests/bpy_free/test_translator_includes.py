"""tools/translator_includes.py: the copy pipeline reaches each schema translator only through the registry.

The M8 plan's settled 7. The planner keeps the rules, and the check finds each way of breaking them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import translator_includes

if TYPE_CHECKING:
    from pathlib import Path


def test_the_planner_keeps_its_translators_apart() -> None:
    assert translator_includes.violations(translator_includes.PLANNER) == []


def test_the_check_finds_each_broken_rule(tmp_path: Path) -> None:
    files = {
        # Pipeline code including the registry's public header, its private one, and a translator's own header, the
        # last by a path only an include path would resolve: matched by its name, it is found all the same.
        "plan.cpp": (
            '#include "translators/translators.h"\n'
            '#include "translators/translator_contents.h"\n'
            '#include "mesh/mesh_translator.h"\n'
            "#include <placeholder/placeholder_translator.h>\n"
        ),
        # The registry including its translators, which it may.
        "translators/translators.h": '#include "translation.h"\n',
        "translators/translator_contents.h": '#include "mesh/mesh_translator.h"\n#include "translators.h"\n',
        # A translator including the seam's types, the registry's private header, and another translator's header.
        "translators/mesh/mesh_translator.h": (
            '#include "../translation.h"\n'
            '#include "../translator_contents.h"\n'
            '#include "../curves/curves_translator.h"\n'
        ),
        "translators/curves/curves_translator.h": '#include "../translation.h"\n',
        "translators/placeholder/placeholder_translator.h": "#include <vector>\n",
        "translators/translation.h": '#include "../diagnostics.h"\n',
        "diagnostics.h": "",
        # A file outside translators/ sharing a translator's file name, which would make matching by name ambiguous.
        "inspection/curves_translator.h": "",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    assert translator_includes.violations(tmp_path) == [
        "inspection/curves_translator.h: a file under translators/ has its name",
        "plan.cpp: includes mesh/mesh_translator.h: pipeline code includes only the registry's public headers",
        "plan.cpp: includes placeholder/placeholder_translator.h: pipeline code includes only the registry's public "
        "headers",
        "plan.cpp: includes translators/translator_contents.h: pipeline code includes only the registry's public "
        "headers",
        "translators/mesh/mesh_translator.h: includes ../curves/curves_translator.h: a translator includes no other "
        "translator's files",
        "translators/mesh/mesh_translator.h: includes ../translator_contents.h: a translator includes only the "
        "registry's public headers",
    ]


def test_two_translators_files_of_one_name_are_reported(tmp_path: Path) -> None:
    # Includes are matched by file name, so two files under translators/ with one name would make that ambiguous.
    for name in ("translators/mesh/content.h", "translators/curves/content.h"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")
    assert translator_includes.violations(tmp_path) == [
        "translators/mesh/content.h: another file under translators/ has its name"
    ]
