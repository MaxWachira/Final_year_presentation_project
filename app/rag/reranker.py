"""
Result Re-ranking Module
Uses cross-encoders to re-rank retrieved documents for improved relevance.
"""

import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Try to import cross-encoder, provide graceful fallback
try:
    from sentence_transformers import CrossEncoder
    CROSS_ENCODER_AVAILABLE = True
except ImportError:
    CROSS_ENCODER_AVAILABLE = False
    logger.warning("CrossEncoder not available. Install: pip install sentence-transformers")


class ResultReranker:
    """
    Re-ranks retrieval results using cross-encoder models.
    Improves relevance by doing pairwise comparison of query + document.
    """
    
    def __init__(self, model_name: str = 'cross-encoder/ms-marco-MiniLM-L-12-v2', 
                 enable_reranking: bool = True):
        """
        Initialize ResultReranker.
        
        Args:
            model_name: HuggingFace model ID for cross-encoder
            enable_reranking: Whether to enable re-ranking (can be disabled for speed)
        """
        self.model_name = model_name
        self.enable_reranking = enable_reranking
        self.model = None
        
        if enable_reranking and CROSS_ENCODER_AVAILABLE:
            try:
                logger.info(f"Loading cross-encoder model: {model_name}")
                self.model = CrossEncoder(model_name)
                logger.info("Cross-encoder model loaded successfully")
            except Exception as e:
                logger.warning(f"Failed to load cross-encoder: {e}. Re-ranking disabled.")
                self.model = None
                self.enable_reranking = False
        elif enable_reranking and not CROSS_ENCODER_AVAILABLE:
            logger.warning("Re-ranking disabled: sentence-transformers not installed")
            self.enable_reranking = False
    
    def rerank_results(self, query: str, results: List[Dict[str, Any]], 
                      top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Re-rank results using cross-encoder.
        
        Args:
            query: User query
            results: List of retrieval results with 'text_content' field
            top_k: Return top-k after re-ranking (if None, return all)
            
        Returns:
            Re-ranked results sorted by relevance score
        """
        if not self.enable_reranking or not self.model:
            logger.debug("Re-ranking disabled, returning original results")
            return results
        
        if not results:
            return results
        
        try:
            # Extract text content from results
            texts = []
            for result in results:
                content = result.get('text_content', '')
                if isinstance(content, str):
                    # Truncate long texts to avoid token limits
                    texts.append(content[:512])
                else:
                    texts.append(str(content)[:512])
            
            # Create query-document pairs
            query_doc_pairs = [[query, text] for text in texts]
            
            # Get cross-encoder scores
            scores = self.model.predict(query_doc_pairs)
            
            # Add scores to results and sort
            for result, score in zip(results, scores):
                result['rerank_score'] = float(score)
            
            results.sort(key=lambda x: x.get('rerank_score', 0), reverse=True)
            
            logger.info(f"Re-ranked {len(results)} results, top score: {results[0].get('rerank_score', 0):.3f}")
            
            # Return top-k if specified
            if top_k:
                return results[:top_k]
            
            return results
            
        except Exception as e:
            logger.error(f"Re-ranking error: {e}. Returning original results.")
            return results
    
    def rerank_results_with_scores(self, query: str, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Re-rank and include detailed scoring breakdown.
        
        Args:
            query: User query
            results: List of retrieval results
            
        Returns:
            Results with both original and rerank scores for comparison
        """
        if not self.enable_reranking or not self.model:
            return results
        
        try:
            texts = [result.get('text_content', '')[:512] for result in results]
            query_doc_pairs = [[query, text] for text in texts]
            scores = self.model.predict(query_doc_pairs)
            
            # Store both original and rerank scores
            for result, score in zip(results, scores):
                original_score = result.get('score', result.get('hybrid_score', 0))
                result['original_score'] = original_score
                result['rerank_score'] = float(score)
                # Combined score: weighted average
                result['combined_score'] = 0.4 * original_score + 0.6 * float(score)
            
            # Sort by combined score
            results.sort(key=lambda x: x.get('combined_score', 0), reverse=True)
            
            logger.info(f"Re-ranked with combined scores. Top result: {results[0].get('combined_score', 0):.3f}")
            
            return results
            
        except Exception as e:
            logger.error(f"Re-ranking with scores error: {e}")
            return results


class SemanticRouter:
    """
    Routes queries to appropriate search strategy based on query characteristics.
    Helps optimize search for different question types.
    """
    
    def __init__(self, llm_client=None):
        """
        Initialize SemanticRouter.
        
        Args:
            llm_client: Optional LLM client for intelligent routing
        """
        self.llm_client = llm_client
    
    def route_query(self, query: str) -> str:
        """
        Determine optimal search strategy for query.
        
        Args:
            query: User query
            
        Returns:
            Route type: 'keyword' (FAQ/structured), 'semantic' (concept-based), or 'hybrid'
        """
        query_lower = query.lower()
        
        # FAQ/keyword indicators
        faq_keywords = ['what is', 'define', 'list', 'requirements', 'deadline', 
                       'cost', 'fee', 'when', 'where', 'who']
        
        if any(keyword in query_lower for keyword in faq_keywords):
            logger.debug(f"Query routed to KEYWORD search: {query[:50]}")
            return 'keyword'
        
        # Semantic/conceptual indicators
        semantic_keywords = ['how', 'why', 'explain', 'relationship', 'difference',
                           'compare', 'impact', 'benefit', 'process']
        
        if any(keyword in query_lower for keyword in semantic_keywords):
            logger.debug(f"Query routed to SEMANTIC search: {query[:50]}")
            return 'semantic'
        
        # Default to hybrid for complex queries
        logger.debug(f"Query routed to HYBRID search: {query[:50]}")
        return 'hybrid'
    
    def route_query_with_llm(self, query: str) -> Dict[str, Any]:
        """
        Use LLM to intelligently route and provide confidence.
        
        Args:
            query: User query
            
        Returns:
            Dict with 'route', 'confidence', 'reasoning'
        """
        if not self.llm_client:
            route = self.route_query(query)
            return {'route': route, 'confidence': 0.5, 'reasoning': 'Rule-based routing'}
        
        try:
            routing_prompt = f"""Analyze this question and determine if it's best answered with:
1. KEYWORD search (structured data, FAQs, specific facts)
2. SEMANTIC search (concepts, relationships, explanations)
3. HYBRID search (complex, needs both)

Question: "{query}"

Respond with ONLY: ROUTE: [keyword|semantic|hybrid], CONFIDENCE: [0.0-1.0]
No explanation needed."""

            response = self.llm_client.generate(
                messages=[
                    {'role': 'system', 'content': 'You are a query routing expert.'},
                    {'role': 'user', 'content': routing_prompt}
                ],
                temperature=0.3,
                max_tokens=50
            )
            
            # Parse response
            lines = response.strip().split('\n')
            route = 'hybrid'
            confidence = 0.5
            
            for line in lines:
                if 'ROUTE:' in line:
                    route_text = line.split('ROUTE:')[1].strip().lower()
                    if 'keyword' in route_text:
                        route = 'keyword'
                    elif 'semantic' in route_text:
                        route = 'semantic'
                
                if 'CONFIDENCE:' in line:
                    try:
                        confidence = float(line.split('CONFIDENCE:')[1].strip())
                    except ValueError:
                        pass
            
            logger.debug(f"LLM routed query to {route} with confidence {confidence:.2f}")
            
            return {
                'route': route,
                'confidence': confidence,
                'reasoning': response
            }
            
        except Exception as e:
            logger.warning(f"LLM routing failed: {e}. Using rule-based routing.")
            route = self.route_query(query)
            return {'route': route, 'confidence': 0.5, 'reasoning': 'Rule-based fallback'}
