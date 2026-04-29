from __future__ import annotations
import torch
from transformers import CLIPProcessor, CLIPModel
from PIL import Image
import requests
from io import BytesIO
from typing import List, Union, Optional
from pathlib import Path
import logging
import numpy as np
from google import genai
from google.genai import types
import os

from config import Config

logger = logging.getLogger(__name__)

_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
_clip_model = None
_clip_processor = None

def _get_clip_model():
    """Lazy-load CLIP model using your existing singleton pattern."""
    global _clip_model, _clip_processor
    if _clip_model is None or _clip_processor is None:
        model_name = "openai/clip-vit-base-patch32"
        logger.info(f"Loading CLIP model: {model_name}")
        _clip_model = CLIPModel.from_pretrained(model_name).to(_device).eval()
        _clip_processor = CLIPProcessor.from_pretrained(model_name)
    return _clip_model, _clip_processor

def _load_image(src: Union[str, Path, Image.Image]) -> Image.Image:
    try:
        
        if isinstance(src, Image.Image):
            return src.convert('RGB')
        
        # File stream (BytesIO, file.stream, etc.)
        if hasattr(src, 'read'):
            # Reset stream position before reading
            if hasattr(src, 'seek'):
                src.seek(0)
            image = Image.open(src).convert('RGB')
            return image
        if isinstance(src, (str, Path)) and os.path.exists(src):
            return Image.open(src).convert('RGB')
        
        # URL (starts with http)
        if isinstance(src, str) and src.startswith('http'):
            import requests
            response = requests.get(src, timeout=30)
            response.raise_for_status()
            return Image.open(BytesIO(response.content)).convert('RGB')
        
        raise ValueError(f"Unsupported image source type: {type(src)}")
        
    except Exception as e:
        logger.error(f"Failed to load image from {type(src)}: {e}", exc_info=True)
        raise
   

def _normalize(embeddings: torch.Tensor, dim: int = -1) -> torch.Tensor:
    """L2 normalize features (your existing logic)."""
    norms = embeddings.norm( dim=dim, keepdim=True).clamp(min=1e-12)
    return embeddings / norms

