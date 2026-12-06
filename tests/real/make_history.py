import sys; sys.path.insert(0, sys.argv[1])
from app.history import History
from app.models import Track
h = History()
for i in range(3):
    h.add(Track(video_id=f"v{i}", title=f"Qoshiq {i}", artists=["Bojalar"]), rf"C:\x\{i}.mp3")
print("tarix yozildi:", len(h.recent(100)))
