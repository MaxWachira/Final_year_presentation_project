from __future__ import annotations
import logging
import re
from typing import Dict, Any, List, Optional
from datetime import datetime
import os
import sys

from app.extensions import db
from app.models.conversation import Conversation, Message
from app.retrieval.embedder import HybridEmbedder
from app.retrieval.retriever import HybridRetriever
from app.rag.context_builder import ContextBuilder
from app.rag.prompt_builder import PromptBuilder
from app.rag.query_expander import QueryExpander, QueryDeduplicator
from app.rag.reranker import ResultReranker, SemanticRouter
from app.llm.generator import LLMGenerator
from app.search.scraper import scrape_page

logger = logging.getLogger(__name__)

class HybridRAGPipeline:
    def __init__(
        self,
        embedder: Optional[HybridEmbedder] = None,
        retriever: Optional[HybridRetriever] = None,
        llm: Optional[LLMGenerator] = None,
        save_conversation: bool = True,
        max_context_length: int = 4000,  # Max chars sent to LLM
        enable_query_expansion: bool = True,
        enable_web_fallback: bool = True,
        web_search_threshold: float = 0.5,
        max_web_results: int = 3,
        enable_reranking: bool = True,  # Enable result re-ranking
        max_query_variations: int = 3  # Number of query variations
    ):
      
        self.embedder = embedder
        self.retriever = retriever
        self.llm = llm
        self.save_conversation = save_conversation
        self.max_context_length = max_context_length
        
        # Initialize sub-components if not provided
        self.context_builder = ContextBuilder(max_length=max_context_length)
        self.prompt_builder = PromptBuilder()
        
        # Initialize improvement components
        self.query_expander = QueryExpander(
            llm_client=llm,
            max_variations=max_query_variations,
            enable_expansion=enable_query_expansion
        ) if llm else None
        
        self.reranker = ResultReranker(
            enable_reranking=enable_reranking
        )
        
        self.semantic_router = SemanticRouter(llm_client=llm)
        self.query_deduplicator = QueryDeduplicator()
        self.enable_web_fallback = enable_web_fallback
        self.web_search_threshold = web_search_threshold
        self.max_web_results = max_web_results

    def process_query(
        self,
        query: str,
        user_id: int,
        conversation_id: Optional[int] = None,
        search_type: str = 'hybrid',  # 'hybrid', 'semantic', 'keyword'
        content_type: Optional[str] = None,  # 'image', 'document', or None (both)
        top_k: int = 5,
        stream: bool = False,
        max_history_turns: int = 5,  # Number of previous turns to include
        use_query_expansion: bool = True,  # Enable/disable for this query
        use_reranking: bool = True  # Enable/disable for this query
    ) -> Dict[str, Any]:
        start_time = datetime.utcnow()
        result = {
            'query': query,
            'response': '',
            'sources': [],
            'search_type': search_type,
            'content_type': content_type,
            'processing_time_ms': 0,
            'success': False,
            'error': None,
            'conversation_id': conversation_id
        }
        
        try:
            # -------------------------------------------------------------------------
            # Step 0: Retrieve Conversation History (if multi-turn enabled)
            # -------------------------------------------------------------------------
            conversation_history = []
            if conversation_id:
                conversation_history = self._get_conversation_history(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    max_turns=max_history_turns
                )
                logger.info(f"Retrieved {len(conversation_history)} history turns for conversation {conversation_id}")

            # -------------------------------------------------------------------------
            # Direction intent detection
            # -------------------------------------------------------------------------
            direction_metadata = self._detect_direction_intent(query)
            if direction_metadata:
                result['metadata'] = direction_metadata
                result['response'] = "Opening campus directions..."
                result['success'] = True
                return result
            
            # -------------------------------------------------------------------------
            # Step 1: Generate Query Embedding
            # -------------------------------------------------------------------------
            logger.info(f"Generating embedding for query: {query[:50]}...")
            query_embedding = self.embedder.generate_text_embedding(query)
            
            # -------------------------------------------------------------------------
            # Step 1.5: Query Expansion (NEW)
            # -------------------------------------------------------------------------
            queries_to_search = [query]  # Start with original query
            
            if use_query_expansion and self.query_expander:
                try:
                    queries_to_search = self.query_expander.expand_query(query)
                    logger.info(f"Expanded query into {len(queries_to_search)} variations")
                except Exception as e:
                    logger.warning(f"Query expansion failed: {e}. Using original query only.")
                    queries_to_search = [query]
            
            # -------------------------------------------------------------------------
            # Step 2: Retrieve Relevant Content (with query expansion)
            # -------------------------------------------------------------------------
            logger.info(f"Performing {search_type} search for user {user_id}")
            
            # Collect results from all query variations
            all_results_per_query = []
            
            for search_query in queries_to_search:
                logger.debug(f"Searching with query variation: {search_query[:50]}...")
                
                # Generate embedding for this query variation
                if search_query != query:
                    search_embedding = self.embedder.generate_text_embedding(search_query)
                else:
                    search_embedding = query_embedding
                
                if search_type == 'hybrid':
                    query_results = self.retriever.hybrid_search(
                        query=search_query,
                        query_embedding=search_embedding,
                        user_id=user_id,
                        content_type=content_type,
                        top_k=top_k,
                        fusion_method='rrf'
                    )
                elif search_type == 'semantic':
                    query_results = self.retriever.semantic_search(
                        query_embedding=search_embedding,
                        user_id=user_id,
                        content_type=content_type,
                        top_k=top_k
                    )
                elif search_type == 'keyword':
                    query_results = self.retriever.keyword_search(
                        query=search_query,
                        user_id=user_id,
                        content_type=content_type,
                        top_k=top_k
                    )
                else:
                    raise ValueError(f"Unknown search_type: {search_type}")
                
                all_results_per_query.append(query_results)
            
            # Deduplicate results from multiple query variations
            if use_query_expansion and len(queries_to_search) > 1:
                search_results = self.query_deduplicator.deduplicate_results(all_results_per_query)
            else:
                search_results = all_results_per_query[0] if all_results_per_query else []
            
            logger.info(f"Retrieved {len(search_results)} results")
            
            # -------------------------------------------------------------------------
            # Step 2.5: Re-rank Results (NEW)
            # -------------------------------------------------------------------------
            if use_reranking and self.reranker and search_results:
                try:
                    search_results = self.reranker.rerank_results(
                        query=query,
                        results=search_results,
                        top_k=top_k
                    )
                    logger.info(f"Re-ranked results, top score: {search_results[0].get('rerank_score', search_results[0].get('score', 0)):.3f}")
                except Exception as e:
                    logger.warning(f"Re-ranking failed: {e}. Using original ranking.")
                        # -------------------------------------------------------------------------
            # Step 2.7: Web Search Fallback (NEW)
            # -------------------------------------------------------------------------
            web_results = []
            used_web_search = False
            
            if self.enable_web_fallback and self._should_fallback_to_web(search_results, query):
                logger.info(f"🌐 Local results insufficient (max_score={self._get_max_score(search_results):.2f}). Triggering web search for: {query[:50]}...")
                try:
                    web_data = scrape_page(query=query, max_results=self.max_web_results)
                    web_results = web_data.get("sources", [])
                    used_web_search = True
                    logger.info(f"✅ Web search returned {len(web_results)} sources")
                except Exception as e:
                    logger.warning(f"⚠️ Web search failed: {e}. Continuing with local results only.")
            
            # -------------------------------------------------------------------------
            # Step 3: Build Context from Results (MODIFIED to include web)
            # -------------------------------------------------------------------------
            context = self.context_builder.build_context(
                results=search_results,
                web_results=web_results,  # NEW: Pass web results
                max_length=self.max_context_length
            )
            
            # -------------------------------------------------------------------------
            # Step 4: Build Prompt (with or without conversation history)
            # -------------------------------------------------------------------------
            if conversation_history:
                # Multi-turn mode: Include conversation history
                messages = self.prompt_builder.build_prompt_messages(
                    query=query,
                    context=context,
                    search_type=search_type
                )
                # Prepend conversation history for context awareness
                history_messages = [{'role': msg['role'], 'content': msg['content']} for msg in conversation_history]
                messages = history_messages + messages
                logger.info(f"📚 Multi-turn mode: Including {len(conversation_history)} history turns")
            else:
                # Single-turn mode: Standard prompt
                messages = self.prompt_builder.build_prompt_messages(
                    query=query,
                    context=context,
                    search_type=search_type
                )
                logger.info("💬 Single-turn mode: No conversation history")
            if stream:
                # Streaming response (for real-time chat)
                response_chunks = []
                for chunk in self.llm.generate_stream(messages):
                    response_chunks.append(chunk)
                response = ''.join(response_chunks)
            else:
                # Standard response
                response = self.llm.generate(messages)
            
            result.update({
                'response': response,
                'sources': self._format_sources(search_results, web_results),
                'metadata': {
                    'used_web_search': used_web_search,
                    'local_results_count': len(search_results),
                    'web_results_count': len(web_results),
                    'max_local_score': self._get_max_score(search_results)
                },
                'success': True
            })
            
            if self.save_conversation:
                self._save_conversation(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    query=query,
                    response=response,
                    sources=search_results
                )
            
        except Exception as e:
            logger.error(f"RAG pipeline error: {e}")
            result['error'] = str(e)
            result['response'] = "I apologize, but I encountered an error processing your request. Please try again."
        
        # Calculate processing time
        end_time = datetime.utcnow()
        result['processing_time_ms'] = int((end_time - start_time).total_seconds() * 1000)
        
        return result

    def _detect_direction_intent(self, query: str) -> Optional[Dict[str, str]]:
        if not query:
            return None

        direction_pattern = r'\b(route|directions?|navigate|navigation|how to get|how do i get|find (?:the )?(?:building|gate|library|hall|campus|location)|go to|get to|walk to)\b'
        if not re.search(direction_pattern, query, re.I):
            return None

        # First try explicit from/to patterns
        from_to_pattern = r'from\s+(.+?)\s+(?:to|towards?|into|until|on)\s+(.+)'
        match = re.search(from_to_pattern, query, re.I)
        if match:
            origin = match.group(1).strip(' "\'\n')
            destination = match.group(2).strip(' "\'\n')
            if origin and destination:
                return {
                    'type': 'campus_directions',
                    'origin': origin,
                    'destination': destination
                }

        # If only destination is given, default origin to Main Gate
        to_pattern = r'(?:to|towards?)\s+(.+?)(?:\?|\.|$)'
        match = re.search(to_pattern, query, re.I)
        if match:
            destination = match.group(1).strip(' "\'\n')
            if destination:
                return {
                    'type': 'campus_directions',
                    'origin': 'Main Gate',
                    'destination': destination
                }

        return None

    def _format_sources(self, local_results: List[Dict[str, Any]],web_results: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        sources = []
        
        for idx, result in enumerate(local_results, 1):
            content_type = result['content_type']
            metadata = result.get('metadata', {})
            
            source = {
                'index': idx,
                'type': content_type,
                'score': result.get('hybrid_score', result.get('score', 0)),
                'snippet': (result.get('text_content', '')[:200] + '...') if result.get('text_content') else None,
            }
            
            if content_type == 'document':
                doc = result.get('document')
                source['title'] = doc.original_filename if doc else 'Unknown Document'
                source['chunk_index'] = result['embedding'].chunk_index
                source['icon'] = '📄'
                
            elif content_type == 'image':
                img = result.get('image')
                source['title'] = img.original_filename if img else 'Unknown Image'
                source['url'] = img.url if img else metadata.get('url', '')
                source['icon'] = '🖼️'
            
            sources.append(source)
        if web_results:
            for idx, web in enumerate(web_results, 1):
                sources.append({
                    'index': len(local_results) + idx,
                    'type': 'web',
                    'title': web.get('title', 'Web Source'),
                    'url': web.get('url', ''),
                    'snippet': (web.get('content', '')[:200] + '...'),
                    'score': 1.0,  # Web results don't have similarity scores
                    'icon': '🌐'
            })  
        return sources

    def _get_conversation_history(
        self,
        conversation_id: int,
        user_id: int,
        max_turns: int = 5
    ) -> List[Dict[str, str]]:
        try:
            # Verify conversation belongs to user
            conversation = Conversation.query.filter_by(
                id=conversation_id,
                user_id=user_id
            ).first()
            
            if not conversation:
                logger.warning(f"Conversation {conversation_id} not found or doesn't belong to user {user_id}")
                return []
            
            # Retrieve messages, limit to most recent turns
            messages = Message.query.filter_by(
                conversation_id=conversation_id
            ).order_by(
                Message.created_at.desc()
            ).limit(max_turns * 2).all()  # *2 because each turn has user + assistant
            
            # Reverse to chronological order (oldest to newest)
            messages = list(reversed(messages))
            
            # Convert to LLM message format
            history = [
                {
                    'role': msg.role,
                    'content': msg.content
                }
                for msg in messages
            ]
            
            logger.info(f"✅ Retrieved {len(history)} messages from conversation history")
            return history
            
        except Exception as e:
            logger.error(f"❌ Error retrieving conversation history: {e}")
            return []

    def _save_conversation(
        self,
        user_id: int,
        conversation_id: Optional[int],
        query: str,
        response: str,
        sources: List[Dict[str, Any]]
    ):
        """Save conversation turn to database."""
        try:
            if conversation_id:
                # Continue existing conversation
                conversation = Conversation.query.get(conversation_id)
                if not conversation or conversation.user_id != user_id:
                    conversation = Conversation(user_id=user_id, title=query[:50])
                    db.session.add(conversation)
                    db.session.flush()
            else:
                # Start new conversation
                conversation = Conversation(user_id=user_id, title=query[:50])
                db.session.add(conversation)
                db.session.flush()
            
            # Create user message
            user_msg = Message(
                conversation_id=conversation.id,
                role='user',
                content=query
            )
            db.session.add(user_msg)
            
            # Create assistant message
            assistant_msg = Message(
                conversation_id=conversation.id,
                role='assistant',
                content=response,
                metadata={
                    'sources_count': len(sources),
                    'search_type': 'hybrid'
                }
            )
            db.session.add(assistant_msg)
            
            db.session.commit()
            
        except Exception as e:
            logger.error(f"Failed to save conversation: {e}")
            db.session.rollback()

    def chat(
        self,
        query: str,
        user_id: int,
        conversation_id: Optional[int] = None,
        **kwargs
    ) -> Dict[str, Any]:
        return self.process_query(
            query=query,
            user_id=user_id,
            conversation_id=conversation_id,
            search_type='hybrid',
            content_type=None,
            top_k=5,
            stream=False,
            **kwargs
        )