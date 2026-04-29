# app/models/user.py
from __future__ import annotations
from app.extensions import db, login_manager
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from sqlalchemy.sql import func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import DateTime, String
from typing import List, TYPE_CHECKING

if TYPE_CHECKING:
    from .conversation import Conversation
    from .image import Image
    from .document import Document
    from .embedding import Embedding

class User(db.Model, UserMixin):
    __tablename__ = "users"
    
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now()  )
    is_active: Mapped[bool] = mapped_column(default=True)
    role : Mapped[str] = mapped_column(String(20), default='user')
    
    conversations: Mapped[List["Conversation"]] = relationship(  "Conversation",   back_populates="user",cascade="all, delete-orphan"  )
    images: Mapped[List["Image"]] = relationship(  "Image",   back_populates="user",cascade="all, delete-orphan"  )
    documents: Mapped[List["Document"]]= relationship("Document", back_populates="user", cascade="all, delete-orphan")
    embeddings: Mapped[List["Embedding"]]= relationship("Embedding", back_populates="user", cascade="all, delete-orphan")
    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password) 
    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)   
    def __repr__(self):
        return f"<User {self.username}>"    
    def __str__(self):
        return self.username
