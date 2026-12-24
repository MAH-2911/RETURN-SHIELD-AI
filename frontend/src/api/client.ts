const API_BASE =
  import.meta.env.VITE_API_BASE_URL || '/api/v1'

export function getApiBase(): string {
  return API_BASE
}

export function getStoredToken(): string | null {
  return localStorage.getItem('rs_access_token') || sessionStorage.getItem('rs_access_token')
}

export function setStoredToken(token: string | null, rememberMe = true): void {
  if (token) {
    if (rememberMe) {
      sessionStorage.removeItem('rs_access_token')
      localStorage.setItem('rs_access_token', token)
    } else {
      localStorage.removeItem('rs_access_token')
      sessionStorage.setItem('rs_access_token', token)
    }
  } else {
    localStorage.removeItem('rs_access_token')
    sessionStorage.removeItem('rs_access_token')
  }
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(options.headers || {})

  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`
    try {
      const data = await resp.json()
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      // ignore json parse errors
    }
    if (
      path !== '/auth/login' &&
      typeof window !== 'undefined' &&
      (resp.status === 401 ||
        (resp.status === 403 && detail.toLowerCase().includes('access has been revoked')))
    ) {
      window.dispatchEvent(new CustomEvent('rs:auth-revoked', { detail }))
    }
    throw new ApiError(detail, resp.status)
  }

  if (resp.status === 204) {
    return undefined as T
  }
  return resp.json() as Promise<T>
}

export async function apiDownloadBlob(path: string): Promise<Blob> {
  const token = getStoredToken()
  const headers = new Headers()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  const resp = await fetch(`${API_BASE}${path}`, { headers })
  if (!resp.ok) {
    throw new ApiError(`Download failed (${resp.status})`, resp.status)
  }
  return resp.blob()
}
