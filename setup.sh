#!/bin/bash
# =============================================================================
# SETUP SCRIPT — Day 28: MorseDecoder
# Run this ONCE before running the main program.
# Usage: bash setup.sh
# =============================================================================

echo "🔧 Setting up MorseDecoder environment..."

# -----------------------------------------------------------------------------
# STEP 1: Create a virtual environment (venv)
# A venv is an isolated Python sandbox so packages don't pollute your system.
# Think of it like a clean room just for this project.
# -----------------------------------------------------------------------------
python3 -m venv venv
echo "✅ Virtual environment created in ./venv"

# -----------------------------------------------------------------------------
# STEP 2: Activate the venv
# After this, 'python' and 'pip' point to the venv copies, not your system ones.
# -----------------------------------------------------------------------------
source venv/bin/activate
echo "✅ venv activated"

# -----------------------------------------------------------------------------
# STEP 3: Upgrade pip (package installer)
# Always good practice — old pip can fail on newer packages.
# -----------------------------------------------------------------------------
pip install --upgrade pip

# -----------------------------------------------------------------------------
# STEP 4: Install required packages
#
# pynput   → listens to keyboard events (spacebar press/release + timing)
# rich     → pretty terminal output (colors, panels, live updates)
# ollama   → Python client to talk to your local Ollama LLM
# mediapipe 0.10.33 → required by the course (not directly used in this day's
#            project but installed as per course instructions)
# -----------------------------------------------------------------------------
echo "📦 Installing packages..."

pip install pynput
pip install rich
pip install ollama
pip install mediapipe==0.10.33   # Course requirement — pinned version

echo ""
echo "✅ All packages installed!"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "⚠️  IMPORTANT — macOS Accessibility Permission"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "pynput needs permission to watch your keyboard."
echo "Go to: System Settings → Privacy & Security → Accessibility"
echo "→ Add Terminal (or your terminal app) to the list"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "▶  To run the program:"
echo "   source venv/bin/activate"
echo "   python main.py"