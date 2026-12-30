# Stark — assistente de IA por voz e texto (grátis, em português)

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B%20(3.11%20a%203.13%2B)-blue)
![Gemini](https://img.shields.io/badge/IA-Google%20Gemini-4285F4)
![Windows, Linux e macOS](https://img.shields.io/badge/sistema-Windows%20%7C%20Linux%20%7C%20macOS-0078D6)
![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Um assistente pessoal que **ouve, conversa e age** no seu computador. Você fala
"Stark, abre a calculadora" ou "cria uma pasta Fotos na área de trabalho" e ele faz,
respondendo com voz em português, no tom de um mordomo britânico educado.

Feito para quem está começando: tudo explicado passo a passo, sem pagar nada
(usa a camada gratuita do Google Gemini).

**Por onde começar:**
- Nunca programou? Abra o **[Guia do Stark](docs/guia/index.html)**: do download até a primeira
  conversa, passo a passo.
- Quer entender como ele funciona por dentro? Faça o curso
  **[Por dentro do Stark](docs/curso/index.html)**.
- É dev? Vá direto para [Instalação](#instalação) e [Ideias para contribuir](#ideias-para-contribuir).

---

## O que há de mais recente (linha 2.0)

> **Multiplataforma e 220 ferramentas:** o Stark agora conta com **220 funções**
> gratuitas e camada nativa de integração para **Windows, Linux e macOS**
> (`src/stark/os_integration/`), incluindo controles de volume e mídia, escuta
> do áudio do sistema (`ouvir_pc`), diagnóstico/otimização do PC, bandeja do
> sistema, inicialização automática por sistema operacional, ilha leve
> (`ilha_stark_v2.py`) e compatibilidade com **Python 3.13+** (`audioop-lts`).
>
> **0.25.0:** a interface foi reorganizada — a aba **Conexões** passou a exibir
> cartões por categoria com selo de status (conectado/não conectado),
> passo a passos recolhidos e visual mais limpo em todos os temas.
>
> **0.24.0:** chegou o suporte oficial ao **Linux** (pacote portátil nas Releases),
> **chat por texto** na janela (para quem não pode ou não quer falar),
> **WhatsApp** honesto (abre a conversa com a mensagem pronta para você
> enviar; nada de envio automático), **temas de cores** (azul, verde, roxo,
> vermelho, dourado, rosa e claro — troque nas configurações ou falando
> "muda a cor pra roxo"), novos visuais do orbe, perfis de voz e 50 funções
> de utilidades, estudo, produtividade, PC e diversão.
>
> **0.21.0:** rotinas por voz, saúde do PC, limpar temporários, velocidade da
> internet, música, Maps, quiz, fase da lua e **câmera leve** para PCs mais modestos.

O Stark foi criado por **Isaque Leonez Costa (Thx)**. É grátis e de código aberto, com licença MIT (veja o arquivo [LICENSE](LICENSE)).

---

## Destaques e recursos

- **Controles de mídia, volume e áudio do PC**: aumente, diminua ou mute o volume e controle play/pause, próxima e anterior no Windows, Linux (`playerctl` / `pactl`) e macOS (`osascript`). Também pode ouvir o áudio interno do computador (`ouvir_pc`) no Windows (WASAPI loopback) e no Linux (PipeWire/PulseAudio).
- **Ferramentas de YouTube** (liberadas por padrão em Permissões › *"Abrir sites, pesquisar e YouTube"*): peça "me dá 5 ideias de vídeo sobre placa de vídeo barata", "cria 5 títulos para esse tema", "cria um roteiro de Shorts", "cria a descrição e as hashtags", "cria 5 textos para thumbnail", "cria um roteiro de vídeo longo" ou "planeja minha semana de vídeos" (3 Shorts + 1 vídeo longo). Também abre o YouTube Studio e o seu canal no navegador (configure o canal na engrenagem › Geral › *"Seu canal no YouTube"*). Com Arquivos em *"Ler e gravar"*, salva roteiros e ideias em arquivos `.md` novos em `Documentos/Stark` sem sobrescrever nada.
- **Ferramentas gerais** (liberadas por padrão): "resume este texto", "traduz este texto para inglês" e "anota: comprar pilhas". As anotações vão para `Documentos/Stark/anotacoes.md`, com data e hora, sem apagar as anteriores.
- **Modo YouTube**: ligue na engrenagem › Geral › *"Modo YouTube"* para ele responder pensando no seu canal, sugerindo ideias e títulos automaticamente.
- **Memória**: conte coisas simples — "meu nome é Ana", "moro em Goiânia", "gosto de futebol" — e o Stark guarda para lembrar mesmo depois de fechar e abrir o programa. Fica só no seu computador (`memoria.json` na pasta de dados do Stark) e só muda conversando com ele: diga "esquece meu nome" para apagar ou pergunte "o que você lembra de mim?".
- **30 vozes do Google**: 8 vozes clássicas já incluídas no pacote e 22 vozes extras geradas na hora ao clicar em **Ouvir** (usando sua chave do Google e salvas em cache local para as próximas vezes).
- **Acordar com duas palmas**: ligue na engrenagem › Geral › **Acordar com duas palmas** e o Stark fica recolhido na bandeja do sistema. Bata duas palmas e ele abre a janela já ouvindo. Fechar a janela (X) esconde na bandeja; para encerrar de verdade, clique com o botão direito no ícone da bandeja › **Sair de verdade**. A detecção de palmas roda 100% localmente no seu computador, sem gravar nem enviar áudio, e é possível ligar **Iniciar com o sistema** (Windows, Linux e macOS). Tudo começa desligado.
- **Visão pela webcam**: clique no botão **Câmera** no topo da janela (ou ligue na engrenagem › Geral › **Câmera**) para que ele veja você ou o que você mostrar. Pergunte "o que você está vendo?" ou "olha isso aqui". A câmera começa **desligada**, exibe uma prévia discreta com indicador vermelho quando ativa, desliga automaticamente ao fechar/esconder a janela e **não grava nem salva imagens** no disco.
- **Mutar microfone**: botão **Microfone** no topo da janela (ou **Ctrl+M**). Quando mutado, o áudio não é enviado, mas o Stark continua falando e a câmera permanece no estado atual.
- **Conexões, tradutor, finanças, Alexa, agenda e muito mais**: aba **Conexões** na engrenagem para ligar outros provedores de texto (Groq, OpenRouter, Ollama local no seu PC, OpenAI e Anthropic); **Modo Tradutor** (**Ctrl+T**) para tradução simultânea nos dois sentidos; controle financeiro local; gatilhos para **Alexa** (via Voice Monkey); leitura da **agenda** do Google Calendar (link secreto somente leitura) e leitura/resumo de **e-mails** (IMAP com senha de app, nunca envia); Wake-on-LAN para ligar aparelhos na rede; além de timer, cronômetro, lembretes, Pomodoro, clima, notícias, câmbio, calculadora, conversores, ditado, resumo do texto copiado, captura e descrição da tela, quiz, favoritos e rotina de bom dia.
- **Atualização automática**: ao abrir, o Stark verifica se há versão nova nas Releases oficiais ([isaqueleonez/assistente-stark](https://github.com/isaqueleonez/assistente-stark/releases)). Clicando em **Atualizar agora**, ele baixa o pacote do seu sistema operacional, valida o **SHA-256** e instala sem apagar suas configurações.

---

## O que ele faz no dia a dia

- **Conversa por voz em tempo real** usando o Gemini Live (ouvido e fala da IA) ou **chat por texto** direto na interface.
- **Configuração guiada pela janela**: na primeira abertura, um assistente de 6 passos pede a chave gratuita do Google, testa o microfone, permite escolher voz, nome e visual, e apresenta as **permissões** (todas desligadas por padrão).
- **30 vozes do Google** (com botão **Ouvir**) ou, opcionalmente, uma voz personalizada do **ElevenLabs** (serviço externo pago).
- **16 visuais animados** em Canvas puro que reagem quando ele está ouvindo, pensando ou falando (veja [Visuais](#visuais)).
- **Executa ações no computador** a partir de uma **lista fechada de 220 ferramentas**:
  - dizer data, hora e clima;
  - controlar volume e reprodução de mídia;
  - listar, abrir e fechar aplicativos;
  - **controlar teclado e mouse**: digitar textos, apertar atalhos seguros, mover/clicar com o mouse e rolar páginas;
  - abrir sites e pesquisar na web;
  - criar, listar, localizar, abrir, mover, renomear e copiar arquivos e pastas;
  - criar arquivos de texto (`.txt` ou `.md`);
  - **ler documentos** (`.txt`, `.md`, `.csv`, `.json`, PDF com texto, Word `.docx` e Excel `.xlsx`) para resumir ou responder perguntas;
  - **escrever documentos do Word** (`.docx` novos) e abrir no editor;
  - **deixar e-mails prontos** no seu cliente de e-mail para você revisar e enviar (ele nunca envia sozinho);
  - enviar arquivos para a **Lixeira** — apenas após confirmação manual sua.
- **Controle total de permissões**: na primeira abertura as permissões já vêm **liberadas por padrão**, e você pode desligar o que quiser na aba **Permissões**.
- **Resiliência a falhas**: se uma ação falhar, ele explica em uma frase simples e registra o detalhe técnico no log. Se a internet oscilar ou o Google demorar a responder, ele toca um aviso em áudio local (funciona mesmo offline) e reconecta sozinho.

---

## Guia e curso para quem não é programador

- **Guia do Stark ([`docs/guia/index.html`](docs/guia/index.html))**: passo a passo ilustrado em português, do download até a primeira conversa, sem código.
- **Curso: Por dentro do Stark ([`docs/curso/index.html`](docs/curso/index.html))**: 6 módulos interativos mostrando como voz, ferramentas, segurança e logs funcionam por dentro.

Para abrir qualquer um deles, baixe o repositório (**Code** → **Download ZIP**), extraia e abra o arquivo `.html` no navegador.

---

## Do que você precisa

| Item | Detalhe |
|---|---|
| **Sistema** | Windows 10/11, Linux (BigLinux, Ubuntu, Debian, Fedora, Arch...) ou macOS |
| **Microfone** | Qualquer microfone (inclusive integrado de notebook); opcional no modo texto |
| **Fone de ouvido** | **Recomendado**: sem fone, o microfone pode captar a própria voz do Stark |
| **Chave do Gemini** | Gratuita no [Google AI Studio](https://aistudio.google.com/apikey) (o assistente mostra como criar) |
| **Python** | **Apenas no Caminho 2 (código-fonte)**: Python 3.12 recomendado (suporta 3.11 a 3.13+) |

---

## Instalação

Existem dois caminhos. **Escolha apenas um:**

- **Caminho 1 — Pacote pronto / Instalador (recomendado para usuários).**
- **Caminho 2 — Pelo código-fonte (desenvolvedores).**

Nos dois caminhos, a **chave do Google é colada diretamente na janela do Stark**, no assistente de configuração. Não é necessário criar nem editar `.env` manualmente.

### Caminho 1A — Instalador para Windows

> Disponível na página de [Releases do GitHub](https://github.com/isaqueleonez/assistente-stark/releases) sempre que uma build empacotada for publicada. Enquanto não houver um `Stark-Setup-<versão>.exe` publicado, utilize o Caminho 2.

1. Baixe `Stark-Setup-<versão>.exe` nas Releases.
2. Execute o instalador. Ele instala no escopo do usuário (`PrivilegesRequired=lowest`) e **não pede senha de administrador**.
3. **Se aparecer o aviso azul do SmartScreen ("O Windows protegeu o computador"):** clique em **"Mais informações"** e depois em **"Executar assim mesmo"** (o instalador não possui certificado comercial pago). Compare o arquivo `.sha256.txt` publicado na release para validar a integridade.
4. Conclua a instalação e abra o Stark pelo Menu Iniciar ou Área de Trabalho.

### Caminho 1B — Pacote para Linux

1. Baixe `Stark-Linux-<versão>.tar.gz` nas [Releases](https://github.com/isaqueleonez/assistente-stark/releases) e extraia em uma pasta sua (ex.: `~/Stark`).
2. Execute `./Stark` (ou `bash instalar.sh` uma vez para criar atalhos no menu e na Área de Trabalho sem `sudo`).
3. Na primeira abertura, siga o assistente de configuração na janela.

**Pacotes de sistema recomendados no Linux** (a maioria já vem instalada nas distros modernas):
- **Interface gráfica:** WebKitGTK (`gir1.2-webkit2-4.1` no Debian/Ubuntu; `webkit2gtk4.1` no Fedora). Sem interface gráfica, use `./Stark --modo texto`.
- **Microfone e alto-falante:** PortAudio (`libportaudio2`) com PipeWire ou PulseAudio.
- **Controles de mídia e escuta do áudio do PC:** `playerctl` (play/pause, próxima e anterior) e `pipewire-pulse` ou `pulseaudio-utils` (fornecem `pactl` e `parec`, usados por `ouvir_pc`).
- **Automação, diálogos e área de transferência:** `xdotool` (em sessão X11; no Wayland o compositor bloqueia controle entre janelas), `zenity` ou `kdialog` (confirmação de exclusão), e `xclip` (X11) ou `wl-clipboard` (Wayland).
- **Bandeja no GNOME:** extensão AppIndicator instalada/ativa.

### Caminho 1C — macOS

No macOS, baixe `Stark-macOS-<versão>.dmg` nas Releases (quando disponível) ou rode pelo código-fonte (Caminho 2). Os controles de volume/mídia usam `osascript` nativo e o início automático cria um `LaunchAgent` em `~/Library/LaunchAgents/com.stark.assistant.plist`.

### Atualização automática

Ao abrir, o Stark consulta a release mais recente em [isaqueleonez/assistente-stark](https://github.com/isaqueleonez/assistente-stark/releases). Havendo versão nova, exibe o botão **Atualizar agora**, baixa o pacote correspondente ao sistema operacional, valida o **SHA-256** e aplica a atualização mantendo suas configurações intactas. Você também pode verificar manualmente ou desativar a busca automática em **Engrenagem › Sobre**.

---

### Caminho 2 — Pelo código-fonte (desenvolvedores)

**1. Confira o Python (3.12 recomendado; 3.11 a 3.13+ suportados):**

No Windows, baixe o **Windows installer (64-bit)** do Python 3.12 em [python.org](https://www.python.org/downloads/) marcando **"Add python.exe to PATH"**. No Linux/macOS, use o `python3` do sistema (em Python 3.13+, o projeto instala automaticamente o `audioop-lts`).

**2. Clone o repositório:**

```bash
git clone https://github.com/isaqueleonez/assistente-stark.git
cd assistente-stark
```

*(Se baixar o ZIP pelo GitHub, extraia e entre na pasta `assistente-stark-main` que contém o arquivo `pyproject.toml`.)*

**3. Crie e ative o ambiente virtual:**

- **Windows (PowerShell):**
  ```powershell
  python -m venv venv
  .\venv\Scripts\activate
  ```
  *(Se o PowerShell bloquear scripts, rode uma vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.)*

- **Linux / macOS:**
  ```bash
  python3 -m venv venv
  source venv/bin/activate
  ```

**4. Instale as dependências:**

```bash
pip install -r requirements.txt
# ou em modo editável:
pip install -e .
```

*(Dependências exclusivas de Windows como `pywin32`, `pyaudiowpatch` e `tzdata` têm marcadores de plataforma e são ignoradas automaticamente no Linux e macOS.)*

**5. Inicie o Stark:**

```bash
python -m stark
# ou:
stark
```

*(Para a interface leve de ilha flutuante v2, você também pode executar `python ilha_stark_v2.py`.)*

---

### Primeira abertura: o assistente de configuração

Quando nenhuma chave do Google está salva, o assistente de **6 passos** abre automaticamente:

1. **Boas-vindas:** clique em **Começar**.
2. **Sua chave do Google:** clique em **Criar minha chave grátis** (abre o Google AI Studio), gere uma *API key*, cole no campo e clique em **Testar**.
3. **Microfone:** fale para testar a barra de nível e marque **"Estou usando fone de ouvido"** se estiver usando fone.
4. **Personalizar:** informe como deseja ser chamado (opcional), ouça e escolha uma das **30 vozes** e selecione o visual.
5. **Permissões:** já vêm liberadas na primeira abertura para uso imediato. Desligue o que preferir restringir (você pode alterar depois).
6. **Tudo pronto:** clique em **Começar a usar** e diga: *"Stark, que horas são?"*

---

## A engrenagem (configurações)

O ícone de **engrenagem** no canto superior direito abre as configurações em **6 abas**:

| Aba | O que configura |
|---|---|
| **Geral** | Como ele te chama, provedor de voz (Google ou ElevenLabs), escolha entre as 30 vozes (com botão **Ouvir**), fone de ouvido, Modo YouTube e canal, **Câmera**, **Acordar com duas palmas** (e sensibilidade), **Iniciar com o sistema** e visual. |
| **Conexões** | Integração com provedores alternativos de texto (Groq, OpenRouter, Ollama local, OpenAI, Anthropic), Agenda, E-mail (IMAP), Alexa e aparelhos de rede. |
| **Permissões** | Controle granular de tudo o que o Stark pode executar no computador (liberadas por padrão na primeira abertura). |
| **Chave do Google** | Exibe apenas os últimos 4 caracteres da chave salva (`…abcd`), permite criar/colar uma chave nova e testar. |
| **Voz personalizada (ElevenLabs)** | Configura chave e voz personalizada opcional do ElevenLabs. |
| **Sobre** | Versão instalada, verificação de atualizações, link do repositório e atalhos para abrir a pasta de dados e os logs. |

Clique em **Salvar e aplicar** para aplicar as mudanças imediatamente sem fechar a janela.

---

## Permissões

Na aba **Permissões**, você define exatamente o que o assistente pode fazer. **Na primeira abertura, as permissões já vêm liberadas por padrão** (com fallback desligado se o arquivo estiver corrompido ou ilegível). Se você pedir uma ação bloqueada, ele responde: *"Essa ação está desligada nas permissões."*

| Permissão | O que libera |
|---|---|
| **Arquivos: Nenhum** | Nenhuma operação em arquivos. |
| **Arquivos: Só ler** | Procurar, listar, abrir e ler arquivos. |
| **Arquivos: Ler e gravar** | Tudo acima + criar pastas, criar `.txt`/`.md`/`.docx`, mover, renomear e copiar (nunca sobrescreve). |
| **Arquivos: Ler, gravar e excluir** | Tudo acima + enviar para a **Lixeira**, sempre exigindo sua confirmação manual em janela nativa. |
| **Abrir e fechar programas** | Listar, abrir e fechar aplicativos e controlar teclado/mouse. |
| **Abrir sites, pesquisar e YouTube** | Abrir URLs, pesquisar na web, resumir/traduzir textos e usar ferramentas de YouTube. |
| **Preparar e-mails** | Abrir rascunho pronto no programa de e-mail padrão (**nunca envia sozinho**). |
| **Outros discos** | Acessar caminhos fora da sua pasta de usuário (como discos secundários ou pendrives). |

**Sempre bloqueado (sem opção de liberar):** arquivos de credenciais (`.env`, chaves SSH/certificados), diretórios críticos do sistema operacional, raiz dos discos, pasta de instalação e configuração do próprio Stark, terminais/shells administrativos, editores de registro e compartilhamentos de rede.

> **Aviso sobre permissões liberadas por padrão:** exclusão (para a Lixeira com confirmação manual), preparo de rascunhos de e-mail e acesso a outros discos já vêm ativos no primeiro uso. Se preferir um modo mais restrito, desligue os itens desejados na aba **Permissões**.

### Como liberar as permissões manualmente

As permissões **internas do Stark** já vêm liberadas na primeira abertura, mas as permissões do **sistema operacional** precisam ser ativadas manualmente por você:

#### Windows (10 e 11)
1. **Liberar o microfone:** abra **Configurações → Privacidade e segurança → Microfone** (ou pressione `Win + R` e execute `ms-settings:privacy-microphone`).
2. Ative **Acesso ao microfone**, **Permitir que os aplicativos acessem o microfone** e **Permitir que aplicativos da área de trabalho acessem o microfone**.
3. **Escolher o microfone certo:** em **Configurações → Sistema → Som → Entrada**, selecione seu microfone principal e evite o perfil *Hands-Free* de fones Bluetooth (pode causar ruído ou falha de captura). Se a voz sair baixa, aumente o volume/ganho em **Propriedades** do microfone.
4. *(Opcional — apps como Administrador):* por segurança do Windows (UAC), um Stark comum não controla janelas abertas como Administrador. Só rode como Admin se realmente precisar controlar esse tipo de janela.

#### Linux (BigLinux, Ubuntu, Debian e derivados)
1. **Áudio e microfone:** garanta o **PortAudio** instalado junto com **PipeWire** ou **PulseAudio** e confira se o microfone não está mutado nas configurações de som (ou no `pavucontrol`).
   - **Debian / Ubuntu / Linux Mint:** `sudo apt install libportaudio2 xdotool` *(adicione `portaudio19-dev` se for compilar o `PyAudio` pelo `pip`)*.
   - **BigLinux / Arch / Manjaro:** `sudo pacman -S portaudio xdotool`
2. **Controle de janelas, teclado e mouse:** o `xdotool` precisa de sessão **X11**. No **Wayland**, o compositor bloqueia o controle entre janelas por padrão.
   - Para verificar sua sessão no terminal, rode `echo $XDG_SESSION_TYPE` (deve exibir `x11`). Se aparecer `wayland`, troque para a sessão **X11 / Xorg** na tela de login.

#### macOS
1. Abra **Ajustes do Sistema → Privacidade e Segurança**.
2. Marque o **Terminal** (ou o app **Stark**, se instalou pelo `.dmg`) nestas seções:
   - **Microfone** (captura de voz);
   - **Acessibilidade** (abrir apps, atalhos, teclado e mouse);
   - **Gravação de Tela** (se usar recursos de visão/leitura da tela).
3. Feche e abra o Stark novamente para o macOS aplicar as novas permissões.

#### Dentro do Stark (ajustar ou reativar)
- Para ligar, desligar ou reativar qualquer permissão interna do Stark depois da primeira abertura (ou caso o `preferencias.json` corrompa e volte ao modo desligado por segurança), clique na **engrenagem → Permissões**, ajuste os itens desejados e clique em **Salvar e aplicar** — a mudança vale na hora, sem reiniciar.
- **Chave da API:** cada pessoa precisa informar a própria `GEMINI_API_KEY` pelo assistente inicial ou no arquivo `.env`.

---

## Como usar

| Comando / Atalho | O que faz |
|---|---|
| Atalho **Stark** ou `python -m stark` | Abre a janela gráfica e inicia a escuta por voz. |
| `python ilha_stark_v2.py` | Abre a interface compacta em formato de ilha flutuante. |
| Duas palmas | Com **Acordar com duas palmas** ativo, restaura o Stark da bandeja já ouvindo. |
| Botão **Câmera** | Ativa/desativa a visão pela webcam com prévia na janela. |
| Botão **Microfone** / **Ctrl+M** | Muta/desmuta o microfone instantaneamente. |
| **Ctrl+T** | Ativa/desativa o Modo Tradutor. |
| `stark --modo voz` | Executa apenas no terminal em modo voz (`Ctrl+C` para sair). |
| `stark --modo texto` | Executa no terminal em modo texto (`sair` para encerrar). |
| `stark --criar-atalho` | Cria o atalho na Área de Trabalho (Windows). |
| `stark --versao` | Exibe a versão instalada. |

---

## Vozes

### As 30 vozes do Google (grátis)

Na engrenagem › **Geral**, clique em **Ouvir** para escutar uma prévia antes de escolher. As 8 vozes clássicas já acompanham arquivo de áudio no pacote; as 22 vozes adicionais são sintetizadas sob demanda com a sua chave do Google e salvas localmente.

Exemplos das vozes disponíveis:

| Voz | Estilo | Voz | Estilo |
|---|---|---|---|
| `Charon` | Masculina, grave e calma (padrão) | `Autonoe` | Feminina, brilhante |
| `Puck` | Masculina, animada | `Callirhoe` | Feminina, tranquila |
| `Kore` | Feminina, firme | `Enceladus` | Masculina, soprosa |
| `Fenrir` | Masculina, empolgada | `Gacrux` | Feminina, madura |
| `Aoede` | Feminina, leve | `Iapetus` | Masculina, clara |
| `Leda` | Feminina, jovem | `Laomedeia` | Feminina, animada |
| `Orus` | Masculina, firme | `Pulcherrima` | Feminina, confiante |
| `Zephyr` | Feminina, clara | `Sadaltager` | Masculina, culta |
| `Achernar` | Feminina, suave | `Sulafat` | Feminina, acolhedora |
| `Algenib` | Masculina, rouca | `Umbriel` | Masculina, tranquila |

*(Além de outras 10 vozes extras disponíveis diretamente na lista da engrenagem.)*

### Voz do ElevenLabs (opcional e paga)

Se você possui conta no ElevenLabs, pode configurar sua chave na aba **Voz personalizada (ElevenLabs)** com as permissões **Text to Speech** e **Voices: read** (ou colar o *Voice ID* manualmente). Em caso de falha ou falta de créditos, o Stark volta automaticamente para a voz do Google sem travar.

---

## Visuais

A janela conta com **16 visuais** desenhados em Canvas puro (sem depender de internet). Clique em **Trocar visual** no topo da janela para ver prévias animadas:

| id | Nome | Descrição |
|---|---|---|
| `galaxia` | Galáxia Neural (padrão) | Espiral de 3 braços (820 pontos) que se condensa em um cérebro com sinapses e impulsos luminosos. |
| `globo` | Globo | Esfera minimalista de partículas centralizada. |
| `cortex` | Córtex Neural | Rede de neurônios vista de cima com sinapses disparando. |
| `reator` | Reator de Plasma | Núcleo energético com anéis giratórios e descargas elétricas. |
| `holograma` | Holograma | Silhueta em fatias de ressonância com linha de varredura. |
| `mapa` | Mapa Mental | Núcleo "STARK" conectado a ramos de voz, ferramentas e arquivos. |
| `esfera` | Esfera Holográfica | Esfera dourada de meridianos com núcleo pulsante. |
| `aura` | Aura | Contorno luminoso de cabeça e ombros com núcleo dourado. |
| `cerebro` | Globo Cognitivo | Esfera de 760 pontos que alterna entre globo e cérebro com hemisférios e cerebelo. |
| `onda` | Onda Sonora | Barras de espectro espelhadas que reagem ao áudio. |
| `aurora` | Aurora | Cortinas de luz colorida fluindo sobre um céu estrelado. |
| `codigo` | Chuva de Código | Colunas de caracteres verdes em estilo Matrix suave. |
| `aneis` | Anéis de Energia | Anéis tracejados girando em sentidos opostos ao redor do núcleo. |

*(Além dos 3 visuais adicionais **Nebulosa**, **Cristal** e **Mar de Luz**, disponíveis na tela de seleção.)*

---

## Onde ficam as configurações e os logs

Os dados ficam fora da pasta do código para que você não perca nada ao atualizar:

| Arquivo | Windows | Linux | macOS |
|---|---|---|---|
| **Chaves (`.env`)** | `%APPDATA%\Stark\.env` | `~/.config/stark/.env` | `~/Library/Application Support/Stark/.env` |
| **Preferências** | `%APPDATA%\Stark\preferencias.json` | `~/.config/stark/preferencias.json` | `~/Library/Application Support/Stark/preferencias.json` |
| **Memória e localização** | `%APPDATA%\Stark\` | `~/.config/stark/` | `~/Library/Application Support/Stark/` |
| **Logs (instalado)** | `%APPDATA%\Stark\logs\stark.log` | `~/.config/stark/logs/stark.log` | `~/Library/Application Support/Stark/logs/stark.log` |
| **Logs (código-fonte)** | `logs\stark.log` (na raiz do projeto) | `logs/stark.log` | `logs/stark.log` |

---

## Avançado (variáveis de ambiente)

A prioridade de leitura segue a ordem: **Variáveis de ambiente do sistema → `.env` da pasta do projeto (apenas no Caminho 2) → `.env` da pasta do usuário → `preferencias.json` → padrão**.

| Variável | Função | Padrão |
|---|---|---|
| `GEMINI_API_KEY` | Chave da API do Google AI Studio | — |
| `JARVIS_NOME_USUARIO` | Nome pelo qual o Stark chama você | Escolha da janela |
| `JARVIS_VOZ` | Nome da voz do Google | Escolha da janela (`Charon`) |
| `JARVIS_FONE` | `sim` se estiver de fone de ouvido (permite interromper a fala) | Escolha da janela (`nao`) |
| `JARVIS_VISUAL` | Força o ID de um visual específico | Vazio (usa o escolhido na janela) |
| `JARVIS_SILENCIO_MS` | Tempo de silêncio (200 a 2000 ms) para encerrar sua fala | `500` |
| `GEMINI_LIVE_MODEL` | Modelo usado na conversa por voz em tempo real | `gemini-3.1-flash-live-preview` |
| `GEMINI_MODEL` | Modelo principal no modo texto | `gemini-3.5-flash-lite` |
| `GEMINI_MODEL_RESERVA` | Modelo reserva no modo texto (fallback em erro 5xx) | `gemini-flash-lite-latest` |
| `ELEVENLABS_API_KEY` / `ELEVENLABS_VOICE_ID` | Credenciais opcionais do ElevenLabs | Vazio |
| `ELEVENLABS_MODEL` | Modelo de síntese do ElevenLabs | `eleven_flash_v2_5` |
| `JARVIS_RESPOSTA_TIMEOUT_S` | Tempo limite (3 a 120 s) antes do aviso de rede e reconexão | `12` |
| `JARVIS_LOG_DETALHADO` | `1` registra transcrições e execução de ferramentas no log; `0` desativa | `1` no código, `0` no instalador |

### Gerar o instalador no Windows

Com Python 3.12+ e [Inno Setup 6](https://jrsoftware.org/isdl.php) instalados:

```powershell
python scripts\gerar_amostras_voz.py
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

O instalador (`packaging\stark_v2.iss`) instala em `%LOCALAPPDATA%\Programs\Stark` sem exigir privilégios de administrador e gera o arquivo `.sha256.txt` correspondente.

---

## Estrutura do projeto

```
assistente-stark/
├── ilha_stark_v2.py              # interface leve / ilha flutuante v2
├── pyproject.toml                # metadados, entry point "stark" e dependências
├── requirements.txt              # dependências com marcadores por SO e versão do Python
├── .env.example                  # modelo de configuração avançada
├── CHANGELOG.md                  # histórico de versões
├── SECURITY.md                   # política de reporte de segurança
├── src/stark/
│   ├── __main__.py               # CLI (stark / python -m stark)
│   ├── config.py                 # carregamento unificado de configurações
│   ├── armazenamento.py          # leitura/gravação atômica de chaves e pasta do usuário
│   ├── controlador.py            # ciclo de vida do assistente de voz
│   ├── verificacao.py            # validação de chaves (Google e ElevenLabs)
│   ├── microfone.py              # teste de captura de áudio
│   ├── vozes.py                  # catálogo das 30 vozes e cache de amostras
│   ├── memoria.py                # memória persistente do usuário
│   ├── localizacao.py            # detecção/cache de cidade para clima e horários
│   ├── musica_preferida.py       # integração com players e controles de mídia
│   ├── pc_audio.py               # controle de volume multiplataforma
│   ├── bandeja.py                # ícone e menu da bandeja (Windows, Linux e macOS)
│   ├── atualizacao.py            # verificação e download com checagem SHA-256
│   ├── atualizador.py            # aplicador de atualização sem corrida de arquivos
│   ├── doctor.py                 # diagnóstico de ambiente e dependências
│   ├── holo_bridge.py            # ponte de estado para interface/ilha
│   ├── render_tools.py           # suporte a renderização
│   ├── errors.py                 # tratamento amigável de erros e safe_tool
│   ├── logging_setup.py          # gravação de logs com mascaramento de segredos
│   ├── persona.py                # prompt de personalidade e regras de segurança
│   ├── avisos.py                 # reprodução de avisos offline
│   ├── os_integration/
│   │   ├── base.py               # abstrações e caminhos padrão por sistema operacional
│   │   ├── windows.py            # integração nativa Windows
│   │   ├── macos.py              # integração nativa macOS
│   │   ├── inicializacao.py      # autostart (Registro Windows, .desktop Linux, LaunchAgents macOS)
│   │   └── shortcut.py           # criação de atalhos
│   ├── skills/
│   │   └── ouvir_pc.py           # captura do áudio interno do sistema (Windows e Linux)
│   ├── ui/
│   │   ├── orb_window.py         # janela principal (pywebview)
│   │   ├── orb.html              # interface HTML/CSS/JS
│   │   ├── api_config.py         # ponte segura entre janela e Python
│   │   ├── preferencias.py       # persistência de preferências visuais e de voz
│   │   └── visuais/              # renderizadores Canvas dos visuais
│   ├── tools/                    # lista fechada das 220 ferramentas
│   │   ├── __init__.py           # ToolRegistry
│   │   ├── permissoes.py         # matriz de permissões
│   │   ├── security.py           # PathGuard e bloqueios de segurança
│   │   ├── system_tools.py       # data e hora
│   │   ├── app_tools.py          # gerenciamento de aplicativos
│   │   ├── web_tools.py          # navegador e buscas
│   │   ├── internet_tools.py     # clima, notícias, câmbio e serviços online
│   │   ├── novidades_tools.py    # utilidades, rotinas e diagnóstico
│   │   ├── file_tools.py         # manipulação segura de arquivos e leitura de documentos
│   │   └── office_tools.py       # preparação de rascunhos de e-mail
│   └── assistants/
│       ├── observer.py           # eventos de estado para a UI
│       ├── voice_output.py       # saída de voz (Google / ElevenLabs)
│       ├── elevenlabs_voice.py   # cliente ElevenLabs
│       ├── audio.py              # stream de microfone e alto-falante
│       ├── live_assistant.py     # assistente de voz em tempo real (Gemini Live)
│       └── text_assistant.py     # assistente em modo texto
├── packaging/                    # empacotamento (stark_v2.iss, build.ps1, specs)
├── scripts/                      # geradores de amostras, avisos e ícone
├── examples/                     # exemplos didáticos
├── tests/                        # suíte de testes (pytest)
└── docs/                         # documentação, guia e curso interativo
```

---

## Créditos e licença

"Stark" é apenas um apelido. Este projeto **não é afiliado à Marvel, à Disney nem ao Google**.

Distribuído sob a licença **[MIT](LICENSE)** — livre para usar, estudar, modificar e distribuir, mantendo o aviso de copyright original.
