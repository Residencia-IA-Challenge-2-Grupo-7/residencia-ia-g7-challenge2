import type {
  DfMapPin,
  GroupSummary,
  HistoryEntry,
  ProfilePreferences,
  SecretFormState,
  VotingRound,
} from '../types/role';

export const ACTIVE_GROUPS: GroupSummary[] = [
  {
    id: 'grp-sexta',
    name: 'Sexta da Galera — Asa Sul',
    subtitle: '4 pessoas · Votação aberta (3/4 votaram)',
    badgeText: 'Votar agora',
    badgeTone: 'warn',
    targetRoute: '/votacao',
  },
  {
    id: 'grp-unb',
    name: 'Café Pós-Prova — UnB Darcy',
    subtitle: '5 pessoas · Faltam seus horários',
    badgeText: 'Preencher',
    badgeTone: 'melon',
    targetRoute: '/meus-dados',
  },
  {
    id: 'grp-firma',
    name: 'Happy Hour da Firma — SCS',
    subtitle: '6 pessoas · Beirute Bar fechado',
    badgeText: 'Confirmado',
    badgeTone: 'ok',
    targetRoute: '/resultado',
  },
];

export const VOTING_ROUNDS: VotingRound[] = [
  {
    id: 1,
    tag: 'Rodada 1 · Asa Sul e Norte',
    options: [
      {
        id: 'beirute',
        featured: true,
        badgeTop: 'Melhor encaixe',
        timeLabel: 'Sexta · 20h00',
        priceLabel: '~R$ 65/pessoa',
        icon: '🍺',
        title: 'Beirute Bar',
        address: 'CLS 109 Bloco A · Asa Sul (próx. Metrô 108 Sul)',
        description:
          'Clássico brasiliense com mesas grandes na calçada, quibe famoso, chopp em conta e opção vegetariana farta.',
        rationale:
          'Bate com o horário livre dos 4 (Sex 20h–23h), fica abaixo do menor teto do grupo e tem acesso fácil tanto de Metrô (Bia) quanto de Uber da Asa Norte e Sudoeste.',
        baseVotes: 2,
        statusHint: 'Favorito da turma',
        tiktokHandle: '@beirutebsb',
        tiktokDesc: 'Clima de sexta à noite na 109 Sul, mesas na calçada e quibe clássico.',
        pinId: 'beirute',
      },
      {
        id: 'godofredo',
        timeLabel: 'Sexta · 20h30',
        priceLabel: '~R$ 75/pessoa',
        icon: '🍻',
        title: 'Godofredo Boteco',
        address: 'CLN 408 Bloco B · Asa Norte',
        description:
          'Torneiras artesanais, petiscos para dividir na mesa e ambiente aberto tranquilo para conversar sem gritaria.',
        rationale:
          'Fica a 6 min de quem sai da Asa Norte; requer racha de Uber para quem vem de Águas Claras.',
        baseVotes: 1,
        statusHint: 'Boa alternativa',
        tiktokHandle: '@godofredobsb',
        tiktokDesc: 'Chopp gelado na 408 Norte com mesas externas.',
        pinId: 'godofredo',
      },
      {
        id: 'rapport',
        timeLabel: 'Sáb · 17h00',
        priceLabel: '~R$ 55/pessoa',
        icon: '☕',
        title: 'Café Rapport',
        address: 'CLS 201 Bloco B · Asa Sul',
        description:
          'Fim de tarde calmo com cafés especiais, toasts, drinks leves e espaço gostoso para botar o papo em dia.',
        rationale:
          'Opção mais econômica da lista e encaixa no sábado de fim de tarde de todo mundo.',
        baseVotes: 0,
        statusHint: 'Plano diurno',
        tiktokHandle: '@rapportcafe',
        tiktokDesc: 'Tarde tranquila na 201 Sul com cafés e comidinhas.',
        pinId: 'rapport',
      },
    ],
  },
  {
    id: 2,
    tag: 'Rodada 2 · Alternativas ao ar livre',
    options: [
      {
        id: 'pontao',
        featured: true,
        badgeTop: 'Melhor encaixe',
        timeLabel: 'Sáb · 17h30',
        priceLabel: '~R$ 80/pessoa',
        icon: '🌅',
        title: 'Pontão do Lago Sul',
        address: 'SHIS QL 10 · Lago Sul',
        description:
          'Orla aberta com quiosques variados, vista do pôr do sol e mesas espaçosas para turma grande.',
        rationale:
          'Excelente no sábado à tarde; exige atenção com o teto de consumo nas casas da beira do lago.',
        baseVotes: 2,
        statusHint: 'Pôr do sol no lago',
        tiktokHandle: '@pontaodolagosul',
        tiktokDesc: 'Fim de tarde na orla do Lago Sul com quiosques abertos.',
        pinId: 'beirute',
      },
      {
        id: 'infinu',
        timeLabel: 'Sexta · 19h30',
        priceLabel: '~R$ 70/pessoa',
        icon: '🎶',
        title: 'Infinu Comunidade',
        address: 'CRS 506 Bloco A · W3 Sul',
        description:
          'Pátio cultural com drinks, pizzas artesanais e música ambiente leve no fim da tarde.',
        rationale:
          'Central na W3 Sul, bom equilíbrio entre Asa Norte, Sudoeste e quem chega de Metrô.',
        baseVotes: 1,
        statusHint: 'Boa alternativa',
        tiktokHandle: '@infinubsb',
        tiktokDesc: 'Pátio na 506 Sul com comida de rua e som leve.',
        pinId: 'rapport',
      },
      {
        id: 'mercadinho',
        timeLabel: 'Sexta · 20h00',
        priceLabel: '~R$ 50/pessoa',
        icon: '🍢',
        title: 'Mercadinho do Brasil',
        address: 'CLS 202 Bloco B · Asa Sul',
        description:
          'Clima descontraído de boteco de esquina com porções para dividir e preço camarada.',
        rationale:
          'Mantém o gasto bem abaixo de R$ 60 por pessoa para todo o grupo.',
        baseVotes: 0,
        statusHint: 'Mais econômico',
        tiktokHandle: '@mercadinhobsb',
        tiktokDesc: 'Mesas na 202 Sul com espetinhos e preço justo.',
        pinId: 'rapport',
      },
    ],
  },
];

