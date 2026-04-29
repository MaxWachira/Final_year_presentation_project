import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY= os.getenv('SECRET_KEY', 'dev-key')
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False 


    CLOUDINARY_NAME=os.getenv("CLOUDINARY_CLOUD_NAME")
    CLOUDINARY_API_KEY=os.getenv("CLOUDINARY_API_KEY")
    CLOUDINARY_API_SECRET=os.getenv("CLOUDINARY_API_SECRET")

    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
    MAX_CONTENT_LENGTH = 64 * 1024 * 1024

    EMBEDDING_PROVIDER = os.getenv('EMBEDDING_PROVIDER', 'local')  # local, openai, gemini
    EMBEDDING_MODEL_NAME = os.getenv('EMBEDDING_MODEL_NAME', 'all-mpnet-base-v2')
    VECTOR_DIMENSION = int(os.getenv('VECTOR_DIMENSION', '768'))  # Must match DB column

    GOOGLE_API_KEY = os.getenv('GEMINI_API_KEY')
    OLLAMA_BASE_URL= os.getenv("OLLAMA_BASE_URL", 'http://localhost:11434')
    LLM_MODEL=os.getenv("OLLAMA_MODEL")
    GOOGLE_MAPS_API_KEY= os.getenv("GOOGLE_MAP_API_KEY")
    TOP_K=5


