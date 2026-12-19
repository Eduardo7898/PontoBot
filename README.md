<div align="center" id="top">
  <h1>🎯 PontoBot</h1>

  <p align="center">
    <b>Um rastreador automatizado de presença, gerador de relatórios de frequência e gerenciador de folha de ponto de nível empresarial para servidores Discord.</b>
  </p>

  <!-- Galeria de Badges -->
  <p align="center">
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Versão do Python"></a>
    <a href="https://discordpy.readthedocs.io/"><img src="https://img.shields.io/badge/Discord.py-2.4%2B-5865F2?style=for-the-badge&logo=discord&logoColor=white" alt="Discord.py"></a>
    <a href="https://tortoise.github.io/"><img src="https://img.shields.io/badge/Database-Tortoise%20ORM-EE6C4D?style=for-the-badge&logo=sqlite&logoColor=white" alt="Database ORM"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F5A623?style=for-the-badge" alt="Licença"></a>
  </p>

  <p align="center">
    <img src="https://img.shields.io/github/stars/vinifreittas/pontobot?style=flat-square&color=40c463" alt="Estrelas">
    <img src="https://img.shields.io/github/issues/vinifreittas/pontobot?style=flat-square&color=ea4335" alt="Issues">
    <img src="https://img.shields.io/github/last-commit/vinifreittas/pontobot?style=flat-square&color=059669" alt="Último Commit">
  </p>

</div>

---

## 📖 Introdução

**PontoBot** é um bot de Discord confiável e de alto desempenho, projetado para registrar a presença de equipes, gerar relatórios completos de frequência e simplificar o gerenciamento de dados diretamente no seu servidor.

Construído sobre arquitetura assíncrona moderna com **discord.py** e **Tortoise ORM**, ele oferece isolamento multi-tenant completo por servidor. Todas as regras, níveis de acesso e históricos operacionais são persistidos com segurança em uma instância local SQLite sem necessidade de configuração (podendo ser migrado facilmente para PostgreSQL).

---

## 🚀 Principais Recursos

* **⚡ Configuração sem atrito:** Configuração automatizada do servidor por meio de um assistente interativo passo a passo.
* **⏰ Suporte a Comandos Clássicos e Slash:** Suporta comandos de texto rápidos (`!ponto`) para fluxos ágeis e comandos Slash completos para consulta de dados.
* **📊 Relatórios Detalhados:** Consulte perfis de frequência filtrados por usuário, datas específicas ou visão geral do servidor.
* **🏆 Rankings e Engajamento:** Classificação dinâmica destacando os membros mais consistentes no registro de ponto.
* **🛡️ Camada Resiliente de Recuperação:** Tolerância a falhas integrada que recupera registros perdidos durante quedas de conexão ou indisponibilidades temporárias.

---

## ⌨️ Referência de Comandos

### Comandos de Texto

| Comando | Escopo Operacional | Descrição |
| :--- | :--- | :--- |
| `!ponto` (alias `!checkin`) | 📍 Apenas Canal de Registro | Cria um registro cronológico de presença para o autor da mensagem. |

### Comandos Slash (`/`)

| Comando | Nível de Acesso | Descrição |
| :--- | :--- | :--- |
| `/setup_pontobot` | ⚙️ Administrador | Inicia o assistente interativo de configuração do servidor. |
| `/attendance` | 👥 Membro / Admin | Exibe relatórios históricos de presença com filtros personalizáveis. |
| `/ranking` | 🌍 Público | Mostra a classificação geral de presença dos membros em tempo real. |
| `/management` | 💼 Cargo Gerente | Abre o painel de gerenciamento, módulos, métricas e logs do bot. |

---

## 🛠️ Pré-requisitos

Certifique-se de que o ambiente atende aos seguintes requisitos:

* **Python:** versão `3.12` ou superior instalada.
* **Gerenciador de Pacotes:** [`uv`](https://docs.astral.sh/uv/) (recomendado) ou `pip`.
* **Credenciais:** um Token de bot obtido no [Discord Developer Portal](https://discord.com/developers/applications).
* **Intents Privilegiadas:** habilite `Message Content` e `Guild Members` no painel da sua aplicação no Discord.

---

## 📦 Início Rápido

### 1. Clonar e Instalar

```bash
# Clone o repositório
git clone https://github.com/vinifreittas/pontobot.git
cd pontobot

# Instale as dependências com uv (recomendado)
uv sync
```

### 2. Configuração

> [!IMPORTANT]
> Nunca salve credenciais diretamente nos arquivos de código. Sempre forneça as configurações por variáveis de ambiente ou por um gerenciador de segredos.

```bash
export DISCORD_TOKEN="seu-token-secreto-do-bot"
```

Variáveis de ambiente opcionais:

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `DISCORD_TOKEN` | *(obrigatória)* | Token de autenticação do bot |
| `DATABASE_URL` | `sqlite://db.sqlite3` | URL de conexão do banco Tortoise ORM |
| `SYNC_COMMANDS` | `false` | Sincroniza comandos slash globais ao iniciar |
| `LOG_LEVEL` | `INFO` | Nível de detalhe dos logs (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

### 3. Executar

```bash
uv run python main.py
```

---

## 🗺️ Guia de Inicialização do Servidor

Quando o PontoBot entrar no seu servidor Discord, siga estes passos:

1. Defina um canal de texto dedicado para o registro de ponto.
2. Execute o comando administrativo de configuração: `/setup_pontobot`.
3. Informe os parâmetros solicitados pelo assistente interativo:

```
├── Cargo Master     --> Cargo autorizado a acessar os painéis de gerenciamento
├── Cargo Especial   --> Cargo com isenção/marcação especial nos relatórios
├── Canal de Ponto   --> Canal restrito para registro de ponto (!ponto)
└── Fuso Horário     --> Fuso horário IANA (ex.: America/Sao_Paulo, Europe/Lisbon)
```

---

## 📁 Estrutura do Repositório

```
src/
└── pontobot/
    ├── bot.py                    # Inicialização do cliente PontoBot e carregador automático de cogs
    ├── cogs/                     # Subpacotes de Cogs do Discord
    │   ├── attendance/           # Registro de ponto (!ponto), relatórios (/attendance) e /ranking
    │   ├── management/           # Painel /management e visualização de logs
    │   └── setup/                # Assistente de configuração (/setup_pontobot)
    ├── database/                 # Modelos Tortoise ORM, DAL DatabaseManager e migrações Aerich
    └── utils/                    # Utilitários compartilhados (embeds, logger, views, constantes)
tests/                            # Suíte de testes pytest
main.py                           # Ponto de entrada
```

---

## 🏗️ Notas de Arquitetura

* **Isolamento de Dados:** As configurações são armazenadas por servidor. Vários servidores Discord podem compartilhar uma mesma instância do bot de forma totalmente independente.
* **Banco de Dados Padrão:** Utiliza SQLite para implantação local sem configuração. Pode ser migrado facilmente para PostgreSQL via variável `DATABASE_URL`.
* **Direção de Dependências:** `database / utils` ← `cogs` ← `bot` ← `main.py`. Camadas inferiores nunca importam camadas superiores.

---

## ⚖️ Licença

Distribuído como código aberto sob a **Licença MIT**. Para mais detalhes, consulte o arquivo [LICENSE](LICENSE).
