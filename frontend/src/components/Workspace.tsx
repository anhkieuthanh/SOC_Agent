import React, { useState, useEffect, useRef } from 'react';
import { ArrowLeft, Send, Check, X, Download, AlertCircle, RefreshCw, FileText, Bot, User, FileCheck2, Search, History, Upload, Edit3, Square } from 'lucide-react';
import { List } from 'react-window';
import './Workspace.css';

interface Requirement {
  id: string;
  project_id: string;
  requirement_text: string;
  compliance_status: string | null;
  approval_status: string;
  response_text: string | null;
  current_version: number;
  row_index: number;
  sheet_name: string | null;
  table_index: number | null;
}

const getComplianceLabel = (status: string | null) => {
  if (status === 'YES') return 'Đáp ứng';
  if (status === 'NO') return 'Không đáp ứng';
  if (status === 'PARTIAL') return 'Đáp ứng 1 phần';
  return 'CHƯA TRẢ LỜI';
};

interface Project {
  id: string;
  name: string;
  customer_id: string;
  customer_name: string;
  status: string;
  total_rows: number;
  processed_rows: number;
  rfp_file_minio_path: string | null;
  rfp_original_filename: string | null;
  result_file_minio_path: string | null;
  zip_file_minio_path: string | null;
}

interface WorkspaceProps {
  projectId: string;
  onBack: () => void;
}

interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: Date;
}

interface RequirementRowProps {
  requirements: Requirement[];
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  selectedIds: Set<string>;
  onToggleSelect: (id: string) => void;
  onShowHistory: (req: Requirement) => void;
}

// Standalone virtualized Row component for react-window v2
const RequirementRow = ({
  index,
  style,
  requirements,
  onApprove,
  onReject,
  selectedIds,
  onToggleSelect,
  onShowHistory
}: {
  index: number;
  style: React.CSSProperties;
} & RequirementRowProps) => {
  const req = requirements[index];
  if (!req) return null;
  const isPending = req.approval_status === 'PENDING';
  const isApproved = req.approval_status === 'APPROVED';
  const isSelected = selectedIds.has(req.id);

  return (
    <div 
      style={style} 
      className={`table-row-item ${isPending ? 'row-pending' : ''} ${isApproved ? 'row-approved' : ''} ${isSelected ? 'row-selected' : ''}`}
    >
      <div className="col-select">
        {isPending ? (
          <input 
            type="checkbox" 
            checked={isSelected} 
            onChange={() => onToggleSelect(req.id)}
            className="row-checkbox"
          />
        ) : (
          <div className="checkbox-placeholder" />
        )}
      </div>
      <div className="col-idx">{req.row_index}</div>
      <div className="col-text" title={req.requirement_text}>{req.requirement_text}</div>
      <div className="col-status">
        <span className={`badge ${
          req.compliance_status === 'YES' ? 'badge-success' :
          req.compliance_status === 'NO' ? 'badge-danger' :
          req.compliance_status === 'PARTIAL' ? 'badge-warning' : 'badge-neutral'
        }`}>
          {getComplianceLabel(req.compliance_status)}
        </span>
      </div>
      <div className="col-resp" title={req.response_text || ''}>{req.response_text || '—'}</div>
      <div className="col-actions">
        <div className="action-buttons">
          {isPending && (
            <>
              <button 
                className="action-btn approve" 
                onClick={() => onApprove(req.id)}
                title="Phê duyệt đáp án"
              >
                <Check size={14} />
              </button>
              <button 
                className="action-btn reject" 
                onClick={() => onReject(req.id)}
                title="Từ chối, quay lại bản cũ"
              >
                <X size={14} />
              </button>
            </>
          )}
          <button 
            className="action-btn history" 
            onClick={() => onShowHistory(req)}
            title="Lịch sử phiên bản"
          >
            <History size={14} />
          </button>
        </div>
      </div>
    </div>
  );
};

