export type AppRoute = '/' | '/como-funciona' | '/meus-dados' | '/votacao' | '/resultado' | '/teste';

export type RoomModalTab = 'create' | 'join';

export type TimePeriod = 'morning' | 'afternoon' | 'night';

export type TransportMode = 'Uber / 99' | 'Ônibus / Metrô' | 'Carro próprio';

export const TRANSPORT_MODES: TransportMode[] = [
  'Uber / 99',
  'Ônibus / Metrô',
  'Carro próprio',
];

export type ModalKind = 'profile' | 'invite' | 'tiktok' | null;

export interface GroupSummary {
  id: string;
  name: string;
  subtitle: string;
  badgeText: string;
  badgeTone: 'default' | 'ok' | 'warn' | 'melon';
  targetRoute: AppRoute;
}

export interface FriendMember {
  id: string;
  initials: string;
  avatarClass: 'av-1' | 'av-2' | 'av-3' | 'av-4';
  name: string;
  statusLine: string;
  tagText: string;
  tagTone: 'ok' | 'warn' | 'default';
}

export interface VotingPlaceOption {
  id: string;
  featured?: boolean;
  badgeTop?: string;
  timeLabel: string;
  priceLabel: string;
  icon: string;
  title: string;
  address: string;
  description: string;
  rationale: string;
  baseVotes: number;
  statusHint: string;
  tiktokHandle: string;
  tiktokDesc: string;
  pinId: string;
}

export interface VotingRound {
  id: number;
  tag: string;
  options: VotingPlaceOption[];
}

export interface DfMapPin {
  id: string;
  label: string;
  infoText: string;
  top: string;
  left: string;
}

export interface HistoryEntry {
  id: string;
  title: string;
  meta: string;
  route?: AppRoute;
}

export interface SecretFormState {
  budget: string;
  transport: TransportMode;
  origin: string;
  vibe: string;
  selectedSlots: string[];
}

export interface TikTokPreviewData {
  title: string;
  subtitle: string;
  handle: string;
  description: string;
  url?: string | null;
  /** Texto do link externo; sem ele, o modal assume o rótulo de vídeo TikTok. */
  linkRotulo?: string;
}

export type RoomStatus = 'coletando' | 'votacao' | 'orquestrado';

export interface ParticipanteResumo {
  id: string;
  nome: string;
  preencheu: boolean;
  /** Só o fato de já ter votado (#217) — nunca em quê. Ausente em painéis antigos/cache. */
  votou?: boolean;
}

export interface SugestaoPublica {
  id: string;
  posicao: number;
  lugar_id: string;
  nome: string;
  tipo: string;
  ra: string | null;
  regiao_administrativa: string;
  endereco: string;
  inicio: string;
  fim: string;
  horario: string;
  horario_situacao: string;
  quantos_podem: string;
  consumo_estimado_rs: string;
  faixa_gasto_rs: { min: string; max: string };
  tempo_medio_chegada_min: number | null;
  tempo_maximo_chegada_min: number | null;
  nota_justica: number;
  explicacao: string;
  tiktok_url: string | null;
  /** URL pública verificável da fonte (qualquer origem); ausente em cartões legados. */
  fonte_url?: string | null;
  fonte: string;
  fonte_tipo?: string;
  texto_por?: string;
  vibes: string[];
}

export interface ResultadoSala {
  sugestao_id: string;
  votos: number;
  desempate_por_justica: boolean;
  mensagem: string;
  resumo_whatsapp: string;
  link_agenda?: string | null;
}

export interface PainelSala {
  codigo: string;
  nome_role: string;
  organizador: string;
  status: RoomStatus;
  link_convite: string;
  limite_participantes: number;
  participantes: ParticipanteResumo[];
  preencheram: string;
  participantes_esperados?: number | null;
  confirmados_total?: number;
  votaram_total?: number;
  gerar_automaticamente?: boolean;
  gerando_sugestoes?: boolean;
  motivo_sem_sugestoes?: string | null;
  pode_gerar_sugestoes: boolean;
  janela_escolhida: { horario: string; quantos_podem: string } | null;
  sugestoes: SugestaoPublica[];
  placar: Record<string, number>;
  votaram: string;
  resultado: ResultadoSala | null;
  avisos: string[];
  motor?: 'multiagente_langgraph' | 'regras' | string | null;
  trace_url?: string | null;
}

export interface PerfilDono {
  ra: string | null;
  regiao: string | null;
  janelas: { inicio: string; fim: string; disponivel: boolean; texto: string }[];
  teto: string | null;
  tipos: string[];
  vibes: string[];
  restricoes: string[];
  transporte: string[];
  pet: boolean;
  pendencias: Record<string, string>;
  resumo: string;
  completo: boolean;
}

export interface MeuCustoTempo {
  modo?: string;
  minutos?: number;
  gasto_total_rs?: string | number;
}

export interface VisaoParticipante {
  participante_id: string;
  nome: string;
  confirmado: boolean;
  perfil: PerfilDono | null;
  meus_votos: string[];
  meu_custo_e_tempo: Record<string, MeuCustoTempo | null>;
}

