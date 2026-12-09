"""Screenshot context generator using AI to describe screenshots."""
import logging
import os
import base64
from typing import Optional

from ..storage.database import Database

logger = logging.getLogger(__name__)


class ScreenshotContextGeneratorError(Exception):
    """Base exception for screenshot context generation errors."""
    pass


class ModelDoesNotSupportImagesError(ScreenshotContextGeneratorError):
    """Raised when the selected model does not support image input."""
    pass


class ScreenshotContextGenerator:
    """Generate AI context for screenshots using the selected OpenRouter model.
    
    This service analyzes a screenshot and generates a concise text description
    that can be used as context for the assistant.
    """
    
    # Models known to support vision/image input in OpenRouter
    VISION_CAPABLE_MODELS = {
        "google/gemini-2.0-flash-exp",
        "google/gemini-2.0-flash",
        "google/gemini-2.5-flash",
        "google/gemini-2.5-flash-lite",
        "google/gemini-2.5-pro",
        "anthropic/claude-3.5-sonnet",
        "anthropic/claude-3.5-haiku",
        "anthropic/claude-opus-4.5",
        "openai/gpt-5",
        "openai/gpt-5-mini",
        "qwen/qwen3-14b",
        "qwen/qwen3-32b",
        "qwen/qwen3.5-flash-02-23",
    }
    
    # Fallback: check if model name contains certain patterns
    VISION_PATTERNS = ["gemini", "claude", "gpt-5", "qwen3", "vision"]
    
    def __init__(self, database: Optional[Database] = None):
        """Initialize the screenshot context generator.
        
        Args:
            database: Database instance for storing generated context.
                     If not provided, a new instance will be created.
        """
        self._database = database
    
    @property
    def database(self) -> Database:
        """Lazy-load database instance."""
        if self._database is None:
            self._database = Database()
        return self._database
    
    def _model_supports_vision(self, model_id: str) -> bool:
        """Check if the given model supports image input.
        
        Args:
            model_id: The model identifier to check.
            
        Returns:
            True if the model supports vision, False otherwise.
        """
        # Check exact matches first
        if model_id in self.VISION_CAPABLE_MODELS:
            return True
        
        # Check patterns in model ID
        model_lower = model_id.lower()
        for pattern in self.VISION_PATTERNS:
            if pattern in model_lower:
                return True
        
        return False
    
    def _encode_image(self, image_path: str) -> str:
        """Encode an image file as base64.
        
        Args:
            image_path: Path to the image file.
            
        Returns:
            Base64-encoded image data URI.
            
        Raises:
            FileNotFoundError: If the image file doesn't exist.
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Screenshot file not found: {image_path}")
        
        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode("utf-8")
        
        # Determine mime type from extension
        ext = os.path.splitext(image_path)[1].lower()
        mime_types = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }
        mime_type = mime_types.get(ext, "image/png")
        
        return f"data:{mime_type};base64,{image_data}"
    
    def _build_prompt(self, summary: Optional[str] = None, 
                      transcript_excerpt: Optional[str] = None) -> str:
        """Build the prompt for context generation.
        
        Args:
            summary: Session summary.
            transcript_excerpt: Transcript excerpt from around the screenshot time.
            
        Returns:
            Formatted prompt string.
        """
        prompt = """You are analyzing a screenshot captured during a recorded session.

You will receive:

- A screenshot image.
- A session summary.
- A transcript excerpt covering roughly 20 seconds before and 20 seconds after the screenshot was taken.

Your task is to create concise contextual metadata that will help future AI systems understand why this screenshot matters and retrieve it when answering questions about the session.

Instructions:

- Use the transcript as the primary source of truth.
- Use the session summary for broader context.
- Use the image to identify important visual information.
- Extract only meaningful visible text.
- Focus on what was happening at the moment the screenshot was taken.
- Do not speculate or invent details.
- Keep the summary concise but information-dense.
- Return ONLY valid JSON.
- Do not include markdown or code fences.

Return exactly this schema:

