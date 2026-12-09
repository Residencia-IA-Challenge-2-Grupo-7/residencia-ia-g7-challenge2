import { useState, type FormEvent } from 'react';
import {
  ApiError,
  cadastrarUsuario,
  loginUsuario,
  normalizeRoomCode,
  obterPainel,
} from '../api/salasApi';
import {
  TRANSPORT_MODES,
  type AuthResponse,
  type PainelSala,
  type TransportMode,
} from '../types/role';
import { REGIOES_DATALIST_ID } from '../data/regioesDf';

const TRANSPORTS = TRANSPORT_MODES;

interface AuthPageProps {
  onAuthSuccess: (res: AuthResponse) => void;
  onGuestJoinRoom: (sala: PainelSala) => void;
  onToast: (message: string) => void;
}

export function AuthPage({ onAuthSuccess, onGuestJoinRoom, onToast }: AuthPageProps) {
  const [tab, setTab] = useState<'login' | 'signup' | 'guest'>('login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Login
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');

  // Cadastro
  const [signupName, setSignupName] = useState('');
  const [signupEmail, setSignupEmail] = useState('');
  const [signupPassword, setSignupPassword] = useState('');
  const [signupPasswordConfirm, setSignupPasswordConfirm] = useState('');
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
    if (signupPassword.length < 6) {
      setError('A senha precisa ter pelo menos 6 caracteres.');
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
      <div className="auth-card panel-card">
        <div className="auth-brand">
          <h1 className="visually-hidden">Entrar ou criar conta no Qual o Plano?</h1>
          <img
            src="/assets/logos/logo_completa_horizontal_320.png"
            alt="Qual o Plano?"
            className="auth-logo"
          />
          <p className="card-sub">
            Combine o rolê com a turma no DF sem climão no orçamento e com justiça no trajeto.
          </p>
        </div>

        <div className="modal-tabs modal-tabs--three" role="tablist" aria-label="Como você quer entrar">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'login'}
            className={`modal-tab-btn ${tab === 'login' ? 'active' : ''}`}
            onClick={() => {
              setTab('login');
              setError(null);
              setGuestError(null);
            }}
          >
            Entrar
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'signup'}
            className={`modal-tab-btn ${tab === 'signup' ? 'active' : ''}`}
            onClick={() => {
              setTab('signup');
              setError(null);
              setGuestError(null);
            }}
          >
            Criar conta
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'guest'}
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
              <label htmlFor="pageLoginPass">Senha</label>
              <input
                id="pageLoginPass"
                type="password"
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
                <label htmlFor="pageSignupPass">Senha (mín. 6)</label>
                <input
                  id="pageSignupPass"
                  type="password"
                  autoComplete="new-password"
                  className="text-input compact-input"
                  minLength={6}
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
                  type="password"
                  autoComplete="new-password"
                  className="text-input compact-input"
                  minLength={6}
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
    </main>
  );
}
