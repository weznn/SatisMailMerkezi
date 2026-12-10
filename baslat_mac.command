#!/bin/bash
# Satis Mail Merkezi - Mac baslatici (cift tikla)
cd "$(dirname "$0")" || exit 1
printf '\033]0;Satis Mail Merkezi\007'

# ---- Python bul (3.10+; Anaconda, Homebrew, python.org)
PY=""
for c in "$HOME/anaconda3/bin/python" "/opt/anaconda3/bin/python" "$HOME/opt/anaconda3/bin/python" \
         "$HOME/miniconda3/bin/python" "/opt/miniconda3/bin/python" \
         "/opt/homebrew/bin/python3" "/usr/local/bin/python3" \
         "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" \
         "$(command -v python3)" "$(command -v python)"; do
    [ -n "$c" ] && [ -x "$c" ] || continue
    if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    echo "[HATA] Python 3.10+ bulunamadi. https://www.python.org/downloads/ adresinden kurun ve tekrar deneyin."
    read -r -p "Kapatmak icin Enter..."; exit 1
fi
echo "Python: $PY"

# ---- Ilk calistirmada kurulum (bir kez, birkac dakika)
if [ ! -x ".venv/bin/python" ]; then
    echo "Ilk kurulum yapiliyor, lutfen bekleyin..."
    "$PY" -m venv .venv || { echo "[HATA] Sanal ortam olusturulamadi."; read -r -p "Enter..."; exit 1; }
    .venv/bin/python -m pip install --upgrade pip
    if ! .venv/bin/python -m pip install -r requirements.txt; then
        echo "[HATA] Paketler kurulamadi. Interneti kontrol edip tekrar deneyin."
        mv .venv ".venv_bozuk_$(date +%s)" 2>/dev/null
        read -r -p "Enter..."; exit 1
    fi
fi

# ---- Yeni paket geldiyse kur (kuruluysa birkac saniye)
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt

# ---- Bos port
PORT="$(.venv/bin/python bos_port.py 8765)"; [ -z "$PORT" ] && PORT=8765

# ---- Arka plan servisi; bu pencere kapaninca o da kapanir
.venv/bin/python worker.py > worker.log 2>&1 &
WORKER=$!
trap 'kill $WORKER 2>/dev/null' EXIT INT TERM HUP

( sleep 6; open "http://localhost:$PORT" ) &

echo
echo "  Satis Mail Merkezi calisiyor:  http://localhost:$PORT"
echo "  Ayni agdan ekip:               http://$(ipconfig getifaddr en0 2>/dev/null || hostname):$PORT"
echo "  Kapatmak icin bu pencereyi kapatin (arka plan servisi de kapanir)."
echo
.venv/bin/python -m streamlit run app.py --server.port "$PORT" --server.address 0.0.0.0 --server.headless true
