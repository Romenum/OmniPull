# OmniPull — Downloader Universal para Android & Web

Aplicativo downloader universal capaz de baixar vídeos, imagens, GIFs e áudio de redes sociais e de qualquer página da internet com detecção automática de fonte, escolha de qualidade e download individual ou em lote (ZIP).

---

## O que foi construído

### Backend (`backend/`) — Python + FastAPI + yt-dlp
- **Detecção automática de fonte** com favicon, cor da marca e ícone personalizado.
- **Plataformas principais:** Instagram, TikTok (**sem marca d'água** via TikWM + fallback `yt-dlp`, incluindo slideshows de fotos!), Facebook, X / Twitter, Threads, Pinterest, Reddit, VSCO, VK.
- **Plataformas extras:** YouTube / Shorts, Bluesky, Tumblr, Mastodon, Imgur, Vimeo, Dailymotion, Streamable, Kwai, Twitch Clips e canais/posts públicos do Telegram.
- **Futuras (mapeadas para expansão):** Flickr, 500px, Behance, DeviantArt e ArtStation.
- **Rastreador genérico de páginas web:** coleta `<img>`, `srcset`, `data-src`, `<picture>`, OpenGraph/Twitter meta tags, `<video>`, `<source>`, links diretos de mídia, CSS `background-image` e JSON-LD.
- **Nomenclatura inteligente:**
  - Redes sociais: `@usuario_titulo_qualidade.ext`
  - Páginas da web: `nome-do-site_titulo-da-pagina_01.ext`
  - Pacote em lote: `origem_titulo_N-itens.zip`
- **Proxy interno de prévia (`/api/proxy`)** para evitar bloqueios de CORS/hotlink.
- **Extração de áudio:** MP3 320 kbps (com FFmpeg) e M4A/stream direto.

### Frontend & Android (`frontend/`) — React + Vite + Tailwind + Capacitor
- Interface moderna mobile-first com **tema escuro por padrão** e alternância para **tema claro**.
- **Detecção da área de transferência** com sugestão de colagem rápida.
- **Seletor de qualidades** (sempre destacando a maior qualidade disponível).
- **Tela dedicada de escolha manual ou em lote** com filtros por tipo (`Todas`, `Vídeos`, `Imagens`, `GIFs`), filtro mínimo de tamanho para páginas web, prévia ampliada e escolha entre **Salvar individuais** ou **Baixar ZIP**.
- **Histórico local** pesquisável com miniatura, origem e botão de baixar novamente.
- **Integração com o menu "Compartilhar" do Android (`ACTION_SEND`)** via `scripts/patch_android.py`.

---

## Como testar localmente no PC

### Jeito fácil (Windows)
Clique duas vezes em **`start-dev.bat`**. Ele sobe o backend (`:8000`) e o frontend (`:5173`) e abre o navegador automaticamente.

### Manual (dois terminais)
```powershell
# Terminal 1 — Backend
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend
npm run dev
```
Acesse **`http://localhost:5173`**.

> **Dica (Full HD / 4K e MP3 no PC):**  
> Para mesclar vídeo + áudio em resoluções como 1080p/4K no YouTube/Reddit e converter áudios para MP3, instale o **FFmpeg** no Windows:
> ```powershell
> winget install Gyan.FFmpeg
> ```
> Reinicie o terminal do backend após instalar. O app mostrará **FFmpeg: Instalado** na aba **Ajustes**.

---

## Como gerar o APK instalável (sem instalar Android Studio!)

O projeto já está configurado com **GitHub Actions** (`.github/workflows/build-android-apk.yml`):

1. Crie um repositório no seu GitHub e envie este projeto (`git init`, `git add .`, `git commit`, `git push`).
2. Abra a aba **Actions** do repositório no GitHub.
3. Clique em **Build Android APK** → **Run workflow** (ele também roda automaticamente a cada `push` na `main`).
4. Ao finalizar (cerca de 3–5 minutos), baixe o artifact **`OmniPull-Android-APK`**.
5. Extraia o arquivo `app-debug.apk`, envie para o seu celular Android e instale!

---

## Como conectar o APK ao servidor Python

Na aba **Ajustes** do aplicativo no celular:
- **Mesmo Wi-Fi (PC ligado):** informe o IP local mostrado pelo backend (ex.: `http://192.168.1.15:8000`) e toque em **Testar**.
- **Fora de casa (sem PC ligado):** suba a pasta `backend/` gratuitamente em um serviço Docker como **Render** (já há um `backend/Dockerfile` e `backend/render.yaml` prontos!) ou **Railway**, e cole a URL HTTPS no app.

---

## Notas sobre contas privadas e limitações
- Esta v1 funciona **sem login/autenticação**, focando em conteúdos públicos.
- Posts privados do Instagram/Facebook/Threads/VK ou conteúdos com restrição de idade/login podem retornar aviso de indisponibilidade.
- No Android, arquivos baixados são salvos em **`Documentos/OmniPull/`** (compatível com Scoped Storage do Android 10+).
