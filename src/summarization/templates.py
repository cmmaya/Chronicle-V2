"""Summary templates for structuring meeting summaries."""
from enum import Enum
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field


class TemplateType(Enum):
    """Types of summary templates."""
    KEY_POINTS = "key_points"
    ACTION_ITEMS = "action_items"
    DECISIONS = "decisions"
    FULL = "full"
    GENERAL_TRANSCRIPT = "general_transcript"
    CUSTOM = "custom"


@dataclass
class SummaryTemplate:
    """Template for generating structured summaries.
    
    Attributes:
        template_type: Type of template
        system_prompt: System prompt for the AI model
        user_template: Template for formatting user messages
        fields: List of field names to extract
    """
    template_type: TemplateType
    system_prompt: str
    user_template: str
    fields: List[str] = field(default_factory=list)
    # Session sources besides the transcript that some section asks for (BU238).
    sources: tuple = ()
    
    def format_user_message(self, transcript: str, context: Optional[Dict[str, Any]] = None) -> str:
        """Format user message with transcript and context.
        
        Args:
            transcript: Raw transcript text
            context: Optional context dictionary
            
        Returns:
            Formatted user message
        """
        context_str = ""
        if context:
            context_items = [f"{k}: {v}" for k, v in context.items()]
            context_str = "\n".join(context_items)
            context_str = f"\n\nMeeting Context:\n{context_str}"
        
        return self.user_template.format(transcript=transcript, context=context_str)


# --- Sections (BU231) ---------------------------------------------------------
# A template is an ordered list of sections. Chronicle's own sections below carry
# the fixed instructions of the default summary (the numbered blocks 1-5 it has
# always used) and can be reused in any template; their instructions are not
# editable, only their titles. Section 3 reports due dates only - undated tasks
# are intentionally dropped.

TEXT_SECTION = "text"

# Limits, in one place: validation, the editor and import all read these.
TEMPLATE_NAME_MAX_WORDS = 4
TEMPLATE_NAME_MAX_CHARS = 32
SECTION_TITLE_MAX_WORDS = 4
SECTION_TITLE_MAX_CHARS = 32
INSTRUCTION_MAX_WORDS = 50
INSTRUCTION_MAX_CHARS = 300
GUIDANCE_MAX_WORDS = 100
GUIDANCE_MAX_CHARS = 600
MAX_SECTIONS = 10

TEXT_SECTION_RULE = ("Use only information in the transcript. If there is nothing for this section, "
                     "write: Nothing mentioned.")

# What a section may draw on (BU238), in prompt order: (id, label in the editor,
# how the prompt names it).
SOURCES = (
    ("transcripts", "Transcripts", "the transcript"),
    ("documents", "Documents", "the session documents"),
    ("notes", "Notes", "the session notes"),
    ("screenshots", "Screenshots", "the screenshots"),
)
SOURCE_IDS = tuple(source for source, _label, _name in SOURCES)
DEFAULT_SOURCES = ("transcripts",)


def normalize_sources(value) -> tuple:
    """Known source ids from stored or imported data, in canonical order.
    Missing -> Transcripts only (templates from before BU238)."""
    if value is None:
        return DEFAULT_SOURCES
    if not isinstance(value, (list, tuple)):
        raise ValueError
    return tuple(source for source in SOURCE_IDS if source in value)


def _sources_phrase(sources) -> str:
    names = [name for source, _label, name in SOURCES if source in sources]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


@dataclass(frozen=True)
class Section:
    """One part of a summary: a title, a short instruction and its kind
    (``"text"`` for the user's own sections, else a built-in kind)."""
    title: str
    instruction: str = ""
    kind: str = TEXT_SECTION
    sources: tuple = DEFAULT_SOURCES

    @property
    def builtin(self) -> bool:
        return self.kind != TEXT_SECTION

    def to_dict(self) -> Dict[str, str]:
        return {"title": self.title, "instruction": self.instruction, "kind": self.kind,
                "sources": list(self.sources)}


