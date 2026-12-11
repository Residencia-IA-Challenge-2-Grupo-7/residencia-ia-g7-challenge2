import { useEffect, useState } from 'react';
import type { AppRoute, AuthUser, ModalKind } from '../types/role';

interface TopbarProps {
  badgeText: string;
  currentRoute: AppRoute;
  user: AuthUser | null;
  showTestTab?: boolean;
  onNavigate: (route: AppRoute) => void;
  onOpenModal: (modal: Exclude<ModalKind, null>) => void;
  onRequestAuth: () => void;
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'QP';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

const THEME_STORAGE_KEY = 'qual_o_plano_theme';

function getInitialTheme(): 'light' | 'dark' {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'dark' || saved === 'light') return saved;
  } catch {
    // ignore storage errors
  }
  return 'light';
}

export function Topbar({
  badgeText,
  currentRoute,
  user,
  showTestTab = false,
  onNavigate,
  onOpenModal,
  onRequestAuth,
}: TopbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [theme, setTheme] = useState<'light' | 'dark'>(getInitialTheme);
  const firstName = user ? user.nome.split(' ')[0] : '';

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const toggleTheme = () => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));

  useEffect(() => {
    if (!menuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [menuOpen]);

  const go = (route: AppRoute) => {
    setMenuOpen(false);
    onNavigate(route);
  };

  return (
    <header className="topbar-wrap">
      <div className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="brand-link"
            title="Qual o Plano? — Início"
            aria-label="Qual o Plano? — Ir para o início"
            onClick={() => go('/')}
          >
            <img src="/assets/logos/carro_lateral_160.png" alt="" aria-hidden="true" className="brand-icon" />
            <img src="/assets/logos/logo_nome_220.png" alt="Qual o Plano?" className="brand-wordmark" />
          </button>
          <div className="brand-divider" aria-hidden="true" />
          <span className="room-badge-top">{badgeText}</span>
        </div>

        <nav className="topbar-right" aria-label="Menu principal">
          <button
            type="button"
            className={`nav-pill ${currentRoute === '/' ? 'active' : ''}`}
            aria-current={currentRoute === '/' ? 'page' : undefined}
            onClick={() => go('/')}
          >
            Meus Rolês
          </button>
          <button
            type="button"
            className={`nav-pill ${currentRoute === '/como-funciona' ? 'active' : ''}`}
            aria-current={currentRoute === '/como-funciona' ? 'page' : undefined}
            onClick={() => go('/como-funciona')}
          >
            Como funciona
          </button>
          {showTestTab && (
            <button
              type="button"
              className={`nav-pill ${currentRoute === '/teste' ? 'active' : ''}`}
              aria-current={currentRoute === '/teste' ? 'page' : undefined}
              onClick={() => go('/teste')}
              title="Área de testes / DEMO separada do deploy oficial"
            >
              🧪 Teste
            </button>
          )}

          <button
            type="button"
            className="theme-toggle-pill"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Ativar modo claro' : 'Ativar modo noturno'}
            title={theme === 'dark' ? 'Mudar para modo claro' : 'Mudar para modo noturno'}
          >
            <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
            <span>{theme === 'dark' ? 'Claro' : 'Noturno'}</span>
          </button>

          {user ? (
            <button
              type="button"
              className="user-account-pill"
              onClick={() => onOpenModal('profile')}
              title={`Perfil de ${user.nome}`}
            >
              <span className="avatar-dot">{getInitials(user.nome)}</span>
              <span>{firstName}</span>
            </button>
          ) : (
            <button type="button" className="nav-pill nav-auth-cta" onClick={onRequestAuth}>
              Entrar / Criar conta
            </button>
          )}
        </nav>

        <button
          type="button"
          className="mobile-menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="mobile-nav-drawer"
          aria-label={menuOpen ? 'Fechar menu' : 'Abrir menu'}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          {menuOpen ? (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
              <line x1="6" y1="6" x2="18" y2="18" />
              <line x1="18" y1="6" x2="6" y2="18" />
            </svg>
          ) : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
              <line x1="4" y1="7" x2="20" y2="7" />
              <line x1="4" y1="12" x2="20" y2="12" />
              <line x1="4" y1="17" x2="20" y2="17" />
            </svg>
          )}
        </button>
      </div>

      {menuOpen && (
        <nav id="mobile-nav-drawer" className="mobile-nav-drawer" aria-label="Menu móvel">
          <button
            type="button"
            className={`nav-pill ${currentRoute === '/' ? 'active' : ''}`}
            aria-current={currentRoute === '/' ? 'page' : undefined}
            onClick={() => go('/')}
          >
            Meus Rolês
          </button>
          <button
            type="button"
            className={`nav-pill ${currentRoute === '/como-funciona' ? 'active' : ''}`}
            aria-current={currentRoute === '/como-funciona' ? 'page' : undefined}
            onClick={() => go('/como-funciona')}
          >
            Como funciona
          </button>
          {showTestTab && (
            <button
              type="button"
              className={`nav-pill ${currentRoute === '/teste' ? 'active' : ''}`}
              aria-current={currentRoute === '/teste' ? 'page' : undefined}
              onClick={() => go('/teste')}
            >
              🧪 Teste
            </button>
          )}
          <button
            type="button"
            className="nav-pill"
            onClick={toggleTheme}
          >
            {theme === 'dark' ? '☀️ Modo claro' : '🌙 Modo noturno'}
          </button>
          {user ? (
            <button
              type="button"
              className="user-account-pill"
              onClick={() => {
                setMenuOpen(false);
                onOpenModal('profile');
              }}
            >
              <span className="avatar-dot">{getInitials(user.nome)}</span>
              <span>Perfil · {firstName}</span>
            </button>
          ) : (
            <button
              type="button"
              className="nav-pill nav-auth-cta"
              onClick={() => {
                setMenuOpen(false);
                onRequestAuth();
              }}
            >
              Entrar / Criar conta
            </button>
          )}
        </nav>
      )}
    </header>
  );
}
