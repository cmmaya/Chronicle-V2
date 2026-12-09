"""BU231: summary templates made of sections."""

import hashlib
import json
from datetime import datetime

import pytest

from src.calendar_sync.due_dates import parse_due_date_entries
from src.storage.database import SCHEMA_VERSION, Database
from src.summarization.templates import (
    MAX_SECTIONS, Section, TemplateRegistry, builtin_sections, build_prompt, default_sections,
    export_template, import_template, load_sections, make_summary_template, parse_template_summary,
    template_outline, validate_template,
)

# sha256 of TemplateRegistry.FULL before BU231 (system prompt, user template).
FULL_SYSTEM_SHA = "276521c1f5701ad1a8fba04e7734292afd0867d5a90c1f3420c834f37859396b"
FULL_USER_SHA = "0d4bfa4057ba79e7c327fcf6c86fbebb97ed9a3f5dab6d447debf29c25628620"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


def test_default_template_prompt_is_unchanged():
    system, user = build_prompt(default_sections())
    assert (sha(system), sha(user)) == (FULL_SYSTEM_SHA, FULL_USER_SHA)
    assert (TemplateRegistry.FULL.system_prompt, TemplateRegistry.FULL.user_template) == (system, user)
    assert [section.title for section in builtin_sections()] == [
        "Overview", "Key Points", "Due Dates", "Decisions", "Open Questions"]


def test_prompt_for_user_sections():
    system, user = build_prompt([Section("Blockers", "List each {blocker}."), Section("Notes")],
                                guidance="Be brief.")
    assert "Due dates are the most important" not in system
    assert "1. Blockers\nList each {{blocker}}.\nUse only information in the transcript." in user
    assert "2. Notes\nUse only information in the transcript. If there is nothing for this section, " \
           "write: Nothing mentioned." in user
    assert user.index("2. Notes") < user.index("Be brief.")
    message = make_summary_template({"builtin": None, "sections": [Section("Blockers", "{x}").to_dict()],
                                     "instructions": "", "example_output": ""}).format_user_message("T")
    assert "{x}" in message and "Transcript:\nT" in message
    due_system, _ = build_prompt([Section("Deadlines", kind="due_dates")])
    assert "Due dates are the most important" in due_system


DEADLINES = """Here is the summary.

## 1. Notes
Talked about the exam.

**2. Deadlines:**
Title: Submit essay
Due date: next Friday (2026-10-09)
Calendar date: 2026-10-09
Description: Essay on gravity.
"""


def test_renamed_due_dates_section_keeps_its_kind():
    sections = [Section("Notes"), Section("Deadlines", "ignored", "due_dates")]
    assert sections[1].instruction == "ignored"  # in memory only; loading resets it
    parsed = parse_template_summary(DEADLINES, load_sections([s.to_dict() for s in sections]))
    assert [(title, kind) for title, _, kind in parsed] == [("Notes", "text"), ("Deadlines", "due_dates")]
    assert parse_due_date_entries(parsed[1][1])[0].title == "Submit essay"
    assert load_sections([sections[1].to_dict()])[0].instruction.startswith("Report every deadline")


def test_parser_is_tolerant():
    sections = default_sections()
    for heading in ("1. Overview", "## overview", "### Overview", "**Overview**", "OVERVIEW:"):
        assert parse_template_summary(f"Lead-in\n{heading}\nBody", sections) == [("Overview", "Body", "overview")]
    parsed = parse_template_summary("1. Overview\nA\n5. Open Questions or Unclear Points\nB", sections)
    assert parsed == [("Overview", "A", "overview"), ("Open Questions", "B", "open_questions")]
    assert parse_template_summary("No headings here", sections) == [("Summary", "No headings here", "text")]
    assert parse_template_summary("", sections) == []


def test_malformed_sections_fall_back():
    for value in ("not json", "{}", "[1, 2]", "[]", None, '[{"title": 3}]'):
        assert load_sections(value) == [Section("Summary")]


@pytest.mark.parametrize("change, message", [
    ({"name": ""}, "Enter a template name."),
    ({"name": "One two three four five"}, "Shorten the template name to 4 words or fewer."),
    ({"name": "x" * 33}, "Shorten the template name to 32 characters or fewer."),
    ({"sections": []}, "Add at least one section."),
    ({"sections": [f"S{n}" for n in range(MAX_SECTIONS + 1)]}, "Use 10 sections or fewer. Remove 1."),
    ({"sections": ["A", "B", "One two three four five"]},
     "Shorten the title of section 3 to 4 words or fewer."),
    ({"sections": ["y" * 33]}, "Shorten the title of section 1 to 32 characters or fewer."),
    ({"sections": [{"title": "A", "instruction": "word " * 51}]},
     "Shorten the instruction of section 1 to 50 words or fewer."),
    ({"sections": [{"title": "A", "instruction": "x" * 301}]},
     "Shorten the instruction of section 1 to 300 characters or fewer."),
    ({"sections": ["Notes", "notes"]}, 'Give section 2 a different title. "notes" is already used.'),
    ({"instructions": "word " * 101}, "Shorten the extra guidance to 100 words or fewer."),
    ({"sections": [{"title": "A", "kind": 5}]}, "Section 1 is not valid."),
])
def test_limits(change, message):
    data = {"name": "Standup", "sections": ["Notes"], **change}
    with pytest.raises(ValueError) as error:
        validate_template(data)
    assert str(error.value).startswith(message)


