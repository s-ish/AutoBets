# AutoBets – Discord Crypto Casino Bot

AutoBets is a high-performance **Discord casino bot** powered by **Litecoin (LTC)**.
It provides a complete gambling ecosystem inside Discord including real crypto deposits, withdrawals, provably fair games, statistics, and automated economy systems.

Designed for speed, scalability, and real-time crypto transactions.

---

## Features

### Crypto Integration

* Litecoin (LTC) deposits
* Automated deposit detection
* Secure withdrawals
* Transaction logging
* Real wallet database system

### Casino Games

* Blackjack
* Mines
* Roulette
* Slots
* Tower
* Limbo
* Coinflip
* Dice
* Keno
* HiLo
* Rock Paper Scissors
* War
* Wheel
* Tic Tac Toe

### Economy System

* User balances
* Leaderboards
* Rakeback system
* Streak rewards
* Daily & monthly rewards
* Clan system
* Referral / affiliate system
* Tip transfers between users

### Fairness & Security

* Provably fair system
* Panic mode
* Auto house protection
* Transaction logging
* Rate limiting
* Profit control

### Utility Systems

* Rain system
* Code redemption
* Stats tracking
* Rank system
* Admin tools
* Logging & monitoring

---

## Tech Stack

* Python 3.11+
* discord.py
* SQLite
* Litecoin API integration
* Async architecture

---

## Project Structure

```
AutoBets/
│
├── bot.py
├── webhook_server.py
│
├── cogs/
│   ├── games/
│   ├── extra/
│   └── core bot systems
│
├── services/
│   ├── db.py
│   ├── apirone.py
│   ├── scanner.py
│   └── tx_logger.py
│
├── assets/
│   ├── cards
│   ├── blackjack
│   ├── coinflip
│   └── game visuals
│
├── data/
├── database/
├── logs/
└── config/
```

---

## Setup

### 1. Clone Repository

```
git clone https://github.com/si-sh/autobets.git
cd autobets
```

### 2. Install Dependencies

```
pip install -r req.txt
```

### 3. Configure Bot

Edit:

```
config/config.json
```

Configure:

* Discord bot token
* Litecoin wallet settings
* API keys
* Admin IDs

### 4. Run Bot

```
python bot.py
```

Optional webhook server:

```
python webhook_server.py
```

---

## Security Notes

* Never expose wallet keys
* Run behind a firewall or VPS
* Use environment variables for secrets in production
* Regularly back up your database

---

## License

Private software.
Not intended for redistribution without permission.

---

## Disclaimer

This project involves **real cryptocurrency gambling**.
Operators are responsible for complying with the laws and regulations of their jurisdiction.

Use responsibly.
