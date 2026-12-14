import { useEffect, useRef, useState } from 'react';

export type MascoteMood =
  | 'idle'
  | 'secret'
  | 'listening'
  | 'searching'
  | 'searching-circle'
  | 'celebrate'
  | 'confused';

export type MascoteVariant = 'card' | 'medallion' | 'inline';

export interface MascotePreset {
  badge: string;
  caption: string;
  alt: string;
  tone: 'default' | 'ok' | 'warn' | 'melon';
}

export const MASCOTE_PRESETS: Record<MascoteMood, MascotePreset> = {
  idle: {
    badge: 'Pronta pro rolê',
    caption: 'Brasília ligada esperando o próximo passo da turma.',
    alt: 'Mascote Brasília Amarela Chibi em marcha lenta amigável',
    tone: 'default',
  },
  secret: {
    badge: 'Modo sigilo',
    caption: 'Olhos fechadinhos: seu valor fica só entre você e o agente.',
    alt: 'Mascote Brasília Amarela Chibi com olhos fechados e cadeado lilás no teto',
    tone: 'ok',
  },
  listening: {
    badge: 'Ouvindo áudio',
    caption: 'Captando seus horários por voz (sem guardar gravação).',
    alt: 'Mascote Brasília Amarela Chibi com antena captando ondas sonoras',
    tone: 'melon',
  },
  searching: {
    badge: 'Rodando pelo DF',
    caption: 'Explorando lugares na base RAG e no catálogo oficial do DF…',
    alt: 'Mascote Brasília Amarela Chibi rodando com pins de mapa do DF',
    tone: 'melon',
  },
  'searching-circle': {
    badge: 'Calculando rotas',
    caption: 'Cruzando RAs, transporte e regra da Menor Miséria…',
    alt: 'Mascote Brasília Amarela Chibi dando voltas calculando rotas pelo DF',
    tone: 'melon',
  },
  celebrate: {
    badge: 'Rolê fechado!',
    caption: 'Tudo certo com a turma — missão cumprida no DF!',
    alt: 'Mascote Brasília Amarela Chibi saltitando feliz com estrelas pastel',
    tone: 'ok',
  },
  confused: {
    badge: 'Ajuste rápido',
    caption: 'Deu uma engasgadinha — confira o detalhe destacado na tela.',
    alt: 'Mascote Brasília Amarela Chibi pensativa com ponto de interrogação',
    tone: 'warn',
  },
};

export interface BrasiliaMascoteProps {
  mood: MascoteMood;
  variant?: MascoteVariant;
  badge?: string;
  caption?: string;
  size?: 'sm' | 'md' | 'lg';
  paused?: boolean;
  className?: string;
}

/**
 * Safari e todos os navegadores no iOS/iPadOS (WebKit) não suportam
 * vídeo WebM/VP9 com canal alfa e caem no MP4 H.264 opaco (fundo branco).
 * Nesses casos, servimos o WebP animado com transparência via <img>.
 */
function usesAnimatedWebpFallback(): boolean {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent;
  const isIos =
    /iP(ad|hone|od)/i.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isDesktopSafari = /^((?!chrome|android|chromium|edg|opr).)*safari/i.test(ua);
  return isIos || isDesktopSafari;
}

