from flask import Blueprint, request, jsonify, stream_with_context, Response, current_app
from flask_login import login_required, current_user
import json
import logging

from app.rag.pipeline import HybridRAGPipeline
from app.retrieval.embedder import HybridEmbedder
from app.retrieval.retriever import HybridRetriever
from app.llm.generator import LLMGenerator
from app.llm.streaming import stream_llm_response, create_sse_response
from app.search.scraper import scrape_page

logger = logging.getLogger(__name__)

api = Blueprint('search_api', __name__)

# Global pipeline instance (lazy-loaded)
_pipeline_instance = None

def get_pipeline():
    """Lazy load the RAG pipeline with dependencies"""
    global _pipeline_instance
    if _pipeline_instance is None:
        embedder = HybridEmbedder()
        retriever = HybridRetriever(
            embedder=embedder,
            alpha=current_app.config.get('HYBRID_SEARCH_ALPHA', 0.7)
        )
        llm = LLMGenerator()
        
        _pipeline_instance = HybridRAGPipeline(
            embedder=embedder,
            retriever=retriever,
            llm=llm,
            save_conversation=True
        )
    return _pipeline_instance


def _format_web_sources(web_data):
    sources = []
    for item in web_data.get('sources', []):
        sources.append({
            'type': item.get('type', 'source'),
            'title': item.get('title', 'Web Result'),
            'url': item.get('url', ''),
            'snippet': (item.get('content', '')[:200] + '...') if item.get('content') else None,
            'content': item.get('content', ''),
        })
    return sources

@api.route('/chat', methods=['POST'])
@login_required
def chat():
    """Standard chat endpoint - returns full response as JSON"""
    data = request.get_json()
    
    query = data.get('query')
    if not query or not query.strip():
        return jsonify({'success': False, 'error': 'Query is required'}), 400
    
    conversation_id = data.get('conversation_id')
    search_type = data.get('search_type', 'hybrid')
    content_type = data.get('content_type')
    top_k = data.get('top_k', 5)
    
    # New improvement parameters
    use_query_expansion = data.get('use_query_expansion', True)
    use_reranking = data.get('use_reranking', True)
    
    try:
        pipeline = get_pipeline()
        
        result = pipeline.process_query(
            query=query,
            user_id=current_user.id,
            conversation_id=conversation_id,
            search_type=search_type,
            content_type=content_type,
            top_k=top_k,
            stream=False,  # ← Standard mode
            use_query_expansion=use_query_expansion,
            use_reranking=use_reranking
        )

        # If the RAG pipeline did not return any sources, fallback to web scraping
        if result.get('success') and not result.get('sources') and not result.get('metadata', {}).get('type') == 'campus_directions':
            web_data = scrape_page(query)
            result['sources'] = _format_web_sources(web_data)
            result['response'] = web_data.get('answer') or 'I could not find relevant documents, but here is a web search summary.'
            result['metadata'] = {'fallback': 'web_search'}

        status_code = 200 if result.get('success') else 500
        return jsonify(result), status_code
        
    except Exception as e:
        logger.error(f"Chat error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@api.route('/chat/stream', methods=['POST'])
@login_required
def chat_stream():

    data = request.get_json()
    
    query = data.get('query')
    if not query or not query.strip():
        return jsonify({'success': False, 'error': 'Query is required'}), 400
    
    # Optional parameters
    conversation_id = data.get('conversation_id')
    search_type = data.get('search_type', 'hybrid')
    content_type = data.get('content_type')
    top_k = data.get('top_k', 5)
    
    try:
        pipeline = get_pipeline()

        metadata = pipeline._detect_direction_intent(query)
        if metadata:
            def generate_stream():
                yield f"event: metadata\ndata: {json.dumps(metadata)}\n\n"

            return Response(
                stream_with_context(generate_stream()),
                mimetype="text/event-stream",
                headers={
                    "X-Accel-Buffering": "no",
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                }
            )
        
        query_embedding = pipeline.embedder.generate_text_embedding(query)   
        search_results = pipeline.retriever.hybrid_search(
            query=query,
            query_embedding=query_embedding,
            user_id=current_user.id,
            content_type=content_type,
            top_k=top_k,
            fusion_method='rrf'
        )
        
        # Format context and sources
        context = pipeline.context_builder.build_context(search_results)
        sources = pipeline._format_sources(search_results)

        if not context.strip():
            web_data = scrape_page(query)
            web_sources = _format_web_sources(web_data)

            def generate_stream():
                yield f"event: sources\ndata: {json.dumps({'sources': web_sources})}\n\n"
                answer_text = web_data.get('answer') or 'I could not find relevant documents, but here is a web search summary.'
                for line in answer_text.split('\n'):
                    yield f"data: {line}\n"
                yield "\n"

            return Response(
                stream_with_context(generate_stream()),
                mimetype="text/event-stream",
                headers={
                    "X-Accel-Buffering": "no",
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                }
            )

        prompt = pipeline.prompt_builder.build_prompt(
            query=query,
            context=context,
            search_type=search_type
        )
        messages = pipeline.prompt_builder.build_prompt_messages(
            query=query,
            context=context,
            search_type=search_type
        )
        def generate_stream():
            # Send sources first (so frontend can show them immediately)
            yield f"event: sources\ndata: {json.dumps({'sources': sources})}\n\n"
            
            # Stream tokens from LLM
            for chunk in stream_llm_response(
                messages=messages,
                generator=pipeline.llm,
                temperature=0.7,
                max_tokens=1024
            ):
                yield chunk
            
            # Save conversation after streaming completes (async)
            if pipeline.save_conversation:
                try:
                    # Note: This runs after streaming; consider background task for production
                    pipeline._save_conversation(
                        user_id=current_user.id,
                        conversation_id=conversation_id,
                        query=query,
                        response="",  # Full response would need to be accumulated
                        sources=search_results
                    )
                except Exception as e:
                    logger.error(f"Failed to save conversation: {e}")
        
        return Response(
            stream_with_context(generate_stream()),
            mimetype="text/event-stream",
            headers={
                "X-Accel-Buffering": "no",  # Disable Nginx buffering
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            }
        )
        
    except Exception as e:
        logger.error(f"Streaming chat error: {e}")
        # Return error as SSE event
        error_payload = f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
        return Response(error_payload, mimetype="text/event-stream", status=500)

@api.route('/search', methods=['POST'])
@login_required
def search_only():
    """Search only (no LLM) - useful for debugging retrieval"""
    data = request.get_json()
    query = data.get('query')
    
    if not query:
        return jsonify({'error': 'Query required'}), 400
        
    try:
        pipeline = get_pipeline()
        embedder = pipeline.embedder
        query_embedding = embedder.generate_text_embedding(query)
        
        results = pipeline.retriever.hybrid_search(
            query=query,
            query_embedding=query_embedding,
            user_id=current_user.id,
            top_k=10
        )
        
        if not results:
            web_data = scrape_page(query)
            sources = _format_web_sources(web_data)
            return jsonify({'success': True, 'sources': sources, 'fallback': 'web_search'})

        sources = pipeline._format_sources(results)    
        return jsonify({'success': True, 'sources': sources})  
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