def test_builtin_instructions_are_exempt():
    fields = validate_template({"name": "Lecture", "sections": [s.to_dict() for s in builtin_sections()]})
    assert len(fields["sections"]) == 5
    assert fields["instructions"] == ""


def test_migration_from_v14_keeps_all_text(db, tmp_path):
    long_instructions = "Explain each concept. " * 60  # over every new limit
    with db.connection as conn:
        conn.execute("""INSERT INTO templates (name, icon, instructions, sections, example_output)
                        VALUES (?, ?, ?, ?, ?)""",
                     ("My very long lecture template", "📚", long_instructions,
                      json.dumps(["Key Points", "Review Questions"]), "Concept: Gravity"))
        conn.execute("UPDATE templates SET name = 'Full', sections = ? WHERE builtin = 'full'",
                     (json.dumps(["overview", "key_points"]),))
    db.connection.execute("PRAGMA user_version = 14")
    db.disconnect()
    migrated = Database(db.db_path)
    migrated.connect()
    try:
        assert migrated.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        custom = [t for t in migrated.list_templates() if not t["builtin"]][0]
        assert custom["name"] == "My very long lecture template"
        assert custom["instructions"] == long_instructions
        assert custom["example_output"] == "Concept: Gravity"
        assert custom["sections"] == [
            {"title": "Key Points", "instruction": "", "kind": "text", "sources": ["transcripts"]},
            {"title": "Review Questions", "instruction": "", "kind": "text", "sources": ["transcripts"]},
        ]
        full = migrated.resolve_summary_template(migrated.create_session("S", datetime(2026, 10, 1)))
        assert full["name"] == "Chronicle default"
        assert [s["kind"] for s in full["sections"]] == [s.kind for s in default_sections()]
        template = make_summary_template(custom)  # still runs although over the limits
        assert long_instructions.strip() in template.user_template
        assert "Review Questions" in template.user_template
        with pytest.raises(ValueError, match="Shorten"):
            migrated.save_template(custom, custom["id"])
        assert "Review Questions" in template_outline(custom)
    finally:
        migrated.disconnect()


def test_import_old_format_and_v2_and_round_trip(db, tmp_path):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"name": "Lecture", "icon": "📚", "instructions": "Be brief.",
                               "sections": ["Key Points"], "example_output": ""}))
    fields = import_template(old)
    assert fields["instructions"] == "Be brief."
    assert fields["sections"] == [{"title": "Key Points", "instruction": "", "kind": "text", "sources": ["transcripts"]}]

    template_id = db.save_template({"name": "Standup", "icon": "", "guidance": "Short.",
                                    "sections": [{"title": "Blockers", "instruction": "List blockers."},
                                                 {"title": "Deadlines", "kind": "due_dates"}]})
    path = tmp_path / "standup.json"
    export_template(path, db.get_template(template_id))
    data = json.loads(path.read_text())
    assert data["version"] == 2 and data["guidance"] == "Short."
    assert [s["kind"] for s in data["sections"]] == ["text", "due_dates"]
    imported = db.get_template(db.save_template(import_template(path)))
    original = db.get_template(template_id)
    assert {**imported, "id": None} == {**original, "id": None}

    data["sections"][0]["instruction"] = "x" * 301
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Shorten the instruction of section 1"):
        import_template(path)
    path.write_text(json.dumps({**data, "version": 3}))
    with pytest.raises(ValueError, match="newer Chronicle"):
        import_template(path)


def test_import_old_format_without_headings(tmp_path):
    path = tmp_path / "plain.json"
    path.write_text(json.dumps({"name": "Plain", "instructions": "Summarize it."}))
    assert import_template(path)["sections"] == [{"title": "Summary", "instruction": "", "kind": "text", "sources": ["transcripts"]}]


def test_rendering_uses_the_section_kind():
    from PySide6.QtWidgets import QApplication

    from src.app.window import build_summary_section

    app = QApplication.instance() or QApplication([])
    body = parse_template_summary(DEADLINES, [Section("Notes"), Section("Deadlines", kind="due_dates")])[1][1]
    _, cards = build_summary_section("Deadlines", body, kind="due_dates")
    assert len(cards) == 1
    assert build_summary_section("Due Dates", body, kind="text")[1] == []
    assert len(build_summary_section("Due Dates", body)[1]) == 1  # legacy summaries: by title
    app.processEvents()
