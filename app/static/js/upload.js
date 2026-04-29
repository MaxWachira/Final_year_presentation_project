function getCSRFToken() {
    return document.querySelector('meta[name="csrf-token"]')?.content ||
           document.getElementById('csrf_token')?.value ||
           '';
}
document.addEventListener('DOMContentLoaded', function() {
    // ✅ Use config from HTML template (more reliable than data attributes)
    const config = window.uploadConfig || {};
    const UPLOAD_URL = config.uploadUrl || '';
    const STATUS_URL_BASE = config.statusUrlBase || '';
    const ADMIN_STATS_URL = config.adminStatsUrl || '';
    
    // DOM Elements
    const elements = {
        imageDropZone: document.getElementById('image-drop-zone'),
        imageFileInput: document.getElementById('image-file-input'),
        browseImagesBtn: document.getElementById('browse-images-btn'),
        imageMetadataForm: document.getElementById('image-metadata-form'),
        uploadImagesBtn: document.getElementById('upload-images-btn'),
        cancelImagesBtn: document.getElementById('cancel-images-btn'),
        imageProgress: document.getElementById('image-progress'),
        imageProgressBar: document.getElementById('image-progress-bar'),
        imageProgressText: document.getElementById('image-progress-text'),
        imageStatusMessage: document.getElementById('image-status-message'),
        
        documentDropZone: document.getElementById('document-drop-zone'),
        documentFileInput: document.getElementById('document-file-input'),
        browseDocsBtn: document.getElementById('browse-docs-btn'),
        documentMetadataForm: document.getElementById('document-metadata-form'),
        uploadDocsBtn: document.getElementById('upload-docs-btn'),
        cancelDocsBtn: document.getElementById('cancel-docs-btn'),
        documentProgress: document.getElementById('document-progress'),
        documentProgressBar: document.getElementById('document-progress-bar'),
        documentProgressText: document.getElementById('document-progress-text'),
        documentStatusMessage: document.getElementById('document-status-message'),
        documentChunkProgress: document.getElementById('document-chunk-progress'),
        chunkProgressBar: document.getElementById('chunk-progress-bar'),
        chunkProgressText: document.getElementById('chunk-progress-text'),
        
        refreshStatsBtn: document.getElementById('refresh-stats'),
        uploadHistory: document.getElementById('upload-history'),
        loader: document.getElementById('upload-loader'),
        loaderMessage: document.getElementById('loader-message')
    };
    
    let selectedImages = [];
    let selectedDocuments = [];
    let activePollers = new Map();
    
    initEventListeners();
    if (elements.refreshStatsBtn && ADMIN_STATS_URL) loadAdminStats();
    loadUploadHistory();
    
    function initEventListeners() {
        if (elements.browseImagesBtn) {
            elements.browseImagesBtn.addEventListener('click', () => elements.imageFileInput.click());
        }
        if (elements.browseDocsBtn) {
            elements.browseDocsBtn.addEventListener('click', () => elements.documentFileInput.click());
        }
        
        if (elements.imageFileInput) {
            elements.imageFileInput.addEventListener('change', (e) => handleFiles(e.target.files, 'image'));
        }
        if (elements.documentFileInput) {
            elements.documentFileInput.addEventListener('change', (e) => handleFiles(e.target.files, 'document'));
        }
        
        setupDragDrop(elements.imageDropZone, 'image');
        setupDragDrop(elements.documentDropZone, 'document');
        
        if (elements.uploadImagesBtn) {
            elements.uploadImagesBtn.addEventListener('click', uploadImages);
        }
        if (elements.uploadDocsBtn) {
            elements.uploadDocsBtn.addEventListener('click', uploadDocuments);
        }
        if (elements.cancelImagesBtn) {
            elements.cancelImagesBtn.addEventListener('click', resetImageForm);
        }
        if (elements.cancelDocsBtn) {
            elements.cancelDocsBtn.addEventListener('click', resetDocumentForm);
        }
        if (elements.refreshStatsBtn) {
            elements.refreshStatsBtn.addEventListener('click', loadAdminStats);
        }
    }

    
    function setupDragDrop(dropZone, type) {
        if (!dropZone) return;
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
            dropZone.addEventListener(eventName, (e) => {
                e.preventDefault();
                e.stopPropagation();
                if (eventName === 'dragover') dropZone.classList.add('dragover');
                else dropZone.classList.remove('dragover');
            }, false);
        });
        dropZone.addEventListener('drop', (e) => {
            handleFiles(e.dataTransfer.files, type);
        }, false);
        dropZone.addEventListener('click', () => {
            if (type === 'image' && elements.imageFileInput) elements.imageFileInput.click();
            else if (type === 'document' && elements.documentFileInput) elements.documentFileInput.click();
        });
    }
    
    
    function handleFiles(files, type) {
        const validFiles = Array.from(files).filter(file => {
            if (type === 'image') {
                return ['image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(file.type);
            } else {
                return ['.docx', '.pdf', '.txt', '.md'].some(ext => file.name.toLowerCase().endsWith(ext));
            }
        });
        
        if (validFiles.length === 0) {
            showToast('No valid files selected', 'error');
            return;
        }
        
        if (type === 'image') {
            selectedImages = validFiles;
            elements.imageMetadataForm.classList.remove('d-none');
            elements.imageDropZone.classList.add('d-none');
        } else {
            selectedDocuments = validFiles;
            elements.documentMetadataForm.classList.remove('d-none');
            elements.documentDropZone.classList.add('d-none');
        }
    }
    
    function resetImageForm() {
        elements.imageMetadataForm.classList.add('d-none');
        elements.imageDropZone.classList.remove('d-none');
        elements.imageFileInput.value = '';
        selectedImages = [];
        elements.imageProgress.classList.add('d-none');
        elements.imageStatusMessage.textContent = '';
    }
    
    function resetDocumentForm() {
        elements.documentMetadataForm.classList.add('d-none');
        elements.documentDropZone.classList.remove('d-none');
        elements.documentFileInput.value = '';
        selectedDocuments = [];
        elements.documentProgress.classList.add('d-none');
        elements.documentStatusMessage.textContent = '';
        elements.documentChunkProgress.classList.add('d-none');
    }
    async function uploadImages() {
    if (selectedImages.length === 0 || !UPLOAD_URL) return;
    
    showLoader('Uploading to Cloudinary...');
    elements.imageProgress.classList.remove('d-none');
    elements.uploadImagesBtn.disabled = true;
    
    const description = document.getElementById('image-description')?.value || '';
    const tags = document.getElementById('image-tags')?.value || '';
    
    for (let i = 0; i < selectedImages.length; i++) {
        const file = selectedImages[i];
        const progressPercent = Math.round(((i + 1) / selectedImages.length) * 100);
        updateProgress(elements.imageProgressBar, elements.imageProgressText, progressPercent);
        
        try {
            const formData = new FormData();
            formData.append('file', file);
            formData.append('description', description);
            formData.append('tags', tags);
            const csrfToken = 
             document.querySelector('meta[name="csrf-token"]')?.content ||
            document.querySelector('[name=csrf_token]')?.value ||
                '';
       
            const response = await fetch(UPLOAD_URL, {
                method: 'POST',
                body: formData,
                credentials: 'same-origin',
                headers: {
                    'X-CSRFToken': csrfToken
                }

            });
            console.log('Upload response:', {
                status: response.status,
                statusText: response.statusText,
                contentType: response.headers.get('content-type'),
                redirected: response.redirected,
                url: response.url
            });
            
            if (response.redirected) {
                throw new Error(`Request redirected to ${response.url} - you may need to log in`);
            }

            if (!response.ok) {
                const errorText = await response.text(); // Read as text first
                console.error('Server error response:', errorText.substring(0, 500));
                throw new Error(`Upload failed: ${response.status} ${response.statusText}`);
            }
            
            // ✅ Verify Content-Type is JSON before parsing
            const contentType = response.headers.get('content-type');
            if (!contentType || !contentType.includes('application/json')) {
                const preview = await response.text();
                console.error('Expected JSON, got:', contentType);
                console.error('Response preview:', preview.substring(0, 200));
                throw new Error(`Server returned ${contentType} instead of JSON`);
            }
            
            const result = await response.json();
            
            if (result.success && result.data) {
                const { id, content_type, status } = result.data;
                pollUploadStatus(id, content_type);
                addToHistory({
                    type: content_type,
                    id: id,
                    filename: file.name,
                    status: status,
                    timestamp: new Date().toISOString(),
                    description: result.data.description,
                    tags: result.data.tags
                });
                
                elements.imageStatusMessage.innerHTML = 
                    `<span class="text-success">✓ ${file.name} uploaded</span>`;
            } else {
                throw new Error(result.error || 'Upload failed');
            }
        } catch (error) {
            console.error('Image upload error:', error);
            elements.imageStatusMessage.innerHTML = 
                `<span class="text-danger">❌ ${file.name}: ${error.message}</span>`;
        }
    }
    
    hideLoader();
    resetImageForm();
    showToast(`✓ ${selectedImages.length} image(s) uploaded!`, 'success');
    if (elements.refreshStatsBtn) loadAdminStats();
}
    async function uploadDocuments() {
        if (selectedDocuments.length === 0 || !UPLOAD_URL) {
        console.warn('No documents selected or UPLOAD_URL missing');
        return;
    }   
        showLoader('Uploading & processing documents...');
        elements.documentProgress.classList.remove('d-none');
        elements.uploadDocsBtn.disabled = true;
        
        const title = document.getElementById('document-title')?.value || '';
        const description = document.getElementById('document-description')?.value || '';
        
        for (let i = 0; i < selectedDocuments.length; i++) {
            const file = selectedDocuments[i];
            const progressPercent = Math.round(((i + 1) / selectedDocuments.length) * 100);
            updateProgress(elements.documentProgressBar, elements.documentProgressText, progressPercent);
            
            try {
                const formData = new FormData();
                formData.append('file', file);
                formData.append('title', title);
                formData.append('description', description);

                 const response = await fetch(UPLOAD_URL, {
                method: 'POST',
                headers: {
                    'X-CSRFToken': getCSRFToken()
                },
                body: formData  // ✅ formData is now defined!
            });
                
                const contentType = response.headers.get('content-type');
                if (!contentType || !contentType.includes('application/json')) {
                    const errorText = await response.text();
                    console.error('❌ Server returned non-JSON:', {
                        status: response.status,
                        contentType: contentType,
                        preview: errorText.substring(0, 300)
                });
                
                       const match = errorText.match(/<title>(.*?)<\/title>/i) || 
                             errorText.match(/<h1>(.*?)<\/h1>/i);
                       const errorMsg = match ? match[1] : `Server returned ${response.status} ${response.statusText}`;
                
                       throw new Error(`Server error: ${errorMsg}`);
            }           
                const result = await response.json();          
                if (result.success && result.data) {
                    const { id, content_type, status, processing } = result.data;
                    
                    if (processing === 'async') {
                        pollUploadStatus(id, content_type);
                    }
                    
                    addToHistory({
                        type: content_type,
                        id: id,
                        filename: file.name,
                        status: status,
                        timestamp: new Date().toISOString()
                    });
                    
                    elements.documentStatusMessage.innerHTML = 
                        `<span class="text-success">✓ ${file.name} uploaded</span>`;
                } else {
                    throw new Error(result.error || 'Upload failed');
                }
            } catch (error) {
                console.error('Document upload error:', error);
                elements.documentStatusMessage.innerHTML = 
                    `<span class="text-danger">❌ ${file.name}: ${error.message}</span>`;
            }
        }
        
        
        hideLoader();
        resetDocumentForm();
        showToast(`✓ ${selectedDocuments.length} document(s) uploaded!`, 'success');
        if (elements.refreshStatsBtn) loadAdminStats();
    }
    
    // ✅ FIX: Status polling matches API response structure
    function pollUploadStatus(itemId, contentType) {
        if (!STATUS_URL_BASE) {
            console.error('STATUS_URL_BASE is not defined - cannot poll upload status');
            return;}
        
        const poll = async () => {
            try {
                // ✅ Build URL by replacing placeholder
                const statusUrl = STATUS_URL_BASE.replace(/__ID__|<id>/, itemId) + `?type=${contentType}`;
                console.log('Polling status at:', statusUrl);
                const response = await fetch(statusUrl, { credentials: 'same-origin', headers:{'Accept': 'application/json'} });
                if (!response.ok) {
                    const errorText = await response.text();
                   throw new Error ('HTTP ${response.status}:  ${response.statusText} - ${errorText.substring(0, 100)}');  }
                const result = await response.json();
                
                if (result.success && result.data) {
                    const { status, embedding_count, num_chunks, progress_percent, error_message } = result.data;

                    if (contentType === 'document' && elements.documentChunkProgress) {
                        elements.documentChunkProgress.classList.remove('d-none');
                        if (progress_percent !== undefined) {
                            elements.chunkProgressBar.style.width = `${progress_percent}%`;
                            elements.chunkProgressText.textContent = 
                                num_chunks ? `${embedding_count || 0}/${num_chunks} chunks` : 'Processing...';
                        }
                    }

                    updateHistoryStatus(itemId, contentType, status, error_message);

                    if (status === 'completed' || status === 'failed') {
                        if (activePollers.has(itemId)) {
                            clearInterval(activePollers.get(itemId));
                            activePollers.delete(itemId);
                        }
                        if (status === 'completed') {
                            showToast('✓ Processing complete!', 'success');
                        } else if (error_message) {
                            showToast(`❌ Error: ${error_message}`, 'error');
                        }
                    }
                }
            } catch (error) {
                console.warn('Status poll error:', error);
                    if (activePollers.has(itemId)) {
                        clearInterval(activePollers.get(itemId));
                        activePollers.delete(itemId);
                    }
                    showToast(`❌ Status poll failed: ${error.message}`, 'error');

            }
        };

        const intervalId = setInterval(poll, 3000);
        activePollers.set(itemId, intervalId);

        poll();
    }
    
    function updateProgress(progressBar, textElement, percent, message = '') {
        if (!progressBar || !textElement) return;
        progressBar.style.width = `${percent}%`;
        progressBar.setAttribute('aria-valuenow', percent);
        textElement.textContent = `${percent}%${message ? ` - ${message}` : ''}`;
    }
    
    function updateHistoryStatus(itemId, contentType, newStatus, errorMessage = '') {
        const statusEl = document.getElementById(`status-${contentType}-${itemId}`);
        if (statusEl) {
            statusEl.className = `status-badge status-${newStatus}`;
            statusEl.textContent = errorMessage ? `❌ ${errorMessage}` : newStatus;
        }
    }
    
    function addToHistory(item) {
        if (!elements.uploadHistory) return;
        
        // Remove placeholder if present
        if (elements.uploadHistory.querySelector('.text-center')) {
            elements.uploadHistory.innerHTML = '';
        }
        
        const historyItem = document.createElement('div');
        historyItem.className = 'list-group-item list-group-item-action';
        historyItem.innerHTML = `
            <div class="d-flex w-100 justify-content-between align-items-center">
                <div class="d-flex align-items-center gap-3">
                    <span class="fs-4">${item.type === 'image' ? '🖼️' : '📄'}</span>
                    <div>
                        <h6 class="mb-0">${item.filename}</h6>
                        <small class="text-muted">${new Date(item.timestamp).toLocaleTimeString()}</small>
                        ${item.description ? `<small class="d-block text-muted">${item.description}</small>` : ''}
                        ${item.tags?.length ? `<small class="text-muted">${item.tags.map(t => `#${t}`).join(' ')}</small>` : ''}
                    </div>
                </div>
                <span class="status-badge status-${item.status}" id="status-${item.type}-${item.id}">
                    ${item.status}
                </span>
            </div>
        `;
        
        elements.uploadHistory.prepend(historyItem);
    }
    
    async function loadUploadHistory(filter = 'all') {
        // Placeholder - implement API endpoint if needed
        if (!elements.uploadHistory) return;
        elements.uploadHistory.innerHTML = `
            <div class="text-center text-muted py-4">
                <i class="fas fa-history fa-2x mb-2"></i>
                <p>Upload history appears here after uploads.</p>
                <small class="text-muted">Filter: ${filter}</small>
            </div>
        `;
    }
    
    async function loadAdminStats() {
        if (!elements.refreshStatsBtn || !ADMIN_STATS_URL) return;
        
        try {
            elements.refreshStatsBtn.disabled = true;
            elements.refreshStatsBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            
            const response = await fetch(ADMIN_STATS_URL, { credentials: 'same-origin' });
            const result = await response.json();
            
            if (result.success && result.data) {
                const stats = result.data;
                document.getElementById('stat-images-total').textContent = stats.images?.total || 0;
                document.getElementById('stat-docs-total').textContent = stats.documents?.total || 0;
                document.getElementById('stat-embeddings-total').textContent = stats.embeddings?.total || 0;
                document.getElementById('stat-users-active').textContent = stats.users?.active_today || 0;
            }
        } catch (error) {
            console.error('Failed to load admin stats:', error);
        } finally {
            elements.refreshStatsBtn.disabled = false;
            elements.refreshStatsBtn.innerHTML = '<i class="fas fa-sync-alt"></i> Refresh';
        }
    }
    
    function showLoader(message = 'Processing...') {
        if (elements.loader) {
            elements.loaderMessage.textContent = message;
            elements.loader.classList.remove('d-none');
        }
    }
    
    function hideLoader() {
        if (elements.loader) {
            elements.loader.classList.add('d-none');
        }
    }
    
    function showToast(message, type = 'info') {
        const toast = document.createElement('div');
        toast.className = `toast align-items-center text-white bg-${type === 'error' ? 'danger' : type === 'success' ? 'success' : 'primary'} border-0 position-fixed bottom-0 end-0 m-3`;
        toast.setAttribute('role', 'alert');
        toast.style.zIndex = '10000';
        toast.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">${message}</div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" onclick="this.parentElement.parentElement.remove()"></button>
            </div>
        `;
        document.body.appendChild(toast);
        setTimeout(() => toast.remove(), 5000);
    }
});