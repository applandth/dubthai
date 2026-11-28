"""One graphics-card job at a time.

Translator (~8 GB), Whisper (~2.3 GB) and the F5 voice don't all fit in a 12 GB card at once. Running them
together made Windows page card memory to RAM: each job took 8-10 s instead of 1-2 s. Taking turns is far faster."""
import threading

LOCK = threading.Lock()
