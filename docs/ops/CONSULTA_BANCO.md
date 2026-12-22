# Consulta ao banco pelo GitHub (somente leitura)

A rotina `consulta-banco` roda uma consulta no PostgreSQL de produção usando o segredo
`DATABASE_URL`, sem expor a senha nem o resultado.

```bash
python scripts/ops/consulta_banco.py "SELECT count(*) FROM imported_contests"
```

## Proteções

- **Leitura garantida no banco:** a transação é `READ ONLY`, roda com o papel nativo
  `pg_read_all_data` (sem permissão de gravar) e sempre termina em `ROLLBACK`.
- **Um comando por vez**, começando por `SELECT`, `WITH`, `TABLE`, `VALUES`, `SHOW` ou `EXPLAIN`,
  com limite de 60 segundos e 5.000 linhas.
- **Resultado cifrado:** o repositório é público, então resultado e erros saem cifrados no
  registro. A chave que decifra é criada para cada consulta e descartada em seguida.
- **Quem dispara:** só o dono do repositório, e só a partir da `main`.

## Limites

- Não coloque dados pessoais no texto da consulta.
- Quem tem permissão de escrita no repositório pode criar outra rotina que use o mesmo segredo.
  Dê esse acesso só a pessoas de confiança.
- Correções de dados não passam por aqui.
