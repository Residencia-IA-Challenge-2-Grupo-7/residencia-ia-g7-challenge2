import type {
  AtualizacaoLogPosRole,
  AuthResponse,
  AuthUser,
  ConfirmarFeedbackPosRoleResposta,
  DarBaixaRateioResposta,
  DespesaPosRole,
  ItemPreferenciaPosRole,
  ItemRestricaoPosRole,
  LinkedSala,
  ListaDespesasResposta,
  PainelSala,
  PixDespesaResposta,
  RoomCredentials,
  SavedRoomMeta,
  TipoChavePix,
  VisaoParticipante,
  VozStatus,
} from '../types/role';

export const CODIGO_DEMO = 'DEMO';
const STORAGE_SALAS_KEY = 'orquestrador:salas';
const STORAGE_ACTIVE_CODE_KEY = 'orquestrador:codigo_ativo';
const STORAGE_SAVED_ROOMS_KEY = 'orquestrador:meus_roles';
const STORAGE_AUTH_TOKEN_KEY = 'orquestrador:auth_token';
const STORAGE_AUTH_USER_KEY = 'orquestrador:auth_user_id';

let activeCredentialScope = (() => {
  try {
    const uid = localStorage.getItem(STORAGE_AUTH_USER_KEY);
    return uid ? `u:${uid}` : 'guest';
  } catch {
    return 'guest';
  }
})();

export function setCredentialScope(userId: string | null): void {
  activeCredentialScope = userId ? `u:${userId}` : 'guest';
  try {
    if (userId) localStorage.setItem(STORAGE_AUTH_USER_KEY, userId);
    else localStorage.removeItem(STORAGE_AUTH_USER_KEY);
  } catch {
    // private mode fallback
  }
}

function getScopedSalasKey(): string {
  return `${STORAGE_SALAS_KEY}:${activeCredentialScope}`;
}

export class ApiError extends Error {
  status: number;
  detail: Record<string, unknown> | unknown[] | string | null;

  constructor(
    message: string,
    status: number,
    detail: Record<string, unknown> | unknown[] | string | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

export function isDemoCode(codigo: string | null | undefined): boolean {
  return !codigo || codigo.trim().toUpperCase() === CODIGO_DEMO;
}

export function normalizeRoomCode(raw: string): string {
  const cleaned = (raw || '').trim().toUpperCase().replace(/\s+/g, '');
  if (!cleaned || cleaned === 'NULL' || cleaned === 'UNDEFINED') return '';
  if (cleaned === CODIGO_DEMO) return CODIGO_DEMO;
  if (/^[A-Z0-9]{4}$/.test(cleaned)) return `ROLE-${cleaned}`;
  return cleaned;
}

export function getRoomCodeFromUrl(): string {
  try {
    const params = new URLSearchParams(window.location.search);
    const paramCode = params.get('codigo') || params.get('sala');
    if (paramCode) {
      const normalized = normalizeRoomCode(paramCode);
      if (normalized) return normalized;
    }
    const parts = window.location.pathname.split('/').filter(Boolean);
    if (parts[0] === 'sala' && parts[1]) {
      const normalized = normalizeRoomCode(decodeURIComponent(parts[1]));
      if (normalized) return normalized;
    }
  } catch {
    // ignore malformed URL
  }
  return '';
}

export function getActiveRoomCode(): string {
  const fromUrl = getRoomCodeFromUrl();
  if (fromUrl) {
    setActiveRoomCode(fromUrl);
    return fromUrl;
  }
  try {
    const saved = normalizeRoomCode(sessionStorage.getItem(STORAGE_ACTIVE_CODE_KEY) || '');
    if (saved) return saved;
  } catch {
    // private mode fallback
  }
  return CODIGO_DEMO;
}

export function setActiveRoomCode(codigo: string): string {
  const normalized = normalizeRoomCode(codigo) || CODIGO_DEMO;
  try {
    sessionStorage.setItem(STORAGE_ACTIVE_CODE_KEY, normalized);
  } catch {
    // private mode fallback
  }
  return normalized;
}

export function clearActiveRoomCode(): void {
  try {
    sessionStorage.removeItem(STORAGE_ACTIVE_CODE_KEY);
  } catch {
    // private mode fallback
  }
}

function readAllCredentials(): Record<string, RoomCredentials> {
  try {
    const raw = localStorage.getItem(getScopedSalasKey());
    return raw ? (JSON.parse(raw) as Record<string, RoomCredentials>) : {};
  } catch {
    return {};
  }
}

export function getRoomCredentials(codigo: string): RoomCredentials {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO) return {};
  return readAllCredentials()[norm] || {};
}

export function saveRoomCredentials(codigo: string, next: RoomCredentials): RoomCredentials {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO) return {};
  const all = readAllCredentials();
  const prev = all[norm] || {};
  const merged: RoomCredentials = { ...prev, ...next };

