from __future__ import annotations
from app.extensions import db
from pgvector.sqlalchemy import Vector
from sqlalchemy.orm import Mapped, mapped_column,relationship
from sqlalchemy import ForeignKey, Integer, JSON,String,Text,Index
from typing import List, TYPE_CHECKING,Optional

if TYPE_CHECKING:
    from .image import Image
    from .user import User
    from .document import Document

class Embedding(db.Model):
    __tablename__ ="embeddings"

    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    vector: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    image_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("images.id", ondelete="CASCADE"), nullable=True, index=True)
    content_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chunk_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extra_metadata: Mapped[dict] = mapped_column(JSON, default=dict, nullable=True)

    document: Mapped["Document"] = relationship("Document", back_populates="embeddings", lazy="joined")
    image: Mapped[Optional["Image"]] = relationship("Image", back_populates="embeddings", lazy="joined")
    user: Mapped["User"] = relationship("User", back_populates="embeddings")

    __table_args__ = (
        Index('idx_user_content_type', 'user_id', 'content_type'),
    )


    def __repr__(self):
        return f'<Embedding {self.id} - {self.content_type} - User {self.user_id}>'
