import { useCallback, useEffect, useRef, useState } from 'react';
import { AccountDialogs } from './components/AccountDialogs';
import { Topbar } from './components/Topbar';
import { INITIAL_PROFILE, INITIAL_SECRET_FORM } from './data/mockRoom';
import { ComoFuncionaPage } from './pages/ComoFuncionaPage';
import { HomePage } from './pages/HomePage';
import { MeusDadosPage } from './pages/MeusDadosPage';
import { ResultadoPage } from './pages/ResultadoPage';
import { VotacaoPage } from './pages/VotacaoPage';
import type {
  AppRoute,
  ModalKind,
  ProfilePreferences,
  SecretFormState,
  TikTokPreviewData,
} from './types/role';

function normalizePath(pathname: string): AppRoute {
  switch (pathname) {
    case '/como-funciona':
      return '/como-funciona';
    case '/meus-dados':
    case '/meus_dados.html':
      return '/meus-dados';
    case '/votacao':
    case '/home_sala_v2.html':
      return '/votacao';
    case '/resultado':
    case '/resultado_role.html':
      return '/resultado';
    default:
      return '/';
  }
}

const ROUTE_TITLES: Record<AppRoute, string> = {
  '/': 'Qual o Plano? — Meus Rolês',
  '/como-funciona': 'Qual o Plano? — Como Funciona',
  '/meus-dados': 'Qual o Plano? — Meus Dados Secretos',
  '/votacao': 'Qual o Plano? — Votação da Turma',
  '/resultado': 'Qual o Plano? — Resultado do Rolê',
};

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => normalizePath(window.location.pathname));
  const [roomCode, setRoomCode] = useState('BSB-429');
  const [roomName, setRoomName] = useState('Sexta da Galera');
  const [createdRoomCode, setCreatedRoomCode] = useState<string | null>(null);
  const [formState, setFormState] = useState<SecretFormState>(INITIAL_SECRET_FORM);
  const [votedPlaceId, setVotedPlaceId] = useState<string | null>(null);
  const [profile, setProfile] = useState<ProfilePreferences>(INITIAL_PROFILE);
  const [activeModal, setActiveModal] = useState<ModalKind>(null);
  const [tiktokData, setTiktokData] = useState<TikTokPreviewData | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const onPopState = () => setRoute(normalizePath(window.location.pathname));
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    document.title = ROUTE_TITLES[route];
  }, [route]);

  const navigate = useCallback((nextRoute: AppRoute) => {
    if (window.location.pathname !== nextRoute) {
      window.history.pushState({}, '', nextRoute);
    }
    setRoute(nextRoute);
  }, []);

  const showToast = useCallback((message: string) => {
    setToastMessage(message);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => setToastMessage(null), 2600);
  }, []);

  const handleCreateRoom = (name: string, _windowText: string): string => {
    const code = `BSB-${Math.floor(100 + Math.random() * 899)}`;
    setRoomName(name);
    setRoomCode(code);
    setCreatedRoomCode(code);
    return code;
  };

  const handleJoinCode = (code: string) => {
    setRoomCode(code);
  };

  const topbarBadge =
    route === '/' || route === '/como-funciona'
      ? 'Home · Brasília, DF'
      : `Sala #${roomCode} · ${roomName}`;

  return (
    <div className="app-shell">
      <Topbar
        badgeText={topbarBadge}
        currentRoute={route}
        onNavigate={navigate}
        onOpenModal={(modal) => setActiveModal(modal)}
      />

      {route === '/' && (
        <HomePage
          roomName=""
          createdRoomCode={createdRoomCode}
          onCreateRoom={handleCreateRoom}
          onJoinCode={handleJoinCode}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      {route === '/como-funciona' && <ComoFuncionaPage onNavigate={navigate} />}

      {route === '/meus-dados' && (
        <MeusDadosPage
          formState={formState}
          onChangeForm={setFormState}
          onInvite={() => setActiveModal('invite')}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      {route === '/votacao' && (
        <VotacaoPage
          votedPlaceId={votedPlaceId}
          onVoteChange={setVotedPlaceId}
          onOpenTikTok={(preview) => {
            setTiktokData(preview);
            setActiveModal('tiktok');
          }}
          onInvite={() => setActiveModal('invite')}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      {route === '/resultado' && (
        <ResultadoPage roomCode={roomCode} onNavigate={navigate} onToast={showToast} />
      )}

      <AccountDialogs
        activeModal={activeModal}
        roomCode={roomCode}
        profile={profile}
        tiktokData={tiktokData}
        onUpdateProfile={setProfile}
        onClose={() => setActiveModal(null)}
        onToast={showToast}
      />

      <div className={`toast ${toastMessage ? 'show' : ''}`} role="status" aria-live="polite">
        {toastMessage ?? ''}
      </div>
    </div>
  );
}
