from __future__ import annotations
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

class ContextBuilder:
    def __init__(self, max_length: int = 4000, separator: str = "\n---\n"):
        self.max_length = max_length
        self.separator = separator

    def build_context(
        self,
        results: List[Dict[str, Any]],
        web_results: Optional[List[Dict[str, Any]]] = None,
        max_length: int = 4000
    ) -> str:
        context_parts = []

        if results:
            context_parts.append("### PROVIDED CONTEXT (University Documents)")
            for idx, result in enumerate(results, 1):
                content = result.get('text_content', '')
                document = result.get('document')
                doc_name = getattr(document, 'original_filename', None) or result.get('metadata', {}).get('filename', 'Unknown Document')
                context_parts.append(f"[Doc {idx}] {doc_name}: {content[:500]}...")

        if web_results:
            context_parts.append("### WEB SEARCH RESULTS (Online Sources)")
            for idx, web in enumerate(web_results, 1):
                title = web.get('title', 'Web Source')
                url = web.get('url', '')
                content = web.get('content', '')
                context_parts.append(f"[Web {idx}] {title} ({url}): {content[:500]}...")

        if not context_parts:
            return "[NO_DOCUMENTS_FOUND]"

        context = self.separator.join(context_parts)
        if len(context) <= max_length:
            return context

        return context[:max_length].rstrip() + "\n\n[Content truncated due to length limits]"

    def build_structured_context(
        self,
        results: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        structured = {
            'documents': [],
            'images': [],
            'total_results': len(results)
        }
        
        for result in results:
            if result['content_type'] == 'document':
                doc = result.get('document')
                structured['documents'].append({
                    'filename': doc.original_filename if doc else 'Unknown',
                    'chunk_index': result['embedding'].chunk_index,
                    'text': result.get('text_content', ''),
                    'score': result.get('hybrid_score', result.get('score', 0))
                })
            elif result['content_type'] == 'image':
                img = result.get('image')
                structured['images'].append({
                    'filename': img.original_filename if img else 'Unknown',
                    'url': img.url if img else '',
                    'score': result.get('hybrid_score', result.get('score', 0))
                })
        
        return structured