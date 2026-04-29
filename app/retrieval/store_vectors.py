from __future__ import annotations
from typing import List, Dict, Any, Optional, Union
from app.extensions import db
from app.models.embedding import Embedding
from app.models.image import Image
from app.models.document import Document
import logging

logger = logging.getLogger(__name__)

def store_image_embedding(
    image_id: int,
    user_id: int,
    embedding: List[float],
    model_name: str = "clip-vit-base-patch32",
    metadata: Optional[Dict[str, Any]] = None
) -> Embedding:
    try:
        # Verify image exists and belongs to user
        image = db.session.get(Image, image_id)
        if not image or image.user_id != user_id:
            raise ValueError(f"Image {image_id} not found or unauthorized")
        
        embedding_record = Embedding(
            user_id=user_id,
            content_type='image',
            image_id=image_id,
            document_id=None,  # Explicitly None for images
            vector=embedding,
            text_content=None,  # Images don't have searchable text
            chunk_index=None,
            model_name=model_name,
            extra_metadata=metadata or {}
        )
        
        db.session.add(embedding_record)
        db.session.commit()
        
        logger.info(f"Stored image embedding: image_id={image_id}, user_id={user_id}")
        return embedding_record
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Failed to store image embedding: {e}")
        raise


def store_document_embedding(
    document_id: int,
    user_id: int,
    embedding: List[float],
    text_content: str,
    chunk_index: int,
    model_name: str = "all-mpnet-base-v2",
    metadata: Optional[Dict[str, Any]] = None
) -> Embedding:
    try:
        # Verify document exists and belongs to user
        doc = db.session.get(Document, document_id)
        if not doc or doc.user_id != user_id:
            raise ValueError(f"Document {document_id} not found or unauthorized")
        
        embedding_record = Embedding(
            user_id=user_id,
            content_type='document',
            image_id=None,  # Explicitly None for documents
            document_id=document_id,
            vector=embedding,
            text_content=text_content,  # Critical for BM25 search
            chunk_index=chunk_index,
            model_name=model_name,
            extra_metadata=metadata or {}
        )
        
        db.session.add(embedding_record)
        # Don't commit here if calling in batch; commit after all chunks
        
        logger.debug(f"Stored document embedding: doc_id={document_id}, chunk={chunk_index}")
        return embedding_record
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Failed to store document embedding: {e}")
        raise


def store_batch_document_embeddings(document_id: int,user_id: int,chunks: List[Dict[str, Any]],embeddings: List[List[float]],model_name: str = "all-mpnet-base-v2",batch_size: int = 50) -> int:
    if len(chunks) != len(embeddings):
        raise ValueError(f"Chunk/embedding count mismatch: {len(chunks)} vs {len(embeddings)}")
    
    if not chunks:
        logger.warning("No chunks to store")
        return 0
    
    total_saved = 0
    
    try:
        # Verify document ownership once upfront
        doc = db.session.get(Document, document_id)
        if not doc or doc.user_id != user_id:
            raise ValueError(f"Document {document_id} not found or unauthorized")
        
        # Process in batches to avoid memory issues
        for i in range(0, len(chunks), batch_size):
            batch_chunks = chunks[i:i + batch_size]
            batch_embeddings = embeddings[i:i + batch_size]
            
            objects = []
            for chunk, vector in zip(batch_chunks, batch_embeddings):
                emb = Embedding(
                    user_id=user_id,
                    content_type='document',
                    image_id=None,
                    document_id=document_id,
                    vector=vector,
                    text_content=chunk['text'],  # For BM25
                    chunk_index=chunk['chunk_index'],
                    model_name=model_name,
                    extra_metadata={
                        'start_char': chunk.get('start_char'),
                        'end_char': chunk.get('end_char'),
                        **(chunk.get('metadata') or {})
                    }
                )
                objects.append(emb)
            
            db.session.bulk_save_objects(objects)
            db.session.commit()
            
            total_saved += len(objects)
            
            # Free memory after each batch
            db.session.expunge_all()
            
            logger.info(f"Stored batch {i//batch_size + 1}: {len(objects)} embeddings")
        
        logger.info(f"Completed: Stored {total_saved} embeddings for document {document_id}")
        return total_saved
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Batch document embedding store failed: {e}")
        raise


def store_batch_embeddings(embeddings_data: List[Dict[str, Any]],batch_size: int = 50) -> int:
    if not embeddings_data:
        return 0   
    total_saved = 0  
    try:
        for i in range(0, len(embeddings_data), batch_size):
            batch = embeddings_data[i:i + batch_size]
            objects = []
            
            for item in batch:
                # Validate required fields
                required = ['user_id', 'content_type', 'vector']
                if not all(k in item for k in required):
                    logger.warning(f"Skipping invalid embedding data: {item.keys()}")
                    continue
                
                content_type = item['content_type']
                
                # Validate content-type-specific fields
                if content_type == 'image' and 'image_id' not in item:
                    logger.warning(f"Image embedding missing image_id: {item}")
                    continue
                if content_type == 'document':
                    if 'document_id' not in item or 'text_content' not in item:
                        logger.warning(f"Document embedding missing required fields: {item}")
                        continue
                
                emb = Embedding(
                    user_id=item['user_id'],
                    content_type=content_type,
                    image_id=item.get('image_id'),
                    document_id=item.get('document_id'),
                    vector=item['vector'],
                    text_content=item.get('text_content'),
                    chunk_index=item.get('chunk_index'),
                    model_name=item.get('model_name', 'unknown'),
                    extra_metadata=item.get('extra_metadata', {})
                )
                objects.append(emb)
            
            if objects:
                db.session.bulk_save_objects(objects)
                db.session.commit()
                total_saved += len(objects)
                db.session.expunge_all()
        
        logger.info(f"Generic batch store: saved {total_saved} embeddings")
        return total_saved
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Generic batch store failed: {e}")
        raise


def get_embedding_stats(user_id: int) -> Dict[str, Any]:
    from sqlalchemy import func
    
    stats = db.session.query(
        Embedding.content_type,
        func.count(Embedding.id).label('count'),
        func.avg(func.array_length(Embedding.vector, 1)).label('avg_dim')
    ).filter(
        Embedding.user_id == user_id
    ).group_by(
        Embedding.content_type
    ).all()
    
    return {
        'by_type': {
            row.content_type: {'count': row.count, 'avg_dim': row.avg_dim}
            for row in stats
        },
        'total': sum(row.count for row in stats)
    }


def delete_embeddings_by_image(image_id: int, user_id: int) -> int:
    """Delete all embeddings associated with an image."""
    count = Embedding.query.filter_by(
        image_id=image_id,
        user_id=user_id,
        content_type='image'
    ).delete()
    db.session.commit()
    logger.info(f"Deleted {count} embeddings for image {image_id}")
    return count


def delete_embeddings_by_document(document_id: int, user_id: int) -> int:
    """Delete all embeddings associated with a document."""
    count = Embedding.query.filter_by(
        document_id=document_id,
        user_id=user_id,
        content_type='document'
    ).delete()
    db.session.commit()
    logger.info(f"Deleted {count} embeddings for document {document_id}")
    return count