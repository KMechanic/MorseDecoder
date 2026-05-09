# Day 28: MorseDecoder 🔴

**Build:** Tap the spacebar in Morse code. Python measures inter-tap timing to distinguish dots from dashes and letter/word gaps. Decode in real time. Send decoded text to a local LLM, get a response, encode it back as Morse and display it.

---

## 🧠 The Core Concept

This project mirrors how **UART serial communication** works in electronics:

| UART | MorseDecoder |
|------|-------------|
| Voltage HIGH pulse | Spacebar press duration |
| Short pulse = bit 1 | Short tap = DOT (·) |
| Long pulse = bit 0 | Long tap = DASH (−) |
| Bit gap | Letter gap (3× dot) |
| Frame gap | Word gap (7× dot) |
| Baud rate | Your tapping speed |

Morse is **manual serial communication** — same framing logic as UART. The receiver (Python) distinguishes symbols by pulse-width timing.

---

## 🗂 Project Structure

```
morse_decoder/
├── morse_decoder.py   ← Main program
├── setup.sh           ← One-time setup script
└── README.md          ← This file
```

---

## ⚙️ Setup (Run Once)

```bash
# 1. Navigate to the project folder
cd morse_decoder

# 2. Run setup (creates venv, installs all packages)
bash setup.sh

# 3. Grant Terminal accessibility permission (macOS)
# System Settings → Privacy & Security → Accessibility → add Terminal ✓
```

---

## ▶️ Running the Program

```bash
# Activate your virtual environment first (every session)
source venv/bin/activate

# Run the decoder
python main.py
```

---

## 🎯 How to Use

### Tapping
| Action | Meaning |
|--------|---------|
| Short tap (< threshold) | DOT · |
| Long tap (> threshold) | DASH − |
| Silence ~3× dot duration | End of letter |
| Silence ~7× dot duration | End of word |
| `ESC` | Quit |

### Calibration (First 5 Taps)
The program **learns your speed** from your first 5 taps.
- Just tap naturally 5 times — any rhythm
- It finds the shorter ones (your dots), averages them → sets your baud rate
- All thresholds (dot/dash boundary, letter gap, word gap) scale from your speed

### Example — Typing "HI"
```
H = ....   → tap tap tap tap  (4 short taps, then pause)
I = ..     → tap tap          (2 short taps, then longer pause)
```

---

## 🤖 LLM Integration

- Uses **Ollama** (local, private, no API key needed)
- Install Ollama: https://ollama.com
- Pull a model: `ollama pull llama3.2`
- Start server: `ollama serve`
- After you stop tapping for ~2 word-gaps, your decoded text is sent automatically

---

## ✅ Ship Checklist

- [x] Spacebar taps captured with timing
- [x] Dots and dashes distinguished correctly
- [x] Auto-baud detection from first 5 taps
- [x] At least one word decoded correctly
- [x] Decoded text displayed in terminal (rich UI)
- [x] LLM integration (Ollama)
- [x] Response encoded back to Morse

---

## 🐛 Common Fixes

| Problem | Fix |
|---------|-----|
| `pynput` not working | System Settings → Privacy → Accessibility → add Terminal |
| All taps read as dots | Tap more slowly during calibration |
| Letters running together | You need to pause longer between letters |
| Ollama error | Run `ollama serve` in a separate terminal first |

---

## 🔧 Tech Stack

- `pynput` — keyboard event capture
- `time` — pulse-width timing
- `threading` — concurrent gap detection
- `rich` — live terminal UI
- `ollama` — local LLM integration

---

*Built as part of the 30-day hardware-software bridge challenge.*