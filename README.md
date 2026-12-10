# PDF Flow — Editor e Assinador de PDF 100% Local

[![Baixar para Windows](https://img.shields.io/badge/%E2%AC%87%EF%B8%8F%20BAIXAR%20PARA%20WINDOWS%20(.EXE)-Instalador%20Pronto%20v1.2.6-2ea44f?style=for-the-badge&logo=windows)](https://github.com/jhonylira/PDF_FLOW-/releases/latest/download/PDFFlow_Setup_v1.2.6.exe)

![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green)
![Versão](https://img.shields.io/badge/vers%C3%A3o-1.2.6-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Windows%2010%2F11-0078D6)
![Privacidade](https://img.shields.io/badge/processamento-100%25%20offline%20(LGPD)-emerald)

> ### 📥 Link Direto para Baixar e Instalar no PC (Sem precisar de Python):
> 👉 **[Clique aqui para baixar `PDFFlow_Setup_v1.2.6.exe` (Download Direto)](https://github.com/jhonylira/PDF_FLOW-/releases/latest/download/PDFFlow_Setup_v1.2.6.exe)** *(ou acesse a [página de Releases](https://github.com/jhonylira/PDF_FLOW-/releases/latest))*

O **PDF Flow** é uma aplicação desktop gratuita e de código aberto (Licença MIT) para edição, otimização, conversão e **assinatura digital ICP-Brasil (PAdES)** de documentos PDF e pranchas técnicas de arquitetura e engenharia (A4 até A0).

Todo o processamento roda **100% localmente** na sua máquina (`127.0.0.1`). Nenhum arquivo, senha ou chave criptográfica é enviado para servidores externos — garantindo conformidade total com a **LGPD** e sigilo profissional.

---

## ✨ 16 Ferramentas Integradas

### 🗂️ Organizar PDF
1. **Juntar PDF** — Combina múltiplos arquivos PDF na ordem desejada.
2. **Dividir PDF** — Separa por intervalos personalizados (`1-3, 4-6`) ou a cada `N` páginas.
3. **Dividir por Tamanho** — Fatia automaticamente PDFs grandes em partes limitadas (ex.: `20 MB`, `25 MB`, `30 MB`) ideais para sistemas públicos e prefeituras.
4. **Remover páginas** — Exclui páginas específicas ou intervalos mantendo o restante intacto.
5. **Extrair páginas** — Gera um novo PDF contendo apenas as páginas selecionadas.
6. **Organizar PDF** — Reordena páginas visualmente com miniaturas (arrastar e soltar).
7. **Girar páginas** — Rotaciona páginas específicas ou o documento inteiro (`90°`, `180°`, `270°`).

### ⚡ Otimizar PDF
8. **Comprimir PDF** — Redução inteligente com análise prévia, streaming de progresso em tempo real, meta em MB, escala de cinza e suporte automático ao **Ghostscript** quando instalado.
9. **Reparar PDF** — Reconstrói tabelas `xref` e recupera documentos PDF corrompidos.
10. **OCR PDF** — Torna PDFs escaneados pesquisáveis e selecionáveis (integração automática com **Tesseract OCR**).

### 🔄 Converter PDF
11. **PDF → Imagens** — Exporta páginas em alta resolução (`JPG` ou `PNG`) compactadas em `.zip`.
12. **PDF → Word** — Converte PDFs em documentos editáveis `.docx`.

### 🔐 Segurança e Assinatura Digital
13. **Adicionar senha** — Criptografia **AES-256** para proteger a abertura do PDF.
14. **Remover senha** — Desbloqueia PDFs mediante a senha original.
15. **Marca d'água** — Insere texto diagonal ou horizontal centralizado com controle de tamanho e opacidade em todas as páginas.
16. **Assinar digitalmente (ICP-Brasil / PAdES)** — Assinatura criptográfica reconhecida pelo Adobe Acrobat Reader e validadores oficiais:
    - **Certificados do Windows (A1 e A3 / Token / Smartcard via Windows CNG/CAPI)** — assina sem exportar a chave privada, acionando o PIN nativo do Windows quando necessário.
    - **Arquivo `.pfx` / `.p12` (A1)** — suporte direto com leitura prévia do titular, emissor e validade.
    - **Assinatura em lote nas páginas** — alterne com um clique entre **"Página atual"** e **"Todas as páginas"** (gera 1 assinatura criptográfica PAdES cobrindo todo o documento com carimbo visual bloqueado e sem bordas em todas as páginas).
    - **Modo Prancha CAD (A1/A0)** — zoom de **100% a 800%** ancorado no cursor (`Scroll`), panorâmica (`Espaço + arrastar` ou botão do meio), redimensionamento pelos 4 cantos até `0.6%` da folha para selos/carimbos técnicos, e **preview WYSIWYG em tempo real** do texto do certificado sem borda preta no PDF final.
    - **Carimbo do tempo (TSA)** opcional.

---

## 📦 Instalação Rápida (Usuário Final — Windows)

Se você deseja apenas instalar e usar o programa pronto no Windows (sem precisar instalar Python):

1. Baixe o instalador `PDFFlow_Setup_v1.2.6.exe` na aba **Releases** do repositório (ou gere-o localmente com `build.bat`).
2. Execute o instalador e conclua os passos.
3. Abra o **PDF Flow** pelo Menu Iniciar ou Área de Trabalho — o ícone ficará ativo na bandeja do sistema (relógio do Windows) e a interface abrirá em `http://127.0.0.1:8000`.

> **Nota sobre o Windows SmartScreen:** Como o projeto é gratuito e distribuído sem certificado comercial EV de código executável, o Windows pode exibir *"O Windows protegeu o seu PC"* na primeira execução. Clique em **Mais informações** → **Executar assim mesmo**. Todo o código-fonte é aberto e auditável neste repositório.

---

## 🛠️ Executando a partir do Código-Fonte (Desenvolvedores)

### Pré-requisitos
- **Windows 10 ou 11 (64-bit)** (necessário para integração nativa com certificados do Windows via `ncrypt`/`crypt32`; demais ferramentas funcionam em qualquer SO com Python).
- **Python 3.11+** instalado e adicionado ao `PATH`.

### Passo a passo
```bat
git clone https://github.com/jhonylira/PDF_FLOW-.git
cd PDF_FLOW-

:: 1. Cria o ambiente virtual (venv) e instala as dependências
instalar.bat

:: 2. Inicia o servidor local em http://127.0.0.1:8000
start.bat
```

### Dependências Opcionais do Sistema
- **Ghostscript** (`gswin64c.exe` / `gswin32c.exe`): detectado automaticamente pelo módulo **Comprimir PDF** para recompressão avançada de imagens e fontes.
- **Tesseract OCR** (`C:\Program Files\Tesseract-OCR\tesseract.exe`): detectado automaticamente pelo módulo **OCR PDF** (instale com os pacotes de idioma `por` e `eng`).

---

## 🧪 Suíte de Testes Automatizados (100% Cobertura)

O projeto conta com uma suíte completa de diagnóstico que valida todas as **16 ferramentas**, os endpoints HTTP do FastAPI, assinaturas criptográficas PAdES (`pyHanko`), limites de segurança e a interface web via Chrome Headless:

```bat
.\venv\Scripts\python.exe tests\test_diagnostics.py
```

---

## 🏗️ Como Compilar o Executável e o Instalador Windows

Para gerar o executável standalone (`PyInstaller`) e o instalador (`Inno Setup 6`):

1. Certifique-se de ter o [Inno Setup 6](https://jrsoftware.org/isdl.php) instalado.
2. Execute na raiz do projeto:
   ```bat
   build.bat
   ```
3. O instalador final será gerado em `dist\PDFFlow_Setup_v1.2.6.exe`.

---

## 🗂️ Arquitetura do Projeto

```text
PDF_FLOW-/
├── app_launcher.py        # Launcher desktop (bandeja do Windows / pystray + servidor local)
├── backend/
│   ├── main.py            # API FastAPI (16 ferramentas, PAdES pyHanko, Ghostscript, OCR)
│   └── winsign.py         # Bridge ctypes Win32 Crypt32 / CNG NCrypt para certificados A1/A3
├── frontend/
│   ├── index.html         # Interface single-page responsiva
│   ├── style.css          # Design system dark/moderno
│   └── app.js             # Lógica de UI, drag & drop, zoom/pan CAD e preview WYSIWYG
├── installer/
│   └── installer.iss      # Script do instalador Inno Setup 6
├── tests/
│   └── test_diagnostics.py# Suíte completa de testes automatizados (API + Criptografia + UI)
├── pdf_flow.spec          # Especificação de empacotamento PyInstaller
├── requirements.txt       # Dependências Python fixadas
├── instalar.bat           # Setup automático do ambiente Python
├── start.bat              # Inicialização rápida em modo desenvolvimento
├── build.bat              # Pipeline de build (PyInstaller + Inno Setup)
└── LICENSE                # Licença MIT
```

---

## 📄 Licença e Autor

Distribuído gratuitamente sob a **[Licença MIT](LICENSE)** — livre para baixar, usar (inclusive comercialmente), estudar, modificar e redistribuir.

Idealizado e desenvolvido por **Arquiteto J.M.C.L (Jhony Lira)**.
