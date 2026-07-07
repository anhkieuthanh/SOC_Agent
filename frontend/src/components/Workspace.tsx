import React, { useState, useEffect, useRef } from 'react';
import { ArrowLeft, Check, X, Download, AlertCircle, RefreshCw, FileText, FileCheck2, Search, History, Upload, Edit3, Square, MessageSquare } from 'lucide-react';
import './Workspace.css';

interface Requirement {
  id: string;
  project_id: string;
  requirement_text: string;
  compliance_status: string | null;
  approval_status: string;
  response_text: string | null;
  requirement_spec: string | null;
  bid_spec: string | null;
  reference_text: string | null;
  processing_log: string | null;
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
  target_vendor: string | null;
}

interface WorkspaceProps {
  projectId: string;
  onBack: () => void;
}



interface RequirementRowProps {
  requirements: Requirement[];
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
  selectedIds: Set<string>;
  onToggleSelect: (id: string) => void;
  onShowHistory: (req: Requirement) => void;
  editingRequirementId: string | null;
  onDoubleClickRow: (req: Requirement) => void;
  onSaveEdit: (id: string, compliance: string, bidSpec: string, referenceText: string) => void;
  onCancelEdit: () => void;
  editComplianceStatus: string;
  setEditComplianceStatus: (val: string) => void;
  editBidSpec: string;
  setEditBidSpec: (val: string) => void;
  editReferenceText: string;
  setEditReferenceText: (val: string) => void;
  onOpenCommentModal: (req: Requirement) => void;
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
  onShowHistory,
  editingRequirementId,
  onDoubleClickRow,
  onSaveEdit,
  onCancelEdit,
  editComplianceStatus,
  setEditComplianceStatus,
  editBidSpec,
  setEditBidSpec,
  editReferenceText,
  setEditReferenceText,
  onOpenCommentModal
}: {
  index: number;
  style: React.CSSProperties;
} & RequirementRowProps) => {
  const req = requirements[index];
  if (!req) return null;
  const isEditing = req.id === editingRequirementId;
  const isPending = req.approval_status === 'PENDING';
  const isApproved = req.approval_status === 'APPROVED';
  const isSelected = selectedIds.has(req.id);

  return (
    <div 
      style={style} 
      className={`table-row-item ${isPending ? 'row-pending' : ''} ${isApproved ? 'row-approved' : ''} ${isSelected ? 'row-selected' : ''} ${isEditing ? 'row-editing' : ''}`}
      onDoubleClick={() => {
        if (!isEditing) {
          onDoubleClickRow(req);
        }
      }}
    >
      <div className="col-select">
        {isPending && !isEditing ? (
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
      
      {/* 2. Thông số yêu cầu */}
      <div className="col-spec" title={req.requirement_spec || ''}>
        {req.requirement_spec || '—'}
      </div>

      {/* 3. Đáp ứng */}
      <div className="col-status">
        {isEditing ? (
          <select
            value={editComplianceStatus}
            onChange={(e) => setEditComplianceStatus(e.target.value)}
            className="form-input edit-select"
            style={{ fontSize: '12px', padding: '4px 8px', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '4px', color: 'var(--text-primary)' }}
          >
            <option value="YES">Đáp ứng</option>
            <option value="PARTIAL">Đáp ứng 1 phần</option>
            <option value="NO">Không đáp ứng</option>
          </select>
        ) : (
          <span className={`badge ${
            req.compliance_status === 'YES' ? 'badge-success' :
            req.compliance_status === 'NO' ? 'badge-danger' :
            req.compliance_status === 'PARTIAL' ? 'badge-warning' : 'badge-neutral'
          }`}>
            {getComplianceLabel(req.compliance_status)}
          </span>
        )}
      </div>

      {/* 4. Thông số đáp ứng */}
      <div className="col-bid-spec" title={req.bid_spec || ''}>
        {isEditing ? (
          <input
            type="text"
            value={editBidSpec}
            onChange={(e) => setEditBidSpec(e.target.value)}
            className="form-input edit-input"
            style={{ width: '95%', fontSize: '12px', padding: '4px 8px', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '4px', color: 'var(--text-primary)' }}
            placeholder="Nhập thông số chào thầu..."
          />
        ) : (
          req.bid_spec || '—'
        )}
      </div>

      {/* 5. Tài liệu tham chiếu */}
      <div className="col-ref" title={req.reference_text || ''}>
        {isEditing ? (
          <input
            type="text"
            value={editReferenceText}
            onChange={(e) => setEditReferenceText(e.target.value)}
            className="form-input edit-input"
            style={{ width: '95%', fontSize: '12px', padding: '4px 8px', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '4px', color: 'var(--text-primary)' }}
            placeholder="Tham chiếu..."
          />
        ) : (
          req.reference_text || '—'
        )}
      </div>

      <div className="col-actions">
        <div className="action-buttons">
          {isEditing ? (
            <>
              <button 
                className="btn btn-primary"
                style={{ padding: '2px 8px', fontSize: '11px', height: 'auto' }}
                onClick={(e) => {
                  e.stopPropagation();
                  onSaveEdit(req.id, editComplianceStatus, editBidSpec, editReferenceText);
                }}
              >
                Lưu
              </button>
              <button 
                className="btn btn-secondary"
                style={{ padding: '2px 8px', fontSize: '11px', height: 'auto' }}
                onClick={(e) => {
                  e.stopPropagation();
                  onCancelEdit();
                }}
              >
                Hủy
              </button>
            </>
          ) : (
            <>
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
                className="action-btn comment" 
                onClick={(e) => { e.stopPropagation(); onOpenCommentModal(req); }}
                title="Đóng góp tri thức vào bộ nhớ AI"
                style={{ color: 'var(--primary)', background: 'none', border: 'none', cursor: 'pointer', padding: '4px' }}
              >
                <MessageSquare size={14} />
              </button>
              <button 
                className="action-btn history" 
                onClick={() => onShowHistory(req)}
                title="Lịch sử phiên bản"
              >
                <History size={14} />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

const GlossaryRow = ({ term, onSave, onApprove }: { term: any; onSave: (vi: string, en: string) => void; onApprove: (id: string) => void }) => {
  const [val, setVal] = useState(term.english_translation);
  const [editing, setEditing] = useState(false);

  return (
    <tr style={{ borderBottom: '1px solid rgba(255, 255, 255, 0.05)', fontSize: '14px' }}>
      <td style={{ padding: '12px 8px', fontWeight: 'bold', color: term.is_approved ? 'var(--text-primary)' : '#ffad33' }}>
        {term.vietnamese_term}
      </td>
      <td style={{ padding: '12px 8px' }}>
        {editing ? (
          <div style={{ display: 'flex', gap: '8px' }}>
            <input
              type="text"
              value={val}
              onChange={(e) => setVal(e.target.value)}
              className="mock-input"
              style={{ background: '#2b2b36', border: '1px solid #444', color: '#fff', padding: '4px 8px', borderRadius: '4px', fontSize: '13px', width: '250px' }}
            />
            <button
              onClick={() => {
                onSave(term.vietnamese_term, val);
                setEditing(false);
              }}
              style={{ background: 'var(--primary)', color: '#fff', border: 'none', padding: '4px 8px', borderRadius: '4px', cursor: 'pointer', fontSize: '12px' }}
            >
              Lưu
            </button>
            <button
              onClick={() => {
                setVal(term.english_translation);
                setEditing(false);
              }}
              style={{ background: '#444', color: '#fff', border: 'none', padding: '4px 8px', borderRadius: '4px', cursor: 'pointer', fontSize: '12px' }}
            >
              Hủy
            </button>
          </div>
        ) : (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span>{val}</span>
            <button
              onClick={() => setEditing(true)}
              style={{ background: 'none', border: 'none', color: 'var(--primary)', cursor: 'pointer', fontSize: '12px', display: 'flex', alignItems: 'center', gap: '2px' }}
            >
              <Edit3 size={12} /> Sửa
            </button>
          </div>
        )}
      </td>
      <td style={{ padding: '12px 8px' }}>
        {term.is_approved ? (
          <span style={{ background: '#14532d', color: '#22c55e', padding: '2px 8px', borderRadius: '12px', fontSize: '12px' }}>Đã duyệt toàn cục</span>
        ) : (
          <span style={{ background: '#4d3300', color: '#ffad33', padding: '2px 8px', borderRadius: '12px', fontSize: '12px' }}>Chờ duyệt dự án</span>
        )}
      </td>
      <td style={{ padding: '12px 8px', textAlign: 'right' }}>
        {!term.is_approved && (
          <button
            onClick={() => onApprove(term.id)}
            style={{ background: '#22c55e', color: '#fff', border: 'none', padding: '4px 10px', borderRadius: '4px', cursor: 'pointer', fontSize: '12px', fontWeight: 'bold' }}
          >
            Duyệt toàn cục
          </button>
        )}
      </td>
    </tr>
  );
};


export const Workspace: React.FC<WorkspaceProps> = ({ projectId, onBack }) => {
  const [project, setProject] = useState<Project | null>(null);
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);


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
  const [historyModalTab, setHistoryModalTab] = useState<'history' | 'log'>('history');

  // Safety confirm modal state
  const [showFinalizeModal, setShowFinalizeModal] = useState(false);

  // Rename modal states inside Workspace
  const [showRenameModal, setShowRenameModal] = useState(false);
  const [renameName, setRenameName] = useState('');

  // Inline edit states
  const [editingRequirementId, setEditingRequirementId] = useState<string | null>(null);
  const [editComplianceStatus, setEditComplianceStatus] = useState<string>('YES');
  const [editBidSpec, setEditBidSpec] = useState<string>('');
  const [editReferenceText, setEditReferenceText] = useState<string>('');

  const [pageSize, setPageSize] = useState<number>(25);
  const [currentPage, setCurrentPage] = useState<number>(0);

  useEffect(() => {
    setCurrentPage(0);
  }, [searchQuery, filterStatus]);

  // Comment & Knowledge Contribution states
  const [commentModalReq, setCommentModalReq] = useState<Requirement | null>(null);
  const [commentText, setCommentText] = useState('');
  const [commentTargetBank, setCommentTargetBank] = useState<'customer' | 'vendor' | 'experience'>('customer');
  const [submittingComment, setSubmittingComment] = useState(false);

  const [activeWorkspaceTab, setActiveWorkspaceTab] = useState<'compliance' | 'glossary'>('compliance');
  const [glossaryTerms, setGlossaryTerms] = useState<any[]>([]);
  const [loadingGlossary, setLoadingGlossary] = useState(false);

  const fetchGlossary = async () => {
    try {
      setLoadingGlossary(true);
      const res = await fetch(`http://localhost:8000/api/projects/${projectId}/glossary`);
      if (res.ok) {
        const data = await res.json();
        setGlossaryTerms(data);
      }
    } catch (err) {
      console.error("Failed to fetch glossary", err);
    } finally {
      setLoadingGlossary(false);
    }
  };

  useEffect(() => {
    if (activeWorkspaceTab === 'glossary') {
      fetchGlossary();
    }
  }, [activeWorkspaceTab, projectId]);

  const handleSaveGlossaryTerm = async (viTerm: string, enTranslation: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/projects/${projectId}/glossary/save`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vietnamese_term: viTerm,
          english_translation: enTranslation
        })
      });
      if (res.ok) {
        fetchGlossary();
      }
    } catch (err) {
      console.error("Failed to save glossary term", err);
    }
  };

  const handleApproveGlossaryTerm = async (termId: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/projects/${projectId}/glossary/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          term_ids: [termId]
        })
      });
      if (res.ok) {
        fetchGlossary();
      }
    } catch (err) {
      console.error("Failed to approve glossary term", err);
    }
  };

  const handleRerunProject = async () => {
    const confirmRerun = window.confirm("Bạn có chắc chắn muốn xóa kết quả phân tích cũ và chạy lại đối chiếu dựa trên từ điển chuyên ngành mới cập nhật?");
    if (!confirmRerun) return;
    try {
      const res = await fetch(`http://localhost:8000/api/projects/${projectId}/rerun`, {
        method: 'POST'
      });
      if (res.ok) {
        setActiveWorkspaceTab('compliance');
        if (project) {
          setProject({ ...project, status: 'PROCESSING', processed_rows: 0 });
        }
        fetchData();
      }
    } catch (err) {
      console.error("Failed to rerun project", err);
    }
  };

  const socketRef = useRef<WebSocket | null>(null);
  const pollingIntervalRef = useRef<number | null>(null);


  // Fetch initial data
  const fetchData = async () => {
    try {
      setLoading(true);
      setError(null);
      
      const projRes = await fetch(`http://localhost:8000/api/projects/${projectId}`);
      if (!projRes.ok) throw new Error('Không thể tải thông tin dự án');
      const projData = await projRes.json();
      setProject(projData);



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

  const handleDoubleClickRow = (req: Requirement) => {
    setEditingRequirementId(req.id);
    setEditComplianceStatus(req.compliance_status || 'YES');
    setEditBidSpec(req.bid_spec || '');
    setEditReferenceText(req.reference_text || '');
  };

  const handleSaveEdit = async (id: string, compliance: string, bidSpec: string, referenceText: string) => {
    try {
      const res = await fetch(`http://localhost:8000/api/requirements/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          compliance_status: compliance,
          bid_spec: bidSpec,
          reference_text: referenceText
        })
      });
      if (!res.ok) throw new Error('Không thể cập nhật yêu cầu');
      const updatedReq = await res.json();
      
      setRequirements((prev) => 
        prev.map((r) => r.id === id ? updatedReq : r)
      );
      setEditingRequirementId(null);
    } catch (err: any) {
      alert(err.message || 'Lỗi khi cập nhật');
    }
  };

  const handleCancelEdit = () => {
    setEditingRequirementId(null);
  };

  const handleOpenCommentModal = (req: Requirement) => {
    setCommentModalReq(req);
    setCommentText('');
    setCommentTargetBank('customer');
  };

  const handleSubmitComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!commentModalReq || !commentText.trim() || submittingComment) return;
    try {
      setSubmittingComment(true);
      const res = await fetch(`http://localhost:8000/api/requirements/${commentModalReq.id}/contribute-knowledge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          comment_text: commentText.trim(),
          target_bank: commentTargetBank
        })
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Không thể đóng góp tri thức');
      }
      alert('Đóng góp tri thức thành công vào bộ nhớ Hindsight!');
      setCommentModalReq(null);
      setCommentText('');
    } catch (err: any) {
      alert(err.message || 'Lỗi xảy ra');
    } finally {
      setSubmittingComment(false);
    }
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
    setHistoryModalTab('history');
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

      {/* Workspace Tabs */}
      <div className="workspace-tabs" style={{ display: 'flex', gap: '16px', marginBottom: '16px', borderBottom: '1px solid var(--border-color)', paddingBottom: '8px' }}>
        <button
          className={`tab-btn ${activeWorkspaceTab === 'compliance' ? 'active' : ''}`}
          onClick={() => setActiveWorkspaceTab('compliance')}
          style={{
            background: 'none',
            border: 'none',
            borderBottom: activeWorkspaceTab === 'compliance' ? '2px solid var(--primary)' : '2px solid transparent',
            color: activeWorkspaceTab === 'compliance' ? 'var(--primary)' : 'var(--text-secondary)',
            padding: '8px 16px',
            cursor: 'pointer',
            fontWeight: 'bold',
            fontSize: '14px'
          }}
        >
          📋 Đối chiếu thầu (Compliance)
        </button>
        <button
          className={`tab-btn ${activeWorkspaceTab === 'glossary' ? 'active' : ''}`}
          onClick={() => setActiveWorkspaceTab('glossary')}
          style={{
            background: 'none',
            border: 'none',
            borderBottom: activeWorkspaceTab === 'glossary' ? '2px solid var(--primary)' : '2px solid transparent',
            color: activeWorkspaceTab === 'glossary' ? 'var(--primary)' : 'var(--text-secondary)',
            padding: '8px 16px',
            cursor: 'pointer',
            fontWeight: 'bold',
            fontSize: '14px'
          }}
        >
          📖 Từ điển chuyên ngành (Glossary)
        </button>
      </div>

      {activeWorkspaceTab === 'compliance' && (
        <>
          {/* Workspace Split Layout */}
          <div className="workspace-split-layout" style={{ gridTemplateColumns: '1fr' }}>
        {/* Bảng yêu cầu thầu ảo hóa */}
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
            <div className="col-text">Mô Tả Yêu Cầu Kỹ Thuật</div>
            <div className="col-spec">Thông Số Yêu Cầu</div>
            <div className="col-status">Trạng Thái</div>
            <div className="col-bid-spec">Thông Số Đáp Ứng AI</div>
            <div className="col-ref">Tài Liệu Tham Chiếu</div>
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
            ) : (() => {
              const startIndex = currentPage * pageSize;
              const endIndex = startIndex + pageSize;
              const slicedRequirements = filteredRequirements.slice(startIndex, endIndex);
              return (
                <div style={{ width: '100%' }}>
                  {slicedRequirements.map((req, idx) => (
                    <RequirementRow
                      key={req.id}
                      index={idx}
                      style={{}}
                      requirements={slicedRequirements}
                      onApprove={handleApprove}
                      onReject={handleReject}
                      selectedIds={selectedIds}
                      onToggleSelect={handleToggleSelect}
                      onShowHistory={handleShowHistory}
                      editingRequirementId={editingRequirementId}
                      onDoubleClickRow={handleDoubleClickRow}
                      onSaveEdit={handleSaveEdit}
                      onCancelEdit={handleCancelEdit}
                      editComplianceStatus={editComplianceStatus}
                      setEditComplianceStatus={setEditComplianceStatus}
                      editBidSpec={editBidSpec}
                      setEditBidSpec={setEditBidSpec}
                      editReferenceText={editReferenceText}
                      setEditReferenceText={setEditReferenceText}
                      onOpenCommentModal={handleOpenCommentModal}
                    />
                  ))}
                </div>
              );
            })()}
          </div>

          {/* Pagination Controls */}
          {filteredRequirements.length > 0 && (
            <div className="table-pagination-bar" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '12px 16px', borderTop: '1px solid var(--border-color)', fontSize: '13px', background: 'rgba(255, 255, 255, 0.02)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span>Hiển thị:</span>
                <select
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(Number(e.target.value));
                    setCurrentPage(0);
                  }}
                  style={{ background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', color: 'var(--text-primary)', padding: '4px 8px', borderRadius: '4px', cursor: 'pointer', outline: 'none' }}
                >
                  <option value={10}>10 dòng</option>
                  <option value={25}>25 dòng</option>
                  <option value={50}>50 dòng</option>
                  <option value={100}>100 dòng</option>
                </select>
                <span style={{ color: 'var(--text-secondary)' }}>
                  (Dòng {currentPage * pageSize + 1} - {Math.min((currentPage + 1) * pageSize, filteredRequirements.length)} trong tổng số {filteredRequirements.length} dòng)
                </span>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                <button
                  disabled={currentPage === 0}
                  onClick={() => setCurrentPage(prev => prev - 1)}
                  className="btn btn-secondary"
                  style={{ padding: '4px 10px', fontSize: '12px', height: 'auto', minWidth: 'auto', minHeight: 'auto' }}
                >
                  Trước
                </button>
                {(() => {
                  const totalPages = Math.ceil(filteredRequirements.length / pageSize);
                  const pagesToShow: (number | string)[] = [];
                  for (let i = 0; i < totalPages; i++) {
                    if (i === 0 || i === totalPages - 1 || Math.abs(i - currentPage) <= 2) {
                      pagesToShow.push(i);
                    } else if (pagesToShow[pagesToShow.length - 1] !== '...') {
                      pagesToShow.push('...');
                    }
                  }
                  return pagesToShow.map((p, idx) => {
                    if (p === '...') {
                      return <span key={`dots-${idx}`} style={{ padding: '0 4px', color: 'var(--text-secondary)' }}>...</span>;
                    }
                    const pageIndex = p as number;
                    return (
                      <button
                        key={pageIndex}
                        onClick={() => setCurrentPage(pageIndex)}
                        className={`btn ${currentPage === pageIndex ? 'btn-primary' : 'btn-secondary'}`}
                        style={{ padding: '4px 10px', fontSize: '12px', height: 'auto', minWidth: 'auto', minHeight: 'auto', background: currentPage === pageIndex ? 'var(--primary)' : 'transparent', borderColor: currentPage === pageIndex ? 'var(--primary)' : 'var(--border-color)', color: currentPage === pageIndex ? '#fff' : 'var(--text-secondary)' }}
                      >
                        {pageIndex + 1}
                      </button>
                    );
                  });
                })()}
                <button
                  disabled={currentPage >= Math.ceil(filteredRequirements.length / pageSize) - 1}
                  onClick={() => setCurrentPage(prev => prev + 1)}
                  className="btn btn-secondary"
                  style={{ padding: '4px 10px', fontSize: '12px', height: 'auto', minWidth: 'auto', minHeight: 'auto' }}
                >
                  Sau
                </button>
              </div>
            </div>
          )}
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

        </>
      )}

      {activeWorkspaceTab === 'glossary' && (
        <div className="glossary-panel glass-card" style={{ padding: '20px', minHeight: '500px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <div>
              <h3 style={{ margin: 0, fontSize: '18px', color: 'var(--text-primary)' }}>📖 Quản lý Từ điển Chuyên ngành cho Dự án</h3>
              <p style={{ margin: '5px 0 0 0', fontSize: '13px', color: 'var(--text-secondary)' }}>
                Duyệt hoặc chỉnh sửa các thuật ngữ tiếng Anh kỹ thuật để nâng cao độ chính xác khi đối chiếu thầu.
              </p>
            </div>
            <button
              className="btn btn-primary"
              onClick={handleRerunProject}
              style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'var(--primary)', color: '#fff', border: 'none', padding: '8px 16px', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}
            >
              <RefreshCw size={16} /> Chạy lại phân tích (Rerun)
            </button>
          </div>

          {loadingGlossary ? (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '200px' }}>
              <RefreshCw className="spin" size={24} style={{ color: 'var(--primary)' }} />
            </div>
          ) : glossaryTerms.length === 0 ? (
            <div style={{ textAlign: 'center', padding: '40px', color: 'var(--text-secondary)' }}>
              Không phát hiện thuật ngữ kỹ thuật mới nào trong dự án này.
            </div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: '10px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-secondary)', textAlign: 'left', fontSize: '13px' }}>
                  <th style={{ padding: '12px 8px' }}>Từ khóa tiếng Việt</th>
                  <th style={{ padding: '12px 8px' }}>Dịch tiếng Anh chuyên ngành</th>
                  <th style={{ padding: '12px 8px' }}>Trạng thái</th>
                  <th style={{ padding: '12px 8px', textAlign: 'right' }}>Hành động</th>
                </tr>
              </thead>
              <tbody>
                {glossaryTerms.map((term: any) => (
                  <GlossaryRow
                    key={term.id}
                    term={term}
                    onSave={handleSaveGlossaryTerm}
                    onApprove={handleApproveGlossaryTerm}
                  />
                ))}
              </tbody>
            </table>
          )}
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

              {/* Tab Switcher */}
              <div className="modal-tabs" style={{ display: 'flex', borderBottom: '1px solid var(--border-color)', marginBottom: '16px' }}>
                <button 
                  className={`modal-tab ${historyModalTab === 'history' ? 'active' : ''}`}
                  onClick={() => setHistoryModalTab('history')}
                  style={{
                    padding: '8px 16px',
                    background: 'none',
                    border: 'none',
                    borderBottom: historyModalTab === 'history' ? '2px solid var(--primary)' : '2px solid transparent',
                    color: historyModalTab === 'history' ? 'var(--primary)' : 'var(--text-secondary)',
                    fontWeight: historyModalTab === 'history' ? 'bold' : 'normal',
                    cursor: 'pointer',
                    fontSize: '13px'
                  }}
                >
                  Lịch sử chỉnh sửa
                </button>
                <button 
                  className={`modal-tab ${historyModalTab === 'log' ? 'active' : ''}`}
                  onClick={() => setHistoryModalTab('log')}
                  style={{
                    padding: '8px 16px',
                    background: 'none',
                    border: 'none',
                    borderBottom: historyModalTab === 'log' ? '2px solid var(--primary)' : '2px solid transparent',
                    color: historyModalTab === 'log' ? 'var(--primary)' : 'var(--text-secondary)',
                    fontWeight: historyModalTab === 'log' ? 'bold' : 'normal',
                    cursor: 'pointer',
                    fontSize: '13px'
                  }}
                >
                  Nhật ký phân tích (AI Log)
                </button>
              </div>

              {historyModalTab === 'history' ? (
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
              ) : (
                <div className="analysis-log-container" style={{ maxHeight: '350px', overflowY: 'auto', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '6px', padding: '16px' }}>
                  {showHistoryReq.processing_log ? (
                    <pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontFamily: 'monospace', fontSize: '11px', lineHeight: '1.6', color: 'var(--text-primary)', textAlign: 'left' }}>
                      {showHistoryReq.processing_log}
                    </pre>
                  ) : (
                    <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-secondary)', fontSize: '13px' }}>
                      Không có nhật ký phân tích nào khả dụng cho yêu cầu này (Có thể yêu cầu thầu này được import trước khi tính năng log được bổ sung).
                    </div>
                  )}
                </div>
              )}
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

      {commentModalReq && (
        <div className="modal-backdrop">
          <div className="modal-container finalize-modal glass-card" style={{ maxWidth: '520px' }}>
            <div className="modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <MessageSquare size={18} style={{ color: 'var(--primary)' }} />
                <h3>Đóng Góp Tri Thức vào Hindsight</h3>
              </div>
              <button className="close-btn" onClick={() => setCommentModalReq(null)}>
                <X size={18} />
              </button>
            </div>
            
            <form onSubmit={handleSubmitComment}>
              <div className="modal-body" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div style={{ background: 'rgba(255,255,255,0.02)', padding: '12px', borderRadius: '8px', border: '1px solid var(--border-color)', fontSize: '13px' }}>
                  <strong style={{ color: 'var(--text-secondary)' }}>Yêu cầu gốc #{commentModalReq.row_index}:</strong>
                  <p style={{ margin: '6px 0 0 0', color: 'var(--text-primary)', whiteSpace: 'pre-wrap' }}>{commentModalReq.requirement_text}</p>
                </div>

                <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <label style={{ fontSize: '13px', fontWeight: 500, color: 'var(--text-secondary)' }}>Tri thức cần lưu trữ (Comment / Kinh nghiệm)</label>
                  <textarea
                    className="form-input"
                    value={commentText}
                    onChange={(e) => setCommentText(e.target.value)}
                    style={{ width: '100%', height: '100px', padding: '10px', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '6px', color: 'var(--text-primary)', fontSize: '13px', fontFamily: 'inherit', resize: 'vertical' }}
                    placeholder="Nhập mẩu tri thức hoặc quy luật đáp ứng, ví dụ: 'Hãng Vertiv Liebert CRV4 tích hợp sẵn bơm xả nước ngưng, không cần mua thêm phụ kiện.'"
                    autoFocus
                    required
                  />
                </div>

                <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  <label style={{ fontSize: '13px', fontWeight: 500, color: 'var(--text-secondary)' }}>Lưu vào bộ nhớ (Memory Bank)</label>
                  <select
                    className="form-input"
                    value={commentTargetBank}
                    onChange={(e) => setCommentTargetBank(e.target.value as any)}
                    style={{ width: '100%', padding: '8px 12px', background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '6px', color: 'var(--text-primary)', fontSize: '13px' }}
                  >
                    <option value="customer">Khách hàng ({project?.customer_name})</option>
                    {project?.target_vendor && (
                      <option value="vendor">Hãng sản xuất ({project.target_vendor})</option>
                    )}
                    <option value="experience">Kinh nghiệm thầu chung (General)</option>
                  </select>
                </div>
              </div>

              <div className="modal-footer" style={{ marginTop: '20px' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setCommentModalReq(null)}>
                  Hủy bỏ
                </button>
                <button type="submit" className="btn btn-primary finalize-action-btn" disabled={!commentText.trim() || submittingComment}>
                  {submittingComment ? 'Đang gửi...' : 'Đóng Góp Tri Thức'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
