/**
 * Type-safe Central API client.
 */

const API_BASE = '/api/v1';

export interface User {
  id: number;
  username: string;
  display_name: string;
  email: string | null;
  role: 'MASTER' | 'ANNOTATOR' | 'REVIEWER';
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface Device {
  id: number;
  user_id: number;
  device_key: string;
  hostname: string | null;
  agent_version: string | null;
  registered_at: string;
  last_heartbeat: string | null;
  is_active: boolean;
}

export interface Dataset {
  id: number;
  name: string;
  description: string | null;
  nas_path: string;
  is_active: boolean;
  created_at: string;
}

export interface ImageItem {
  id: number;
  dataset_id: number;
  catalog_position: number;
  relative_path: string;
  filename: string;
  file_size: number;
  width: number | null;
  height: number | null;
  status: string;
}

export interface Assignment {
  id: number;
  dataset_id: number;
  revision_id: number;
  user_id: number;
  mode: 'EXACT_RANGE' | 'BATCH_SIZE';
  start_pos: number | null;
  end_pos: number | null;
  image_count: number;
  status: string;
  generation: number;
  created_at: string;
  updated_at: string;
}

export interface AssignmentItem {
  id: number;
  assignment_id: number;
  image_id: number;
  catalog_position: number;
  status: string;
  disposition: string;
}

export interface AssignmentDetail extends Assignment {
  items: AssignmentItem[];
}

export interface AuditEvent {
  id: number;
  occurred_at: string;
  actor_user_id: number | null;
  event_type: string;
  target_type: string | null;
  target_id: number | null;
  details: Record<string, any> | null;
}

class ApiClient {
  private token: string | null = null;

  constructor() {
    this.token = localStorage.getItem('nas_access_token');
  }

  setToken(token: string | null) {
    this.token = token;
    if (token) {
      localStorage.setItem('nas_access_token', token);
    } else {
      localStorage.removeItem('nas_access_token');
    }
  }

  getToken(): string | null {
    return this.token;
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };

    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    const response = await fetch(`${API_BASE}${endpoint}`, {
      ...options,
      headers,
    });

    if (response.status === 204) {
      return {} as T;
    }

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      const errorMsg = data.detail
        ? typeof data.detail === 'string'
          ? data.detail
          : JSON.stringify(data.detail)
        : `Request failed with status ${response.status}`;
      throw new Error(errorMsg);
    }

    return data as T;
  }

  // Auth
  async login(username: string, password: string) {
    const res = await this.request<{ access_token: string; refresh_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    this.setToken(res.access_token);
    return res;
  }

  async logout() {
    try {
      await this.request('/auth/logout', { method: 'POST' });
    } finally {
      this.setToken(null);
    }
  }

  async getMe(): Promise<User> {
    return this.request<User>('/auth/me');
  }

  // Users
  async listUsers(page = 1, pageSize = 50, search?: string) {
    let url = `/users?page=${page}&page_size=${pageSize}`;
    if (search) url += `&search=${encodeURIComponent(search)}`;
    return this.request<{ items: User[]; total: number }>(url);
  }

  async createUser(data: { username: string; display_name: string; email?: string; password: string; role: string }) {
    return this.request<User>('/users', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async updateUser(id: number, data: Partial<{ display_name: string; email: string; role: string; is_active: boolean }>) {
    return this.request<User>(`/users/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  }

  async resetPassword(userId: number, newPassword: string) {
    return this.request(`/users/${userId}/reset-password`, {
      method: 'POST',
      body: JSON.stringify({ new_password: newPassword }),
    });
  }

  // Devices
  async listDevices(): Promise<Device[]> {
    return this.request<Device[]>('/devices');
  }

  // Datasets
  async listDatasets() {
    return this.request<{ items: Dataset[]; total: number }>('/datasets');
  }

  async createDataset(data: { name: string; description?: string; nas_path: string }) {
    return this.request<Dataset>('/datasets', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async scanDataset(datasetId: number, files: Array<{ relative_path: string; filename: string; file_size: number }>) {
    return this.request(`/datasets/${datasetId}/scan`, {
      method: 'POST',
      body: JSON.stringify(files),
    });
  }

  async listImages(datasetId: number, page = 1, pageSize = 50) {
    return this.request<{ items: ImageItem[]; total: number }>(`/datasets/${datasetId}/images?page=${page}&page_size=${pageSize}`);
  }

  // Assignments
  async listAssignments(datasetId?: number, userId?: number, status?: string) {
    let url = '/assignments?';
    if (datasetId) url += `dataset_id=${datasetId}&`;
    if (userId) url += `user_id=${userId}&`;
    if (status) url += `status=${status}&`;
    return this.request<Assignment[]>(url);
  }

  async getAssignment(id: number) {
    return this.request<AssignmentDetail>(`/assignments/${id}`);
  }

  async createExactRange(data: { dataset_id: number; user_id: number; start_pos: number; end_pos: number }) {
    return this.request<Assignment>('/assignments/range', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async createBatch(data: { dataset_id: number; user_id: number; batch_size: number }) {
    return this.request<Assignment>('/assignments/batch', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async cancelAssignment(id: number) {
    return this.request<Assignment>(`/assignments/${id}/cancel`, { method: 'POST' });
  }

  async reassignAssignment(id: number, newUserId: number) {
    return this.request<Assignment>(`/assignments/${id}/reassign?new_user_id=${newUserId}`, { method: 'POST' });
  }

  async updateItemDisposition(assignmentId: number, itemId: number, disposition: string, generation: number) {
    return this.request<AssignmentItem>(`/assignments/${assignmentId}/items/${itemId}/disposition?generation=${generation}`, {
      method: 'PATCH',
      body: JSON.stringify({ disposition }),
    });
  }

  // Audit Events
  async listAuditEvents(page = 1, pageSize = 50, eventType?: string) {
    let url = `/audit-events?page=${page}&page_size=${pageSize}`;
    if (eventType) url += `&event_type=${eventType}`;
    return this.request<{ items: AuditEvent[]; total: number }>(url);
  }

  // System
  async getHealth() {
    return this.request<{ status: string }>('/health');
  }

  async getReadiness() {
    return this.request<{ status: string; database: string }>('/ready');
  }
}

export const api = new ApiClient();
