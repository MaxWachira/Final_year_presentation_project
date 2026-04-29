from __future__ import annotations
import logging
from typing import List, Dict, Any, Optional
import numpy as np
from rank_bm25 import BM25Okapi

from app.extensions import db
from app.models.embedding import Embedding
from app.models.document import Document
from app.models.image import Image

logger = logging.getLogger(__name__)

class HybridRetriever:

    def __init__( self,embedder: Optional[Any] = None,alpha: float = 0.7,  top_k: int = 10, rrf_k: int = 60  ):
     
        self.embedder = embedder
        self.alpha = alpha
        self.default_top_k = top_k
        self.rrf_k = rrf_k
        
        self._bm25_index: Optional[BM25Okapi] = None
        self._bm25_corpus: List[List[str]] = []
        self._bm25_embeddings_map: Dict[int, Embedding] = {}

    def _cosine_similarity(self, query_vec: List[float], doc_vecs: List[List[float]]) -> np.ndarray:
        """Calculate cosine similarity between query and document vectors."""
        if not doc_vecs:
            return np.array([])
    
        query = np.array(query_vec)
        docs = np.array(doc_vecs)
        query_norm = np.linalg.norm(query)
        docs_norm = np.linalg.norm(docs, axis=1)

        query_norm = query_norm if query_norm > 0 else 1e-10
        docs_norm = np.where(docs_norm > 0, docs_norm, 1e-10)
        similarities = np.dot(docs, query) / (docs_norm * query_norm)
        return similarities

    def semantic_search(self, query_embedding: List[float],user_id: int,content_type: Optional[str] = None,top_k: Optional[int] = None  ) -> List[Dict[str, Any]]:   
        top_k = top_k or self.default_top_k

        query = db.session.query(Embedding).filter(
            Embedding.user_id == user_id
        )
        
        if content_type:
            query = query.filter(Embedding.content_type == content_type)
        query = query.order_by(Embedding.vector.cosine_distance(query_embedding))
        query = query.limit(top_k * 2)   
        embeddings = query.all()    
        if not embeddings:
            return []
        
        query_embedding_array = np.array(query_embedding, dtype=float)
        # Calculate actual cosine similarity scores
        results = []
        for emb in embeddings:
            emb_vector = np.array(emb.vector, dtype=float)
            similarity = float(self._cosine_similarity(query_embedding_array, [emb_vector])[0])
            score = (similarity + 1) / 2
            
            results.append({
                'embedding': emb,
                'score': score,
                'content_type': emb.content_type,
                'text_content': emb.text_content,
                'metadata': emb.extra_metadata or {},
                'image': emb.image,
                'document': emb.document
            })
        
        results.sort(key=lambda x: x['score'], reverse=True)
        
        return results[:top_k]

    def keyword_search(  self,  query: str,user_id: int,  content_type: Optional[str] = None,   top_k: Optional[int] = None   ) -> List[Dict[str, Any]]:
        top_k = top_k or self.default_top_k
        
        # BM25 only works on text content, so filter to documents with text
        query_db = db.session.query(Embedding).filter(
            Embedding.user_id == user_id,
            Embedding.text_content.isnot(None),
            Embedding.text_content != ''
        )
        
        if content_type:
            query_db = query_db.filter(Embedding.content_type == content_type)     
        embeddings = query_db.all()    
        if not embeddings:
            return []
        
        # Prepare corpus for BM25: tokenize text_content
        corpus = []
        valid_embeddings = []
        
        for emb in embeddings:
            if emb.text_content and emb.text_content.strip():
                # Simple tokenization: split on whitespace, lowercase
                tokens = emb.text_content.lower().split()
                if tokens:
                    corpus.append(tokens)
                    valid_embeddings.append(emb)
        
        if not corpus:
            return []
        
        # Initialize BM25
        bm25 = BM25Okapi(corpus)   
        # Tokenize query
        query_tokens = query.lower().split()    
        # Get BM25 scores
        scores = bm25.get_scores(query_tokens)
        
        # Filter and sort results
        results = []
        for emb, score in zip(valid_embeddings, scores):
            if score > 0: 
                results.append({
                    'embedding': emb,
                    'score': float(score),
                    'content_type': emb.content_type,
                    'text_content': emb.text_content,
                    'metadata': emb.extra_metadata or {},
                    'image': emb.image,
                    'document': emb.document
                })
        
        # Sort by BM25 score (descending)
        results.sort(key=lambda x: x['score'], reverse=True)
        
        return results[:top_k]

    def hybrid_search(
        self,
        query: str,
        user_id: int,
        query_embedding: Optional[List[float]] = None,
        content_type: Optional[str] = None,
        top_k: Optional[int] = None,
        fusion_method: str = 'rrf'  
    ) -> List[Dict[str, Any]]:

        top_k = top_k or self.default_top_k

        if query_embedding is None:
            if self.embedder is None:
                raise ValueError("Either provide query_embedding or initialize HybridRetriever with an embedder")
            query_embedding = self.embedder.generate_text_embedding(query)
        
        # Get results from both search methods
        # Fetch more results from each to ensure good coverage for fusion
        fetch_k = min(top_k * 3, 50)
        
        semantic_results = self.semantic_search(
            query_embedding=query_embedding,
            user_id=user_id,
            content_type=content_type,
            top_k=fetch_k
        )
        
        keyword_results = self.keyword_search(
            query=query,
            user_id=user_id,
            content_type=content_type,
            top_k=fetch_k
        )
        if fusion_method == 'weighted':
            return self._weighted_fusion(
                semantic_results=semantic_results,
                keyword_results=keyword_results,
                top_k=top_k
            )
        else:  # Default to RRF
            return self._rrf_fusion(
                semantic_results=semantic_results,
                keyword_results=keyword_results,
                top_k=top_k
            )

    def _weighted_fusion(self,semantic_results: List[Dict],keyword_results: List[Dict],top_k: int ) -> List[Dict[str, Any]]:
        sem_map = {r['embedding'].id: r['score'] for r in semantic_results}
        key_map = {r['embedding'].id: r['score'] for r in keyword_results}
        
        # Combine all unique results
        all_results = {}
        for r in semantic_results + keyword_results:
            emb_id = r['embedding'].id
            if emb_id not in all_results:
                all_results[emb_id] = r.copy()
                all_results[emb_id]['semantic_score'] = 0.0
                all_results[emb_id]['keyword_score'] = 0.0
        
        # Calculate hybrid scores
        for emb_id, result in all_results.items():
            sem_score = sem_map.get(emb_id, 0.0)
            key_score = key_map.get(emb_id, 0.0)
            if key_score > 1.0:
                # Simple sigmoid normalization for BM25
                import math
                key_score = 1 / (1 + math.exp(-key_score / 10))
            
            # Weighted combination
            hybrid_score = (self.alpha * sem_score + (1 - self.alpha) * key_score)
            
            result['hybrid_score'] = hybrid_score
            result['semantic_score'] = sem_score
            result['keyword_score'] = key_score
        sorted_results = sorted(
            all_results.values(), 
            key=lambda x: x['hybrid_score'], 
            reverse=True
        )
        
        return sorted_results[:top_k]
    def _rrf_fusion(self,semantic_results: List[Dict],keyword_results: List[Dict],top_k: int ) -> List[Dict[str, Any]]:     
        # Create rank maps by embedding ID
        sem_rank = {r['embedding'].id: idx + 1 for idx, r in enumerate(semantic_results)}
        key_rank = {r['embedding'].id: idx + 1 for idx, r in enumerate(keyword_results)}
        
        all_ids = set(sem_rank.keys()) | set(key_rank.keys())
        
        rrf_scores = {}
        result_map = {}
        
        # Build result lookup (use semantic results as base, supplement with keyword)
        for r in semantic_results + keyword_results:
            emb_id = r['embedding'].id
            if emb_id not in result_map:
                result_map[emb_id] = r.copy()
        for emb_id in all_ids:
            sem_r = sem_rank.get(emb_id, float('inf'))
            key_r = key_rank.get(emb_id, float('inf'))
            
            # RRF formula: score = 1/(k + rank_sem) + 1/(k + rank_key)
            score = 0.0
            if sem_r != float('inf'):
                score += 1 / (self.rrf_k + sem_r)
            if key_r != float('inf'):
                score += 1 / (self.rrf_k + key_r)
            
            rrf_scores[emb_id] = score
        
        # Attach RRF scores to results
        for emb_id, result in result_map.items():
            result['hybrid_score'] = rrf_scores.get(emb_id, 0.0)
            result['semantic_rank'] = sem_rank.get(emb_id)
            result['keyword_rank'] = key_rank.get(emb_id)
        sorted_results = sorted(
            result_map.values(),
            key=lambda x: x['hybrid_score'],
            reverse=True
        )
        
        return sorted_results[:top_k]
    def format_results_for_llm(self, results: List[Dict[str, Any]]) -> str:
        if not results:
            return "No relevant documents or images found."
        
        context_parts = []
        
        for idx, result in enumerate(results, 1):
            content_type = result['content_type']
            metadata = result.get('metadata', {})
            
            if content_type == 'document':
                text = result.get('text_content', '')[:500]  # Truncate for context
                doc = result.get('document')
                doc_name = doc.original_filename if doc else "Unknown Document"
                
                context_parts.append(
                    f"[Document {idx}] {doc_name} (chunk {result['embedding'].chunk_index}):\n{text}\n"
                )       
            elif content_type == 'image':
                img = result.get('image')
                img_name = img.original_filename if img else "Unknown Image"
                description = metadata.get('description', 'No description')            
                context_parts.append(
                    f"[Image {idx}] {img_name}:\nDescription: {description}\n"
                )       
        return "\n---\n".join(context_parts)
    
        # ... (Keep all your existing code above exactly as it is) ...

    def get_context(self, query: str, user_id: int, top_k: int = 3) -> str:
        try:
            # 1. Run Hybrid Search
            # Note: We assume self.embedder is initialized in __init__
            results = self.hybrid_search(
                query=query,
                user_id=user_id,
                top_k=top_k
            )
            
            # 2. Check if results are empty
            if not results:
                logger.warning(f"⚠️ No documents found for query: '{query}'")
                return "[NO_DOCUMENTS_FOUND]"
            
            # 3. Format results for the LLM
            formatted_context = self.format_results_for_llm(results)
            
            logger.info(f"✅ Retrieved {len(results)} chunks for query: '{query}'")
            return formatted_context
            
        except Exception as e:
            logger.error(f"❌ Error in get_context: {str(e)}")
            # Fallback: Return marker so the LLM switches to internal knowledge mode
            return "[NO_DOCUMENTS_FOUND]"