  if (merged.participante_id && merged.token) {
    const existing = prev.saved_participants ?? [];
    const displayName = merged.nome_sugerido || prev.nome_sugerido || 'Participante';
    const filtered = existing.filter((p) => p.participante_id !== merged.participante_id);
    merged.saved_participants = [
      ...filtered,
      { participante_id: merged.participante_id, token: merged.token, nome: displayName },
    ];
  }

  all[norm] = merged;
  try {
    localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
  } catch {
    // private mode fallback
  }
  return merged;
}

export function switchActiveParticipant(codigo: string, participanteId: string): RoomCredentials {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO) return {};
  const all = readAllCredentials();
  const prev = all[norm] || {};
  const target = (prev.saved_participants ?? []).find((p) => p.participante_id === participanteId);
  if (!target) return prev;
  const updated: RoomCredentials = {
    ...prev,
    participante_id: target.participante_id,
    token: target.token,
    nome_sugerido: target.nome,
  };
  all[norm] = updated;
  try {
    localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
  } catch {
    // private mode fallback
  }
  return updated;
}

export function startNewParticipantMode(codigo: string): RoomCredentials {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO) return {};
  const all = readAllCredentials();
  const prev = all[norm] || {};
  const updated: RoomCredentials = { ...prev };
  // Se já havia um participante ativo não listado ainda em saved_participants, preserva antes de trocar
  if (prev.participante_id && prev.token) {
    const existing = prev.saved_participants ?? [];
    if (!existing.some((p) => p.participante_id === prev.participante_id)) {
      updated.saved_participants = [
        ...existing,
        {
          participante_id: prev.participante_id,
          token: prev.token,
          nome: prev.nome_sugerido || 'Participante 1',
        },
      ];
    }
  }
  delete updated.participante_id;
  delete updated.token;
  delete updated.nome_sugerido;
  all[norm] = updated;
  try {
    localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
  } catch {
    // private mode fallback
  }
  return updated;
}

export function clearParticipantCredentials(codigo: string): void {
  const norm = normalizeRoomCode(codigo);
  if (!norm) return;
  const all = readAllCredentials();
  if (all[norm]) {
    const removedId = all[norm].participante_id;
    delete all[norm].participante_id;
    delete all[norm].token;
    if (removedId && all[norm].saved_participants) {
      all[norm].saved_participants = all[norm].saved_participants.filter(
        (p) => p.participante_id !== removedId,
      );
    }
    try {
      localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
    } catch {
      // private mode fallback
    }
  }
}

/**
 * Esquece um participante desta sala neste aparelho (issue #216): tira a entrada salva
 * dele e, se ele era o ativo, limpa participante_id/token. O token de organizador (quando
 * a mesma pessoa criou a sala aqui) é uma credencial distinta e fica — sair como
 * participante não apaga o papel de organizador; apagar a sala usa `clearRoomCredentials`.
 */
export function forgetSavedParticipant(codigo: string, participanteId: string): void {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO || !participanteId) return;
  const all = readAllCredentials();
  if (!all[norm]) return;
  if (all[norm].saved_participants) {
    all[norm].saved_participants = all[norm].saved_participants.filter(
      (p) => p.participante_id !== participanteId,
    );
  }
  if (all[norm].participante_id === participanteId) {
    delete all[norm].participante_id;
    delete all[norm].token;
  }
  try {
    localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
  } catch {
    // private mode fallback
  }
}

