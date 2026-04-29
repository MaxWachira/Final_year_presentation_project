from __future__ import annotations
from app.extensions import db
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import ForeignKey, Integer, String, Text, DateTime, BigInteger, JSON, Index
from typing import List, TYPE_CHECKING, Optional
from sqlalchemy.dialects.postgresql import JSONB
from datetime import datetime

if TYPE_CHECKING:
    from .user import User
    from .embedding import Embedding

class Document(db.Model):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)  
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False) 
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)  
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)  # pending, processing, completed, failed
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    num_chunks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    
    extra_metadata: Mapped[Optional[dict]] = mapped_column(JSON, default=dict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="documents", lazy="joined")
    embeddings: Mapped[List["Embedding"]] = relationship("Embedding", back_populates="document", cascade="all, delete-orphan", lazy="select")

    __table_args__ = (
        Index('idx_doc_user_status', 'user_id', 'status'),
    )

    def __repr__(self):
        return f'<Document {self.id} - {self.original_filename} ({self.status})>'

    def to_dict(self) -> dict:
        """Serialize document info for API responses"""
        return {
            'id': self.id,
            'original_filename': self.original_filename,
            'file_size': self.file_size,
            'mime_type': self.mime_type,
            'status': self.status,
            'num_chunks': self.num_chunks,
            'created_at': self.created_at.isoformat(),
            'error_message': self.error_message
        }