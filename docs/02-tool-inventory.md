# 02 — Tool Inventory & Integration Map

The point of MERIDIAN is this document. Every capability is delivered by an existing
project unless it is one of the seven things we build. Nothing here is aspirational:
each row names a real project, its license, and the exact seam by which MERIDIAN talks
to it.

**Disposition legend:** `Adopt` run as-is · `Wrap` subprocess adapter · `Glue` HTTP/API
client · `Fork` patch upstream (avoid) · `Build` ours (only the seven seams).

**Phase legend** matches `04-delivery-plan.md`: P1 spine · P2 adapters · P3 UI ·
P4 graph · P5 DLS/Tor · P6 workflows · P7 reporting · P8 hardening.

---

## 0. The from-scratch budget (what we actually write)

| Component | Why nobody else can supply it |
|---|---|
| Tool contract + registry (`ToolManifest`, adapter SDK) | No universal OSINT tool contract exists; every project invents its own. |
| Canonical entity schema + normalizer | Cross-tool normalization is the product. |
| Provenance & taint ledger | Existing tools record *data*, not *lineage + legality*. |
| Entity resolution policy + human queue | Correctness hinges on not auto-merging people. |
| OPA policy bundle | The legal boundary is specific to this use case. |
| Orchestrator/plays | Glue between heterogeneous tools; Temporal is overkill. |
| Console (UI shell) | Reuse ARTEX patterns; domain is ours. |

Search router is a thin `Build` on top of Adopt backends (ripgrep, DuckDB, Meili).

---

## 1. Substrate (Adopt)

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| PostgreSQL 18 | PostgreSQL | Adopt | native/container | System of record. Already installed 18.6. |
| Meilisearch | MIT | Adopt | HTTP | Optional index; ~100 MB. Falls back to PG FTS. |
| Redis 8 | AGPL-3.0 / RSALv2 / SSPL tri-license | Adopt | TCP | Queues, rate buckets. `Valkey` (BSD) is a drop-in if license matters. |
| OPA (`opa`) | Apache-2.0 | Adopt | static binary + `opa eval` | Single ~60 MB binary, no Go needed. |
| Tor | BSD-3 | Adopt | SOCKS5 :9052 (host) | Default egress, isolated. Container listens 9050 internally. |
| `torsocks` | GPL-2.0 | Adopt/Glue | wrapper | For CLI tools that must egress via Tor. |
| restic | BSD-2 | Adopt | CLI | 3-2-1 backups, encrypted, dedup. |
| Docker / Compose | Apache-2.0 | Adopt | — | Lite stack, memory-capped. |

---

## 2. Leak-site / breach / ransomware intelligence (Tier A/B)

| Source / Tool | License | Disposition | Seam | Tier | Notes |
|---|---|---|---|---|---|
| ransomware.live API | public data | Glue | `GET /recentvictims`, `/groups`, `/group/{g}` | A | Working adapter ships in `packages/adapters/ransomware_live.py`. |
| ransomlook.io API | public data | Glue | `/api/groups`, `/api/group/{g}`, `/api/recent` | A | Second independent aggregator; cross-check claims. |
| ransomwatch (joshhighet) | public data (repo) | Glue | git pull + parse `posts.json`, `groups.json` | A | Best for historical backfill; no rate limit. |
| Ahmia (via Tor) | public data | Glue | `ahmia.fi` onion index API over Tor | B | Discovery only; metadata. |
| Leak-site `.onion` index pages | — | Build (fetcher) | Tor-only HTTP client, metadata extraction | B | **Metadata only**: group, victim, date, sector, country, file-tree *names*, wallets, contacts. Never payloads. |
| HaveIBeenPwned API | commercial key | Glue | `/breachedaccount`, `/breach/{name}` | A | Optional; paid key. Useful for breach *catalog*, not dumps. |
| Hudson Rock (Cavalier) | free API | Glue | `cavalier.hudsonrock.com/api/json/v2/osint-tools` | A | Infostealer exposure by email/domain. Free tier. |
| Intelligence X / DeHashed / LeakCheck | commercial | Glue (optional) | REST | A/B | Only if the client has a license; never scrape around paywalls. |
| psbdmp.ws | public | Glue | paste search API | B | Paste monitoring; metadata + text, not breach payloads. |
| Breach forum mirrors | — | Glue | Tor, metadata only | B | Group/user/thread *titles* and dates; no attachment fetch. |
| ID Ransomware | public | Glue | upload/hash lookup API | A | Ransomware identification from a note/sample hash. |

