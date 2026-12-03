import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  CODIGO_DEMO,
  clearAuthToken,
  clearParticipantCredentials,
  criarSala,
  getActiveRoomCode,
  getAuthToken,
  getRoomCodeFromUrl,
  getRoomCredentials,
  getSavedRooms,
  isDemoCode,
  logoutUsuario,
  normalizeRoomCode,
  obterMeuPerfil,
  obterMinhaVisao,
  obterPainel,
  saveRoomCredentials,
  setActiveRoomCode,
  setAuthToken,
  startNewParticipantMode,
  switchActiveParticipant,
  upsertSavedRoom,
  vincularSalaConta,
} from './api/salasApi';
import { AccountDialogs } from './components/AccountDialogs';
import { Topbar } from './components/Topbar';
import { EMPTY_SECRET_FORM, INITIAL_SECRET_FORM } from './data/mockRoom';
import { AuthPage } from './pages/AuthPage';
import { ComoFuncionaPage } from './pages/ComoFuncionaPage';
import { DemoPage } from './pages/DemoPage';
import { HomePage } from './pages/HomePage';
import { MeusDadosPage } from './pages/MeusDadosPage';
import { ResultadoPage } from './pages/ResultadoPage';
import { VotacaoPage } from './pages/VotacaoPage';
import {
  type AppRoute,
  type AuthResponse,
  type AuthUser,
  type LinkedSala,
  type ModalKind,
  type PainelSala,
  type RoomCredentials,
  type SavedRoomMeta,
  type SecretFormState,
  TRANSPORT_MODES,
  type TikTokPreviewData,
  type TransportMode,
  type VisaoParticipante,
} from './types/role';

