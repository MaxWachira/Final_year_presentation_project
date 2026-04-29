import os
import logging
import cloudinary
import cloudinary.uploader
import cloudinary.api
from flask import current_app
from werkzeug.datastructures import FileStorage
from typing import Optional, Dict, Any, Union
from io import BytesIO

logger = logging.getLogger(__name__)

class CloudinaryStorage:
    def __init__(self, app=None):

        self.configured = False
        if app is not None:
            self.init_app(app)

    def init_app(self, app):
        cloud_name =  os.environ.get('CLOUDINARY_CLOUD_NAME')
        api_key =  os.environ.get('CLOUDINARY_API_KEY')
        api_secret = os.environ.get('CLOUDINARY_API_SECRET')

        if not all([cloud_name, api_key, api_secret]):
            logger.warning("Cloudinary credentials not found. Uploads will fail.")
            return

        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True  # Use HTTPS
        )
        self.configured = True
        logger.info("Cloudinary configured successfully.")

    def upload_file(self, file,folder: str = "rag_project", filename:Optional[str] = None) -> Optional[Dict[str, Any]]:
       
        if not self.configured:
            logger.error("Cloudinary not configured.")
            return None

        if not file:
            logger.warning("No file provided for upload.")
            return None
        actual_filename = None
        if hasattr(file, 'filename') and file.filename:  # FileStorage
            actual_filename = file.filename
        elif hasattr(file, 'name') and file.name:        # BytesIO with .name
            actual_filename = file.name
        elif filename:                                    # Explicit override
            actual_filename = filename
        
        if not actual_filename:
            logger.warning("Could not determine filename for upload.")
            return None

        try:
            logger.info(f"Uploading file: {file.filename} to folder: {folder}")
            upload_params = {
                'folder': folder,
                'resource_type': 'auto',
                'use_filename': True,
                'unique_filename': True
            }
            if filename:
                import re
                public_id_base = re.sub(r'\.[^.]+$', '', filename)
                upload_params['public_id'] = f"{folder}/{public_id_base}"
            # Cloudinary uploader accepts file streams directly
            upload_result = cloudinary.uploader.upload(
                file,
                folder=folder,
                resource_type="auto",  
                use_filename=True, 
                unique_filename=True   
            )

            logger.info(f"Upload successful: {upload_result.get('secure_url')}")
            return {
                'secure_url': upload_result.get('secure_url'),
                'public_id': upload_result.get('public_id'),
                'format': upload_result.get('format'),
                'bytes': upload_result.get('bytes')
            }

        except Exception as e:
            logger.error(f"Cloudinary upload failed: {str(e)}")
            return None

    def delete_file(self, public_id: str) -> bool:
        if not self.configured or not public_id:
            return False
        try:
            result = cloudinary.uploader.destroy(public_id)
            if result.get('result') == 'ok':
                logger.info(f"Deleted Cloudinary file: {public_id}")
                return True
            else:
                logger.warning(f"Failed to delete Cloudinary file: {public_id}")
                return False
        except Exception as e:
            logger.error(f"Error deleting file {public_id}: {str(e)}")
            return False

    def get_url(self, public_id: str, format: str = "jpg", transformation: Optional[Dict] = None) -> str:

        return cloudinary.utils.cloudinary_url(public_id, format=format, transformation=transformation)[0]
cloudinary_storage = CloudinaryStorage()