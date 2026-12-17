import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  CODIGO_DEMO,
  clearActiveRoomCode,
  clearAuthToken,
  clearParticipantCredentials,
  clearRoomCredentials,
  confirmarDados,
  criarSala,
  entrarSala,
  getActiveRoomCode,
  getAuthToken,
  getRoomCodeFromUrl,
  getRoomCredentials,
  getSavedRooms,
  isDemoCode,
  listarMinhasSalas,
  logoutUsuario,
  normalizeRoomCode,
  obterMeuPerfil,
  obterMinhaVisao,
  obterPainel,
  obterStatusDemo,
  removeSavedRoom,
  saveRoomCredentials,
  setActiveRoomCode,
  setAuthToken,
  setCredentialScope,
  startNewParticipantMode,
  switchActiveParticipant,
  upsertSavedRoom,
  vincularSalaConta,
} from './api/salasApi';
import { AccountDialogs } from './components/AccountDialogs';
import { RegioesDatalist } from './components/RegioesDatalist';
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

const VALID_TRANSPORTS = new Set<TransportMode>(TRANSPORT_MODES);

function toTransportMode(raw: string | undefined): TransportMode {
  if (!raw) return 'Uber / 99';
  if (VALID_TRANSPORTS.has(raw as TransportMode)) return raw as TransportMode;
  const norm = raw.toLowerCase();
  if (norm.includes('metr') || norm.includes('nibus') || norm.includes('onibus') || norm.includes('publ')) {
    return 'Ônibus / Metrô';
  }
  if (norm.includes('carro')) return 'Carro próprio';
  return 'Uber / 99';
}

function detectTestEnv(): boolean {
  const host = window.location.hostname;
  if (host === 'localhost' || host === '127.0.0.1') return true;
  return new URLSearchParams(window.location.search).get('teste') === '1';
}

function isRoomRoute(r: AppRoute): boolean {
  return r === '/meus-dados' || r === '/votacao' || r === '/resultado';
}

