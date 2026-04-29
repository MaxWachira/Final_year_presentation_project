
from __future__ import annotations
import logging
import signal
import sys
import atexit
import traceback
from typing import Optional, Dict, Any, Callable
from concurrent.futures import ThreadPoolExecutor, Future
from flask import current_app
from app.extensions import db
from app.models.document import Document
from app.models.embedding import Embedding

logger = logging.getLogger(__name__)


class TaskRunner:
    _executor: Optional[ThreadPoolExecutor] = None
    _tasks: Dict[str, Future] = {} 
    _initialized: bool = False
    _app: Optional[Any] = None
    
    @classmethod
    def init_app(cls, app): 
        if cls._initialized:
            logger.warning("TaskRunner already initialized, skipping")
            return 
        cls._app = app  # Store app reference for background tasks
        max_workers = app.config.get('TASK_MAX_WORKERS', 4)
        cls._executor = ThreadPoolExecutor(max_workers=max_workers)
        cls._initialized = True
        logger.info(f"TaskRunner initialized with {max_workers} workers")
        @atexit.register
        def shutdown_executor():
            if cls._executor:
                logger.info("Shutting down TaskRunner executor...")
                cls._executor.shutdown(wait=True, cancel_futures=False)
                cls._executor = None
                cls._initialized = False
                logger.info("TaskRunner executor shutdown complete")

        def handle_shutdown(signum, frame):
            logger.info(f"Received signal {signum}, shutting down TaskRunner...")
            cls.shutdown()
            sys.exit(0)
        
        signal.signal(signal.SIGINT, handle_shutdown)   # Ctrl+C
        signal.signal(signal.SIGTERM, handle_shutdown)
        


    @classmethod
    def shutdown(cls):
        """Explicit shutdown method."""
        if cls._executor:
            logger.info("Shutting down TaskRunner executor...")
            cls._executor.shutdown(wait=True, cancel_futures=False)
            cls._executor = None
            cls._initialized = False
            logger.info("TaskRunner executor shutdown complete")
    @classmethod
    def submit(cls, task_func: Callable, *args, task_id: Optional[str] = None, **kwargs) -> str:
        if cls._executor is None or not cls._initialized:
            raise RuntimeError("TaskRunner not initialized. Call init_app() first.")
        tid = task_id or f"task_{id(task_func)}_{len(cls._tasks)}"

        def wrapped_task():
            with cls._app.app_context():
                try:
                    return task_func(*args, **kwargs)
                except Exception as e:
                    logger.error(f"Task {tid} failed: {e}", exc_info=True)
                    raise
                finally:
                    db.session.remove()
        
        # Submit to thread pool
        future = cls._executor.submit(wrapped_task)
        cls._tasks[tid] = future
        logger.info(f"Task {tid} submitted to background executor")
        
        return tid

    @classmethod
    def get_task_status(cls, task_id: str) -> Dict[str, Any]:
        """Get the status of a submitted task."""
        future = cls._tasks.get(task_id)
        if not future:
            return {'status': 'unknown', 'message': 'Task ID not found'}
        
        if future.running():
            return {'status': 'processing', 'message': 'Task is running'}
        elif future.done():
            if future.exception():
                exc = future.exception()
                return {
                    'status': 'failed',
                    'message': str(future.exception()),
                    'traceback': traceback.format_exception(type(future.exception()), future.exception(), future.exception().__traceback__)
                }
            return {'status': 'completed', 'message': 'Task completed successfully', 'result': future.result()}
        else:
            return {'status': 'pending', 'message': 'Task queued, waiting for worker'}

    @classmethod
    def cleanup_finished_tasks(cls):
        """Remove completed/failed tasks from tracking dict to free memory."""
        finished = [tid for tid, future in cls._tasks.items() if future.done()]
        for tid in finished:
            del cls._tasks[tid]
        if finished:
            logger.debug(f"Cleaned up {len(finished)} finished tasks")
def _process_document_embeddings(
    document_id: int,
    embedder_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    from app.retrieval.embedder import HybridEmbedder
    from app.retrieval.document_processor import DocumentProcessor
    
    logger.info(f"Starting background processing for document {document_id}")
    
    try:
        logger.info(f"📄 Fetching document {document_id} from DB...")
        document = Document.query.get(document_id)
        if not document:
            raise ValueError(f"Document {document_id} not found")
        logger.info(f"🔄 Updating document status to 'processing'...")
        document.status = 'processing'
        db.session.commit()
        logger.info("✅ Status updated")

        logger.info(f"📝 Processing document file: {document.file_path}")
        embedder = HybridEmbedder(text_provider=embedder_config.get('text_provider') if embedder_config else None)
        processor = DocumentProcessor()
        
        # Process the document into chunks
        chunks = processor.process_document(document.file_path)
        logger.info(f"Document {document_id}: Split into {len(chunks)} chunks")
        
        if not chunks:
            document.status = 'completed'
            document.num_chunks = 0
            db.session.commit()
            return {'num_chunks': 0, 'message': 'Document empty, nothing to embed'}
        
        # Generate embeddings for all chunks (batch operation)
        chunk_texts = [chunk['text'] for chunk in chunks]
        vectors = embedder.generate_text_embeddings(chunk_texts)
        logger.info(f"Document {document_id}: Generated {len(vectors)} embeddings")
        
        # Create Embedding records
        embeddings = []
        for chunk, vector in zip(chunks, vectors):
            emb = Embedding(
                user_id=document.user_id,
                content_type='document',
                document_id=document.id,
                vector=vector,
                text_content=chunk['text'],
                chunk_index=chunk['chunk_index'],
                extra_metadata={
                    'start_char': chunk.get('start_char'),
                    'end_char': chunk.get('end_char'),
                    'file_path': document.file_path
                }
            )
            embeddings.append(emb)
        
        # Bulk save embeddings
        db.session.bulk_save_objects(embeddings)
        
        # Update document status
        document.status = 'completed'
        document.num_chunks = len(chunks)
        db.session.commit()
        
        logger.info(f"✅ Document {document_id} processing complete: {len(chunks)} chunks, {len(vectors)} embeddings")
        
        return {
            'success': True,
            'document_id': document_id,
            'num_chunks': len(chunks),
            'num_embeddings': len(vectors)
        }
        
    except Exception as e:
        # Mark document as failed in DB
        try:
            # Rollback any pending transaction first
            db.session.rollback()
            
            document = Document.query.get(document_id)
            if document:
                document.status = 'failed'
                document.error_message = str(e)
                db.session.commit()
        except Exception as db_err:
            logger.error(f"Failed to update document {document_id} status after error: {db_err}")
            db.session.rollback()
        
        logger.error(f"❌ Document {document_id} processing failed: {e}", exc_info=True)
        raise
class AsyncTask:
    def __init__(self, func: Callable):
        self.func = func
    
    def delay(self, *args, task_id: Optional[str] = None, **kwargs) -> str:
        return TaskRunner.submit(self.func, *args, task_id=task_id, **kwargs)
    
    def __call__(self, *args, **kwargs):
        return self.func(*args, **kwargs)

process_document_embeddings = AsyncTask(_process_document_embeddings)
def cleanup_old_tasks(max_age_seconds: int = 3600):

    TaskRunner.cleanup_finished_tasks()