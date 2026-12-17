<div align="center">

# ☕ DineFlow

### Smart Restaurant Management System

*A complete, mobile-first restaurant platform that connects every role in the kitchen — from the customer's first tap to the final bill.*

<br/>

![Flask](https://img.shields.io/badge/Flask-3.0-black?style=flat-square&logo=flask)
![Vue 3](https://img.shields.io/badge/Vue-3.0-4FC08D?style=flat-square&logo=vue.js)
![SQLite](https://img.shields.io/badge/SQLite-embedded-003B57?style=flat-square&logo=sqlite)
![Tailwind CSS](https://img.shields.io/badge/Tailwind-CSS-38B2AC?style=flat-square&logo=tailwind-css)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python)
![Gemini](https://img.shields.io/badge/AI-Gemini%20%2B%20Claude-8E75B2?style=flat-square&logo=googlegemini)

<br/>

[Quick Start](#-quick-start) · [Features](#-features) · [Getting Started](#-getting-started) · [AI Dishes](#-ai-custom-dish-generation) · [Architecture](#-architecture) · [Testing](#-testing) · [Deployment](#-deployment) · [Troubleshooting](#-troubleshooting) · [Team](#-team)

---

</div>

## 🌟 What is DineFlow?

DineFlow simulates a real-world restaurant workflow through a unified multi-role web application. Every stakeholder — **Customer**, **Chef**, **Waiter**, and **Manager** — gets a purpose-built dashboard tailored to their responsibilities, all powered by a single Flask REST API backend.

```
Customer scans QR → places order → Manager approves → Chef prepares → Waiter delivers → Bill generated
```

---

## ⚡ Quick Start

```bash
git clone https://github.com/errorboy4O4/DineFLow.git
cd DineFLow
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS / Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env             # macOS / Linux: cp .env.example .env
```

Open `.env`, set `SECRET_KEY` (generate one with `python -c "import secrets; print(secrets.token_hex(32))"`) and, for AI dishes, paste your Gemini key into `GOOGLE_GEMINI_API_KEY`. Then:

```bash
python backend/app.py
```

Open **http://localhost:5000** — with demo mode on, log in as manager with `dine@gmail.com` / `12345`.

---

## ✨ Features

### 🍽️ Customer
- Browse the full menu with live search and category filters
- **AI custom dishes** — describe a craving, get a priced, inventory-aware dish with its full ingredient list (tap *Show all* to see every ingredient)
- Add to cart with special instructions per item
- Real-time order tracking with step-by-step status updates
- Full order history with one-tap reordering

### 👨‍🍳 Chef
- Live order queue grouped by dish name across all tables
- Category-coloured rows (Main Course, Starter, Dessert, etc.) for quick scanning
- Multiple table orders consolidated into a single row per dish
- Mark individual items as done — they move automatically to "Served Today"
- Recipe modal for AI-generated custom dishes

### 🧑‍🍽️ Waiter
- Visual table grid showing live status: **Free · Occupied · Ready · Waiting**
- Ready-for-pickup list with per-item delivery confirmation
- Served Today history for shift tracking
- Bill generation with itemised breakdown and QR payment option

### 📊 Manager
- KPI dashboard — Revenue, Active Orders, Tables, Avg Order Value, Items Sold
- Order approval and real-time tracking
- Inventory management with automatic stock deduction and low-stock alerts
- Full menu CRUD — add, edit, remove dishes with linked ingredients
- Pricing calculator with profit margin slider and live sell-price preview
- Analytics with weekly revenue chart and top-dish rankings
- Staff Control — generate QR codes for Chef, Waiter, and Tables
- **Billing Settings** — configure GSTIN, GST rate, payment QR, terms & conditions, and per-field visibility toggles
- Settings — restaurant info, notification preferences, custom dish profit margin

---

## 🛠️ Tech Stack

### Backend

| Technology | Version | Purpose |
|---|---|---|
| **Python** | 3.11+ | Primary programming language |
| **Flask** | 3.0 | REST API server and file serving |
| **Flask-SQLAlchemy** | 3.1 | ORM and database management |
| **SQLite** | Embedded | Local relational database |
| **Flask-CORS** | 4.0 | Cross-origin request handling |
| **PyJWT** | 2.x | Manager session authentication |
| **Werkzeug** | 3.0 | Password hashing |
| **python-dotenv** | 1.0 | Environment variable management |
| **requests** | 2.31 | HTTP client for AI provider calls |

### Frontend

| Technology | Purpose |
|---|---|
| **Vue 3** (CDN) | Reactive UI and state management |
| **Tailwind CSS** (CDN) | Utility-first layout and styling |
| **Chart.js** (CDN) | Revenue and analytics charts |
| **Bootstrap Icons** (CDN) | Icon library |
| **Google Fonts** | Playfair Display + DM Sans typography |
| **HTML5 / CSS3 / JS** | Core web layer — no build step required |

### AI Integration

| Provider | Default model chain | Role |
|---|---|---|
| **Google Gemini** | `gemini-3.1-flash-lite` → `gemini-3.5-flash-lite` → `gemini-3.5-flash` | Primary (set by `AI_PROVIDER`) |
| **Anthropic Claude** | `claude-sonnet-5-5` → `claude-haiku-5-5` | Backup when its key is set |

Models and order are configurable in `.env` — see [AI Custom Dish Generation](#-ai-custom-dish-generation).

> **Note:** CDN usage means the client device needs internet access to load Vue, Tailwind, Icons, and Chart.js. The app can run on LAN/hotspot, but if phones or tablets have no internet, the UI libraries may not load correctly.

---

## 🚀 Getting Started

### Prerequisites

- Python 3.11+

The frontend is served by the Flask app itself, so no separate frontend server is needed.

### 1 — Clone the Repository

```bash
git clone https://github.com/errorboy4O4/DineFLow.git
cd DineFLow
```

### 2 — Backend Setup

From the project root (`requirements.txt` lives there, not in `backend/`):

```bash
# Create and activate a virtual environment
python -m venv venv
source venv/bin/activate       # macOS / Linux
venv\Scripts\activate          # Windows

# Upgrade pip
python -m pip install --upgrade pip

# Install dependencies
pip install -r requirements.txt
```

### 3 — Configure Environment Variables (`.env`)

`.env` is not tracked in git. Copy the template and fill it in:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

At minimum set `SECRET_KEY` (the server refuses to start without it). Generate one with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Key settings (all documented in `.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | *(required)* | Signs manager JWTs and staff access tokens |
| `DINEFLOW_DEMO_MODE` | off | `1` = demo data, demo manager login, open chef/waiter pages, manual table picker (see below) |
| `INITIAL_MANAGER_EMAIL` / `INITIAL_MANAGER_PASSWORD` | — | Creates the first manager when demo mode is off and no manager exists |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address. Use `HOST=0.0.0.0` for phones on the same Wi-Fi |
| `FLASK_DEBUG` | off | Debug mode; refused when `HOST` is not loopback |
| `CORS_ORIGINS` | `http://localhost:5000,http://127.0.0.1:5000` | Comma-separated origins allowed to call `/api/*` cross-origin |
| `AI_PROVIDER` | `gemini` | Provider tried first: `gemini` or `anthropic` |
| `GOOGLE_GEMINI_API_KEY` / `ANTHROPIC_API_KEY` | — | Your API keys. Fill in at least one for AI dishes; fill in both for provider fallback |
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODELS` | `gemini-3.1-flash-lite` / `gemini-3.5-flash-lite,gemini-3.5-flash` | Gemini models, tried in order |
| `CLAUDE_MODEL` / `CLAUDE_FALLBACK_MODELS` | `claude-sonnet-5-5` / `claude-haiku-5-5` | Claude models, tried in order |
| `DINEFLOW_PUBLIC_ORIGIN` | auto-detected | Origin used in QR codes (e.g. `http://192.168.137.1:5000`) |
| `APP_TIMEZONE` | `Asia/Kolkata` | Local time for "today" and reports |

### 4 — Start the Backend Server

From the project root:

```bash
python backend/app.py
```

On every start it creates/verifies the database tables, runs lightweight SQLite migrations, and seeds the default ingredients, dishes and tables if they are missing. In demo mode it also seeds the demo manager and, **only on the first start against an empty database**, demo closed orders and demo low-stock levels. Restarting does not reset stock you have edited.

> The app is served at **http://localhost:5000**

### 5 — Open the App in Your Browser

| Role | URL |
|---|---|
| Launcher | `http://127.0.0.1:5000/` |
| Customer | `http://127.0.0.1:5000/customer.html` |
| Manager | `http://127.0.0.1:5000/manager-dashboard.html` |
| Chef | `http://127.0.0.1:5000/chef-dashboard-mobile.html` |
| Waiter | `http://127.0.0.1:5000/waiter.html` |

### 6 — Demo Mode and Credentials

With `DINEFLOW_DEMO_MODE=1` (the value in `.env.example`):

- **Manager login:** `dine@gmail.com` / `12345` (demo only — never enable demo mode on a reachable network you don't control)
- Customers can pick a table from the on-screen table list instead of scanning a QR code.
- Chef and waiter pages open without a staff link.

With demo mode off, none of the above apply: the first manager comes from `INITIAL_MANAGER_EMAIL` / `INITIAL_MANAGER_PASSWORD`, customers must scan a table QR, and chef/waiter pages must be opened from the QR or link in **Manager → Staff Control**.

---

## 📶 Multi-Device (Wi-Fi / Hotspot) Usage

This project is designed to work with one laptop acting as the server and multiple phones or tablets as clients.

1. Set `HOST=0.0.0.0` in `.env`, then start the backend on the laptop: `python backend/app.py`.
2. Connect all devices to the same Wi-Fi or hotspot network.
3. Open the manager dashboard using the laptop's IP address (not `127.0.0.1`), for example: `http://192.168.137.1:5000/manager-dashboard.html`.
4. In Manager → Staff Control, generate QR codes for roles and tables.

**How the QR IP is chosen:**
- The manager dashboard calls `GET /api/manager/public-origin`.
- The backend detects the best local IPv4 (Windows `ipconfig`, Linux `ip -4 addr`, etc.) and returns an `origin` like `http://192.168.137.1:5000`.
- That origin is then reused everywhere for all QR URLs.

If auto-detection picks the wrong IP (e.g. due to VPN or multiple adapters), set `DINEFLOW_PUBLIC_ORIGIN` in `.env` and restart the backend.

Also ensure Windows Firewall allows inbound traffic on port `5000` for the active network profile.

---

## 📁 Project Structure

```
DineFLow/
├── Figma Design/                         ← UI/UX design files and mockups
│
├── Milestone_Reports/                    ← Academic milestone submissions
│   ├── Milestone1/
│   │   └── Milestone-1 Team 51.pdf      ← M1: User Research & Stories
│   ├── Milestone2/
│   │   └── Milestone 2.pdf              ← M2: Design & Frontend
│   ├── Milestone3/
│   │   └── Milestone 3 Report.pdf       ← M3: Backend & Testing (Sprint 1)
│   ├── Milestone4/
│   │   └── Milestone 4 (Sprint 2) Report.pdf  ← M4: Feedback Implementation
│   └── Milestone5/
│       └── Milestone 5.pdf              ← M5: Final Submission
│
├── Presentation/
│   └── DineFlow_AI_Management_final_.pptx  ← Final project presentation
│
├── backend/
│   ├── app.py                           ← Flask entry point & app factory
│   ├── config.py                        ← App configuration & env vars
│   ├── models.py                        ← SQLAlchemy models (9 tables)
│   ├── seed_data.py                     ← Initial database seeder
│   ├── conftest.py                      ← Pytest fixtures & seed helpers
│   ├── test_all_apis.py                 ← API tests (163 cases, 29 classes)
│   ├── test_regressions.py              ← Regression tests for auth, state, inventory, billing fixes
│   ├── instance/
│   │   └── restaurant.db               ← SQLite database (auto-created)
│   ├── routes/
│   │   ├── chef_route.py               ← Chef API blueprint
│   │   ├── customers_route.py          ← Customer API blueprint
│   │   ├── manager_route.py            ← Manager API blueprint
│   │   └── waiter_route.py             ← Waiter API blueprint
│   └── services/
│       ├── ai_service.py               ← Gemini / Claude calls with model & provider fallback
│       ├── activity_store.py           ← Activity event logger
│       ├── auth_service.py             ← Manager JWT sessions & staff tokens
│       ├── billing.py                  ← Bill totals, GST and margin settings
│       ├── http_utils.py               ← JSON parsing, number validation, generic errors
│       ├── close_request_store.py      ← Table close request tracker
│       ├── inventory_service.py        ← Stock deduction logic
│       ├── order_note_store.py         ← Per-order notes store
│       ├── order_service.py            ← Order lifecycle management
│       └── time_service.py             ← Local-time utilities
│
├── frontend/
│   ├── index.html                      ← Role selector launcher
│   ├── customer.html                   ← Customer ordering app
│   ├── manager-dashboard.html          ← Manager control panel
│   ├── chef-dashboard-mobile.html      ← Chef kitchen display
│   ├── waiter.html                     ← Waiter service app
│   ├── components/
│   │   ├── CustomerApp.js              ← Customer root component
│   │   ├── CustomerMenu.js             ← Menu browse & search
│   │   ├── CustomerCart.js             ← Cart & checkout
│   │   ├── CustomerAI.js               ← AI custom dish UI
│   │   ├── CustomerTrack.js            ← Live order tracking
│   │   ├── CustomerHistory.js          ← Order history & reorder
│   │   ├── CustomerTables.js           ← Table selector
│   │   ├── ChefStation.js              ← Chef kitchen queue
│   │   ├── WaiterApp.js                ← Waiter root component
│   │   ├── WaiterTables.js             ← Table grid & status
│   │   ├── WaiterOrders.js             ← Pickup & delivery list
│   │   ├── Dashboard.js                ← Manager KPI dashboard
│   │   ├── Orders.js                   ← Order approval & tracking
│   │   ├── Menu.js                     ← Menu CRUD
│   │   ├── Inventory.js                ← Stock management
│   │   ├── Pricing.js                  ← Profit margin calculator
│   │   ├── Analytics.js                ← Revenue charts & stats
│   │   ├── Settings.js                 ← Restaurant & billing settings
│   │   ├── staffcontrol.js             ← QR code generation for staff
│   │   └── ManagerLogin.js             ← Manager auth screen
│   ├── js/
│   │   └── api.js                      ← Centralised API communication layer
│   └── assets/
│       └── images/                     ← Dish images (uploaded via manager)
│
├── .env.example                        ← Environment template (copy to .env; .env is git-ignored)
├── .gitignore                          ← Git ignore rules
├── requirements.txt                    ← Python dependencies
└── README.md
```

---

## 🏗️ Architecture

### Database Models

The system uses **9 relational models** managed via SQLAlchemy:

```
Manager ──────────────────────────────────┐
RestaurantTable                           │
Ingredient                                ├── Core entities
Dish ←── DishIngredient ── Ingredient     │
CustomDishIngredient                      ┘

Order ──── OrderBatch ──── OrderItem ──── Dish
  │              │
RestaurantTable  └── kitchen_status · delivered_at
```

### Order Lifecycle

```
Customer places order
        ↓
    [sent] ── Manager reviews ──→ [accepted]
                                       ↓
                               Chef sees in queue
                                       ↓
                               Chef marks done ──→ [ready]
                                                      ↓
                                              Waiter delivers ──→ [delivered]
                                                                       ↓
                                                    Waiter / Manager closes ──→ [closed]
```

The server enforces this order: the chef can only finish items in an approved batch, the waiter can only deliver items the chef has finished, and approval deducts stock for the whole batch or not at all. Bills include only approved (accepted / ready / delivered) batches and are computed from the line items.

### Role Navigation

```
frontend/index.html
    ├──▶ customer.html              (mobile, max-width 430px)
    ├──▶ chef-dashboard-mobile.html (mobile, max-width 430px)
    ├──▶ waiter.html                (mobile, max-width 430px)
    └──▶ manager-dashboard.html     (full desktop dashboard)
```

Each dashboard is fully independent and can be opened directly without going through `index.html`.

---

## 📡 API Overview

The REST API is structured across **4 blueprints** under the `/api/` prefix (47 route handlers at the time of writing). Manager routes use JWT bearer tokens; see [Authentication Notes](#-authentication-notes).

| Blueprint | Prefix | Key Endpoints |
|---|---|---|
| **Manager** | `/api/manager/` | auth, analytics, inventory, menu, orders, settings, billing, staff |
| **Chef** | `/api/chef/` | queue, mark-done, served-today, recipes |
| **Waiter** | `/api/waiter/` | tables, deliver, bill, close |
| **Customer** | `/api/customer/` | menu, cart, order, track, history, AI-dish |

---

## 🧪 Testing

Tests use pytest with Flask's test client and an in-memory SQLite database — no live server required. `pytest` is in `requirements.txt`.

```bash
cd backend
python -m pytest -q
```

Last verified run: **215 passed, 0 warnings** (163 in `test_all_apis.py`, 52 in `test_regressions.py`). Re-run the command above rather than relying on this number. The tests never call a real AI provider — AI replies are faked.

### Run Tests for a Specific Blueprint

```bash
python -m pytest test_all_apis.py -v -k "Manager"    # 76 tests
python -m pytest test_all_apis.py -v -k "Chef"       # 19 tests
python -m pytest test_all_apis.py -v -k "Waiter"     # 33 tests
python -m pytest test_all_apis.py -v -k "Customer"   # 35 tests
python -m pytest test_regressions.py -v              # auth, state, inventory, billing, AI regressions
```

### Notes
- The database is reset before every test by an `autouse` fixture.
- `test_all_apis.py` runs with demo mode on (open staff pages, table picker). `test_regressions.py` also covers the behaviour with demo mode off.
- Shared seed helpers (`seed_manager()`, `seed_table()`, `seed_dish()`, `seed_full_order()`) keep tests short.

---

## 🤖 AI Custom Dish Generation

Customers pick a category, describe what they feel like eating, and get a dish built only from ingredients that are in stock.

1. The customer picks a category and describes a craving (e.g. *"spicy paneer curry with rice"*).
2. The AI returns a dish name, description and ingredient list. **The request wins over the category**: ask for a curry under *Beverages* and you get a curry, listed under *Main Course*, with a note telling the customer why.
3. Ingredients are matched to the inventory; anything not in stock is dropped. Quantities are normalised to one serving.
4. The price is calculated from ingredient cost and the manager's custom-dish margin.
5. The AI writes 7–10 cooking steps that the chef sees in the kitchen display.
6. The customer sees the first five ingredients and can tap **Show all** to see every one before ordering.

### Fallback — customers never wait on a dead model

```
GEMINI_MODEL ─▶ GEMINI_FALLBACK_MODELS ─▶ (all Gemini models failed) ─▶ CLAUDE_MODEL ─▶ CLAUDE_FALLBACK_MODELS
```

- **Out of quota / rate-limited / model unavailable** → the next model is tried **immediately** (each model has its own quota, so waiting would only delay the customer).
- **Temporary server error** (overloaded, 5xx) → one short retry, then the next model.
- **Invalid API key** → that provider is skipped straight away.
- The other provider is only used if its key is filled in; template text such as `your-api-key` is ignored.
- If `AI_PROVIDER=anthropic`, the order is reversed (Claude first, then Gemini).

Free-tier tip: Google gives each model its own daily request limit (check yours at [aistudio.google.com/rate-limit](https://aistudio.google.com/rate-limit)). Put the model with the highest limit first in `GEMINI_MODEL`. One AI dish uses at least two requests (recipe + cooking steps).

> **Note:** Customer order notes and manager "Recent Activity" are stored in memory while the server is running. They are temporary and will be lost on server restart.

---

## 🎨 Design System

| Token | Hex | Usage |
|---|---|---|
| **Coffee Brown** | `#6F4E37` | Primary colour, buttons, headings |
| **Cream** | `#F8F5F0` | Page background |
| **Mint** | `#3AAFA9` | Accent, success actions |
| **Amber** | `#F4A261` | Warnings, highlights |
| **Dark** | `#1A1208` | Navigation bars, body text |
| **Error** | `#E63946` | Alerts, danger actions |

---

## 🔐 Authentication Notes

- **Manager:** logging in returns a JWT (HS256, signed with `SECRET_KEY`, expires after 12 hours). Every manager request checks the signature and expiry. Sessions are also kept in server memory so **Logout** revokes the token — which means **restarting the server logs every manager out**.
- **Chef / Waiter:** outside demo mode, these APIs need a staff token. **Manager → Staff Control** puts it in the role's QR code / link (`?staff=…`); the page stores it and sends it as `X-Staff-Token`. A signed-in manager can also call them. Limitations: the token is one shared secret per role derived from `SECRET_KEY`, so it cannot be revoked per device and identifies a role, not a person; rotate `SECRET_KEY` to invalidate all staff links (this also logs managers out).
- **Customer:** placing orders and AI dish generation require the table token from the table's QR code. Table tokens are never listed by the public API; the manual table picker only works in demo mode.
- Error responses for server failures are generic; details go to the server log.

---

## 🌐 Deployment

DineFlow is built to run **inside the restaurant**: one laptop or mini-PC runs `python backend/app.py`, and phones, tablets and the kitchen screen connect over the same Wi-Fi by scanning QR codes. That setup is what the app is designed and tested for, and it needs no hosting at all.

If you want it reachable from the internet (for a demo link, say):

- **Vercel / Netlify are not a good fit.** They run serverless functions with a temporary filesystem, so the SQLite database (orders, inventory, menu) would be wiped, and manager logins (kept in server memory) would not survive between requests.
- **Use a host that runs a normal, always-on Python server with a persistent disk**, such as Render, Railway, Fly.io or PythonAnywhere. Set the same variables as in `.env` in the host's dashboard (never commit `.env`), set `DINEFLOW_DEMO_MODE=0` with `INITIAL_MANAGER_EMAIL` / `INITIAL_MANAGER_PASSWORD`, and serve the app with a production WSGI server (e.g. `gunicorn`, installed separately) instead of the built-in development server.
- For many concurrent users, move from SQLite to PostgreSQL via `DATABASE_URL`.

These hosting steps are guidance only; they have not been tested as part of this repository.

---

## 🩺 Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Server exits with `SECRET_KEY is not set` | Copy `.env.example` to `.env` and set `SECRET_KEY`. |
| "The AI chef is unavailable right now" | Check the server terminal — the real reason is logged there. Common ones are below. |
| Log says `invalid x-api-key` | That is Claude's error: `AI_PROVIDER=anthropic` but the Anthropic key is wrong or missing. Set `AI_PROVIDER=gemini` or fix the key. |
| Log says `exceeded your current quota` | The model's free-tier daily limit is used up. The app moves on to the fallback models; add more to `GEMINI_FALLBACK_MODELS` or add an Anthropic key. |
| Log says `no longer available to new users` | Google retired that model for new keys. Pick a current one in `GEMINI_MODEL`. |
| Phones can't open the QR links | Set `HOST=0.0.0.0`, use the laptop's Wi-Fi IP (or `DINEFLOW_PUBLIC_ORIGIN`), and allow port 5000 in the firewall. |
| Chef / waiter page says *Staff access required* | Demo mode is off — open the page from the QR or link in **Manager → Staff Control**. |

After changing `.env`, restart the server — settings are read at startup.

---

## 📋 Project Milestones

| Milestone | Focus | Key Output |
|---|---|---|
| **M1** | User Research & Stories | 4 roles identified, 11 SMART user stories |
| **M2** | Design & Frontend | Full UI across all 4 roles, ER diagram, Scrum meetings |
| **M3 / Sprint 1** | Backend & Testing | REST API, 163 API tests, user feedback |
| **M4 / Sprint 2** | Feedback Implementation | Billing settings, 12 new DB columns, updated docs |
| **M5** | Final Submission | Demo video, presentation, comprehensive report |

---

## 👥 Team

**Team 051 — Jan 2026 Term · IIT Madras**

| Name | Roll Number |
|---|---|
| Kaushik Gaur | 23f1000687 |
| Shriyanshi Parashari | 22f3001012 |
| Aadil Iqbal | 23f1001130 |
| Nachiket Gore | 23f1000542 |

---

<div align="center">

*Built with ☕ using Flask · Vue 3 · Tailwind CSS · SQLAlchemy · Google Gemini · Anthropic Claude*

</div>