{
  "short_description": "",
  "summary": "",
  "visible_text": [],
  "keywords": []
}

Field requirements:

short_description:
At most 25 words, used as the screenshot's entry in a search index. Name what is on screen and the topic being discussed, e.g. "Jira board for the Q3 release while discussing blocked auth tickets". Do not start with filler such as "This screenshot shows" or "A screenshot of".

summary:
A concise paragraph (50-150 words) describing:
- What is visible on screen.
- What was being discussed.
- Why the screenshot is relevant to the conversation.
- The most important entities, topics, or actions occurring at that moment.

visible_text:
Important text visible in the screenshot that may help future retrieval. Exclude insignificant UI elements.

keywords:
5-15 keywords or short phrases useful for semantic search. Include people, products, projects, topics, technologies, websites, documents, and concepts when relevant.

The JSON must always be valid and all fields must always be present."""
        
        if summary:
            prompt += f"\n\nSESSION SUMMARY:\n{summary}"
        
        if transcript_excerpt:
            prompt += f"\n\nTRANSCRIPT EXCERPT:\n{transcript_excerpt}"
        
        return prompt
    
    def _parse_response(self, response: str) -> dict:
        """Parse the JSON response from the model.
        
        Args:
            response: The raw response string from the model.
            
        Returns:
            Dictionary that always has ``short_description`` and ``summary``
            (str) and ``visible_text`` and ``keywords`` (list of str).
        """
        import json
        import re

        result = None
        for pattern in (r'\{[^{}]*\}', r'\{.*\}'):
            json_match = re.search(pattern, response or '', re.DOTALL)
            if not json_match:
                continue
            try:
                parsed = json.loads(json_match.group())
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                result = parsed
                break

        if result is None:
            # Unparseable reply: keep the text as the summary so nothing is lost.
            result = {"summary": (response or "")[:500]}

        return {
            "short_description": self._as_text(result.get("short_description")),
            "summary": self._as_text(result.get("summary")),
            # A bare string of visible text may contain commas, so it is only
            # split on line breaks; keywords are comma-separated.
            "visible_text": self._as_list(result.get("visible_text"), "\n"),
            "keywords": self._as_list(result.get("keywords"), ","),
        }

    @staticmethod
    def _as_text(value) -> str:
        if value is None:
            return ""
        if isinstance(value, list):
            return " ".join(str(v).strip() for v in value if str(v).strip())
        return str(value).strip()

    @staticmethod
    def _as_list(value, separator: str) -> list:
        if value is None:
            return []
        if isinstance(value, str):
            value = value.split(separator)
        elif not isinstance(value, (list, tuple)):
            value = [value]
        return [str(v).strip() for v in value if v is not None and str(v).strip()]
    
    # Default vision model - hardcoded for screenshot context generation
    DEFAULT_VISION_MODEL = "qwen/qwen3.5-flash-02-23"
    FALLBACK_VISION_MODEL = "google/gemini-2.5-flash"
    
    def generate_context(
        self,
        screenshot_path: str,
        summary: Optional[str] = None,
        transcript_excerpt: Optional[str] = None,
        store: bool = True
    ) -> dict:
        """Generate AI context for a screenshot.
        
        Args:
            screenshot_path: Path to the screenshot image file.
            summary: Meeting summary.
            transcript_excerpt: Transcript excerpt from around the screenshot time.
            store: If True, store the context in the database.
            
        Returns:
            Dictionary with fields: image_description, discussion_context, 
            relationship_to_conversation, key_entities, confidence
            
        Raises:
            ModelDoesNotSupportImagesError: If no vision-capable model is available.
            FileNotFoundError: If the screenshot file doesn't exist.
            ScreenshotContextGeneratorError: If context generation fails.
        """
        # Try primary model first, then fallback
        model_id = self.DEFAULT_VISION_MODEL
        
        try:
            # Try primary model
            context = self._generate_with_model(
                screenshot_path, summary, transcript_excerpt, store, model_id
            )
            return context
        except Exception as primary_error:
            # Try fallback model
            try:
                model_id = self.FALLBACK_VISION_MODEL
                context = self._generate_with_model(
                    screenshot_path, summary, transcript_excerpt, store, model_id
                )
                return context
            except Exception:
                # Both models failed, raise the original error
                raise primary_error
    
    def _generate_with_model(
        self,
        screenshot_path: str,
        summary: Optional[str],
        transcript_excerpt: Optional[str],
        store: bool,
        model_id: str
    ) -> dict:
        """Generate context using a specific model."""
        try:
            # Encode the image
            image_data = self._encode_image(screenshot_path)
            
            # Build the prompt
            prompt = self._build_prompt(summary, transcript_excerpt)
            
            # Create messages with image
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_data}}
                    ]
                }
            ]
            
            # Use the existing OpenRouter client
            from ..assistant.openrouter_client import OpenRouterClient
            
            client = OpenRouterClient(model=model_id, task="vision")
            response = client.chat(messages=messages)
            
            # Parse the JSON response
            context = self._parse_response(response)
            
            # Store in database if requested and we have a screenshot ID
            if store:
                self._store_context(screenshot_path, context)
            
            return context
            
        except FileNotFoundError:
            raise
        except Exception as e:
            error_msg = str(e)
            # Check for specific OpenRouter errors
            if "404" in error_msg or "No endpoints found" in error_msg:
                raise ScreenshotContextGeneratorError(
                    f"The selected model '{model_id}' does not support image input on OpenRouter."
                ) from e
            logger.error(f"Failed to generate screenshot context: {e}")
            raise ScreenshotContextGeneratorError(f"Failed to generate context: {e}")
    
    IMAGE_PROMPT = """You are reading an image a user attached to a session before it started, so an assistant can answer questions about it during the session.