export const VOTING_MAP_PINS: DfMapPin[] = [
  {
    id: 'beirute',
    label: 'Beirute 109S',
    infoText: 'Beirute Bar · CLS 109 Sul (Metrô a 350m)',
    top: '64%',
    left: '12%',
  },
  {
    id: 'godofredo',
    label: 'Godofredo 408N',
    infoText: 'Godofredo · CLN 408 Norte (Asa Norte)',
    top: '16%',
    left: '48%',
  },
  {
    id: 'rapport',
    label: 'Rapport 201S',
    infoText: 'Café Rapport · CLS 201 Sul (Asa Sul)',
    top: '72%',
    left: '54%',
  },
];

export const RESULT_MAP_PINS: DfMapPin[] = [
  {
    id: 'beirute',
    label: 'Beirute 109S',
    infoText: 'Beirute Bar · CLS 109 Bloco A, Asa Sul',
    top: '62%',
    left: '14%',
  },
  {
    id: 'metro108',
    label: 'Metrô 108S',
    infoText: 'Metrô Estação 108 Sul · 4 min a pé',
    top: '56%',
    left: '52%',
  },
];

export const HISTORY_ITEMS: HistoryEntry[] = [
  {
    id: 'h1',
    title: 'Beirute Bar · 109 Sul',
    meta: 'Sexta passada · 4 pessoas · Concluído',
    route: '/resultado',
  },
  {
    id: 'h2',
    title: 'Godofredo Boteco · Asa Norte',
    meta: 'Há 2 semanas · 5 pessoas · Concluído',
    route: '/resultado',
  },
  {
    id: 'h3',
    title: 'Parque da Cidade · Estac. 10',
    meta: 'Há 1 mês · 6 pessoas · Concluído',
    route: '/resultado',
  },
];

export const INITIAL_SLOTS: string[] = [
  ...Array.from({ length: 8 }, (_, idx) => `4-${38 + idx}`),
  ...Array.from({ length: 7 }, (_, idx) => `5-${38 + idx}`),
];

export const EMPTY_SECRET_FORM: SecretFormState = {
  budget: '',
  transport: 'Uber / 99',
  origin: '',
  vibe: '',
  selectedSlots: [],
};

export const INITIAL_SECRET_FORM: SecretFormState = {
  budget: 'Até R$ 70 por pessoa',
  transport: 'Uber / 99',
  origin: 'Asa Norte (SQN 208) — topo Asa Sul ou Centro',
  vibe: 'Mesa boa pra conversar sem som estourando, chopp gelado e opção vegetariana pro pessoal.',
  selectedSlots: INITIAL_SLOTS,
};

export const INITIAL_PROFILE: ProfilePreferences = {
  displayName: 'Marina Costa',
  homeNeighborhood: 'Asa Norte (SQN 208)',
  defaultTransport: 'Uber / Metrô',
  whatsappSummary: true,
  hideIndividualBudget: true,
};