# kind -> (title, heading in the prompt, fixed instruction)
_BUILTIN_SECTIONS = {
    "overview": (
        "Overview", "Overview",
        "Write one concise paragraph summarizing the main topic and the relevant context explicitly "
        "mentioned. Maximum 100 words. If the transcript contains any due dates, end the paragraph "
        "with one sentence stating how many there are and which one is nearest.",
    ),
    "key_points": (
        "Key Points", "Key Points",
        "Provide 3-7 focused key points. Each must represent a distinct topic, explanation, argument, "
        "decision, statement, event, or relevant detail from the transcript. Group related ideas and "
        "avoid repetition. Do not invent importance or implications that are not stated.\n\n"

        "Format:\n"
        "1. <key point>\n"
        "2. <key point>",
    ),
    "due_dates": (
        "Due Dates", "Due Dates",
        "Report every deadline or due date mentioned in the transcript: anything that must be done, "
        "delivered, submitted, paid, answered, or attended by a specific date or time. Include an "
        "entry only when a date or time reference is explicitly tied to something. Do not list tasks, "
        "follow-ups, or intentions that have no date attached. Never invent, estimate, or assume a "
        "date.\n\n"

        "Rules:\n"
        "- Write the date as it was spoken (\"next Friday\", \"end of the month\", \"the 15th\"). If "
        "the recording date appears in the Meeting Context, add the resolved calendar date in "
        "parentheses, e.g. \"next Friday (2026-09-18)\". If there is no recording date, do not "
        "resolve relative dates.\n"
        "- Include any stated time, time zone, or condition (\"before 5 pm\", \"before class "
        "starts\").\n"
        "- If a date was changed or postponed, report the final date and note the earlier one "
        "(\"moved from March 3\").\n"
        "- If speakers give conflicting dates, or the date is garbled or ambiguous, still report the "
        "entry and write: Unclear in transcript: <what was said>.\n"
        "- Calendar date is for the app, not the reader. Resolve it only from the Recording date in "
        "the Meeting Context. Write one of: \"YYYY-MM-DD\" (all-day), \"YYYY-MM-DD HH:MM\" (a "
        "stated time), \"YYYY-MM-DD HH:MM-HH:MM\" (a stated start and end time), or \"none\". Use a "
        "24-hour clock in the local time of the recording, with no time zone. Write a time only when "
        "one was stated; never write one for \"end of day\" or \"morning\". Write \"none\" when "
        "there is no recording date, or when the date is recurring, conditional, has two or more "
        "candidates, or is unclear.\n"
        "- List each distinct deadline once, even if it is repeated.\n"
        "- Order entries chronologically when the order is clear; otherwise keep the order in which "
        "they were mentioned.\n\n"

        "Use this exact format for each entry:\n"
        "Title: <what is due, 3-8 words>\n"
        "Due date: <date/time as stated, plus resolved date if available>\n"
        "Calendar date: <YYYY-MM-DD, YYYY-MM-DD HH:MM, YYYY-MM-DD HH:MM-HH:MM, or none>\n"
        "Description: <what must be done or delivered, and by whom if stated; under 40 words>\n\n"

        "If no due dates are mentioned, write exactly:\n"
        "No due dates were mentioned in the transcript.",
    ),
    "decisions": (
        "Decisions", "Decisions",
        "List only explicit decisions, agreements, conclusions, or resolutions clearly stated in the "
        "transcript. Do not infer decisions from discussion, preferences, or unresolved ideas.\n\n"

        "Format:\n"
        "1. <decision>\n\n"

        "If none are found, write exactly:\n"
        "No explicit decisions were found in the transcript.",
    ),
    "open_questions": (
        "Open Questions", "Open Questions or Unclear Points",
        "List only explicit questions, unresolved issues, pending topics, or unclear parts present in "
        "the transcript. Do not add questions the speakers did not raise.\n\n"

        "Format:\n"
        "1. <open question or unclear point>\n\n"

        "If none are found, write exactly:\n"
        "No explicit open questions or unclear points were found in the transcript.",
    ),
}
BUILTIN_SECTION_KINDS = tuple(_BUILTIN_SECTIONS)

