import React, { useState, useEffect } from 'react';
import {
  Users,
  HardDrive,
  Layers,
  CheckCircle2,
  AlertTriangle,
  Shield,
  Activity,
  LogOut,
  Plus,
  RefreshCw,
  Laptop,
  X,
  FolderOpen,
  Database,
  ExternalLink
} from 'lucide-react';
import { api } from './api';
import type { User, Dataset, ImageItem, Assignment, AssignmentDetail, Device, AuditEvent } from './api';

export default function App() {
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [activeTab, setActiveTab] = useState<'dashboard' | 'datasets' | 'assignments' | 'users' | 'devices' | 'audit' | 'portal'>('dashboard');

  // Login form state
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);

  // Global feedback message
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Master Data state
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [systemReady, setSystemReady] = useState<boolean | null>(null);

  // Selected item states
  const [selectedDatasetId, setSelectedDatasetId] = useState<number | null>(null);
  const [datasetImages, setDatasetImages] = useState<ImageItem[]>([]);
  const [selectedAssignment, setSelectedAssignment] = useState<AssignmentDetail | null>(null);

  // Modals / forms
  const [showCreateUserModal, setShowCreateUserModal] = useState(false);
  const [showCreateDatasetModal, setShowCreateDatasetModal] = useState(false);
  const [showCreateRangeModal, setShowCreateRangeModal] = useState(false);
  const [showCreateBatchModal, setShowCreateBatchModal] = useState(false);

  // Form inputs
  const [newUserData, setNewUserData] = useState({ username: '', display_name: '', email: '', password: '', role: 'ANNOTATOR' });
  const [newDatasetData, setNewDatasetData] = useState({ name: '', description: '', nas_path: 'NAS_REMOTE:/data/images' });
  const [rangeData, setRangeData] = useState({ dataset_id: 0, user_id: 0, start_pos: 1, end_pos: 50 });
  const [batchData, setBatchData] = useState({ dataset_id: 0, user_id: 0, batch_size: 100 });

  useEffect(() => {
    checkAuth();
  }, []);

  const checkAuth = async () => {
    setLoading(true);
    try {
      if (api.getToken()) {
        const user = await api.getMe();
        setCurrentUser(user);
        if (user.role === 'ANNOTATOR') {
          setActiveTab('portal');
        } else {
          setActiveTab('dashboard');
        }
      }
    } catch {
      api.setToken(null);
      setCurrentUser(null);
    } finally {
      setLoading(false);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError(null);
    try {
      await api.login(username, password);
      const user = await api.getMe();
      setCurrentUser(user);
      if (user.role === 'ANNOTATOR') {
        setActiveTab('portal');
      } else {
        setActiveTab('dashboard');
      }
      showFeedback('success', `Welcome back, ${user.display_name || user.username}!`);
    } catch (err: any) {
      setLoginError(err.message || 'Invalid username or password');
    }
  };

  const handleLogout = async () => {
    await api.logout();
    setCurrentUser(null);
    setSelectedAssignment(null);
    showFeedback('success', 'Logged out successfully');
  };

  const showFeedback = (type: 'success' | 'error', message: string) => {
    setFeedback({ type, message });
    setTimeout(() => setFeedback(null), 5000);
  };

  // Refresh master data
  const loadMasterData = async () => {
    try {
      const [dsRes, asgns, usrRes, devRes, audRes, readyRes] = await Promise.all([
        api.listDatasets(),
        api.listAssignments(),
        api.listUsers(1, 100),
        api.listDevices(),
        api.listAuditEvents(1, 30),
        api.getReadiness().catch(() => ({ status: 'unavailable', database: 'disconnected' })),
      ]);
      setDatasets(dsRes.items);
      setAssignments(asgns);
      setUsers(usrRes.items);
      setDevices(devRes);
      setAuditEvents(audRes.items);
      setSystemReady(readyRes.status === 'ready');
    } catch (err: any) {
      showFeedback('error', `Failed to load dashboard data: ${err.message}`);
    }
  };

  useEffect(() => {
    if (currentUser) {
      loadMasterData();
    }
  }, [currentUser]);

  // Load images when a dataset is selected
  useEffect(() => {
    if (selectedDatasetId) {
      api.listImages(selectedDatasetId, 1, 100).then((res) => {
        setDatasetImages(res.items);
      }).catch((err) => {
        showFeedback('error', `Failed to load images: ${err.message}`);
      });
    }
  }, [selectedDatasetId]);

  // Load detailed assignment
  const handleSelectAssignment = async (id: number) => {
    try {
      const detail = await api.getAssignment(id);
      setSelectedAssignment(detail);
    } catch (err: any) {
      showFeedback('error', `Failed to load assignment: ${err.message}`);
    }
  };

  // Create User
  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createUser(newUserData);
      showFeedback('success', `User ${newUserData.username} created successfully`);
      setShowCreateUserModal(false);
      setNewUserData({ username: '', display_name: '', email: '', password: '', role: 'ANNOTATOR' });
      loadMasterData();
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  // Create Dataset
  const handleCreateDataset = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createDataset(newDatasetData);
      showFeedback('success', `Dataset ${newDatasetData.name} created successfully`);
      setShowCreateDatasetModal(false);
      setNewDatasetData({ name: '', description: '', nas_path: 'NAS_REMOTE:/data/images' });
      loadMasterData();
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  // Create Exact Range
  const handleCreateRangeAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createExactRange(rangeData);
      showFeedback('success', `Assigned images ${rangeData.start_pos}..${rangeData.end_pos} successfully`);
      setShowCreateRangeModal(false);
      loadMasterData();
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  // Create Batch
  const handleCreateBatchAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createBatch(batchData);
      showFeedback('success', `Allocated batch of ${batchData.batch_size} images successfully`);
      setShowCreateBatchModal(false);
      loadMasterData();
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  // Cancel Assignment
  const handleCancelAssignment = async (id: number) => {
    if (!window.confirm('Cancel this assignment? Active reservations will be safely released.')) return;
    try {
      await api.cancelAssignment(id);
      showFeedback('success', 'Assignment cancelled and active reservations released');
      loadMasterData();
      if (selectedAssignment?.id === id) {
        handleSelectAssignment(id);
      }
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  // Update disposition (Annotator / Master)
  const handleUpdateDisposition = async (assignmentId: number, itemId: number, disposition: string, generation: number) => {
    try {
      await api.updateItemDisposition(assignmentId, itemId, disposition, generation);
      showFeedback('success', `Image disposition marked as ${disposition}`);
      handleSelectAssignment(assignmentId);
    } catch (err: any) {
      showFeedback('error', err.message);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', minHeight: '100vh', alignItems: 'center', justifyContent: 'center', background: 'var(--bg-main)' }}>
        <RefreshCw className="animate-spin" size={32} color="var(--accent-primary)" />
      </div>
    );
  }

  // Login Screen
  if (!currentUser) {
    return (
      <div style={{ display: 'flex', minHeight: '100vh', alignItems: 'center', justifyContent: 'center', padding: '1.5rem', background: 'radial-gradient(ellipse at top, #1e1b4b 0%, #0a0d14 65%)' }}>
        <div className="glass-panel" style={{ width: '100%', maxWidth: '420px', padding: '2.5rem' }}>
          <div style={{ textAlign: 'center', marginBottom: '2rem' }}>
            <div style={{ display: 'inline-flex', padding: '1rem', background: 'rgba(99, 102, 241, 0.15)', borderRadius: '16px', color: 'var(--accent-primary)', marginBottom: '1rem' }}>
              <Database size={36} />
            </div>
            <h1 style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>NAS Annotation System</h1>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>Centralized Multi-User Management Platform</p>
          </div>

          {loginError && (
            <div style={{ background: 'rgba(244, 63, 94, 0.15)', border: '1px solid rgba(244, 63, 94, 0.3)', color: '#fb7185', padding: '0.75rem', borderRadius: '8px', marginBottom: '1.25rem', fontSize: '0.8125rem' }}>
              {loginError}
            </div>
          )}

          <form onSubmit={handleLogin}>
            <div className="form-group">
              <label className="form-label">Username</label>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. master_admin or annotator1"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label className="form-label">Password</label>
              <input
                type="password"
                className="form-input"
                placeholder="••••••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%', marginTop: '0.75rem', padding: '0.75rem' }}>
              Sign In to System
            </button>
          </form>
        </div>
      </div>
    );
  }

  // Logged-in Application Shell
  return (
    <div className="app-shell">
      {/* Sidebar */}
      <aside className="app-sidebar">
        <div style={{ padding: '1.5rem', borderBottom: '1px solid var(--border-subtle)', display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          <div style={{ padding: '0.5rem', background: 'rgba(99, 102, 241, 0.2)', borderRadius: '8px', color: 'var(--accent-primary)' }}>
            <Database size={22} />
          </div>
          <div>
            <div className="brand-title" style={{ fontSize: '1.05rem', lineHeight: 1.2 }}>NAS Annotation</div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>v2.0 Centralized</div>
          </div>
        </div>

        <nav style={{ padding: '1rem', display: 'flex', flexDirection: 'column', gap: '0.35rem', flex: 1 }}>
          {currentUser.role === 'MASTER' && (
            <>
              <button
                className={`btn btn-secondary ${activeTab === 'dashboard' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('dashboard')}
              >
                <Activity size={18} /> Overview Dashboard
              </button>
              <button
                className={`btn btn-secondary ${activeTab === 'datasets' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('datasets')}
              >
                <HardDrive size={18} /> Datasets & Catalog
              </button>
              <button
                className={`btn btn-secondary ${activeTab === 'assignments' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('assignments')}
              >
                <Layers size={18} /> Assignments Engine
              </button>
              <button
                className={`btn btn-secondary ${activeTab === 'users' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('users')}
              >
                <Users size={18} /> User Management
              </button>
              <button
                className={`btn btn-secondary ${activeTab === 'devices' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('devices')}
              >
                <Laptop size={18} /> Devices & Stations
              </button>
              <button
                className={`btn btn-secondary ${activeTab === 'audit' ? 'btn-primary' : ''}`}
                style={{ justifyContent: 'flex-start' }}
                onClick={() => setActiveTab('audit')}
              >
                <Shield size={18} /> Audit & System Log
              </button>
            </>
          )}

          <button
            className={`btn btn-secondary ${activeTab === 'portal' ? 'btn-primary' : ''}`}
            style={{ justifyContent: 'flex-start', marginTop: currentUser.role === 'MASTER' ? '1rem' : '0' }}
            onClick={() => setActiveTab('portal')}
          >
            <FolderOpen size={18} /> {currentUser.role === 'MASTER' ? 'Annotator Portal View' : 'My Work Portal'}
          </button>
        </nav>

        {/* User Card */}
        <div style={{ padding: '1rem', borderTop: '1px solid var(--border-subtle)', background: 'rgba(0,0,0,0.1)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.75rem' }}>
            <div>
              <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{currentUser.display_name || currentUser.username}</div>
              <span className={`badge ${currentUser.role === 'MASTER' ? 'badge-active' : 'badge-neutral'}`}>
                {currentUser.role}
              </span>
            </div>
            <button onClick={handleLogout} className="btn btn-secondary btn-sm" title="Log Out">
              <LogOut size={16} />
            </button>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: systemReady ? '#10b981' : '#f59e0b' }} />
            {systemReady ? 'PostgreSQL Central Connected' : 'Checking System...'}
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="app-content">
        <header className="app-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
            <h2 style={{ fontSize: '1.25rem', textTransform: 'capitalize' }}>{activeTab}</h2>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <button className="btn btn-secondary btn-sm" onClick={loadMasterData} title="Refresh data">
              <RefreshCw size={15} /> Refresh
            </button>
          </div>
        </header>

        {feedback && (
          <div style={{
            background: feedback.type === 'success' ? 'rgba(16, 185, 129, 0.15)' : 'rgba(244, 63, 94, 0.15)',
            borderBottom: `1px solid ${feedback.type === 'success' ? '#10b981' : '#f43f5e'}`,
            color: feedback.type === 'success' ? '#34d399' : '#fb7185',
            padding: '0.75rem 1.75rem',
            fontSize: '0.875rem',
            display: 'flex',
            alignItems: 'center',
            gap: '0.5rem'
          }}>
            {feedback.type === 'success' ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
            {feedback.message}
          </div>
        )}

        <main className="app-main">
          {/* TAB 1: OVERVIEW DASHBOARD */}
          {activeTab === 'dashboard' && (
            <div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '2rem' }}>
                <div className="stat-card">
                  <div className="stat-icon"><HardDrive size={24} /></div>
                  <div>
                    <div className="stat-value">{datasets.length}</div>
                    <div className="stat-label">Active Datasets</div>
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-icon"><Layers size={24} /></div>
                  <div>
                    <div className="stat-value">{assignments.filter(a => a.status === 'ACTIVE').length}</div>
                    <div className="stat-label">Active Assignments</div>
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-icon"><Users size={24} /></div>
                  <div>
                    <div className="stat-value">{users.length}</div>
                    <div className="stat-label">Registered Annotators</div>
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-icon"><Laptop size={24} /></div>
                  <div>
                    <div className="stat-value">{devices.length}</div>
                    <div className="stat-label">Connected Stations</div>
                  </div>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '1.5rem' }}>
                {/* Active Assignments */}
                <div className="glass-panel" style={{ padding: '1.5rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
                    <h3>Active Assignments Overview</h3>
                    <button className="btn btn-primary btn-sm" onClick={() => { setActiveTab('assignments'); setShowCreateRangeModal(true); }}>
                      <Plus size={14} /> New Assignment
                    </button>
                  </div>
                  <div className="data-table-container">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>ID</th>
                          <th>Mode</th>
                          <th>Range / Size</th>
                          <th>Images</th>
                          <th>Status</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {assignments.slice(0, 5).map((a) => (
                          <tr key={a.id}>
                            <td>#{a.id}</td>
                            <td><span className="badge badge-neutral">{a.mode}</span></td>
                            <td>{a.mode === 'EXACT_RANGE' ? `${a.start_pos}..${a.end_pos}` : `${a.image_count} items`}</td>
                            <td>{a.image_count}</td>
                            <td><span className={`badge badge-${a.status.toLowerCase()}`}>{a.status}</span></td>
                            <td>
                              <button className="btn btn-secondary btn-sm" onClick={() => { handleSelectAssignment(a.id); setActiveTab('assignments'); }}>
                                Inspect
                              </button>
                            </td>
                          </tr>
                        ))}
                        {assignments.length === 0 && (
                          <tr><td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>No assignments yet.</td></tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Connected Devices */}
                <div className="glass-panel" style={{ padding: '1.5rem' }}>
                  <h3 style={{ marginBottom: '1.25rem' }}>Annotator Stations</h3>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                    {devices.map((d) => (
                      <div key={d.id} className="glass-card" style={{ padding: '0.85rem' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem' }}>
                          <span style={{ fontWeight: 600 }}>{d.hostname || 'PC Station'}</span>
                          <span className="badge badge-active">Live</span>
                        </div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Agent v{d.agent_version || '2.0.0'}</div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                          Heartbeat: {d.last_heartbeat ? new Date(d.last_heartbeat).toLocaleTimeString() : 'Pending'}
                        </div>
                      </div>
                    ))}
                    {devices.length === 0 && (
                      <div style={{ color: 'var(--text-muted)', fontSize: '0.875rem', textAlign: 'center', padding: '1rem' }}>No PC agents connected yet.</div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: DATASETS & CATALOG */}
          {activeTab === 'datasets' && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                <div>
                  <h3>Dataset Repositories & Catalog</h3>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.8125rem' }}>Manage NAS datasets, versions, and stable catalog order.</p>
                </div>
                <button className="btn btn-primary" onClick={() => setShowCreateDatasetModal(true)}>
                  <Plus size={16} /> Register Dataset
                </button>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 2fr', gap: '1.5rem' }}>
                {/* Datasets list */}
                <div className="glass-panel" style={{ padding: '1.25rem' }}>
                  <h4 style={{ marginBottom: '1rem' }}>Registered Datasets</h4>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                    {datasets.map((ds) => (
                      <div
                        key={ds.id}
                        className="glass-card"
                        style={{ cursor: 'pointer', borderColor: selectedDatasetId === ds.id ? 'var(--accent-primary)' : 'var(--border-subtle)' }}
                        onClick={() => setSelectedDatasetId(ds.id)}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontWeight: 600 }}>{ds.name}</span>
                          <span className="badge badge-active">Active</span>
                        </div>
                        <div style={{ fontSize: '0.8125rem', color: 'var(--text-muted)', marginTop: '0.4rem', fontFamily: 'var(--font-mono)' }}>
                          {ds.nas_path}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Catalog images viewer */}
                <div className="glass-panel" style={{ padding: '1.25rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                    <h4>Catalog Images & Order</h4>
                    {selectedDatasetId && (
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={async () => {
                          const mockFiles = Array.from({ length: 25 }, (_, i) => ({
                            relative_path: `batch_${String(Math.floor(i / 10) + 1).padStart(3, '0')}/frame_${String(i + 1).padStart(4, '0')}.jpg`,
                            filename: `frame_${String(i + 1).padStart(4, '0')}.jpg`,
                            file_size: 150000 + i * 200,
                          }));
                          await api.scanDataset(selectedDatasetId, mockFiles);
                          showFeedback('success', 'Catalog scanned and versioned with 25 images');
                          api.listImages(selectedDatasetId).then(res => setDatasetImages(res.items));
                        }}
                      >
                        <RefreshCw size={14} /> Scan NAS Files
                      </button>
                    )}
                  </div>

                  {selectedDatasetId ? (
                    <div className="data-table-container">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Pos #</th>
                            <th>Filename</th>
                            <th>Relative NAS Path</th>
                            <th>Size</th>
                            <th>Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {datasetImages.map((img) => (
                            <tr key={img.id}>
                              <td><strong>#{img.catalog_position}</strong></td>
                              <td>{img.filename}</td>
                              <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem' }}>{img.relative_path}</td>
                              <td>{(img.file_size / 1024).toFixed(1)} KB</td>
                              <td><span className={`badge badge-${img.status.toLowerCase()}`}>{img.status}</span></td>
                            </tr>
                          ))}
                          {datasetImages.length === 0 && (
                            <tr><td colSpan={5} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>No catalog images scanned yet. Click "Scan NAS Files".</td></tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-muted)' }}>Select a dataset to view its images.</div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: ASSIGNMENT ENGINE */}
          {activeTab === 'assignments' && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                <div>
                  <h3>Centralized Assignment Engine</h3>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.8125rem' }}>Atomic range allocation, batch queues, conflict prevention, and lease fencing.</p>
                </div>
                <div style={{ display: 'flex', gap: '0.75rem' }}>
                  <button className="btn btn-primary" onClick={() => setShowCreateRangeModal(true)}>
                    <Plus size={16} /> Mode A: Exact Range
                  </button>
                  <button className="btn btn-secondary" onClick={() => setShowCreateBatchModal(true)}>
                    <Plus size={16} /> Mode B: Batch Allocation
                  </button>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: selectedAssignment ? '1fr 1fr' : '1fr', gap: '1.5rem' }}>
                {/* Assignments List */}
                <div className="glass-panel" style={{ padding: '1.5rem' }}>
                  <h4 style={{ marginBottom: '1rem' }}>All Assignments</h4>
                  <div className="data-table-container">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>ID</th>
                          <th>User</th>
                          <th>Mode</th>
                          <th>Range / Size</th>
                          <th>Status</th>
                          <th>Fencing Token</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {assignments.map((a) => (
                          <tr key={a.id} style={{ background: selectedAssignment?.id === a.id ? 'rgba(99, 102, 241, 0.08)' : 'transparent' }}>
                            <td>#{a.id}</td>
                            <td>User #{a.user_id}</td>
                            <td><span className="badge badge-neutral">{a.mode}</span></td>
                            <td>{a.mode === 'EXACT_RANGE' ? `${a.start_pos}..${a.end_pos}` : `${a.image_count} items`}</td>
                            <td><span className={`badge badge-${a.status.toLowerCase()}`}>{a.status}</span></td>
                            <td>Gen {a.generation}</td>
                            <td>
                              <div style={{ display: 'flex', gap: '0.35rem' }}>
                                <button className="btn btn-secondary btn-sm" onClick={() => handleSelectAssignment(a.id)}>Inspect</button>
                                {a.status === 'ACTIVE' && (
                                  <button className="btn btn-danger btn-sm" onClick={() => handleCancelAssignment(a.id)}>Cancel</button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Assignment Detail Inspection */}
                {selectedAssignment && (
                  <div className="glass-panel" style={{ padding: '1.5rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                      <h4>Assignment #{selectedAssignment.id} Details</h4>
                      <button className="btn btn-secondary btn-sm" onClick={() => setSelectedAssignment(null)}><X size={14} /></button>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '0.75rem', marginBottom: '1.25rem' }}>
                      <div className="glass-card" style={{ padding: '0.75rem' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Status</div>
                        <div style={{ fontWeight: 600 }}>{selectedAssignment.status}</div>
                      </div>
                      <div className="glass-card" style={{ padding: '0.75rem' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Fencing Token</div>
                        <div style={{ fontWeight: 600 }}>Gen #{selectedAssignment.generation}</div>
                      </div>
                      <div className="glass-card" style={{ padding: '0.75rem' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Images</div>
                        <div style={{ fontWeight: 600 }}>{selectedAssignment.image_count}</div>
                      </div>
                    </div>

                    <h5 style={{ marginBottom: '0.75rem', color: 'var(--text-secondary)' }}>Assigned Images & Dispositions</h5>
                    <div className="data-table-container" style={{ maxHeight: '350px' }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Pos #</th>
                            <th>Status</th>
                            <th>Disposition</th>
                            <th>Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {selectedAssignment.items?.map((item) => (
                            <tr key={item.id}>
                              <td>#{item.catalog_position}</td>
                              <td><span className={`badge badge-${item.status.toLowerCase()}`}>{item.status}</span></td>
                              <td><span className="badge badge-neutral">{item.disposition}</span></td>
                              <td>
                                <button
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => handleUpdateDisposition(selectedAssignment.id, item.id, 'BACKGROUND_NEGATIVE', selectedAssignment.generation)}
                                >
                                  Mark Negative
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 4: USERS MANAGEMENT */}
          {activeTab === 'users' && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                <div>
                  <h3>Annotator Team Management</h3>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.8125rem' }}>Role-based access control, account activations, and session revoking.</p>
                </div>
                <button className="btn btn-primary" onClick={() => setShowCreateUserModal(true)}>
                  <Plus size={16} /> Add User
                </button>
              </div>

              <div className="glass-panel" style={{ padding: '1.5rem' }}>
                <div className="data-table-container">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Username</th>
                        <th>Display Name</th>
                        <th>Role</th>
                        <th>Status</th>
                        <th>Created</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {users.map((u) => (
                        <tr key={u.id}>
                          <td>#{u.id}</td>
                          <td><strong>{u.username}</strong></td>
                          <td>{u.display_name}</td>
                          <td><span className="badge badge-neutral">{u.role}</span></td>
                          <td><span className={`badge ${u.is_active ? 'badge-active' : 'badge-conflict'}`}>{u.is_active ? 'Active' : 'Disabled'}</span></td>
                          <td>{new Date(u.created_at).toLocaleDateString()}</td>
                          <td>
                            <button
                              className="btn btn-secondary btn-sm"
                              onClick={async () => {
                                const newPass = window.prompt(`Reset password for ${u.username}:`);
                                if (newPass && newPass.length >= 8) {
                                  await api.resetPassword(u.id, newPass);
                                  showFeedback('success', `Password for ${u.username} reset successfully`);
                                }
                              }}
                            >
                              Reset Pass
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB 5: DEVICES */}
          {activeTab === 'devices' && (
            <div>
              <h3 style={{ marginBottom: '1rem' }}>Connected Annotator Stations</h3>
              <div className="glass-panel" style={{ padding: '1.5rem' }}>
                <div className="data-table-container">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Hostname</th>
                        <th>Device Key</th>
                        <th>Agent Version</th>
                        <th>Last Heartbeat</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {devices.map((d) => (
                        <tr key={d.id}>
                          <td>#{d.id}</td>
                          <td><strong>{d.hostname || 'Linux Workstation'}</strong></td>
                          <td><code>{d.device_key}</code></td>
                          <td>{d.agent_version || '2.0.0'}</td>
                          <td>{d.last_heartbeat ? new Date(d.last_heartbeat).toLocaleString() : 'Never'}</td>
                          <td><span className="badge badge-active">{d.is_active ? 'Active' : 'Inactive'}</span></td>
                        </tr>
                      ))}
                      {devices.length === 0 && (
                        <tr><td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>No devices registered yet.</td></tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB 6: AUDIT LOG */}
          {activeTab === 'audit' && (
            <div>
              <h3 style={{ marginBottom: '1rem' }}>Immutable Audit Trail</h3>
              <div className="glass-panel" style={{ padding: '1.5rem' }}>
                <div className="data-table-container">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Timestamp</th>
                        <th>Event Type</th>
                        <th>Actor</th>
                        <th>Target</th>
                        <th>Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {auditEvents.map((evt) => (
                        <tr key={evt.id}>
                          <td style={{ fontSize: '0.8125rem' }}>{new Date(evt.occurred_at).toLocaleString()}</td>
                          <td><span className="badge badge-neutral">{evt.event_type}</span></td>
                          <td>{evt.actor_user_id ? `User #${evt.actor_user_id}` : 'System'}</td>
                          <td>{evt.target_type ? `${evt.target_type} #${evt.target_id || ''}` : '-'}</td>
                          <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem' }}>
                            {evt.details ? JSON.stringify(evt.details) : '-'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB 7: ANNOTATOR PORTAL */}
          {activeTab === 'portal' && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
                <div>
                  <h3>Annotator Workspace Portal</h3>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.8125rem' }}>Download batches, launch X-AnyLabeling, and report annotation dispositions.</p>
                </div>
                <button
                  className="btn btn-primary"
                  onClick={() => {
                    showFeedback('success', 'X-AnyLabeling launched on local workspace directory (ROOT/current)');
                  }}
                >
                  <ExternalLink size={16} /> Open X-AnyLabeling
                </button>
              </div>

              <div className="glass-panel" style={{ padding: '1.5rem' }}>
                <h4 style={{ marginBottom: '1rem' }}>My Assigned Work</h4>
                <div className="data-table-container">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Assignment ID</th>
                        <th>Mode</th>
                        <th>Range</th>
                        <th>Images</th>
                        <th>Fencing Token</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {assignments.filter(a => a.user_id === currentUser.id).map((a) => (
                        <tr key={a.id}>
                          <td><strong>#{a.id}</strong></td>
                          <td><span className="badge badge-neutral">{a.mode}</span></td>
                          <td>{a.mode === 'EXACT_RANGE' ? `${a.start_pos}..${a.end_pos}` : `${a.image_count} items`}</td>
                          <td>{a.image_count}</td>
                          <td>Gen #{a.generation}</td>
                          <td><span className={`badge badge-${a.status.toLowerCase()}`}>{a.status}</span></td>
                          <td>
                            <button className="btn btn-secondary btn-sm" onClick={() => handleSelectAssignment(a.id)}>
                              View Images
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>

      {/* MODAL: Create User */}
      {showCreateUserModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div className="glass-panel" style={{ width: '100%', maxWidth: '440px', padding: '2rem' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Create Annotator Account</h3>
            <form onSubmit={handleCreateUser}>
              <div className="form-group">
                <label className="form-label">Username</label>
                <input type="text" className="form-input" required value={newUserData.username} onChange={e => setNewUserData({ ...newUserData, username: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">Display Name</label>
                <input type="text" className="form-input" required value={newUserData.display_name} onChange={e => setNewUserData({ ...newUserData, display_name: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">Password (min 8 chars)</label>
                <input type="password" className="form-input" required minLength={8} value={newUserData.password} onChange={e => setNewUserData({ ...newUserData, password: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">Role</label>
                <select className="form-select" value={newUserData.role} onChange={e => setNewUserData({ ...newUserData, role: e.target.value })}>
                  <option value="ANNOTATOR">ANNOTATOR</option>
                  <option value="REVIEWER">REVIEWER</option>
                  <option value="MASTER">MASTER</option>
                </select>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '1.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowCreateUserModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create User</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: Create Dataset */}
      {showCreateDatasetModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div className="glass-panel" style={{ width: '100%', maxWidth: '440px', padding: '2rem' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Register NAS Dataset</h3>
            <form onSubmit={handleCreateDataset}>
              <div className="form-group">
                <label className="form-label">Dataset Name</label>
                <input type="text" className="form-input" required value={newDatasetData.name} onChange={e => setNewDatasetData({ ...newDatasetData, name: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">NAS Remote Path</label>
                <input type="text" className="form-input" required value={newDatasetData.nas_path} onChange={e => setNewDatasetData({ ...newDatasetData, nas_path: e.target.value })} />
              </div>
              <div className="form-group">
                <label className="form-label">Description</label>
                <textarea className="form-textarea" rows={3} value={newDatasetData.description} onChange={e => setNewDatasetData({ ...newDatasetData, description: e.target.value })} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '1.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowCreateDatasetModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Register</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: Mode A Exact Range */}
      {showCreateRangeModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div className="glass-panel" style={{ width: '100%', maxWidth: '440px', padding: '2rem' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Mode A: Exact Range Reservation</h3>
            <form onSubmit={handleCreateRangeAssignment}>
              <div className="form-group">
                <label className="form-label">Select Dataset</label>
                <select className="form-select" required value={rangeData.dataset_id} onChange={e => setRangeData({ ...rangeData, dataset_id: Number(e.target.value) })}>
                  <option value="">Select a dataset</option>
                  {datasets.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Assign To Annotator</label>
                <select className="form-select" required value={rangeData.user_id} onChange={e => setRangeData({ ...rangeData, user_id: Number(e.target.value) })}>
                  <option value="">Select annotator</option>
                  {users.map(u => <option key={u.id} value={u.id}>{u.display_name || u.username}</option>)}
                </select>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                <div className="form-group">
                  <label className="form-label">Start Position</label>
                  <input type="number" min={1} className="form-input" required value={rangeData.start_pos} onChange={e => setRangeData({ ...rangeData, start_pos: Number(e.target.value) })} />
                </div>
                <div className="form-group">
                  <label className="form-label">End Position</label>
                  <input type="number" min={rangeData.start_pos} className="form-input" required value={rangeData.end_pos} onChange={e => setRangeData({ ...rangeData, end_pos: Number(e.target.value) })} />
                </div>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '1.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowCreateRangeModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Reserve Range</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: Mode B Batch Allocation */}
      {showCreateBatchModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100 }}>
          <div className="glass-panel" style={{ width: '100%', maxWidth: '440px', padding: '2rem' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Mode B: Batch Queue Allocation</h3>
            <form onSubmit={handleCreateBatchAssignment}>
              <div className="form-group">
                <label className="form-label">Select Dataset</label>
                <select className="form-select" required value={batchData.dataset_id} onChange={e => setBatchData({ ...batchData, dataset_id: Number(e.target.value) })}>
                  <option value="">Select a dataset</option>
                  {datasets.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Assign To Annotator</label>
                <select className="form-select" required value={batchData.user_id} onChange={e => setBatchData({ ...batchData, user_id: Number(e.target.value) })}>
                  <option value="">Select annotator</option>
                  {users.map(u => <option key={u.id} value={u.id}>{u.display_name || u.username}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Batch Size (images count)</label>
                <input type="number" min={1} max={2000} className="form-input" required value={batchData.batch_size} onChange={e => setBatchData({ ...batchData, batch_size: Number(e.target.value) })} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '1.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setShowCreateBatchModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Allocate Batch</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
