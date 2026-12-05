// ============================================
// FedHealth — API Client
// ============================================
// Typed HTTP client for the FedHealth backend API.

// In local dev this is same-origin and Vite proxies it to the API, so the
// browser never calls port 3001 directly (that fails across localhost vs 127.0.0.1).
import type { Federation, FederationCreated } from '@/features/federation/types';
import type { BatchResult } from '@/features/batch/types';
const API_BASE = import.meta.env.VITE_API_URL || '/api/v1';

export interface AssessmentModel {
  modelId: string; modelVersion: string; trainingMethod: string; modelType?: string; isDefault: boolean;
  inputProfile: string; featureColumns: string[];
  explainabilityAvailable?: boolean;
  decisionThreshold?: number | null; evaluationProtocol?: string | null; datasetFingerprint?: string | null;
  metrics: { accuracy: number | null; precision: number | null; recall: number | null; f1_score: number | null; roc_auc: number | null; testSamples: number | null };
}

interface RequestOptions {
  method?: string;
  body?: any;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

class ApiClient {
  explainAssessment(id:string) { return this.request<AssessmentExplanation>(`/predictions/${id}/explanation`,{method:'POST'}); }
  getFederations() { return this.request<Federation[]>('/federations'); }
  getFederation(id: string) { return this.request<Federation>(`/federations/${id}`); }
  createFederation(body: { name: string; hospitalIds: string[]; numRounds: number; protocolId?: string }) {
    return this.request<FederationCreated>('/federations', { method: 'POST', body });
  }
  federationAction(id: string, action: 'cancel' | 'register') {
    return this.request<Federation>(`/federations/${id}/${action}`, { method: 'POST' });
  }
  private async request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
    const { method = 'GET', body, headers = {}, signal } = options;

    const requestHeaders: Record<string, string> = {
      'X-FedHealth-Client': 'web',
      ...headers,
    };

    if (body && !(body instanceof FormData)) {
      requestHeaders['Content-Type'] = 'application/json';
    }

    let response: Response;
    try {
      response = await fetch(`${API_BASE}${endpoint}`, {
        method,
        headers: requestHeaders,
        body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
        credentials: 'include',
        signal: signal ?? AbortSignal.timeout(60000),
      });
    } catch {
      throw new Error('The service is temporarily unavailable. Please try again.');
    }

    if (response.status === 401 && !endpoint.startsWith('/auth/')) {
      window.location.assign('/login');
    }

    if (!response.ok) {
      const error = await response.json().catch(() => ({ message: 'Request failed' }));
      const err = new Error(
        Array.isArray(error.message) ? error.message.join(', ') : error.message
      ) as any;
      err.statusCode = response.status;
      err.response = error;
      throw err;
    }

    return response.json();
  }

  // ---- Auth ----
  async register(data: { email: string; password: string; firstName: string; lastName: string; role?: string }) {
    return this.request<{ user: any; recoveryCode: string }>('/auth/register', {
      method: 'POST',
      body: data,
    });
  }

  async login(data: { email: string; password: string }) {
    return this.request<{ user: any }>('/auth/login', {
      method: 'POST',
      body: data,
    });
  }

  async logout() {
    return this.request('/auth/logout', { method: 'POST' });
  }

  async getProfile() {
    return this.request<any>('/auth/users/me');
  }

  async changePassword(currentPassword: string, newPassword: string) {
    return this.request<{ success: boolean }>('/auth/users/me/password', {
      method: 'PATCH',
      body: { currentPassword, newPassword },
    });
  }

  async recoverAccount(data: { email: string; recoveryCode: string; newPassword: string }) {
    return this.request<{ recoveryCode: string }>('/auth/recover', { method: 'POST', body: data });
  }
  async rotateRecoveryKey(password: string) {
    return this.request<{ recoveryCode: string }>('/auth/users/me/recovery-key', { method: 'POST', body: { password } });
  }
  async clearAssessmentHistory(password: string) {
    return this.request('/auth/users/me/history', { method: 'DELETE', body: { password } });
  }
  async deletePersonalAccount(password: string) {
    return this.request('/auth/users/me', { method: 'DELETE', body: { password } });
  }

  // ---- Predictions ----
  async createPrediction(data: any, profile: string = 'pima-v1') {
    const route=profile==='clinical-demographic-v1'?'/predictions/clinical':profile==='iraqi-clinical-v1'?'/predictions/iraqi':'/predictions';
    return this.request<any>(route, { method: 'POST', body: data });
  }

  async comparePredictions(features: Record<string,string|number>, modelIds: string[], inputProfile: string) {
    return this.request<{ comparisonId: string; createdAt: string; inputFeatures: Record<string,string|number>; agreement: boolean | null;
      results: { model: AssessmentModel; result?: import('./assessment-report').ReportEstimate; error?: string }[] }>('/predictions/compare', { method: 'POST', body: { features, modelIds, inputProfile } });
  }

