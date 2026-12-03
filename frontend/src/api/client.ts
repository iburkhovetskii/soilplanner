// Учитываем базовый путь сборки (vite base). При хостинге под /soilplanner/
// запросы идут на /soilplanner/api, локально — на /api.
const APP_BASE = import.meta.env.BASE_URL.replace(/\/+$/, '')
const BASE_URL = `${APP_BASE}/api`

function redirectToLogin(): void {
  localStorage.removeItem('auth-token')
  // ProtectedRoute сохранит текущую ссылку на расчёт для возврата после входа.
  window.location.reload()
}

class ApiClient {
  private getHeaders(): HeadersInit {
    const headers: HeadersInit = { 'Content-Type': 'application/json' }
    const token = localStorage.getItem('auth-token')
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }
    return headers
  }

  async get<T>(path: string): Promise<T> {
    const res = await fetch(`${BASE_URL}${path}`, { headers: this.getHeaders() })
    if (res.status === 401) {
      redirectToLogin()
      throw new Error('Unauthorized')
    }
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  }

  async post<T>(path: string, body?: unknown): Promise<T> {
    const res = await fetch(`${BASE_URL}${path}`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: body ? JSON.stringify(body) : undefined,
    })
    if (res.status === 401) {
      redirectToLogin()
      throw new Error('Unauthorized')
    }
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  }

  async postBlob(path: string, body: unknown): Promise<Blob> {
    const res = await fetch(`${BASE_URL}${path}`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(body),
    })
    if (!res.ok) throw new Error(await res.text())
    return res.blob()
  }

  async login(username: string, password: string): Promise<{ access_token: string }> {
    const res = await fetch(`${BASE_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ username, password }),
    })
    if (!res.ok) {
      const data = await res.json()
      throw new Error(data.detail || 'Login failed')
    }
    return res.json()
  }

}

export const api = new ApiClient()
