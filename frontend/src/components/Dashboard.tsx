import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Plus, Briefcase, RefreshCw, DollarSign, Clock, FileText, Upload, AlertCircle, Settings, Key, Trash2, Edit3, Square, ChevronLeft, ChevronRight, ToggleLeft, ToggleRight, FolderOpen, Users, Bot, Send, User } from 'lucide-react';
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
  api_cost_llm?: number;
  api_cost_embedding?: number;
  api_cost_rerank?: number;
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
  original_filename: string;
  items: PreviewItem[];
}

interface DashboardProps {
  onSelectProject: (projectId: string) => void;
  initialTab?: string | null;
  initialCustomerId?: string | null;
}

export const Dashboard: React.FC<DashboardProps> = ({ onSelectProject, initialTab, initialCustomerId }) => {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState({
    total_projects: 0,
    running_projects: 0,
    average_processing_time: 0.0,
    total_api_cost: 0.0,
    total_api_cost_llm: 0.0,
    total_api_cost_embedding: 0.0,
    total_api_cost_rerank: 0.0
  });

  const [filterProjectStatus, setFilterProjectStatus] = useState<string>('ALL');
  const [filterProjectCustomer, setFilterProjectCustomer] = useState<string>('ALL');
  const [isNewCustomer, setIsNewCustomer] = useState(false);
  const [wizardNewCustomerName, setWizardNewCustomerName] = useState('');
  
  // Modal states
  const [modalOpen, setModalOpen] = useState(false);
  const [projectName, setProjectName] = useState('');
  const [availableVendors, setAvailableVendors] = useState<string[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Global chatbot states
  const [globalChatInput, setGlobalChatInput] = useState('');
  const [globalChatMessages, setGlobalChatMessages] = useState<any[]>([
    {
      id: 'welcome',
      sender: 'assistant',
      text: 'Xin chào! Tôi là Trợ lý tri thức toàn cục. Bạn có thể đặt câu hỏi về đặc tả kỹ thuật, so sánh thiết bị của các hãng, hoặc quy định của khách hàng mà hệ thống đã học trong bộ nhớ Hindsight.',
      timestamp: new Date(),
    }
  ]);
  const [globalChatLoading, setGlobalChatLoading] = useState(false);

  // Wizard states
  const [wizardStep, setWizardStep] = useState<1 | 2>(1);
  const [previewing, setPreviewing] = useState(false);
  const [previewItems, setPreviewItems] = useState<PreviewItem[]>([]);
  const [tempFilePath, setTempFilePath] = useState<string | null>(null);
  const [originalFilename, setOriginalFilename] = useState<string>('');
  const [columnMappings, setColumnMappings] = useState<Record<string, { req_col: number; status_col: number; resp_col: number; skip: boolean; vendor?: string; models?: string; }>>({});
  const [globalReqCol, setGlobalReqCol] = useState<number>(-1);
  const [globalStatusCol, setGlobalStatusCol] = useState<number>(-1);
  const [globalRespCol, setGlobalRespCol] = useState<number>(-1);

  // Tab State: 'projects', 'customers', 'chatbot', 'vendors', or 'settings'
  const validTabs = ['projects', 'customers', 'chatbot', 'vendors', 'settings'] as const;
  type TabType = typeof validTabs[number];
  const [activeTab, setActiveTab] = useState<TabType>(() => {
    if (initialTab && validTabs.includes(initialTab as TabType)) {
      return initialTab as TabType;
    }
    const saved = localStorage.getItem('dashboard_active_tab');
    if (saved && validTabs.includes(saved as TabType)) {
      return saved as TabType;
    }
    return 'projects';
  });

  // Sync tab changes to localStorage and URL hash
  useEffect(() => {
    localStorage.setItem('dashboard_active_tab', activeTab);
    // Only update hash if we're not viewing a customer detail
    if (!selectedCustomerId) {
      window.location.hash = `#/tab/${activeTab}`;
    }
  }, [activeTab]);

  // Customer State Hooks
  const [customers, setCustomers] = useState<any[]>([]);
  const [customersLoading, setCustomersLoading] = useState(false);
  const [customersError, setCustomersError] = useState<string | null>(null);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string | null>(initialCustomerId || null);
  const [selectedCustomerDetail, setSelectedCustomerDetail] = useState<any | null>(null);
  const [customerDetailLoading, setCustomerDetailLoading] = useState(false);
  const [customerDetailSubTab, setCustomerDetailSubTab] = useState<'projects' | 'knowledge'>('projects');

  // Sync customer selection to URL hash
  useEffect(() => {
    if (selectedCustomerId) {
      window.location.hash = `#/customer/${selectedCustomerId}`;
    } else if (activeTab) {
      window.location.hash = `#/tab/${activeTab}`;
    }
  }, [selectedCustomerId]);
  
  // Create Customer Modal States
  const [showCreateCustomerModal, setShowCreateCustomerModal] = useState(false);
  const [newCustomerName, setNewCustomerName] = useState('');
  const [creatingCustomer, setCreatingCustomer] = useState(false);
  const [createCustomerError, setCreateCustomerError] = useState<string | null>(null);

  // Selected Customer ID for project creation wizard
  const [selectedProjectCustomerId, setSelectedProjectCustomerId] = useState<string>('');

  // Project Rename and Stop State Hooks
  const [renameProject, setRenameProject] = useState<any | null>(null);
  const [renameName, setRenameName] = useState('');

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

  const handleSendGlobalChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!globalChatInput.trim() || globalChatLoading) return;

    const userMsgText = globalChatInput;
    setGlobalChatInput('');
    setGlobalChatLoading(true);

    const userMsg = {
      id: Math.random().toString(),
      sender: 'user' as const,
      text: userMsgText,
      timestamp: new Date()
    };
    setGlobalChatMessages((prev) => [...prev, userMsg]);

    try {
      const response = await fetch('http://localhost:8000/api/chat/global', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ message: userMsgText }),
      });

      if (!response.ok) throw new Error('Không thể kết nối đến máy chủ AI.');
      const data = await response.json();

      const botMsg = {
        id: Math.random().toString(),
        sender: 'assistant' as const,
        text: data.message,
        timestamp: new Date()
      };
      setGlobalChatMessages((prev) => [...prev, botMsg]);
    } catch (err: any) {
      const errorMsg = {
        id: Math.random().toString(),
        sender: 'assistant' as const,
        text: `Lỗi: ${err.message || 'Vui lòng kiểm tra lại kết nối.'}`,
        timestamp: new Date()
      };
      setGlobalChatMessages((prev) => [...prev, errorMsg]);
    } finally {
      setGlobalChatLoading(false);
    }
  };

  const fetchProjects = async (showLoading = false) => {
    try {
      if (showLoading) setLoading(true);
      setError(null);
      const [projResponse, statsResponse] = await Promise.all([
        fetch('http://localhost:8000/api/projects'),
        fetch('http://localhost:8000/api/dashboard/stats')
      ]);

      if (!projResponse.ok) {
        throw new Error('Failed to fetch projects');
      }
      const data = await projResponse.json();
      setProjects(data);

      if (statsResponse.ok) {
        const statsData = await statsResponse.json();
        setStats(statsData);
      }
    } catch (err: any) {
      setError(err.message || 'An error occurred');
    } finally {
      setLoading(false);
    }
  };

  const handleStopProject = async (projectId: string) => {
    if (!confirm('Bạn có chắc chắn muốn dừng xử lý dự án này?')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}/stop`, {
        method: 'POST'
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Dừng xử lý thất bại');
      }
      await fetchProjects();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleDeleteProject = async (projectId: string) => {
    if (!confirm('Bạn có chắc chắn muốn xóa dự án này và toàn bộ dữ liệu đi kèm không? Hành động này không thể khôi phục.')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${projectId}`, {
        method: 'DELETE'
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Xóa dự án thất bại');
      }
      await fetchProjects();
    } catch (err: any) {
      alert(err.message);
    }
  };

  const handleRenameClick = (project: any) => {
    setRenameProject(project);
    setRenameName(project.name);
  };

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameName.trim() || !renameProject) return;
    try {
      const response = await fetch(`http://localhost:8000/api/projects/${renameProject.id}/rename`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: renameName.trim() })
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Sửa tên dự án thất bại');
      }
      setRenameProject(null);
      setRenameName('');
      await fetchProjects();
    } catch (err: any) {
      alert(err.message);
    }
  };

  useEffect(() => {
    fetchProjects(true); // Lần đầu: hiển thị loading
    const interval = setInterval(() => fetchProjects(false), 10000); // Poll: không nháy loading
    return () => clearInterval(interval);
  }, []);

  const fetchCustomers = async (showLoading = false) => {
    try {
      if (showLoading) setCustomersLoading(true);
      setCustomersError(null);
      const response = await fetch('http://localhost:8000/api/customers');
      if (!response.ok) throw new Error('Không thể tải danh sách khách hàng');
      const data = await response.json();
      setCustomers(data);
    } catch (err: any) {
      setCustomersError(err.message || 'Lỗi tải danh sách khách hàng');
    } finally {
      setCustomersLoading(false);
    }
  };

  const fetchCustomerDetail = async (id: string) => {
    try {
      setCustomerDetailLoading(true);
      const response = await fetch(`http://localhost:8000/api/customers/${id}`);
      if (!response.ok) throw new Error('Không thể tải chi tiết khách hàng');
      const data = await response.json();
      setSelectedCustomerDetail(data);
    } catch (err: any) {
      alert(err.message || 'Lỗi tải chi tiết khách hàng');
    } finally {
      setCustomerDetailLoading(false);
    }
  };

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCustomerName.trim()) return;
    setCreatingCustomer(true);
    setCreateCustomerError(null);
    try {
      const response = await fetch('http://localhost:8000/api/customers', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: newCustomerName.trim() })
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Tạo khách hàng thất bại');
      }
      setNewCustomerName('');
      setShowCreateCustomerModal(false);
      await fetchCustomers();
    } catch (err: any) {
      setCreateCustomerError(err.message);
    } finally {
      setCreatingCustomer(false);
    }
  };

  const handleDeleteCustomer = async (id: string) => {
    if (!confirm('Bạn có chắc chắn muốn xóa khách hàng này không?')) return;
    try {
      const response = await fetch(`http://localhost:8000/api/customers/${id}`, {
        method: 'DELETE'
      });
      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.detail || 'Xóa khách hàng thất bại');
      }
      setSelectedCustomerId(null);
      setSelectedCustomerDetail(null);
      await fetchCustomers();
    } catch (err: any) {
      alert(err.message);
    }
  };

  useEffect(() => {
    if (activeTab === 'customers') {
      fetchCustomers(true);
    }
  }, [activeTab]);

  useEffect(() => {
    if (selectedCustomerId) {
      fetchCustomerDetail(selectedCustomerId);
    }
  }, [selectedCustomerId]);

  useEffect(() => {
    fetchCustomers(false);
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
        setOriginalFilename(data.original_filename || file.name);
        setPreviewItems(data.items);

        const firstItem = data.items[0];
        if (firstItem) {
          setGlobalReqCol(firstItem.candidate_mapping.req_col);
          setGlobalStatusCol(firstItem.candidate_mapping.status_col);
          setGlobalRespCol(firstItem.candidate_mapping.resp_col);
        }

        // Khởi tạo column mappings mặc định từ candidate_mapping, đặt Hãng và Model trống
        const mappings: Record<string, { req_col: number; status_col: number; resp_col: number; skip: boolean; vendor?: string; models?: string; }> = {};
        data.items.forEach((item) => {
          mappings[item.id] = {
            req_col: item.candidate_mapping.req_col,
            status_col: item.candidate_mapping.status_col,
            resp_col: item.candidate_mapping.resp_col,
            skip: item.skip,
            vendor: '',
            models: '',
          };
        });
        setColumnMappings(mappings);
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



  const handleVendorChange = (itemId: string, value: string) => {
    setColumnMappings((prev) => ({
      ...prev,
      [itemId]: {
        ...prev[itemId],
        vendor: value,
      },
    }));
  };

  const handleModelsChange = (itemId: string, value: string) => {
    setColumnMappings((prev) => ({
      ...prev,
      [itemId]: {
        ...prev[itemId],
        models: value,
      },
    }));
  };

  const resetCreateProjectForm = () => {
    setProjectName('');
    setSelectedProjectCustomerId('');
    setSelectedFile(null);
    setPreviewItems([]);
    setTempFilePath(null);
    setOriginalFilename('');
    setColumnMappings({});
    setGlobalReqCol(-1);
    setGlobalStatusCol(-1);
    setGlobalRespCol(-1);
    setWizardStep(1);
    setSubmitError(null);
    setIsNewCustomer(false);
    setWizardNewCustomerName('');
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    
    // Frontend validation: Check that all unskipped items have brand and models filled
    for (const item of previewItems) {
      const mapping = columnMappings[item.id];
      if (mapping && !mapping.skip) {
        if (!mapping.vendor || !mapping.vendor.trim()) {
          setSubmitError(`Vui lòng chọn Hãng sản xuất cho hạng mục "${item.name}".`);
          return;
        }
        if (!mapping.models || !mapping.models.trim()) {
          setSubmitError(`Vui lòng điền Dòng sản phẩm cho hạng mục "${item.name}".`);
          return;
        }
      }
    }

    setSubmitting(true);
    setSubmitError(null);

    try {
      if (!projectName || (!selectedProjectCustomerId && !wizardNewCustomerName.trim()) || !tempFilePath) {
        throw new Error('Vui lòng điền đầy đủ thông tin và tải lên tệp RFP.');
      }

      let finalCustomerId = selectedProjectCustomerId;
      if (isNewCustomer && wizardNewCustomerName.trim()) {
        const custRes = await fetch('http://localhost:8000/api/customers', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({ name: wizardNewCustomerName.trim() })
        });
        if (!custRes.ok) {
          const errData = await custRes.json();
          throw new Error(errData.detail || 'Không thể tạo mới khách hàng.');
        }
        const newCust = await custRes.json();
        finalCustomerId = newCust.id;
        fetchCustomers();
      }

      const activeVendors = Object.values(columnMappings)
        .filter(m => !m.skip && m.vendor)
        .map(m => m.vendor!);
      const primaryVendor = activeVendors[0] || 'generic';

      const formData = new FormData();
      formData.append('name', projectName);
      formData.append('customer_id', finalCustomerId);
      formData.append('target_vendor', primaryVendor);
      
      const activeModels = Object.values(columnMappings)
        .filter(m => !m.skip && m.models)
        .map(m => m.models!.trim())
        .filter(Boolean);
      const uniqueModels = Array.from(new Set(activeModels)).join(', ');
      if (uniqueModels) {
        formData.append('target_models', uniqueModels);
      }
      formData.append('temp_file_path', tempFilePath);
      formData.append('rfp_original_filename', originalFilename || '');

      const finalMappings: Record<string, { req_col: number; status_col: number; resp_col: number; skip: boolean; vendor?: string; models?: string; }> = {};
      Object.keys(columnMappings).forEach((itemId) => {
        const m = columnMappings[itemId];
        finalMappings[itemId] = {
          req_col: globalReqCol,
          status_col: globalStatusCol,
          resp_col: globalRespCol,
          skip: m.skip,
          vendor: m.vendor,
          models: m.models,
        };
      });
      formData.append('column_mapping', JSON.stringify(finalMappings));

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
      
      resetCreateProjectForm();
      setModalOpen(false);
      
      // Chuyển trực tiếp tới Workspace dự án mới
      onSelectProject(newProject.id);
    } catch (err: any) {
      setSubmitError(err.message || 'Có lỗi xảy ra khi tải lên dự án.');
    } finally {
      setSubmitting(false);
    }
  };



  const uniqueCustomers = Array.from(new Set(projects.map(p => p.customer_name))).filter(Boolean);
  const filteredProjects = projects.filter(p => {
    const matchesStatus = filterProjectStatus === 'ALL' || p.status === filterProjectStatus;
    const matchesCustomer = filterProjectCustomer === 'ALL' || p.customer_name === filterProjectCustomer;
    return matchesStatus && matchesCustomer;
  });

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
              className={`dashboard-tab ${activeTab === 'customers' ? 'active' : ''}`}
              onClick={() => {
                setActiveTab('customers');
                setSelectedCustomerId(null);
                setSelectedCustomerDetail(null);
              }}
            >
              <Users size={16} />
              Khách Hàng
            </button>
            <button 
              className={`dashboard-tab ${activeTab === 'chatbot' ? 'active' : ''}`}
              onClick={() => setActiveTab('chatbot')}
            >
              <Bot size={16} />
              Trợ Lý AI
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
                    <span className="kpi-value">{stats.total_projects}</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container warning">
                    <RefreshCw size={22} className={stats.running_projects > 0 ? "spin" : ""} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Đang xử lý</span>
                    <span className="kpi-value">{stats.running_projects}</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container success">
                    <Clock size={22} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Xử lý trung bình</span>
                    <span className="kpi-value">{stats.average_processing_time.toFixed(1)}h</span>
                  </div>
                </div>

                <div className="kpi-card glass-card">
                  <div className="kpi-icon-container info">
                    <DollarSign size={22} />
                  </div>
                  <div className="kpi-content">
                    <span className="kpi-label">Tổng chi phí API</span>
                    <span className="kpi-value">${stats.total_api_cost.toFixed(4)}</span>
                    <span style={{ fontSize: '11px', color: 'var(--text-secondary)', display: 'block', marginTop: '2px' }}>
                      LLM: ${stats.total_api_cost_llm?.toFixed(4) || '0.0000'} | Emb: ${stats.total_api_cost_embedding?.toFixed(4) || '0.0000'} | Rerank: ${stats.total_api_cost_rerank?.toFixed(4) || '0.0000'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Main section list */}
              <div className="section-header">
                <div>
                  <h2 className="section-title">Danh Sách Dự Án Thầu</h2>
                </div>
                <button className="btn btn-primary" onClick={() => { resetCreateProjectForm(); setModalOpen(true); }}>
                  <Plus size={18} />
                  Tạo dự án mới
                </button>
              </div>

              {error && (
                <div className="error-alert">
                  <AlertCircle size={20} />
                  <span>{error}</span>
                  <button className="btn btn-secondary btn-icon" onClick={() => fetchProjects()} style={{ marginLeft: 'auto' }}>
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
                  <button className="btn btn-primary" onClick={() => { resetCreateProjectForm(); setModalOpen(true); }} style={{ marginTop: '16px' }}>
                    <Plus size={18} />
                    Tải lên dự án RFP
                  </button>
                </div>
              ) : (
                <>
                  {/* Select filters */}
                  <div className="glass-card" style={{ display: 'flex', gap: '20px', padding: '16px 20px', marginBottom: '20px', alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)' }}>Trạng thái:</span>
                      <select 
                        value={filterProjectStatus} 
                        onChange={(e) => setFilterProjectStatus(e.target.value)}
                        className="search-input"
                        style={{ padding: '6px 12px', borderRadius: '6px', fontSize: '13px', width: '160px' }}
                      >
                        <option value="ALL">Tất cả trạng thái</option>
                        <option value="PROCESSING">Đang xử lý</option>
                        <option value="REVIEWING">Chờ duyệt</option>
                        <option value="COMPLETED">Hoàn thành</option>
                        <option value="FAILED">Thất bại</option>
                        <option value="STOPPED">Đã dừng</option>
                      </select>
                    </div>
                    
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)' }}>Khách hàng:</span>
                      <select 
                        value={filterProjectCustomer} 
                        onChange={(e) => setFilterProjectCustomer(e.target.value)}
                        className="search-input"
                        style={{ padding: '6px 12px', borderRadius: '6px', fontSize: '13px', width: '200px' }}
                      >
                        <option value="ALL">Tất cả khách hàng</option>
                        {uniqueCustomers.map(custName => (
                          <option key={custName} value={custName}>{custName}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {filteredProjects.length === 0 ? (
                    <div style={{ textAlign: 'center', padding: '40px', color: 'var(--text-secondary)', background: 'rgba(0,0,0,0.01)', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                      Không tìm thấy dự án nào khớp với bộ lọc đã chọn.
                    </div>
                  ) : (
                    <div className="project-grid">
                      {filteredProjects.map((project) => {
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
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <h3 className="project-name" title={project.name}>{project.name}</h3>
                            <span className="project-client">Khách hàng: {project.customer_name}</span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }} onClick={(e) => e.stopPropagation()}>
                            <span className={`badge badge-${
                              project.status === 'COMPLETED' ? 'success' : 
                              project.status === 'PROCESSING' ? 'warning' : 
                              project.status === 'STOPPED' ? 'neutral' : 'danger'
                            }`}>
                              {project.status === 'STOPPED' ? 'Đã dừng' : project.status}
                            </span>
                            <div className="project-card-actions">
                              {project.status === 'PROCESSING' && (
                                <button 
                                  className="icon-btn stop-project" 
                                  onClick={() => handleStopProject(project.id)} 
                                  title="Dừng xử lý"
                                >
                                  <Square size={12} />
                                </button>
                              )}
                              <button 
                                className="icon-btn edit-project" 
                                onClick={() => handleRenameClick(project)} 
                                title="Sửa tên dự án"
                              >
                                <Edit3 size={12} />
                              </button>
                              <button 
                                className="icon-btn delete-project" 
                                onClick={() => handleDeleteProject(project.id)} 
                                title="Xóa dự án"
                              >
                                <Trash2 size={12} />
                              </button>
                            </div>
                          </div>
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

                        <div className="project-card-footer" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: '6px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%' }}>
                            <div className="footer-item">
                              <Clock size={14} />
                              <span>{new Date(project.created_at).toLocaleDateString('vi-VN')}</span>
                            </div>
                            <div className="footer-item">
                              <DollarSign size={14} />
                              <span>Tổng: ${project.api_cost.toFixed(4)}</span>
                            </div>
                          </div>
                          <div style={{ fontSize: '11px', color: 'var(--text-secondary)', display: 'flex', gap: '8px', opacity: 0.8, borderTop: '1px solid rgba(255,255,255,0.03)', paddingTop: '4px', width: '100%', justifyContent: 'space-between' }}>
                            <span>LLM: ${project.api_cost_llm?.toFixed(4) || '0.0000'}</span>
                            <span>Emb: ${project.api_cost_embedding?.toFixed(4) || '0.0000'}</span>
                            <span>Rerank: ${project.api_cost_rerank?.toFixed(4) || '0.0000'}</span>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          )}
        </>
      ) : activeTab === 'customers' ? (
            <div className="customers-panel">
              {selectedCustomerId ? (
                /* CUSTOMER DETAIL VIEW */
                <div className="customer-detail-view">
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '24px' }}>
                    <button className="btn btn-secondary btn-icon" onClick={() => { setSelectedCustomerId(null); setSelectedCustomerDetail(null); }}>
                      <ChevronLeft size={16} />
                    </button>
                    <div>
                      <h2 style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--text-primary)', margin: 0 }}>
                        Khách Hàng: {selectedCustomerDetail?.name || 'Đang tải...'}
                      </h2>
                      <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                        Hindsight Bank: {selectedCustomerDetail?.hindsight_bank_id || 'Đang tải...'}
                      </span>
                    </div>
                    <button 
                      className="btn btn-danger" 
                      style={{ marginLeft: 'auto' }}
                      disabled={!selectedCustomerDetail || selectedCustomerDetail.projects.length > 0} 
                      onClick={() => handleDeleteCustomer(selectedCustomerId)}
                      title={selectedCustomerDetail?.projects.length > 0 ? "Không thể xóa khách hàng đang có dự án thầu liên kết" : "Xóa khách hàng"}
                    >
                      <Trash2 size={16} />
                      Xóa khách hàng
                    </button>
                  </div>

                  {customerDetailLoading ? (
                    <div style={{ display: 'flex', justifyContent: 'center', padding: '48px 0' }}>
                      <RefreshCw className="spin text-muted" size={32} />
                    </div>
                  ) : !selectedCustomerDetail ? (
                    <div className="error-alert">Không thể tải thông tin chi tiết</div>
                  ) : (
                    <div className="customer-detail-content">
                      {/* Sub-tabs switcher */}
                      <div className="dashboard-tabs" style={{ marginBottom: '16px' }}>
                        <button 
                          className={`dashboard-tab ${customerDetailSubTab === 'projects' ? 'active' : ''}`}
                          onClick={() => setCustomerDetailSubTab('projects')}
                        >
                          Dự Án ({selectedCustomerDetail.projects.length})
                        </button>
                        <button 
                          className={`dashboard-tab ${customerDetailSubTab === 'knowledge' ? 'active' : ''}`}
                          onClick={() => setCustomerDetailSubTab('knowledge')}
                        >
                          Tri Thức Đã Học ({selectedCustomerDetail.documents.length})
                        </button>
                      </div>

                      {customerDetailSubTab === 'projects' ? (
                        <div className="glass-card" style={{ padding: '0', overflow: 'hidden' }}>
                          {selectedCustomerDetail.projects.length === 0 ? (
                            <div style={{ padding: '32px', textAlign: 'center', color: 'var(--text-secondary)' }}>
                              Khách hàng này chưa có dự án thầu nào.
                            </div>
                          ) : (
                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', tableLayout: 'fixed' }}>
                              <colgroup>
                                <col style={{ width: '40%' }} />
                                <col style={{ width: '18%' }} />
                                <col style={{ width: '22%' }} />
                                <col style={{ width: '20%' }} />
                              </colgroup>
                              <thead>
                                <tr style={{ borderBottom: '1px solid var(--border-color)', background: 'rgba(0,0,0,0.02)', textAlign: 'left' }}>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Tên Dự Án</th>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Trạng Thái</th>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Ngày Tạo</th>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em', textAlign: 'right' }}>Chi Phí API</th>
                                </tr>
                              </thead>
                              <tbody>
                                {selectedCustomerDetail.projects.map((p: any) => (
                                  <tr key={p.id} onClick={() => onSelectProject(p.id)} style={{ cursor: 'pointer', textAlign: 'left', borderBottom: '1px solid var(--border-color)', transition: 'background 0.15s ease' }} onMouseEnter={e => (e.currentTarget.style.background = 'rgba(99,102,241,0.04)')} onMouseLeave={e => (e.currentTarget.style.background = '')}>
                                    <td style={{ padding: '12px 16px', fontWeight: 600, color: 'var(--primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}</td>
                                    <td style={{ padding: '12px 16px' }}>
                                      <span className={`badge badge-${p.status === 'COMPLETED' ? 'success' : p.status === 'PROCESSING' ? 'warning' : p.status === 'REVIEWING' ? 'warning' : 'danger'}`}>
                                        {p.status}
                                      </span>
                                    </td>
                                    <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{new Date(p.created_at).toLocaleDateString('vi-VN')}</td>
                                    <td 
                                      style={{ padding: '12px 16px', color: 'var(--text-secondary)', textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}
                                      title={`LLM: $${p.api_cost_llm?.toFixed(4) || '0.0000'} | Embedding: $${p.api_cost_embedding?.toFixed(4) || '0.0000'} | Rerank: $${p.api_cost_rerank?.toFixed(4) || '0.0000'}`}
                                    >
                                      ${p.api_cost.toFixed(4)}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                        </div>
                      ) : (
                        <div className="glass-card" style={{ padding: '0', overflow: 'hidden' }}>
                          {selectedCustomerDetail.documents.length === 0 ? (
                            <div style={{ padding: '32px', textAlign: 'center', color: 'var(--text-secondary)' }}>
                              Chưa có tài liệu hay tri thức nào được học cho khách hàng này.
                            </div>
                          ) : (
                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', tableLayout: 'fixed' }}>
                              <colgroup>
                                <col style={{ width: '35%' }} />
                                <col style={{ width: '20%' }} />
                                <col style={{ width: '45%' }} />
                              </colgroup>
                              <thead>
                                <tr style={{ borderBottom: '1px solid var(--border-color)', background: 'rgba(0,0,0,0.02)', textAlign: 'left' }}>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Tên Tài Liệu (ID)</th>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Số Facts</th>
                                  <th style={{ padding: '10px 16px', color: 'var(--text-secondary)', fontWeight: 600, fontSize: '0.6875rem', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Nội dung Xem Trước</th>
                                </tr>
                              </thead>
                              <tbody>
                                {selectedCustomerDetail.documents.map((doc: any) => (
                                  <tr key={doc.id} style={{ borderBottom: '1px solid var(--border-color)', textAlign: 'left' }}>
                                    <td style={{ padding: '12px 16px', fontWeight: 500, color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{doc.id}</td>
                                    <td style={{ padding: '12px 16px' }}>
                                      <span className="badge badge-success">{doc.memory_unit_count} facts</span>
                                    </td>
                                    <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={doc.original_text_preview}>
                                      {doc.original_text_preview}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                /* CUSTOMER GRID LIST VIEW */
                <div className="customers-list-view">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
                    <div>
                      <h2 style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--text-primary)' }}>Danh Sách Khách Hàng</h2>
                      <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>Quản lý thông tin khách hàng, các dự án thầu và tri thức recall.</p>
                    </div>
                    <button className="btn btn-primary" onClick={() => { setShowCreateCustomerModal(true); setCreateCustomerError(null); }}>
                      <Plus size={16} />
                      Thêm Khách Hàng mới
                    </button>
                  </div>

                  {customersLoading ? (
                    <div style={{ display: 'flex', justifyContent: 'center', padding: '48px 0' }}>
                      <RefreshCw className="spin text-muted" size={32} />
                    </div>
                  ) : customersError ? (
                    <div className="error-alert">{customersError}</div>
                  ) : customers.length === 0 ? (
                    <div className="glass-card" style={{ textAlign: 'center', padding: '48px 24px' }}>
                      <Users size={48} className="text-muted" style={{ margin: '0 auto 16px', display: 'block' }} />
                      <h3>Chưa có khách hàng nào</h3>
                      <p style={{ color: 'var(--text-secondary)', marginBottom: '16px' }}>Vui lòng thêm khách hàng mới để bắt đầu tạo dự án thầu.</p>
                      <button className="btn btn-primary" onClick={() => { setShowCreateCustomerModal(true); setCreateCustomerError(null); }}>
                        <Plus size={16} /> Thêm Khách Hàng mới
                      </button>
                    </div>
                  ) : (
                    <div className="project-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))' }}>
                      {customers.map((c) => (
                        <div key={c.id} className="project-card glass-card clickable" onClick={() => setSelectedCustomerId(c.id)} style={{ cursor: 'pointer' }}>
                          <div className="project-card-header">
                            <h3 style={{ fontSize: '1.1rem', fontWeight: 600, color: 'var(--text-primary)', margin: '0 0 8px 0' }}>{c.name}</h3>
                            <span className="badge badge-info" style={{ textTransform: 'lowercase' }}>{c.hindsight_bank_id}</span>
                          </div>
                          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginTop: '16px', borderTop: '1px solid var(--border-color)', paddingTop: '12px' }}>
                            <div>
                              <span style={{ display: 'block', fontSize: '11px', color: 'var(--text-secondary)' }}>Số dự án</span>
                              <span className="badge badge-neutral" style={{ marginTop: '4px', fontSize: '12px' }}>{c.project_count} dự án</span>
                            </div>
                            <div>
                              <span style={{ display: 'block', fontSize: '11px', color: 'var(--text-secondary)' }}>Tri thức đã lưu</span>
                              <span className="badge badge-success" style={{ marginTop: '4px', fontSize: '12px' }}>{c.document_count} tài liệu</span>
                            </div>
                          </div>
                          <div style={{ marginTop: '12px', borderTop: '1px solid var(--border-color)', paddingTop: '8px', fontSize: '11px', color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                            <Clock size={12} />
                            <span>Tương tác cuối: {new Date(c.last_interaction_at).toLocaleDateString('vi-VN')}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : activeTab === 'chatbot' ? (
            <div className="chatbot-panel glass-card" style={{ display: 'flex', flexDirection: 'column', height: '600px', width: '100%', overflow: 'hidden', padding: '20px' }}>
              <div className="panel-header" style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px', paddingBottom: '10px', borderBottom: '1px solid var(--border-color)' }}>
                <Bot size={18} className="panel-header-icon" style={{ color: 'var(--primary)' }} />
                <h3 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 600, color: 'var(--text-primary)' }}>Trợ Lý Tri Thức Toàn Cục (Global Chatbot)</h3>
              </div>
              
              <div className="chat-messages-container" style={{ flex: 1, overflowY: 'auto', padding: '10px 4px', display: 'flex', flexDirection: 'column', gap: '16px', marginBottom: '16px' }}>
                {globalChatMessages.map((msg) => (
                  <div key={msg.id} className={`chat-message ${msg.sender}`} style={{ display: 'flex', gap: '10px', maxWidth: '85%', alignSelf: msg.sender === 'user' ? 'flex-end' : 'flex-start', flexDirection: msg.sender === 'user' ? 'row-reverse' : 'row' }}>
                    <div className="chat-bubble-avatar" style={{ width: '28px', height: '28px', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, background: 'rgba(255, 255, 255, 0.05)', border: '1px solid var(--border-color)', color: 'var(--text-secondary)' }}>
                      {msg.sender === 'assistant' ? <Bot size={14} /> : <User size={14} />}
                    </div>
                    <div className="chat-bubble" style={{ background: msg.sender === 'user' ? 'var(--primary)' : 'rgba(255, 255, 255, 0.03)', border: msg.sender === 'user' ? 'none' : '1px solid var(--border-color)', borderRadius: '12px', padding: '10px 14px', color: 'var(--text-primary)', position: 'relative' }}>
                      <p style={{ margin: 0, fontSize: '13px', lineHeight: '1.5', whiteSpace: 'pre-wrap' }}>{msg.text}</p>
                      <span className="chat-time" style={{ display: 'block', fontSize: '9px', color: 'var(--text-muted)', marginTop: '4px', textAlign: msg.sender === 'user' ? 'right' : 'left' }}>
                        {msg.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </span>
                    </div>
                  </div>
                ))}
                {globalChatLoading && (
                  <div className="chat-message assistant" style={{ display: 'flex', gap: '10px', maxWidth: '85%', alignSelf: 'flex-start' }}>
                    <div className="chat-bubble-avatar" style={{ width: '28px', height: '28px', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, background: 'rgba(255, 255, 255, 0.05)', border: '1px solid var(--border-color)', color: 'var(--text-secondary)' }}>
                      <Bot size={14} />
                    </div>
                    <div className="chat-bubble loading" style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'rgba(255, 255, 255, 0.03)', border: '1px solid var(--border-color)', borderRadius: '12px', padding: '10px 14px', color: 'var(--text-primary)' }}>
                      <RefreshCw size={14} className="spin" />
                      <span style={{ fontSize: '13px' }}>AI đang lục tìm tri thức...</span>
                    </div>
                  </div>
                )}
              </div>

              <form onSubmit={handleSendGlobalChat} className="chat-input-form" style={{ display: 'flex', gap: '10px', marginTop: 'auto' }}>
                <input 
                  type="text" 
                  className="chat-input-box" 
                  style={{ flex: 1, background: 'var(--neutral-bg)', border: '1px solid var(--border-color)', borderRadius: '8px', padding: '10px 14px', color: 'var(--text-primary)', fontSize: '13px', outline: 'none' }}
                  placeholder='Đặt câu hỏi, ví dụ: "Hiệu suất của dòng CRV4 Vertiv là bao nhiêu?" hoặc "Quy định UPS của khách hàng EVN..."'
                  value={globalChatInput}
                  onChange={(e) => setGlobalChatInput(e.target.value)}
                  disabled={globalChatLoading}
                />
                <button type="submit" className="chat-send-btn btn-primary" style={{ padding: '0 16px', height: 'auto', display: 'flex', alignItems: 'center', justifyContent: 'center' }} disabled={!globalChatInput.trim() || globalChatLoading}>
                  <Send size={16} />
                </button>
              </form>
            </div>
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
                    <div className="col-key-status">Trạng Thái</div>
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
      {modalOpen && createPortal(
        <div className="modal-backdrop">
          <div className="modal-content glass-card animate-in" style={{ maxWidth: wizardStep === 2 ? '900px' : '560px' }}>
            {/* Wizard Steps Indicator */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
              <div 
                style={{ display: 'flex', alignItems: 'center', gap: '8px', color: wizardStep === 1 ? 'var(--color-primary)' : 'var(--text-secondary)', fontWeight: wizardStep === 1 ? 600 : 400, cursor: wizardStep === 2 ? 'pointer' : 'default' }}
                onClick={() => { if (wizardStep === 2) setWizardStep(1); }}
              >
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
              {wizardStep === 1 ? (
                <>
                  <div className="form-group">
                    <label className="form-label">Tên dự án thầu</label>
                    <input 
                      type="text" 
                      className="form-input" 
                      placeholder="Ví dụ: Dự án mua sắm trang thiết bị CNTT..." 
                      value={projectName}
                      onChange={(e) => setProjectName(e.target.value)}
                      required 
                    />
                  </div>
                  <div className="form-group">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                      <label className="form-label" style={{ margin: 0 }}>Tên khách hàng</label>
                      <button
                        type="button"
                        onClick={() => {
                          setIsNewCustomer(!isNewCustomer);
                          setWizardNewCustomerName('');
                          setSelectedProjectCustomerId('');
                          setSubmitError(null);
                        }}
                        style={{
                          background: 'none',
                          border: 'none',
                          color: 'var(--primary)',
                          fontSize: '12px',
                          cursor: 'pointer',
                          fontWeight: 500,
                          padding: 0
                        }}
                      >
                        {isNewCustomer ? 'Chọn từ danh sách' : '+ Tạo mới khách hàng'}
                      </button>
                    </div>

                    {isNewCustomer ? (
                      <input
                        type="text"
                        className="form-input"
                        placeholder="Nhập tên khách hàng mới..."
                        value={wizardNewCustomerName}
                        onChange={(e) => setWizardNewCustomerName(e.target.value)}
                        required
                      />
                    ) : (
                      <select 
                        className="form-input" 
                        value={selectedProjectCustomerId} 
                        onChange={(e) => setSelectedProjectCustomerId(e.target.value)}
                        required
                      >
                        <option value="">-- Chọn khách hàng --</option>
                        {customers.map((c) => (
                          <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                      </select>
                    )}
                  </div>
                  {/* Hãng sản xuất mục tiêu được cấu hình riêng chi tiết cho từng hạng mục ở Bước 2 */}
                  {/* Dòng sản phẩm được dời hoàn toàn sang Bước 2 cấu hình chi tiết theo hạng mục */}
                  
                  <div className="form-group" style={{ marginTop: '24px' }}>
                    <label className="form-label">Tài liệu yêu cầu thầu</label>
                    {!selectedFile ? (
                      <div className="file-upload-zone">
                        <input 
                          type="file" 
                          id="rfp-file-input"
                          className="file-input-hidden" 
                          accept=".xlsx,.xls,.docx" 
                          onChange={handleFileChange}
                        />
                        <label htmlFor="rfp-file-input" className="file-upload-label">
                          <Upload size={32} className="upload-icon" />
                          <span className="upload-title">Nhấp hoặc Kéo thả tệp vào đây</span>
                          <span className="upload-subtitle">Chấp nhận tệp Excel (.xlsx, .xls) hoặc Word (.docx)</span>
                        </label>
                      </div>
                    ) : (
                      <div style={{ padding: '16px', borderRadius: '12px', background: 'rgba(99,102,241,0.05)', border: '1px dashed var(--color-primary)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <span className="file-name-selected" style={{ fontWeight: 500, color: 'var(--text-primary)', margin: 0 }}>
                          📁 {selectedFile.name} ({(selectedFile.size / 1024).toFixed(1)} KB)
                        </span>
                        <button type="button" className="btn btn-secondary" style={{ padding: '6px 12px', fontSize: '12px' }} onClick={() => { setSelectedFile(null); setPreviewItems([]); setColumnMappings({}); }}>
                          Thay đổi tệp
                        </button>
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div style={{ maxHeight: '60vh', overflowY: 'auto', paddingRight: '6px' }}>
                  {previewItems.length === 0 ? (
                    <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-secondary)' }}>
                      Không tìm thấy bảng hoặc trang nào khả dụng để cấu hình.
                    </div>
                  ) : (
                    <>
                      {/* Block 1 (Trên cùng): Cấu hình ánh xạ cột dùng chung cho toàn file */}
                      <div style={{ marginBottom: '20px', padding: '16px', borderRadius: '12px', background: 'rgba(99,102,241,0.05)', border: '1px solid rgba(99,102,241,0.15)' }}>
                        <h4 style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-primary)', marginBottom: '10px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                          📊 Cấu hình Cột Bản đồ (Áp dụng chung)
                        </h4>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
                          <div>
                            <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Mô tả</label>
                            <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={globalReqCol} onChange={(e) => setGlobalReqCol(parseInt(e.target.value))}>
                              <option value={-1}>-- Không chọn --</option>
                              {previewItems[0]?.headers.map((h, i) => <option key={i} value={i}>{h || `Cột ${i + 1}`}</option>)}
                            </select>
                          </div>
                          <div>
                            <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Đáp ứng</label>
                            <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={globalStatusCol} onChange={(e) => setGlobalStatusCol(parseInt(e.target.value))}>
                              <option value={-1}>-- Không chọn --</option>
                              {previewItems[0]?.headers.map((h, i) => <option key={i} value={i}>{h || `Cột ${i + 1}`}</option>)}
                            </select>
                          </div>
                          <div>
                            <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '4px', display: 'block' }}>Cột Thông số yêu cầu</label>
                            <select className="form-input" style={{ fontSize: '13px', padding: '6px 10px' }} value={globalRespCol} onChange={(e) => setGlobalRespCol(parseInt(e.target.value))}>
                              <option value={-1}>-- Không chọn --</option>
                              {previewItems[0]?.headers.map((h, i) => <option key={i} value={i}>{h || `Cột ${i + 1}`}</option>)}
                            </select>
                          </div>
                        </div>
                      </div>

                      {/* Block 2: Danh sách các khối nhỏ cho mỗi loại sản phẩm phát hiện trong file */}
                      <div style={{ marginBottom: '12px' }}>
                        <h4 style={{ fontSize: '14px', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '4px' }}>
                          📦 Hạng mục Sản phẩm phát hiện được
                        </h4>
                        <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '12px' }}>
                          Chọn hãng và dòng sản phẩm chi tiết cho mỗi hạng mục (sheet) cần làm đáp ứng dưới đây.
                        </p>
                      </div>

                      {previewItems.map((item) => {
                        const mapping = columnMappings[item.id];
                        const isSkipped = mapping?.skip;

                        return (
                          <div key={item.id} style={{ marginBottom: '12px', padding: '12px', borderRadius: '8px', background: isSkipped ? 'rgba(0,0,0,0.01)' : 'rgba(0,0,0,0.02)', border: '1px solid', borderColor: isSkipped ? 'rgba(0,0,0,0.03)' : 'rgba(0,0,0,0.08)', opacity: isSkipped ? 0.6 : 1 }}>
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: isSkipped ? '0' : '10px' }}>
                              <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-primary)' }}>
                                {item.type === 'excel' ? '📊' : '📄'} {item.name}
                              </span>
                              <button 
                                type="button" 
                                onClick={() => { handleToggleSkip(item.id); setSubmitError(null); }} 
                                style={{ 
                                  display: 'flex', 
                                  alignItems: 'center', 
                                  gap: '6px', 
                                  background: isSkipped ? 'rgba(239, 68, 68, 0.08)' : 'rgba(34, 197, 94, 0.08)', 
                                  border: isSkipped ? '1px solid rgba(239, 68, 68, 0.2)' : '1px solid rgba(34, 197, 94, 0.2)', 
                                  borderRadius: '20px',
                                  padding: '4px 12px',
                                  cursor: 'pointer', 
                                  color: isSkipped ? 'var(--color-danger)' : 'var(--color-success)', 
                                  fontSize: '12px', 
                                  fontWeight: 600,
                                  transition: 'all 0.2s ease',
                                  minWidth: 'auto',
                                  minHeight: 'auto',
                                  height: 'auto'
                                }}
                              >
                                {isSkipped ? <ToggleLeft size={16} /> : <ToggleRight size={16} />}
                                {isSkipped ? 'Bỏ qua' : 'Phân tích'}
                              </button>
                            </div>

                            {!isSkipped && (
                              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                                <div>
                                  <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '2px', display: 'block' }}>
                                    Hãng sản xuất <span style={{ color: 'var(--color-danger)' }}>*</span>
                                  </label>
                                  <select className="form-input" style={{ fontSize: '12px', padding: '4px 8px' }} value={mapping?.vendor ?? ''} onChange={(e) => { handleVendorChange(item.id, e.target.value); setSubmitError(null); }}>
                                    <option value="">-- Chọn hãng --</option>
                                    {availableVendors.map((v) => <option key={v} value={v}>{v}</option>)}
                                  </select>
                                </div>
                                <div>
                                  <label style={{ fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '2px', display: 'block' }}>
                                    Dòng sản phẩm <span style={{ color: 'var(--color-danger)' }}>*</span>
                                  </label>
                                  <input 
                                    type="text" 
                                    className="form-input" 
                                    style={{ fontSize: '12px', padding: '4px 8px' }} 
                                    placeholder="" 
                                    value={mapping?.models ?? ''} 
                                    onChange={(e) => { handleModelsChange(item.id, e.target.value); setSubmitError(null); }}
                                  />
                                </div>
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </>
                  )}
                </div>
              )}

              {submitError && (
                <div className="error-alert" style={{ marginTop: '16px', marginBottom: '0' }}>
                  <AlertCircle size={16} />
                  <span>{submitError}</span>
                </div>
              )}

              <div className="modal-actions" style={{ marginTop: '20px', borderTop: '1px solid rgba(0,0,0,0.05)', paddingTop: '20px' }}>
                <button type="button" className="btn btn-secondary" onClick={() => { setModalOpen(false); resetCreateProjectForm(); }}>Hủy</button>
                {wizardStep === 2 && (
                  <button type="button" className="btn btn-secondary" onClick={() => { setWizardStep(1); setSubmitError(null); }} style={{ marginRight: 'auto' }}>
                    Quay lại
                  </button>
                )}
                {wizardStep === 2 ? (
                  <button type="submit" className="btn btn-primary" disabled={submitting}>
                    {submitting ? 'Đang khởi tạo...' : 'Bắt đầu phân tích'}
                  </button>
                ) : (
                  <button type="button" className="btn btn-primary" disabled={!selectedFile || previewing || !projectName || (!selectedProjectCustomerId && !isNewCustomer)} onClick={() => { if (previewItems.length > 0) { setWizardStep(2); setSubmitError(null); } else setSubmitError('Vui lòng chờ tệp được phân tích cấu trúc.'); }}>
                    Tiếp theo <ChevronRight size={16} />
                  </button>
                )}
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {showCreateCustomerModal && createPortal(
        <div className="modal-backdrop">
          <div className="modal-content glass-card animate-in" style={{ maxWidth: '480px' }}>
            <h3 className="modal-title">
              <Users size={18} style={{ color: 'var(--primary)' }} />
              Thêm Khách Hàng mới
            </h3>
            <form onSubmit={handleCreateCustomer}>
              <div className="form-group">
                <label className="form-label">Tên khách hàng</label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="Ví dụ: Ngân hàng Agribank, Tập đoàn Viettel..."
                  value={newCustomerName}
                  onChange={e => setNewCustomerName(e.target.value)}
                  autoFocus
                  required
                />
              </div>

              {createCustomerError && (
                <div className="error-alert" style={{ marginTop: '12px' }}>
                  <AlertCircle size={16} />
                  <span>{createCustomerError}</span>
                </div>
              )}

              <div className="modal-actions" style={{ marginTop: '20px', paddingTop: '16px', borderTop: '1px solid rgba(0,0,0,0.05)' }}>
                <button type="button" className="btn btn-secondary" onClick={() => { setShowCreateCustomerModal(false); setNewCustomerName(''); }} disabled={creatingCustomer}>
                  Hủy
                </button>
                <button type="submit" className="btn btn-primary" disabled={creatingCustomer || !newCustomerName.trim()}>
                  {creatingCustomer ? 'Đang tạo...' : 'Thêm khách hàng'}
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {renameProject && createPortal(
        <div className="modal-backdrop">
          <div className="modal-content glass-card animate-in" style={{ maxWidth: '480px' }}>
            <h3 className="modal-title">
              <Edit3 size={18} style={{ color: 'var(--primary)' }} />
              Sửa tên dự án thầu
            </h3>
            <form onSubmit={handleRenameSubmit}>
              <div className="form-group">
                <label className="form-label">Tên dự án mới</label>
                <input
                  type="text"
                  className="form-input"
                  value={renameName}
                  onChange={e => setRenameName(e.target.value)}
                  autoFocus
                  required
                />
              </div>

              <div className="modal-actions" style={{ marginTop: '20px', paddingTop: '16px', borderTop: '1px solid rgba(0,0,0,0.05)' }}>
                <button type="button" className="btn btn-secondary" onClick={() => { setRenameProject(null); setRenameName(''); }}>
                  Hủy
                </button>
                <button type="submit" className="btn btn-primary" disabled={!renameName.trim()}>
                  Lưu thay đổi
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}
        </div>{/* end dashboard-main-panel */}
    </div>
  );
};
