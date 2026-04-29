import os
import re
import logging
from typing import List, Dict, Any, Optional
from docx import Document as DocxDocument
from pathlib import Path
import pdfplumber
from tabulate import tabulate

logger = logging.getLogger(__name__)

class DocumentProcessor:

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be less than chunk_size")

    def extract_text_from_docx(self, file_path: str) -> str:
        path = Path(file_path)
        
        if not path.exists():
            logger.error(f"File not found: {file_path}")
            raise FileNotFoundError(f"Document not found: {file_path}")
        
        try:
            doc = DocxDocument(str(path))
            texts = [para.text for para in doc.paragraphs if para.text.strip()]

            # Extract tables with structure preservation
            table_texts = self._extract_tables_from_docx(doc)
            texts.extend(table_texts)
            
            for section in doc.sections:
                for header in section.header.paragraphs:
                    if header.text.strip():
                        texts.append(f"[HEADER] {header.text}")
                for footer in section.footer.paragraphs:
                    if footer.text.strip():
                        texts.append(f"[FOOTER] {footer.text}")
            if not texts:
                logger.warning(f"No extractable text found in {file_path}")
                return ""
            
            raw_text = '\n\n'.join(texts)
            cleaned_text = self._clean_text(raw_text)
            
            logger.info(f"Extracted {len(cleaned_text)} characters from {file_path}")
            return cleaned_text
            
        except Exception as e:
            logger.error(f"Error extracting text from {file_path}: {e}")
            raise

    def _extract_tables_from_docx(self, doc) -> List[str]:
        """Extract tables from DOCX document with structure preservation."""
        table_texts = []
        
        for i, table in enumerate(doc.tables, 1):
            try:
                # Extract table data as list of lists
                table_data = []
                for row in table.rows:
                    row_data = []
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        # Handle merged cells and formatting
                        if not cell_text:
                            cell_text = ""  # Keep empty cells
                        row_data.append(cell_text)
                    if row_data:  # Only add non-empty rows
                        table_data.append(row_data)
                
                if table_data:
                    # Convert to formatted table using tabulate
                    table_str = tabulate(
                        table_data,
                        headers="firstrow" if len(table_data) > 1 else [],  # Assume first row is headers if multiple rows
                        tablefmt="grid",
                        stralign="left"
                    )
                    table_texts.append(f"[TABLE {i}]\n{table_str}\n")
                    
            except Exception as e:
                logger.warning(f"Error extracting table {i}: {e}")
                # Fallback to simple text extraction
                for row in table.rows:
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        if cell_text:
                            table_texts.append(cell_text)
        
        return table_texts

    def extract_text_from_pdf(self, file_path: str) -> str:
        """Extract text and tables from PDF document."""
        path = Path(file_path)
        
        if not path.exists():
            logger.error(f"File not found: {file_path}")
            raise FileNotFoundError(f"Document not found: {file_path}")
        
        try:
            texts = []
            
            with pdfplumber.open(str(path)) as pdf:
                for page_num, page in enumerate(pdf.pages, 1):
                    try:
                        # Extract regular text
                        page_text = page.extract_text()
                        if page_text and page_text.strip():
                            texts.append(f"[PAGE {page_num}]\n{page_text.strip()}")
                        
                        # Extract tables with structure preservation
                        tables = page.extract_tables()
                        for table_idx, table in enumerate(tables, 1):
                            if table and any(row for row in table if any(cell and cell.strip() for cell in row)):
                                # Clean table data
                                cleaned_table = []
                                for row in table:
                                    if row:  # Skip None rows
                                        cleaned_row = []
                                        for cell in row:
                                            cell_text = cell.strip() if cell else ""
                                            cleaned_row.append(cell_text)
                                        if any(cleaned_row):  # Only add rows with content
                                            cleaned_table.append(cleaned_row)
                                
                                if cleaned_table:
                                    # Format table using tabulate
                                    table_str = tabulate(
                                        cleaned_table,
                                        headers="firstrow" if len(cleaned_table) > 1 else [],
                                        tablefmt="grid",
                                        stralign="left"
                                    )
                                    texts.append(f"[TABLE {table_idx} - PAGE {page_num}]\n{table_str}\n")
                                    
                    except Exception as e:
                        logger.warning(f"Error processing page {page_num}: {e}")
                        continue
            
            if not texts:
                logger.warning(f"No extractable content found in {file_path}")
                return ""
            
            raw_text = '\n\n'.join(texts)
            cleaned_text = self._clean_text(raw_text)
            
            logger.info(f"Extracted {len(cleaned_text)} characters from PDF {file_path}")
            return cleaned_text
            
        except Exception as e:
            logger.error(f"Error extracting text from PDF {file_path}: {e}")
            raise

    def _clean_text(self, text: str) -> str:
        text = re.sub(r'\n\s*\n', '\n\n', text)
        text = re.sub(r'[^\S\n]+', ' ', text)
        return text.strip()

    def chunk_text(self, text: str) -> List[Dict[str, Any]]:
        if not text or not text.strip():
            return []
           
        chunks = []
        start = 0
        chunk_index = 0
        text_len = len(text)
        
        while start < text_len:
            end = start + self.chunk_size
            
            if end < len(text):
                search_start = max(start, end - int(self.chunk_size * 0.2))
                last_space = text.rfind(' ', search_start, end)
                
                # If a space is found reasonably close to the end, break there
                if last_space > start:
                    end = last_space + 1
            
            # Extract chunk
            chunk_text = text[start:end].strip()
            
            if chunk_text and len(chunk_text) >= 10:
                chunks.append({
                    'text': chunk_text,
                    'start_char': start,
                    'end_char': end,
                    'chunk_index': chunk_index
                })
                chunk_index += 1
            elif len(chunk_text) > 0:
                # Log if we are skipping something very small (debugging)
                logger.debug(f"Skipping tiny fragment ({len(chunk_text)} chars) at {start}")
            
            if end >= text_len:
                break
            
            next_start = end - self.chunk_overlap
            if next_start <= start:
                start = start + max(10, int(self.chunk_size * 0.1))
            else:
                start = next_start
            
            if chunk_index > 10000:
                logger.error(f"Chunking safety break: {chunk_index} chunks for {len(text)} chars")
                break

        if chunks:
            last_chunk_end = chunks[-1]['end_char']
            if last_chunk_end < text_len:
                # We missed some characters at the end! Create a final "catch-all" chunk.
                missing_text = text[last_chunk_end:]
                if missing_text.strip():
                    logger.error(f"⚠️ Chunking missed {len(missing_text)} chars at end. Appending final chunk.")
                    chunks.append({
                        'text': missing_text.strip(),
                        'start_char': last_chunk_end,
                        'end_char': text_len,
                        'chunk_index': chunk_index
                    })
                else:
                    # If it's just whitespace, update the last chunk's end_char to be accurate
                    chunks[-1]['end_char'] = text_len

        if not chunks:
             logger.warning(f"chunk_text produced ZERO chunks from {len(text)} characters")

        logger.info(f"Created {len(chunks)} chunks from text")
        return chunks

    def process_document(self, file_path: str) -> List[Dict[str, Any]]:
        logger.info(f"Starting document processing: {file_path}")
        
        try:
            # Determine file type and extract text accordingly
            file_extension = Path(file_path).suffix.lower()
            
            if file_extension == '.docx':
                text = self.extract_text_from_docx(file_path)
            elif file_extension == '.pdf':
                text = self.extract_text_from_pdf(file_path)
            else:
                raise ValueError(f"Unsupported file type: {file_extension}. Supported: .docx, .pdf")
            
            if not text:
                logger.warning(f"Document {file_path} contains no text")
                return []
            
            chunks = self.chunk_text(text)
            logger.info(f"Successfully processed {file_path} into {len(chunks)} chunks")
            return chunks
            
        except Exception as e:
            logger.error(f"Failed to process document {file_path}: {e}")
            raise