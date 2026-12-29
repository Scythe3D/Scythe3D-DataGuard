export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  database: 'sqlite';
}

export interface AuthUser {
  id: string;
  username: string;
  is_guest: boolean;
}