export function removeSavedRoom(codigo: string): SavedRoomMeta[] {
  const norm = normalizeRoomCode(codigo);
  if (!norm) return getSavedRooms();
  const next = getSavedRooms().filter((item) => item.codigo !== norm);
  try {
    localStorage.setItem(STORAGE_SAVED_ROOMS_KEY, JSON.stringify(next));
  } catch {
    // private mode fallback
  }
  return next;
}

/**
 * Limpa tudo que este aparelho guarda da sala (issue #216, ao apagar a sala): credenciais
 * do escopo atual, atalho na Home e código ativo se for esta sala.
 */
export function clearRoomCredentials(codigo: string): void {
  const norm = normalizeRoomCode(codigo);
  if (!norm || norm === CODIGO_DEMO) return;
  const all = readAllCredentials();
  if (all[norm]) {
    delete all[norm];
    try {
      localStorage.setItem(getScopedSalasKey(), JSON.stringify(all));
    } catch {
      // private mode fallback
    }
  }
  removeSavedRoom(norm);
  if (normalizeRoomCode(getActiveRoomCode()) === norm) {
    clearActiveRoomCode();
  }
}

export function getSavedRooms(): SavedRoomMeta[] {
  try {
    const raw = localStorage.getItem(STORAGE_SAVED_ROOMS_KEY);
    const list = raw ? (JSON.parse(raw) as SavedRoomMeta[]) : [];
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function upsertSavedRoom(panel: Pick<PainelSala, 'codigo' | 'nome_role' | 'status' | 'preencheram'>): SavedRoomMeta[] {
  const current = getSavedRooms().filter((item) => item.codigo !== panel.codigo);
  const next: SavedRoomMeta[] = [
    {
      codigo: panel.codigo,
      nomeRole: panel.nome_role,
      status: panel.status,
      preencheram: panel.preencheram,
      updatedAt: new Date().toISOString(),
    },
    ...current,
  ].slice(0, 8);
  try {
    localStorage.setItem(STORAGE_SAVED_ROOMS_KEY, JSON.stringify(next));
  } catch {
    // private mode fallback
  }
  return next;
}

export function formatBrl(value: string | number | null | undefined): string {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

export function formatPriceRange(faixa?: { min: string; max: string } | null): string {
  if (!faixa) return '—';
  return faixa.min === faixa.max
    ? formatBrl(faixa.min)
    : `${formatBrl(faixa.min)} a ${formatBrl(faixa.max)}`;
}

export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url, window.location.origin);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : null;
  } catch {
    return null;
  }
}

export function buildInviteUrl(codigo: string): string {
  return `${window.location.origin}/?codigo=${encodeURIComponent(codigo)}`;
}