**Enforced refusal (fetch-side):** victim data archives, credential dumps, "sample
files" from leak sites, any `.zip/.7z/.rar/.sql/.csv` payload offered as a victim
download. Denied in Rego (`payload_extension_forbidden`) and blocked by the
fetcher's content-type/size/extension gate. The DB no longer refuses `taint='C'`
— a credential *finding* a tool reports is stored under C — but nothing above is
ever downloaded to produce one.

---

## 3. Identity & account enumeration

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| sherlock | MIT | Wrap CLI | `sherlock <user> --json` | Username across 400+ sites. Rate-limit; site ToS. |
| maigret | MIT | Wrap CLI | `maigret <user> --json ndjson` | Richer than sherlock; reports IDs, bios. |
| WhatsMyName | DB (CC) | Glue | JSON dataset + own checker | Keep the dataset current; sherlock/maigret consume it. |
| holehe | GPL-3.0 | Wrap CLI | `holehe <email> --only-used --no-color` | Email → registered services. |
| blackbird | MIT (check) | Wrap CLI | `blackbird -u <user>` | Optional; overlaps maigret. |
| h8mail | MIT | Wrap CLI | `h8mail -t <email> -j out.json` | Email breach correlation; uses HIBP etc. |
| GHunt | AGPL-3.0 | Wrap (opt-in) | Python lib + cookies | Google account OSINT. AGPL: isolate, don't link. Requires operator's own session — treat as sensitive. |
| Epieos / similar | web only | **Manual** | no integration | Manual-assisted; record URL + screenshot as evidence. |
| `phonenumbers` | Apache-2.0 | Build (lib) | Python import | E.164 normalization, carrier/region. |
| `email-validator` + `dnspython` | CC0 / ISC | Build (lib) | Python import | Syntax + MX/SPF/DMARC existence. |

---

## 4. Domain, network & infrastructure

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| subfinder | MIT | Wrap CLI | `subfinder -d <d> -json -silent` | Passive subdomains. Prebuilt binary. |
| amass | Apache-2.0 | Wrap CLI (passive) | `amass enum -passive -d <d> -json` | Heavy; passive mode only in lite. |
| dnsx | MIT | Wrap CLI | `dnsx -json -silent` | Resolve/validate. |
| httpx (ProjectDiscovery) | MIT | Wrap CLI | `httpx -json -silent` | Live host probing, tech detect. |
| naabu | MIT | Wrap CLI | `naabu -json` | Optional port scan — **only** on authorized targets. Policy-gated. |
| dnstwist | GPL-3.0 | Wrap CLI | `dnstwist --json <domain>` | Typosquats / lookalikes. |
| crt.sh | public | Glue | `?q=%25.<domain>&output=json` | Certificate transparency → subdomains. |
| urlscan.io | API ToS | Glue | `/api/v1/search` | Screenshots + DOM; free tier key. |
| Shodan | commercial (free tier) | Glue (optional) | `/shodan/host/{ip}` | Only with operator's key. |
| Censys | commercial | Glue (optional) | `/v2/hosts` | Same. |
| `waybackurls` / `gau` | MIT | Wrap CLI | stdout NDJSON | Historical URLs. |
| theHarvester | GPL-2.0 | Wrap CLI | `theHarvester -d <d> -b all -f out` | Emails, hosts, employees. |
| SpiderFoot | MIT | Adopt (service) | REST + CLI, SQLite backend | 200+ modules. High RAM if all on — run on demand. |
| whois (`python-whois`) | MIT | Build (lib) | import | Registration facts. |
| `tldextract` | BSD-3 | Build (lib) | import | Registrable-domain normalization. |

---

## 5. Web capture, archiving & monitoring

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| ArchiveBox | MIT | Adopt (service) | CLI `archivebox add`, filesystem, admin | Snapshots, WARC, readability, media. The right tool; don't rebuild it. |
| SingleFile CLI | MIT | Wrap CLI | `singlefile <url>` (Node) | Self-contained HTML, one command. |
| monolith | MIT | Wrap CLI | `monolith <url> -o out.html` | Whole page incl. assets in one file. |
| wget (WARC) | GPL-3.0 | Wrap CLI | `wget --warc-file` | For link-preserving crawls. |
| Playwright | Apache-2.0 | Build (lib) | Python | Capture JS-rendered pages, screenshots, PDFs. |
| pywb | GPL-3.0 | Adopt (full profile) | service | Replay archives in-browser. |
| changedetection.io | Apache-2.0 | Adopt (service) | REST API | Monitor pages for changes → webhook → MERIDIAN alert. |
| Miniflux | Apache-2.0 | Adopt (optional) | REST | RSS for group blogs, news, victim disclosures. |
| RSS-Bridge | AGPL-3.0 | Adopt (optional) | service | Turn non-RSS sites into feeds for Miniflux. |

