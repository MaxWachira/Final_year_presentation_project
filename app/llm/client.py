import os
from typing import Dict, Any, Optional
import logging
from openai import OpenAI
from google import genai

logger = logging.getLogger(__name__)
class LLMClient:
    _instance: Optional["LLMClient"]= None

    def __new__(cls, provider: Optional[str] = None):
        if cls._instance is None or (provider and provider != cls._instance.provider):
            if cls._instance:
            # Re-init if provider changed
                cls._instance.provider = provider or os.getenv("LLM_PROVIDER", "gemini")
                cls._instance._init_client()
            else:
                cls._instance = super().__new__(cls)
                cls._instance.provider = provider or os.getenv("LLM_PROVIDER", "gemini")
                cls._instance._init_client()
           
        return cls._instance

    def _init_client(self):
      try:
        if self.provider == "gemini":
                api_key = os.getenv("GEMINI_API_KEY")
                if not api_key:
                    raise ValueError("GEMINI_API_KEY not set")
                genai.configure(api_key=api_key)
                self.model_name = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
                self._client = genai.GenerativeModel(self.model_name)  
                
        elif self.provider == "ollama":
                base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip()
                self._client = OpenAI(base_url=base_url, api_key="ollama")  # ollama doesn't require key
                self.model_name = os.getenv("OLLAMA_MODEL", "phi3:mini")
            
        
        else:
            raise ValueError(f"Unsupported provider: {self.provider}")
        logger.info(f"LLM Client initialized: provider={self.provider}, model={self.model_name}")

      except Exception as e:
        logger.error(f"Failed to initialize LLM client: {e}")
        raise

    def get_client(self):
       return self._client
    def get_model_name(self) -> str:
       return self.model_name
    def get_provider(self) -> str:
       return self.provider
