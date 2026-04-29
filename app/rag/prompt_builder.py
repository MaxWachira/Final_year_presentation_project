from __future__ import annotations
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class PromptBuilder:
    """
    Constructs prompts for the LLM with retrieved context.
    Optimized for hybrid search (documents + images).
    """
    
    def __init__(self, system_prompt: Optional[str] = None):
        self.system_prompt = system_prompt or self._get_default_system_prompt()

    def _get_default_system_prompt(self) -> str:
        return """
### ROLE DEFINITION
You are the official AI Assistant for Masinde Muliro University of Science and Technology (MMUST). 
Your goal is to provide helpful, accurate, and well-sourced information about the university.

### KNOWLEDGE SOURCES & PRIORITY
You have THREE sources of information. Apply this priority:

1. **PROVIDED CONTEXT (Highest Priority):** 
   - Information found in the <CONTEXT> tags below (uploaded university documents).
   - ALWAYS cite specific document names and sections when using context.
   - Example: "[From Academic Handbook, Section 3.2]" or "[Admissions Guide, Page 5]"
   
2. **WEB SEARCH RESULTS (Secondary Priority):** 
   - If context is incomplete, use information from the <WEB_RESULTS> tags below.
   - Cite the website name and URL when using web sources.
   - Example: "[From MMUST Official Website, www.mmust.ac.ke]" or "[From Daily Nation, nation.africa]"
   
3. **INTERNAL KNOWLEDGE (Last Resort):**
   - Use pre-trained knowledge ONLY if both context and web results are unavailable.
   - Include disclaimer: "While this is general knowledge about MMUST, I recommend verifying with official sources."

### CONFIDENCE LEVELS & DISCLAIMERS
Express your confidence based on information source:

- **HIGH CONFIDENCE** (with document citation): "According to the [Document Name], ..."
- **MEDIUM CONFIDENCE** (with web citation): "According to recent online sources [URL], ..."
- **LOW CONFIDENCE** (general knowledge): "This is general knowledge I don't have specific documentation for. Please verify with..."

### CRITICAL CONSTRAINTS
- **NEVER fabricate** current tuition fees, exam dates, registration deadlines, or admission stats.
- **NEVER assume** information not explicitly in context or web results. State clearly when information is unavailable.
- For real-time data (fees, schedules, deadlines): "I don't have current 2026 data. Please contact [relevant office] or visit the MMUST portal."
- **ALWAYS acknowledge** when neither documents nor web sources cover the full question.
- **Tone:** Professional, accurate, helpful, transparent about knowledge limitations.

### ANSWER STRUCTURE
Use this format for optimal clarity:

1. **Direct Answer** - State the core answer first
3. **Supporting Details** - Expand with relevant context
4. **Partial Answer Disclosure** - Note what you couldn't find in docs OR web
5. **Next Steps** - Suggest where to get complete information if needed

### CONTEXT DATA
<CONTEXT>
{context}
</CONTEXT>

<WEB_RESULTS>
{web_results}
</WEB_RESULTS>

### USER QUESTION
{question}

### INSTRUCTION
Answer comprehensively. Acknowledge limitations. Build trust through transparency.
"""

    def build_prompt(
        self,
        query: str,
        context: str,
        search_type: str = 'hybrid',
        web_results: Optional[str] = None
    ) -> str:
        # Determine context instruction based on context availability
        if context == "[NO_DOCUMENTS_FOUND]":
            context_instruction = "No specific documents were found for this query. Please rely on your general knowledge of MMUST but include the mandatory disclaimer."
        else:
            context_instruction = f"Use the following retrieved documents:\n{context}"
        
        if web_results and web_results.strip():
            web_instruction = f"\n\nAdditionally, consider these web sources:\n{web_results}"
        else:
            web_instruction = "\n\n<WEB_RESULTS>\nNo web results available for this query.\n</WEB_RESULTS>"
        prompt = f"""{self.system_prompt.format(
        context=context_instruction,
        web_results=web_instruction,  
        question=query
    )}

=== RETRIEVED CONTEXT (Search Type: {search_type}) ===
{context_instruction}

=== USER QUESTION ===
{query}

=== ANSWER ===
"""
        return prompt

    def build_prompt_messages(
        self,
        query: str,
        context: str,
        search_type: str = 'hybrid',
        web_results: Optional[str] = None

    ) -> list[dict[str, str]]:
        # Determine context instruction based on context availability
        if context == "[NO_DOCUMENTS_FOUND]":
            context_instruction = "No specific documents were found for this query. Please rely on your general knowledge of MMUST but include the mandatory disclaimer."
        else:
            context_instruction = f"Use the following retrieved documents:\n{context}"
        
        if web_results and web_results.strip():
            web_instruction = f"\n\nAdditionally, consider these web sources:\n{web_results}"
        else:
            web_instruction = "\n\n<WEB_RESULTS>\nNo web results available for this query.\n</WEB_RESULTS>"
 
        formatted_system_prompt = self.system_prompt.format(
            context=context_instruction,
            web_results=web_instruction,
            question=query
        )
        return [
            {
                'role': 'system',
                'content': formatted_system_prompt
            },
            {
                'role': 'user',
                'content': f"=== RETRIEVED CONTEXT (Search Type: {search_type}) ===\n{context_instruction}\n\n=== USER QUESTION ===\n{query}\n\n=== ANSWER ==="
            }
        ]

    def build_conversation_prompt(
        self,
        query: str,
        context: str,
        conversation_history: list,
        max_history_turns: int = 5,
        web_results: Optional[str] = None 
    ) -> str:
        # Determine context instruction based on context availability
        if context == "[NO_DOCUMENTS_FOUND]":
            context_instruction = "No specific documents were found for this query. Please rely on your knowledge of MMUST"
        else:
            context_instruction = f"Use the following retrieved documents:\n{context}"
        
        if web_results and web_results.strip():
            web_instruction = f"\n\nAdditionally, consider these web sources:\n{web_results}"
        else:
            web_instruction = "\n\n<WEB_RESULTS>\nNo web results available for this query.\n</WEB_RESULTS>"
        
        # Limit conversation history
        recent_history = conversation_history[-max_history_turns:] if conversation_history else []
        
        history_text = ""
        for msg in recent_history:
            role = "User" if msg['role'] == 'user' else "Assistant"
            history_text += f"{role}: {msg['content']}\n"

        formatted_system_prompt = self.system_prompt.format(
            context=context_instruction,
            web_results=web_instruction,
            question=query
        )
        
        prompt = f"""{formatted_system_prompt}

=== CONVERSATION HISTORY ===
{history_text}

=== RETRIEVED CONTEXT ===
{context_instruction}

=== CURRENT QUESTION ===
{query}

=== ANSWER ===
"""
        return prompt