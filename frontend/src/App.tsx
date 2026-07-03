import { useState } from 'react';
import { Dashboard } from './components/Dashboard';
import { Workspace } from './components/Workspace';
import { Briefcase } from 'lucide-react';

function App() {
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);

  return (
    <div className="app-container">
      {/* Global Header */}
      <header className="header">
        <div className="brand" onClick={() => setSelectedProjectId(null)} style={{ cursor: 'pointer' }}>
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
          onBack={() => setSelectedProjectId(null)} 
        />
      ) : (
        <Dashboard 
          onSelectProject={(id) => setSelectedProjectId(id)} 
        />
      )}
    </div>
  );
}

export default App;