_SYSTEM_INTRO = (
    "You are a transcript analysis assistant. You summarize transcripts from audio recordings, "
    "which may come from meetings, classes, lectures, interviews, calls, tutorials, personal notes, "
    "or mixed microphone and system audio. "
    "Use only information explicitly present in the transcript. Do not add external context, "
    "assumptions, interpretations, recommendations, or invented details. "
    "Do not infer names, dates, responsibilities, decisions, intentions, causes, or next steps "
    "unless they are clearly stated in the transcript. "
    "If information is missing, unclear, or ambiguous, use 'Not specified' or "
    "'Unclear in transcript'."
)
_SYSTEM_DUE_DATES = (
    "Due dates are the most important information in any transcript. Read the entire transcript "
    "for them, including passing remarks, corrections, and asides near the end of the recording. "
    "Missing a stated deadline is a worse error than reporting one whose wording is unclear: if a "
    "deadline was mentioned but is hard to make out, report it and mark it as unclear rather than "
    "leaving it out."
)
_SYSTEM_OUTRO = (
    "Summarize faithfully and concisely. Do not add sections, commentary, advice, or conclusions "
    "beyond the requested format."
)
_USER_INTRO = (
    "Analyze the following transcript.\n\n"
    "Transcript:\n{transcript}{context}\n\n"
    "Return the result using exactly the structure below. Do not add extra sections.\n\n"
)


def builtin_sections() -> List[Section]:
    """Chronicle's own sections, in the default summary's order."""
    return [Section(title, instruction, kind)
            for kind, (title, _heading, instruction) in _BUILTIN_SECTIONS.items()]


def default_sections() -> List[Section]:
    """The "Chronicle default" template: every built-in section."""
    return builtin_sections()


def _section_heading(section: Section) -> str:
    if section.builtin:
        title, heading, _instruction = _BUILTIN_SECTIONS[section.kind]
        if section.title == title:
            return heading
    return section.title


def _escape(text: str) -> str:
    """Keep braces in user text literal for ``str.format``."""
    return text.replace("{", "{{").replace("}", "}}")


def build_prompt(sections, guidance: str = "", example_output: str = ""):
    """``(system_prompt, user_template)`` for an ordered list of sections.

    For ``default_sections()`` this is exactly the summary prompt Chronicle
    has always used. ``user_template`` keeps ``{transcript}`` and
    ``{context}`` placeholders for ``SummaryTemplate.format_user_message``.
    """
    sections = list(sections)
    system = [_SYSTEM_INTRO]
    if any(section.kind == "due_dates" for section in sections):
        system.append(_SYSTEM_DUE_DATES)
    system.append(_SYSTEM_OUTRO)

    blocks = []
    for number, section in enumerate(sections, 1):
        # Transcripts-only sections keep the wording Chronicle always used.
        sources = tuple(section.sources) or DEFAULT_SOURCES
        if section.builtin:
            body = _BUILTIN_SECTIONS[section.kind][2]
            if sources != DEFAULT_SOURCES:
                body += f"\nFor this section, use only {_sources_phrase(sources)}."
        else:
            rule = TEXT_SECTION_RULE if sources == DEFAULT_SOURCES else (
                f"Use only {_sources_phrase(sources)}. If there is nothing for this section, "
                "write: Nothing mentioned.")
            body = "\n".join(part for part in (section.instruction.strip(), rule) if part)
        blocks.append(f"{number}. {_escape(_section_heading(section))}\n{_escape(body)}")
    user = _USER_INTRO + "\n\n".join(blocks)
    if guidance and guidance.strip():
        user += "\n\nExtra guidance for the whole summary:\n" + _escape(guidance.strip())
    if example_output and example_output.strip():
        user += ("\n\nFollow this example's format. Use facts from the session transcript.\n"
                 + _escape(example_output.strip()))
    return "\n\n".join(system), user


def build_template(sections, guidance: str = "", example_output: str = "",
                   template_type: "TemplateType" = None) -> "SummaryTemplate":
    sections = list(sections)
    system_prompt, user_template = build_prompt(sections, guidance, example_output)
    wanted = {source for section in sections for source in section.sources}
    return SummaryTemplate(
        template_type or TemplateType.CUSTOM, system_prompt, user_template,
        [section.kind if section.builtin else section.title for section in sections],
        tuple(source for source in SOURCE_IDS[1:] if source in wanted),
    )


