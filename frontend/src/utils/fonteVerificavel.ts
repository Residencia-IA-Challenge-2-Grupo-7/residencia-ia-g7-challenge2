/**
 * Fonte verificável de um cartão (issue #221).
 *
 * "Checar lugar" só aparece quando há URL absoluta http/https real
 * (`fonte_url` nova ou `tiktok_url` legada). O rótulo/modal combinam com
 * `fonte_tipo`: TikTok só com host TikTok real; gdf/ibram/secec/setur e
 * outras fontes oficiais nunca são chamadas de vídeo; sem fonte, o
 * cartão aparece normalmente, só sem o botão.
 */

export type FonteVerificavelKind = 'tiktok' | 'oficial' | 'osm' | 'desconhecida';

export interface FonteVerificavel {
  url: string;
  tipo: string;
  kind: FonteVerificavelKind;
  /** Texto do botão/link no cartão. */
  botaoRotulo: string;
  /** Badge do modal (ex.: "Vídeo conferido pela curadoria" só no TikTok). */
  modalRotulo: string;
  /** Texto do link externo no modal. */
  linkRotulo: string;
}

export interface SugestaoComFonte {
  fonte_tipo?: string | null;
  tiktok_url?: string | null;
  fonte_url?: string | null;
}

const ROTULOS_OFICIAIS: Record<string, string> = {
  gdf: 'Fonte oficial · GDF-DF',
  ibram: 'Fonte oficial · IBRAM-DF',
  secec: 'Fonte oficial · SECEC-DF',
  setur: 'Fonte oficial · SETUR-DF',
  oficial: 'Fonte oficial verificada',
  agenda_oficial: 'Fonte oficial verificada',
};

/** Aceita só URL absoluta http/https com host; o resto é placeholder. */
export function urlFonteVerificavel(url: string | null | undefined): string | null {
  if (!url) return null;
  const limpa = url.trim();
  if (!limpa || /\s/.test(limpa)) return null;
  try {
    const parsed = new URL(limpa);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    if (!parsed.hostname) return null;
    return parsed.href;
  } catch {
    return null;
  }
}

function ehHostTikTok(url: string): boolean {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host === 'tiktok.com' || host.endsWith('.tiktok.com');
  } catch {
    return false;
  }
}

/**
 * Resolve a fonte verificável do cartão, ou `null` quando não há o que
 * checar (sem fonte, URL vazia/placeholder ou não-http(s)).
 */
export function fonteVerificavel(sugestao: SugestaoComFonte): FonteVerificavel | null {
  const url =
    urlFonteVerificavel(sugestao.fonte_url) ?? urlFonteVerificavel(sugestao.tiktok_url);
  if (!url) return null;

  const tipo = (sugestao.fonte_tipo ?? '').trim().toLowerCase();

  if (tipo === 'osm') {
    return {
      url,
      tipo,
      kind: 'osm',
      botaoRotulo: 'Checar lugar',
      modalRotulo: 'Fonte verificada · OpenStreetMap',
      linkRotulo: 'Abrir no OpenStreetMap ↗',
    };
  }

  if (tipo && tipo !== 'tiktok') {
    return {
      url,
      tipo,
      kind: 'oficial',
      botaoRotulo: 'Checar lugar',
      modalRotulo: ROTULOS_OFICIAIS[tipo] ?? 'Fonte oficial verificada',
      linkRotulo: 'Abrir fonte oficial ↗',
    };
  }

  // TikTok (ou legado sem tipo): "vídeo" só com host TikTok real.
  if (ehHostTikTok(url)) {
    return {
      url,
      tipo: tipo || 'tiktok',
      kind: 'tiktok',
      botaoRotulo: 'Checar lugar',
      modalRotulo: 'Vídeo conferido pela curadoria',
      linkRotulo: 'Abrir vídeo no TikTok ↗',
    };
  }

  return {
    url,
    tipo,
    kind: 'desconhecida',
    botaoRotulo: 'Checar lugar',
    modalRotulo: 'Fonte verificada',
    linkRotulo: 'Abrir fonte ↗',
  };
}
