"""Summary generation through the configured AI service (OpenRouter by default)."""
import logging
from typing import Optional, Dict, Any, List
from enum import Enum

from .. import config
from ..ai.providers import provider_api_key
from ..secrets import redact
from ..transcription.engines import LANGUAGES, language_preference

logger = logging.getLogger(__name__)


class SummaryError(Exception):
    """Exception raised for summary generation errors."""
    pass


class ModelType(Enum):
    """Available AI models for summarization."""
    MINIMAX_M2_1 = "minimax/minimax-m2.1"
    DEEPSEEK_V3 = "deepseek/deepseek-chat"
    DEEPSEEK_Coder = "deepseek/deepseek-coder"
    GEMINI_FLASH = "google/gemini-2.0-flash-001"
    GEMINI_2_5_FLASH = "google/gemini-2.5-flash"
    GEMINI_3_8_FLASH = "google/gemini-3.8-flash"

    @property
    def display_name(self) -> str:
        """Human-readable model name."""
        names = {
            ModelType.MINIMAX_M2_1: "MiniMax M2.1",
            ModelType.DEEPSEEK_V3: "DeepSeek Chat",
            ModelType.DEEPSEEK_Coder: "DeepSeek Coder",
            ModelType.GEMINI_FLASH: "Gemini Flash 2.0",
            ModelType.GEMINI_2_5_FLASH: "Gemini 2.5 Flash",
            ModelType.GEMINI_3_8_FLASH: "Gemini 3.8 Flash",
        }
        return names.get(self, self.value)


def output_language_instruction(kind: str, *, follow_session: bool = True) -> str:
    language = LANGUAGES.get(language_preference("output_language") or "")
    if language:
        return f"Write {kind} in {language}. Preserve original-language direct quotes."
    if not follow_session:
        return ""
    if kind == "the answer":
        return ("Write the answer in the predominant language of the session transcript. "
                "If several languages are equally represented or there is no transcript, "
                "use the language of the user's question. Preserve original-language direct quotes.")
    return ("Write the summary in the predominant language of the session transcript. "
            "If no language predominates, use the language of the opening substantive discussion. "
            "Preserve original-language direct quotes.")