Return ONLY valid JSON, no markdown or code fences, with exactly this schema:

{
  "summary": "",
  "visible_text": []
}

summary:
A concise paragraph (40-120 words) describing what the image shows: its kind (slide, diagram, chart, photo, document page, UI...), its subject, and the information it conveys. Do not speculate or invent details. Do not start with "This image shows".

visible_text:
The meaningful text in the image, in reading order, one entry per line or block. Transcribe it faithfully. Leave out decorative or insignificant UI text. Use an empty list when there is none."""

    def describe_image(self, image_path: str) -> dict:
        """Describe a standalone image and transcribe its text.

        Unlike :meth:`generate_context` there is no transcript to anchor on and
        nothing is stored. Returns ``{"summary": str, "visible_text": [str]}``.
        Tries the default vision model, then the fallback.
        """
        from ..assistant.openrouter_client import OpenRouterClient

        image_data = self._encode_image(image_path)
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": self.IMAGE_PROMPT},
                {"type": "image_url", "image_url": {"url": image_data}},
            ],
        }]
        first_error = None
        for model_id in (self.DEFAULT_VISION_MODEL, self.FALLBACK_VISION_MODEL):
            try:
                parsed = self._parse_response(OpenRouterClient(model=model_id, task="vision").chat(messages=messages))
                return {"summary": parsed["summary"], "visible_text": parsed["visible_text"]}
            except Exception as e:  # noqa: BLE001 - try the fallback, then report the first
                logger.warning("Describing %s with %s failed: %s", image_path, model_id, e)
                first_error = first_error or e
        raise ScreenshotContextGeneratorError(f"Could not describe the image: {first_error}")

    def _store_context(self, screenshot_path: str, context: dict) -> None:
        """Store the generated context in the database.
        
        Args:
            screenshot_path: Path to the screenshot.
            context: Dictionary with fields: summary, visible_text, keywords
        """
        try:
            # Find the screenshot by path
            screenshot = self.database.get_screenshot_by_filepath(screenshot_path)
            
            if screenshot:
                screenshot_id = screenshot["id"]
                
                # Store the structured fields
                import json
                visible_text_json = json.dumps(context.get('visible_text', []))
                keywords_json = json.dumps(context.get('keywords', []))
                
                self.database.update_screenshot_ai_context(
                    screenshot_id,
                    context.get('summary', ''),
                    visible_text_json,
                    keywords_json
                )
                # BU106: the model's short description becomes the screenshot's
                # search-index entry, replacing the transcript-derived preview.
                short_description = context.get('short_description', '')
                if short_description:
                    from .metadata import PREVIEW_MAX_CHARS, PREVIEW_SOURCE_AI
                    self.database.update_screenshot_preview(
                        screenshot_id,
                        short_description[:PREVIEW_MAX_CHARS],
                        PREVIEW_SOURCE_AI,
                    )
                logger.info(f"Stored AI context for screenshot {screenshot_id}")
            else:
                logger.warning(f"Screenshot not found in database: {screenshot_path}")
        except Exception as e:
            logger.error(f"Failed to store screenshot context: {e}")


# -- Describe screenshots before the summary (BU235) ---------------------------

DESCRIBE_BEFORE_SUMMARY = "describe_screenshots_before_summary"  # preference; unset = by AI service
DESCRIBE_WORKERS = 3
DESCRIBE_TIME_LIMIT = 90  # seconds per screenshot
IMAGE_BLIND_MESSAGE = ("Your AI model cannot read images; the summary uses the transcript only. "
                       "Choose a model that supports images in Settings → AI.")


def ai_service_is_local() -> bool:
    """True when the AI service runs on this computer (Ollama, LM Studio, or a
    custom server at a local address)."""
    from urllib.parse import urlparse

    from .. import config

    name = config.get_ai_provider()
    if name in ("ollama", "lmstudio"):
        return True
    if name != "custom":
        return False
    try:
        host = (urlparse(config.get_ai_base_url(name)).hostname or "").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".localhost")


def describe_before_summary(value=None) -> bool:
    """The Settings → Summary switch: the stored choice, or on by default only
    for a local AI service (sending screenshots to a cloud service is opt-in)."""
    return ai_service_is_local() if value is None else bool(value)


def describe_missing_screenshots(db, session_id, progress=None, generator=None,
                                 workers=DESCRIBE_WORKERS, time_limit=DESCRIBE_TIME_LIMIT):
    """Give AI context to every screenshot of a session that has none yet.

    Each screenshot is sent with the speech around it (there is no summary
    yet), at most ``workers`` at a time, each given ``time_limit`` seconds;
    ``progress(done, total)`` reports along the way. Never raises for a
    screenshot that fails: returns a one-line note when some or all could not
    be described, else None.
    """
    import time
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

    from .metadata import transcript_window

    rows = [row for row in db.get_screenshots(session_id) if not (row.get("ai_summary") or "").strip()]
    if not rows:
        return None
    transcripts = db.get_transcripts(session_id)
    generator = generator or ScreenshotContextGenerator(db)
    report = progress or (lambda done, total: None)
    total, done, failed = len(rows), 0, 0
    report(0, total)
    started = {}

    def describe(row):
        started[row["id"]] = time.monotonic()
        excerpt = transcript_window(transcripts, row.get("timestamp") or 0) or None
        return generator.generate_context(row["filepath"], None, excerpt, store=False)

    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="describe-screenshots")
    futures = {pool.submit(describe, row): row for row in rows}
    pending = set(futures)
    try:
        while pending:
            finished, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            now = time.monotonic()
            late = {future for future in pending
                    if now - started.get(futures[future]["id"], now) > time_limit}
            pending -= late  # left to finish on their own; their result is not used
            for future in finished | late:
                row = futures[future]
                try:
                    if future in late:
                        raise TimeoutError(f"no answer after {time_limit} s")
                    generator._store_context(row["filepath"], future.result())
                except Exception as error:  # noqa: BLE001 - the summary goes on without it
                    failed += 1
                    logger.warning("Could not describe screenshot %s: %s", row["filepath"], error)
                done += 1
                report(done, total)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if failed == total:
        return IMAGE_BLIND_MESSAGE
    if failed:
        return (f"{failed} of {total} screenshots could not be described; "
                "the summary uses the others and the transcript.")
    return None
