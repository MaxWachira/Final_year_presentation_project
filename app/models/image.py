# app/models/image.py
from __future__ import annotations
from app.extensions import db
from typing import List, TYPE_CHECKING, Optional
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from sqlalchemy.sql import func
from sqlalchemy import String, BigInteger, Boolean, Text, Integer, ForeignKey, JSON, DateTime

if TYPE_CHECKING:
    from .user import User 
    from .embedding import Embedding 

class Image(db.Model):
    __tablename__ = "images"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # stored filename
    file_size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    mime_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='pending', nullable=False, index=True)

    url: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # ✅ Fixed: was non-nullable
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    storage_type: Mapped[str] = mapped_column(String(20), default='local', nullable=False)
    embedding_generated: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    embedding_model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    embedding_dimensions: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    extra_metadata: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  
    cloudinary_public_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # ✅ Added: for status tracking
    
    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="images")
    embeddings: Mapped[List["Embedding"]] = relationship(
        "Embedding",
        back_populates="image",
        cascade="all, delete-orphan"
    )
    
    def __repr__(self):
        return f'<Image {self.id} - {self.filename}>'
    
    def to_dict(self) -> dict:
        """Serialize Image model to dictionary for JSON responses."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'filename': self.filename,
            'original_filename': self.original_filename,
            'file_size': self.file_size,
            'mime_type': self.mime_type,
            'status': self.status,
            'url': self.url,
            'description': self.description,
            'error_message': self.error_message,
            'storage_type': self.storage_type,
            'embedding_generated': self.embedding_generated,
            'embedding_model': self.embedding_model,
            'embedding_dimensions': self.embedding_dimensions,
            'extra_metadata': self.extra_metadata,
            'cloudinary_public_id': self.cloudinary_public_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'uploaded_at': self.uploaded_at.isoformat() if self.uploaded_at else None,
            'processed_at': self.processed_at.isoformat() if self.processed_at else None,
        }