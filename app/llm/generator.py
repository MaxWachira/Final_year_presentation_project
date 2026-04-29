from __future__ import annotations
import os
import time
import random
import logging
from typing import List, Dict, Optional, Generator, Union
from pathlib import Path

from flask import current_app

logger = logging.getLogger(__name__)

class LLMGenerator:
    
    def __init__(self, provider: Optional[str] = None, model: Optional[str] = None):
        self.provider = provider or current_app.config.get('LLM_PROVIDER', 'gemini')
        self.model = model or current_app.config.get('LLM_MODEL', 'phi3:mini')
        
        # Use appropriate default model for provider
        if self.provider == 'gemini' and self.model == 'phi3:mini':
            self.model = 'gemini-2.5-flash'
        elif self.provider == 'local' and self.model.startswith('gemini'):
            self.model = 'phi3:mini'
        
        self.client = None
        self._initialize_client()
    
    def _initialize_client(self):
        """Initialize the appropriate client based on provider."""
        logger.info(f"Initializing LLM client: provider={self.provider}, model={self.model}")
        
        try:           
            if self.provider == 'gemini':
                from google import genai
                api_key = current_app.config.get('GOOGLE_API_KEY') or os.getenv('GOOGLE_API_KEY')
                if not api_key:
                    raise ValueError("GOOGLE_API_KEY not configured")
                self.client = genai.Client(api_key=api_key)
                logger.info("Gemini client initialized via google.genai.Client")
                
            elif self.provider == 'local':
                try:
                    import ollama
                    self.client = ollama.Client()
                    logger.info(f"Ollama client initialized. Ensure '{self.model}' is pulled.")
                except ImportError:
                    logger.warning("ollama python package not installed. Using mock generator.")
                    self.client = None
                except Exception as e:
                    logger.error(f"Failed to connect to Ollama server: {e}")
                    self.client = None
            else:
                raise ValueError(f"Unknown LLM provider: {self.provider}")
                
            logger.info(f"LLM client initialized successfully: {self.provider}")
            
        except ImportError as e:
            logger.error(f"Missing dependency for {self.provider}: {e}")
            self.client = None
        except Exception as e:
            logger.error(f"Failed to initialize {self.provider} client: {e}")
            self.client = None
    
    def _format_messages_for_provider(
        self, 
        messages: List[Dict[str, str]]
    ) -> Union[List[Dict], str, List]:

        if self.provider in ['local']:
            return [
                {"role": msg['role'], "content": msg['content']} 
                for msg in messages
            ]
        
        elif self.provider == 'gemini':
            formatted = []
            for msg in messages:
                role = 'System' if msg['role'] == 'system' else 'User' if msg['role'] == 'user' else 'Assistant'
                formatted.append(f"{role}: {msg['content']}")
            return "\n\n".join(formatted)
        
        else:
            # Fallback: join all content
            return "\n\n".join([f"{m['role']}: {m['content']}" for m in messages])
    
    def validate_messages(self, messages: List[Dict[str, str]]) -> bool:
        """Validate message format."""
        if not isinstance(messages, list) or not messages:
            return False
        
        for msg in messages:
            if not isinstance(msg, dict):
                return False
            if 'role' not in msg or 'content' not in msg:
                return False
            if not isinstance(msg['role'], str) or not isinstance(msg['content'], str):
                return False
        
        return True

    def _is_transient_error(self, error: Exception) -> bool:
        """Detect transient API errors that should be retried."""
        message = str(error).lower()
        transient_keywords = [
            '503',
            'unavailable',
            'high demand',
            'try again later',
            'timeout',
            'rate limit',
            'temporarily unavailable'
        ]
        return any(keyword in message for keyword in transient_keywords)

    def _sleep_with_backoff(self, attempt: int, base_delay: float = 5.0, max_delay: float = 30.0) -> None:
        """Sleep using exponential backoff plus jitter."""
        delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
        jitter = random.uniform(0, min(1.5, delay * 0.3))
        total_delay = delay + jitter
        logger.warning(
            f"Transient LLM error detected. Retrying in {total_delay:.1f}s (attempt {attempt})."
        )
        time.sleep(total_delay)

        return True
    
    def generate(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = 1024
    ) -> str:
        """Generate a complete response from the LLM."""
        if not self.validate_messages(messages):
            return "[ERROR: Invalid message format]"
        
        last_error = None
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                if self.provider == 'gemini':
                    return self._generate_gemini(messages, temperature, max_tokens)
                elif self.provider == 'local':
                    return self._generate_local(messages, temperature, max_tokens)
                else:
                    return self._generate_mock(messages)
            except Exception as e:
                last_error = e
                if self._is_transient_error(e) and attempt < max_retries:
                    self._sleep_with_backoff(attempt)
                    continue
                logger.error(f"Generation error ({self.provider}): {e}")
                return f"[ERROR: Generation failed - {str(e)}]"

        logger.error(
            f"Generation failed after {max_retries} retries ({self.provider}): {last_error}"
        )
        return f"[ERROR: Generation failed after retries - {str(last_error)}]"
      
    def _generate_gemini(self, messages, temperature, max_tokens):
        """Gemini completion (non-streaming)."""
        if not self.client:
            return self._generate_mock(messages)

        from google import genai
        prompt = self._format_messages_for_provider(messages)
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt
        )
        return response.text.strip()
    
    def _generate_local(self, messages, temperature, max_tokens):
        if not self.client:
            return self._generate_mock(messages)
        
        try:
            response = self.client.chat(
                model=self.model,
                messages=self._format_messages_for_provider(messages),
                options={
                    'temperature': temperature,
                    'num_predict': max_tokens or 1024
                }
            )
            return response['message']['content'].strip()
        except Exception as e:
            logger.error(f"Ollama generation error: {e}")
            return f"[ERROR: Ollama failed - {str(e)}]"
    
    def _generate_mock(self, messages):
        last_user_msg = next(
            (m['content'] for m in reversed(messages) if m['role'] == 'user'),
            "Hello"
        )
        return f"[Mock Response] I received: '{last_user_msg[:50]}...' (Provider: {self.provider})"
    
    def generate_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = 1024
    ) -> Generator[str, None, None]:
        if not self.validate_messages(messages):
            yield "[ERROR: Invalid message format]"
            return
        
        last_error = None
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                if self.provider == 'gemini':
                    yield from self._stream_gemini(messages, temperature, max_tokens)
                elif self.provider == 'local':
                    yield from self._stream_local(messages, temperature, max_tokens)
                else:
                    yield from self._stream_mock(messages)
                return
            except Exception as e:
                last_error = e
                if self._is_transient_error(e) and attempt < max_retries:
                    self._sleep_with_backoff(attempt)
                    continue
                logger.error(f"Streaming error ({self.provider}): {e}")
                yield f"[ERROR: Streaming failed - {str(e)}]"
                return
        logger.error(
            f"Streaming failed after {max_retries} retries ({self.provider}): {last_error}"
        )
        yield f"[ERROR: Streaming failed after retries - {str(last_error)}]"
    
    def generate_study_guide(self, text_content):
        """
        Generates summary and quiz from full document text.
        """
        truncated_text = text_content[:15000] 

        prompt = f"""
        You are an expert academic tutor. 
        Analyze the following text and generate a study guide.
        
        TEXT:
        {truncated_text}
        
        OUTPUT FORMAT (JSON):
        {{
            "summary": "3 paragraph summary of key concepts",
            "quiz": [
                {{
                    "question": "Multiple choice question",
                    "options": ["A", "B", "C", "D"],
                    "answer": "A",
                    "explanation": "Why A is correct"
                }}
            ]
        }}
        
        Ensure exactly 5 quiz questions.
        """
        
        messages = [{"role": "user", "content": prompt}]
        
        if self.provider == 'gemini':
            return self._generate_gemini_study_guide(messages)
        elif self.provider == 'local':
            return self._generate_local_study_guide(messages)
        else:
            return self._generate_mock_study_guide(messages)
    
    def _generate_gemini_study_guide(self, messages):
        """Generate study guide using Gemini."""
        if not self.client:
            return self._generate_mock_study_guide(messages)
        
        from google import genai
        prompt = self._format_messages_for_provider(messages)
        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt
        )
        return response.text.strip()
    
    def _generate_local_study_guide(self, messages):
        """Generate study guide using local Ollama."""
        if not self.client:
            return self._generate_mock_study_guide(messages)
        
        try:
            response = self.client.chat(
                model=self.model,
                messages=self._format_messages_for_provider(messages),
                options={
                    'temperature': 0.7,
                    'num_predict': 2048  # Need more tokens for study guide
                }
            )
            return response['message']['content'].strip()
        except Exception as e:
            logger.error(f"Ollama study guide generation error: {e}")
            return f"[ERROR: Ollama failed - {str(e)}]"
    
    def _generate_mock_study_guide(self, messages):
        """Mock study guide generation for testing."""
        return '''{
            "summary": "This is a mock summary of the provided text. In a real implementation, this would contain a comprehensive 3-paragraph analysis of the key concepts from the document.",
            "quiz": [
                {
                    "question": "What is the main topic discussed in the text?",
                    "options": ["Topic A", "Topic B", "Topic C", "Topic D"],
                    "answer": "Topic A",
                    "explanation": "This is the primary focus of the document based on the content analysis."
                },
                {
                    "question": "Which concept is most important?",
                    "options": ["Concept X", "Concept Y", "Concept Z", "None"],
                    "answer": "Concept X",
                    "explanation": "Concept X is emphasized throughout the text as the foundational idea."
                }
            ]
        }'''
    
    def _stream_gemini(self, messages, temperature, max_tokens):
        """Gemini streaming completion."""
        if not self.client:
            yield from self._stream_mock(messages)
            return

        from google import genai 
        response = self.client.models.generate_content_stream(
            model=self.model,
            contents=self._format_messages_for_provider(messages)
        )
        for chunk in response:
            if getattr(chunk, 'text', None):
                yield chunk.text
    
    def _stream_local(self, messages, temperature, max_tokens):
        if not self.client:
            yield from self._stream_mock(messages)
            return    
        try:
            stream = self.client.chat(
                model=self.model,
                messages=self._format_messages_for_provider(messages),
                stream=True,
                options={
                    'temperature': temperature,
                    'num_predict': max_tokens or 1024
                }
            )
            for chunk in stream:
                if 'message' in chunk and 'content' in chunk['message']:
                    yield chunk['message']['content']
        except Exception as e:
            logger.error(f"Ollama streaming error: {e}")
            yield f"[ERROR: Ollama streaming failed - {str(e)}]"
    
    def _stream_mock(self, messages):
        """Mock streaming for testing."""
        mock_response = self._generate_mock(messages)
        for i in range(0, len(mock_response), 3):
            yield mock_response[i:i+3]
            time.sleep(0.02)
    
    def get_model_info(self):
        """Return model/provider information."""
        return {
            'provider': self.provider,
            'model': self.model,
            'client_initialized': self.client is not None
        }