import { useState, useEffect, useCallback } from 'react';
import { Dashboard } from './components/Dashboard';
import { Workspace } from './components/Workspace';
import { Briefcase } from 'lucide-react';

/**
 * Parse the URL hash to extract navigation state.
 * Supported formats:
 *   #/project/{projectId}       → Workspace view
 *   #/tab/{tabName}             → Dashboard with specific tab
 *   #/customer/{customerId}     → Dashboard > Customer detail
 *   (empty or anything else)    → Dashboard default
 */
function parseHash(): { projectId: string | null; tab: string | null; customerId: string | null } {
  const hash = window.location.hash.replace(/^#\/?/, '');
  const parts = hash.split('/');

  if (parts[0] === 'project' && parts[1]) {
    return { projectId: parts[1], tab: null, customerId: null };
  }
  if (parts[0] === 'customer' && parts[1]) {
    return { projectId: null, tab: 'customers', customerId: parts[1] };
  }
  if (parts[0] === 'tab' && parts[1]) {
    return { projectId: null, tab: parts[1], customerId: null };
  }
  return { projectId: null, tab: null, customerId: null };
}

function App() {
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(() => parseHash().projectId);
  const [initialTab, setInitialTab] = useState<string | null>(() => parseHash().tab);
  const [initialCustomerId, setInitialCustomerId] = useState<string | null>(() => parseHash().customerId);

  // Sync state → URL hash
  const navigateToProject = useCallback((id: string) => {
    setSelectedProjectId(id);
    window.location.hash = `#/project/${id}`;
  }, []);

  const navigateToHome = useCallback(() => {
    setSelectedProjectId(null);
    setInitialCustomerId(null);
    // Preserve tab in hash if set via localStorage
    const savedTab = localStorage.getItem('dashboard_active_tab');
    window.location.hash = savedTab ? `#/tab/${savedTab}` : '';
  }, []);

  // Listen for browser back/forward navigation
  useEffect(() => {
    const onHashChange = () => {
      const { projectId, tab, customerId } = parseHash();
      setSelectedProjectId(projectId);
      setInitialTab(tab);
      setInitialCustomerId(customerId);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  return (
    <div className="app-container">
      {/* Global Header */}
      <header className="header">
        <div className="brand" onClick={navigateToHome} style={{ cursor: 'pointer' }}>
          <Briefcase size={24} style={{ color: 'var(--primary)' }} />
          <span>RFP Assistant AI</span>
        </div>
        <div className="header-meta">
          <span style={{ fontSize: '0.8125rem', color: 'var(--text-secondary)' }}>
            Phiên bản 1.0.0
          </span>
        </div>
      </header>

      {/* Main Content Area */}
      {selectedProjectId ? (
        <Workspace 
          projectId={selectedProjectId} 
          onBack={navigateToHome} 
        />
      ) : (
        <Dashboard 
          onSelectProject={navigateToProject}
          initialTab={initialTab}
          initialCustomerId={initialCustomerId}
        />
      )}
    </div>
  );
}

export default App;