export function buildWhatsappUrl(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

async function apiFetch<T>(
  method: 'GET' | 'POST' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown,
  token?: string,
  extraHeaders?: Record<string, string>,
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', ...extraHeaders };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers['X-Token'] = token;

  let resp: Response;
  try {
    resp = await fetch(path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError('Sem conexão com o servidor. Confira sua internet e tente de novo.', 0);
  }

  let data: Record<string, unknown> | null = null;
  try {
    data = (await resp.json()) as Record<string, unknown>;
  } catch {
    // response has no JSON body
  }

  if (!resp.ok) {
    const detail = (data?.detail ?? null) as ApiError['detail'];
    let msg = `Algo deu errado (erro ${resp.status}). Tente de novo.`;
    if (resp.status === 504) {
      msg = 'O servidor demorou mais que o esperado para responder. Tente novamente em instantes.';
    } else if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.mensagem === 'string') {
      msg = detail.mensagem;
    } else if (Array.isArray(detail)) {
      msg = 'Confira os campos: algum ficou vazio, inválido ou longo demais.';
    } else if (typeof detail === 'string') {
      msg = detail;
    }
    throw new ApiError(msg, resp.status, detail);
  }

  return data as T;
}

export interface CriarSalaPayload {
  nome_role: string;
  organizador: string;
  maior_de_idade: boolean;
  participantes_esperados?: number | null;
}

export interface CriarSalaResposta {
  codigo: string;
  link_convite: string;
  token_organizador: string;
  sala: PainelSala;
}

export function criarSala(payload: CriarSalaPayload): Promise<CriarSalaResposta> {
  return apiFetch<CriarSalaResposta>('POST', '/api/salas', payload);
}

export function obterPainel(codigo: string): Promise<PainelSala> {
  return apiFetch<PainelSala>('GET', `/api/salas/${encodeURIComponent(codigo)}`);
}

export interface CamposPerfilPayload {
  origem: string;
  horarios: string;
  teto: string;
  preferencias: string;
}

export interface EntrarSalaPayload extends CamposPerfilPayload {
  nome: string;
  maior_de_idade: boolean;
}

export interface EntrarSalaResposta {
  participante_id: string;
  token: string;
  confirmado: boolean;
  perfil: NonNullable<VisaoParticipante['perfil']>;
}

export function entrarSala(codigo: string, payload: EntrarSalaPayload): Promise<EntrarSalaResposta> {
  const authToken = getAuthToken();
  return apiFetch<EntrarSalaResposta>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/participantes`,
    payload,
    undefined,
    authToken ? { 'X-Auth-Token': authToken } : undefined,
  );
}

export function corrigirDados(
  codigo: string,
  pid: string,
  token: string,
  payload: CamposPerfilPayload,
): Promise<Omit<EntrarSalaResposta, 'token'>> {
  return apiFetch<Omit<EntrarSalaResposta, 'token'>>(
    'PUT',
    `/api/salas/${encodeURIComponent(codigo)}/participantes/${encodeURIComponent(pid)}`,
    payload,
    token,
  );
}

export function confirmarDados(
  codigo: string,
  pid: string,
  token: string,
): Promise<{ participante_id: string; confirmado: boolean; sala: PainelSala }> {
  return apiFetch<{ participante_id: string; confirmado: boolean; sala: PainelSala }>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/participantes/${encodeURIComponent(pid)}/confirmar`,
    undefined,
    token,
  );
}

export function obterMinhaVisao(
  codigo: string,
  pid: string,
  token: string,
): Promise<VisaoParticipante> {
  return apiFetch<VisaoParticipante>(
    'GET',
    `/api/salas/${encodeURIComponent(codigo)}/participantes/${encodeURIComponent(pid)}`,
    undefined,
    token,
  );
}

export interface RemoverParticipanteResposta {
  participante_id: string;
  removido: boolean;
  saiu: boolean;
  sala: PainelSala;
}

/**
 * Sair da sala (token do próprio participante) ou remoção pelo organizador (`X-Token`).
 * Com a conta logada, manda também o `X-Auth-Token` para desligar o vínculo da conta
 * quando é a própria partida. Em votação, o servidor volta para coleta (ADR 0028).
 */
export function removerParticipante(
  codigo: string,
  pid: string,
  token: string,
): Promise<RemoverParticipanteResposta> {
  const authToken = getAuthToken();
  return apiFetch<RemoverParticipanteResposta>(
    'DELETE',
    `/api/salas/${encodeURIComponent(codigo)}/participantes/${encodeURIComponent(pid)}`,
    undefined,
    token,
    authToken ? { 'X-Auth-Token': authToken } : undefined,
  );
}

export interface ApagarSalaResposta {
  codigo: string;
  apagada: boolean;
}

/** Apaga a sala inteira — só com o token de organizador no `X-Token` (issue #216). */
export function apagarSala(codigo: string, tokenOrganizador: string): Promise<ApagarSalaResposta> {
  return apiFetch<ApagarSalaResposta>('DELETE', `/api/salas/${encodeURIComponent(codigo)}`, undefined, tokenOrganizador);
}

export function definirParticipantesEsperados(
  codigo: string,
  quantidade: number,
  tokenOrganizador: string,
): Promise<PainelSala> {
  return apiFetch<PainelSala>(
    'PUT',
    `/api/salas/${encodeURIComponent(codigo)}/participantes-esperados`,
    { quantidade },
    tokenOrganizador,
  );
}