_TRANSCRIPT_SYSTEM_PROMPT, _TRANSCRIPT_USER_TEMPLATE = build_prompt(default_sections())
_TRANSCRIPT_FIELDS = list(BUILTIN_SECTION_KINDS)


class TemplateRegistry:
    """Registry of available summary templates."""
    
    # Key Points Template - extracts main topics and highlights
    KEY_POINTS = SummaryTemplate(
        template_type=TemplateType.KEY_POINTS,
        system_prompt="You are a meeting assistant that extracts key points from transcripts. "
                      "Focus on main topics, important decisions, and notable statements. "
                      "Be concise and actionable.",
        user_template="Extract the key points from this meeting transcript.\n\n"
                      "Transcript:\n{transcript}{context}\n\n"
                      "Provide 3-7 key points as a numbered list. Each point should be brief "
                      "but capture the essential information.",
        fields=["key_points"]
    )
    
    # Action Items Template - extracts tasks and follow-ups
    ACTION_ITEMS = SummaryTemplate(
        template_type=TemplateType.ACTION_ITEMS,
        system_prompt="You are a meeting assistant that identifies action items from transcripts. "
                      "Look for tasks, assignments, deadlines, and follow-up items. "
                      "Be specific about who is responsible and when tasks are due.",
        user_template="Identify all action items from this meeting transcript.\n\n"
                      "Transcript:\n{transcript}{context}\n\n"
                      "For each action item, specify:\n"
                      "- What needs to be done\n"
                      "- Who is responsible (if mentioned)\n"
                      "- Deadline (if mentioned)\n\n"
                      "Format as a numbered list. If no action items are found, state that clearly.",
        fields=["action_items", "assignees", "deadlines"]
    )
    
    # Decisions Template - extracts decisions made
    DECISIONS = SummaryTemplate(
        template_type=TemplateType.DECISIONS,
        system_prompt="You are a meeting assistant that identifies decisions made in meetings. "
                      "Look for conclusions, agreements, and formal decisions. "
                      "Be clear and specific about what was decided.",
        user_template="Identify all decisions made in this meeting transcript.\n\n"
                      "Transcript:\n{transcript}{context}\n\n"
                      "For each decision, provide:\n"
                      "- The decision made\n"
                      "- Who was involved in the decision\n"
                      "- Any relevant context\n\n"
                      "Format as a numbered list. If no explicit decisions are found, "
                      "note that only implicit conclusions were reached.",
        fields=["decisions", "stakeholders"]
    )
    
    # Full Template - the one generate_and_store(summary_type="full") uses, so
    # this is what every summary in the app runs on.
    FULL = SummaryTemplate(
        template_type=TemplateType.FULL,
        system_prompt=_TRANSCRIPT_SYSTEM_PROMPT,
        user_template=_TRANSCRIPT_USER_TEMPLATE,
        fields=_TRANSCRIPT_FIELDS,
    )

    # General Transcript Template - single API call for all summary types
    GENERAL_TRANSCRIPT_SUMMARY = SummaryTemplate(
        template_type=TemplateType.GENERAL_TRANSCRIPT,
        system_prompt=_TRANSCRIPT_SYSTEM_PROMPT,
        user_template=_TRANSCRIPT_USER_TEMPLATE,
        fields=_TRANSCRIPT_FIELDS,
    )
    
    @classmethod
    def get_template(cls, template_type: TemplateType) -> SummaryTemplate:
        """Get template by type.
        
        Args:
            template_type: Type of template to retrieve
            
        Returns:
            SummaryTemplate instance
            
        Raises:
            ValueError: If template type is not recognized
        """
        templates = {
            TemplateType.KEY_POINTS: cls.KEY_POINTS,
            TemplateType.ACTION_ITEMS: cls.ACTION_ITEMS,
            TemplateType.DECISIONS: cls.DECISIONS,
            TemplateType.FULL: cls.FULL,
            TemplateType.GENERAL_TRANSCRIPT: cls.GENERAL_TRANSCRIPT_SUMMARY,
        }
        
        if template_type not in templates:
            raise ValueError(f"Unknown template type: {template_type}")
        
        return templates[template_type]
    
    @classmethod
    def get_all_templates(cls) -> Dict[TemplateType, SummaryTemplate]:
        """Get all available templates.
        
        Returns:
            Dictionary of all templates by type
        """
        return {
            TemplateType.KEY_POINTS: cls.KEY_POINTS,
            TemplateType.ACTION_ITEMS: cls.ACTION_ITEMS,
            TemplateType.DECISIONS: cls.DECISIONS,
            TemplateType.FULL: cls.FULL,
            TemplateType.GENERAL_TRANSCRIPT: cls.GENERAL_TRANSCRIPT_SUMMARY,
        }
    
    @classmethod
    def list_template_types(cls) -> List[TemplateType]:
        """List all available template types.
        
        Returns:
            List of template types
        """
        return list(cls.get_all_templates())


