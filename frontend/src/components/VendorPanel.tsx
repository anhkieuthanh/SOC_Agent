import React, { useState, useEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { FolderPlus, Upload, Trash2, RefreshCw, FileText, ChevronDown, ChevronRight, CheckCircle2, XCircle, Loader2, Package, AlertCircle } from 'lucide-react';
import './VendorPanel.css';

interface VendorFolder {
  vendor_name: string;
  document_count: number;
  latest_upload: string | null;
}

interface VendorDoc {
  id: string;
  vendor_name: string;
  document_name: string;
  minio_path: string;
  hindsight_doc_id: string | null;
  file_hash: string;
  is_archived: boolean;
  ingestion_status: string | null;
  progress_step: string | null;
  ingestion_error: string | null;
  uploaded_at: string;
}

export const VendorPanel: React.FC = () => {
  const [folders, setFolders] = useState<VendorFolder[]>([]);
  const [expandedFolder, setExpandedFolder] = useState<string | null>(null);
  const [folderDocs, setFolderDocs] = useState<Record<string, VendorDoc[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Create folder modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newFolderName, setNewFolderName] = useState('');
  const [creating, setCreating] = useState(false);

  // Upload state per folder
  const [uploadingFolder, setUploadingFolder] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Polling for processing docs
  const pollingRef = useRef<number | null>(null);

  const fetchFolders = useCallback(async () => {
    try {
      setError(null);
      const res = await fetch('http://localhost:8000/api/vendors');
      if (!res.ok) throw new Error('Không thể tải danh sách hãng');
      const data = await res.json();
      setFolders(data);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchDocs = useCallback(async (vendorName: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/vendors/${encodeURIComponent(vendorName)}/documents`);
      if (!res.ok) throw new Error('Không thể tải tài liệu hãng');
      const data: VendorDoc[] = await res.json();
      setFolderDocs(prev => ({ ...prev, [vendorName]: data }));

      // Start polling if any doc is PROCESSING or PENDING
      const hasProcessing = data.some(d => d.ingestion_status === 'PROCESSING' || d.ingestion_status === 'PENDING');
      if (hasProcessing && !pollingRef.current) {
        pollingRef.current = window.setInterval(() => {
          fetchDocs(vendorName);
          fetchFolders();
        }, 3000);
      } else if (!hasProcessing && pollingRef.current) {
        clearInterval(pollingRef.current);
        pollingRef.current = null;
      }
    } catch (err) {
      console.error('Error fetching vendor docs:', err);
    }
  }, [fetchFolders]);

  useEffect(() => {
    fetchFolders();
    return () => {
      if (pollingRef.current) clearInterval(pollingRef.current);
    };
  }, [fetchFolders]);

  const handleToggleFolder = (vendorName: string) => {
    if (expandedFolder === vendorName) {
      setExpandedFolder(null);
      if (pollingRef.current) {
        clearInterval(pollingRef.current);
        pollingRef.current = null;
      }
    } else {
      setExpandedFolder(vendorName);
      fetchDocs(vendorName);
    }
  };

  const handleCreateFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFolderName.trim()) return;
    setCreating(true);
    try {
      const res = await fetch('http://localhost:8000/api/vendors/folders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vendor_name: newFolderName.trim() })
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Tạo thư mục hãng thất bại');
      }
      setNewFolderName('');
      setShowCreateModal(false);
      await fetchFolders();
    } catch (err: any) {
      alert(err.message);
    } finally {
      setCreating(false);
    }
  };
  const handleUploadClick = (vendorName: string) => {
    setUploadingFolder(vendorName);
    fileInputRef.current?.click();
  };

  const uploadFiles = async (files: FileList | File[], vendorName: string) => {
    setUploadingFolder(vendorName);
    const fileArray = Array.from(files);
    let successCount = 0;
    let errors: string[] = [];

    for (const file of fileArray) {
      const formData = new FormData();
      formData.append('file', file);
      try {
        const res = await fetch(`http://localhost:8000/api/vendors/${encodeURIComponent(vendorName)}/documents`, {
          method: 'POST',
          body: formData
        });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(`${file.name}: ${err.detail || 'Upload thất bại'}`);
        }
        successCount++;
      } catch (err: any) {
        errors.push(err.message);
      }
    }

    if (errors.length > 0) {
      alert(`Đã tải lên thành công ${successCount}/${fileArray.length} tài liệu.\nLỗi:\n${errors.join('\n')}`);
    }

    await fetchDocs(vendorName);
    await fetchFolders();
    setUploadingFolder(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0 || !uploadingFolder) return;
    await uploadFiles(files, uploadingFolder);
  };
  const handleRetryIngest = async (docId: string, vendorName: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/vendors/documents/${docId}/retry`, {
        method: 'POST'
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Không thể thử lại nạp tài liệu');
      }
      await fetchDocs(vendorName);
      await fetchFolders();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleDeleteDoc = async (docId: string, vendorName: string) => {
    if (!confirm('Bạn chắc chắn muốn xóa tài liệu này?')) return;
    try {
      const res = await fetch(`http://localhost:8000/api/vendors/documents/${docId}`, { method: 'DELETE' });
      if (!res.ok) throw new Error('Xóa thất bại');
      await fetchDocs(vendorName);
      await fetchFolders();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleDeleteFolder = async (vendorName: string) => {
    if (!confirm(`Xóa thư mục "${vendorName}"?`)) return;
    try {
      const res = await fetch(`http://localhost:8000/api/vendors/folders/${encodeURIComponent(vendorName)}`, { method: 'DELETE' });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Xóa thư mục thất bại');
      }
      setExpandedFolder(null);
      await fetchFolders();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const getStatusIcon = (status: string | null) => {
    switch (status) {
      case 'COMPLETED': return <CheckCircle2 size={14} className="status-icon completed" />;
      case 'FAILED': return <XCircle size={14} className="status-icon failed" />;
      case 'PROCESSING': return <Loader2 size={14} className="status-icon processing spin" />;
      case 'PENDING': return <RefreshCw size={14} className="status-icon pending" />;
      default: return null;
    }
  };

  const getStatusLabel = (status: string | null) => {
    switch (status) {
      case 'COMPLETED': return 'Đã nạp';
      case 'FAILED': return 'Lỗi nạp';
      case 'PROCESSING': return 'Đang xử lý...';
      case 'PENDING': return 'Đợi xử lý';
      default: return '';
    }
  };

  return (
    <div className="vendor-panel">
      <div className="vendor-panel-header">
        <div className="vendor-panel-title">
          <Package size={18} className="vendor-panel-icon" />
          <h3>Kho Tài Liệu Hãng</h3>
        </div>
        <button className="btn btn-primary btn-sm" onClick={() => setShowCreateModal(true)}>
          <FolderPlus size={14} />
          Tạo thư mục
        </button>
      </div>

      {error && (
        <div className="vendor-error-alert">
          <AlertCircle size={16} />
          <span>{error}</span>
          <button onClick={fetchFolders} className="retry-btn"><RefreshCw size={12} /></button>
        </div>
      )}

      {loading ? (
        <div className="vendor-loading">
          <RefreshCw size={24} className="spin text-muted" />
          <p>Đang tải...</p>
        </div>
      ) : folders.length === 0 ? (
        <div className="vendor-empty">
          <Package size={36} className="text-muted" />
          <p>Chưa có thư mục hãng nào.</p>
          <span className="vendor-empty-hint">Tạo thư mục hãng đầu tiên để bắt đầu nạp tài liệu kỹ thuật.</span>
        </div>
      ) : (
        <div className="vendor-folder-list">
          {folders.map(folder => {
            const isExpanded = expandedFolder === folder.vendor_name;
            const docs = folderDocs[folder.vendor_name] || [];

            return (
              <div key={folder.vendor_name} className={`vendor-folder-item ${isExpanded ? 'expanded' : ''}`}>
                <div className="folder-row" onClick={() => handleToggleFolder(folder.vendor_name)}>
                  <div className="folder-left">
                    {isExpanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                    <span className="folder-name">{folder.vendor_name}</span>
                    <span className="folder-count">{folder.document_count} tài liệu</span>
                  </div>
                  <div className="folder-actions" onClick={e => e.stopPropagation()}>
                    <button className="icon-btn upload" onClick={() => handleUploadClick(folder.vendor_name)} title="Tải lên tài liệu">
                      <Upload size={14} />
                    </button>
                    <button className="icon-btn delete" onClick={() => handleDeleteFolder(folder.vendor_name)} title="Xóa thư mục">
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>

                {isExpanded && (
                  <div className="folder-docs-container">
                    {docs.length === 0 ? (
                      <div className="folder-docs-empty">
                        <span>Thư mục trống. Tải lên tài liệu kỹ thuật của hãng.</span>
                      </div>
                    ) : (
                      <div className="folder-docs-list">
                        {docs.map(doc => (
                          <div key={doc.id} className={`doc-item ${doc.ingestion_status?.toLowerCase() || ''}`}>
                            <div className="doc-info">
                              <FileText size={14} className="doc-icon" />
                              <span className="doc-name" title={doc.document_name}>{doc.document_name}</span>
                            </div>
                            <div className="doc-meta">
                              <div className={`ingestion-badge ${doc.ingestion_status?.toLowerCase() || ''}`}>
                                {getStatusIcon(doc.ingestion_status)}
                                <span>{doc.ingestion_status === 'PROCESSING' && doc.progress_step ? doc.progress_step : getStatusLabel(doc.ingestion_status)}</span>
                              </div>
                              {doc.ingestion_status === 'FAILED' && doc.ingestion_error && (
                                <span className="error-tooltip" title={doc.ingestion_error}>
                                  <AlertCircle size={12} />
                                </span>
                              )}
                              {doc.ingestion_status === 'FAILED' && (
                                <button className="icon-btn retry-doc" onClick={() => handleRetryIngest(doc.id, folder.vendor_name)} title="Thử lại quá trình nạp">
                                  <RefreshCw size={12} />
                                </button>
                              )}
                              <button className="icon-btn delete-doc" onClick={() => handleDeleteDoc(doc.id, folder.vendor_name)} title="Xóa tài liệu">
                                <Trash2 size={12} />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                    
                    {/* Upload drop zone */}
                    <div 
                      className="folder-upload-zone"
                      onClick={() => handleUploadClick(folder.vendor_name)}
                      onDragOver={(e) => {
                        e.preventDefault();
                        e.currentTarget.classList.add('dragging');
                      }}
                      onDragLeave={(e) => {
                        e.preventDefault();
                        e.currentTarget.classList.remove('dragging');
                      }}
                      onDrop={async (e) => {
                        e.preventDefault();
                        e.currentTarget.classList.remove('dragging');
                        const files = e.dataTransfer.files;
                        if (files && files.length > 0) {
                          await uploadFiles(files, folder.vendor_name);
                        }
                      }}
                    >
                      <Upload size={16} />
                      <span>Kéo thả hoặc Click để tải lên tài liệu mới (.pdf, .docx, .xlsx, .pptx)</span>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        className="hidden-file-input"
        accept=".pdf,.docx,.xlsx,.xls,.pptx"
        onChange={handleFileSelected}
        multiple
      />

      {/* Create Folder Modal */}
      {showCreateModal && createPortal(
        <div className="modal-backdrop">
          <div className="modal-content vendor-modal glass-card animate-in">
            <h3 className="modal-title">
              <FolderPlus size={18} style={{ color: 'var(--primary)' }} />
              Tạo Thư Mục Hãng Mới
            </h3>
            <form onSubmit={handleCreateFolder}>
              <div className="form-group">
                <label className="form-label">Tên hãng / Nhà sản xuất</label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="Ví dụ: Cisco, HPE, Fortinet..."
                  value={newFolderName}
                  onChange={e => setNewFolderName(e.target.value)}
                  autoFocus
                  required
                />
              </div>
              <div className="modal-actions">
                <button type="button" className="btn btn-secondary" onClick={() => { setShowCreateModal(false); setNewFolderName(''); }} disabled={creating}>
                  Hủy
                </button>
                <button type="submit" className="btn btn-primary" disabled={creating || !newFolderName.trim()}>
                  {creating ? <><RefreshCw size={14} className="spin" /> Đang tạo...</> : 'Tạo thư mục'}
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
};
