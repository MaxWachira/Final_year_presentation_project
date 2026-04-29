// app/static/js/chat.js
// Designed to work with chat.html Bootstrap structure

class ChatInterface {
    constructor() {
        // API Configuration
        this.apiEndpoint = '/search/chat/stream';
        
        // Default Settings (Sensible defaults - 95% users won't change)
        this.searchType = 'hybrid';
        this.contentType = null;
        this.topK = 5;
        this.conversationId = null;
        this.isStreaming = false;
        
        // DOM Elements (Matching your chat.html structure)
        this.chatForm = document.getElementById('chat-form');
        this.chatInput = document.getElementById('chat-input');
        this.chatMessages = document.getElementById('chat-messages');
        this.typingIndicator = document.getElementById('typing-indicator');
        this.sendBtn = document.getElementById('send-btn');
        this.clearChatBtn = document.getElementById('clear-chat-btn');
        this.newConversationBtn = document.getElementById('new-conversation-btn');
        this.sourcesModal = document.getElementById('sourcesModal');
        this.sourcesContent = document.getElementById('sources-content');
        this.conversationList = document.getElementById('conversation-list');
        this.uploadNotice = document.getElementById('upload-notice');
        
        // State
        this.currentSources = [];
        this.messageCounter = 0;
        
        this.init();
    }
    
    init() {
        this.bindEvents();
        this.loadPreferences();
        this.loadConversationFromStorage();
        console.log('✅ Chat interface initialized');
    }
    
