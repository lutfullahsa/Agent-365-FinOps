# 🛡️ Agent365 FinOps Shield

**Enterprise Multi-Tenant AI Agent Governance, Zombie License Reclamation & Real-Time FinOps Guardrails**

[🇬🇧 English](#-english-documentation) | [🇹🇷 Türkçe](#-türkçe-dokümantasyon)

🎥 **Product Walkthrough Video (60–90s Loom):** `[https://www.loom.com/share/4af716d1367d48a694ee8ccf26e5c97f](https://loom.com)`

---

## 🇬🇧 English Documentation

### 1. Executive Summary
**Agent365 FinOps Shield** centralizes all enterprise AI agents across **Microsoft 365 Copilot, Azure OpenAI, Anthropic Claude, Cursor, and custom Python/MCP agents** into a single governance inventory. It tracks fixed seat licenses alongside variable token/API spend in real time, automatically detects idle ("zombie") agent licenses to reclaim wasted budget, enforces automated budget warning and auto-freeze guardrails, and generates executive audit trails.

### 2. System Architecture (Mermaid.js)

```mermaid
flowchart TD
    A[AI Agents: M365 Copilot / Claude / Azure OpenAI / Cursor / MCP] -->|Usage & License Telemetry| B[FastAPI FinOps Gateway /api/v1]
    B --> C{SHA-256 Tenant Isolation & Auth}
    C -->|Isolated Schema: schema_agent365| D[(PostgreSQL / SQLite DB)]
    B --> E[FinOps Governance Engine]
    E -->|30+ Days Idle in PROD| F[Zombie Agent Detector & License Reclaimer]
    E -->|80% Warn / 100% Freeze| G[Automated Department & Agent Auto-Freeze]
    F --> H[Executive Audit Log EN/TR]
    G --> H
    D --> I[Streamlit Bilingual Control Panel EN/TR]
    H --> I
```

### 3. Key Capabilities
- **Multi-Tenant Security:** SHA-256 salted API key authentication (`X-API-Key`) and strict `tenant_id` + `schema_agent365` isolation.
- **Hybrid FinOps Engine:** Combines fixed monthly seat costs (`Decimal(14,6)` precision) with real-time token and API call consumption.
- **Zombie License Reclamation:** Scans `PROD` agents inactive for 30+ days, flags them as `ZOMBIE`, and reclaims seats with quantified monthly savings.
- **Automated Budget Guardrails:** Triggers warnings at 80% utilization and automatically freezes departments/agents at 100% (`auto_freeze_enabled`).
- **Bilingual Executive UI:** Interactive Streamlit dashboard defaulting to English with instant Turkish (`TR`) switching.

### 4. Quick Start (Single Command via Docker)

```bash
cp .env.example .env
docker-compose up --build -d
```

- **FastAPI Swagger Docs:** `http://localhost:8000/docs`
- **Streamlit FinOps Control Panel:** `http://localhost:8501`
- **Demo Tenant API Key:** `a365_live_demo_key_9988776655`

### 5. Local Development & Testing

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install pytest httpx
python -m pytest -v
```
---

## 🇹🇷 Türkçe Dokümantasyon

### 1. Yönetici Özeti
**Agent365 FinOps Shield**, şirket genelinde çalışan tüm yapay zeka ajanlarını (**Microsoft 365 Copilot, Azure OpenAI, Anthropic Claude, Cursor ve özel Python/MCP ajanları**) merkezi bir envanterde birleştiren çok kiracılı (Multi-Tenant) bir Kurumsal AI Yönetişim ve FinOps platformudur. Sabit koltuk lisansları ile değişken token/API maliyetlerini gerçek zamanlı izler, 30+ gün atıl kalan **"zombi" ajan lisanslarını** otomatik tespit edip tasarruf sağlar ve aylık bütçe eşiklerinde otomatik uyarı/dondurma kalkanını devreye alır.

### 2. Öne Çıkan Yetenekler
- **Çok Kiracılı İzolasyon:** SHA-256 tuzlanmış API anahtarı doğrulaması (`X-API-Key`) ve `schema_agent365` şema izolasyonu.
- **Hibrit FinOps Motoru:** Sabit aylık koltuk lisansları ile değişken token/API harcamalarını `Decimal(14,6)` finansal hassasiyetle birleştirir.
- **Zombi Lisans Kurtarma:** Üretim (`PROD`) ortamında 30+ gündür kullanılmayan ajanları tespit ederek lisans maliyetlerini geri kazanır.
- **Otomatik Bütçe Kalkanı:** %80 eşiğinde uyarı üretir, %100 eşiğinde departman ve ajan harcamalarını otomatik dondurur (`Auto-Freeze`).
- **Çift Dilli Kontrol Paneli:** Varsayılan İngilizce açılan, tek tıkla Türkçe'ye (`TR`) geçen etkileşimli Streamlit yönetici arayüzü.

### 3. Tek Komutla Kurulum (Docker)

```bash
cp .env.example .env
docker-compose up --build -d
```

- **FastAPI Swagger Dokümantasyonu:** `http://localhost:8000/docs`
- **Streamlit FinOps Kontrol Paneli:** `http://localhost:8501`
- **Demo Kiracı API Anahtarı:** `a365_live_demo_key_9988776655`
