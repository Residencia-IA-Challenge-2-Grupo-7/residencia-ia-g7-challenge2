import { REGIOES_DATALIST_ID, REGIOES_DF } from '../data/regioesDf';

/** Lista nativa de sugestões usada pelos campos de origem/bairro (autocomplete sem dependências). */
export function RegioesDatalist() {
  return (
    <datalist id={REGIOES_DATALIST_ID}>
      {REGIOES_DF.map((regiao) => (
        <option key={regiao} value={regiao} />
      ))}
    </datalist>
  );
}