BUILTIN_TEMPLATE_NAMES = (
    ("Chronicle default", TemplateType.FULL),
    ("Key Points", TemplateType.KEY_POINTS),
    ("Action Items", TemplateType.ACTION_ITEMS),
    ("Decisions", TemplateType.DECISIONS),
)


def builtin_template_sections(kind: str) -> List[Section]:
    """Sections shown for a built-in template (the other built-ins keep their
    own prompts; their sections are only a description)."""
    if kind == TemplateType.FULL.value:
        return default_sections()
    if kind in _BUILTIN_SECTIONS:
        return [section for section in builtin_sections() if section.kind == kind]
    return [Section(kind.replace("_", " ").title())]


def builtin_template_rows():
    for name, kind in BUILTIN_TEMPLATE_NAMES:
        template = TemplateRegistry.get_template(kind)
        instructions = template.system_prompt + "\n\n" + template.format_user_message("[session transcript]")
        yield name, kind.value, instructions, sections_to_data(builtin_template_sections(kind.value))


def sections_to_data(sections) -> List[Dict[str, str]]:
    return [section.to_dict() for section in sections]


def _section_from_data(item) -> Section:
    """One section from stored or imported data. Old templates stored plain
    heading strings; those become text sections with no instruction."""
    if isinstance(item, str):
        return Section(item.strip())
    if not isinstance(item, dict):
        raise ValueError
    title, instruction = item.get("title", ""), item.get("instruction", "")
    kind = item.get("kind") or TEXT_SECTION
    if not isinstance(title, str) or not isinstance(instruction, str) or not isinstance(kind, str):
        raise ValueError
    sources = normalize_sources(item.get("sources"))
    if kind in _BUILTIN_SECTIONS:
        # Chronicle's rules always come from the library, never from the file.
        return Section(title.strip() or _BUILTIN_SECTIONS[kind][0], _BUILTIN_SECTIONS[kind][2], kind, sources)
    return Section(title.strip(), instruction.strip(), TEXT_SECTION, sources)


def load_sections(value) -> List[Section]:
    """Sections from a stored ``sections`` value (JSON text or a list).

    Never raises: a malformed value becomes one "Summary" text section so the
    template still produces a summary.
    """
    import json

    try:
        data = json.loads(value) if isinstance(value, str) else value
        sections = [_section_from_data(item) for item in data]
        sections = [section for section in sections if section.title]
    except (TypeError, ValueError):
        sections = []
    return sections or [Section("Summary")]


def migrate_template_sections(value) -> List[Dict[str, str]]:
    """BU231 migration of a stored ``sections`` value: every old heading
    becomes a text section; nothing is shortened or dropped."""
    return sections_to_data(load_sections(value))


def _word_count(text: str) -> int:
    return len(text.split())


def _limit_error(subject: str, text: str, max_words: int, max_chars: int) -> Optional[str]:
    if _word_count(text) > max_words:
        return f"Shorten {subject} to {max_words} words or fewer."
    if len(text) > max_chars:
        return f"Shorten {subject} to {max_chars} characters or fewer."
    return None