class HybridEmbedder:
    def __init__(self, text_provider: Optional[str] = None):
        self.text_provider = text_provider or Config.EMBEDDING_PROVIDER
        self.target_dimension = Config.VECTOR_DIMENSION
        self.text_model = None
        self.api_client = None
        self._initialize_text_backend()

    def _initialize_text_backend(self):
        if self.text_provider == 'clip':
            logger.info("Using CLIP for text embeddings")
            return
            
        elif self.text_provider == 'local':
            # Use SentenceTransformers for higher quality text
            try:
                from sentence_transformers import SentenceTransformer
                model_name = Config.EMBEDDING_MODEL_NAME
                logger.info(f"Loading local text model: {model_name}")
                self.text_model = SentenceTransformer(model_name)
            except ImportError:
                logger.warning("sentence-transformers not installed, falling back to CLIP")
                self.text_provider = 'clip'
                
        elif self.text_provider == 'gemini':
            try:
                self.api_client = genai.Client(api_key=Config.GOOGLE_API_KEY)
                logger.info("Initialized Gemini text embedding client")
            except Exception as e:
                logger.error(f"Failed to initialize Gemini: {e}")
                raise
        else:
            logger.warning(f"Unknown text provider '{self.text_provider}', defaulting to CLIP")
            self.text_provider = 'clip'

    def _ensure_dimension(self, vector: List[float],expected_dim: Optional[int] = None) -> List[float]:
        current_dim = len(vector)
        target_dim = expected_dim or self.target_dimension
        if current_dim == target_dim:
            return vector
        
        logger.warning(f"Dimension mismatch: {current_dim} → {self.target_dimension}")
        if current_dim < target_dim:
            return vector + [0.0] * (target_dim - current_dim)
        if current_dim > target_dim:
            logger.warning(f"Truncating vector from {current_dim} to {target_dim} dims")
            return vector[:target_dim]
        return vector
    
    def generate_image_embedding(self, image_source) -> List[float]:
    
        try:
            vectors = self.generate_image_embeddings([image_source])
            return vectors[0] if vectors else []
        except Exception as e:
            logger.error(f"Single image embedding failed: {e}", exc_info=True)
            raise
    
    def generate_image_embeddings(self, sources: List[Union[str, Path, Image.Image]]) -> List[List[float]]:
        if not sources:
            logger.warning("No image sources provided for embedding")
            return []
    
        try:
            model, processor = _get_clip_model()
            images = []
            for i, src in enumerate(sources):
                try:
                    img = _load_image(src)
                    images.append(img)
                except Exception as e:
                    logger.error(f"Failed to load image {i}: {e}", exc_info=True)
                    raise 
            if not images:
                raise ValueError("No valid images loaded")

            inputs = processor(images=images, return_tensors="pt", padding=True).to(_device)    
            with torch.no_grad():
                raw_output = model.get_image_features(**inputs)
                if hasattr(raw_output, 'image_embeds'):
                    features = raw_output.image_embeds
                elif hasattr(raw_output, 'last_hidden_state'):
                    features = raw_output.last_hidden_state[:, 0, :]
                elif isinstance(raw_output, (tuple,list)):
                    features = raw_output[0]
                else:
                    features = raw_output
                if features.dim == 1:
                    features = features.unsqueeze(0)
                elif features.dim == 3:
                    features = features[:, 0, :]
                norms = features.norm(dim=-1,keepdim=True).clamp(min=1e-12)
                normalized_features = features / norms
                vectors = normalized_features.cpu().numpy().tolist()

                for i, v in enumerate(vectors):
                    if not v or len(v) == 0:
                        raise ValueError(f"Empty vector produced for image {i}")
                    if any(np.isnan(v)):
                        raise ValueError(f"NaN values in vector for image {i}")
        
            return [self._ensure_dimension(v) for v in vectors]
        
        except Exception as e:
            logger.error(f"Batch image embedding failed: {e}", exc_info=True)
            raise

             
    def generate_text_embedding(self, text: str) -> List[float]:
        if not text or not text.strip():
            return [0.0] * self.target_dimension
        
        if self.text_provider == 'clip':
            # Use your existing CLIP text embedding logic
            model, processor = _get_clip_model()
            inputs = processor(text=[text], return_tensors="pt", padding=True, truncation=True).to(_device)
            
            with torch.no_grad():
                features = model.get_text_features(**inputs)
            
            features = _normalize(features)
            vector = features.cpu().numpy().tolist()[0]  # 512 dims
            
        elif self.text_provider == 'local':
            embedding = self.text_model.encode(text, convert_to_numpy=True)
            vector = embedding.tolist()  # e.g., 768 dims for mpnet
              
        elif self.text_provider == 'gemini':
            result = self.api_client.embeddings_content.generate_content(
                model=Config.EMBEDDING_MODEL_NAME,
                content=text,
                config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY",
                                                output_dimensionality=self.target_dimension if self.target_dimension != 768 else None)
            )
            vector = result.embeddings[0].values  # 768 dims for embedding-001
        else:
            raise ValueError(f"Unknown text provider: {self.text_provider}")
        
        return self._ensure_dimension(vector)

    def generate_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        valid_texts = []
        valid_indices = []
        for i, t in enumerate(texts):
            if t and t.strip():
                valid_texts.append(t)
                valid_indices.append(i)
        
        if not valid_texts:
            return [[0.0] * self.target_dimension] * len(texts)
        vectors = []
        try:
            if self.text_provider == 'clip':
                # ... existing CLIP logic ...
                model, processor = _get_clip_model()
                inputs = processor(text=valid_texts, return_tensors="pt", padding=True, truncation=True).to(_device)
                with torch.no_grad():
                    features = model.get_text_features(**inputs)
                features = _normalize(features)
                vectors = features.cpu().numpy().tolist()
            elif self.text_provider == 'local':
                from sentence_transformers import SentenceTransformer
                # Ensure model is loaded
                if not self.text_model:
                     self._initialize_text_backend()
                
                embeddings = self.text_model.encode(
                    valid_texts,
                    convert_to_numpy=True,
                    show_progress_bar=False, # Disable progress bar in web apps
                    batch_size=32
                )
                vectors = [emb.tolist() for emb in embeddings]
            elif self.text_provider == 'gemini':
                # Gemini API often has rate limits or errors per item
                vectors = []
                for t in valid_texts:
                    try:
                        vec = self.generate_text_embedding(t)
                        vectors.append(vec)
                    except Exception as e:
                        logger.error(f"Gemini embedding failed for chunk: {e}")
                        vectors.append([0.0] * self.target_dimension) # Fallback
            else:
                raise ValueError(f"Unknown provider: {self.text_provider}")
        except Exception as e:
            logger.error(f"Batch embedding generation failed: {e}", exc_info=True)
            # Return zeros for valid texts to prevent crash, but log error
            vectors = [[0.0] * self.target_dimension] * len(valid_texts)

        # ✅ Re-align to original input length
        # Map generated vectors back to original positions, fill missing with zeros
        final_vectors = [[0.0] * self.target_dimension] * len(texts)
        for orig_idx, vec in zip(valid_indices, vectors):
            final_vectors[orig_idx] = self._ensure_dimension(vec)
            
        return final_vectors