export function gerarSugestoes(codigo: string, tokenOrganizador: string): Promise<PainelSala> {
  return apiFetch<PainelSala>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/gerar-sugestoes`,
    undefined,
    tokenOrganizador,
  );
}

export function votarSala(
  codigo: string,
  pid: string,
  token: string,
  opcoes: string[],
): Promise<PainelSala> {
  return apiFetch<PainelSala>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/votar`,
    { participante_id: pid, opcoes },
    token,
  );
}

export function fecharVotacao(codigo: string, tokenOrganizador: string): Promise<PainelSala> {
  return apiFetch<PainelSala>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/fechar-votacao`,
    undefined,
    tokenOrganizador,
  );
}

export function obterStatusVoz(): Promise<VozStatus> {
  return apiFetch<VozStatus>('GET', '/api/voz');
}

export async function transcreverVozHorarios(
  codigo: string,
  audioBlob: Blob,
): Promise<{ texto: string; aviso: string | null }> {
  let resp: Response;
  try {
    resp = await fetch(`/api/salas/${encodeURIComponent(codigo)}/voz/horarios`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'X-Consentimento-Voz': '1',
      },
      body: audioBlob,
    });
  } catch {
    throw new ApiError('Sem conexão ao enviar gravação de voz.', 0);
  }
  let data: Record<string, unknown> | null = null;
  try {
    data = (await resp.json()) as Record<string, unknown>;
  } catch {
    // ignore
  }
  if (!resp.ok) {
    const detail = (data?.detail ?? null) as Record<string, unknown> | null;
    const msg =
      detail && typeof detail.mensagem === 'string'
        ? detail.mensagem
        : 'Não foi possível transcrever sua fala agora. Tente digitar ou marcar no calendário.';
    throw new ApiError(msg, resp.status, detail);
  }
  return data as { texto: string; aviso: string | null };
}

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(STORAGE_AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string): void {
  try {
    localStorage.setItem(STORAGE_AUTH_TOKEN_KEY, token);
  } catch {
    // private mode fallback
  }
}

export function clearAuthToken(): void {
  try {
    localStorage.removeItem(STORAGE_AUTH_TOKEN_KEY);
  } catch {
    // private mode fallback
  }
}

export interface CadastroPayload {
  nome: string;
  email: string;
  senha: string;
  maior_de_idade: boolean;
  bairro_padrao?: string;
  transporte_padrao?: string;
}

export function cadastrarUsuario(payload: CadastroPayload): Promise<AuthResponse> {
  return apiFetch<AuthResponse>('POST', '/api/auth/cadastro', payload);
}

export function loginUsuario(email: string, senha: string): Promise<AuthResponse> {
  return apiFetch<AuthResponse>('POST', '/api/auth/login', { email, senha });
}

export function obterStatusDemo(): Promise<{ modo_demo: boolean }> {
  return apiFetch<{ modo_demo: boolean }>('GET', '/api/auth/demo-status');
}

export function entrarContaDemo(): Promise<AuthResponse> {
  return apiFetch<AuthResponse>('POST', '/api/auth/demo');
}

export function obterMeuPerfil(authToken: string): Promise<{ usuario: AuthUser; salas_vinculadas: LinkedSala[] }> {
  return apiFetch<{ usuario: AuthUser; salas_vinculadas: LinkedSala[] }>(
    'GET',
    '/api/auth/me',
    undefined,
    undefined,
    { 'X-Auth-Token': authToken },
  );
}

export function atualizarMeuPerfil(
  authToken: string,
  payload: Partial<Pick<AuthUser, 'nome' | 'bairro_padrao' | 'transporte_padrao'>>,
): Promise<{ usuario: AuthUser }> {
  return apiFetch<{ usuario: AuthUser }>(
    'PUT',
    '/api/auth/me',
    payload,
    undefined,
    { 'X-Auth-Token': authToken },
  );
}

export function logoutUsuario(authToken: string): Promise<{ ok: boolean }> {
  return apiFetch<{ ok: boolean }>(
    'POST',
    '/api/auth/logout',
    undefined,
    undefined,
    { 'X-Auth-Token': authToken },
  );
}

export function listarMinhasSalas(
  authToken: string,
  limite = 50,
): Promise<{ salas_vinculadas: LinkedSala[] }> {
  return apiFetch<{ salas_vinculadas: LinkedSala[] }>(
    'GET',
    `/api/auth/salas?limite=${encodeURIComponent(String(limite))}`,
    undefined,
    undefined,
    { 'X-Auth-Token': authToken },
  );
}

/**
 * Vincula a sala à conta logada. Como 'organizador', o backend exige o token de organizador
 * devolvido por `criarSala` (vai no cabeçalho X-Token); sem ele responde 403.
 */
export function vincularSalaConta(
  authToken: string,
  codigo: string,
  papel: 'organizador' | 'participante',
  tokenOrganizador?: string,
): Promise<{ salas_vinculadas: LinkedSala[] }> {
  return apiFetch<{ salas_vinculadas: LinkedSala[] }>(
    'POST',
    '/api/auth/salas',
    { codigo, papel },
    papel === 'organizador' ? tokenOrganizador : undefined,
    { 'X-Auth-Token': authToken },
  );
}

export interface ItemDespesaPayload {
  descricao: string;
  valor: string | number;
  consumidores?: string[];
  excluidos?: string[];
}

export interface LancarDespesaPayload {
  valor_total_rs: string | number;
  chave_pix: string;
  tipo_chave_pix?: TipoChavePix | null;
  pagador_participante_id?: string | null;
  participantes_presentes?: string[] | null;
  itens?: ItemDespesaPayload[];
  descricao?: string;
  cidade_pix?: string;
}

export function lancarDespesa(
  codigo: string,
  token: string,
  payload: LancarDespesaPayload,
): Promise<DespesaPosRole> {
  return apiFetch<DespesaPosRole>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/despesas`,
    payload,
    token,
  );
}