export function App() {
  const isTestEnv = detectTestEnv();
  const [demoMode, setDemoMode] = useState(false);

  useEffect(() => {
    let active = true;
    obterStatusDemo()
      .then((res) => {
        if (active) setDemoMode(Boolean(res.modo_demo));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);
  const initialUrlCode = getRoomCodeFromUrl();
  const initialActiveCode = getActiveRoomCode();
  const initialRoute: AppRoute = (() => {
    const base = normalizePath(window.location.pathname);
    if (base === '/' && initialUrlCode && !isDemoCode(initialUrlCode)) {
      return '/meus-dados';
    }
    return base;
  })();
  const [route, setRoute] = useState<AppRoute>(initialRoute);
  const [authToken, setAuthTokenState] = useState<string | null>(() => getAuthToken());
  const [authReady, setAuthReady] = useState<boolean>(() => !getAuthToken());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [linkedSalas, setLinkedSalas] = useState<LinkedSala[]>([]);
  const autoLinkedRef = useRef<Set<string>>(new Set());
  // Sequência anti-corrida do refreshRoom: cada refresh iniciado (e cada
  // substituição autoritativa do painel — resposta de POST / troca de sala)
  // incrementa o contador; a resposta de um GET só aplica se ainda for a mais
  // recente iniciada. Sem isso, um polling iniciado antes do POST de voto que
  // resolve depois reaplicava os votos antigos por cima do voto confirmado.
  const refreshSeqRef = useRef(0);
  // Refreshes NÃO-silenciosos em voo, para o roomLoading: incrementa ao iniciar
  // um refreshRoom manual/inicial e decrementa no finally de TODOS os términos
  // (inclusive o retorno stale de um manual supersedido por um silencioso ou
  // por um POST) — ao zerar, limpa o loading. Silenciosos não entram no
  // contador nem limpam o loading: quem ligou o loading é quem desliga, ao
  // terminar, mesmo stale. Isso substitui o antigo "só o mais recente limpa",
  // que deixava o botão "Atualizando…" preso quando o manual era supersedido.
  const nonSilentInFlightRef = useRef(0);
  const [guestRoomMode, setGuestRoomMode] = useState<boolean>(
    () =>
      Boolean(initialUrlCode && !isDemoCode(initialUrlCode)) ||
      Boolean(isRoomRoute(initialRoute) && initialActiveCode && !isDemoCode(initialActiveCode)),
  );

  const [roomCode, setRoomCodeState] = useState<string>(initialActiveCode);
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

  const applyUserDefaults = useCallback((u: AuthUser) => {
    setFormState((prev) => ({
      ...prev,
      origin: u.bairro_padrao || prev.origin,
      transport: toTransportMode(u.transporte_padrao),
    }));
  }, []);

  useEffect(() => {
    if (!authToken) {
      setCredentialScope(null);
      setUser(null);
      setLinkedSalas([]);
      setAuthReady(true);
      return;
    }
    let active = true;
    setAuthReady(false);
    obterMeuPerfil(authToken)
      .then((res) => {
        if (!active) return;
        setCredentialScope(res.usuario.id);
        setUser(res.usuario);
        setLinkedSalas(res.salas_vinculadas ?? []);
        applyUserDefaults(res.usuario);
        setAuthReady(true);
      })
      .catch(() => {
        if (!active) return;
        clearAuthToken();
        setCredentialScope(null);
        setAuthTokenState(null);
        setUser(null);
        setLinkedSalas([]);
        setAuthReady(true);
      });
    return () => {
      active = false;
    };
  }, [authToken, applyUserDefaults]);

  const navigate = useCallback((nextRoute: AppRoute, explicitCode?: string) => {
    const codeForUrl = normalizeRoomCode(explicitCode ?? getActiveRoomCode());
    const targetUrl =
      isRoomRoute(nextRoute) && codeForUrl && !isDemoCode(codeForUrl)
        ? `${nextRoute}?sala=${encodeURIComponent(codeForUrl)}`
        : nextRoute;
    const currentUrl = `${window.location.pathname}${window.location.search}`;
    if (currentUrl !== targetUrl) {
      window.history.pushState({}, '', targetUrl);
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
    // Troca de sala invalida qualquer GET da sala anterior ainda em voo.
    refreshSeqRef.current += 1;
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
      const seq = ++refreshSeqRef.current;
      const isStale = () => seq !== refreshSeqRef.current;
      const code = normalizeRoomCode(targetCode ?? roomCode) || CODIGO_DEMO;
      if (isDemoCode(code)) {
        setPanel(null);
        setMyView(null);
        setRoomError(null);
        return null;
      }

      if (!silent) {
        nonSilentInFlightRef.current += 1;
        setRoomLoading(true);
      }
      setRoomError(null);

      try {
        const fetchedPanel = await obterPainel(code);
        // GET iniciado antes de um refresh/POST mais novo: descarta em vez de
        // reaplicar o painel (e os votos) antigos por cima do estado atual.
        if (isStale()) return null;
        setPanel(fetchedPanel);
        setSavedRooms(upsertSavedRoom(fetchedPanel));

        const creds = getRoomCredentials(code);
        if (creds.participante_id && creds.token) {
          try {
            const view = await obterMinhaVisao(code, creds.participante_id, creds.token);
            if (isStale()) return null;
            setMyView(view);
          } catch (err) {
            if (isStale()) return null;
            if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
              clearParticipantCredentials(code);
              setMyView(null);
            }
            // Demais erros: preserva a minha visão anterior (o próximo ciclo
            // de polling tenta de novo); nunca trava o sync por falha transitória.
          }
        } else {
          setMyView(null);
        }

        return fetchedPanel;
      } catch (err) {
        if (isStale()) return null;
        // Refresh silencioso (polling / pós-voto) sobre um estado já carregado:
        // falha transitória NÃO anula panel/myView nem vira tela de erro — o
        // próximo ciclo corrige. O load inicial/manual (não silencioso) segue
        // virando tela de erro como antes.
        if (silent) return null;
        const apiErr = err instanceof ApiError ? err : new ApiError('Erro ao carregar a sala.', 0);
        setPanel(null);
        setMyView(null);
        setRoomError({ status: apiErr.status, message: apiErr.message });
        return null;
      } finally {
        // Um decremento por início não-silencioso (este finally roda uma única
        // vez por chamada, em qualquer caminho — sucesso, catch ou retorno
        // stale), então não há double-decrement nem loading órfão: supersedido
        // ou não, quem ligou desliga ao terminar, e só quando o último acaba.
        if (!silent) {
          nonSilentInFlightRef.current -= 1;
          if (nonSilentInFlightRef.current <= 0) {
            nonSilentInFlightRef.current = 0;
            setRoomLoading(false);
          }
        }
      }
    },
    [roomCode],
  );

  // #196: callback estável para a VotacaoPage — a arrow inline passada antes
  // era recriada a cada render do App e, na dependência do effect de polling,
  // destruía/recriava o intervalo a cada ciclo. Semântica idêntica à inline:
  // refreshRoom(roomCode, silent) com o código vigente.
  const handleRefreshRoomForPolling = useCallback(
    (silent?: boolean) => refreshRoom(roomCode, silent),
    [refreshRoom, roomCode],
  );

  useEffect(() => {
    if (!authReady) return;
    if ((route === '/meus-dados' || route === '/votacao' || route === '/resultado') && !isDemo) {
      void refreshRoom(roomCode);
    }
  }, [authReady, route, roomCode, isDemo, refreshRoom]);

  useEffect(() => {
    if (!authReady || !authToken || route !== '/') return;
    let active = true;
    listarMinhasSalas(authToken)
      .then((res) => {
        if (active) setLinkedSalas(res.salas_vinculadas ?? []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [authReady, authToken, route]);

  useEffect(() => {
    if (!authReady || !authToken || !user || isDemo || !panel) return;
    if (linkedSalas.some((s) => s.codigo === panel.codigo)) return;
    if (autoLinkedRef.current.has(panel.codigo)) return;
    autoLinkedRef.current.add(panel.codigo);
    vincularSalaConta(authToken, panel.codigo, 'participante')
      .then((r) => setLinkedSalas(r.salas_vinculadas ?? []))
      .catch(() => {});
  }, [authReady, authToken, user, isDemo, panel, linkedSalas]);

  const handleAuthSuccess = (res: AuthResponse) => {
    setCredentialScope(res.usuario.id);
    if (res.demo_credenciais) {
      for (const [codigo, creds] of Object.entries(res.demo_credenciais)) {
        saveRoomCredentials(codigo, creds);
      }
    }
    setAuthToken(res.token);
    setAuthTokenState(res.token);
    setUser(res.usuario);
    setLinkedSalas(res.salas_vinculadas ?? []);
    setAuthReady(true);
    setGuestRoomMode(false);
    setPanel(null);
    setMyView(null);
    autoLinkedRef.current.clear();
    applyUserDefaults(res.usuario);
  };

  const handleLogout = () => {
    if (authToken) {
      void logoutUsuario(authToken).catch(() => {});
    }
    clearAuthToken();
    setCredentialScope(null);
    clearActiveRoomCode();
    setAuthTokenState(null);
    setUser(null);
    setLinkedSalas([]);
    setCreatedRoomCode(null);
    setPanel(null);
    setMyView(null);
    setRoomError(null);
    setRoomCodeState(CODIGO_DEMO);
    setFormState(EMPTY_SECRET_FORM);
    setGuestRoomMode(false);
    autoLinkedRef.current.clear();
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
    participantesEsperados?: number | null,
  ): Promise<PainelSala> => {
    const res = await criarSala({
      nome_role: name,
      organizador: organizerName,
      maior_de_idade: maiorDeIdade,
      participantes_esperados: participantesEsperados ?? null,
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
      vincularSalaConta(authToken, res.codigo, 'organizador', res.token_organizador)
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

  const handleCreateQuickTestRoom = async (): Promise<void> => {
    const orgName = user?.nome?.trim() || 'Marina';
    const created = await criarSala({
      nome_role: 'Sextou da Turma (Teste Rápido)',
      organizador: orgName,
      maior_de_idade: true,
    });
    saveRoomCredentials(created.codigo, {
      token_organizador: created.token_organizador,
      nome_sugerido: orgName,
    });

    const presetFriends = [
      {
        nome: 'João',
        origem: 'Águas Claras perto da estação',
        horarios: 'Sexta das 19h às 23h ou sábado das 18h às 23h',
        teto: '80',
        preferencias: 'Barzinho ou restaurante, vou de Metrô DF',
      },
      {
        nome: 'Bia',
        origem: 'Asa Norte SQN 208',
        horarios: 'Sexta das 19h às 23h ou sábado das 18h às 23h',
        teto: '75',
        preferencias: 'Barzinho calmo ou café, vou de Uber / 99',
      },
      {
        nome: 'Pedro',
        origem: 'Guará II',
        horarios: 'Sexta das 19h às 23h ou sábado das 18h às 23h',
        teto: '70',
        preferencias: 'Barzinho, pizza ou hamburgueria, vou de Carro próprio',
      },
    ];

    for (const friend of presetFriends) {
      const joined = await entrarSala(created.codigo, {
        nome: friend.nome,
        maior_de_idade: true,
        origem: friend.origem,
        horarios: friend.horarios,
        teto: friend.teto,
        preferencias: friend.preferencias,
      });
      await confirmarDados(created.codigo, joined.participante_id, joined.token);
    }

    const updatedPanel = await obterPainel(created.codigo);
    selectRoom(created.codigo);
    setCreatedRoomCode(created.codigo);
    setPanel(updatedPanel);
    setMyView(null);
    setSavedRooms(upsertSavedRoom(updatedPanel));
    setFormState(INITIAL_SECRET_FORM);

    if (authToken) {
      vincularSalaConta(authToken, created.codigo, 'organizador', created.token_organizador)
        .then((r) => setLinkedSalas(r.salas_vinculadas))
        .catch(() => {});
    }

    showToast(
      `Sala ${created.codigo} pronta com 3 amigos confirmados! Agora é só confirmar seus dados.`,
    );
    navigate('/meus-dados');
  };

  const handleRoomUpdated = (nextPanel: PainelSala) => {
    // A resposta de um POST (votar/gerar/encerrar/…) é mais nova que qualquer
    // GET iniciado antes dela: invalida esses GETs para não reaplicarem o
    // painel anterior por cima do confirmado pelo servidor.
    refreshSeqRef.current += 1;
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

  // Issue #216: sair limpa a credencial de participante (e o atalho da Home se este
  // aparelho não é o do organizador, cujo token é credencial distinta e fica).
  const handleLeaveRoom = useCallback(() => {
    if (isDemoCode(roomCode)) return;
    const creds = getRoomCredentials(roomCode);
    clearParticipantCredentials(roomCode);
    if (!creds.token_organizador) {
      removeSavedRoom(roomCode);
      setSavedRooms(getSavedRooms());
      clearActiveRoomCode();
      setLinkedSalas((prev) => prev.filter((s) => s.codigo !== roomCode));
    }
    setPanel(null);
    setMyView(null);
    setRoomError(null);
    navigate('/');
  }, [navigate, roomCode]);

  // Issue #216: apagar limpa tudo da sala neste aparelho (participante, organizador,
  // atalho da Home e código ativo) e tira a sala dos vínculos mostrados na Home.
  const handleRoomDeleted = useCallback(() => {
    if (isDemoCode(roomCode)) return;
    clearRoomCredentials(roomCode);
    setSavedRooms(getSavedRooms());
    setLinkedSalas((prev) => prev.filter((s) => s.codigo !== roomCode));
    if (createdRoomCode === roomCode) setCreatedRoomCode(null);
    setPanel(null);
    setMyView(null);
    setRoomError(null);
    setRoomCodeState(CODIGO_DEMO);
    navigate('/');
  }, [createdRoomCode, navigate, roomCode]);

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

  useEffect(() => {
    if (!authToken && !guestRoomMode) {
      document.title = 'Entrar | Qual o Plano?';
      return;
    }
    const routeTitles: Record<AppRoute, string> = {
      '/': 'Meus Rolês | Qual o Plano?',
      '/como-funciona': 'Como funciona | Qual o Plano?',
      '/teste': 'Ambiente de Teste | Qual o Plano?',
      '/meus-dados': `Meus dados (${roomCode}) | Qual o Plano?`,
      '/votacao': `Votação (${roomCode}) | Qual o Plano?`,
      '/resultado': `Resultado (${roomCode}) | Qual o Plano?`,
    };
    document.title = routeTitles[route] ?? 'Qual o Plano? — Orquestrador de Rolês DF';
  }, [authToken, guestRoomMode, route, roomCode]);

  if (!authToken && !guestRoomMode) {
    return (
      <div className="app-shell">
        <RegioesDatalist />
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
      <RegioesDatalist />
      <a href="#conteudo-principal" className="skip-link">
        Pular para o conteúdo principal
      </a>
      <Topbar
        badgeText={topbarBadge}
        currentRoute={route}
        user={user}
        showTestTab={isTestEnv && !demoMode}
        onNavigate={navigate}
        onOpenModal={(modal) => setActiveModal(modal)}
        onRequestAuth={() => setGuestRoomMode(false)}
      />

      {route === '/' && (
        <HomePage
          isAuthenticated={Boolean(user)}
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

      {route === '/teste' && (
        <DemoPage
          onOpenDemoRoute={(target) => handleOpenDemo(target)}
          onCreateQuickTestRoom={handleCreateQuickTestRoom}
        />
      )}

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
          onLeaveRoom={handleLeaveRoom}
          onRoomDeleted={handleRoomDeleted}
          onRefreshRoom={handleRefreshRoomForPolling}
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
          participantToken={roomCreds.token}
          organizerToken={roomCreds.token_organizador}
          savedParticipants={savedParticipants}
          showParticipantSwitcher={isTestEnv}
          roomLoading={roomLoading}
          roomError={roomError}
          onSwitchParticipant={handleSwitchParticipant}
          onNewParticipant={handleNewParticipant}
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