class SummaryGenerator:
    """Generate meeting summaries using OpenRouter API.
    
    Supports multiple template types and AI models for flexible
    summary generation from meeting transcripts.
    """
    
    DEFAULT_MODEL = ModelType.GEMINI_3_8_FLASH
    FALLBACK_MODEL = ModelType.DEEPSEEK_V3
    # Reasoning tokens count against max_tokens on OpenRouter, so this leaves
    # room for the model to think and still finish a long-transcript summary.
    DEFAULT_MAX_TOKENS = 8000
    # Low effort is enough to resolve relative dates ("next Friday") without
    # letting reasoning eat the output budget.
    REASONING_EFFORT = "low"
    REQUEST_TIMEOUT = 120
    DEFAULT_TEMPERATURE = 0.0
    DEFAULT_TOP_P = 0.2
    
    def __init__(self, 
                 api_key: str = None,
                 db=None,
                 model: ModelType = None,
                 max_tokens: int = None,
                 temperature: float = None,
                 top_p: float = None,
                 api_url: str = None,
                 custom_instructions: str = None):
        """Initialize summary generator.
        
        Args:
            api_key: API key (defaults to the configured AI service's key)
            db: Database instance for storing summaries (optional)
            model: AI model to use (defaults to Gemini 3.8 Flash)
            max_tokens: Maximum tokens in response
            temperature: Sampling temperature (0.0-1.0)
            top_p: Nucleus sampling parameter (0.0-1.0)
            api_url: Chat endpoint override (defaults to the AI service's own)
            custom_instructions: Custom instructions to prepend to prompts
        """
        if api_key is None:
            api_key = provider_api_key()

        self.api_key = api_key

        # Requests go through the configured AI service (BU186); api_url only
        # overrides its chat endpoint.
        self._api_url_override = api_url
        
        self.db = db
        self.model = model or self.DEFAULT_MODEL
        self.max_tokens = max_tokens or self.DEFAULT_MAX_TOKENS
        self.temperature = temperature if temperature is not None else self.DEFAULT_TEMPERATURE
        self.top_p = top_p if top_p is not None else self.DEFAULT_TOP_P
        
        # Load custom instructions from config if not provided
        if custom_instructions is None:
            custom_instructions = self._load_custom_instructions()
        self.custom_instructions = custom_instructions

    def _load_custom_instructions(self) -> str:
        """Load custom instructions from config file.
        
        Returns:
            Custom instructions string, or empty string if not configured
        """
        try:
            from .. import config
            summarization_config = getattr(config, 'SUMMARIZATION', {})
            return summarization_config.get('custom_instructions', '')
        except ImportError:
            return ''
    
    def _client(self):
        """The AI client for summaries (BU186): the configured service, with
        the per-feature "summary" model from Settings > AI when one is set."""
        from ..assistant.openrouter_client import OpenRouterClient
        return OpenRouterClient(api_key=self.api_key, model=self.model.value,
                                temperature=self.temperature, api_url=self._api_url_override,
                                task="summary")

    def complete(self, messages: List[Dict[str, str]]) -> str:
        """The AI reply text for ``messages`` (public entry for ``src.ai.llm``).

        Raises:
            SummaryError: If the API call fails
        """
        return self._call_api(messages)[0]

    def _call_api(self, messages: List[Dict[str, str]], use_fallback: bool = False) -> tuple:
        """Send ``messages`` to the configured AI service.

        Args:
            messages: List of message dictionaries with 'role' and 'content'
            use_fallback: If True, use fallback model (DeepSeek) on failure

        Returns:
            Tuple of (API response text, model id used)

        Raises:
            SummaryError: If API call fails
        """
        from ..ai.providers import APIRequestError, MissingAPIKeyError, ProviderError
        try:
            client = self._client()
        except MissingAPIKeyError as e:
            raise SummaryError(str(e))
        except ProviderError as e:
            raise SummaryError(f"API request failed: {redact(e, self.api_key)}")
        # The fallback only exists on OpenRouter's default model; a model the
        # user picked in Settings > AI is retried as is.
        task_model = config.TASK_MODELS.get("summary")
        can_fall_back = task_model is None and client.provider.name == "openrouter"
        model_id = self.FALLBACK_MODEL.value if use_fallback else client.model

        try:
            content = client.provider.chat(
                messages, model_id, self.temperature, max_tokens=self.max_tokens,
                reasoning_effort=self.REASONING_EFFORT)
        except APIRequestError as e:
            error_msg = redact(e, self.api_key)
            auth_error = str(e).startswith(("HTTP 401", "HTTP 403"))
            if not use_fallback and can_fall_back and not auth_error:
                logger.warning(f"Primary model failed ({error_msg}), trying fallback...")
                return self._call_api(messages, use_fallback=True)
            raise SummaryError(f"API request failed: {error_msg}")
        except ProviderError as e:
            raise SummaryError(f"Invalid API response: {redact(e, self.api_key)}")

        logger.info(f"API call successful using {model_id}")
        return content, model_id

    def generate(self, 
                 transcript: str,
                 template,
                 context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate summary from transcript using specified template.
        
        Args:
            transcript: Raw transcript text
            template: SummaryTemplate to use
            context: Optional context (session name, participants, etc.)
            
        Returns:
            Dictionary with summary results
            
        Raises:
            SummaryError: If generation fails
        """
        if not transcript or not transcript.strip():
            raise SummaryError("Transcript cannot be empty")
        
        # Combine custom instructions with template system prompt
        system_prompt = template.system_prompt
        if self.custom_instructions:
            system_prompt = f"{self.custom_instructions}\n\n{system_prompt}"
        
        system_prompt += "\n\n" + output_language_instruction("the summary")

        # Format messages
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": template.format_user_message(transcript, context)}
        ]
        
        try:
            result, model_used = self._call_api(messages)
            
            summary = {
                "content": result,
                "template_type": template.template_type.value,
                "model_used": model_used,
                "fields": template.fields
            }
            
            logger.info(f"Generated {template.template_type.value} summary using {model_used}")
            return summary
            
        except SummaryError:
            raise
        except Exception as e:
            raise SummaryError(f"Summary generation failed: {str(e)}")
    
    def generate_key_points(self, 
                            transcript: str,
                            context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate key points summary.
        
        Args:
            transcript: Raw transcript text
            context: Optional context
            
        Returns:
            Summary dictionary
        """
        from .templates import TemplateRegistry, TemplateType
        template = TemplateRegistry.get_template(TemplateType.KEY_POINTS)
        return self.generate(transcript, template, context)
    
    def generate_action_items(self, 
                               transcript: str,
                               context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate action items summary.
        
        Args:
            transcript: Raw transcript text
            context: Optional context
            
        Returns:
            Summary dictionary
        """
        from .templates import TemplateRegistry, TemplateType
        template = TemplateRegistry.get_template(TemplateType.ACTION_ITEMS)
        return self.generate(transcript, template, context)
    
    def generate_decisions(self, 
                          transcript: str,
                          context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate decisions summary.
        
        Args:
            transcript: Raw transcript text
            context: Optional context
            
        Returns:
            Summary dictionary
        """
        from .templates import TemplateRegistry, TemplateType
        template = TemplateRegistry.get_template(TemplateType.DECISIONS)
        return self.generate(transcript, template, context)
    
    def generate_full_summary(self, 
                              transcript: str,
                              context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate comprehensive full summary.
        
        Args:
            transcript: Raw transcript text
            context: Optional context
            
        Returns:
            Summary dictionary
        """
        from .templates import TemplateRegistry, TemplateType
        template = TemplateRegistry.get_template(TemplateType.FULL)
        return self.generate(transcript, template, context)
    
    def generate_all(self, 
                     transcript: str,
                     context: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
        """Generate all types of summaries in a single API call.
        
        Args:
            transcript: Raw transcript text
            context: Optional context
            
        Returns:
            Dictionary with all summary types (single API call)
        """
        from .templates import TemplateRegistry, TemplateType
        
        # Use the general transcript template for single API call
        template = TemplateRegistry.get_template(TemplateType.GENERAL_TRANSCRIPT)
        
        try:
            result = self.generate(transcript, template, context)
            
            # Return the single result containing all fields
            return {
                'overview': {
                    'content': result['content'],
                    'template_type': result['template_type'],
                    'model_used': result['model_used'],
                    'fields': result['fields']
                },
                'key_points': {
                    'content': result['content'],
                    'template_type': result['template_type'],
                    'model_used': result['model_used'],
                    'fields': result['fields']
                },
                'action_items': {
                    'content': result['content'],
                    'template_type': result['template_type'],
                    'model_used': result['model_used'],
                    'fields': result['fields']
                },
                'decisions': {
                    'content': result['content'],
                    'template_type': result['template_type'],
                    'model_used': result['model_used'],
                    'fields': result['fields']
                },
                'open_questions': {
                    'content': result['content'],
                    'template_type': result['template_type'],
                    'model_used': result['model_used'],
                    'fields': result['fields']
                }
            }
            
        except SummaryError as e:
            logger.error(f"Summary generation failed: {e}")
            return {
                'overview': {"error": str(e)},
                'key_points': {"error": str(e)},
                'action_items': {"error": str(e)},
                'decisions': {"error": str(e)},
                'open_questions': {"error": str(e)}
            }
    
    def store_summary(self, 
                      session_id: int, 
                      summary_type: str, 
                      content: str,
                      model_used: str) -> Optional[int]:
        """Store summary in database.
        
        Args:
            session_id: Session ID
            summary_type: Type of summary (key_points, action_items, etc.)
            content: Summary content
            model_used: AI model used
            
        Returns:
            Summary ID if stored, None if no database
        """
        if not self.db:
            logger.warning("No database configured, summary not stored")
            return None
        
        try:
            summary_id = self.db.add_summary(
                session_id=session_id,
                summary_type=summary_type,
                content=content,
                model_used=model_used
            )
            logger.info(f"Stored {summary_type} summary for session {session_id}")
            return summary_id
        except Exception as e:
            logger.error(f"Failed to store summary: {e}")
            return None
    
    def _recording_date(self, session_id: int) -> Optional[str]:
        """Session start as 'YYYY-MM-DD (Weekday)', or None if unavailable."""
        if not self.db:
            return None
        try:
            from datetime import datetime
            session = self.db.get_session(session_id) or {}
            start_time = session.get("start_time")
            if not start_time:
                return None
            return datetime.fromtimestamp(start_time).strftime("%Y-%m-%d (%A)")
        except Exception as e:
            logger.warning(f"Could not read recording date for session {session_id}: {e}")
            return None

    def generate_and_store(self,
                          transcript: str,
                          session_id: int,
                          summary_type: str = "full",
                          context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate summary and store in database.
        
        Args:
            transcript: Raw transcript text
            session_id: Session ID for storage
            summary_type: Type of summary to generate
            context: Optional context
            
        Returns:
            Summary dictionary including stored ID
        """
        from .templates import TemplateRegistry, TemplateType
        
        type_map = {
            "key_points": TemplateType.KEY_POINTS,
            "action_items": TemplateType.ACTION_ITEMS,
            "decisions": TemplateType.DECISIONS,
            "full": TemplateType.FULL,
        }
        
        template_type = type_map.get(summary_type, TemplateType.FULL)
        template = TemplateRegistry.get_template(template_type)

        # The recording date lets the model resolve relative deadlines
        # ("next Friday") into calendar dates in the Due Dates section.
        recording_date = self._recording_date(session_id)
        if recording_date:
            context = {"Recording date": recording_date, **(context or {})}

        result = self.generate(transcript, template, context)
        
        # Store in database
        summary_id = self.store_summary(
            session_id=session_id,
            summary_type=summary_type,
            content=result["content"],
            model_used=result["model_used"]
        )
        
        result["session_id"] = session_id
        if summary_id:
            result["summary_id"] = summary_id
        
        return result
