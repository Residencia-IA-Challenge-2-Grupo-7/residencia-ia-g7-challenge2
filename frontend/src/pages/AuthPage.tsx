import { useEffect, useState, type FormEvent } from 'react';
import { BrasiliaMascote } from '../components/BrasiliaMascote';
import {
  ApiError,
  cadastrarUsuario,
  entrarContaDemo,
  loginUsuario,
  normalizeRoomCode,
  obterPainel,
  obterStatusDemo,
} from '../api/salasApi';
import {
  TRANSPORT_MODES,
  type AuthResponse,
  type PainelSala,
  type TransportMode,
} from '../types/role';
import { REGIOES_DATALIST_ID } from '../data/regioesDf';

const TRANSPORTS = TRANSPORT_MODES;
// Mesmo valor de SENHA_MINIMA em src/auth/rotas.py (issue #195); o backend é quem decide de verdade.
const SENHA_MINIMA = 8;

interface AuthPageProps {
  onAuthSuccess: (res: AuthResponse) => void;
  onGuestJoinRoom: (sala: PainelSala) => void;
  onToast: (message: string) => void;
}

export function AuthPage({ onAuthSuccess, onGuestJoinRoom, onToast }: AuthPageProps) {
  const [tab, setTab] = useState<'login' | 'signup' | 'guest'>('login');
  const [busy, setBusy] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoMode, setDemoMode] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    obterStatusDemo()
      .then((res) => {
        if (!active) return;
        const ativo = Boolean(res.modo_demo);
        setDemoMode(ativo);
        if (ativo) {
          setTab((curr) => (curr === 'signup' ? 'login' : curr));
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const handleDemoEnter = async () => {
    if (demoBusy || busy) return;
    setError(null);
    setDemoBusy(true);
    try {
      const res = await entrarContaDemo();
      onAuthSuccess(res);
      onToast('Conta demo pronta! Escolha uma sala já criada ou crie a sua.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível entrar na conta demo agora.');
    } finally {
      setDemoBusy(false);
    }
  };

  // Login
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPass, setShowLoginPass] = useState(false);

  // Cadastro
  const [signupName, setSignupName] = useState('');
  const [signupEmail, setSignupEmail] = useState('');
  const [signupPassword, setSignupPassword] = useState('');
  const [signupPasswordConfirm, setSignupPasswordConfirm] = useState('');
  const [showSignupPass, setShowSignupPass] = useState(false);
  const [signupNeighborhood, setSignupNeighborhood] = useState('');
  const [signupTransport, setSignupTransport] = useState<TransportMode>('Uber / 99');
  const [signupAdult, setSignupAdult] = useState(true);

  // Entrada rápida como convidado por código
  const [guestCode, setGuestCode] = useState('');
  const [guestBusy, setGuestBusy] = useState(false);
  const [guestError, setGuestError] = useState<string | null>(null);

  const passwordsMismatch =
    signupPasswordConfirm.length > 0 && signupPassword !== signupPasswordConfirm;

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await loginUsuario(loginEmail.trim(), loginPassword);
      onAuthSuccess(res);
      onToast(`Bem-vindo(a), ${res.usuario.nome.split(' ')[0]}!`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível entrar agora.');
    } finally {
      setBusy(false);
    }
  };

  const handleSignup = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (signupPassword.length < SENHA_MINIMA) {
      setError(`A senha precisa ter pelo menos ${SENHA_MINIMA} caracteres.`);
      return;
    }
    if (signupPassword !== signupPasswordConfirm) {
      setError('As senhas não conferem. Digite a mesma senha nos dois campos.');
      return;
    }
    if (!signupAdult) {
      setError('O Orquestrador de Rolês é exclusivo para maiores de 18 anos.');
      return;
    }
    setBusy(true);
    try {
      const res = await cadastrarUsuario({
        nome: signupName.trim(),
        email: signupEmail.trim(),
        senha: signupPassword,
        maior_de_idade: true,
        bairro_padrao: signupNeighborhood.trim(),
        transporte_padrao: signupTransport,
      });
      onAuthSuccess(res);
      onToast(`Conta criada! Olá, ${res.usuario.nome.split(' ')[0]}!`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível criar a conta.');
    } finally {
      setBusy(false);
    }
  };

  const handleGuestEnter = async (e: FormEvent) => {
    e.preventDefault();
    const code = normalizeRoomCode(guestCode);
    setGuestError(null);
    if (!code || !/^[A-Z0-9-]{4,12}$/.test(code)) {
      setGuestError('Digite o código da sala (ex: ROLE-7KQ2 ou 7KQ2).');
      return;
    }
    setGuestBusy(true);
    try {
      const sala = await obterPainel(code);
      onGuestJoinRoom(sala);
      onToast(`Entrando como convidado na sala ${sala.codigo}...`);
    } catch (err) {
      setGuestError(err instanceof ApiError ? err.message : `Sala ${code} não encontrada.`);
    } finally {
      setGuestBusy(false);
    }
  };

  return (
    <main id="conteudo-principal" className="auth-screen">
      <div className="auth-split-shell">
        <aside className="auth-showcase" aria-label="Prévia do Qual o Plano?">
          <div className="auth-showcase-glow" aria-hidden="true" />
          <div className="auth-showcase-top">
            <span className="showcase-pill">Brasília · 35 RAs · lugares para todos os gostos</span>
            <h2 className="showcase-headline">
              Chega de 40 mensagens no grupo pra decidir onde sair.
            </h2>
            <p className="showcase-copy">
              Cada pessoa informa teto e bairro em segredo. A IA cruza tudo e entrega lugares justos
              no bolso e no trajeto para a turma votar em segundos.
            </p>
          </div>

          <div className="showcase-mascote" aria-hidden="true">
            <BrasiliaMascote mood="idle" variant="medallion" size="lg" />
          </div>

          <div className="showcase-preview-card" aria-hidden="true">
            <div className="showcase-preview-head">
              <span className="showcase-match-pill">✨ Match fechado</span>
              <span className="showcase-room-tag">Sexta · 20h</span>
            </div>
            <div className="showcase-place-row">
              <span className="showcase-place-emoji">🍻</span>
              <div>
                <strong>Beirute Bar · Asa Sul</strong>
                <span>CLS 109 Bloco A · Próx. Metrô 108 Sul</span>
              </div>
            </div>
            <div className="showcase-metrics-row">
              <div>
                <span>Orçamento</span>
                <strong>~R$ 65</strong>
              </div>
              <div>
                <span>Trajeto médio</span>
                <strong>12 min</strong>
              </div>
              <div>
                <span>Turma</span>
                <strong>4/4 cabe</strong>
              </div>
            </div>
            <div className="showcase-footer-row">
              <div className="avatar-stack">
                <span className="avatar-stack-dot av-1">JS</span>
                <span className="avatar-stack-dot av-2">PM</span>
                <span className="avatar-stack-dot av-3">BL</span>
                <span className="avatar-stack-dot av-4">ME</span>
              </div>
              <span className="showcase-votes-note">3 de 4 votaram · privacidade ativa</span>
            </div>
          </div>
        </aside>

        <div className="auth-card panel-card">
          <div className="auth-brand">
            <h1 className="visually-hidden">Entrar ou criar conta no Qual o Plano?</h1>
            <img
              src="/assets/logos/logo_completa_horizontal_600.png"
              alt="Qual o Plano?"
              className="auth-logo"
            />
            <p className="card-sub">
              {demoMode
                ? 'Versão demo de portfólio: entre com 1 clique e teste salas já criadas, sem precisar de cadastro.'
                : 'Entre com sua conta, crie uma em 30 segundos ou use um código de sala.'}
            </p>
          </div>

        {demoMode && (
          <div className="panel-card" style={{ marginBottom: '1rem', padding: '1rem', background: 'rgba(16, 185, 129, 0.08)', border: '1px solid rgba(16, 185, 129, 0.3)' }}>
            <button
              type="button"
              className="btn-primary btn-full"
              disabled={demoBusy}
              onClick={() => void handleDemoEnter()}
            >
              {demoBusy ? 'Preparando salas demo…' : '⚡ Entrar na Conta Demo (1 clique)'}
            </button>
            <p className="card-sub" style={{ marginTop: '0.5rem', marginBottom: 0, fontSize: '0.85rem' }}>
              Já vem com 3 salas prontas (coleta, votação e resultado com divisão Pix) para testar sozinho.
            </p>
          </div>
        )}

        <div className={`modal-tabs ${demoMode ? '' : 'modal-tabs--three'}`} role="group" aria-label="Como você quer entrar">
          <button
            type="button"
            aria-pressed={tab === 'login'}
            className={`modal-tab-btn ${tab === 'login' ? 'active' : ''}`}
            onClick={() => {
              setTab('login');
              setError(null);
              setGuestError(null);
            }}
          >
            Entrar
          </button>
          {!demoMode && (
            <button
              type="button"
              aria-pressed={tab === 'signup'}
              className={`modal-tab-btn ${tab === 'signup' ? 'active' : ''}`}
              onClick={() => {
                setTab('signup');
                setError(null);
                setGuestError(null);
              }}
            >
              Criar conta
            </button>
          )}
          <button
            type="button"
            aria-pressed={tab === 'guest'}
            className={`modal-tab-btn ${tab === 'guest' ? 'active' : ''}`}
            onClick={() => {
              setTab('guest');
              setError(null);
              setGuestError(null);
            }}
          >
            Tenho código
          </button>
        </div>

        {tab !== 'guest' && error && (
          <div className="inline-feedback err" role="alert">
            {error}
          </div>
        )}

        {tab === 'login' && (
          <form className="form-stack" onSubmit={handleLogin}>
            <div className="field">
              <label htmlFor="pageLoginEmail">E-mail</label>
              <input
                id="pageLoginEmail"
                type="email"
                autoComplete="email"
                className="text-input"
                placeholder="seuemail@exemplo.com"
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <div className="field-label-row">
                <label htmlFor="pageLoginPass">Senha</label>
                <button
                  type="button"
                  className="password-toggle-btn"
                  onClick={() => setShowLoginPass((v) => !v)}
                >
                  {showLoginPass ? 'Ocultar' : 'Mostrar'}
                </button>
              </div>
              <input
                id="pageLoginPass"
                type={showLoginPass ? 'text' : 'password'}
                autoComplete="current-password"
                className="text-input"
                placeholder="••••••"
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? 'Entrando…' : 'Entrar no Qual o Plano? →'}
            </button>
          </form>
        )}

        {tab === 'signup' && (
          <form className="form-stack" onSubmit={handleSignup}>
            <div className="auth-two-cols">
              <div className="field">
                <label htmlFor="pageSignupName">Seu nome</label>
                <input
                  id="pageSignupName"
                  type="text"
                  autoComplete="name"
                  className="text-input compact-input"
                  placeholder="Ex: Marina Costa"
                  maxLength={60}
                  value={signupName}
                  onChange={(e) => setSignupName(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="pageSignupEmail">E-mail</label>
                <input
                  id="pageSignupEmail"
                  type="email"
                  autoComplete="email"
                  className="text-input compact-input"
                  placeholder="marina@exemplo.com"
                  value={signupEmail}
                  onChange={(e) => setSignupEmail(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="auth-two-cols">
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="pageSignupPass">Senha (mín. {SENHA_MINIMA})</label>
                  <button
                    type="button"
                    className="password-toggle-btn"
                    onClick={() => setShowSignupPass((v) => !v)}
                  >
                    {showSignupPass ? 'Ocultar' : 'Mostrar'}
                  </button>
                </div>
                <input
                  id="pageSignupPass"
                  type={showSignupPass ? 'text' : 'password'}
                  autoComplete="new-password"
                  className="text-input compact-input"
                  minLength={SENHA_MINIMA}
                  placeholder="Crie uma senha"
                  value={signupPassword}
                  onChange={(e) => setSignupPassword(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="pageSignupPassConfirm">Confirmar senha</label>
                <input
                  id="pageSignupPassConfirm"
                  type={showSignupPass ? 'text' : 'password'}
                  autoComplete="new-password"
                  className="text-input compact-input"
                  minLength={SENHA_MINIMA}
                  placeholder="Repita a senha"
                  aria-invalid={passwordsMismatch || undefined}
                  value={signupPasswordConfirm}
                  onChange={(e) => setSignupPasswordConfirm(e.target.value)}
                  required
                />
              </div>
            </div>

            {passwordsMismatch && (
              <div className="inline-feedback err" role="alert">
                As senhas ainda não conferem.
              </div>
            )}

            <div className="field">
              <label htmlFor="pageSignupNeighborhood">Bairro padrão no DF</label>
              <input
                id="pageSignupNeighborhood"
                type="text"
                className="text-input compact-input"
                list={REGIOES_DATALIST_ID}
                autoComplete="off"
                placeholder="Ex.: Taguatinga, Asa Norte, Guará…"
                value={signupNeighborhood}
                onChange={(e) => setSignupNeighborhood(e.target.value)}
              />
            </div>

            <div className="field">
              <span className="field-label-text" id="signupTransportLabel">Transporte padrão</span>
              <div className="chip-toggles" role="group" aria-labelledby="signupTransportLabel">
                {TRANSPORTS.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={signupTransport === mode}
                    className={`chip-toggle ${signupTransport === mode ? 'selected' : ''}`}
                    onClick={() => setSignupTransport(mode)}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={signupAdult}
                onChange={(e) => setSignupAdult(e.target.checked)}
              />
              Confirmo que tenho 18 anos ou mais
            </label>

            <button type="submit" className="btn-primary" disabled={busy || passwordsMismatch}>
              {busy ? 'Criando conta…' : 'Criar conta e começar →'}
            </button>
          </form>
        )}

        {tab === 'guest' && (
          <form className="form-stack" onSubmit={handleGuestEnter}>
            <p className="card-sub">
              Cole o código enviado pela turma no WhatsApp para preencher seus dados secretos sem
              precisar criar conta.
            </p>
            {guestError && (
              <div className="inline-feedback err" role="alert">
                {guestError}
              </div>
            )}
            <div className="field">
              <label htmlFor="guestRoomCodeInput">Código da sala</label>
              <input
                id="guestRoomCodeInput"
                type="text"
                className="text-input"
                placeholder="Ex.: ROLE-7KQ2 ou 7KQ2"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                maxLength={12}
                value={guestCode}
                onChange={(e) => setGuestCode(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary" disabled={guestBusy}>
              {guestBusy ? 'Abrindo sala…' : 'Entrar na sala sem conta →'}
            </button>
          </form>
        )}
        </div>
      </div>
    </main>
  );
}
