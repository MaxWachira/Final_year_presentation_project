from typing import List, Dict, Generator, Optional
from flask import stream_with_context, Response
import json
import logging

from .generator import LLMGenerator

logger = logging.getLogger(__name__)

def _format_sse_event( data, event_type: str = "message") -> str:
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"

def stream_llm_response(
    messages: List[Dict[str, str]], 
    generator: Optional[LLMGenerator] = None,
    temperature: float = 0.7,
    max_tokens: Optional[int] = 1024
) -> Generator[str, None, None]:
    llm = generator or LLMGenerator()
    
    if not llm.validate_messages(messages):
        yield _format_sse_event({"error": "Invalid message format"}, "error")
        return
    
    try:
        for token in llm.generate_stream(
            messages=messages, 
            temperature=temperature, 
            max_tokens=max_tokens
        ):
            if token.startswith("[ERROR:"):
                yield _format_sse_event({"error": token}, "error")
                return
            # Send just the token text, not wrapped in JSON
            yield f"data: {token}\n\n"
        
    except Exception as e:
        logger.error(f"Streaming error: {e}")
        yield _format_sse_event({"error": str(e)}, "error")

def create_sse_response(
    messages: List[Dict[str, str]], 
    generator: Optional[LLMGenerator] = None,
    **kwargs
) -> Response:
 
    return Response(
        stream_with_context(
            stream_llm_response(messages, generator, **kwargs)
        ),
        mimetype="text/event-stream",
        headers={
            "X-Accel-Buffering": "no",  # Disable Nginx buffering
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Content-Type": "text/event-stream"
        }
    )