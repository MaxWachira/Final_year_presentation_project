from __future__ import annotations
import os
import uuid
import logging
import mimetypes
from pathlib import Path
from io import BytesIO
from PIL import Image
import requests
from typing import Optional, List, Dict, Any, Union
from werkzeug.utils import secure_filename

from flask import current_app
from app.extensions import db
from app.models.image import Image
from app.models.document import Document
from app.models.embedding import Embedding
from app.storage.cloudinary import cloudinary_storage

logger = logging.getLogger(__name__)

class FileUploader:
    IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'}
    DOCUMENT_EXTENSIONS = {'docx', 'pdf', 'txt'}  # Extend with 'pdf', 'txt', etc. as needed
    
    # MIME types for validation
    IMAGE_MIMES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp'}
    DOCUMENT_MIMES = {
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',  # .docx
        'application/pdf',  # .pdf
        'text/plain'  # .txt
    }
    
    # File size limits (in bytes)
    MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10MB
    MAX_DOCUMENT_SIZE = 50 * 1024 * 1024  # 50MB
    
    def __init__(
        self,
        embedder: Optional[Any] = None,  # HybridEmbedder instance (injected)
        document_processor: Optional[Any] = None,  # DocumentProcessor instance (injected)
        process_async: bool = True  # Whether to process documents in background
    ):
        self.embedder = embedder
        self.document_processor = document_processor
        self.process_async = process_async
        
        # Ensure upload directories exist
        self._ensure_upload_dirs()

    def _ensure_upload_dirs(self):
        """Create upload directories if they don't exist."""
        upload_folder = current_app.config.get('UPLOAD_FOLDER', 'uploads')
        Path(upload_folder).mkdir(parents=True, exist_ok=True)
        Path(upload_folder, 'images').mkdir(parents=True, exist_ok=True)
        Path(upload_folder, 'documents').mkdir(parents=True, exist_ok=True)
    
    def _reset_file_stream(self, file):
        try:
        # Try direct seek on file object
            if hasattr(file, 'seek') and callable(getattr(file, 'seek')):
                file.seek(0)
                logger.debug("Reset file stream via file.seek(0)")
                return True
        
        # Try stream.seek
            if hasattr(file, 'stream') and hasattr(file.stream, 'seek'):
                file.stream.seek(0)
                logger.debug("Reset file stream via file.stream.seek(0)")
                return True
            if hasattr(file, 'read'):
                data = file.read()
                if data:
                    file.seek(0)
                    logger.debug(f"Reset file stream via read+seek, {len(data)} bytes")
                    return True
                
        except Exception as e:
            logger.warning(f"Could not reset file stream: {e}")
        logger.warning("File stream reset failed - embedding may fail")
        return False        
    def _get_file_size(self, file) -> int:
        if file.content_length is not None:
            return file.content_length
        try:
            if hasattr(file.stream, 'name') and (file.stream.name, (str, bytes, os.PathLike)):
                return os.path.getsize(file.stream.name)
        except (OSError, AttributeError, TypeError, FileNotFoundError):
            pass
        try:
            if hasattr(file, 'seek') and hasattr(file, 'tell'):
                file.seek(0, 2)  # Seek to end
                size = file.tell()
                file.seek(0)      # Reset
                return size
            elif hasattr(file.stream, 'seek') and hasattr(file.stream, 'tell'):
                file.stream.seek(0, 2)
                size = file.stream.tell()
                file.stream.seek(0)
                return size
        except:
            pass
        return 0

    def _validate_file(self, file, file_type: str) -> tuple[bool, Optional[str]]:
        if not file or not file.filename:
            return False, "No file selected"
        
        filename = secure_filename(file.filename)
        if not filename:
            return False, "Invalid filename"
        
        # Check extension
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
        
        if file_type == 'image':
            if ext not in self.IMAGE_EXTENSIONS:
                return False, f"Unsupported image format: .{ext}"
            if file.content_length and file.content_length > self.MAX_IMAGE_SIZE:
                return False, f"Image too large (max {self.MAX_IMAGE_SIZE // 1024 // 1024}MB)"
            # Check MIME type if available
            if file.content_type and file.content_type not in self.IMAGE_MIMES:
                logger.warning(f"MIME type mismatch for image: {file.content_type}")
                
        elif file_type == 'document':
            if ext not in self.DOCUMENT_EXTENSIONS:
                return False, f"Unsupported document format: .{ext}"
            if file.content_length and file.content_length > self.MAX_DOCUMENT_SIZE:
                return False, f"Document too large (max {self.MAX_DOCUMENT_SIZE // 1024 // 1024}MB)"
            if file.content_type and file.content_type not in self.DOCUMENT_MIMES:
                logger.warning(f"MIME type mismatch for document: {file.content_type}")
        
        return True, None

    def _detect_file_type(self, filename: str) -> Optional[str]:
        """Detect if file is image or document based on extension."""
        ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
        if ext in self.IMAGE_EXTENSIONS:
            return 'image'
        elif ext in self.DOCUMENT_EXTENSIONS:
            return 'document'
        return None

    def _generate_unique_filename(self, original_filename: str) -> str:
        """Generate a unique filename for storage."""
        ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else ''
        return f"{uuid.uuid4()}.{ext}"

    def _save_image_local(self, file, unique_filename: str) -> str:
        """Save image to local storage (fallback if Cloudinary fails)."""
        upload_folder = current_app.config.get('UPLOAD_FOLDER', 'uploads')
        file_path = Path(upload_folder, 'images', unique_filename)
        file.save(str(file_path))
        return str(file_path)

    def _save_document_local(self, file, unique_filename: str, content_bytes: bytes = None) -> str:
        """Save document to local storage."""
        upload_folder = current_app.config.get('UPLOAD_FOLDER', 'uploads')
        file_path = Path(upload_folder, 'documents', unique_filename)
        if content_bytes:
            with open(file_path,'wb') as f:
                f.write(content_bytes)
        else:
            file.save(str(file_path))
        return str(file_path)
    def _prepare_image_source(self, file, image_url: Optional[str] = None):
        if image_url and not image_url.startswith('http'):
            return image_url
        if hasattr(file, 'stream') and file.stream:
            self._reset_file_stream(file)
            return file.stream
        
        if image_url and image_url.startswith('http'):
            try:
                response = requests.get(image_url, timeout=30)
                response.raise_for_status()
                return Image.open(BytesIO(response.content))
            except Exception as e:
                logger.error(f"Failed to download image from URL for embedding: {e}")
                # Fallback: try the stream anyway
                if hasattr(file, 'stream'):
                    self._reset_file_stream(file)
                    return file.stream
                return image_url
        
        # Last resort: return whatever we have
        return file.stream if hasattr(file, 'stream') else image_url
    

    def upload_image(self, file, user_id: int) -> Dict[str, Any]:
        is_valid, error = self._validate_file(file, 'image')
        if not is_valid:
            return {'success': False, 'error': error}
        
        self._reset_file_stream(file)
        original_filename = secure_filename(file.filename)
        unique_filename = self._generate_unique_filename(original_filename)

        file_content = file.read()
        file_size = len(file_content)       
        try:
            storage_stream = BytesIO(file_content)
            storage_stream.name = unique_filename
            storage_stream.filename = unique_filename
            embedder_stream = BytesIO(file_content)

            try:
                self._reset_file_stream(file)
                cloudinary_result = cloudinary_storage.upload_file(
                storage_stream, 
                folder="uploads/images"         
            )
                if cloudinary_result:
                    image_url = cloudinary_result.get('secure_url')
                    image_id = cloudinary_result.get('public_id')
                    storage_type = 'cloudinary'
                if not cloudinary_result:
                    raise RuntimeError("Cloudinary upload returned None")
            except Exception as e:
                logger.warning(f"Cloudinary upload failed, falling back to local: {e}")
                self._reset_file_stream(file)
                file_path = self._save_image_local(file, unique_filename)
                image_url = f"app/uploads/images/{unique_filename}"
                image_id = None
                storage_type = 'local'

            image = Image(
                user_id=user_id,
                filename=unique_filename,
                original_filename=original_filename,
                url=image_url,
                cloudinary_public_id=image_id,
                storage_type=storage_type,
                file_size=file_size,
                mime_type=file.content_type or mimetypes.guess_type(original_filename)[0],
                status='completed' 
            )
            db.session.add(image)
            db.session.flush()           
            embedding_generated = False

            if self.embedder:
                try:
                    self._reset_file_stream(file)
                    logger.info(f"Generating embedding for{original_filename}, stream position: {file.stream.tell() if hasattr(file.stream, 'tell') else 'unknown'}")
                    image_source = file.stream if hasattr(file, 'stream') else image_url
                    vector = self.embedder.generate_image_embedding(embedder_stream)
                    
                    if vector is None or len(vector)==0:
                        raise ValueError("embedding is empty or None")
                    # Create Embedding record
                    embedding = Embedding(
                        user_id=user_id,
                        content_type='image',
                        image_id=image.id,
                        vector=vector,
                        extra_metadata={
                            'storage_type': storage_type,
                            'url': image_url
                        }
                    )
                    db.session.add(embedding)
                    embedding_generated = True
                    image.status = 'completed'
                    
                except Exception as e:
                    logger.error(f"Failed to generate image embedding: {e}")
                    image.status = 'embedding_failed'

            
            db.session.commit()
            
            return {
                'success': True,
                'image': image.to_dict(),
                'embedding_generated':embedding_generated or image.status == 'completed'
            }
            
        except Exception as e:
            db.session.rollback()
            logger.error(f"Image upload failed: {e}")
            return {'success': False, 'error': str(e)}

    def upload_document(self, file, user_id: int) -> Dict[str, Any]:
        is_valid, error = self._validate_file(file, 'document')
        if not is_valid:
            return {'success': False, 'error': error}
        self._reset_file_stream(file)
        
        original_filename = secure_filename(file.filename)
        unique_filename = self._generate_unique_filename(original_filename)
        try:
            file_content = file.read()
            file_path = self._save_document_local(file, unique_filename, content_bytes=file_content)
            file_size = len(file_content)
           
            
            # Step 2: Create Document record with 'pending' status
            document = Document(
                user_id=user_id,
                filename=unique_filename,
                original_filename=original_filename,
                file_path=file_path,
                file_size=file_size,
                mime_type=file.content_type or mimetypes.guess_type(original_filename)[0],
                status='pending', 
                num_chunks=0
            )
            db.session.add(document)
            db.session.flush() 
            
            db.session.commit()
            if self.process_async:
                from app.retrieval.tasks import process_document_embeddings
                process_document_embeddings.delay(
                    document_id=document.id
                )
                return {
                    'success': True,
                    'document': document.to_dict(),
                    'processing': 'async',
                    'message': 'Document uploaded. Processing in background.'
                }
            else:
                # Process synchronously (for small docs or testing)
                result = self._process_document_embeddings_sync(document)
                return {
                    'success': True,
                    'document': document.to_dict(),
                    'processing': 'sync',
                    'chunks_created': result.get('num_chunks', 0)
                }
                
        except Exception as e:
            db.session.rollback()
            logger.error(f"Document upload failed: {e}")
            return {'success': False, 'error': str(e)}

    def _process_document_embeddings_sync(self, document: Document) -> Dict[str, Any]:
        if not self.embedder or not self.document_processor:
            raise RuntimeError("Embedder and DocumentProcessor must be initialized")
        
        try:
            # Update status to processing
            document.status = 'processing'
            db.session.commit()

            chunks = self.document_processor.process_document(document.file_path)
            
            if not chunks:
                if document.file_size > 100: # Arbitrary threshold
                    document.status = 'failed'
                    document.error_message = 'Document parsing produced no chunks despite file size > 100 bytes'
                    logger.error(f"Doc {document.id} failed: No chunks extracted from {document.file_size} bytes")
                else:
                    document.status = 'completed' # Truly empty file
                    document.num_chunks = 0
    
                db.session.commit()
                return {'num_chunks': 0, 'success': False if document.status == 'failed' else True}
                
            
            # Step 2: Generate embeddings for all chunks (batch)
            chunk_texts = [chunk['text'] for chunk in chunks]
            vectors = self.embedder.generate_text_embeddings(chunk_texts)
            
            # Step 3: Create Embedding records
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
            
            db.session.bulk_save_objects(embeddings)
            
            # Step 4: Update document status
            document.status = 'completed'
            document.num_chunks = len(chunks)
            db.session.commit()
            
            logger.info(f"Processed document {document.id}: {len(chunks)} chunks, {len(vectors)} embeddings")
            
            return {'num_chunks': len(chunks), 'success': True}
            
        except Exception as e:
            document.status = 'failed'
            document.error_message = str(e)
            db.session.commit()
            logger.error(f"Failed to process document {document.id}: {e}")
            raise

    def handle_upload(self, file, user_id: int) -> Dict[str, Any]:
        if not file or not file.filename:
            return {'success': False, 'error': 'No file provided'}
        
        file_type = self._detect_file_type(file.filename)
        
        if file_type == 'image':
            return self.upload_image(file, user_id)
        elif file_type == 'document':
            return self.upload_document(file, user_id)
        else:
            return {
                'success': False, 
                'error': f"Unsupported file type: {file.filename}"
            }

    def get_upload_status(self, doc_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        document = Document.query.filter_by(id=doc_id, user_id=user_id).first()
        if not document:
            return None
        return document.to_dict()