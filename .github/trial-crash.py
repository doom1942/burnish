"""Temporary: says where the app crashed."""
import glob, json, os
for path in sorted(glob.glob(os.path.expanduser("~/Library/Logs/DiagnosticReports/**/Burnish*.ips"), recursive=True))[-3:]:
    print("REPORT", path)
    text = open(path, encoding="utf-8").read()
    body = json.loads(text[text.index("\n") + 1:])
    print("REPORT", body.get("exception"), body.get("termination"), body.get("asi"))
    images = body.get("usedImages", [])
    for thread in body.get("threads", []):
        if not thread.get("triggered"):
            continue
        frames = thread["frames"]
        print("REPORT", len(frames), "frames")
        for n, f in enumerate(frames[:45] + frames[-12:]):
            image = images[f["imageIndex"]].get("name", "?") if f.get("imageIndex", -1) < len(images) else "?"
            print("REPORT", n, image, f.get("symbol", hex(f.get("imageOffset", 0))), f.get("symbolLocation", ""))
