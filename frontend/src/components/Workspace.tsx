import React, { useState, useEffect, useRef } from 'react';
import { ArrowLeft, Send, Check, X, Download, AlertCircle, RefreshCw, FileText, Bot, User, FileCheck2 } from 'lucide-react';
import { List } from 'react-window';
import './Workspace.css';

interface Requirement {
  id: string;
  project_id: string;
  requirement_text: string;
  compliance_status: string | null;
  response_text: string | null;
  current_version: number;
  row_index: number;
  sheet_name: string | null;
  table_index: number | null;
}

interface Project {
  id: string;
  name: string;
  customer_name: string;
  status: string;
  total_rows: number;
  processed_rows: number;
  rfp_file_minio_path: string | null;
  result_file_minio_path: string | null;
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
}

// Standalone virtualized Row component for react-window v2
const RequirementRow = ({
  index,
  style,
  requirements,
  onApprove,
  onReject
}: {
  index: number;
  style: React.CSSProperties;
} & RequirementRowProps) => {
  const req = requirements[index];
  if (!req) return null;
  const isPending = req.compliance_status === 'PENDING_REVIEW';
  const isApproved = req.compliance_status === 'APPROVED';

  return (
    <div 
      style={style} 
      className={`table-row-item ${isPending ? 'row-pending' : ''} ${isApproved ? 'row-approved' : ''}`}
    >
      <div className="col-idx">{req.row_index}</div>
      <div className="col-text" title={req.requirement_text}>{req.requirement_text}</div>
      <div className="col-status">
        <span className={`badge ${
          req.compliance_status === 'YES' || req.compliance_status === 'APPROVED' ? 'badge-success' :
          req.compliance_status === 'NO' ? 'badge-danger' :
          req.compliance_status === 'PENDING_REVIEW' ? 'badge-warning' : 'badge-neutral'
        }`}>
          {req.compliance_status || 'CHƯA TRẢ LỜI'}
        </span>
      </div>
      <div className="col-resp" title={req.response_text || ''}>{req.response_text || '—'}</div>
      <div className="col-actions">
        {isPending && (
          <div className="action-buttons">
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
          </div>
        )}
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

  // Resilience states
  const [connectionStatus, setConnectionStatus] = useState<'websocket' | 'polling' | 'connecting'>('connecting');
  
  // Finalization states
  const [finalizing, setFinalizing] = useState(false);
  const [finalizeSuccess, setFinalizeSuccess] = useState(false);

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
      if (!response.ok) throw new Error('Finalization failed');
      const data = await response.json();
      
      setProject((prev) => prev ? { ...prev, result_file_minio_path: data.result_file_minio_path } : null);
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
            <h2 className="project-title">{project?.name}</h2>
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

      {/* Workspace Split Screen Layout */}
      <div className="workspace-split-layout">
        {/* Nửa trái: Khung Chatbot tương tác */}
        <div className="chatbot-panel glass-card">
          <div className="panel-header">
            <Bot size={18} className="panel-header-icon" />
            <h3>Trợ Lý Thầu AI</h3>
          </div>
          
          <div className="chat-messages-container">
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

          <form onSubmit={handleSendChat} className="chat-input-form">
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

        {/* Nửa phải: Bảng yêu cầu thầu ảo hóa */}
        <div className="table-panel glass-card">
          <div className="panel-header">
            <FileText size={18} className="panel-header-icon" />
            <h3>Bảng Yêu Cầu Kỹ Thuật (RFP Table)</h3>
          </div>

          <div className="table-header">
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
            ) : (
              <List
                rowCount={requirements.length}
                rowHeight={64}
                rowComponent={RequirementRow as any}
                rowProps={{ requirements, onApprove: handleApprove, onReject: handleReject } as any}
                style={{ height: 550, width: '100%' }}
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
            onClick={handleFinalize}
            disabled={finalizing || project?.status !== 'COMPLETED'}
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
              href={`http://localhost:9000/${project.result_file_minio_path}`}
              download
              className="btn btn-primary"
              target="_blank"
              rel="noopener noreferrer"
            >
              <Download size={16} />
              Tải kết quả thầu (In-place Result)
            </a>
          )}
        </div>
      </div>
    </div>
  );
};
