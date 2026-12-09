from cicada.ui.subtitles import SubtitleModel, format_caption


def test_push_normalises_and_ignores_empty():
    model = SubtitleModel()
    assert model.push("   ") is None
    caption = model.push("  hello \n  world  ")
    assert caption is not None
    assert caption.text == "hello world"


def test_max_lines_keeps_only_the_newest():
    model = SubtitleModel(max_lines=2, line_ttl_s=100)
    for text in ("one", "two", "three"):
        model.push(text, now=0)
    assert model.lines(now=0) == ["two", "three"]


def test_captions_expire_after_ttl():
    model = SubtitleModel(line_ttl_s=5)
    model.push("old", now=0)
    model.push("new", now=4)
    assert model.lines(now=4.5) == ["old", "new"]
    assert model.lines(now=6) == ["new"]
    assert model.lines(now=100) == []


def test_format_caption_prefixes_speaker():
    model = SubtitleModel()
    caption = model.push("hello", speaker="Speaker 2", now=0)
    assert format_caption(caption) == "Speaker 2: hello"


def test_push_translated_keeps_source_and_translation():
    model = SubtitleModel(max_lines=5, line_ttl_s=100)
    caption = model.push_translated("we shipped the budget", "हमने बजट भेज दिया", now=0)
    assert caption is not None
    assert caption.text == "हमने बजट भेज दिया"
    assert caption.source == "we shipped the budget"
    assert model.lines(now=0) == ["हमने बजट भेज दिया"]


def test_push_without_translation_shows_source_once():
    model = SubtitleModel(max_lines=5, line_ttl_s=100)
    caption = model.push_translated("hello", "hello", now=0)
    assert caption is not None
    assert caption.source == "hello"
    assert model.lines(now=0) == ["hello"]


def test_clear_empties_buffer():
    model = SubtitleModel()
    model.push("hello", now=0)
    model.clear()
    assert model.visible(now=0) == []
