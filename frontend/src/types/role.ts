export type AppRoute = '/' | '/como-funciona' | '/meus-dados' | '/votacao' | '/resultado';

export type RoomModalTab = 'create' | 'join';

export type TimePeriod = 'morning' | 'afternoon' | 'night';

export type TransportMode = 'Uber / 99' | 'Metrô DF' | 'Carro próprio';

export type ModalKind = 'profile' | 'notif' | 'settings' | 'invite' | 'tiktok' | null;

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

export interface ProfilePreferences {
  displayName: string;
  homeNeighborhood: string;
  defaultTransport: string;
  whatsappSummary: boolean;
  hideIndividualBudget: boolean;
}

export interface TikTokPreviewData {
  title: string;
  subtitle: string;
  handle: string;
  description: string;
}
