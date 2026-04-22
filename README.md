# Falcon AI Agent

> Autonomous trading agent for [Polymarket](https://polymarket.com) — powered by the [Falcon AI](https://falconai.bot) signal platform.

The Falcon AI Agent runs **on your own machine**. It connects to the Falcon AI signal server, applies your personal risk settings, and autonomously executes trades on Polymarket using your own wallet. **Your private key never leaves your device.**

---

## How it works

```
Falcon AI Platform (server)          Your Machine (agent)
─────────────────────────            ──────────────────────────────
Signal Engine                        ws_listener.py
 └─ Bayesian inference        ──►     └─ Risk Filter (your settings)
 └─ Kelly sizing (server)              └─ Trade Executor
 └─ Edge filtering                      └─ Polymarket CLOB API
 └─ WebSocket broadcast                 └─ Local dashboard (localhost:8080)
                                        └─ Dry-run log (CSV)
```

---

## Requirements

- Python 3.11+  **or**  Docker
- A [Falcon AI](https://falconai.bot) account with an API key
- A Polygon wallet with USDC (for live trading) — or just run in dry-run mode first

---

## Quick start (Python)

```bash
git clone https://github.com/falconai/falcon-ai-agent
cd falcon-ai-agent

pip install -r requirements.txt

cp .env.example .env
# Edit .env — add your FALCON_API_KEY and POLYMARKET__PK

python main.py
```

Then open **http://localhost:8080** to see your local dashboard.

---

## Quick start (Docker)

```bash
git clone https://github.com/falconai/falcon-ai-agent
cd falcon-ai-agent

cp .env.example .env
# Edit .env — add your FALCON_API_KEY and POLYMARKET__PK

docker build -t falcon-ai-agent .
docker run --env-file .env -p 8080:8080 -v $(pwd)/logs:/app/logs falcon-ai-agent
```

---

## Configuration (`.env`)

| Variable | Description | Default |
|---|---|---|
| `FALCON_API_KEY` | Your Falcon AI API key (from platform) | **required** |
| `POLYMARKET__PK` | Your Polygon wallet private key | **required** |
| `POLYMARKET__CLOB_SIGNATURE_TYPE` | `0` = MetaMask/EOA, `1` = Polymarket email wallet | `0` |
| `SIGNAL_CATEGORIES` | Categories to trade: `crypto,sports,politics,weather,finance` or `all` | `all` |
| `SIGNAL_TYPES` | Optional allowlist: `whale_copy`, `user_whale_copy`, `price_signal`, … (empty = all) | *(empty)* |
| `SIGNAL_MIN_EDGE` | Optional client gate; min `edge` from server (0–1); `0` = off | `0` |
| `SIGNAL_MIN_CONFIDENCE` | Optional client gate; min `confidence` (0–1); `0` = off | `0` |
| `POLYMARKET__CHAIN_ID` | Polygon chain (`137` mainnet, `80002` Amoy) | `137` |
| `RISK_LEVEL` | `conservative` / `balanced` / `aggressive` | `balanced` |
| `TRADING__BANKROLL_USDC` | Your total trading bankroll | `1000` |
| `TRADING__MAX_POSITION_USDC` | Max single trade size (USD) | `50` |
| `TRADING__MAX_DAILY_SPEND_USDC` | Daily spend circuit-breaker | `200` |
| `DRY_RUN` | `true` = log trades only, never execute | `true` |
| `REPORT_STATS_TO_PLATFORM` | Send anonymised performance stats to community dashboard | `true` |
| `DASHBOARD_PORT` | Local dashboard port | `8080` |

---

## Risk levels

| Level | Kelly multiplier | Max per trade |
|---|---|---|
| `conservative` | 10% of server suggestion | 2% of bankroll |
| `balanced` *(default)* | 25% of server suggestion | 5% of bankroll |
| `aggressive` | 50% of server suggestion | 10% of bankroll |

The Falcon AI server already applies **quarter-Kelly** sizing before broadcasting. Your local multiplier scales on top of that, so `balanced` means you're effectively trading at ~6.25% Kelly — a cautious, long-term approach.

**Start with `DRY_RUN=true`** and observe the dashboard for at least a week before switching to live.

---

## Local dashboard

Once running, visit **http://localhost:8080** to see:

- Live signal feed (as they arrive from the platform)
- Trade log with outcomes
- 7-day performance stats (win rate, ROI, drawdown)
- One-click send of anonymised stats to the community leaderboard

---

## Community stats (opt-in)

When `REPORT_STATS_TO_PLATFORM=true`, the agent sends a **fully anonymised** weekly summary to the Falcon AI platform. This powers the community performance dashboard on the platform. 

What is sent:
- Aggregated counts (signals received, trades executed, win rate, ROI)
- Performance by category
- Your `RISK_LEVEL` setting

What is **never** sent:
- Your private key
- Your wallet address
- Individual trade details
- Your API key (only a double-hash fingerprint is used as an anonymous client ID)

---

## Security

- Your private key is read from `.env` on your machine and used only to sign CLOB orders directly against the Polymarket API
- The Falcon AI server never receives your private key
- All WebSocket communication is over `wss://` (TLS encrypted)
- The agent connects **outbound only** — no inbound ports required (dashboard is localhost only)

---

## Wallet setup (Polymarket)

1. Create a wallet on Polygon (MetaMask recommended for EOA, `CLOB_SIGNATURE_TYPE=0`)
2. Bridge USDC to Polygon via [Polygon Bridge](https://portal.polygon.technology/)
3. Deposit USDC into your Polymarket account
4. Export your private key from MetaMask → paste into `.env` as `POLYMARKET__PK`

> For **Polymarket email wallets** (signature_type=1): get your proxy address from your Polymarket profile page and set `POLYMARKET__CLOB_FUNDER` and `POLYMARKET__CLOB_SIGNATURE_TYPE=1`.

---

## License

MIT — you are free to run, modify and distribute this agent.
The Falcon AI signal platform (backend) is proprietary and requires a valid API key.

---

*Built by [Falcon AI](https://falconai.bot)*