export const Workspace: React.FC<WorkspaceProps> = ({ projectId, onBack }) => {
  const [project, setProject] = useState<Project | null>(null);
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Chatbot states
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      sender: 'assistant',
      text: 'Xin chào! Tôi là Trợ lý thầu AI. Bạn có thể duyệt câu trả lời ở bảng bên phải hoặc nhập lệnh chat để tôi sửa đổi, ví dụ: "Sửa dòng 1 thành NO - Không hỗ trợ SSO tại thời điểm hiện tại".',
      timestamp: new Date(),
    },
  ]);
  const [chatLoading, setChatLoading] = useState(false);
  const [activeLeftTab, setActiveLeftTab] = useState<'chatbot' | 'customer'>('chatbot');
  const [customerDetails, setCustomerDetails] = useState<any>(null);

  // Resilience states
  const [connectionStatus, setConnectionStatus] = useState<'websocket' | 'polling' | 'connecting'>('connecting');
  
  // Finalization states
  const [finalizing, setFinalizing] = useState(false);
  const [finalizeSuccess, setFinalizeSuccess] = useState(false);

  // Search & Filters states
  const [searchQuery, setSearchQuery] = useState('');
  const [filterStatus, setFilterStatus] = useState<'ALL' | 'PENDING' | 'APPROVED' | 'REJECTED'>('ALL');

  // Bulk actions states
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // History modal states
  const [showHistoryReq, setShowHistoryReq] = useState<Requirement | null>(null);
  const [historyLogs, setHistoryLogs] = useState<any[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  // Safety confirm modal state
  const [showFinalizeModal, setShowFinalizeModal] = useState(false);

  // Rename modal states inside Workspace
  const [showRenameModal, setShowRenameModal] = useState(false);
  const [renameName, setRenameName] = useState('');

  const socketRef = useRef<WebSocket | null>(null);
  const pollingIntervalRef = useRef<number | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  // Fetch initial data
  const fetchData = async () => {
    try {
      setLoading(true);
      setError(null);
      
      const projRes = await fetch(`http://localhost:8000/api/projects/${projectId}`);
      if (!projRes.ok) throw new Error('Không thể tải thông tin dự án');
      const projData = await projRes.json();
      setProject(projData);

      try {
        const custRes = await fetch(`http://localhost:8000/api/customers/${projData.customer_id}`);
        if (custRes.ok) {
          const custData = await custRes.json();
          setCustomerDetails(custData);
        }
      } catch (custErr) {
        console.error('Lỗi khi tải thông tin khách hàng:', custErr);
      }

      const reqRes = await fetch(`http://localhost:8000/api/projects/${projectId}/requirements`);
      if (!reqRes.ok) throw new Error('Không thể tải danh sách yêu cầu thầu');
      const reqData = await reqRes.json();
      setRequirements(reqData);

    } catch (err: any) {
      setError(err.message || 'Có lỗi xảy ra');
    } finally {
      setLoading(false);
    }
  };

  const handleStopProcessing = async () => {
    if (!confirm('Bạn có chắc chắn muốn dừng xử lý dự án thầu này?')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/stop`, {
        method: 'POST'
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Dừng xử lý thất bại');
      }
      // Tải lại dữ liệu dự án ngay lập tức
      const projRes = await fetch(`http://localhost:8000/api/projects/${projectId}`);
      if (projRes.ok) {
        const projData = await projRes.json();
        setProject(projData);
      }
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleReprocess = async () => {
    if (!confirm('Bạn có chắc chắn muốn xóa kết quả cũ và chạy lại toàn bộ bước xử lý phân tích RFP?')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/reprocess`, {
        method: 'POST'
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Chạy lại xử lý thất bại');
      }
      
      // Xóa tạm thời danh sách yêu cầu cũ trên UI
      setRequirements([]);
      
      // Tải lại dữ liệu dự án
      const projRes = await fetch(`http://localhost:8000/api/projects/${projectId}`);
      if (projRes.ok) {
        const projData = await projRes.json();
        setProject(projData);
      }
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleRenameProjectClick = () => {
    if (!project) return;
    setRenameName(project.name);
    setShowRenameModal(true);
  };

  const handleRenameProjectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameName.trim() || !project) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/rename`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: renameName.trim() })
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Sửa tên dự án thất bại');
      }
      setProject((prev) => prev ? { ...prev, name: renameName.trim() } : null);
      setShowRenameModal(false);
    } catch (err: any) {
      alert(err.message);
    }
  };

  const fetchProjectProgressOnly = async () => {
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/progress`);
      if (response.ok) {
        const data = await response.json();
        setProject((prev) => prev ? { ...prev, status: data.status, processed_rows: data.processed_rows, total_rows: data.total_rows } : null);
        
        if (data.processed_rows > 0) {
          const reqRes = await fetch(`http://localhost:8000/api/projects/${projectId}/requirements`);
          if (reqRes.ok) {
            const reqData = await reqRes.json();
            setRequirements(reqData);
          }
        }
      }
    } catch (err) {
      console.error('Error fetching progress polling:', err);
    }
  };

  // Setup WebSocket connection
  const setupWebSocket = () => {
    if (socketRef.current) {
      socketRef.current.close();
    }

    setConnectionStatus('connecting');
    const socket = new WebSocket(`ws://localhost:8000/ws/projects/${projectId}`);
    socketRef.current = socket;

    socket.onopen = () => {
      console.log('WebSocket connected successfully');
      setConnectionStatus('websocket');
      if (pollingIntervalRef.current) {
        clearInterval(pollingIntervalRef.current);
        pollingIntervalRef.current = null;
      }
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.error) {
          console.error('WebSocket server error:', data.error);
          return;
        }

        setProject((prev) => 
          prev ? { 
            ...prev, 
            status: data.status, 
            processed_rows: data.processed_rows, 
            total_rows: data.total_rows 
          } : null
        );

        fetchProjectProgressOnly();
      } catch (err) {
        console.error('Error parsing WS message:', err);
      }
    };

    socket.onclose = () => {
      console.log('WebSocket disconnected. Activating polling fallback...');
      setConnectionStatus('polling');
      
      if (!pollingIntervalRef.current) {
        pollingIntervalRef.current = window.setInterval(fetchProjectProgressOnly, 3000);
      }

      setTimeout(() => {
        if (socketRef.current === socket) {
          setupWebSocket();
        }
      }, 5000);
    };

    socket.onerror = (err) => {
      console.error('WebSocket encountered an error:', err);
      socket.close();
    };
  };

  useEffect(() => {
    fetchData();
    setupWebSocket();

    return () => {
      if (socketRef.current) {
        socketRef.current.close();
      }
      if (pollingIntervalRef.current) {
        clearInterval(pollingIntervalRef.current);
      }
    };
  }, [projectId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chatMessages]);

  // Filter requirements based on search and status tabs
  const filteredRequirements = requirements.filter((req) => {
    const matchesSearch =
      req.requirement_text.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (req.response_text || '').toLowerCase().includes(searchQuery.toLowerCase());

    const matchesStatus =
      filterStatus === 'ALL' ||
      (filterStatus === 'PENDING' && req.approval_status === 'PENDING') ||
      (filterStatus === 'APPROVED' && req.approval_status === 'APPROVED' && (req.compliance_status === 'YES' || req.compliance_status === 'PARTIAL')) ||
      (filterStatus === 'REJECTED' && req.compliance_status === 'NO');

    return matchesSearch && matchesStatus;
  });

  const handleToggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const handleToggleSelectAll = (filteredReqs: Requirement[]) => {
    const pendingFiltered = filteredReqs.filter(r => r.approval_status === 'PENDING');
    const allSelected = pendingFiltered.every(r => selectedIds.has(r.id));
    setSelectedIds((prev) => {
      const next = new Set(prev);
      pendingFiltered.forEach(r => {
        if (allSelected) {
          next.delete(r.id);
        } else {
          next.add(r.id);
        }
      });
      return next;
    });
  };

  const handleBulkApprove = async () => {
    if (selectedIds.size === 0) return;
    const ids = Array.from(selectedIds);
    setLoading(true);
    try {
      await Promise.all(
        ids.map(id =>
          fetch(`http://localhost:8000/api/requirements/${id}/approve`, { method: 'POST' })
        )
      );
      const reqRes = await fetch(`http://localhost:8000/api/projects/${projectId}/requirements`);
      if (reqRes.ok) {
        const reqData = await reqRes.json();
        setRequirements(reqData);
      }
      setSelectedIds(new Set());
    } catch (err: any) {
      alert('Có lỗi xảy ra khi phê duyệt hàng loạt: ' + err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleBulkReject = async () => {
    if (selectedIds.size === 0) return;
    const ids = Array.from(selectedIds);
    setLoading(true);
    try {
      await Promise.all(
        ids.map(id =>
          fetch(`http://localhost:8000/api/requirements/${id}/reject`, { method: 'POST' })
        )
      );
      const reqRes = await fetch(`http://localhost:8000/api/projects/${projectId}/requirements`);
      if (reqRes.ok) {
        const reqData = await reqRes.json();
        setRequirements(reqData);
      }
      setSelectedIds(new Set());
    } catch (err: any) {
      alert('Có lỗi xảy ra khi từ chối hàng loạt: ' + err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleShowHistory = async (req: Requirement) => {
    setShowHistoryReq(req);
    setLoadingHistory(true);
    setHistoryLogs([]);
    try {
      const response = await fetch(`http://localhost:8000/api/requirements/${req.id}/history`);
      if (response.ok) {
        const data = await response.json();
        setHistoryLogs(data);
      } else {
        console.error('Failed to fetch history');
      }
    } catch (err) {
      console.error('Error fetching history:', err);
    } finally {
      setLoadingHistory(false);
    }
  };

  const handleRollback = async (reqId: string, version: number) => {
    try {
      const response = await fetch(`http://localhost:8000/api/requirements/${reqId}/rollback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version_number: version })
      });
      if (!response.ok) throw new Error('Khôi phục thất bại.');
      const updatedReq = await response.json();
      setRequirements((prev) => prev.map((r) => r.id === reqId ? updatedReq : r));
      setShowHistoryReq(null);
    } catch (err: any) {
      alert(err.message || 'Lỗi khi khôi phục');
    }
  };

  const handleApprove = async (reqId: string) => {
    try {
      const response = await fetch(`http://localhost:8000/api/requirements/${reqId}/approve`, {
        method: 'POST',
      });
      if (!response.ok) throw new Error('Không thể phê duyệt yêu cầu.');
      const updatedReq = await response.json();
      
      setRequirements((prev) => 
        prev.map((r) => r.id === reqId ? updatedReq : r)
      );
    } catch (err: any) {
      alert(err.message || 'Lỗi khi phê duyệt');
    }
  };

  const handleReject = async (reqId: string) => {
    try {
      const response = await fetch(`http://localhost:8000/api/requirements/${reqId}/reject`, {
        method: 'POST',
      });
      if (!response.ok) throw new Error('Không thể khước từ yêu cầu.');
      const updatedReq = await response.json();
      
      setRequirements((prev) => 
        prev.map((r) => r.id === reqId ? updatedReq : r)
      );
    } catch (err: any) {
      alert(err.message || 'Lỗi khi khước từ');
    }
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || chatLoading) return;

    const userMessageText = chatInput;
    setChatInput('');
    setChatLoading(true);

    const userMsg: ChatMessage = {
      id: Math.random().toString(),
      sender: 'user',
      text: userMessageText,
      timestamp: new Date(),
    };
    setChatMessages((prev) => [...prev, userMsg]);

    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ message: userMessageText }),
      });

      if (!response.ok) throw new Error('Không thể gửi tin nhắn.');
      const data = await response.json();

      const botMsg: ChatMessage = {
        id: Math.random().toString(),
        sender: 'assistant',
        text: data.message,
        timestamp: new Date(),
      };
      setChatMessages((prev) => [...prev, botMsg]);

      if (data.success) {
        const reqRes = await fetch(`http://localhost:8000/api/projects/${projectId}/requirements`);
        if (reqRes.ok) {
          const reqData = await reqRes.json();
          setRequirements(reqData);
        }
      }
    } catch (err: any) {
      const errorMsg: ChatMessage = {
        id: Math.random().toString(),
        sender: 'assistant',
        text: `Có lỗi xảy ra: ${err.message || 'Vui lòng kiểm tra lại kết nối.'}`,
        timestamp: new Date(),
      };
      setChatMessages((prev) => [...prev, errorMsg]);
    } finally {
      setChatLoading(false);
    }
  };

  const handleFinalize = async () => {
    try {
      setFinalizing(true);
      setFinalizeSuccess(false);
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/finalize`, {
        method: 'POST',
      });
      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Finalization failed');
      }
      const data = await response.json();
      
      setProject((prev) => prev ? { ...prev, result_file_minio_path: data.result_file_minio_path, zip_file_minio_path: data.zip_file_minio_path, status: 'COMPLETED' } : null);
      setFinalizeSuccess(true);
    } catch (err: any) {
      alert(`Chốt dự án thất bại: ${err.message}`);
    } finally {
      setFinalizing(false);
    }
  };

  if (loading && !project) {
    return (
      <div className="workspace-loading">
        <RefreshCw size={40} className="spin text-muted" />
        <p>Đang tải không gian làm việc dự án...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="workspace-error glass-card">
        <AlertCircle size={40} className="text-danger" />
        <h3>Lỗi kết nối dự án</h3>
        <p>{error}</p>
        <div style={{ display: 'flex', gap: '12px' }}>
          <button className="btn btn-secondary" onClick={onBack}>
            <ArrowLeft size={16} /> Quay lại
          </button>
          <button className="btn btn-primary" onClick={fetchData}>
            Thử lại
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="workspace-container">
      {/* Workspace Sub Header */}
      <div className="workspace-header">
        <div className="header-left">
          <button className="btn btn-secondary btn-icon" onClick={onBack} title="Quay lại Dashboard">
            <ArrowLeft size={16} />
          </button>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <h2 className="project-title">{project?.name}</h2>
              <button 
                className="icon-btn" 
                onClick={handleRenameProjectClick}
                style={{ padding: '2px', background: 'transparent', border: 'none', color: 'var(--text-secondary)', cursor: 'pointer', display: 'flex', alignItems: 'center' }}
                title="Sửa tên dự án"
              >
                <Edit3 size={14} />
              </button>
            </div>
            <span className="project-sub">Khách hàng: {project?.customer_name}</span>
          </div>
        </div>

        <div className="header-right">
          <div className="connection-status">
            <span className={`status-dot ${connectionStatus}`} />
            <span className="status-text">
              {connectionStatus === 'websocket' ? 'WebSocket' : 
               connectionStatus === 'connecting' ? 'Đang kết nối...' : 'Polling Fallback'}
            </span>
          </div>

          <div className="project-progress-badge">
            <span className="progress-label">Đã nạp:</span>
            <span className="progress-value">{project?.processed_rows}/{project?.total_rows} dòng</span>
          </div>
        </div>
      </div>

      {/* TOP ZONE: Full-width RFP File Upload/Info Area (Per Design Spec Section 2) */}
      <div className="workspace-topzone glass-card">
        {project?.rfp_file_minio_path ? (
          <div className="topzone-file-info">
            <div className="topzone-file-details">
              <FileText size={20} className="topzone-file-icon" />
              <div>
                <span className="topzone-filename">
                  {project.rfp_original_filename || project.rfp_file_minio_path?.split('/').pop() || 'Tệp RFP'}
                </span>
                <span className="topzone-meta">
                  Trạng thái: <span className={`topzone-status ${project.status.toLowerCase()}`}>{project.status}</span>
                  {project.status === 'PROCESSING' ? (
                    <>
                      <span> — Tiến độ: {project.processed_rows}/{project.total_rows} dòng</span>
                      <button 
                        className="btn btn-secondary stop-process-btn" 
                        onClick={handleStopProcessing}
                        style={{ marginLeft: '12px', padding: '3px 8px', fontSize: '11px', height: 'auto', display: 'inline-flex', alignItems: 'center', gap: '4px', verticalAlign: 'middle', background: 'rgba(220, 38, 38, 0.08)', borderColor: 'rgba(220, 38, 38, 0.2)', color: '#dc2626' }}
                      >
                        <Square size={10} /> Dừng xử lý
                      </button>
                    </>
                  ) : (
                    <button
                      className="btn btn-secondary reprocess-btn"
                      onClick={handleReprocess}
                      style={{ marginLeft: '12px', padding: '3px 8px', fontSize: '11px', height: 'auto', display: 'inline-flex', alignItems: 'center', gap: '4px', verticalAlign: 'middle', background: 'rgba(99, 102, 241, 0.08)', borderColor: 'rgba(99, 102, 241, 0.2)', color: 'var(--primary)' }}
                    >
                      <RefreshCw size={10} /> Chạy lại xử lý
                    </button>
                  )}
                </span>
              </div>
            </div>
            {project.status === 'PROCESSING' && (
              <div className="topzone-progress-bar">
                <div 
                  className="topzone-progress-fill"
                  style={{ width: `${project.total_rows > 0 ? (project.processed_rows / project.total_rows * 100) : 0}%` }}
                />
              </div>
            )}
          </div>
        ) : (
          <div className="topzone-upload-area">
            <Upload size={24} className="topzone-upload-icon" />
            <div className="topzone-upload-text">
              <span className="topzone-upload-title">Tải lên tệp yêu cầu kỹ thuật (RFP)</span>
              <span className="topzone-upload-hint">Hỗ trợ định dạng DOCX và XLSX/XLS</span>
            </div>
          </div>
        )}
      </div>

      {/* Workspace Split Screen Layout */}
      <div className="workspace-split-layout">
        {/* Nửa trái: Khung Chatbot tương tác & Khách hàng */}
        <div className="chatbot-panel glass-card" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
          <div className="workspace-left-tabs" style={{ display: 'flex', gap: '12px', borderBottom: '1px solid var(--border-color)', marginBottom: '16px' }}>
            <button 
              type="button"
              className={`workspace-left-tab ${activeLeftTab === 'customer' ? 'active' : ''}`}
              onClick={() => setActiveLeftTab('customer')}
              style={{ background: 'transparent', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', padding: '10px 14px', fontFamily: 'var(--font-heading)', fontSize: '0.875rem', fontWeight: 600, color: activeLeftTab === 'customer' ? 'var(--primary)' : 'var(--text-secondary)', borderBottom: '2px solid', borderBottomColor: activeLeftTab === 'customer' ? 'var(--primary)' : 'transparent', transition: 'all 0.15s ease' }}
            >
              <User size={14} style={{ color: activeLeftTab === 'customer' ? 'var(--primary)' : 'inherit' }} />
              <span>Khách hàng</span>
            </button>
            <button 
              type="button"
              className={`workspace-left-tab ${activeLeftTab === 'chatbot' ? 'active' : ''}`}
              onClick={() => setActiveLeftTab('chatbot')}
              style={{ background: 'transparent', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', padding: '10px 14px', fontFamily: 'var(--font-heading)', fontSize: '0.875rem', fontWeight: 600, color: activeLeftTab === 'chatbot' ? 'var(--primary)' : 'var(--text-secondary)', borderBottom: '2px solid', borderBottomColor: activeLeftTab === 'chatbot' ? 'var(--primary)' : 'transparent', transition: 'all 0.15s ease' }}
            >
              <Bot size={14} style={{ color: activeLeftTab === 'chatbot' ? 'var(--primary)' : 'inherit' }} />
              <span>Trợ Lý Thầu AI</span>
            </button>
          </div>
          
          {activeLeftTab === 'customer' ? (
            <div className="customer-tab-content" style={{ display: 'flex', flexDirection: 'column', height: 'calc(100% - 60px)', overflow: 'hidden' }}>
              <div className="customer-info-section" style={{ padding: '8px 4px 16px 4px', borderBottom: '1px solid rgba(255,255,255,0.05)', marginBottom: '16px' }}>
                <h4 style={{ fontSize: '1.05rem', fontWeight: 600, color: 'var(--text-primary)', margin: '0 0 8px 0' }}>
                  {customerDetails?.name || project?.customer_name}
                </h4>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span className="badge badge-info" style={{ fontSize: '11px', textTransform: 'lowercase', background: 'rgba(99, 102, 241, 0.08)', color: 'var(--primary)', border: '1px solid rgba(99, 102, 241, 0.15)', padding: '2px 8px', borderRadius: '4px' }}>
                    {customerDetails?.hindsight_bank_id || `customer-${project?.customer_name.toLowerCase().replace(/[^a-z0-9]/g, '-')}`}
                  </span>
                  <span className="badge badge-neutral" style={{ fontSize: '11px', background: 'rgba(255, 255, 255, 0.04)', color: 'var(--text-secondary)', padding: '2px 8px', borderRadius: '4px' }}>
                    {customerDetails?.projects?.length || 0} dự án thầu
                  </span>
                </div>
              </div>
              
              <div className="customer-knowledge-section" style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                <h5 style={{ fontSize: '0.875rem', fontWeight: 600, color: 'var(--text-secondary)', margin: '0 0 12px 0', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <FileText size={14} style={{ color: 'var(--primary)' }} />
                  <span>Tri Thức Đã Học ({customerDetails?.documents?.length || 0})</span>
                </h5>
                
                <div className="customer-knowledge-list" style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '12px', paddingRight: '4px' }}>
                  {!customerDetails || !customerDetails.documents || customerDetails.documents.length === 0 ? (
                    <div style={{ padding: '32px 16px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '13px' }}>
                      Chưa có tài liệu hay tri thức nào được học cho khách hàng này.
                    </div>
                  ) : (
                    customerDetails.documents.map((doc: any) => (
                      <div key={doc.id} className="knowledge-doc-card glass-card" style={{ padding: '12px', margin: '0', background: 'rgba(255,255,255,0.01)', border: '1px solid rgba(255,255,255,0.04)', borderRadius: '6px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                          <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: '13px', wordBreak: 'break-all', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'block', maxWidth: '75%' }} title={doc.id}>
                            {doc.id}
                          </span>
                          <span className="badge badge-success" style={{ fontSize: '10px', padding: '2px 6px', background: 'rgba(16, 185, 129, 0.08)', color: 'var(--color-success)', border: '1px solid rgba(16, 185, 129, 0.15)', borderRadius: '4px' }}>
                            {doc.memory_unit_count} facts
                          </span>
                        </div>
                        <p style={{ margin: '0', color: 'var(--text-secondary)', fontSize: '12px', lineHeight: '1.4', overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical' }} title={doc.original_text_preview}>
                          {doc.original_text_preview || 'Không có bản xem trước nội dung.'}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', height: 'calc(100% - 60px)', overflow: 'hidden' }}>
              <div className="chat-messages-container" style={{ flex: 1, overflowY: 'auto', marginBottom: '12px' }}>
                {chatMessages.map((msg) => (
                  <div key={msg.id} className={`chat-message ${msg.sender}`}>
                    <div className="chat-bubble-avatar">
                      {msg.sender === 'assistant' ? <Bot size={14} /> : <User size={14} />}
                    </div>
                    <div className="chat-bubble">
                      <p>{msg.text}</p>
                      <span className="chat-time">
                        {msg.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>
                  </div>
                ))}
                {chatLoading && (
                  <div className="chat-message assistant">
                    <div className="chat-bubble-avatar">
                      <Bot size={14} />
                    </div>
                    <div className="chat-bubble loading">
                      <RefreshCw size={14} className="spin" />
                      <span>AI đang phân tích yêu cầu...</span>
                    </div>
                  </div>
                )}
                <div ref={chatEndRef} />
              </div>

              <form onSubmit={handleSendChat} className="chat-input-form" style={{ marginTop: 'auto' }}>
                <input 
                  type="text" 
                  className="chat-input-box" 
                  placeholder='Nhập lệnh, ví dụ: "Sửa dòng 1 thành YES - Giải trình..."'
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  disabled={chatLoading}
                />
                <button type="submit" className="chat-send-btn btn-primary" disabled={!chatInput.trim() || chatLoading}>
                  <Send size={16} />
                </button>
              </form>
            </div>
          )}
        </div>

        {/* Nửa phải: Bảng yêu cầu thầu ảo hóa */}
        <div className="table-panel glass-card">
          <div className="panel-header">
            <FileText size={18} className="panel-header-icon" />
            <h3>Bảng Yêu Cầu Kỹ Thuật (RFP Table)</h3>
          </div>

          <div className="table-controls">
            <div className="search-box">
              <Search size={16} className="search-icon" />
              <input 
                type="text" 
                placeholder="Tìm kiếm yêu cầu thầu..." 
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="search-input"
              />
            </div>
            <div className="filter-tabs">
              <button 
                className={`filter-tab ${filterStatus === 'ALL' ? 'active' : ''}`}
                onClick={() => setFilterStatus('ALL')}
              >
                Tất cả ({requirements.length})
              </button>
              <button 
                className={`filter-tab ${filterStatus === 'PENDING' ? 'active' : ''}`}
                onClick={() => setFilterStatus('PENDING')}
              >
                Chờ duyệt ({requirements.filter(r => r.approval_status === 'PENDING').length})
              </button>
              <button 
                className={`filter-tab ${filterStatus === 'APPROVED' ? 'active' : ''}`}
                onClick={() => setFilterStatus('APPROVED')}
              >
                Đồng ý ({requirements.filter(r => r.approval_status === 'APPROVED' && (r.compliance_status === 'YES' || r.compliance_status === 'PARTIAL')).length})
              </button>
              <button 
                className={`filter-tab ${filterStatus === 'REJECTED' ? 'active' : ''}`}
                onClick={() => setFilterStatus('REJECTED')}
              >
                Từ chối ({requirements.filter(r => r.compliance_status === 'REJECTED' || r.compliance_status === 'NO').length})
              </button>
            </div>
          </div>

          <div className="table-header">
            <div className="col-select">
              <input 
                type="checkbox" 
                checked={filteredRequirements.length > 0 && filteredRequirements.filter(r => r.approval_status === 'PENDING').length > 0 && filteredRequirements.filter(r => r.approval_status === 'PENDING').every(r => selectedIds.has(r.id))}
                onChange={() => handleToggleSelectAll(filteredRequirements)}
                title="Chọn tất cả dòng chờ duyệt"
              />
            </div>
            <div className="col-idx">#</div>
            <div className="col-text">Nội Dung Yêu Cầu Kỹ Thuật</div>
            <div className="col-status">Trạng Thái</div>
            <div className="col-resp">Giải Trình Đáp Ứng AI</div>
            <div className="col-actions">Thao Tác</div>
          </div>

          <div className="table-virtualized-body">
            {requirements.length === 0 ? (
              <div className="empty-table-state">
                <RefreshCw size={32} className="spin text-muted" />
                <p>Đang xử lý phân tách tệp RFP gốc. Vui lòng chờ trong giây lát...</p>
              </div>
            ) : filteredRequirements.length === 0 ? (
              <div className="empty-table-state">
                <AlertCircle size={32} className="text-muted" />
                <p>Không tìm thấy yêu cầu kỹ thuật phù hợp với bộ lọc.</p>
              </div>
            ) : (
              <List
                rowCount={filteredRequirements.length}
                rowHeight={64}
                rowComponent={RequirementRow as any}
                rowProps={{ 
                  requirements: filteredRequirements, 
                  onApprove: handleApprove, 
                  onReject: handleReject,
                  selectedIds,
                  onToggleSelect: handleToggleSelect,
                  onShowHistory: handleShowHistory
                } as any}
                style={{ height: 500, width: '100%' }}
              />
            )}
          </div>
        </div>
      </div>

      {/* Workspace Footer Actions: Finalize & Downloads */}
      <div className="workspace-footer glass-card">
        <div className="footer-status-msg">
          {finalizeSuccess && (
            <span className="success-msg">
              <FileCheck2 size={16} style={{ color: 'var(--color-success)' }} />
              Chốt dự án và ghi đè thành công! Tải xuống tệp tin hoàn thành bên dưới.
            </span>
          )}
        </div>
        
        <div className="footer-actions">
          <button 
            className="btn btn-secondary"
            onClick={() => setShowFinalizeModal(true)}
            disabled={finalizing || project?.status === 'COMPLETED' || project?.status === 'PROCESSING'}
          >
            {finalizing ? (
              <>
                <RefreshCw size={16} className="spin" />
                Đang chốt và ghi đè file...
              </>
            ) : (
              'Chốt kết quả (Finalize)'
            )}
          </button>

          {project?.result_file_minio_path && (
            <a 
              href={`http://localhost:8000/api/projects/${projectId}/download/result`}
              download
              className="btn btn-primary"
              target="_blank"
              rel="noopener noreferrer"
            >
              <Download size={16} />
              Tải kết quả thầu
            </a>
          )}

          {project?.zip_file_minio_path && (
            <a 
              href={`http://localhost:8000/api/projects/${projectId}/download/zip`}
              download
              className="btn btn-secondary"
              target="_blank"
              rel="noopener noreferrer"
              style={{ background: 'rgba(99, 102, 241, 0.08)', borderColor: 'rgba(99, 102, 241, 0.2)', color: 'var(--primary)' }}
            >
              <Download size={16} />
              Tải ZIP tài liệu hãng (References)
            </a>
          )}
        </div>
      </div>

      {/* Floating Bulk Action Bar */}
      {selectedIds.size > 0 && (
        <div className="floating-bulk-bar glass-card">
          <div className="bulk-info">
            <span>Đang chọn <strong>{selectedIds.size}</strong> dòng thầu chờ duyệt</span>
          </div>
          <div className="bulk-actions">
            <button className="btn btn-primary bulk-btn approve" onClick={handleBulkApprove}>
              <Check size={16} /> Phê duyệt ({selectedIds.size})
            </button>
            <button className="btn btn-danger bulk-btn reject" onClick={handleBulkReject}>
              <X size={16} /> Từ chối ({selectedIds.size})
            </button>
            <button className="btn btn-secondary bulk-btn" onClick={() => setSelectedIds(new Set())}>
              Bỏ chọn
            </button>
          </div>
        </div>
      )}

      {/* Version History Modal */}
      {showHistoryReq && (
        <div className="modal-backdrop">
          <div className="modal-container history-modal glass-card">
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <History size={18} style={{ color: 'var(--primary)' }} />
                <h3>Lịch Sử Phiên Bản: Dòng {showHistoryReq.row_index}</h3>
              </div>
              <button className="close-btn" onClick={() => setShowHistoryReq(null)}>
                <X size={18} />
              </button>
            </div>
            
            <div className="modal-body">
              <div className="requirement-context">
                <strong>Yêu cầu thầu</strong>
                <p>{showHistoryReq.requirement_text}</p>
              </div>

              <div className="history-timeline">
                <div className="timeline-item current">
                  <div className="timeline-dot" />
                  <div className="timeline-content">
                    <div className="timeline-version-label">
                      Phiên bản hiện tại (V{showHistoryReq.current_version})
                    </div>
                    <span className={`badge ${
                      showHistoryReq.compliance_status === 'YES' ? 'badge-success' :
                      showHistoryReq.compliance_status === 'NO' ? 'badge-danger' :
                      showHistoryReq.compliance_status === 'PARTIAL' ? 'badge-warning' : 'badge-neutral'
                    }`}>
                      {getComplianceLabel(showHistoryReq.compliance_status)}
                    </span>
                    <p className="response-preview">{showHistoryReq.response_text || '—'}</p>
                  </div>
                </div>

                {loadingHistory ? (
                  <div className="history-loading">
                    <RefreshCw size={20} className="spin text-muted" />
                    <span>Đang tải lịch sử phiên bản…</span>
                  </div>
                ) : historyLogs.length === 0 ? (
                  <p className="no-history-text">Không có lịch sử chỉnh sửa trước đó cho yêu cầu này.</p>
                ) : (
                  historyLogs.map((log) => (
                    <div key={log.id} className="timeline-item">
                      <div className="timeline-dot" />
                      <div className="timeline-content">
                        <div className="timeline-version-label">
                          Phiên bản {log.version_number}
                        </div>
                        <div className="timeline-meta">
                          <span className={`badge ${
                            log.compliance_status === 'YES' ? 'badge-success' :
                            log.compliance_status === 'NO' ? 'badge-danger' :
                            log.compliance_status === 'PARTIAL' ? 'badge-warning' : 'badge-neutral'
                          }`}>
                            {getComplianceLabel(log.compliance_status)}
                          </span>
                          <span className="log-user">{log.updated_by}</span>
                          <span className="log-time">{new Date(log.updated_at).toLocaleString('vi-VN')}</span>
                        </div>
                        <p className="response-preview">{log.response_text}</p>
                        <button 
                          className="btn btn-secondary rollback-btn"
                          onClick={() => handleRollback(showHistoryReq.id, log.version_number)}
                        >
                          <RefreshCw size={11} /> Khôi phục
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Safety Finalize Modal */}
      {showFinalizeModal && (
        <div className="modal-backdrop">
          <div className="modal-container finalize-modal glass-card">
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <AlertCircle size={18} className="text-warning" />
                <h3>Xác Nhận Chốt Dự Án & Ghi Đè Kết Quả</h3>
              </div>
              <button className="close-btn" onClick={() => setShowFinalizeModal(false)}>
                <X size={18} />
              </button>
            </div>
            
            <div className="modal-body">
              <div className="finalize-warning-content">
                <p>Bạn đang thực hiện chốt dự án <strong>{project?.name}</strong>.</p>
                
                {requirements.filter(r => r.approval_status === 'PENDING').length > 0 ? (
                  <div className="warning-box danger">
                    <AlertCircle size={20} />
                    <div>
                      <strong>Cảnh báo quan trọng:</strong>
                      <p>Hệ thống phát hiện vẫn còn <strong>{requirements.filter(r => r.approval_status === 'PENDING').length}</strong> yêu cầu kỹ thuật thầu chưa được xem xét và phê duyệt.</p>
                    </div>
                  </div>
                ) : (
                  <div className="warning-box success">
                    <Check size={20} />
                    <div>
                      <strong>Tất cả đã sẵn sàng:</strong>
                      <p>Tuyệt vời! Toàn bộ yêu cầu thầu kỹ thuật đã được xem xét và phê duyệt.</p>
                    </div>
                  </div>
                )}

                <p className="finalize-notice">
                  Việc chốt dự án sẽ tiến hành biên soạn và ghi đè in-place toàn bộ các giải trình đáp ứng thầu của AI đã duyệt trực tiếp vào tệp RFP gốc lưu trong hệ thống MinIO. Hành động này không thể hoàn tác.
                </p>
              </div>
            </div>

            <div className="modal-footer">
              <button className="btn btn-secondary" onClick={() => setShowFinalizeModal(false)}>
                Hủy bỏ
              </button>
              <button 
                className="btn btn-primary finalize-action-btn"
                onClick={() => {
                  setShowFinalizeModal(false);
                  handleFinalize();
                }}
              >
                Xác Nhận Chốt (Finalize)
              </button>
            </div>
          </div>
        </div>
      )}

      {showRenameModal && (
        <div className="modal-backdrop">
          <div className="modal-container finalize-modal glass-card" style={{ maxWidth: '480px' }}>
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <Edit3 size={18} style={{ color: 'var(--primary)' }} />
                <h3>Sửa Tên Dự Án Thầu</h3>
              </div>
              <button className="close-btn" onClick={() => setShowRenameModal(false)}>
                <X size={18} />
              </button>
            </div>
            
            <form onSubmit={handleRenameProjectSubmit}>
              <div className="modal-body">
                <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <label style={{ fontSize: '13px', fontWeight: 500, color: 'var(--text-secondary)' }}>Tên dự án mới</label>
                  <input
                    type="text"
                    className="search-input"
                    value={renameName}
                    onChange={(e) => setRenameName(e.target.value)}
                    style={{ paddingLeft: '12px', width: '100%' }}
                    autoFocus
                    required
                  />
                </div>
              </div>

              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setShowRenameModal(false)}>
                  Hủy bỏ
                </button>
                <button type="submit" className="btn btn-primary finalize-action-btn" disabled={!renameName.trim()}>
                  Lưu thay đổi
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
