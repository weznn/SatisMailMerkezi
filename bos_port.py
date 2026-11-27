"""Boş bir port bulur (varsayılan 8765'ten başlar). Başlatıcı (baslat_windows.bat) bunu kullanır;
böylece bilgisayardaki başka bir Streamlit uygulamasıyla (ör. 8501) çakışmaz."""
import socket
import sys

baslangic = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
for port in range(baslangic, baslangic + 50):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", port)) != 0:      # kimse dinlemiyorsa boş
            print(port)
            break
