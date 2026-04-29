# app/upload/api.py
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from datetime import datetime, timedelta
import logging
import os
from app.extensions import db
from app.models.image import Image
from app.models.document import Document
from app.models.embedding import Embedding
from app.models.user import User
from app.upload.uploader import FileUploader
from app.retrieval.embedder import HybridEmbedder
from app.retrieval.document_processor import DocumentProcessor

logger = logging.getLogger(__name__)

api = Blueprint('upload_api', __name__, url_prefix='/api/upload')

_uploader = None

def get_uploader():
    """Lazy-load FileUploader with required dependencies."""
    global _uploader
    if _uploader is None:
        try:
            embedder = current_app.extensions['embedder']
            processor = DocumentProcessor(
                chunk_size=current_app.config.get('CHUNK_SIZE', 500),
                chunk_overlap=current_app.config.get('CHUNK_OVERLAP', 50)
            )
            process_async = current_app.config.get('UPLOAD_PROCESS_ASYNC', True)
            _uploader = FileUploader(
                embedder=embedder,
                document_processor=processor,
                process_async=process_async
            )
            logger.info("FileUploader initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize FileUploader: {e}", exc_info=True)
            raise
    return _uploader


@api.route('/upload', methods=['POST'])
@login_required
def upload_file():
    """Unified upload endpoint with metadata support."""
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file part in request'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No selected file'}), 400
    
    try:
        uploader = get_uploader()
        result = uploader.handle_upload(file, user_id=current_user.id)
        logger.info(f"📥 uploader.handle_upload() returned: success={result.get('success')}, processing={result.get('processing')}")
        if not result.get('success'):
            logger.error(f"Upload failed: {result.get('error', 'Unknown error')}")
            return jsonify(result), 400

        response_data = {
            'success': True,
            'data': {
                'id': result.get('image', {}).get('id') or result.get('document', {}).get('id'),
                'content_type': 'image' if 'image' in result else 'document',
                'status': result.get('image', {}).get('status') or result.get('document', {}).get('status'),
                'filename': result.get('image', {}).get('original_filename') or result.get('document', {}).get('original_filename'),
                'url': result.get('image', {}).get('url'),
                'processing': result.get('processing', 'sync'),
                'embedding_generated': result.get('embedding_generated', False),
                'num_chunks': result.get('document', {}).get('num_chunks'),
            },
            'message': result.get('message', 'Upload successful')
        }
        
        # ✅ FIX: Save metadata from form if provided (for images)
        if 'image' in result and result['image'].get('id'):
            image = Image.query.get(result['image']['id'])
            if image:
                description = request.form.get('description', '').strip()
                tags = request.form.get('tags', '').strip()
                if description:
                    image.description = description
                if tags:
                    image.tags = tags
                db.session.commit()
                response_data['data']['description'] = description
                response_data['data']['tags'] = tags.split(',') if tags else []
        if response_data['data'].get('processing') == 'async':
            logger.info(f"🔄 Async processing triggered for {response_data['data']['content_type']} ID {response_data['data']['id']}")  # ← ADD THIS
            logger.info(f"📋 Frontend should now poll: /api/upload/status/{response_data['data']['id']}?type={response_data['data']['content_type']}")  # ← ADD THIS
    
        status_code = 202 if response_data['data'].get('processing') == 'async' else 200
        return jsonify(response_data), status_code
        
    except Exception as e:
        logger.error(f"Upload endpoint error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Internal server error'}), 500


@api.route('/upload/status/<int:item_id>', methods=['GET'])
@login_required
def check_upload_status(item_id):
    """Check processing status for an image or document."""
    content_type = request.args.get('type')
    
    try:
        item = None
        detected_type = None
        
        if content_type != 'document':
            item = Image.query.filter_by(id=item_id, user_id=current_user.id).first()
            if item:
                detected_type = 'image'
        
        if not item and content_type != 'image':
            item = Document.query.filter_by(id=item_id, user_id=current_user.id).first()
            if item:
                detected_type = 'document'
        
        if not item:
            return jsonify({'error': 'Item not found'}), 404
        
        embedding_count = Embedding.query.filter(
            (Embedding.content_type == detected_type) & 
            (getattr(Embedding, f'{detected_type}_id') == item_id)
        ).count()
        
        # ✅ FIX: Return consistent structure matching JS expectations
        return jsonify({
            'success': True,
            'data': {
                'id': item.id,
                'content_type': detected_type,
                'status': item.status,
                'error_message': getattr(item, 'error_message', None),
                'embedding_count': embedding_count,
                'num_chunks': getattr(item, 'num_chunks', None),
                'progress_percent': _calculate_progress(item, embedding_count),
                'uploaded_at': item.uploaded_at.isoformat() if hasattr(item, 'uploaded_at') and item.uploaded_at else None,
                'processed_at': item.processed_at.isoformat() if hasattr(item, 'processed_at') and item.processed_at else None,
                **(item.to_dict() if hasattr(item, 'to_dict') else {})
            }
        })
        
    except Exception as e:
        logger.error(f"Status check error for item {item_id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to check status'}), 500


@api.route('/admin/stats', methods=['GET'])
@login_required
def admin_stats():
    """Admin-only endpoint for upload analytics."""
    if current_user.role != 'admin':
        return jsonify({'error': 'Unauthorized'}), 403
    
    try:
        now = datetime.utcnow()
        today = now.date()  
        stats = {
            'users': {
                'total': User.query.count(),
                'active_today': User.query.filter(User.last_seen >= today).count() if hasattr(User, 'last_seen') else 0
            },
            'images': {
                'total': Image.query.count(),
                'today': Image.query.filter(Image.uploaded_at >= today).count(),
                'by_status': {
                    status: Image.query.filter_by(status=status).count()
                    for status in ['pending', 'processing', 'completed', 'failed', 'embedding_failed']
                }
            },
            'documents': {
                'total': Document.query.count(),
                'today': Document.query.filter(Document.uploaded_at >= today).count(),
                'by_status': {
                    status: Document.query.filter_by(status=status).count()
                    for status in ['pending', 'processing', 'completed', 'failed']
                }
            },
            'embeddings': {
                'total': Embedding.query.count(),
                'images': Embedding.query.filter_by(content_type='image').count(),
                'documents': Embedding.query.filter_by(content_type='document').count()
            },
            'storage': {
                'cloudinary_images': Image.query.filter_by(storage_type='cloudinary').count(),
                'local_images': Image.query.filter_by(storage_type='local').count(),
                'local_documents': Document.query.count()
            }
        }
        
        return jsonify({'success': True, 'data': stats})
        
    except Exception as e:
        logger.error(f"Admin stats error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to load analytics'}), 500


def _calculate_progress(item, embedding_count: int) -> int:
    """Calculate upload/processing progress percentage."""
    if item.status == 'completed':
        return 100
    if item.status == 'failed':
        return 0
    if item.status == 'pending':
        return 10  # Just started
    
    # For documents: estimate progress by chunks
    if hasattr(item, 'num_chunks') and item.num_chunks and item.num_chunks > 0:
        return min(95, int((embedding_count / item.num_chunks) * 100))
    return 50