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

export function Topbar({
  badgeText,
  currentRoute,
  user,
  showTestTab = false,
  onNavigate,
  onOpenModal,
  onRequestAuth,
}: TopbarProps) {
  const firstName = user ? user.nome.split(' ')[0] : '';

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="brand-link"
          title="Qual o Plano? — Início"
          onClick={() => onNavigate('/')}
        >
          <img src="/assets/logos/carro_icone_64.png" alt="" className="brand-icon" />
          <img src="/assets/logos/logo_nome_220.png" alt="Qual o Plano?" className="brand-wordmark" />
        </button>
        <div className="brand-divider" aria-hidden="true" />
        <span className="room-badge-top">{badgeText}</span>
      </div>

      <nav className="topbar-right" aria-label="Menu principal">
        <button
          type="button"
          className={`nav-pill ${currentRoute === '/' ? 'active' : ''}`}
          onClick={() => onNavigate('/')}
        >
          Meus Rolês
        </button>
        <button
          type="button"
          className={`nav-pill ${currentRoute === '/como-funciona' ? 'active' : ''}`}
          onClick={() => onNavigate('/como-funciona')}
        >
          Como funciona
        </button>
        {showTestTab && (
          <button
            type="button"
            className={`nav-pill ${currentRoute === '/teste' ? 'active' : ''}`}
            onClick={() => onNavigate('/teste')}
            title="Área de testes / DEMO separada do deploy oficial"
          >
            🧪 Teste
          </button>
        )}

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
    </header>
  );
}