`changedetection.io` is the correct answer to "tell me when this page changes" and
saves us from writing a diff engine.

---

## 6. Social, media & content harvesting

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| yt-dlp | Unlicense | Wrap CLI | `yt-dlp -J` / download | Video/audio + metadata from 1000+ sites. |
| gallery-dl | GPL-2.0 | Wrap CLI | `gallery-dl -j` | Image galleries. |
| instaloader | MIT | Wrap CLI | `instaloader --json` | Instagram; respect ToS + rate. |
| twscrape | MIT | Wrap CLI/lib | Python | X/Twitter via authenticated session; optional, ToS-sensitive. |
| `faster-whisper` | MIT | Build (lib) | Python | Transcribe audio/video for search + evidence. |
| `opencv-python-headless` | Apache-2.0 | Build (lib) | Python | Frame extraction, image forensics. |
| `Pillow` | HPND | Build (lib) | Python | Image handling, EXIF bridge. |

---

## 7. Documents, media & forensics (light)

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| exiftool | Perl Artistic / GPL | Wrap CLI | `exiftool -json` | Metadata for every file type. First stop always. |
| tesseract + pytesseract | Apache-2.0 | Wrap/import | `tesseract img - -l eng tsv` | OCR. |
| zbar (`pyzbar`) | LGPL-2.1 | Build (lib) | import | Barcodes/QR (quishing, crypto addresses). |
| poppler-utils (`pdftotext`, `pdfimages`) | GPL-2.0 | Wrap CLI | CLI | PDF text/images. |
| oletools (`olevba`, `oleid`) | BSD-2 | Build (lib) | import | Office macro triage. |
| pdfid / pdf-parser | Public domain / GPL | Wrap CLI | CLI | Malicious PDF triage. |
| binwalk | MIT | Wrap CLI | `binwalk -e` | Firmware/embedded extraction. |
| foremost | GPL-2.0 | Wrap CLI | CLI | File carving. |
| sleuthkit | CPL / IPL | Wrap CLI (optional) | CLI | Disk forensics; heavy, on-demand. |
| ffmpeg | LGPL/GPL | Wrap CLI | CLI | Transcode, frames, audio. |
| pandoc | GPL-2.0 | Wrap CLI | CLI | Any-format → text/HTML/DOCX. |
| Typst | Apache-2.0 | Wrap CLI | CLI | Fast, modern PDF report rendering. |
| WeasyPrint | BSD-3 | Build (lib) | import | HTML→PDF fallback. |
| `python-docx` | MIT | Build (lib) | import | DOCX report assembly. |
| `bagit` (bagit-python) | MIT | Build (lib) | import | Chain-of-custody export. |

---

## 8. Data wrangling & search backends

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| ripgrep | MIT | Wrap CLI | `rg --json` | Search inside captured files. The DataTool core. |
| ugrep | BSD-3 | Wrap CLI (optional) | CLI | Faster/interactive alternative. |
| DuckDB | MIT | Build (lib) | Python import | SQL over CSV/Parquet/JSON evidence. |
| Datasette | Apache-2.0 | Adopt (service) | HTTP + SQLite | Ad-hoc SQL browsing over evidence DBs. **Adopt this; never build a query UI.** |
| sqlite3 | Public domain | Build (lib) | import | Local per-case DBs, browser artifact parsing. |
| jq / yq | MIT / MIT | Wrap CLI | CLI | Transform in pipelines. |
| Miller (`mlr`) | BSD-2 | Wrap CLI | CLI | CSV/JSON/TSV joins. |
| csvkit | MIT | Wrap CLI | CLI | CSV inspection. |
| Meilisearch | MIT | Adopt | HTTP | Primary full-text index. |
| `pgvector` | PostgreSQL | Adopt (optional) | extension | Embeddings if semantic recall is needed. |

**Bazzell's search-routing pattern** maps directly: `entity_key` (structured) →
Meili (ranked text) → ripgrep (raw regex over CAS) → DuckDB/Datasette (SQL). One input,
four engines, chosen by intent. We build only the router.

---

## 9. Graph & link analysis

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| Cytoscape.js | MIT | Build (UI lib) | Next.js client | Interactive canvas, layouts, path highlight. |
| `graphology` | MIT | Build (UI lib) | JS | Graph algorithms in the browser. |
| networkx | BSD-3 | Build (lib) | Python | Centrality, communities, pathfinding server-side. |
| Neo4j | GPL-3.0 (Community) | Adopt (full profile) | Bolt | Only if graphs outgrow PG CTEs. |
| Gephi | GPL-3.0 | Adopt (export) | `.gexf` export | Analyst's desktop graph tool; we feed it. |
| Maltego CE | proprietary free tier | Adopt (export/import) | CSV/GEXF | Export; never make it the system of record. |

