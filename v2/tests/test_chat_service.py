from grok_v2.chat_service import MAX_MEMORY_CONTEXT_CHARS, format_memory_context


def test_memory_context_stays_within_character_budget():
    memories = ["catatan-" + str(index) + ("x" * 2000) for index in range(20)]

    context = format_memory_context(memories)

    assert len(context) <= MAX_MEMORY_CONTEXT_CHARS
    assert context.startswith("Catatan memori pengguna")
    assert memories[0][:20] in context


def test_memory_context_skips_non_text_records_and_empty_input():
    assert format_memory_context(None) == ""
    assert format_memory_context([]) == ""
    assert "catatan valid" in format_memory_context([None, "", "catatan valid"])
