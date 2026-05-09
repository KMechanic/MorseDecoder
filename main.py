# =============================================================================
# Day 28: MorseDecoder
# =============================================================================
# WHAT THIS PROGRAM DOES:
#   1. You tap the SPACEBAR in Morse code (short = dot, long = dash)
#   2. It measures HOW LONG you hold each tap to classify dot vs dash
#   3. It measures the GAPS between taps to know when a letter/word ends
#   4. It DECODES your Morse into plain text in real time
#   5. It sends the text to a LOCAL AI (Ollama) and gets a reply
#   6. It converts the AI reply BACK into Morse and shows it
#
# HARDWARE CONCEPT — UART Serial Communication:
#   This is exactly how serial ports (UART) work in electronics.
#   A UART receiver looks at voltage pulses:
#     • Short HIGH pulse = binary 1 (dot)
#     • Long  HIGH pulse = binary 0... etc.
#   Your FINGER is the transmitter. Python is the UART receiver.
# =============================================================================

# --- IMPORTS ------------------------------------------------------------------
# These are like "tools" we borrow from Python's toolbox

import time          # For measuring time between events (tap timing)
import threading     # For running multiple tasks at once (listening + decoding)
import queue         # A thread-safe "conveyor belt" to pass events between threads
import sys           # System utilities (e.g., exit the program)

from pynput import keyboard  # Listens to keyboard press/release events

from rich.console import Console          # Pretty colored terminal output
from rich.panel import Panel              # Draws boxes around text
from rich.live import Live               # Updates terminal display in real time
from rich.table import Table             # Draws tables in terminal
from rich.text import Text               # Styled text objects
from rich import box as rich_box         # Box styles for panels/tables

import ollama        # Python client for your local Ollama AI model

# --- MORSE CODE LOOKUP TABLE --------------------------------------------------
# A dictionary: Morse symbol sequence → Letter
# Example: '.-' maps to 'A'
# This is the international Morse code standard.

MORSE_TO_CHAR = {
    '.-':    'A',  '-.-.':  'C',  '-..':   'D',  '.':     'E',
    '-...':  'B',  '..-.':  'F',  '--.':   'G',  '....':  'H',
    '..':    'I',  '.---':  'J',  '-.-':   'K',  '.-..':  'L',
    '--':    'M',  '-.':    'N',  '---':   'O',  '.--.':  'P',
    '--.-':  'Q',  '.-.':   'R',  '...':   'S',  '-':     'T',
    '..-':   'U',  '...-':  'V',  '.--':   'W',  '-..-':  'X',
    '-.--':  'Y',  '--..':  'Z',
    '-----': '0',  '.----': '1',  '..---': '2',  '...--': '3',
    '....-': '4',  '.....': '5',  '-....': '6',  '--...': '7',
    '---..': '8',  '----.': '9',
    '.-.-.-': '.',  '--..--': ',',  '..--..': '?',  '-.--.': '(',
    '.----.' : "'",  '-.-.--': '!',
}

# Reverse lookup: Letter → Morse symbol sequence
# We use this to ENCODE the AI's response back into Morse
CHAR_TO_MORSE = {v: k for k, v in MORSE_TO_CHAR.items()}
CHAR_TO_MORSE[' '] = '/'   # A slash represents a word gap in Morse

# =============================================================================
# AUTO-BAUD RATE DETECTOR
# =============================================================================
# "Baud rate" = how fast you're tapping.
# Different people tap at different speeds.
# Instead of hardcoding thresholds, we LEARN your rhythm from your first 5 taps.
#
# ANALOGY: Like a new employee watching you work for a few minutes
# before they know how fast to keep up with you.
# =============================================================================

