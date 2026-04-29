"""
Query Expansion Module
Generates query variations to improve retrieval coverage.
Uses the LLM to create synonymous and paraphrased versions of user queries.
"""

import logging
from typing import List, Optional
import asyncio

logger = logging.getLogger(__name__)


class QueryExpander:
    """
    Expands user queries into multiple variations using LLM.
    This helps improve retrieval by covering different phrasings of the same question.
    """
    
    def __init__(self, llm_client, max_variations: int = 3, enable_expansion: bool = True):
        """
        Initialize QueryExpander.
        
        Args:
            llm_client: LLMGenerator instance for generating variations
            max_variations: Number of query variations to generate (default: 3)
            enable_expansion: Whether to enable query expansion (default: True)
        """
        self.llm_client = llm_client
        self.max_variations = max_variations
        self.enable_expansion = enable_expansion
    
    def expand_query(self, query: str) -> List[str]:
        """
        Generate alternative phrasings of the query using LLM.
        
        Args:
            query: Original user query
            
        Returns:
            List containing original query + variations (up to max_variations)
        """
        if not self.enable_expansion or len(query.strip()) < 5:
            # For very short queries, skip expansion
            return [query]
        
        try:
            expansion_prompt = f"""Generate {self.max_variations} alternative ways to phrase this question, 
keeping the core meaning intact. The alternatives should be natural and conversational.

Original question: "{query}"

Return ONLY the alternative questions, one per line. Do not include numbering, bullets, or explanations.
Do not repeat the original question."""

            # Generate variations using LLM
            variations_text = self.llm_client.generate(
                messages=[
                    {
                        'role': 'system',
                        'content': 'You are a query expansion assistant. Generate natural alternative phrasings of questions.'
                    },
                    {
                        'role': 'user',
                        'content': expansion_prompt
                    }
                ],
                temperature=0.7,
                max_tokens=300
            )
            
            # Parse variations from response
            variations = [v.strip() for v in variations_text.strip().split('\n') if v.strip()]
            
            # Return original query + variations, limit to max_variations
            all_queries = [query] + variations[:self.max_variations]
            
            logger.info(f"Expanded query into {len(all_queries)} variations")
            return all_queries[:self.max_variations + 1]
            
        except Exception as e:
            logger.warning(f"Query expansion failed, using original query: {e}")
            return [query]
    
    def expand_query_with_context(self, query: str, document_context: Optional[str] = None) -> List[str]:
        """
        Generate query variations considering document context.
        Useful for domain-specific expansion.
        
        Args:
            query: Original user query
            document_context: Brief context about available documents (e.g., "MMUST handbook, fees document")
            
        Returns:
            List of expanded queries
        """
        if not self.enable_expansion:
            return [query]
        
        try:
            context_note = f"Available documents: {document_context}" if document_context else ""
            
            expansion_prompt = f"""Generate {self.max_variations} alternative ways to ask this question. 
Consider domain-specific terminology and synonyms.

{context_note}

Original question: "{query}"

Return ONLY the alternative questions, one per line. Do not include numbering, bullets, or explanations."""

            variations_text = self.llm_client.generate(
                messages=[
                    {
                        'role': 'system',
                        'content': 'You are a domain-aware query expansion assistant. Generate natural variations considering terminology.'
                    },
                    {
                        'role': 'user',
                        'content': expansion_prompt
                    }
                ],
                temperature=0.7,
                max_tokens=300
            )
            
            variations = [v.strip() for v in variations_text.strip().split('\n') if v.strip()]
            all_queries = [query] + variations[:self.max_variations]
            
            logger.info(f"Expanded query with context into {len(all_queries)} variations")
            return all_queries[:self.max_variations + 1]
            
        except Exception as e:
            logger.warning(f"Context-aware query expansion failed: {e}")
            return [query]


class QueryDeduplicator:
    """
    Deduplicates results from multiple query expansions.
    Handles similar/duplicate retrievals across multiple expanded queries.
    """
    
    def __init__(self, similarity_threshold: float = 0.85):
        """
        Initialize QueryDeduplicator.
        
        Args:
            similarity_threshold: Cosine similarity threshold for considering duplicates (0-1)
        """
        self.similarity_threshold = similarity_threshold
    
    def deduplicate_results(self, results_per_query: List[List[dict]], 
                           embedder=None) -> List[dict]:
        """
        Combine and deduplicate results from multiple query expansions.
        
        Args:
            results_per_query: List of result lists (one per expanded query)
            embedder: Optional HybridEmbedder for semantic deduplication
            
        Returns:
            Combined and deduplicated results, sorted by score
        """
        combined_results = {}  # Key: embedding_id, Value: result dict
        seen_ids = set()
        
        # First pass: collect all unique embeddings by ID
        for results in results_per_query:
            for result in results:
                emb_id = result['embedding'].id
                if emb_id not in seen_ids:
                    combined_results[emb_id] = result
                    seen_ids.add(emb_id)
                else:
                    # Keep the higher score if already seen
                    existing_score = combined_results[emb_id].get('score', 0)
                    new_score = result.get('score', 0)
                    if new_score > existing_score:
                        combined_results[emb_id] = result
        
        # Convert to list and sort by score
        final_results = list(combined_results.values())
        final_results.sort(key=lambda x: x.get('score', 0), reverse=True)
        
        logger.info(f"Deduplicated {sum(len(r) for r in results_per_query)} results into {len(final_results)} unique results")
        
        return final_results