export function listarDespesas(codigo: string, token: string): Promise<ListaDespesasResposta> {
  return apiFetch<ListaDespesasResposta>(
    'GET',
    `/api/salas/${encodeURIComponent(codigo)}/despesas`,
    undefined,
    token,
  );
}

export function obterDespesa(
  codigo: string,
  despesaId: string,
  token: string,
): Promise<DespesaPosRole> {
  return apiFetch<DespesaPosRole>(
    'GET',
    `/api/salas/${encodeURIComponent(codigo)}/despesas/${encodeURIComponent(despesaId)}`,
    undefined,
    token,
  );
}

export function obterPixDespesa(
  codigo: string,
  despesaId: string,
  token: string,
): Promise<PixDespesaResposta> {
  return apiFetch<PixDespesaResposta>(
    'GET',
    `/api/salas/${encodeURIComponent(codigo)}/despesas/${encodeURIComponent(despesaId)}/pix`,
    undefined,
    token,
  );
}

export function darBaixaRateio(
  codigo: string,
  despesaId: string,
  devedorId: string,
  token: string,
): Promise<DarBaixaRateioResposta> {
  return apiFetch<DarBaixaRateioResposta>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/despesas/${encodeURIComponent(despesaId)}/rateios/${encodeURIComponent(devedorId)}/pagar`,
    undefined,
    token,
  );
}

export function proporFeedbackPosRole(
  codigo: string,
  comentario: string,
  token?: string | null,
): Promise<AtualizacaoLogPosRole> {
  const authToken = getAuthToken();
  return apiFetch<AtualizacaoLogPosRole>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/pos-role/feedback`,
    { comentario },
    token ?? undefined,
    authToken ? { 'X-Auth-Token': authToken } : undefined,
  );
}

export interface ConfirmarFeedbackPosRolePayload {
  preferencias: ItemPreferenciaPosRole[];
  restricoes: ItemRestricaoPosRole[];
  frase_de_confirmacao?: string;
}

export function confirmarFeedbackPosRole(
  codigo: string,
  payload: ConfirmarFeedbackPosRolePayload,
  token?: string | null,
): Promise<ConfirmarFeedbackPosRoleResposta> {
  const authToken = getAuthToken();
  return apiFetch<ConfirmarFeedbackPosRoleResposta>(
    'POST',
    `/api/salas/${encodeURIComponent(codigo)}/pos-role/feedback/confirmar`,
    payload,
    token ?? undefined,
    authToken ? { 'X-Auth-Token': authToken } : undefined,
  );
}