---

## 10. Crypto / financial tracing

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| Blockchair API | free tier | Glue | `/dashboards/address/{addr}` | Multi-chain. |
| blockchain.com API | public | Glue | `/rawaddr/{addr}` | BTC. |
| Etherscan API | free tier key | Glue | `/api?module=account` | ETH + tokens. |
| `bitcoinlib` | LGPL-3.0 | Build (lib) (optional) | import | Address validation/derivation. |
| Chainalysis / TRM | commercial | **not integrated** | — | Out of scope; cite their public attributions manually if licensed. |

Wallet addresses from leak sites are Tier B metadata and are exactly the kind of thing
worth tracking: they appear in demands, chats, and affiliate payouts.

---

## 11. LLM assistance (local, optional, policy-gated)

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| Ollama | MIT | Adopt (service) | HTTP | Local model server. |
| qwen2.5:7b-instruct / llama3.1:8b | Apache-2.0 / Llama license | Adopt (model) | via Ollama | ~4.5–5 GB RAM at Q4; only on 12+ GB or one-at-a-time. |
| `sentence-transformers` | Apache-2.0 | Build (lib) (optional) | import | Embeddings for dedup/clustering. |

LLM use is **never** on the critical path, never allowed to originate facts, and every
output is labelled `assistant_generated` with the model + prompt hash. OPA action `llm`
denies cloud providers by default and denies any prompt containing Tier B content unless
the model is local.

---

## 12. Alerts, notes & delivery

| Tool | License | Disposition | Seam | Notes |
|---|---|---|---|---|
| ntfy | Apache-2.0 / GPL-2.0 | Adopt (service) | HTTP publish | Push/desktop/email alerts. |
| Apprise | BSD-2 | Build (lib) | import | One API → 100 notification services. |
| Obsidian | proprietary (free personal) | Adopt | vault folder on disk | Case notes; MERIDIAN reads/writes Markdown in the vault. |
| Zotero | AGPL-3.0 | Adopt (optional) | export/BibTeX | Source library. |
| `markdown-it` / MDX | MIT | Build (UI lib) | Next.js | Render notes + report drafts. |

Obsidian as the notes layer is deliberate: operators already use it, it's local
Markdown, and it avoids building a rich-text editor.

---

## 13. Explicitly NOT adopted (and why)

| Thing | Why not |
|---|---|
| Building site-specific scrapers for social networks | Brittle, ToS-hostile, constant maintenance. Wrap the maintained tool or use manual capture. |
| Maltego as the hub | Closed, wants to own the graph, licensing friction. Export to it. |
| Elastic/OpenSearch in lite | RAM and ops cost unjustified at this scale. |
| Temporal/Kafka | Distributed-systems machinery for a single operator. |
| Face-recognition search as a default feature | Ethically fraught, legally variable, error-prone. Manual-assisted only, logged, never bulk. |
| Automated "dark web credential" scraping | That's Tier C and often criminal. Metadata only. |
| A custom scraping framework | That is `scrapy`/`httpx` + our adapter SDK. Don't rebuild it. |
| Storing breach dumps "for completeness" | Illegal in most jurisdictions, indefensible, and unnecessary for the investigative product. |

---

## 14. Install matrix (lite profile)

Binaries (static, no Go toolchain required):

```bash
# ProjectDiscovery (subfinder, dnsx, httpx, naabu) — prebuilt releases
# OPA — single binary
# ripgrep, exiftool, poppler-utils, tesseract, ffmpeg, pandoc, jq, miller — distro packages
# typst, binwalk, foremost, zbar — distro packages
```

Python (pinned in `requirements.txt`):

```text
fastapi uvicorn[standard] pydantic httpx tenacity apscheduler
psycopg[binary] sqlalchemy alembic
meilisearch
python-whois tldextract dnspython email-validator phonenumbers
rapidfuzz networkx duckdb
exiftool? (use CLI) pytesseract pyzbar python-magic
bagit python-docx weasyprint
ollama (client) sentence-transformers (optional)
pytest pytest-asyncio pytest-recording respx
```

Node (web):

```text
next react typescript tailwindcss
@tanstack/react-query zustand
cytoscape cytoscape-fcose graphology
cmdk (command palette) lucide-react recharts
```

Every dependency is pinned and license-checked in CI (`pip-licenses`, `license-checker`).
A dependency that is AGPL and runs as a linked library must be isolated as a subprocess
or service — the license policy is in `04-delivery-plan.md § Governance`.