export function BrasiliaMascote({
  mood,
  variant = 'card',
  badge,
  caption,
  size = 'md',
  paused = false,
  className = '',
}: BrasiliaMascoteProps) {
  const [videoFailed, setVideoFailed] = useState(false);
  // Respeita prefers-reduced-motion no primeiro render (WCAG 2.2.2); o botão do card pode retomar.
  const [userPaused, setUserPaused] = useState(() => {
    try {
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return false;
    }
  });
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const preset = MASCOTE_PRESETS[mood];
  const basePath = `/assets/mascote/${mood}`;
  const posterSrc = `${basePath}.webp?v=3`;
  const animWebpSrc = `${basePath}-anim.webp?v=1`;
  const webmSrc = `${basePath}.webm?v=3`;
  const mp4Src = `${basePath}.mp4?v=2`;
  const isPaused = paused || userPaused;
  const useWebpFallback = usesAnimatedWebpFallback();

  useEffect(() => {
    setVideoFailed(false);
  }, [mood]);

  useEffect(() => {
    if (videoFailed || useWebpFallback) return;
    const el = videoRef.current;
    if (!el) return;
    if (isPaused) {
      el.pause();
      return;
    }
    el.muted = true;
    const playPromise = el.play();
    if (playPromise && typeof playPromise.catch === 'function') {
      playPromise.catch(() => {
        // Alguns navegadores bloqueiam autoplay antes de interação; poster permanece visível.
      });
    }
  }, [mood, isPaused, videoFailed, useWebpFallback]);

  // Aba oculta: pausa o loop (o throttling do browser sozinho nao basta) e retoma ao voltar.
  useEffect(() => {
    const onVisibilityChange = () => {
      const el = videoRef.current;
      if (!el) return;
      if (document.hidden) {
        el.pause();
      } else if (!isPaused && !videoFailed && !useWebpFallback) {
        el.play().catch(() => {});
      }
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => document.removeEventListener('visibilitychange', onVisibilityChange);
  }, [isPaused, videoFailed, useWebpFallback]);

  const labelBadge = badge ?? preset.badge;
  const labelCaption = caption ?? preset.caption;

  // Nos variantes card/inline o badge + a caption vizinhos ja dizem o estado:
  // a midia vira decorativa (aria-hidden) para nao repetir o alt ao leitor de tela.
  // No medallion (sem texto vizinho) o alt continua sendo o nome acessivel.
  const mediaDecorative = variant !== 'medallion';

  const imgSrc = useWebpFallback && !isPaused ? animWebpSrc : posterSrc;

  const mediaElement =
    videoFailed || useWebpFallback ? (
      <img
        src={imgSrc}
        alt={mediaDecorative ? '' : preset.alt}
        aria-hidden={mediaDecorative || undefined}
        className="mascote-media"
        loading={variant === 'medallion' ? 'eager' : 'lazy'}
        decoding="async"
      />
    ) : (
    <video
      key={mood}
      ref={videoRef}
      className="mascote-media"
      poster={posterSrc}
      autoPlay={!isPaused}
      loop
      muted
      playsInline
      preload="metadata"
      aria-hidden={mediaDecorative || undefined}
      aria-label={mediaDecorative ? undefined : preset.alt}
      onCanPlay={(e) => {
        if (!isPaused) {
          e.currentTarget.muted = true;
          e.currentTarget.play().catch(() => {});
        }
      }}
      onError={() => setVideoFailed(true)}
    >
      <source src={webmSrc} type="video/webm" />
      <source src={mp4Src} type="video/mp4" />
    </video>
  );

  if (variant === 'medallion') {
    return (
      <div
        className={`mascote-medallion mascote-medallion--${size} mascote-mood-${mood} ${className}`.trim()}
        title={labelCaption}
      >
        {mediaElement}
      </div>
    );
  }

  if (variant === 'inline') {
    return (
      <div
        className={`mascote-inline mascote-inline--${size} mascote-mood-${mood} ${className}`.trim()}
      >
        <div className="mascote-stage mascote-stage--inline">{mediaElement}</div>
        <div className="mascote-copy">
          <span className={`info-tag ${preset.tone === 'default' ? '' : preset.tone}`}>
            {labelBadge}
          </span>
          <p className="mascote-caption">{labelCaption}</p>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`mascote-card mascote-card--${size} mascote-mood-${mood} ${className}`.trim()}
      aria-live="polite"
    >
      <div className="mascote-card-head">
        <span className="mascote-card-title">Brasília</span>
        <div className="mascote-card-head-right">
          <span className={`info-tag ${preset.tone === 'default' ? '' : preset.tone}`}>
            {labelBadge}
          </span>
          <button
            type="button"
            className="mascote-pause-btn"
            aria-label={userPaused ? 'Retomar animação da Brasília' : 'Pausar animação da Brasília'}
            title={userPaused ? 'Retomar animação' : 'Pausar animação'}
            onClick={() => setUserPaused((v) => !v)}
          >
            {userPaused ? '▶' : '❚❚'}
          </button>
        </div>
      </div>
      <div className="mascote-stage">{mediaElement}</div>
      <p className="mascote-caption">{labelCaption}</p>
    </div>
  );
}
