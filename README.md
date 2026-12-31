# Tessericon

[![Teste offline](https://github.com/thatsverygood/Tessericon/actions/workflows/test.yml/badge.svg)](https://github.com/thatsverygood/Tessericon/actions/workflows/test.yml)

Tessericon urmărește concertele din Chișinău pe iTicket, LiveTickets, Afisha, Mticket, Fest, Cultural, Tynda Music și BN Team Orchestra. Unește anunțurile pentru aceeași reprezentație și trimite noutățile într-un chat privat Telegram.

**Monitorizarea programată este oprită implicit.** Rularea manuală standard este o simulare fără acces la secretele Telegram și fără modificări în Git.

## Cum pornești monitorizarea

1. Editează [config/watchlist.yaml](config/watchlist.yaml) dacă vrei alte preferințe. Tot conținutul repository-ului și rezumatele Actions sunt publice.
2. Deschide [Monitor → Run workflow](https://github.com/thatsverygood/Tessericon/actions/workflows/monitor.yml). Selectează ramura implicită, `dry_run` și `all`. Verifică tabelul din sumar. Pentru depanare poți alege o singură sursă.
3. Creează un bot dedicat cu [BotFather](https://t.me/BotFather) prin `/newbot` și pornește conversația cu el. Obține ID-ul numeric al chatului privat. În **Settings → Secrets and variables → Actions → Secrets** adaugă manual `TELEGRAM_BOT_TOKEN` și `TELEGRAM_CHAT_ID`. Nu le introduce în fișiere, URL-uri de browser sau parametri de rulare.
4. Rulează `test_telegram` cu `all` și confirmă primirea mesajului. Această probă nu modifică inventarul.
5. Rulează o singură dată `bootstrap` cu `all`. Implicit se trimite un rezumat, iar inventarul inițial se salvează în [state/seen_events.json](state/seen_events.json). Asigură-te că regulile ramurii permit scrierea stării prin `GITHUB_TOKEN`. Un refuz de push după livrare poate produce duplicate.
6. Pentru activare setează **Variables → MONITOR_ENABLED** la șirul `true`. Rulează `live` și verifică apoi prima execuție programată. Pentru pauză revino la `false`. Păstrează fișierul de stare.

| Mod | Acțiune | Secrete Telegram | Scriere în Git |
|---|---|---|---|
| `dry_run` | Colectează și calculează diferențele | Nu | Nu |
| `test_telegram` | Trimite o probă | Da | Nu |
| `bootstrap` | Stabilește inventarul inițial | Da | Doar la schimbări |
| `live` | Verifică și notifică, dacă monitorizarea este activă | Da | Doar la schimbări |

Programarea `0 */3 * * *` folosește UTC. Orele concertelor și pragul rezumatului de duminică folosesc `Europe/Chisinau`. GitHub poate [întârzia sau omite rulări](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). La 30 de zile se înregistrează întreținerea inventarului. Verifică periodic dacă workflow-ul rămâne activ, mai ales în perioadele de pauză. Dacă lipsește rezumatul, verifică Actions și, la nevoie, **Enable workflow**.

## Filtre

- `watchlist` caută expresii în titlu, artist, organizator și informațiile de program disponibile. Se pot adăuga grupuri de variante RO, EN și RU. Modificările de preferințe se fac în YAML.
- `all_concerts` acceptă concertele locale indiferent de cuvintele urmărite. Exemplu pentru o singură sursă, `fest: {enabled: true, mode: all_concerts, exclude_keywords: [copii]}`. Excluderile globale au prioritate. `enabled: false` oprește sursa.
- `first_run: baseline` evită mesajele istorice. `notify_existing` trimite și inventarul inițial. [Aliasurile](config/aliases.yaml) identifică săli, programe și artiști. „Moldova” singură nu confirmă orașul.
- Linkurile de sesiune, data, ora, sala, programul și artistul determină identitatea. Două reprezentații la ore diferite rămân distincte. Verifică numărul de candidați ambigui în sumar. Datele fără an rămân neconfirmate. O dispariție nu anulează concertul.
- Un vânzător poate epuiza biletele înaintea celorlalți. Reducerile se compară numai între prețuri disponibile cu monedă și categorie compatibile.

## Cum funcționează

[Adaptoarele](src/tessericon/adapters) citesc paginile publice prin HTTP, microdate, JSON-LD, sitemap și date incluse în HTML. Chromium este rezervat paginării dinamice și situațiilor în care HTML-ul este incomplet. Cererile respectă limite de timp și de frecvență. Un refuz, un CAPTCHA sau un catalog deteriorat sunt semnalate. Acoperirea este limitată de paginile accesibile, datele publicate și bugetul de colectare. La verificarea inițială pe GitHub Actions, LiveTickets și Mticket au răspuns cu HTTP 403. Mticket a fost accesibil local. Un cod 403 oprește cererile pe domeniul respectiv până la următorul ciclu. Nu încercăm să ocolim protecția.

`ok` și `empty_valid` sunt verificări reușite. `partial` indică o acoperire incompletă, `failed` o verificare nereușită. După trei eșecuri consecutive se trimite cel mult o alertă pe sursă în 24 de ore. O sursă dezactivată nu intră în calcul. Sumarul Actions prezintă rezultatele individuale inclusiv când jobul general reușește.

[Workflow-ul](.github/workflows/monitor.yml) separă colectarea de publicare. Transferul între joburi conține date publice validate, cu retenție de o zi. Numai pasul Telegram din jobul de publicare primește secretele. Livrarea folosește text simplu și butoane HTTPS. Confirmările intră în `delivery_receipts`. Mesajele refuzate rămân în `outbox` pentru reluare, iar jobul eșuează vizibil.

**Un singur commit condiționat la final.** Dacă Telegram a primit mesajul, dar răspunsul s-a pierdut ori procesul s-a oprit înainte de push, o reluare poate genera un duplicat. În cazul unei erori Git verifică mesajele și ultimul commit înainte de reluare. Nu reseta starea. Un JSON corupt blochează publicarea. Restaurează ultima versiune validă din Git, apoi rulează o simulare.

## Dezvoltare și teste

Python 3.11+ cu un mediu virtual activ. În PowerShell, din rădăcina proiectului, rulează

```powershell
python -m pip install --require-hashes -r requirements-dev.lock
$env:PYTHONPATH = "src"
python -m pytest -q
ruff check src tests
ruff format --check src tests
python -m tessericon --dry-run --fixtures
```

În Bash folosește `export PYTHONPATH=src`. Testele offline folosesc date sintetice și o copie de referință a preferințelor, astfel încât editarea listei de producție să rămână independentă. Pentru verificări live explicite, după instalarea Chromium, rulează

```text
python -m playwright install --only-shell chromium
python -m tessericon --dry-run --source all
python -m pytest -q -m live
```

Ultima comandă cere succes pentru fiecare sursă, inclusiv cele care pot bloca accesul. Aceste probe sunt separate de testele offline. `--no-browser` este util pentru diagnosticarea extracției statice. Comenzile de simulare nu trimit notificări. Nu salva secrete în mediul local al proiectului.
