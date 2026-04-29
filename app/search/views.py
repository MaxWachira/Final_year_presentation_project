from flask import render_template,Blueprint,request,jsonify,current_app,abort
from flask_login import login_required,current_user
from app.models.conversation import Conversation
from app.llm.generator import LLMGenerator
import json
from app.retrieval.retriever import HybridRetriever

views_bp = Blueprint('search_views', __name__)

@views_bp.route('/')
@login_required
def chat_page():
    return render_template('chat.html')

@views_bp.route('/conversation/<int:conversation_id>')
@login_required
def conversation_page(conversation_id):
    conversation = Conversation.query.filter_by(
        id=conversation_id,
        user_id=current_user.id
    ).first()
    
    if not conversation:
        abort(404)
    return render_template('chat.html', conversation_id=conversation_id)

@views_bp.route('/generate-study-guide', methods=['POST'])
@login_required
def generate_study_guide():
    try:
        data = request.get_json()
        query = data.get('query')
        
        if not query:
            return jsonify({'error': 'No search query provided'}), 400

        # 1. Initialize Retriever (No embedder needed for keyword_search)
        retriever = HybridRetriever(embedder=None, top_k=3)
        results = retriever.keyword_search(
            query=query,
            user_id=current_user.id,
            top_k=3 
        )
        
        if not results:
            return jsonify({'error': 'No information found to study. Try uploading documents first.'}), 404

        # 3. Extract Text Content from Results
        # Your retriever returns dicts with 'text_content' key
        context_chunks = [res.get('text_content', '') for res in results if res.get('text_content')]
        context_text = "\n---\n".join(context_chunks)

        if not context_text.strip():
            return jsonify({'error': 'Found results but no text content.'}), 404

        # 4. Generate Study Guide
        generator = LLMGenerator()
        study_data = generator.generate_study_guide(context_text)

        return jsonify({'success': True, 'data': json.loads(study_data)})

    except Exception as e:
        # 🆕 LOG ERROR FOR DEBUGGING
        current_app.logger.error(f"Study Guide Generation Failed: {str(e)}")
        return jsonify({'error': 'Failed to generate study guide. Server error.'}), 500
    