function normalizePath(pathname: string): AppRoute {
  switch (pathname) {
    case '/como-funciona':
      return '/como-funciona';
    case '/teste':
      return '/teste';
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
  '/teste': 'Qual o Plano? — Teste & DEMO',
  '/meus-dados': 'Qual o Plano? — Meus Dados Secretos',
  '/votacao': 'Qual o Plano? — Votação da Turma',
  '/resultado': 'Qual o Plano? — Resultado do Rolê',
};

const VALID_TRANSPORTS = new Set<TransportMode>(TRANSPORT_MODES);

function toTransportMode(raw: string | undefined): TransportMode {
  return raw && VALID_TRANSPORTS.has(raw as TransportMode)
    ? (raw as TransportMode)
    : 'Uber / 99';
}

function detectTestEnv(): boolean {
  const host = window.location.hostname;
  if (host === 'localhost' || host === '127.0.0.1') return true;
  return new URLSearchParams(window.location.search).get('teste') === '1';
}

export function App() {
  const isTestEnv = detectTestEnv();
  const initialUrlCode = getRoomCodeFromUrl();
  const [route, setRoute] = useState<AppRoute>(() => {
    const base = normalizePath(window.location.pathname);
    if (base === '/' && initialUrlCode && !isDemoCode(initialUrlCode)) {
      return '/meus-dados';
    }
    return base;
  });
  const [authToken, setAuthTokenState] = useState<string | null>(() => getAuthToken());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [linkedSalas, setLinkedSalas] = useState<LinkedSala[]>([]);
  const [guestRoomMode, setGuestRoomMode] = useState<boolean>(
    () => Boolean(initialUrlCode && !isDemoCode(initialUrlCode)),
  );

  const [roomCode, setRoomCodeState] = useState<string>(() => getActiveRoomCode());
  const [panel, setPanel] = useState<PainelSala | null>(null);
  const [myView, setMyView] = useState<VisaoParticipante | null>(null);
  const [roomLoading, setRoomLoading] = useState(false);
  const [roomError, setRoomError] = useState<{ status: number; message: string } | null>(null);
  const [savedRooms, setSavedRooms] = useState<SavedRoomMeta[]>(() => getSavedRooms());
  const [createdRoomCode, setCreatedRoomCode] = useState<string | null>(null);
  const [formState, setFormState] = useState<SecretFormState>(EMPTY_SECRET_FORM);
  const [demoFormState, setDemoFormState] = useState<SecretFormState>(INITIAL_SECRET_FORM);
  const [demoVotedPlaceId, setDemoVotedPlaceId] = useState<string | null>(null);
  const [activeModal, setActiveModal] = useState<ModalKind>(null);
  const [tiktokData, setTiktokData] = useState<TikTokPreviewData | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const isDemo = isDemoCode(roomCode);
  const roomCreds: RoomCredentials = isDemo ? {} : getRoomCredentials(roomCode);

  useEffect(() => {
    const onPopState = () => setRoute(normalizePath(window.location.pathname));
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    document.title = ROUTE_TITLES[route];
  }, [route]);

  const applyUserDefaults = useCallback((u: AuthUser) => {
    setFormState((prev) => ({
      ...prev,
      origin: u.bairro_padrao || prev.origin,
      transport: toTransportMode(u.transporte_padrao),
    }));
  }, []);

  useEffect(() => {
    if (!authToken) {
      setUser(null);
      setLinkedSalas([]);
      return;
    }
    let active = true;
    obterMeuPerfil(authToken)
      .then((res) => {
        if (!active) return;
        setUser(res.usuario);
        setLinkedSalas(res.salas_vinculadas ?? []);
        applyUserDefaults(res.usuario);
      })
      .catch(() => {
        if (!active) return;
        clearAuthToken();
        setAuthTokenState(null);
        setUser(null);
        setLinkedSalas([]);
      });
    return () => {
      active = false;
    };
  }, [authToken, applyUserDefaults]);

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
    toastTimerRef.current = window.setTimeout(() => setToastMessage(null), 2800);
  }, []);

  const selectRoom = useCallback((nextCode: string) => {
    const normalized = setActiveRoomCode(nextCode);
    setRoomCodeState(normalized);
    setRoomError(null);
    if (isDemoCode(normalized)) {
      setPanel(null);
      setMyView(null);
    }
    return normalized;
  }, []);

  const refreshRoom = useCallback(
    async (targetCode?: string, silent = false): Promise<PainelSala | null> => {
      const code = normalizeRoomCode(targetCode ?? roomCode) || CODIGO_DEMO;
      if (isDemoCode(code)) {
        setPanel(null);
        setMyView(null);
        setRoomError(null);
        return null;
      }

      if (!silent) setRoomLoading(true);
      setRoomError(null);

      try {
        const fetchedPanel = await obterPainel(code);
        setPanel(fetchedPanel);
        setSavedRooms(upsertSavedRoom(fetchedPanel));

        const creds = getRoomCredentials(code);
        if (creds.participante_id && creds.token) {
          try {
            const view = await obterMinhaVisao(code, creds.participante_id, creds.token);
            setMyView(view);
          } catch (err) {
            if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
              clearParticipantCredentials(code);
              setMyView(null);
            }
          }
        } else {
          setMyView(null);
        }

        return fetchedPanel;
      } catch (err) {
        const apiErr = err instanceof ApiError ? err : new ApiError('Erro ao carregar a sala.', 0);
        setPanel(null);
        setMyView(null);
        setRoomError({ status: apiErr.status, message: apiErr.message });
        return null;
      } finally {
        if (!silent) setRoomLoading(false);
      }
    },
    [roomCode],
  );

  useEffect(() => {
    if ((route === '/meus-dados' || route === '/votacao' || route === '/resultado') && !isDemo) {
      void refreshRoom(roomCode);
    }
  }, [route, roomCode, isDemo, refreshRoom]);

  const handleAuthSuccess = (res: AuthResponse) => {
    setAuthToken(res.token);
    setAuthTokenState(res.token);
    setUser(res.usuario);
    setLinkedSalas(res.salas_vinculadas ?? []);
    setGuestRoomMode(false);
    applyUserDefaults(res.usuario);
  };

  const handleLogout = () => {
    if (authToken) {
      void logoutUsuario(authToken).catch(() => {});
    }
    clearAuthToken();
    setAuthTokenState(null);
    setUser(null);
    setLinkedSalas([]);
    setCreatedRoomCode(null);
    setFormState(EMPTY_SECRET_FORM);
    setGuestRoomMode(false);
    navigate('/');
    showToast('Você saiu da conta.');
  };

  const handleGuestJoinRoom = (sala: PainelSala) => {
    selectRoom(sala.codigo);
    setPanel(sala);
    setSavedRooms(upsertSavedRoom(sala));
    setGuestRoomMode(true);
    const target: AppRoute =
      sala.status === 'orquestrado'
        ? '/resultado'
        : sala.status === 'votacao'
          ? '/votacao'
          : '/meus-dados';
    navigate(target);
  };

  const handleCreateRoom = async (
    name: string,
    organizerName: string,
    maiorDeIdade: boolean,
  ): Promise<PainelSala> => {
    const res = await criarSala({
      nome_role: name,
      organizador: organizerName,
      maior_de_idade: maiorDeIdade,
    });
    saveRoomCredentials(res.codigo, {
      token_organizador: res.token_organizador,
      nome_sugerido: organizerName,
    });
    selectRoom(res.codigo);
    setCreatedRoomCode(res.codigo);
    setPanel(res.sala);
    setMyView(null);
    setSavedRooms(upsertSavedRoom(res.sala));

    if (authToken) {
      vincularSalaConta(authToken, res.codigo, 'organizador')
        .then((r) => setLinkedSalas(r.salas_vinculadas))
        .catch(() => {});
    }
    return res.sala;
  };

  const handleJoinCode = async (rawCode: string): Promise<PainelSala> => {
    const code = normalizeRoomCode(rawCode);
    const fetched = await obterPainel(code);
    selectRoom(fetched.codigo);
    setPanel(fetched);
    setSavedRooms(upsertSavedRoom(fetched));

    if (authToken) {
      vincularSalaConta(authToken, fetched.codigo, 'participante')
        .then((r) => setLinkedSalas(r.salas_vinculadas))
        .catch(() => {});
    }
    return fetched;
  };

  const handleOpenDemo = (targetRoute: AppRoute = '/votacao') => {
    selectRoom(CODIGO_DEMO);
    navigate(targetRoute);
  };

  const handleRoomUpdated = (nextPanel: PainelSala) => {
    setPanel(nextPanel);
    setSavedRooms(upsertSavedRoom(nextPanel));
    setLinkedSalas((prev) =>
      prev.map((s) =>
        s.codigo === nextPanel.codigo
          ? { ...s, status: nextPanel.status, preencheram: nextPanel.preencheram }
          : s,
      ),
    );
  };

  const handleSwitchParticipant = (participantId: string) => {
    if (isDemo) return;
    switchActiveParticipant(roomCode, participantId);
    void refreshRoom(roomCode);
  };

  const handleNewParticipant = () => {
    if (isDemo) return;
    startNewParticipantMode(roomCode);
    setMyView(null);
    setFormState(EMPTY_SECRET_FORM);
    navigate('/meus-dados');
    showToast('Preencha os dados de um novo participante!');
  };

  const savedParticipants = roomCreds.saved_participants ?? [];

  // Conta logada vê apenas as próprias salas vinculadas (conta nova abre limpa); convidado usa histórico local
  const mergedSavedRooms: SavedRoomMeta[] = user
    ? linkedSalas.map((s) => ({
        codigo: s.codigo,
        nomeRole: s.nome_role,
        status: s.status,
        preencheram: s.preencheram,
        updatedAt: new Date().toISOString(),
      }))
    : savedRooms;

  const topbarBadge =
    route === '/teste'
      ? 'Ambiente de Teste · DEMO'
      : route === '/' || route === '/como-funciona'
        ? 'Home · Brasília, DF'
        : isDemo
          ? 'Sala DEMO · Sexta da Galera'
          : `Sala ${panel?.codigo ?? roomCode}${panel?.nome_role ? ` · ${panel.nome_role}` : ''}`;

  if (!authToken && !guestRoomMode) {
    return (
      <div className="app-shell">
        <AuthPage
          onAuthSuccess={handleAuthSuccess}
          onGuestJoinRoom={handleGuestJoinRoom}
          onToast={showToast}
        />
        <div className={`toast ${toastMessage ? 'show' : ''}`} role="status" aria-live="polite">
          {toastMessage ?? ''}
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Topbar
        badgeText={topbarBadge}
        currentRoute={route}
        user={user}
        showTestTab={isTestEnv}
        onNavigate={navigate}
        onOpenModal={(modal) => setActiveModal(modal)}
        onRequestAuth={() => setGuestRoomMode(false)}
      />

      {route === '/' && (
        <HomePage
          defaultOrganizer={user?.nome ?? ''}
          createdRoomCode={createdRoomCode}
          savedRooms={mergedSavedRooms}
          onCreateRoom={handleCreateRoom}
          onJoinCode={handleJoinCode}
          onSelectRoom={(code, target) => {
            selectRoom(code);
            navigate(target);
          }}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      {route === '/como-funciona' && <ComoFuncionaPage onNavigate={navigate} />}

      {route === '/teste' && <DemoPage onOpenDemoRoute={(target) => handleOpenDemo(target)} />}

      {route === '/meus-dados' && (
        <MeusDadosPage
          roomCode={roomCode}
          isDemo={isDemo}
          panel={panel}
          myView={myView}
          savedParticipants={savedParticipants}
          showParticipantSwitcher={isTestEnv}
          roomLoading={roomLoading}
          roomError={roomError}
          defaultParticipantName={roomCreds.nome_sugerido ?? user?.nome ?? ''}
          formState={isDemo ? demoFormState : formState}
          onChangeForm={isDemo ? setDemoFormState : setFormState}
          onSwitchParticipant={handleSwitchParticipant}
          onNewParticipant={handleNewParticipant}
          onRefreshRoom={() => refreshRoom(roomCode)}
          onOpenDemo={() => handleOpenDemo('/meus-dados')}
          onInvite={() => setActiveModal('invite')}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      {route === '/votacao' && (
        <VotacaoPage
          roomCode={roomCode}
          isDemo={isDemo}
          panel={panel}
          myView={myView}
          savedParticipants={savedParticipants}
          showParticipantSwitcher={isTestEnv}
          isOrganizer={Boolean(roomCreds.token_organizador)}
          roomLoading={roomLoading}
          roomError={roomError}
          demoVotedPlaceId={demoVotedPlaceId}
          onDemoVoteChange={setDemoVotedPlaceId}
          onSwitchParticipant={handleSwitchParticipant}
          onNewParticipant={handleNewParticipant}
          onPanelUpdated={handleRoomUpdated}
          onRefreshRoom={(silent) => refreshRoom(roomCode, silent)}
          onOpenDemo={() => handleOpenDemo('/votacao')}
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
        <ResultadoPage
          roomCode={roomCode}
          isDemo={isDemo}
          panel={panel}
          myView={myView}
          roomLoading={roomLoading}
          roomError={roomError}
          onRefreshRoom={() => refreshRoom(roomCode)}
          onOpenDemo={() => handleOpenDemo('/resultado')}
          onNavigate={navigate}
          onToast={showToast}
        />
      )}

      <AccountDialogs
        activeModal={activeModal}
        roomCode={roomCode}
        user={user}
        authToken={authToken}
        tiktokData={tiktokData}
        onAuthSuccess={handleAuthSuccess}
        onUserUpdated={(updated) => {
          setUser(updated);
          applyUserDefaults(updated);
        }}
        onLogout={handleLogout}
        onClose={() => setActiveModal(null)}
        onToast={showToast}
      />

      <div className={`toast ${toastMessage ? 'show' : ''}`} role="status" aria-live="polite">
        {toastMessage ?? ''}
      </div>
    </div>
  );
}