def template_problems(data) -> List[str]:
    """Every limit a template breaks, as plain sentences (empty when valid).

    ``data`` holds ``name`` and ``sections`` (``Section`` objects or
    stored/imported dicts) and optionally ``guidance`` / ``instructions``.
    """
    problems = []
    name = (data.get("name") or "").strip()
    if not name:
        problems.append("Enter a template name.")
    else:
        problem = _limit_error("the template name", name, TEMPLATE_NAME_MAX_WORDS, TEMPLATE_NAME_MAX_CHARS)
        if problem:
            problems.append(problem)
    sections = [section if isinstance(section, Section) else _section_from_data(section)
                for section in data.get("sections") or []]
    if not sections:
        problems.append("Add at least one section.")
    elif len(sections) > MAX_SECTIONS:
        problems.append(f"Use {MAX_SECTIONS} sections or fewer. Remove {len(sections) - MAX_SECTIONS}.")
    seen = set()
    for number, section in enumerate(sections, 1):
        title = section.title.strip()
        if not title:
            problems.append(f"Enter a title for section {number}.")
            continue
        problem = _limit_error(f"the title of section {number}", title,
                               SECTION_TITLE_MAX_WORDS, SECTION_TITLE_MAX_CHARS)
        if problem:
            problems.append(problem)
        if not section.sources:
            problems.append(f"Tick at least one source for section {number}.")
        if title.casefold() in seen:
            problems.append(f"Give section {number} a different title. \"{title}\" is already used.")
        seen.add(title.casefold())
        if not section.builtin:
            problem = _limit_error(f"the instruction of section {number}", section.instruction.strip(),
                                   INSTRUCTION_MAX_WORDS, INSTRUCTION_MAX_CHARS)
            if problem:
                problems.append(problem)
    guidance = _guidance(data)
    problem = _limit_error("the extra guidance", guidance, GUIDANCE_MAX_WORDS, GUIDANCE_MAX_CHARS)
    if problem:
        problems.append(problem)
    return problems


def _guidance(data) -> str:
    value = data.get("guidance", data.get("instructions", "")) or ""
    return value.strip() if isinstance(value, str) else value


def validate_template(data):
    """Check a template against the limits and return its storable fields:
    ``name``, ``icon``, ``instructions`` (the extra guidance), ``sections``
    (list of dicts) and ``example_output``. Raises ``ValueError`` with the
    first problem as a plain sentence."""
    if not isinstance(data, dict):
        raise ValueError("Choose a JSON file containing a template.")
    for key in ("name", "icon", "example_output"):
        if not isinstance(data.get(key, ""), str):
            raise ValueError(f"Enter text for {key.replace('_', ' ')}.")
    if not isinstance(_guidance(data), str):
        raise ValueError("Enter text for the extra guidance.")
    raw_sections = data.get("sections", [])
    if not isinstance(raw_sections, list):
        raise ValueError("Enter the template's sections as a list.")
    sections = []
    for number, item in enumerate(raw_sections, 1):
        if isinstance(item, Section):
            sections.append(item)
            continue
        try:
            sections.append(_section_from_data(item))
        except ValueError:
            raise ValueError(f"Section {number} is not valid. Give each of the template's sections "
                             "a title and an instruction.") from None
    sections = [section for section in sections if section.title or section.instruction]
    problems = template_problems({**data, "sections": sections})
    if problems:
        raise ValueError(problems[0])
    return {
        "name": data["name"].strip(),
        "icon": (data.get("icon") or "").strip(),
        "instructions": _guidance(data),
        "sections": sections_to_data(sections),
        "example_output": (data.get("example_output") or "").strip(),
    }


EXPORT_VERSION = 2


