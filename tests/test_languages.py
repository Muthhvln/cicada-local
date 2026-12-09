import pytest

from cicada.languages import (
    LANGUAGE_NAMES,
    display_names,
    format_table,
    resolve_code,
    resolve_name,
)


def test_codes_and_names_both_resolve():
    assert resolve_code("hi") == "hi"
    assert resolve_code("Hindi") == "hi"
    assert resolve_code("hindi") == "hi"
    assert resolve_code("Telugu") == "te"
    assert resolve_code("  fr  ") == "fr"


def test_empty_means_autodetect():
    assert resolve_code("") is None
    assert resolve_code(None) is None
    assert resolve_name("") is None


def test_translation_target_becomes_display_name():
    assert resolve_name("hi") == "Hindi"
    assert resolve_name("telugu") == "Telugu"
    # Unknown targets are passed through so custom prompts still work.
    assert resolve_name("Brazilian Portuguese") == "Brazilian Portuguese"


def test_unknown_language_is_a_clear_error():
    with pytest.raises(ValueError, match="unknown language"):
        resolve_code("klingon")


def test_dropdown_names_include_requested_languages():
    names = display_names()
    for language in (
        "Tamil",
        "English",
        "Hindi",
        "Telugu",
        "French",
        "Japanese",
        "Chinese",
        "Arabic",
        "Marathi",
        "Latin",
    ):
        assert language in names
        assert resolve_code(language)


def test_table_lists_every_language():
    table = format_table()
    for code, name in LANGUAGE_NAMES.items():
        assert code in table
        assert name in table
