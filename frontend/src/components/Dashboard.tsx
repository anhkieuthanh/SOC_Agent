import React, { useState, useEffect } from 'react';
import { Plus, Briefcase, FileCheck, RefreshCw, DollarSign, Clock, FileText, Upload, AlertCircle, Settings, Key, Trash2, ChevronLeft, ChevronRight, Eye, ToggleLeft, ToggleRight, FolderOpen } from 'lucide-react';
import { VendorPanel } from './VendorPanel';
import './Dashboard.css';

interface Project {
  id: string;
  name: string;
  customer_name: string;
  status: string;
  created_at: string;
  elapsed_time_seconds: number | null;
  api_cost: number;
  rfp_file_minio_path: string | null;
  result_file_minio_path: string | null;
  zip_file_minio_path: string | null;
  total_rows: number;
  processed_rows: number;
}

interface PreviewItem {
  id: string;
  type: string;
  name: string;
  headers: string[];
  preview_rows: string[][];
  candidate_mapping: {
    req_col: number;
    status_col: number;
    resp_col: number;
  };
  skip: boolean;
}

interface PreviewResponse {
  temp_file_path: string;
  items: PreviewItem[];
}

interface DashboardProps {
  onSelectProject: (projectId: string) => void;
}

export const Dashboard: React.FC<DashboardProps> = ({ onSelectProject }) => {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  
  // Modal states
  const [modalOpen, setModalOpen] = useState(false);
  const [projectName, setProjectName] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [targetVendor, setTargetVendor] = useState('');
  const [availableVendors, setAvailableVendors] = useState<string[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Wizard states
  const [wizardStep, setWizardStep] = useState<1 | 2>(1);
  const [previewing, setPreviewing] = useState(false);
  const [previewItems, setPreviewItems] = useState<PreviewItem[]>([]);
  const [tempFilePath, setTempFilePath] = useState<string | null>(null);
  const [columnMappings, setColumnMappings] = useState<Record<string, { req_col: number; status_col: number; resp_col: number; skip: boolean }>>({});

  // Tab State: 'projects', 'vendors', or 'settings'
  const [activeTab, setActiveTab] = useState<'projects' | 'vendors' | 'settings'>('projects');

  // LlamaParse Key settings states
  const [keys, setKeys] = useState<any[]>([]);
  const [newKey, setNewKey] = useState('');
  const [addingKey, setAddingKey] = useState(false);
  const [keysLoading, setKeysLoading] = useState(false);
  const [keysError, setKeysError] = useState<string | null>(null);

  const fetchKeys = async () => {
    try {
      setKeysLoading(true);
      setKeysError(null);
      const response = await fetch('http://localhost:8000/api/settings/llamaparse-keys');
      if (!response.ok) throw new Error('Không thể tải danh sách API Key');
      const data = await response.json();
      setKeys(data);
    } catch (err: any) {
      setKeysError(err.message || 'Lỗi tải API Key');
    } finally {
      setKeysLoading(false);
    }
  };

  const handleAddKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKey.trim()) return;
    setAddingKey(true);
    try {
      const response = await fetch('http://localhost:8000/api/settings/llamaparse-keys', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: newKey.trim() })
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Thêm API Key thất bại');
      }
      setNewKey('');
      await fetchKeys();
    } catch (err: any) {
      alert(err.message);
    } finally {
      setAddingKey(false);
    }
  };

  const handleDeleteKey = async (id: string) => {
    if (!confirm('Bạn có chắc chắn muốn xóa API Key này không?')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/settings/llamaparse-keys/${id}`, {
        method: 'DELETE'
      });
      if (!response.ok) throw new Error('Xóa API Key thất bại');
      await fetchKeys();
    } catch (err: any) {
      alert(err.message);
    }
  };

  useEffect(() => {
    if (activeTab === 'settings') {
      fetchKeys();
    }
  }, [activeTab]);

  const fetchProjects = async (showLoading = false) => {
    try {
      if (showLoading) setLoading(true);
      setError(null);
      const response = await fetch('http://localhost:8000/api/projects');
      if (!response.ok) {
        throw new Error('Failed to fetch projects');
      }
      const data = await response.json();
      setProjects(data);
    } catch (err: any) {
      setError(err.message || 'An error occurred');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProjects(true); // Lần đầu: hiển thị loading
    const interval = setInterval(() => fetchProjects(false), 10000); // Poll: không nháy loading
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    const fetchVendors = async () => {
      try {
        const response = await fetch('http://localhost:8000/api/vendors');
        if (response.ok) {
          const data = await response.json();
          setAvailableVendors(data.map((v: any) => v.vendor_name));
        }
      } catch (err) {
        console.error("Failed to fetch vendors:", err);
      }
    };
    fetchVendors();
  }, []);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setSelectedFile(file);
      setSubmitError(null);

      // Auto-trigger preview
      setPreviewing(true);
      setPreviewItems([]);

      const formData = new FormData();
      formData.append('file', file);

      // Nếu đã có temp file cũ, truyền kèm để dọn dẹp
      let url = 'http://localhost:8000/api/projects/preview';
      if (tempFilePath) {
        url += `?old_temp_file_path=${encodeURIComponent(tempFilePath)}`;
      }

      try {
        const response = await fetch(url, {
          method: 'POST',
          body: formData,
        });

        if (!response.ok) {
          const errData = await response.json();
          throw new Error(errData.detail || 'Phân tích tệp thất bại.');
        }

        const data: PreviewResponse = await response.json();
        setTempFilePath(data.temp_file_path);
        setPreviewItems(data.items);

        // Khởi tạo column mappings mặc định từ candidate_mapping
        const mappings: Record<string, { req_col: number; status_col: number; resp_col: number; skip: boolean }> = {};
        data.items.forEach((item) => {
          mappings[item.id] = {
            req_col: item.candidate_mapping.req_col,
            status_col: item.candidate_mapping.status_col,
            resp_col: item.candidate_mapping.resp_col,
            skip: item.skip,
          };
        });
        setColumnMappings(mappings);

        // Tự động chuyển sang bước 2
        setWizardStep(2);
      } catch (err: any) {
        setSubmitError(err.message || 'Không thể phân tích cấu trúc tệp.');
      } finally {
        setPreviewing(false);
      }
    }
  };

  const handleToggleSkip = (itemId: string) => {
    setColumnMappings((prev) => ({
      ...prev,
      [itemId]: {
        ...prev[itemId],
        skip: !prev[itemId].skip,
      },
    }));
  };

  const handleColumnChange = (itemId: string, field: 'req_col' | 'status_col' | 'resp_col', value: number) => {
    setColumnMappings((prev) => ({
      ...prev,
      [itemId]: {
        ...prev[itemId],
        [field]: value,
      },
    }));
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectName || !customerName || !targetVendor || !tempFilePath) {
      setSubmitError('Vui lòng điền đầy đủ thông tin và tải lên tệp RFP.');
      return;
    }

    setSubmitting(true);
    setSubmitError(null);

    const formData = new FormData();
    formData.append('name', projectName);
    formData.append('customer_name', customerName);
    formData.append('target_vendor', targetVendor);
    formData.append('temp_file_path', tempFilePath);
    formData.append('column_mapping', JSON.stringify(columnMappings));

    try {
      const response = await fetch('http://localhost:8000/api/projects', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errData = await response.json();
        throw new Error(errData.detail || 'Không thể tạo dự án thầu.');
      }

      const newProject = await response.json();
      setProjects((prev) => [newProject, ...prev]);
      
      // Reset form
      setProjectName('');
      setCustomerName('');
      setTargetVendor('');
      setSelectedFile(null);
      setPreviewItems([]);
      setTempFilePath(null);
      setColumnMappings({});
      setWizardStep(1);
      setModalOpen(false);
      
      // Chuyển trực tiếp tới Workspace dự án mới
      onSelectProject(newProject.id);
    } catch (err: any) {
      setSubmitError(err.message || 'Có lỗi xảy ra khi tải lên dự án.');
    } finally {
      setSubmitting(false);
    }
  };

  // Tính toán KPIs
  const totalProjects = projects.length;
  const completedProjects = projects.filter((p) => p.status === 'COMPLETED').length;
  const processingProjects = projects.filter((p) => p.status === 'PROCESSING').length;
  const totalCost = projects.reduce((sum, p) => sum + p.api_cost, 0);

  return (
    <div className="dashboard-container">
      <div className="dashboard-main-panel">
          {/* Tabs Switcher */}
          <div className="dashboard-tabs">
            <button 
              className={`dashboard-tab ${activeTab === 'projects' ? 'active' : ''}`}
              onClick={() => setActiveTab('projects')}
            >
              <Briefcase size={16} />
              Dự Án Thầu
            </button>
            <button 
              className={`dashboard-tab ${activeTab === 'vendors' ? 'active' : ''}`}
              onClick={() => setActiveTab('vendors')}
            >
              <FolderOpen size={16} />
              Kho Tài Liệu Hãng
            </button>
            <button 
              className={`dashboard-tab ${activeTab === 'settings' ? 'active' : ''}`}
              onClick={() => setActiveTab('settings')}
            >
              <Settings size={16} />
              Cấu Hình Keys
            </button>
          </div>

          {activeTab === 'projects' ? (
            <>
              {/* KPI Cards section */}
              <div className="kpi-grid">
                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container primary">
                    <Briefcase size={22} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Tổng số dự án</span>
                    <span className="kpi-value">{totalProjects}</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container success">
                    <FileCheck size={22} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Hoàn thành</span>
                    <span className="kpi-value">{completedProjects}</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container warning">
                    <RefreshCw size={22} className={processingProjects > 0 ? "spin" : ""} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Đang xử lý</span>
                    <span className="kpi-value">{processingProjects}</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container info">
                    <DollarSign size={22} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Chi phí AI ước tính</span>
                    <span className="kpi-value">${totalCost.toFixed(4)}</span>
                  </div>
                </div>
              </div>

              {/* Main section list */}
              <div className="section-header">
                <div>
                  <h2 className="section-title">Danh Sách Dự Án Thầu (RFP)</h2>
                  <p className="section-subtitle">Xem tiến trình, duyệt câu trả lời và xuất kết quả in-place</p>
                </div>
                <button className="btn btn-primary" onClick={() => setModalOpen(true)}>
                  <Plus size={18} />
                  Tạo dự án mới
                </button>
              </div>

              {error && (
                <div className="error-alert">
                  <AlertCircle size={20} />
                  <span>{error}</span>
                  <button className="btn btn-secondary btn-icon" onClick={fetchProjects} style={{ marginLeft: 'auto' }}>
                    <RefreshCw size={14} />
                  </button>
                </div>
              )}

              {loading && projects.length === 0 ? (
                <div className="loading-state">
                  <RefreshCw size={40} className="spin text-muted" />
                  <p>Đang tải danh sách dự án...</p>
                </div>
              ) : projects.length === 0 ? (
                <div className="empty-state glass-card">
                  <FileText size={48} className="text-muted" />
                  <h3>Chưa có dự án nào</h3>
                  <p>Tải lên file RFP đầu tiên để bắt đầu quá trình trích xuất câu hỏi và trả lời tự động bằng AI.</p>
                  <button className="btn btn-primary" onClick={() => setModalOpen(true)} style={{ marginTop: '16px' }}>
                    <Plus size={18} />
                    Tải lên dự án RFP
                  </button>
                </div>
              ) : (
                <div className="project-grid">
                  {projects.map((project) => {
                    const progressPercent = project.total_rows > 0 
                      ? Math.round((project.processed_rows / project.total_rows) * 100)
                      : 0;

                    return (
                      <div 
                        key={project.id} 
                        className={`project-card glass-card ${project.status.toLowerCase()}`}
                        onClick={() => onSelectProject(project.id)}
                      >
                        <div className="project-card-header">
                          <div>
                            <h3 className="project-name">{project.name}</h3>
                            <span className="project-client">Khách hàng: {project.customer_name}</span>
                          </div>
                          <span className={`badge badge-${
                            project.status === 'COMPLETED' ? 'success' : 
                            project.status === 'PROCESSING' ? 'warning' : 'danger'
                          }`}>
                            {project.status}
                          </span>
                        </div>

                        <div className="project-progress-section">
                          <div className="progress-info">
                            <span>Tiến độ phân tích RFP</span>
                            <span className="progress-text">{project.processed_rows}/{project.total_rows} dòng ({progressPercent}%)</span>
                          </div>
                          <div className="progress-bar-container">
                            <div 
                              className={`progress-bar-fill ${project.status.toLowerCase()}`} 
                              style={{ width: `${progressPercent}%` }}
                            />
                          </div>
                        </div>

                        <div className="project-card-footer">
                          <div className="footer-item">
                            <Clock size={14} />
                            <span>{new Date(project.created_at).toLocaleDateString('vi-VN')}</span>
                          </div>
                          <div className="footer-item">
                            <DollarSign size={14} />
                            <span>${project.api_cost.toFixed(4)}</span>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          ) : activeTab === 'vendors' ? (
            <div className="glass-card" style={{ padding: '0' }}>
              <VendorPanel />
            </div>
          ) : (
            <div className="settings-panel glass-card">
              <div className="settings-header">
                <div className="settings-title-section">
                  <Key size={20} className="settings-icon" />
                  <h2 className="settings-title">Quản Lý LlamaParse API Keys</h2>
                </div>
                <p className="settings-subtitle">Thêm và xoay vòng nhiều khóa để tránh Rate Limit khi phân tích Spec Hãng</p>
              </div>

              {/* Form to add key */}
              <form onSubmit={handleAddKey} className="settings-add-key-form">
                <div className="form-group-row">
                  <input
                    type="password"
                    className="form-input key-input-field"
                    placeholder="Nhập LlamaParse API Key (ví dụ: llx-...)"
                    value={newKey}
                    onChange={(e) => setNewKey(e.target.value)}
                    required
                  />
                  <button type="submit" className="btn btn-primary" disabled={addingKey || !newKey.trim()}>
                    {addingKey ? <RefreshCw size={14} className="spin" /> : <Plus size={16} />}
                    Thêm Khóa
                  </button>
                </div>
              </form>

              {keysError && (
                <div className="error-alert">
                  <AlertCircle size={18} />
                  <span>{keysError}</span>
                </div>
              )}

              {/* Keys list */}
              {keysLoading && keys.length === 0 ? (
                <div className="loading-state">
                  <RefreshCw size={32} className="spin text-muted" />
                  <p>Đang tải danh sách API Key...</p>
                </div>
              ) : keys.length === 0 ? (
                <div className="settings-empty-state">
                  <Key size={40} className="text-muted" />
                  <h3>Chưa cấu hình API Key nào</h3>
                  <p>Hệ thống yêu cầu ít nhất một LlamaParse API Key để có thể trích xuất spec hãng.</p>
                </div>
              ) : (
                <div className="keys-list-container">
                  <div className="keys-list-header">
                    <div className="col-key-masked">API Key</div>
                    <div className="col-key-status">Trạng Thế</div>
                    <div className="col-key-errors">Số Lần Lỗi</div>
                    <div className="col-key-actions">Thao Tác</div>
                  </div>
                  <div className="keys-list-body">
                    {keys.map((keyItem) => (
                      <div key={keyItem.id} className="key-list-row">
                        <div className="col-key-masked font-mono">{keyItem.api_key_masked}</div>
                        <div className="col-key-status">
                          <span className={`badge badge-${keyItem.status.toLowerCase() === 'active' ? 'success' : 'warning'}`}>
                            {keyItem.status}
                          </span>
                          {keyItem.rate_limit_reset_at && (
                            <span className="reset-time-hint" title={new Date(keyItem.rate_limit_reset_at).toLocaleString()}>
                              Reset: {new Date(keyItem.rate_limit_reset_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}
                            </span>
                          )}
                        </div>
                        <div className="col-key-errors">{keyItem.error_count}</div>
                        <div className="col-key-actions">
                          <button type="button" className="icon-btn delete" onClick={() => handleDeleteKey(keyItem.id)} title="Xóa API Key">
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

      {/* Modal create project - 2-step Wizard */}
      {modalOpen && (
        <div className="modal-backdrop">
          <div className="modal-content glass-card animate-in" style={{ maxWidth: wizardStep === 2 ? '900px' : '560px' }}>
            {/* Wizard Steps Indicator */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: wizardStep === 1 ? 'var(--color-primary)' : 'var(--text-secondary)', fontWeight: wizardStep === 1 ? 600 : 400 }}>
                <span style={{ width: '28px', height: '28px', borderRadius: '50%', background: wizardStep === 1 ? 'var(--color-primary)' : 'rgba(0,0,0,0.06)', color: wizardStep === 1 ? '#fff' : 'var(--text-secondary)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '13px', fontWeight: 700 }}>1</span>
                <span>Thông tin &amp; Tải tệp</span>
              </div>
              <ChevronRight size={16} style={{ color: 'var(--text-muted)' }} />
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: wizardStep === 2 ? 'var(--color-primary)' : 'var(--text-secondary)', fontWeight: wizardStep === 2 ? 600 : 400 }}>
                <span style={{ width: '28px', height: '28px', borderRadius: '50%', background: wizardStep === 2 ? 'var(--color-primary)' : 'rgba(0,0,0,0.06)', color: wizardStep === 2 ? '#fff' : 'var(--text-secondary)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '13px', fontWeight: 700 }}>2</span>
                <span>Cấu hình bản đồ cột</span>
              </div>
            </div>

            <form onSubmit={handleCreateProject}>
              {/* === STEP 1: Basic Info & File Upload === */}
              {wizardStep === 1 && (
                <>
                  <div className="form-group">
                    <label className="form-label">Tên dự án</label>
                    <input type="text" className="form-input" placeholder="Ví dụ: Gói thầu mua sắm thiết bị Switch Core" value={projectName} onChange={(e) => setProjectName(e.target.value)} required />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Tên khách hàng / Đối tác</label>
                    <input type="text" className="form-input" placeholder="Ví dụ: Ngân hàng Agribank" value={customerName} onChange={(e) => setCustomerName(e.target.value)} required />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Hãng mục tiêu (Target Vendor)</label>
                    <select className="form-input" value={targetVendor} onChange={(e) => setTargetVendor(e.target.value)} required>
                      <option value="">-- Chọn hãng thầu --</option>
                      {availableVendors.map((vendor) => (
                        <option key={vendor} value={vendor}>{vendor}</option>
                      ))}
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label">Tài liệu thầu gốc (RFP DOCX/XLSX)</label>
                    <div className="file-upload-zone">
                      <input type="file" id="rfp-file-input" className="file-input-hidden" accept=".docx,.xlsx,.xls" onChange={handleFileChange} />
                      <label htmlFor="rfp-file-input" className="file-upload-label">
                        {previewing ? (
                          <>
                            <RefreshCw size={24} className="spin upload-icon" />
                            <span className="upload-title">Đang phân tích cấu trúc tệp tin...</span>
                          </>
                        ) : selectedFile ? (
                          <>
                            <FileCheck size={24} className="upload-icon" style={{ color: 'var(--color-success)' }} />
                            <span className="file-name-selected">{selectedFile.name}</span>
                            <span className="upload-subtitle">Nhấn để chọn tệp khác</span>
                          </>
                        ) : (
                          <>
                            <Upload size={24} className="upload-icon" />
                            <span className="upload-title">Chọn tệp tài liệu thầu</span>
                            <span className="upload-subtitle">Hỗ trợ các định dạng .docx, .xlsx, .xls</span>
                          </>
                        )}
                      </label>
                    </div>
                  </div>
                </>
              )}

              {/* === STEP 2: Column Mapping Configuration === */}
              {wizardStep === 2 && (
                <div style={{ maxHeight: '60vh', overflowY: 'auto' }}>
                  {previewItems.length === 0 ? (
                    <div className="empty-state" style={{ padding: '32px' }}>
                      <Eye size={40} className="text-muted" />
                      <p>Không tìm thấy sheet hoặc bảng nào trong tệp.</p>
                    </div>
                  ) : (
                    previewItems.map((item) => {
                      const mapping = columnMappings[item.id];
                      const isSkipped = mapping?.skip;

                      return (
                        <div key={item.id} style={{ marginBottom: '20px', padding: '16px', borderRadius: '12px', background: isSkipped ? 'rgba(0,0,0,0.01)' : 'rgba(0,0,0,0.02)', border: '1px solid', borderColor: isSkipped ? 'rgba(0,0,0,0.05)' : 'rgba(99,102,241,0.25)', opacity: isSkipped ? 0.5 : 1, transition: 'all 0.2s ease' }}>
                          {/* Sheet/Table Header */}
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                              <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--text-primary)' }}>
                                {item.type === 'excel' ? '📊' : '📄'} {item.name}
                              </span>
                              <span style={{ fontSize: '11px', color: 'var(--text-muted)', background: 'rgba(0,0,0,0.04)', padding: '2px 8px', borderRadius: '6px' }}>
                                {item.headers.length} cột · {item.preview_rows.length} dòng xem trước
                              </span>
                            </div>
                            <button type="button" onClick={() => handleToggleSkip(item.id)} style={{ display: 'flex', alignItems: 'center', gap: '6px', background: 'none', border: 'none', cursor: 'pointer', color: isSkipped ? 'var(--color-danger)' : 'var(--color-success)', fontSize: '13px', fontWeight: 500 }}>
                              {isSkipped ? <ToggleLeft size={20} /> : <ToggleRight size={20} />}
                              {isSkipped ? 'Bỏ qua' : 'Phân tích'}
                            </button>
                          </div>

                          {!isSkipped && (
                            <>
                              {/* Column Dropdowns */}
                              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px', marginBottom: '12px' }}>
                                <div>
                                  <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Yêu cầu</label>
                                  <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={mapping?.req_col ?? -1} onChange={(e) => handleColumnChange(item.id, 'req_col', parseInt(e.target.value))}>
                                    <option value={-1}>-- Không chọn --</option>
                                    {item.headers.map((h, i) => <option key={i} value={i}>{i}: {h || `(Cột ${i + 1})`}</option>)}
                                  </select>
                                </div>
                                <div>
                                  <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Đáp ứng</label>
                                  <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={mapping?.status_col ?? -1} onChange={(e) => handleColumnChange(item.id, 'status_col', parseInt(e.target.value))}>
                                    <option value={-1}>-- Không chọn --</option>
                                    {item.headers.map((h, i) => <option key={i} value={i}>{i}: {h || `(Cột ${i + 1})`}</option>)}
                                  </select>
                                </div>
                                <div>
                                  <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Giải trình</label>
                                  <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={mapping?.resp_col ?? -1} onChange={(e) => handleColumnChange(item.id, 'resp_col', parseInt(e.target.value))}>
                                    <option value={-1}>-- Không chọn --</option>
                                    {item.headers.map((h, i) => <option key={i} value={i}>{i}: {h || `(Cột ${i + 1})`}</option>)}
                                  </select>
                                </div>
                              </div>

                              {/* Preview Table */}
                              <div style={{ overflowX: 'auto', borderRadius: '8px', border: '1px solid rgba(0,0,0,0.08)' }}>
                                <table style={{ width: '100%', fontSize: '12px', borderCollapse: 'collapse' }}>
                                  <thead>
                                    <tr>
                                      {item.headers.map((h, i) => (
                                        <th key={i} style={{ padding: '6px 10px', background: 'rgba(99,102,241,0.08)', color: 'var(--text-primary)', fontWeight: 600, textAlign: 'left', whiteSpace: 'nowrap', borderBottom: '1px solid rgba(0,0,0,0.08)' }}>
                                          {h || `(Cột ${i + 1})`}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {item.preview_rows.map((row, rIdx) => (
                                      <tr key={rIdx}>
                                        {row.map((cell, cIdx) => (
                                          <td key={cIdx} style={{ padding: '5px 10px', color: 'var(--text-secondary)', borderBottom: '1px solid rgba(0,0,0,0.04)', maxWidth: '200px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                            {cell}
                                          </td>
                                        ))}
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            </>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              )}

              {submitError && (
                <div className="error-alert" style={{ marginBottom: '16px', marginTop: '12px' }}>
                  <AlertCircle size={18} />
                  <span>{submitError}</span>
                </div>
              )}

              <div className="modal-actions">
                {wizardStep === 2 && (
                  <button type="button" className="btn btn-secondary" onClick={() => setWizardStep(1)} style={{ marginRight: 'auto' }}>
                    <ChevronLeft size={16} />
                    Quay lại
                  </button>
                )}
                <button type="button" className="btn btn-secondary" onClick={() => { setModalOpen(false); setSubmitError(null); setWizardStep(1); setPreviewItems([]); setTempFilePath(null); setColumnMappings({}); }} disabled={submitting}>
                  Hủy bỏ
                </button>
                {wizardStep === 2 ? (
                  <button type="submit" className="btn btn-primary" disabled={submitting}>
                    {submitting ? (<><RefreshCw size={16} className="spin" /> Đang xử lý...</>) : 'Khởi tạo & Phân tích'}
                  </button>
                ) : (
                  <button type="button" className="btn btn-primary" disabled={!selectedFile || previewing || !projectName || !customerName || !targetVendor} onClick={() => { if (previewItems.length > 0) setWizardStep(2); else setSubmitError('Vui lòng chọn tệp RFP để tiếp tục.'); }}>
                    {previewing ? (<><RefreshCw size={16} className="spin" /> Đang phân tích...</>) : (<>Tiếp theo <ChevronRight size={16} /></>)}
                  </button>
                )}
              </div>
            </form>
          </div>
        </div>
      )}
        </div>{/* end dashboard-main-panel */}
    </div>
  );
};