    bindEvents() {
        // Chat form submission
        if (this.chatForm) {
            this.chatForm.addEventListener('submit', (e) => this.handleSubmit(e));
        }
        
        // Clear chat button
        if (this.clearChatBtn) {
            this.clearChatBtn.addEventListener('click', () => this.clearConversation());
        }
        
        // New conversation button
        if (this.newConversationBtn) {
            this.newConversationBtn.addEventListener('click', () => this.startNewConversation());
        }
        
        // Enter to send (Shift+Enter for new line)
        if (this.chatInput) {
            this.chatInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.chatForm.dispatchEvent(new Event('submit'));
                }
            });
            
            // Auto-resize textarea
            this.chatInput.addEventListener('input', () => {
                this.chatInput.style.height = 'auto';
                this.chatInput.style.height = Math.min(this.chatInput.scrollHeight, 150) + 'px';
            });
        }
        
        // Sources modal cleanup
        if (this.sourcesModal) {
            this.sourcesModal.addEventListener('hidden.bs.modal', () => {
                this.sourcesContent.innerHTML = '';
            });
        }
    }
    
    loadPreferences() {
        const prefs = localStorage.getItem('chat_preferences');
        if (prefs) {
            const { searchType, contentType, topK } = JSON.parse(prefs);
            this.searchType = searchType || 'hybrid';
            this.contentType = contentType || null;
            this.topK = topK || 5;
        }
    }

    getCSRFToken() {
        return document.querySelector('meta[name="csrf-token"]')?.content ||
               document.querySelector('[name=csrf_token]')?.value ||
               '';
    }
    
    savePreferences() {
        localStorage.setItem('chat_preferences', JSON.stringify({
            searchType: this.searchType,
            contentType: this.contentType,
            topK: this.topK
        }));
    }
    
    loadConversationFromStorage() {
        this.conversationId = localStorage.getItem('current_conversation_id');
    }
    saveConversationToStorage() {
        if (this.conversationId) {
            localStorage.setItem('current_conversation_id', this.conversationId);
        }
    } 
    handleSubmit(e) {
        e.preventDefault();
        
        const query = this.chatInput.value.trim();
        if (!query || this.isStreaming) {
            return;
        }
        
        // Add user message to UI
        this.addMessage('user', query);
        this.chatInput.value = '';
        this.chatInput.style.height = 'auto';
        
        // Hide upload notice after first message
        if (this.uploadNotice) {
            this.uploadNotice.style.display = 'none';
            localStorage.setItem('has_uploaded_documents', 'true');
        }
        
        // Stream response from API
        this.streamChat(query);
    }
    
    async streamChat(query) {
        this.isStreaming = true;
        this.setLoadingState(true);
        this.showTypingIndicator();
        
        // Create placeholder for assistant message
        const assistantMessageEl = this.addMessage('assistant', '', true);
        const messageBubbleEl = assistantMessageEl.querySelector('.message-bubble');
        
        let fullResponse = '';
        let receivedSources = false;
        
        try {
            const csrfToken = this.getCSRFToken();
            const response = await fetch(this.apiEndpoint, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({
                    query: query,
                    conversation_id: this.conversationId,
                    search_type: this.searchType,
                    content_type: this.contentType,
                    top_k: this.topK
                })
            });
            
            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
                throw new Error(errorData.error || `HTTP ${response.status}`);
            }
            
            // Handle SSE stream
            const reader = response.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let buffer = '';
            
            while (true) {
                const { done, value } = await reader.read();
                
                if (done) {
                    break;
                }
                
                buffer += decoder.decode(value, { stream: true });
                
                // Process complete SSE events
                const events = buffer.split('\n\n');
                buffer = events.pop() || '';
                
                for (const event of events) {
                    if (!event.trim()) continue;
                    
                    const lines = event.split('\n');
                    let eventType = 'message';
                    let eventData = '';
                    
                    for (const line of lines) {
                        if (line.startsWith('event:')) {
                            eventType = line.replace('event:', '').trim();
                        } else if (line.startsWith('data:')) {
                            eventData = line.replace('data:', '').trim();
                        }
                    }
                    
                    // Handle different event types
                    if (eventType === 'sources') {
                        const sourcesData = JSON.parse(eventData);
                        this.currentSources = sourcesData.sources || [];
                        receivedSources = true;
                        this.showSourcesButton(this.currentSources.length);
                    } else if (eventType === 'error') {
                        const errorData = JSON.parse(eventData);
                        throw new Error(errorData.error);
                    } else if (eventType === 'metadata') {
                         const metadata = JSON.parse(eventData);
                         if (metadata.type === 'campus_directions') {
                         const { origin, destination } = metadata;
                         window.location.href = `/maps?origin=${encodeURIComponent(origin)}&destination=${encodeURIComponent(destination)}`;
                             return;
                            }
                    } else {
                        // Default event = LLM token chunk
                        fullResponse += eventData;
                        this.updateMessageContent(messageBubbleEl, fullResponse);
                        this.scrollToBottom();
                    }
                }
            }
            
            // Mark message as complete
            assistantMessageEl.classList.remove('streaming');
            
            // Show sources button if we received sources
            if (receivedSources && this.currentSources.length > 0) {
                this.showSourcesButton(this.currentSources.length);
            }
            
        } catch (error) {
            console.error('Chat stream error:', error);
            this.updateMessageContent(
                messageBubbleEl, 
                `⚠️ <strong>Error:</strong> ${this.escapeHtml(error.message)}`
            );
            assistantMessageEl.classList.add('error');
        } finally {
            this.isStreaming = false;
            this.setLoadingState(false);
            this.hideTypingIndicator();
        }
    }
    
    addMessage(role, content, isStreaming = false) {
        this.messageCounter++;
        
        const messageWrapper = document.createElement('div');
        messageWrapper.className = `message-wrapper message-${role === 'user' ? 'user' : 'ai'} ${isStreaming ? 'streaming' : ''}`;
        messageWrapper.id = `message-${this.messageCounter}`;
        
        const avatarIcon = role === 'user' ? 'fa-user' : 'fa-robot';
        
        messageWrapper.innerHTML = `
            <div class="message-avatar">
                <i class="fas ${avatarIcon}"></i>
            </div>
            <div class="message-content">
                <div class="message-bubble">
                    ${content ? this.formatMessage(content) : '<span class="typing-dots">...</span>'}
                </div>
            </div>
        `;
        
        this.chatMessages.appendChild(messageWrapper);
        this.scrollToBottom();
        
        return messageWrapper;
    }
    
    updateMessageContent(element, content) {
        element.innerHTML = this.formatMessage(content);
        this.scrollToBottom();
    }
    
    formatMessage(content) {
        // Simple markdown-like formatting
        let formatted = this.escapeHtml(content);
        formatted = formatted.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        formatted = formatted.replace(/\*(.*?)\*/g, '<em>$1</em>');
        formatted = formatted.replace(/`(.*?)`/g, '<code>$1</code>');
        formatted = formatted.replace(/\n/g, '<br>');
        return formatted;
    }
    
    showSourcesButton(count) {
        // Add a sources button to the last assistant message
        const lastMessage = this.chatMessages.querySelector('.message-ai:last-child');
        if (!lastMessage) return;
        
        let sourcesMeta = lastMessage.querySelector('.sources-meta');
        if (!sourcesMeta) {
            sourcesMeta = document.createElement('div');
            sourcesMeta.className = 'sources-meta mt-2';
            lastMessage.querySelector('.message-content').appendChild(sourcesMeta);
        }
        
        sourcesMeta.innerHTML = `
            <button class="btn btn-sm btn-outline-primary" data-bs-toggle="modal" data-bs-target="#sourcesModal" onclick="chat.showSourcesInModal()">
                <i class="fas fa-book me-1"></i> View Sources (${count})
            </button>
        `;
    }
    
    showSourcesInModal() {
        if (!this.sourcesContent || this.currentSources.length === 0) {
            return;
        }
        
        const sourcesHtml = this.currentSources.map((source, index) => {
            const type = source.content_type || 'document';
            const icon = type === 'image' ? 'fa-image' : 'fa-file-alt';
            const title = source.document_name || source.filename || `Source ${index + 1}`;
            const snippet = source.text_content || source.chunk_text || '';
            const score = source.score ? `<span class="badge bg-secondary float-end">Score: ${source.score.toFixed(3)}</span>` : '';
            
            return `
                <div class="source-card card mb-3">
                    <div class="card-body">
                        <div class="d-flex align-items-center mb-2">
                            <i class="fas ${icon} fa-lg me-2 text-primary"></i>
                            <h6 class="mb-0">${this.escapeHtml(title)}</h6>
                            ${score}
                        </div>
                        <p class="text-muted small mb-0">${this.escapeHtml(snippet.substring(0, 200))}${snippet.length > 200 ? '...' : ''}</p>
                        ${source.document_id ? `
                            <div class="mt-2">
                                <small class="text-muted">
                                    <i class="fas fa-tag me-1"></i>ID: ${source.document_id}
                                    <span class="mx-2">|</span>
                                    <i class="fas fa-layer-group me-1"></i>${type}
                                </small>
                            </div>
                        ` : ''}
                    </div>
                </div>
            `;
        }).join('');
        
        this.sourcesContent.innerHTML = `
            <div class="alert alert-info mb-3">
                <i class="fas fa-info-circle me-2"></i>
                These documents were used to generate the response above.
            </div>
            ${sourcesHtml}
        `;
        
        // Show modal using Bootstrap
        const modal = new bootstrap.Modal(this.sourcesModal);
        modal.show();
    }
    
    clearConversation() {
        if (!confirm('Are you sure you want to clear this conversation?')) {
            return;
        }
        
        this.conversationId = null;
        localStorage.removeItem('current_conversation_id');
        this.chatMessages.innerHTML = `
            <div class="message-wrapper message-ai">
                <div class="message-avatar">
                    <i class="fas fa-robot"></i>
                </div>
                <div class="message-content">
                    <div class="message-bubble">
                        <p class="mb-2">👋 Conversation cleared! How can I help you?</p>
                    </div>
                    <div class="message-meta">
                        <small class="text-muted">${new Date().toLocaleTimeString()}</small>
                    </div>
                </div>
            </div>
        `;
        this.currentSources = [];
        this.messageCounter = 0;
    }
    
    startNewConversation() {
        this.clearConversation();
        this.saveConversationToStorage();
    }
    
    showTypingIndicator() {
        if (this.typingIndicator) {
            this.typingIndicator.classList.remove('d-none');
        }
        this.scrollToBottom();
    }
    
    hideTypingIndicator() {
        if (this.typingIndicator) {
            this.typingIndicator.classList.add('d-none');
        }
    }
    
    setLoadingState(isLoading) {
        if (this.sendBtn) {
            this.sendBtn.disabled = isLoading;
            if (isLoading) {
                this.sendBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            } else {
                this.sendBtn.innerHTML = '<i class="fas fa-paper-plane"></i>';
            }
        }
        
        if (this.chatInput) {
            this.chatInput.disabled = isLoading;
        }
    }
    
    scrollToBottom() {
        if (this.chatMessages) {
            this.chatMessages.scrollTop = this.chatMessages.scrollHeight;
        }
    }
    
    escapeHtml(text) {
        if (!text) return '';
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
    
    // Debug helper (accessible from console)
    debugSearch(query) {
        console.log('🔍 Debug search:', query);
        return fetch('/search/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                query: query,
                search_type: this.searchType,
                top_k: 10
            })
        }).then(res => res.json()).then(data => {
            console.log('Search results:', data);
            return data;
        });
    }
}

// Initialize when DOM is ready
let chat = null;

document.addEventListener('DOMContentLoaded', () => {
    chat = new ChatInterface();
    
    // Expose to window for debugging
    window.chat = chat;
    
    console.log('💬 Chat ready. Debug commands:');
    console.log('  chat.debugSearch("query") - Test retrieval');
    console.log('  chat.clearConversation() - Reset chat');
    console.log('  chat.searchType = "vector" - Change search type');
});

// Handle page unload
window.addEventListener('beforeunload', () => {
    // Save state if needed
});