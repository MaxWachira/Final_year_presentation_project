# app/storage/__init__.py
# This file ensures storage modules are imported when the package is loaded
from app.storage.cloudinary import CloudinaryStorage

__all__ = ["CloudinaryStorage"]