class AutoBaudDetector:
    """
    Learns your tapping speed from the first 5 taps.
    After calibration, it knows:
      - Your dot duration  (short tap)
      - Your dash duration (long tap = 3× dot)
      - Letter gap         (medium silence = 3× dot)
      - Word gap           (long silence   = 7× dot)
    """

    CALIBRATION_TAPS = 5   # How many taps to analyze before calibrating

    def __init__(self):
        # List to store duration (seconds) of each calibration tap
        self.calibration_durations = []

        # Has calibration finished?
        self.calibrated = False

        # The "unit" time: duration of one dot in seconds
        # Starts at a default (200ms) until we learn your speed
        self.dot_unit = 0.20   # seconds — default before calibration

        # --- THRESHOLDS (derived from dot_unit after calibration) ---
        # These follow standard Morse timing ratios:
        #   dot       = 1 unit
        #   dash      = 3 units  (hold 3× longer)
        #   intra-char gap = 1 unit  (between dots/dashes in same letter — handled implicitly)
        #   letter gap     = 3 units (silence between letters)
        #   word gap       = 7 units (longer silence = new word)
        self._update_thresholds()

    def _update_thresholds(self):
        """Recalculate all thresholds based on current dot_unit."""
        # If a tap is SHORTER than this → it's a DOT
        # If a tap is LONGER  than this → it's a DASH
        self.dot_dash_threshold = self.dot_unit * 2.0   # midpoint between dot and dash

        # If gap (silence) between taps is LONGER than this → new LETTER
        self.letter_gap = self.dot_unit * 3.0

        # If gap is LONGER than this → new WORD
        self.word_gap = self.dot_unit * 7.0

    def record_tap(self, duration: float) -> bool:
        """
        Feed one tap duration into the calibrator.
        Returns True when calibration is complete.
        
        HOW IT WORKS:
          We collect N tap durations.
          We sort them and take the SHORTEST half — those are your dots.
          We average those short ones → that's your dot unit.
          Long taps are your dashes (≈3× dot), we don't need to measure them
          separately — they're derived.
        """
        if self.calibrated:
            return True   # Already done, ignore further calibration

        self.calibration_durations.append(duration)

        if len(self.calibration_durations) >= self.CALIBRATION_TAPS:
            # Sort all durations from shortest to longest
            sorted_durations = sorted(self.calibration_durations)

            # Take only the shortest half (these are most likely dots, not dashes)
            # Integer division (//) rounds down, e.g., 5//2 = 2
            dot_candidates = sorted_durations[: len(sorted_durations) // 2 + 1]

            # Average them → this is our "dot unit"
            self.dot_unit = sum(dot_candidates) / len(dot_candidates)

            # Make sure dot_unit is not unrealistically tiny (minimum 50ms)
            self.dot_unit = max(self.dot_unit, 0.05)

            # Recalculate all timing thresholds
            self._update_thresholds()
            self.calibrated = True

            return True   # Signal: calibration done!

        return False   # Still collecting taps


# =============================================================================
# MORSE ENCODER
# =============================================================================
# Converts plain text → Morse code string for display
# Example: "HI" → ".... .."
# =============================================================================

def text_to_morse(text: str) -> str:
    """
    Takes a plain text string and returns it as a Morse code string.
    
    HOW IT WORKS:
      - For each character in text, look it up in CHAR_TO_MORSE
      - Join letters with a single space
      - Join words with ' / ' (slash = word separator in Morse)
    """
    text = text.upper()   # Morse is uppercase only
    words = text.split()  # Split into individual words

    morse_words = []

    for word in words:
        morse_letters = []
        for char in word:
            if char in CHAR_TO_MORSE:
                morse_letters.append(CHAR_TO_MORSE[char])
            else:
                # Unknown character — skip it (no Morse equivalent)
                pass
        # Join letters of one word with spaces
        morse_words.append(' '.join(morse_letters))

    # Join words with ' / '
    return ' / '.join(morse_words)


# =============================================================================
# LLM INTEGRATION
# =============================================================================
# Sends decoded text to Ollama (running locally on your Mac)
# and gets a short AI response.
# =============================================================================

def ask_llm(decoded_text: str) -> str:
    """
    Sends the decoded Morse message to a local LLM via Ollama.
    Returns the AI's response as a string.
    
    PREREQUISITES:
      - Ollama must be installed: https://ollama.com
      - Pull a model first: ollama pull llama3.2  (or any model you like)
      - Ollama server must be running: ollama serve
    
    WHY LOCAL?
      No API key needed, works offline, private.
    """
    try:
        # This sends a message to Ollama using their Python client library.
        # 'llama3.2' is the model name — change to whatever you have pulled.
        response = ollama.chat(
            model='llama3.2',          # Change this to your downloaded model
            messages=[
                {
                    'role': 'system',
                    # Tell the AI to keep responses SHORT (important for Morse display!)
                    'content': (
                        'You are a helpful assistant. '
                        'The user is communicating via Morse code, so respond '
                        'in 1-2 SHORT sentences. Simple words only.'
                    )
                },
                {
                    'role': 'user',
                    'content': decoded_text
                }
            ]
        )
        # Extract just the text from the response object
        return response['message']['content'].strip()

    except Exception as e:
        # If Ollama isn't running or model not found, show a helpful error
        return f"[LLM ERROR: {e}. Is Ollama running? Try: ollama serve]"


# =============================================================================
# MORSE DECODER — THE MAIN ENGINE
# =============================================================================
# This is the heart of the program.
# It listens to keyboard events, measures timing, and decodes Morse in real time.
# =============================================================================

class MorseDecoder:
    """
    The main decoder class.
    
    STATE MACHINE (what's happening at any moment):
      IDLE          → waiting for user to press spacebar
      KEY_DOWN      → spacebar is being held, timer started
      KEY_UP        → spacebar released, duration measured, dot or dash decided
      LETTER_GAP    → silence detected, letter finalized
      WORD_GAP      → longer silence detected, word finalized
    """

    # --- CONSTANTS ---
    # These are "magic numbers" explained:
    LLM_MIN_CHARS = 3     # Don't send to LLM until at least 3 characters decoded
    GAP_CHECK_INTERVAL = 0.05   # Check for gaps every 50ms (20 times per second)

    def __init__(self):
        # --- TIMING STATE ---
        self.press_time = None       # When spacebar was pressed (float: seconds since epoch)
        self.release_time = None     # When spacebar was released

        # --- MORSE SYMBOLS for current letter being built ---
        # A letter is made of multiple dots/dashes, e.g., 'A' = ['.','-']
        self.current_symbols = []    # e.g., ['.', '-'] for 'A'

        # --- DECODED TEXT ---
        self.decoded_text = ''       # The full message decoded so far
        self.current_word = ''       # The word being built right now

        # --- AUTO-BAUD DETECTOR ---
        self.baud_detector = AutoBaudDetector()

        # --- GAP DETECTION ---
        # We run a background thread that periodically checks
        # if enough silence has passed to close a letter or word.
        self.last_key_up_time = None    # When the last key-up happened

        # A threading.Event is a thread-safe on/off flag.
        # We use it to signal the gap-checker thread to stop.
        self.stop_event = threading.Event()

        # --- DISPLAY STATE ---
        self.status_message = "Calibrating... Tap spacebar 5 times at your natural speed"
        self.last_response = ""       # Last LLM response
        self.last_morse_response = "" # LLM response in Morse

        # --- LOCK ---
        # A threading.Lock prevents two threads from modifying the same
        # variable at the same time (which would cause bugs/crashes).
        self.lock = threading.Lock()

        # --- CONSOLE ---
        self.console = Console()

    # -------------------------------------------------------------------------
    # KEY EVENT HANDLERS
    # These are called automatically by pynput when spacebar is pressed/released
    # -------------------------------------------------------------------------

    def on_key_press(self, key):
        """
        Called the INSTANT spacebar is pressed.
        We record the timestamp so we can measure how long it's held.
        """
        try:
            # Only care about the spacebar
            if key != keyboard.Key.space:
                return

            with self.lock:
                # Record the exact time of press
                self.press_time = time.time()

                # Reset any pending "key up" time (they pressed again)
                self.release_time = None

        except Exception as e:
            pass   # Silently ignore errors in key handlers

    def on_key_release(self, key):
        """
        Called the INSTANT spacebar is released.
        We measure how long it was held → dot or dash.
        """
        try:
            # ESC key exits the program
            if key == keyboard.Key.esc:
                self.stop_event.set()   # Signal all threads to stop
                return False            # Returning False stops the pynput listener

            if key != keyboard.Key.space:
                return

            with self.lock:
                if self.press_time is None:
                    return   # No press recorded, ignore

                # --- MEASURE TAP DURATION ---
                self.release_time = time.time()
                duration = self.release_time - self.press_time
                self.press_time = None   # Reset for next tap

                # Record when the tap ended (for gap detection)
                self.last_key_up_time = self.release_time

                # --- AUTO-BAUD CALIBRATION ---
                # Feed this tap into the baud detector.
                # Until calibration is done, we use default thresholds.
                just_calibrated = self.baud_detector.record_tap(duration)

                if self.baud_detector.calibrated:
                    if just_calibrated and len(self.baud_detector.calibration_durations) == AutoBaudDetector.CALIBRATION_TAPS:
                        self.status_message = (
                            f"✅ Calibrated! Dot unit = "
                            f"{self.baud_detector.dot_unit*1000:.0f}ms | "
                            f"Dot/Dash threshold = "
                            f"{self.baud_detector.dot_dash_threshold*1000:.0f}ms"
                        )

                # --- CLASSIFY: DOT OR DASH? ---
                # Compare the tap duration to the threshold.
                if duration < self.baud_detector.dot_dash_threshold:
                    symbol = '.'   # Short tap → DOT
                else:
                    symbol = '-'   # Long tap  → DASH

                # Add the symbol to the current letter being built
                self.current_symbols.append(symbol)

        except Exception as e:
            pass

    # -------------------------------------------------------------------------
    # GAP DETECTOR — runs in a background thread
    # -------------------------------------------------------------------------
    # The keyboard listener only fires on press/release events.
    # But we also need to detect SILENCE (no tapping) to know when
    # a letter or word has ended.
    #
    # Solution: a separate thread that "wakes up" every 50ms and checks
    # "how long has it been since the last key-up?"
    # -------------------------------------------------------------------------

    def gap_checker_loop(self):
        """
        Background thread: checks for letter and word gaps.
        Runs every GAP_CHECK_INTERVAL seconds until stop_event is set.
        """
        while not self.stop_event.is_set():
            time.sleep(self.GAP_CHECK_INTERVAL)   # Sleep 50ms, then check

            with self.lock:
                # Nothing to process if no symbols collected yet
                if not self.current_symbols:
                    continue

                # If spacebar is currently being held, don't process
                if self.press_time is not None:
                    continue

                # If no key-up has been recorded, nothing to check
                if self.last_key_up_time is None:
                    continue

                # How long has it been since the last tap ended?
                silence_duration = time.time() - self.last_key_up_time

                # --- LETTER GAP DETECTED ---
                if silence_duration >= self.baud_detector.letter_gap:
                    # The silence is long enough → the letter is done!
                    self._finalize_letter()

    def _finalize_letter(self):
        """
        Takes the collected symbols (e.g., ['.','-']) and decodes them to a letter.
        Called when a letter gap is detected.
        
        NOTE: This is called while self.lock is already held.
        """
        if not self.current_symbols:
            return

        # Join symbols into a Morse string, e.g., ['.', '-'] → '.-'
        morse_sequence = ''.join(self.current_symbols)

        # Look up the sequence in our Morse table
        decoded_char = MORSE_TO_CHAR.get(morse_sequence, '?')

        # '?' means unknown Morse sequence — show it but mark it unknown
        if decoded_char == '?':
            self.status_message = f"Unknown sequence: {morse_sequence}"

        # Add the decoded character to the current word
        self.current_word += decoded_char

        # Clear symbols — ready for next letter
        self.current_symbols = []

        # Reset the key-up timer so we don't re-trigger immediately
        self.last_key_up_time = None

    def _finalize_word(self):
        """
        Closes the current word and appends it to the full decoded text.
        Called when a word gap is detected.
        """
        if self.current_word:
            self.decoded_text += self.current_word + ' '
            self.current_word = ''

    # -------------------------------------------------------------------------
    # WORD GAP DETECTOR — separate background thread
    # -------------------------------------------------------------------------
    # Checks for LONGER gaps to know when a word ends.
    # Runs alongside the letter-gap checker.
    # -------------------------------------------------------------------------

    def word_gap_checker_loop(self):
        """
        Background thread: checks for word gaps.
        When word gap detected AND current_word has content, finalizes the word
        and optionally triggers LLM.
        """
        last_sent_text = ''   # Track what we've already sent to LLM

        while not self.stop_event.is_set():
            time.sleep(self.GAP_CHECK_INTERVAL)

            with self.lock:
                if self.last_key_up_time is None:
                    continue
                if self.press_time is not None:
                    continue

                silence_duration = time.time() - self.last_key_up_time

                # --- WORD GAP DETECTED ---
                if silence_duration >= self.baud_detector.word_gap and self.current_word:
                    # First finalize the current letter (in case it hasn't been yet)
                    self._finalize_letter()
                    # Then finalize the word
                    self._finalize_word()
                    self.last_key_up_time = None

                # --- TRIGGER LLM ---
                # Send to LLM when:
                #   • We have enough decoded text
                #   • The text has changed since last time we sent
                #   • We haven't sent this exact text already
                full_text = (self.decoded_text + self.current_word).strip()
                if (
                    len(full_text) >= self.LLM_MIN_CHARS
                    and full_text != last_sent_text
                    and silence_duration >= self.baud_detector.word_gap * 2
                ):
                    last_sent_text = full_text
                    # Trigger LLM in yet another thread so it doesn't block decoding
                    threading.Thread(
                        target=self._query_llm,
                        args=(full_text,),
                        daemon=True
                    ).start()

    def _query_llm(self, text: str):
        """
        Sends text to LLM and stores the response + Morse encoding.
        Runs in its own thread so it doesn't block the main decoder.
        """
        with self.lock:
            self.status_message = f"🤖 Asking AI about: '{text}'..."

        # Call the LLM (this can take a few seconds)
        response = ask_llm(text)

        # Encode the response back into Morse
        morse_response = text_to_morse(response)

        with self.lock:
            self.last_response = response
            self.last_morse_response = morse_response
            self.status_message = "✅ AI responded! (Press ESC to quit)"

    # -------------------------------------------------------------------------
    # DISPLAY — builds the rich terminal UI
    # -------------------------------------------------------------------------

    def build_display(self) -> Table:
        """
        Builds the terminal display table using the 'rich' library.
        Called every refresh cycle by the Live display.
        """
        with self.lock:
            # Snapshot current state (copy values so we can release the lock quickly)
            current_syms = ''.join(self.current_symbols) if self.current_symbols else '—'
            current_word_display = self.current_word if self.current_word else '—'
            decoded_display = self.decoded_text if self.decoded_text else '—'
            status = self.status_message
            dot_unit_ms = f"{self.baud_detector.dot_unit*1000:.0f}ms"
            calibrated = "✅ YES" if self.baud_detector.calibrated else f"⏳ {len(self.baud_detector.calibration_durations)}/{AutoBaudDetector.CALIBRATION_TAPS} taps"
            letter_gap_ms = f"{self.baud_detector.letter_gap*1000:.0f}ms"
            word_gap_ms = f"{self.baud_detector.word_gap*1000:.0f}ms"
            ai_response = self.last_response if self.last_response else "—"
            morse_response = self.last_morse_response if self.last_morse_response else "—"

        # Build a rich table layout
        table = Table(
            show_header=False,
            box=rich_box.ROUNDED,
            border_style="cyan",
            padding=(0, 1),
            expand=True
        )
        table.add_column("Label", style="bold cyan", width=22)
        table.add_column("Value", style="white")

        table.add_row("🎯 Status", status)
        table.add_row("━" * 20, "━" * 40)
        table.add_row("📡 Calibrated", calibrated)
        table.add_row("⏱  Dot Unit", dot_unit_ms)
        table.add_row("📝 Letter Gap", letter_gap_ms)
        table.add_row("📦 Word Gap", word_gap_ms)
        table.add_row("━" * 20, "━" * 40)
        table.add_row("🔵 Current Symbols", current_syms)
        table.add_row("🔤 Current Word", current_word_display)
        table.add_row("📜 Decoded Text", Text(decoded_display, style="bold green"))
        table.add_row("━" * 20, "━" * 40)
        table.add_row("🤖 AI Response", Text(ai_response, style="bold yellow"))
        table.add_row("📡 AI in Morse", Text(morse_response[:80] + ('…' if len(morse_response) > 80 else ''), style="dim"))
        table.add_row("━" * 20, "━" * 40)
        table.add_row("🚪 Exit", "Press ESC")

        return table

    # -------------------------------------------------------------------------
    # START — entry point, kicks everything off
    # -------------------------------------------------------------------------

    def start(self):
        """
        Starts the program:
          1. Launches the gap-checker background threads
          2. Starts the pynput keyboard listener
          3. Runs the rich Live display loop
        """
        self.console.print(Panel(
            "[bold cyan]🔴 MorseDecoder — Day 28[/bold cyan]\n"
            "[white]Tap SPACEBAR in Morse code.\n"
            "Short tap = DOT (·)  |  Long tap = DASH (−)\n"
            "Gap between letters = stop tapping for ~3× dot duration\n"
            "Gap between words   = stop tapping for ~7× dot duration\n\n"
            "[bold yellow]First: tap naturally 5 times to calibrate your speed![/bold yellow]\n"
            "[dim]Press ESC to quit.[/dim]",
            title="Welcome",
            border_style="cyan"
        ))

        time.sleep(1.5)   # Let the user read the welcome message

        # --- START BACKGROUND THREADS ---
        # daemon=True means these threads automatically die when main program exits
        letter_thread = threading.Thread(target=self.gap_checker_loop, daemon=True)
        word_thread = threading.Thread(target=self.word_gap_checker_loop, daemon=True)
        letter_thread.start()
        word_thread.start()

        # --- START KEYBOARD LISTENER ---
        # pynput runs in its own thread, calling our on_key_press/on_key_release
        listener = keyboard.Listener(
            on_press=self.on_key_press,
            on_release=self.on_key_release
        )
        listener.start()

        # --- LIVE DISPLAY LOOP ---
        # rich.Live refreshes the terminal display smoothly.
        # refresh_per_second=10 → redraws 10 times per second
        try:
            with Live(self.build_display(), refresh_per_second=10, console=self.console) as live:
                while not self.stop_event.is_set():
                    live.update(self.build_display())
                    time.sleep(0.1)   # Redraw every 100ms

        except KeyboardInterrupt:
            # Ctrl+C also exits cleanly
            pass
        finally:
            # Cleanup
            self.stop_event.set()
            listener.stop()
            self.console.print("\n[bold cyan]👋 MorseDecoder stopped. Great work![/bold cyan]")

            # Final summary
            with self.lock:
                final_text = (self.decoded_text + self.current_word).strip()
            if final_text:
                self.console.print(f"\n[bold green]📜 Full decoded message:[/bold green] {final_text}")


# =============================================================================
# ENTRY POINT
# =============================================================================
# This block only runs when you execute: python morse_decoder.py
# If someone imports this file as a module, this block is skipped.
# =============================================================================

if __name__ == '__main__':
    decoder = MorseDecoder()   # Create an instance of our decoder
    decoder.start()            # Start everything