def export_template(path, template):
    import json

    data = {
        "version": EXPORT_VERSION,
        "name": template["name"],
        "icon": template.get("icon") or "",
        "sections": sections_to_data(load_sections(template.get("sections"))),
        "guidance": template.get("instructions") or "",
    }
    if template.get("example_output"):
        data["example_output"] = template["example_output"]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def import_template(path):
    """Read a template file: version 2, or the format before BU231 (free-text
    instructions and a list of headings), converted as in the migration."""
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and data.get("version", EXPORT_VERSION) != EXPORT_VERSION:
        raise ValueError("This template file comes from a newer Chronicle. Update Chronicle to import it.")
    if isinstance(data, dict) and "version" not in data and not data.get("sections"):
        data["sections"] = [Section("Summary").to_dict()]  # old free-text template
    return validate_template(data)


# -- Screenshots block (BU235) -------------------------------------------------

SCREENSHOT_LINE_CHARS = 300
SCREENSHOTS_BLOCK_CHARS = 4000
SCREENSHOTS_HEADING = (
    "Screenshots taken during the session, with the time into the recording and what was on screen "
    "(only for the sections that ask for the screenshots), for example a slide or a formula that was "
    "shown but not read aloud:"
)
NOTES_HEADING = "Notes the user wrote during the session (only for the sections that ask for the session notes):"
DOCUMENTS_HEADING = "Documents added to the session (only for the sections that ask for the session documents):"
NOTES_BLOCK_CHARS = 4000
DOCUMENTS_BLOCK_CHARS = 8000


def _screenshot_text(row) -> str:
    import json

    text = (row.get("ai_summary") or "").strip()
    if not text:
        try:
            visible = json.loads(row.get("visible_text") or "[]")
        except ValueError:
            visible = [row.get("visible_text")]
        if isinstance(visible, str):
            visible = [visible]
        text = "; ".join(str(item).strip() for item in visible if item and str(item).strip()) \
            if isinstance(visible, list) else ""
    text = " ".join(text.split())
    return text if len(text) <= SCREENSHOT_LINE_CHARS else text[:SCREENSHOT_LINE_CHARS - 1].rstrip() + "…"


def screenshots_block(screenshots, session_start=None) -> str:
    """One line per described screenshot, "[mm:ss] <what was on screen>", in
    time order and capped in total length; "" when none has a description."""
    lines, used = [], len(SCREENSHOTS_HEADING)
    for row in sorted(screenshots, key=lambda row: row.get("timestamp") or 0):
        text = _screenshot_text(row)
        if not text:
            continue
        offset = max(0, int((row.get("timestamp") or 0) - (session_start or row.get("timestamp") or 0)))
        line = f"[{offset // 60:02d}:{offset % 60:02d}] {text}"
        if used + len(line) + 1 > SCREENSHOTS_BLOCK_CHARS:
            break
        lines.append(line)
        used += len(line) + 1
    return SCREENSHOTS_HEADING + "\n" + "\n".join(lines) if lines else ""


def session_screenshots_block(db, session_id) -> str:
    session = db.get_session(session_id) or {}
    return screenshots_block(db.get_screenshots(session_id), session.get("start_time"))