  /** The default model plus every released model a person may choose (`models`, default first). */
  async getAssessmentModel() {
    return this.request<AssessmentModel & { models: AssessmentModel[] }>('/predictions/model-info');
  }

  async getPredictions(page = 1, limit = 20) {
    return this.request<any>(`/predictions?page=${page}&limit=${limit}`);
  }

  async getPrediction(id: string) {
    return this.request<any>(`/predictions/${id}`);
  }

  // ---- Datasets ----
  async uploadDataset(file: File, name: string, description: string) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('name', name);
    formData.append('description', description);
    return this.request<any>('/datasets', { method: 'POST', body: formData });
  }

  async getDatasets(page = 1, limit = 20) {
    return this.request<any>(`/datasets?page=${page}&limit=${limit}`);
  }

  async getDataset(id: string) {
    return this.request<any>(`/datasets/${id}`);
  }

  async getDatasetValidation(id: string) {
    return this.request<any>(`/datasets/${id}/validation`);
  }

  // ---- Experiments ----
  async createExperiment(data: any) {
    return this.request<any>('/experiments', { method: 'POST', body: data });
  }

  async getExperiments(page = 1, limit = 20, filters?: { status?: string; trainingMethod?: string }) {
    let url = `/experiments?page=${page}&limit=${limit}`;
    if (filters?.status) url += `&status=${filters.status}`;
    if (filters?.trainingMethod) url += `&trainingMethod=${filters.trainingMethod}`;
    return this.request<any>(url);
  }

  async getExperiment(id: string) {
    return this.request<any>(`/experiments/${id}`);
  }

  async getExperimentMetrics(id: string) {
    return this.request<any>(`/experiments/${id}/metrics`);
  }

  async getExperimentRounds(id: string) {
    return this.request<any>(`/experiments/${id}/rounds`);
  }

  async cancelExperiment(id: string) {
    return this.request<any>(`/experiments/${id}/cancel`, { method: 'POST' });
  }

  // ---- Models ----
  async getModels(page = 1, limit = 20) {
    return this.request<any>(`/models?page=${page}&limit=${limit}`);
  }

  async getModel(id: string) {
    return this.request<any>(`/models/${id}`);
  }

  async activateModel(id: string, reason: string) {
    return this.request<any>(`/models/${id}/activate`, { method: 'POST', body: { reason } });
  }

  async releaseModel(id: string, released: boolean, reason: string) {
    return this.request<any>(`/models/${id}/release`, { method: 'POST', body: { released, reason } });
  }

  async syncModels() {
    return this.request<{ synced: number; total?: number; error?: string }>('/models/sync', { method: 'POST' });
  }

  // ---- Admin ----
  async getAuditLogs(page = 1, limit = 50) {
    return this.request<any>(`/audit-logs?page=${page}&limit=${limit}`);
  }

  async getUsers(page = 1, limit = 20) {
    return this.request<any>(`/users?page=${page}&limit=${limit}`);
  }

  async evaluateBatch(file: File, modelId: string) {
    const body = new FormData();
    body.append('file', file);
    body.append('modelId', modelId);
    return this.request<BatchResult>('/predictions/batch', { method: 'POST', body });
  }

  async getHospitals() {
    return this.request<{ id: string; name: string }[]>('/hospitals');
  }
  async createHospital(name: string) {
    return this.request<{ id: string; name: string }>('/hospitals', { method: 'POST', body: { name } });
  }
  async assignHospital(userId: string, hospitalId: string | null) {
    return this.request(`/users/${userId}/hospital`, { method: 'PATCH', body: { hospitalId } });
  }

  async updateUserRole(userId: string, role: string) {
    return this.request<any>(`/users/${userId}/role`, {
      method: 'PATCH',
      body: { role },
    });
  }

  async deactivateUser(userId: string) {
    return this.request<any>(`/users/${userId}/deactivate`, { method: 'PATCH' });
  }

  async reactivateUser(userId: string) {
    return this.request<any>(`/users/${userId}/reactivate`, { method: 'PATCH' });
  }
}

export interface AssessmentExplanation {
  assessment_id:string; model_id:string; model_version:string; model_sha256:string; method:string;
  probability:number; model_probability:number; prediction:number; base_value:number; additivity_error:number;
  background_size:number; background_scope:string; notice:string;
  contributions:{feature:string; value:string|number; shap_value:number; encoded_indices:number[]}[];
  global_importance:{feature:string; mean_absolute_shap:number}[]|null;
}

export const api = new ApiClient();
export default api;