export interface SavedParticipantSession {
  participante_id: string;
  token: string;
  nome: string;
}

export interface RoomCredentials {
  token_organizador?: string;
  participante_id?: string;
  token?: string;
  nome_sugerido?: string;
  saved_participants?: SavedParticipantSession[];
}

export interface SavedRoomMeta {
  codigo: string;
  nomeRole: string;
  status: RoomStatus;
  preencheram?: string;
  updatedAt: string;
}

export interface VozStatus {
  disponivel: boolean;
  max_s: number;
  max_caracteres: number;
}

export interface AuthUser {
  id: string;
  nome: string;
  email: string;
  bairro_padrao: string;
  transporte_padrao: string;
}

export interface LinkedSala {
  codigo: string;
  nome_role: string;
  status: RoomStatus;
  preencheram: string;
  papel: 'organizador' | 'participante';
}

export interface AuthResponse {
  token: string;
  usuario: AuthUser;
  salas_vinculadas: LinkedSala[];
  demo_credenciais?: Record<string, RoomCredentials>;
}

export type TipoChavePix = 'cpf' | 'cnpj' | 'email' | 'telefone' | 'aleatoria' | 'evp';

export interface PixCampos {
  recebedor: string;
  cidade: string;
  valor_rs: string;
  tipo_chave_pix: TipoChavePix | string;
}

export interface ItemDespesaVisao {
  descricao: string;
  valor_rs: string;
  excluidos: string[];
}

export interface RateioDespesaVisao {
  devedor_participante_id: string;
  devedor_nome: string;
  valor_rs: string;
  pago: boolean;
  pago_em: string | null;
}

export interface MeuRateioVisao extends RateioDespesaVisao {
  codigo_pix: string;
  pix_campos: PixCampos;
  aviso_conferencia: string;
}

export interface DespesaPosRole {
  id: string;
  descricao: string;
  pagador_participante_id: string;
  pagador_nome: string;
  valor_total_rs?: string;
  centavos_do_pagador_rs?: string;
  tipo_chave_pix?: TipoChavePix | string;
  chave_pix_mascarada?: string;
  participantes_presentes?: string[];
  itens?: ItemDespesaVisao[];
  quitado: boolean;
  criado_em: string;
  papel_na_despesa: 'pagador' | 'organizador' | 'devedor' | 'isento';
  total_pago_rs?: string;
  total_pendente_rs?: string;
  rateios?: RateioDespesaVisao[];
  meu_rateio: MeuRateioVisao | null;
}

export interface ListaDespesasResposta {
  codigo: string;
  papel: 'organizador' | 'participante';
  participante_id: string | null;
  total_despesas: number;
  total_a_pagar_rs: string;
  total_a_receber_rs: string;
  total_pendente_sala_rs?: string;
  despesas: DespesaPosRole[];
}

export interface PixDespesaResposta {
  despesa_id: string;
  descricao: string;
  pagador_participante_id: string;
  pagador_nome: string;
  devedor_participante_id: string;
  devedor_nome: string;
  valor_rs: string;
  pago: boolean;
  pago_em: string | null;
  codigo_pix: string;
  pix_campos: PixCampos;
  aviso_conferencia: string;
}

export interface DarBaixaRateioResposta {
  despesa_id: string;
  devedor_participante_id: string;
  devedor_nome: string;
  valor_rs: string;
  pago: boolean;
  pago_em: string | null;
  ja_estava_pago: boolean;
  despesa_quitada: boolean;
  despesa: DespesaPosRole;
}

export type AspectoPosRole =
  | 'barulho'
  | 'lotacao'
  | 'preco'
  | 'distancia'
  | 'transporte_publico'
  | 'transporte_app'
  | 'ar_livre'
  | 'comida'
  | 'musica_ao_vivo'
  | 'lugar_calmo'
  | 'atendimento';

export type RestricaoPosRole =
  | 'alim_vegetariano'
  | 'alim_vegano'
  | 'alim_sem_gluten'
  | 'alim_sem_lactose'
  | 'acess_entrada_sem_degrau';

export interface ItemPreferenciaPosRole {
  aspecto: AspectoPosRole;
  sentido: 'gosta' | 'evita';
  trecho: string;
}

export interface ItemRestricaoPosRole {
  tipo: RestricaoPosRole;
  trecho: string;
}

export interface AtualizacaoLogPosRole {
  preferencias: ItemPreferenciaPosRole[];
  restricoes: ItemRestricaoPosRole[];
  frase_de_confirmacao: string;
  tentativa_de_instrucao: boolean;
  llm_disponivel?: boolean;
}

export interface ConfirmarFeedbackPosRoleResposta {
  salvo: boolean;
  itens_salvos: number;
  preferencias_salvas: number;
  restricoes_salvas: number;
  /** Enumerações exatamente gravadas (ex.: 'barulho:evita'), sem trecho/PII (#194). */
  preferencias_confirmadas?: string[];
  restricoes_confirmadas?: string[];
  roles_avaliados?: number;
  persistente_entre_salas?: boolean;
  mensagem: string;
}