def _clipped(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def session_source_blocks(db, session_id, sources) -> Dict[str, str]:
    """Text for each requested source besides the transcript (BU238). A
    source with nothing stored (no notes, no described screenshots) is left
    out: its sections then get nothing, without an error."""
    blocks = {}
    if "documents" in sources:
        parts = [f"--- {row.get('name') or 'Document'} ---\n{(row.get('text') or '').strip()}"
                 for row in db.get_session_documents(session_id) if (row.get("text") or "").strip()]
        if parts:
            blocks["documents"] = DOCUMENTS_HEADING + "\n" + _clipped("\n\n".join(parts), DOCUMENTS_BLOCK_CHARS)
    if "notes" in sources:
        notes = "\n".join((row.get("text") or "").strip() for row in db.get_session_notes(session_id)
                          if (row.get("text") or "").strip())
        if notes:
            blocks["notes"] = NOTES_HEADING + "\n" + _clipped(notes, NOTES_BLOCK_CHARS)
    if "screenshots" in sources:
        block = session_screenshots_block(db, session_id)
        if block:
            blocks["screenshots"] = block
    return blocks


def with_sources(template, blocks):
    """``template`` with the source blocks right after the transcript, in
    canonical order; unchanged when there are none."""
    import dataclasses

    marker = "{transcript}{context}"
    text = "\n\n".join(blocks[source] for source in SOURCE_IDS if blocks.get(source))
    if not text or marker not in template.user_template:
        return template
    return dataclasses.replace(
        template, user_template=template.user_template.replace(marker, marker + "\n\n" + _escape(text), 1))


def make_summary_template(record):
    if record["builtin"]:
        return TemplateRegistry.get_template(TemplateType(record["builtin"]))
    return build_template(load_sections(record.get("sections")),
                          record.get("instructions") or "", record.get("example_output") or "")


def generate_template_summary(db, session_id, record):
    """Run a template on a transcript without saving any output. The
    documents, notes and stored screenshot descriptions that its sections ask
    for go in too (BU238); screenshots are never described here."""
    from .generator import SummaryGenerator

    transcript = " ".join(row["text"] for row in db.get_transcripts(session_id) if row.get("text"))
    if not transcript.strip():
        raise ValueError("No transcript text found. Transcribe the session first.")
    generator = SummaryGenerator(db=db)
    recording_date = generator._recording_date(session_id)
    context = {"Recording date": recording_date} if recording_date else None
    template = make_summary_template(record)
    template = with_sources(template, session_source_blocks(db, session_id, template.sources))
    return generator.generate(transcript, template, context)


def _heading_key(line: str) -> str:
    """A line reduced to a comparable heading: no Markdown ``#``, bold
    markers, numbering or trailing colon; case-folded."""
    import re

    text = line.strip().lstrip("#").strip().strip("*_").strip()
    text = re.sub(r"^\d{1,2}\s*[.)]\s*", "", text).strip().strip("*_").strip()
    return " ".join(text.rstrip(":").strip().strip("*_").split()).casefold()


def parse_template_summary(text, sections):
    """Split a summary into ``[(title, body, kind), ...]`` by the template's
    section titles, tolerant to numbering, case and ``#`` level.

    Text before the first heading (the model's lead-in) is dropped; output
    with no recognised heading is one "Summary" section. Missing sections
    are simply absent.
    """
    text = (text or "").strip()
    if not text:
        return []
    lookup = {}
    for section in sections:
        for heading in (section.title, _section_heading(section)):
            lookup.setdefault(_heading_key(heading), section)
    found = []
    current, lines, seen = None, [], set()
    for line in text.splitlines():
        section = lookup.get(_heading_key(line)) if len(line) <= 120 else None
        if section is not None and section not in seen:
            if current is not None:
                found.append((current.title, "\n".join(lines).strip(), current.kind))
            current, lines = section, []
            seen.add(section)
        else:
            lines.append(line)
    if current is None:
        return [("Summary", text, TEXT_SECTION)]
    found.append((current.title, "\n".join(lines).strip(), current.kind))
    return found


def parse_custom_summary(text):
    """Preserve prose and turn Markdown headings into collapsible sections."""
    import re

    sections = []
    title = "Summary"
    lines = []
    for line in text.splitlines():
        heading = re.fullmatch(r"#{1,6}\s+(.+)", line.strip())
        if heading:
            if any(part.strip() for part in lines):
                sections.append((title, "\n".join(lines).strip()))
            title = heading[1]
            lines = []
        else:
            lines.append(line)
    if any(part.strip() for part in lines):
        sections.append((title, "\n".join(lines).strip()))
    return sections


def template_outline(record):
    """Short structure guidance from a template, for Enhance notes (BU192)."""
    if not record:
        return ""
    sections = load_sections(record.get("sections"))
    if record.get("builtin"):
        return ("Where the notes leave room, cover these topics: "
                + ", ".join(section.title for section in sections) + ".")
    described = [f"{section.title} ({section.instruction})" if section.instruction and not section.builtin
                 else section.title for section in sections]
    parts = ["Where the notes leave room, cover these sections: " + "; ".join(described) + "."]
    if record.get("instructions"):
        parts.append("Template guidance: " + record["instructions"].strip()[:1500])
    return " ".join(parts)
