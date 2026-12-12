from typing import Final

from tests.models.metadata import MetadataMergeCase

METADATA_MERGE_CASES: Final[tuple[MetadataMergeCase, ...]] = (
    MetadataMergeCase(
        name="top-level-value-replaced-siblings-kept",
        stored={"plan": "free", "team": "core"},
        update={"plan": "pro"},
        expected={"plan": "pro", "team": "core"},
    ),
    MetadataMergeCase(
        name="nested-object-merged",
        stored={"prefs": {"theme": "dark", "lang": "en"}, "team": "core"},
        update={"prefs": {"theme": "light"}},
        expected={"prefs": {"theme": "light", "lang": "en"}, "team": "core"},
    ),
    MetadataMergeCase(
        name="null-deletes-top-level-key",
        stored={"plan": "pro", "team": "core"},
        update={"plan": None},
        expected={"team": "core"},
    ),
    MetadataMergeCase(
        name="null-deletes-nested-key",
        stored={"prefs": {"theme": "dark", "lang": "en"}, "team": "core"},
        update={"prefs": {"theme": None}},
        expected={"prefs": {"lang": "en"}, "team": "core"},
    ),
    MetadataMergeCase(
        name="null-dropped-from-new-nested-object",
        stored={"team": "core"},
        update={"prefs": {"theme": "dark", "lang": None}},
        expected={"prefs": {"theme": "dark"}, "team": "core"},
    ),
)
